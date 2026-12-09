"""QA acceptance tests of issue #143 (slice S4 of decision record 0011, decisions 2, 3 and 12): the fourteen hidden role
skills as an installed machine sees them, through the real install.sh, status.sh and uninstall.sh run with a temporary
HOME, and the role runs by another AI of each lean delegable role through the engine with the fake AI CLI. Synthetic
data only; the developer's HOME is never used and no real AI is started."""

from __future__ import annotations

import os
import re
import unittest

from test_role_knowledge_skills import LEAN_AGENTS, NEW_SKILLS
from test_second_ai_phase_runs import (
    MODEL,
    PROPOSAL,
    PhaseRunTestCase,
    architecture_answer,
    read,
    role_answer,
    sa_roles,
)
from test_status import ALL, StatusTestCase

# AC-S4.1: the fourteen names, written out here rather than derived from MANAGED_ITEMS.
FOURTEEN = ("change-review", "secure-code-review", "privacy-review", "db-review", "api-review", "performance-review",
            "ux-review", "architecture-review", "design-review", "product-metrics", "visual-identity", "devops",
            "tech-writing", "debugging")
# F18: decision 2's map, with the amendment's renames: each skill, the role that reads it in the target structure and the
# agent that cites it in this slice (None when no agent cites it yet: the `ux-reviewer` reviews the `ux` design only in
# its own slice).
SKILL_ROLES = {
    "change-review": ("dev-reviewer", "reviewer"),
    "secure-code-review": ("dev-reviewer", "security-reviewer"),
    "privacy-review": ("dev-reviewer", "privacy-reviewer"),
    "db-review": ("dev-reviewer", "db-reviewer"),
    "api-review": ("dev-reviewer", "api-reviewer"),
    "performance-review": ("dev-reviewer", "performance-reviewer"),
    "ux-review": ("dev-reviewer", "ux-reviewer"),
    "architecture-review": ("architect-reviewer", "architecture-reviewer"),
    "design-review": ("ux-reviewer", None),
    "product-metrics": ("po and analyst", "metrics-analyst"),
    "visual-identity": ("ux", "designer"),
    "devops": ("dev", "devops"),
    "tech-writing": ("dev", "tech-writer"),
    "debugging": ("dev", "debugger"),
}
# The skill each lean agent of this slice cites, from the map above.
AGENT_SKILLS = {agent: skill for skill, (_, agent) in SKILL_ROLES.items() if agent is not None}
# Decision 2 amendment: names that would replace a Claude Code built-in command.
BUILT_IN_NAMES = ("code-review", "security-review")
# Where each target installs its skills and its agents.
SKILL_DIRS = {"claude": ".claude/skills", "codex": ".agents/skills"}
AGENT_DIRS = {"claude": (".claude/agents", "*.md"), "codex": (".codex/agents", "*.toml")}
CITED_SKILL = re.compile(r"\b[Tt]he `([a-z0-9][a-z0-9-]*)` skill\b")


def skill_destinations() -> list[str]:
    return [f"{directory}/{skill}" for directory in SKILL_DIRS.values() for skill in FOURTEEN]


