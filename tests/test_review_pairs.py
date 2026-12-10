"""The switch to the `dev` and `architect` review pairs (issue #144, slice S7a of decision record 0011, decisions 3, 4, 5
and 9): the generated `dev-reviewer` and `architect-reviewer`, the validator's rules on the real pairs, the review flow of
the global instructions, the limits each review skill took over from the reviewer it replaces, the readiness of a
Review phase run by another AI, and the map of the metrics across the switch. Issue #157 (S7b) retires the seven
reviewers the pairs replace; nothing here starts an AI or uses the developer's HOME."""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import yaml

from second_ai_support import REPO_ROOT
from test_validate import ValidatorTestCase

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_targets  # noqa: E402
import sa_roles  # noqa: E402
import sa_run  # noqa: E402
import validate  # noqa: E402

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None

PAIRS = {"dev-reviewer": ("dev", "change-review"), "architect-reviewer": ("architect", "architecture-review")}
# The reviewers the pairs replace, retired by issue #157, and the last commit that has their definitions.
LAST_COMMIT_WITH_FORMER = "37d2897"
FORMER = ("reviewer", "security-reviewer", "privacy-reviewer", "db-reviewer", "performance-reviewer", "api-reviewer",
          "architecture-reviewer")
# Each domain-specific Limit of a reviewer the `dev-reviewer` or the `architect-reviewer` replaces, as a phrase now found
# in the review skill it followed or in the review part they share (AC24).
DOMAIN_LIMITS = {
    # "access remote services" and "If an additional test is needed, ask the main agent", in the review part's words.
    "reviewer": ("Nothing remote: no requests to external services",
                 "If a test or another check is needed, ask the main agent and explain what it would prove"),
    "security-reviewer": ("run exploits", "vulnerability services", "report its path only",
                          "an integration test proving that another owner's access is denied",
                          "complements this review: recommend it in the report instead of invoking it"),
    "privacy-reviewer": ("databases or dashboards", "data dumps or real personal data",
                         "reason from schemas, code and synthetic examples", "proving that deletion reaches every copy"),
    "db-reviewer": ("Do not run migrations", "connect to any database, local or remote", "connection strings",
                    "If a test or a query plan is needed"),
    "performance-reviewer": ("Do not run benchmarks, load tests or builds",
                             "describe the benchmark or profile and what it would prove",
                             "When the volumes are unknown, state the assumption you used"),
    "api-reviewer": ("call external APIs, sandboxes or webhooks", "API keys"),
    "architecture-reviewer": ("Do not rewrite the proposal or decide for the owner",
                              "Vendor capabilities, limits and prices you have not verified",
                              "Do not invent business rules, budgets, service levels or compliance requirements"),
}
SKILL_OF = {"reviewer": "change-review", "security-reviewer": "secure-code-review", "privacy-reviewer": "privacy-review",
            "db-reviewer": "db-review", "performance-reviewer": "performance-review", "api-reviewer": "api-review",
            "architecture-reviewer": "architecture-review"}


def read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


def split(text: str) -> tuple[dict, str]:
    """(frontmatter, body) of a Markdown agent."""
    _, head, body = text.split("---\n", 2)
    return yaml.safe_load(head), body


def knowledge(source: str) -> str:
    """The H1, identity paragraph and Knowledge section of a paired source, as its reviewer inherits them."""
    body = split(source)[1]
    return body.lstrip("\n").split("\n## How to work\n", 1)[0].rstrip("\n")


