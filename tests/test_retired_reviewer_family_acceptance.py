"""QA acceptance tests of issue #157 (slice S7b of decision record 0011), written from its acceptance criteria: the
retirement of the reviewer family as a machine and a client of the second AI see it. A machine installed with the codex
target alone by the real installer of the last commit before the retirement is moved to this tree the way a pull would,
then the real install.sh runs with a temporary HOME passed only to its processes; an upgrade of both targets with a
retired Codex copy the user edited and a file of the user's own at a retired path, through install.sh, status.sh and
uninstall.sh; the symlinked `~/.claude/agents` of a codex-only machine; the installed second_ai.py command with each retired `--role` and the run its message names; the
roles `plan` lists for every conducting AI; and the tables of scripts/lib/common.sh. Synthetic data only: the
developer's HOME is never used and no real AI is started."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

from second_ai_support import OPTIONS, PYTHON, safe_modes
from test_install import (
    COPIES_RECORD,
    RETIRED_LEGACY,
    RETIRED_REVIEWERS,
    TARGETS_STATE,
    InstallerTestCase,
    links_to_checkout,
    recorded_copies,
    snapshot,
)
from test_review_pairs_acceptance import BEFORE_RETIREMENT_COMMIT, replace_checkout, require_earlier_commits
from test_second_ai_phase_runs import (
    ARCHITECTURE_LINE,
    OUTSIDE_THE_PHASES,
    PROPOSAL,
    RETIRED_ERRORS,
    REVIEW_LINE,
    PhaseRunTestCase,
)
from test_status import ALL_ITEMS, StatusTestCase

REPO_ROOT = Path(__file__).resolve().parent.parent

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import validate  # noqa: E402

RETIRED = RETIRED_REVIEWERS
# The six that had a pre-0004 source; the `architecture-reviewer` came after the neutral layout (AC36).
WITH_LEGACY_SOURCE = tuple(Path(destination).stem for destination in RETIRED_LEGACY)
CLAUDE_RETIRED = tuple(f".claude/agents/{role}.md" for role in RETIRED)
CODEX_RETIRED = tuple(f".codex/agents/{role}.toml" for role in RETIRED)
# The notification links an install of that commit also made, retired in turn by issue #155: the pull removes them too.
CLAUDE_NOTIFY = (".claude/hooks/agent-notify.sh", ".claude/hooks/agent-notify-hook.sh")
CODEX_NOTIFY = (".codex/notify/agent-notify-codex.sh", ".codex/notify/agent-notify.sh")
CURRENT_AGENTS = tuple(sorted(path.stem for path in (REPO_ROOT / "dist/claude/agents").glob("*.md")))


def common_table(name: str) -> list[tuple[str, ...]]:
    """The entries of the <name>_ITEMS array of scripts/lib/common.sh, split at "|"."""
    common = (REPO_ROOT / "scripts/lib/common.sh").read_text(encoding="utf-8")
    body = re.search(rf"^{name}_ITEMS=\((.*?)^\)", common, re.MULTILINE | re.DOTALL).group(1)

    return [tuple(entry.split("|")) for entry in re.findall(r'^\s*"([^"]+)"', body, re.MULTILINE)]


def strings(value: Any) -> list[str]:
    """Every string anywhere in a JSON value, keys included."""
    if isinstance(value, str):
        return [value]

    if isinstance(value, dict):
        return [text for key, item in value.items() for text in (key, *strings(item))]

    if isinstance(value, list):
        return [text for item in value for text in strings(item)]

    return []


class UpgradeTestCase(StatusTestCase):
    """A machine installed by the last commit before the retirement, in a fresh HOME per case, then pulled to this tree."""

    def setUp(self) -> None:
        super().setUp()
        require_earlier_commits(self, BEFORE_RETIREMENT_COMMIT)

    def install_before_retirement(self, *target: str) -> None:
        shutil.rmtree(self.home)
        self.make_home()
        replace_checkout(self.repo, BEFORE_RETIREMENT_COMMIT)
        self.install(*target)
        self.write_siblings()

    def pull(self) -> None:
        replace_checkout(self.repo, None)

    def assert_every_item_ok(self, count: int) -> None:
        status = self.status_unchanged()

        self.assert_ok(status)
        self.assertEqual(len(self.items(status)), count, status.stdout)
        self.assertEqual(set(self.items(status).values()), {"ok"}, status.stdout)


class UpgradeOfTheCodexTargetAloneAcceptanceTests(UpgradeTestCase):
    """AC37 for one target alone, on a real install of the last commit before the retirement: the codex target, whose
    retired agents are recorded copies. The rerun after the pull removes exactly those seven copies, names none of the
    Claude paths, keeps the target, the siblings and the records of the current agents, and a second run changes
    nothing. The rest is covered elsewhere: the claude target alone, the dry run and the uninstall over leftovers of
    either target in test_install.RetiredReviewerFamilyTests; the upgrade of both targets, with status.sh before and
    after and uninstall.sh, in test_review_pairs_acceptance.UpgradeAcrossTheRetirementTests; a claude install from
    before decision record 0004 in test_upgrade_acceptance."""

    def test_ac37_a_rerun_after_the_pull_removes_only_the_retired_copies_of_a_codex_only_machine(self) -> None:
        self.install_before_retirement("--target", "codex")

        for rel in CODEX_RETIRED:
            self.assertTrue(os.path.lexists(self.home / rel), rel)

        for rel in CLAUDE_RETIRED:
            self.assertFalse(os.path.lexists(self.home / rel), rel)

        self.pull()
        result = self.run_script("install.sh")

        self.assert_ok(result)
        self.assertRegex(result.stdout, rf", 0 backed up, \d+ unchanged, {len(CODEX_RETIRED) + len(CODEX_NOTIFY)} retired removed")
        self.assertNotIn("kept retired", result.stdout)

        for rel in CODEX_RETIRED:
            self.assert_absent(self.home / rel)
            self.assertEqual(result.stdout.count(f"~/{rel}"), 1, result.stdout)
            self.assertIn(f"removed retired copy: ~/{rel}", result.stdout)

        for rel in CLAUDE_RETIRED:
            self.assertNotIn(f"~/{rel}", result.stdout)

        self.assertEqual((self.home / TARGETS_STATE).read_text(), "codex\n")
        self.assert_siblings_intact()
        self.assertEqual(recorded_copies(self.home), {f".codex/agents/{agent}.toml" for agent in CURRENT_AGENTS})
        settled = snapshot(self.home)

        again = self.run_script("install.sh")

        self.assert_ok(again)
        self.assertEqual(snapshot(self.home), settled)
        self.assertRegex(again.stdout, r"done: 0 linked, 0 copied, 0 backed up, \d+ unchanged, 0 retired removed")
        self.assertNotIn("retired", again.stdout.replace("0 retired removed", ""))


class UpgradeKeepsWhatTheUserChangedAcceptanceTests(UpgradeTestCase):
    """AC38 on a real upgrade of both targets: a retired Codex copy the user edited and a file of the user's own in place
    of a retired Claude link are kept byte for byte with one line each, in the dry run, the rerun, a later run and
    uninstall.sh, while the other twelve retired paths go; the edited copy is no longer recorded as the toolkit's."""

    EDITED = ".codex/agents/security-reviewer.toml"
    OWN = ".claude/agents/reviewer.md"

    def test_ac38_an_edited_retired_copy_and_an_own_file_survive_the_upgrade_with_one_line_each(self) -> None:
        self.install_before_retirement("--target", "all")
        edited = self.home / self.EDITED
        edited.write_text(edited.read_text() + "# synthetic tweak of the user\n")
        (self.home / self.OWN).unlink()
        (self.home / self.OWN).write_text("synthetic reviewer of the user\n")
        kept = {rel: snapshot(self.home)[rel] for rel in (self.EDITED, self.OWN)}
        removed = [rel for rel in (*CLAUDE_RETIRED, *CODEX_RETIRED) if rel not in kept]
        self.assertEqual(len(removed), 12)
        removed += [*CLAUDE_NOTIFY, *CODEX_NOTIFY]

        self.pull()
        unchanged = snapshot(self.home)
        dry = self.run_script("install.sh", "--dry-run")

        self.assert_ok(dry)
        self.assertEqual(snapshot(self.home), unchanged)
        self.assertIn(f"kept retired copy (modified since it was installed): ~/{self.EDITED}", dry.stdout)
        self.assertIn(f"kept retired path (not a link to this repository): ~/{self.OWN}", dry.stdout)

        result = self.run_script("install.sh")

        self.assert_ok(result)
        self.assertRegex(result.stdout, rf", 0 backed up, \d+ unchanged, {len(removed)} retired removed")
        self.assertIn(f"kept retired copy (modified since it was installed): ~/{self.EDITED}", result.stdout)
        self.assertIn(f"kept retired path (not a link to this repository): ~/{self.OWN}", result.stdout)

        for rel in removed:
            self.assert_absent(self.home / rel)
            self.assertEqual(result.stdout.count(f"~/{rel}"), 1, result.stdout)

        self.assertNotIn(self.EDITED, recorded_copies(self.home))
        self.assert_siblings_intact()
        self.assert_every_item_ok(ALL_ITEMS)
        settled = snapshot(self.home)

        again = self.run_script("install.sh")

        self.assert_ok(again)
        self.assertEqual(snapshot(self.home), settled)
        self.assertIn(" 0 retired removed", again.stdout)
        self.assertNotIn("removed retired", again.stdout)

        uninstalled = self.run_script("uninstall.sh")

        self.assert_ok(uninstalled)
        self.assertIn(", 0 retired removed", uninstalled.stdout)
        self.assertEqual(links_to_checkout(self.home, self.repo_real), [])
        self.assertEqual(sorted(path.name for path in (self.home / ".codex/agents").glob("*.toml")), ["security-reviewer.toml"])
        self.assert_absent(self.home / COPIES_RECORD)
        self.assertEqual({rel: snapshot(self.home)[rel] for rel in kept}, kept)

        for name, run in (("dry run", dry), ("install", result), ("later install", again), ("uninstall", uninstalled)):
            for rel in kept:
                with self.subTest(run=name, kept=rel):
                    lines = [line for line in run.stdout.splitlines() if f"~/{rel}" in line]

                    self.assertEqual(len(lines), 1, run.stdout)
                    self.assertTrue(lines[0].startswith("kept retired "), lines[0])