class InstalledRoleSkillsTests(StatusTestCase):
    """AC-S4.1 and AC41 (Upgrade note) on a machine: install, status, upgrade and uninstall of the fourteen skills."""

    def test_ac_s4_1_the_names_match_the_dev_list(self) -> None:
        self.assertEqual(sorted(FOURTEEN), sorted(NEW_SKILLS))

    def test_ac31_the_role_map_of_decision_2_matches_the_dev_map(self) -> None:
        self.assertEqual(sorted(SKILL_ROLES), sorted(FOURTEEN))
        self.assertEqual(AGENT_SKILLS, LEAN_AGENTS)

    def test_ac_s4_1_install_all_links_the_fourteen_skills_to_their_sources_for_both_targets(self) -> None:
        self.install(*ALL)

        for destination in skill_destinations():
            path = self.home / destination
            skill = destination.rsplit("/", 1)[1]

            with self.subTest(destination=destination):
                self.assertTrue(path.is_symlink())
                self.assertEqual(os.readlink(path), str(self.repo_real / "core/skills" / skill))

    def test_amendment_no_skill_named_after_a_claude_code_built_in_is_installed(self) -> None:
        self.install(*ALL)

        for directory in SKILL_DIRS.values():
            for name in BUILT_IN_NAMES:
                with self.subTest(path=f"{directory}/{name}"):
                    self.assert_absent(self.home / directory / name)

    def test_ac31_every_skill_an_installed_agent_cites_is_installed_for_its_target(self) -> None:
        # A lean agent works from its skill: on each target, the skill it names must be present at that target's path.
        self.install(*ALL)

        for target, (directory, pattern) in AGENT_DIRS.items():
            agents = sorted((self.home / directory).glob(pattern))
            self.assertGreaterEqual(len(agents), 19, target)

            for agent in agents:
                cited = set(CITED_SKILL.findall(agent.read_text(encoding="utf-8")))

                with self.subTest(target=target, agent=agent.name):
                    if agent.stem in AGENT_SKILLS:
                        self.assertIn(AGENT_SKILLS[agent.stem], cited)

                    for skill in cited:
                        self.assertTrue((self.home / SKILL_DIRS[target] / skill / "SKILL.md").is_file(), skill)

    def test_ac41_a_machine_installed_before_this_slice_is_upgraded_by_rerunning_the_installer(self) -> None:
        # The Upgrade note: until the rerun, the 28 skills are missing and the 21 Codex agent copies (the generated
        # reviewers of issue #144 included) outdated; the rerun without --target reinstalls the recorded targets, as
        # the upgrade is documented.
        self.install(*ALL)
        copies = sorted((self.repo / "dist/codex/agents").glob("*.toml"))
        self.assertEqual(len(copies), 21)

        for destination in skill_destinations():
            (self.home / destination).unlink()

        for source in copies:
            with source.open("a", encoding="utf-8") as handle:
                handle.write("# synthetic newer toolkit version\n")

        before = self.status_unchanged()

        self.assertEqual(before.returncode, 1, before.stdout)
        items = self.items(before)
        expected = {**{rel: "missing" for rel in skill_destinations()},
                    **{f".codex/agents/{source.name}": "outdated" for source in copies}}
        self.assertEqual({rel: state for rel, state in items.items() if state != "ok"}, expected, before.stdout)

        upgrade = self.run_script("install.sh")

        self.assert_ok(upgrade)
        self.assertEqual(re.findall(r"done: (\d+) linked, (\d+) copied, (\d+) backed up", upgrade.stdout),
                         [("28", "21", "0")])
        self.assertEqual(self.status_unchanged().returncode, 0)

    def test_ac41_a_personal_skill_under_a_new_name_is_listed_by_dry_run_then_backed_up(self) -> None:
        # The Upgrade note: --dry-run lists it as a backup first; the reinstall moves it to the backup directory.
        self.install(*ALL)
        (self.home / ".claude/skills/devops").unlink()
        self.write_home(".claude/skills/devops/SKILL.md", "personal synthetic skill\n")

        dry = self.run_script("install.sh", "--dry-run", *ALL)

        self.assert_ok(dry)
        self.assertIn("would back up ~/.claude/skills/devops to ~/.ifdev-ai-tools/backups/", dry.stdout)
        self.assertEqual((self.home / ".claude/skills/devops/SKILL.md").read_text(), "personal synthetic skill\n")

        result = self.install(*ALL)

        self.assertIn("1 backed up", result.stdout)
        self.assertEqual(os.readlink(self.home / ".claude/skills/devops"), str(self.repo_real / "core/skills/devops"))
        backups = [b for b in self.backup_dirs() if (b / ".claude/skills/devops/SKILL.md").is_file()]
        self.assertEqual(len(backups), 1)
        self.assertEqual((backups[0] / ".claude/skills/devops/SKILL.md").read_text(), "personal synthetic skill\n")

    def test_ac_s4_1_uninstall_removes_the_fourteen_links_of_both_targets(self) -> None:
        self.install(*ALL)

        result = self.run_script("uninstall.sh")

        self.assert_ok(result)
        for destination in skill_destinations():
            with self.subTest(destination=destination):
                self.assert_absent(self.home / destination)
        for name in FOURTEEN:
            self.assertTrue((self.repo / "core/skills" / name / "SKILL.md").is_file(), name)


class LeanRoleRunTests(PhaseRunTestCase):
    """AC-S4.4: a role run by another AI of each lean delegable role runs offline and sends its skill."""

    def test_ac_s4_4_each_lean_delegable_role_runs_and_sends_its_skill_neutralized(self) -> None:
        lean = sorted(role for role in sa_roles.ROLES if role in AGENT_SKILLS)
        self.assertEqual(lean, sorted(["reviewer", "ux-reviewer", "security-reviewer", "api-reviewer", "privacy-reviewer",
                                       "db-reviewer", "performance-reviewer", "architecture-reviewer"]))

        for role in lean:
            skill = AGENT_SKILLS[role]

            with self.subTest(role=role):
                if role == "architecture-reviewer":
                    self.set_mode(answer=architecture_answer(), model=MODEL)
                    proposal = self.file("proposal.md", PROPOSAL)
                    result = self.role(role, "--proposal", str(proposal), base=False)
                else:
                    self.set_mode(answer=role_answer(), model=MODEL)
                    result = self.role(role)

                # One new run record per role run, whatever the order of the record files.
                prompts = [record["prompt"] for record in self.records() if f"Definition of the role {role} (the toolkit's instructions):" in record["prompt"]]

                self.assertEqual(result["status"], "done", result)
                self.assertEqual(len(prompts), 1)
                prompt = prompts[0]
                self.assertIn(f"The toolkit's {skill} skill (the toolkit's instructions):", prompt)
                self.assertIn(sa_roles.neutral(read(f"core/skills/{skill}/SKILL.md")), prompt)
                self.assertNotIn(f"name: {skill}", prompt)


if __name__ == "__main__":
    unittest.main()