class GeneratedReviewerTests(unittest.TestCase):
    """AC22: generated from the role's source and the review part, read-only in both targets, deterministic."""

    def test_each_reviewer_differs_from_its_role_only_in_tools_description_and_review_part(self) -> None:
        review = read(build_targets.REVIEW_PART).strip("\n")
        footer = read("targets/claude/agent-footer.md").strip("\n")

        for reviewer, (role, skill) in PAIRS.items():
            with self.subTest(reviewer=reviewer):
                source = read(f"core/agents/{role}.md")
                fields, _ = split(source)
                generated = read(f"dist/claude/agents/{reviewer}.md")
                head, body = split(generated)
                title, inherited = knowledge(source).split("\n", 1)

                self.assertEqual(head, {"name": reviewer, "description": fields["review_description"],
                                        "tools": "Read, Glob, Grep, Bash", "disallowedTools": "Write, Edit"})
                self.assertEqual(fields["review_skill"], skill)
                self.assertEqual(body, f"\n{title} reviewer\n{inherited}\n\n"
                                       f"{review.replace('{review_skill}', skill)}\n\n{footer}\n")

    def test_the_reviewers_get_no_role_addendum_and_the_roles_keep_no_review_key(self) -> None:
        for reviewer, (role, _) in PAIRS.items():
            with self.subTest(reviewer=reviewer):
                for target, extension in (("claude", "md"), ("codex", "toml")):
                    text = read(f"dist/{target}/agents/{reviewer}.{extension}")
                    self.assertNotIn("gh pr checks", text)
                    self.assertNotIn("Monitor", text)
                    self.assertNotIn("review_", read(f"dist/{target}/agents/{role}.{extension}").split("\n## ", 1)[0])
                    self.assertNotIn("review_description", text)

    def test_the_codex_reviewers_are_read_only_by_instruction_without_sandbox_mode(self) -> None:
        if tomllib is None:
            self.skipTest("tomllib needs Python 3.11+")

        for reviewer, (role, _) in PAIRS.items():
            with self.subTest(reviewer=reviewer):
                text = read(f"dist/codex/agents/{reviewer}.toml")
                agent = tomllib.loads(text)

                self.assertTrue(text.startswith(f"# Generated by scripts/build_targets.py from core/agents/{role}.md and "
                                                f"{build_targets.REVIEW_PART}; do not edit.\n"))
                self.assertEqual(set(agent), {"name", "description", "developer_instructions"})
                self.assertEqual(agent["description"], split(read(f"core/agents/{role}.md"))[0]["review_description"])
                self.assertIn(build_targets.CODEX_READ_ONLY_NOTICE, agent["developer_instructions"])

    def test_both_reviewers_are_managed_in_both_targets_and_listed(self) -> None:
        common = read("scripts/lib/common.sh")

        self.assertEqual(set(validate.PAIRED_REVIEWERS), set(PAIRS))
        self.assertLessEqual(set(PAIRS), set(validate.GENERATED_ROLES))
        self.assertIn(build_targets.REVIEW_PART, validate.REQUIRED_FILES)

        for reviewer in PAIRS:
            with self.subTest(reviewer=reviewer):
                self.assertIn(f'"dist/claude/agents/{reviewer}.md|.claude/agents/{reviewer}.md|claude"', common)
                self.assertIn(f'"dist/codex/agents/{reviewer}.toml|.codex/agents/{reviewer}.toml|codex"', common)
                self.assertFalse((REPO_ROOT / f"core/agents/{reviewer}.md").exists())

    def test_a_reviewer_takes_only_the_name_description_and_read_only_of_its_role(self) -> None:
        # F3: any other key of the role (a permission mode, hooks, MCP servers, anything) stays out of its reviewer.
        root = Path(tempfile.mkdtemp(prefix="ifdev-review-pairs-"))
        self.addCleanup(shutil.rmtree, root)

        for name in ("core", "targets", "dist"):
            shutil.copytree(REPO_ROOT / name, root / name, symlinks=True)

        source = root / "core/agents/dev.md"
        source.write_text(source.read_text(encoding="utf-8").replace(
            "read_only: false\n", "read_only: false\npermissionMode: acceptEdits\nhooks: synthetic\ncolor: blue\n"),
            encoding="utf-8")
        result = subprocess.run([sys.executable, str(REPO_ROOT / "scripts/build_targets.py"), "--root", str(root)],
                                capture_output=True, text=True, timeout=60)

        self.assertEqual(result.returncode, 0, result.stderr)
        reviewer = split((root / "dist/claude/agents/dev-reviewer.md").read_text(encoding="utf-8"))[0]
        role = split((root / "dist/claude/agents/dev.md").read_text(encoding="utf-8"))[0]

        self.assertEqual(list(reviewer), ["name", "description", "tools", "disallowedTools"])
        self.assertEqual((role["permissionMode"], role["hooks"], role["color"]), ("acceptEdits", "synthetic", "blue"))

    def test_check_flags_a_stale_pair_and_the_build_is_deterministic(self) -> None:
        root = Path(tempfile.mkdtemp(prefix="ifdev-review-pairs-"))
        self.addCleanup(shutil.rmtree, root)

        for name in ("core", "targets", "dist"):
            shutil.copytree(REPO_ROOT / name, root / name, symlinks=True)

        def run(*args: str) -> subprocess.CompletedProcess:
            return subprocess.run([sys.executable, str(REPO_ROOT / "scripts/build_targets.py"), "--root", str(root), *args],
                                  capture_output=True, text=True, timeout=60)

        review = root / build_targets.REVIEW_PART
        review.write_text(review.read_text(encoding="utf-8").replace("Read-only review.", "Strictly read-only review."),
                          encoding="utf-8")
        check = run("--check")

        self.assertEqual(check.returncode, 1)
        stale = sorted(re.findall(r"ERROR (dist/\S+): generated file is stale", check.stdout))
        self.assertEqual(stale, ["dist/claude/agents/architect-reviewer.md", "dist/claude/agents/dev-reviewer.md",
                                 "dist/codex/agents/architect-reviewer.toml", "dist/codex/agents/dev-reviewer.toml"])
        self.assertEqual(run().returncode, 0)
        built = {path.relative_to(root).as_posix(): path.read_bytes() for path in sorted((root / "dist").rglob("*"))
                 if path.is_file()}
        self.assertEqual(run().stdout, "build_targets: OK\n")
        self.assertEqual({path.relative_to(root).as_posix(): path.read_bytes() for path in sorted((root / "dist").rglob("*"))
                          if path.is_file()}, built)