class SymlinkedClaudeAgentsOnACodexOnlyMachineAcceptanceTests(InstallerTestCase):
    """The symmetric case of the accepted review fix: the retired Claude agents share ~/.claude/agents, which every run
    checks whatever the targets, so a symlinked ~/.claude/agents stops a codex-only machine's install, dry run and
    uninstall before any change, as the Upgrade note and the troubleshooting say."""

    def test_ac37_a_symlinked_claude_agents_directory_stops_a_codex_only_machine_before_any_change(self) -> None:
        self.install("--target", "codex")
        (self.outside / "agents").mkdir()
        (self.outside / "agents/synthetic-agent.md").write_text("# synthetic agent of the user\n")
        (self.home / ".claude").mkdir()
        os.symlink(self.outside / "agents", self.home / ".claude/agents")
        before_home, before_outside = snapshot(self.home), snapshot(self.outside)

        for command in (("install.sh",), ("install.sh", "--dry-run"), ("uninstall.sh",)):
            with self.subTest(command=command):
                result = self.run_script(*command)

                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"refusing symlinked parent directory: {self.home / '.claude/agents'}", result.stderr)
                self.assertIn("no changes were made", result.stderr)
                self.assertEqual(snapshot(self.home), before_home)
                self.assertEqual(snapshot(self.outside), before_outside)
                self.assertEqual((self.home / TARGETS_STATE).read_text(), "codex\n")