class RealPairValidatorTests(ValidatorTestCase):
    """AC23: the S5 rules of the validator, now on the repository's own pairs."""

    def test_the_repository_passes(self) -> None:
        self.assert_passes()

    def test_a_generated_reviewer_that_is_not_read_only_is_refused(self) -> None:
        self.replace("dist/claude/agents/dev-reviewer.md", "tools: Read, Glob, Grep, Bash\ndisallowedTools: Write, Edit\n",
                     "tools: Read, Glob, Grep, Bash, Write, Edit\n")

        output = self.assert_fails_with()

        self.assert_reported(output, "dist/claude/agents/dev-reviewer.md", "read-only agent must not allow 'Write'")
        self.assert_reported(output, "dist/claude/agents/dev-reviewer.md", "read-only agent must list 'Edit' in disallowedTools")

    def test_a_codex_reviewer_without_the_read_only_notice_is_refused(self) -> None:
        self.replace("dist/codex/agents/architect-reviewer.toml", build_targets.CODEX_READ_ONLY_NOTICE, "Synthetic notice.")

        output = self.assert_fails_with()

        self.assert_reported(output, "dist/codex/agents/architect-reviewer.toml",
                             "read-only Codex agent must carry the read-only notice in developer_instructions")

    def test_an_incomplete_pair_is_refused(self) -> None:
        self.replace("core/agents/dev.md", "review_skill: change-review\n", "")

        output = self.assert_fails_with()

        self.assert_reported(output, "core/agents/dev.md", "a paired source must set 'review_skill' to a non-empty string")

    def test_an_own_source_for_a_paired_reviewer_is_refused(self) -> None:
        self.write("core/agents/architect-reviewer.md",
                   "---\nname: architect-reviewer\ndescription: Synthetic.\nread_only: true\n---\n\n# Architect reviewer\n")

        output = self.assert_fails_with()

        self.assert_reported(output, "core/agents/architect-reviewer.md",
                             "the paired reviewer of core/agents/architect.md must not have a source of its own")

    def test_a_generated_read_only_agent_with_another_key_is_refused(self) -> None:
        # F3: only name, description, tools and disallowedTools in a read-only Claude agent, a reviewer or a role.
        for rel in ("dist/claude/agents/dev-reviewer.md", "dist/claude/agents/analyst.md"):
            self.replace(rel, "disallowedTools: Write, Edit\n", "disallowedTools: Write, Edit\npermissionMode: acceptEdits\n"
                         "mcpServers: synthetic\n")

        output = self.assert_fails_with()

        for rel in ("dist/claude/agents/dev-reviewer.md", "dist/claude/agents/analyst.md"):
            for key in ("permissionMode", "mcpServers"):
                with self.subTest(file=rel, key=key):
                    self.assert_reported(output, rel, f"read-only agent must not have the frontmatter key '{key}' (only "
                                                      "name, description, tools and disallowedTools)")

    def test_a_source_with_a_permission_mode_hooks_or_mcp_servers_is_refused(self) -> None:
        # F3: tool-specific keys that would widen an agent never belong in a neutral source.
        self.replace("core/agents/qa.md", "read_only: false\n",
                     "read_only: false\npermissionMode: acceptEdits\nhooks: synthetic\nmcpServers: synthetic\n")

        output = self.assert_fails_with()

        for key in ("permissionMode", "hooks", "mcpServers"):
            with self.subTest(key=key):
                self.assert_reported(output, "core/agents/qa.md",
                                     f"tool-specific key '{key}' does not belong in a neutral agent (use read_only)")

    def test_an_unmanaged_reviewer_is_refused(self) -> None:
        self.replace("scripts/lib/common.sh",
                     '  "dist/claude/agents/dev-reviewer.md|.claude/agents/dev-reviewer.md|claude"\n', "")

        output = self.assert_fails_with()

        self.assert_reported(output, "scripts/lib/common.sh",
                             "agent 'dist/claude/agents/dev-reviewer.md' must be managed as '.claude/agents/dev-reviewer.md'")

    def test_a_review_skill_a_dev_reviewer_run_cannot_send_is_refused(self) -> None:
        # The delegated check composes the `dev-reviewer` with each review skill a run may take.
        self.append("core/skills/db-review/SKILL.md", "\nSynthetic phase=x line.\n")

        output = self.assert_fails_with()

        self.assert_reported(output, "core/agents/dev.md", "a role another AI may run must have a definition a role run can "
                             "use with the 'db-review' skill (the definition cannot be neutralized)")