class RetiredRoleThroughTheInstalledCommandAcceptanceTests(InstallerTestCase):
    """AC43 as the main agent calls it: the second_ai.py installed in ~/.local/share/ifdev-agent-team, with the
    system's python3 -I -S -B and its installation check, refuses each retired role with exit status 2 and the fixed
    message naming its replacement, and the run that message names is accepted; any other unknown role gets the generic
    message, which never repeats the value; the `ux-reviewer` stays a role."""

    def setUp(self) -> None:
        super().setUp()
        self.install("--target", "claude")
        # The installation check refuses files its group may write, whatever the umask of the tests.
        safe_modes(self.repo)
        self.project = self.outside / "project"
        self.project.mkdir()
        self.brief = self.outside / "brief.md"
        self.brief.write_text("Objective: synthetic objective 9d41.\n")
        self.proposal = self.outside / "proposal.md"
        self.proposal.write_text(PROPOSAL)

    def second_ai(self, role: str, *extra: str) -> subprocess.CompletedProcess:
        script = self.home / ".local/share/ifdev-agent-team/second-ai/second_ai.py"
        subject = ["--proposal", str(self.proposal)] if role.startswith("architect") else ["--base", "HEAD"]

        return subprocess.run(
            [PYTHON, *OPTIONS, str(script), "run", "--kind", "role", "--role", role, "--conductor", "claude", "--repo",
             str(self.project), "--brief", str(self.brief), *subject, *extra],
            env={"HOME": str(self.home), "PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"}, cwd=self.outside,
            capture_output=True, text=True, timeout=60, check=False,
        )

    def assert_accepted(self, result: subprocess.CompletedProcess, role: str) -> None:
        self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
        self.assertEqual(result.stdout.count("\n"), 1, result.stdout)
        answer = json.loads(result.stdout)
        # The seeded settings turn every AI off: the run is accepted and starts nothing.
        self.assertEqual((answer["status"], answer["role"]), ("not_run", role), answer)

    def test_ac43_each_retired_role_is_a_usage_error_naming_a_run_that_is_accepted(self) -> None:
        self.assertEqual(sorted(RETIRED_ERRORS), sorted(RETIRED))

        for role, message in RETIRED_ERRORS.items():
            with self.subTest(role=role):
                result = self.second_ai(role)

                self.assertEqual((result.returncode, result.stdout), (2, ""), result.stderr)
                self.assertEqual(result.stderr.split("\n", 1)[0], message)
                # The run the message names, word for word, is accepted.
                _, replacement, *replacing = message.split(": use ", 1)[1].split()
                self.assert_accepted(self.second_ai(replacement, *replacing), replacement)

        # Any other unknown role gets the generic message, which never repeats the value.
        for value in ("reviewer-synthetic-9d41", "Architecture-Reviewer", "security_reviewer"):
            with self.subTest(value=value):
                result = self.second_ai(value)

                self.assertEqual((result.returncode, result.stdout), (2, ""), result.stderr)
                self.assertEqual(result.stderr.split("\n", 1)[0], OUTSIDE_THE_PHASES)
                self.assertNotIn(value, result.stderr)

        self.assert_accepted(self.second_ai("ux-reviewer"), "ux-reviewer")