class ReviewFlowTests(unittest.TestCase):
    """AC24, AC26, AC27, AC33 and AC34: the review flow of the global instructions."""

    def setUp(self) -> None:
        self.instructions = read("core/instructions.md")
        self.step = self.instructions.split("5. **Reviewer**", 1)[1].split("\n6. **QA**", 1)[0]

    def test_ac24_the_dev_reviewer_reviews_the_diff_and_once_more_per_review_skill(self) -> None:
        self.assertIn("the `dev-reviewer` agent reviews the actual diff, read-only, with the `change-review` skill", self.step)
        self.assertIn("then once per review skill below whose trigger the diff meets, each in a fresh run", self.step)

        for skill in ("secure-code-review", "privacy-review", "db-review", "api-review", "performance-review"):
            with self.subTest(skill=skill):
                self.assertRegex(self.step, rf"(?m)^   - `{skill}`: ")

        # F6: the `ux-review` line names the agent that runs it, so it never reads as a `dev-reviewer` run.
        self.assertRegex(self.step, r"(?m)^   - `ux-review`, run by the `ux-reviewer` agent: ")

        for former in FORMER:
            with self.subTest(former=former):
                self.assertNotIn(f"`{former}`", self.step)

    def test_ac24_each_domain_limit_of_a_replaced_reviewer_is_in_its_skill_or_the_review_part(self) -> None:
        review = flat(read(build_targets.REVIEW_PART))

        for former, phrases in DOMAIN_LIMITS.items():
            skill = flat(read(f"core/skills/{SKILL_OF[former]}/SKILL.md"))

            for phrase in phrases:
                with self.subTest(former=former, phrase=phrase):
                    self.assertTrue(phrase in skill or phrase in review, phrase)

    def test_ac24_the_limits_reach_the_generated_dev_reviewer(self) -> None:
        reviewer = read("dist/claude/agents/dev-reviewer.md")

        self.assertIn("- The review skill's own Limits apply too.", reviewer)
        self.assertIn("Read-only review.", reviewer)

        for skill in ("secure-code-review", "privacy-review", "db-review", "api-review", "performance-review"):
            with self.subTest(skill=skill):
                self.assertIn("\n## Limits\n", read(f"core/skills/{skill}/SKILL.md"))

    def test_ac26_the_report_says_which_review_skills_ran(self) -> None:
        self.assertIn("(state which ran, or why none did, in the report)", self.step)
        self.assertIn("The final report says which review skills ran, or why none did.", read("docs/team.md"))

    def test_ac27_the_dev_reviewer_reviews_the_qa_and_second_ai_tests(self) -> None:
        skill = flat(read("core/skills/second-ai/SKILL.md"))

        self.assertIn("When QA adds tests, the `dev-reviewer` reviews those test files before the delivery.", self.instructions)
        self.assertIn("which the `dev-reviewer` agent reviews before `apply` writes the approved ones", skill)
        self.assertIn("nobody runs the proposed tests before the `dev-reviewer` agent reviews them", skill)
        self.assertIn("The gate before `apply` is the team's `dev-reviewer`, an AI agent", read("docs/second-ai.md"))
        self.assertNotIn("the `reviewer`", skill)

    def test_ac33_reviewers_stay_independent(self) -> None:
        team = self.instructions.split("## Team:", 1)[1].split("\n## ", 1)[0]

        self.assertIn("Every role runs in its own fresh context. A reviewer gets neither the implementer's history nor the "
                      "requester's opinion, and no one approves their own work.", team)
        self.assertIn("given the proposal and its context but not the requester's opinion", team)
        self.assertIn("without the history of whoever did the work", read(build_targets.REVIEW_PART))

    def test_ac34_the_instructions_stay_small_and_list_every_generated_agent(self) -> None:
        agents = self.instructions.split("Global agents: ", 1)[1].split(";", 1)[0]

        self.assertLess(len(self.instructions.encode("utf-8")), 16387)
        self.assertEqual(sorted(re.findall(r"`([a-z-]+)`", agents)), sorted(validate.GENERATED_ROLES))
        self.assertIn("`architect`, `architect-reviewer`, ", agents)
        self.assertIn("`dev`, `dev-reviewer`, ", agents)

    def test_the_flow_skills_name_no_replaced_reviewer(self) -> None:
        # Retired by issue #157: no flow text names them.
        for rel in ("core/skills/second-ai/SKILL.md", "core/skills/second-ai/references/phase-runs.md",
                    "core/skills/work-session/SKILL.md", "core/skills/process-metrics/references/estimation.md",
                    "core/skills/devops/SKILL.md", "core/skills/product-metrics/SKILL.md", "core/rules/git-workflow.md",
                    *(f"core/skills/{skill}/SKILL.md" for skill in sa_roles.DIFF_REVIEW_SKILLS),
                    "core/skills/architecture-review/SKILL.md", build_targets.REVIEW_PART):
            text = read(rel)

            for former in FORMER:
                with self.subTest(file=rel, former=former):
                    self.assertNotIn(f"`{former}`", text)


class ReservedNameTests(unittest.TestCase):
    """Issue #157 (F3): the names of the retired reviewers stay reserved for project agents, since the records and the
    benchmark still read them as roles of the toolkit."""

    def test_the_team_guide_reserves_every_generated_and_retired_name(self) -> None:
        section = read("docs/team.md").split("## Project reviewers and name clashes\n", 1)[1].split("\n## ", 1)[0]

        self.assertLessEqual(set(validate.GENERATED_ROLES) | set(FORMER), set(re.findall(r"`([a-z-]+)`", section)))
        self.assertIn("the `process-metrics v1` records and the benchmark still read them as roles of the toolkit",
                      flat(section))
        self.assertIn("the retired reviewers' included", read("docs/customization.md"))
        self.assertIn("Keep these names reserved for project agents", flat(read("CHANGELOG.md")))
        self.assertNotIn("no longer hides a global one", read("CHANGELOG.md"))


class ReadinessTests(unittest.TestCase):
    """AC43: the readiness of a Review phase run by another AI composes the `dev-reviewer` with every review skill."""

    @staticmethod
    def reader(broken: str | None = None) -> sa_roles.Reader:
        core = REPO_ROOT / "core"

        def read_definition(directory: str, name: str) -> bytes:
            if directory == "skills" and name == broken:
                raise FileNotFoundError(name)

            return (core / directory / (f"{name}/SKILL.md" if directory == "skills" else f"{name}.md")).read_bytes()

        return read_definition

    def test_every_review_skill_of_the_dev_reviewer_is_checked(self) -> None:
        self.assertIsNone(sa_run._unusable(("dev-reviewer", "architect-reviewer"), mock.Mock(read_definition=self.reader())))

        for skill in sa_roles.DIFF_REVIEW_SKILLS:
            with self.subTest(broken=skill):
                options = mock.Mock(read_definition=self.reader(skill))

                self.assertEqual(sa_run._unusable(("dev-reviewer",), options), "role_definition_unusable")

        # A skill no `dev-reviewer` run takes does not make the phase fall back.
        self.assertIsNone(sa_run._unusable(("dev-reviewer",), mock.Mock(read_definition=self.reader("ux-review"))))
        self.assertEqual(sa_run._unusable(("architect-reviewer",), mock.Mock(read_definition=self.reader("architecture-review"))),
                         "role_definition_unusable")