class PlanListsOnlyTheRemainingRolesAcceptanceTests(PhaseRunTestCase):
    """AC43: whatever AI conducts and whatever the phase lines name, `plan` never lists a retired role, Architecture and
    Review list only the remaining ones, and the readiness of a Review or Architecture phase run by another AI is ready
    with the remaining roles alone."""

    SETTINGS = {
        "Codex runs Review and Architecture": (REVIEW_LINE, ARCHITECTURE_LINE),
        "Claude on every phase": tuple(f"- {phase}: Claude, model `opus`, effort `high`" for phase in
                                       ("Analysis", "Architecture", "Design", "Implementation", "Review", "Testing")),
        "Codex on every phase": tuple(f"- {phase}: Codex, effort `high`" for phase in
                                      ("Analysis", "Architecture", "Design", "Implementation", "Review", "Testing")),
    }
    REMAINING = {"Architecture": ["architect", "architect-reviewer"], "Review": ["dev-reviewer", "ux-reviewer"]}

    def test_ac43_plan_lists_no_retired_role_for_any_conducting_ai(self) -> None:
        listed = 0

        for name, lines in self.SETTINGS.items():
            self.write_phases(*lines)

            for conductor in ("claude", "codex", "cursor", "antigravity"):
                with self.subTest(settings=name, conductor=conductor):
                    plan = self.plan(conductor)

                    self.assertIsNotNone(plan["phases"], plan)
                    self.assertFalse(set(RETIRED) & set(strings(plan)), plan)

                    for phase, entry in plan["phases"].items():
                        if "roles" not in entry:
                            continue

                        listed += 1
                        self.assertLessEqual(set(entry["roles"]), set(CURRENT_AGENTS), entry)

                        if phase in self.REMAINING:
                            self.assertEqual(entry["roles"], self.REMAINING[phase], entry)

        # Not vacuous: with Claude conducting, the two delegated phases of the first and third settings and the six
        # applied phases of the second list their roles; with Codex conducting (issue #136), its own lines are applied, the
        # two of the first settings and the six of the third; Cursor and Antigravity list none.
        self.assertEqual(listed, 18)
        self.write_phases(REVIEW_LINE, ARCHITECTURE_LINE)
        phases = self.plan("claude")["phases"]

        for phase, roles in self.REMAINING.items():
            with self.subTest(readiness=phase):
                self.assertEqual((phases[phase]["state"], phases[phase]["readiness"], phases[phase]["roles"]),
                                 ("another_ai", "ready", roles))

        self.assert_nothing_started()