class RuleCitationTests(unittest.TestCase):
    """A role run sends the rules of the `dev`'s Knowledge, which cites one at the start of its line, as the `reviewer` it
    replaces sent them."""

    def test_a_rule_cited_at_the_start_of_a_sentence_is_sent(self) -> None:
        self.assertEqual(sa_roles.cited("- The `engineering-principles` rule, and the `testing` rule. The `testing` rule."),
                         ("engineering-principles", "testing"))
        self.assertEqual(sa_roles.cited("THE `testing` rule, the `unknown` rule."), ())

    def test_each_generated_reviewer_sends_the_rules_of_the_reviewer_it_replaces(self) -> None:
        # Issue #157: a replaced reviewer is read at the last commit that has it, with the rules and skills of today.
        read = ReadinessTests.reader()
        former = {}

        for name in ("reviewer", "architecture-reviewer"):
            shown = subprocess.run(["git", "-C", str(REPO_ROOT), "show", f"{LAST_COMMIT_WITH_FORMER}:core/agents/{name}.md"],
                                   capture_output=True)

            if shown.returncode != 0:
                self.skipTest(f"commit {LAST_COMMIT_WITH_FORMER} is not available in this clone")

            former[name] = shown.stdout

        def read_former(directory: str, name: str) -> bytes:
            return former[name] if directory == "agents" else read(directory, name)

        self.assertFalse((REPO_ROOT / "core/agents/reviewer.md").exists())
        reviewer = sa_roles.load("reviewer", read_former)
        architecture_reviewer = sa_roles.load("architecture-reviewer", read_former)

        for skill in sa_roles.DIFF_REVIEW_SKILLS:
            with self.subTest(skill=skill):
                definition = sa_roles.load("dev-reviewer", read, skill)

                self.assertLessEqual({name for name, _ in reviewer.rules}, {name for name, _ in definition.rules})
                self.assertLessEqual({name for name, _ in reviewer.skills} - {"change-review"},
                                     {name for name, _ in definition.skills})

        definition = sa_roles.load("architect-reviewer", read)
        self.assertLessEqual({name for name, _ in architecture_reviewer.rules}, {name for name, _ in definition.rules})
        self.assertLessEqual({name for name, _ in architecture_reviewer.skills}, {name for name, _ in definition.skills})


class MetricsMapTests(unittest.TestCase):
    """AC47 and the S6 follow-up: the map of the roles across the switch and the label of the M6 origin."""

    def test_ac47_the_guide_maps_the_former_roles_to_the_pairs(self) -> None:
        guide = read("docs/process-metrics.md")
        section = guide.split("### Comparing metrics across the switch to the review pairs\n", 1)[1].split("\n## ", 1)[0]

        self.assertIn("From the merge of issue #144 into `main`", section)
        # F13: a review in progress across the switch.
        self.assertIn("An issue whose review straddles the switch reads as such", section)
        self.assertIn("finish the reviews in progress before you pull the switch", section)
        self.assertIn("so it reads `planned_not_run` for the former roles and `unplanned` for `dev-reviewer`: pull before "
                      "an issue's estimation step or after its review.", section)
        self.assertIn("| `reviewer` | `dev-reviewer`, with the `change-review` skill |", section)
        self.assertIn("| `security-reviewer`, `privacy-reviewer`, `db-reviewer`, `api-reviewer`, `performance-reviewer` | "
                      "`dev-reviewer`, one run per review skill", section)
        self.assertIn("| `architecture-reviewer` | `architect-reviewer` |", section)
        # F5: the `ux-reviewer` keeps reviewing interfaces and estimating until the `ux` pair.
        self.assertIn("| `ux-reviewer` | `ux-reviewer`, which still reviews interfaces and estimates when the package lists "
                      "`ux-review`, until the `ux` pair changes its role |", section)

    def test_the_m6_reviewer_origin_names_the_dev_reviewer_in_both_languages(self) -> None:
        sys.path.insert(0, str(REPO_ROOT / "process-metrics"))
        import pm_catalog_en
        import pm_catalog_pt

        self.assertEqual(pm_catalog_en.CATALOG["scope_reviewer_origin"], "reviewer and dev-reviewer")
        self.assertEqual(pm_catalog_pt.CATALOG["scope_reviewer_origin"], "reviewer e dev-reviewer")


if __name__ == "__main__":
    unittest.main()