class RetiredItemsTableAcceptanceTests(unittest.TestCase):
    """AC36: the seven leave the sources, the generated targets, MANAGED_ITEMS, MOVED_ITEMS and the validator's role
    lists, and enter RETIRED_ITEMS with their dist/ sources (md and toml) and, for the six that had one, their pre-0004
    source; the items retired earlier stay."""

    def test_ac36_the_retired_items_are_exactly_the_old_sources_of_the_seven_and_nothing_else_names_them(self) -> None:
        retired = common_table("RETIRED")
        family = {(source, destination) for source, destination in retired
                  if Path(destination).stem in RETIRED and destination.startswith((".claude/agents/", ".codex/agents/"))}
        expected = {*((f"claude/agents/{role}.md", f".claude/agents/{role}.md") for role in WITH_LEGACY_SOURCE),
                    *((f"dist/claude/agents/{role}.md", f".claude/agents/{role}.md") for role in RETIRED),
                    *((f"dist/codex/agents/{role}.toml", f".codex/agents/{role}.toml") for role in RETIRED)}

        self.assertEqual(family, expected)
        self.assertEqual(len([entry for entry in retired if entry in expected]), 20)
        self.assertNotIn(("claude/agents/architecture-reviewer.md", ".claude/agents/architecture-reviewer.md"), retired)
        # The items retired before issue #157 stay.
        self.assertLessEqual({("claude/agents/senior-reviewer.md", ".claude/agents/senior-reviewer.md"),
                              ("codex/skills/supervise-claude", ".codex/skills/supervise-claude")}, set(retired))

        for table in ("MANAGED", "MOVED"):
            for entry in common_table(table):
                with self.subTest(table=table, entry=entry):
                    self.assertNotIn(Path(entry[1]).stem, RETIRED)

        managed_agents = sorted(Path(entry[1]).stem for entry in common_table("MANAGED")
                                if entry[1].startswith(".claude/agents/"))
        managed_copies = sorted(Path(entry[1]).stem for entry in common_table("MANAGED")
                                if entry[1].startswith(".codex/agents/"))
        self.assertEqual(managed_agents, list(CURRENT_AGENTS))
        self.assertEqual(managed_copies, list(CURRENT_AGENTS))
        self.assertEqual(len(CURRENT_AGENTS), 14)
        self.assertFalse(set(RETIRED) & (set(validate.SOURCE_ROLES) | set(validate.READ_ONLY_ROLES)))

        for role in RETIRED:
            for rel in (f"core/agents/{role}.md", f"dist/claude/agents/{role}.md", f"dist/codex/agents/{role}.toml",
                        f"claude/agents/{role}.md"):
                with self.subTest(source=rel):
                    self.assertFalse(os.path.lexists(REPO_ROOT / rel))


if __name__ == "__main__":
    unittest.main()
