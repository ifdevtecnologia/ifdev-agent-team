"""QA acceptance tests of the reviewer of the `architect`'s proposal (issue #118), written from its acceptance criteria:
the generated agents of both targets, the installed managed items and the process-metrics records of the role, through
the real installer and the real extractor in their own processes. Issue #157 retired the `architecture-reviewer` for the
`architect-reviewer` of issue #144, which these tests follow. Installs use a temporary HOME passed only to the
subprocesses; process-metrics inputs are synthetic files in temporary directories."""

from __future__ import annotations

import os
import re
import sys
import unittest

from process_metrics_support import (
    REPO_ROOT,
    at,
    board,
    comment,
    estimate,
    finding,
    header,
    invocation,
    issue,
    line,
    page,
)
from test_codex_target import CodexTestCase
from test_install import snapshot
from test_process_metrics_extract_acceptance import CommandTestCase
from test_process_metrics_telemetry_acceptance import TelemetryCommandTestCase

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_targets  # noqa: E402

ROLE = "architect-reviewer"
CLAUDE_REL = f".claude/agents/{ROLE}.md"
CODEX_REL = f".codex/agents/{ROLE}.toml"
CLAUDE_SOURCE = f"dist/claude/agents/{ROLE}.md"
CODEX_SOURCE = f"dist/codex/agents/{ROLE}.toml"
DOING = board("Doing", at("09:30"))
UNITS = ["", "one", "two", "three", "four", "five", "six", "seven", "eight", "nine", "ten", "eleven", "twelve",
         "thirteen", "fourteen", "fifteen", "sixteen", "seventeen", "eighteen", "nineteen"]
TENS = {"twenty": 20, "thirty": 30, "forty": 40, "fifty": 50, "sixty": 60, "seventy": 70, "eighty": 80, "ninety": 90}


def number_from_words(words: str) -> int:
    """The value of an English number below one hundred written in words, such as "thirty-seven"."""
    tens, hyphen, unit = words.partition("-")

    if tens in TENS and (not hyphen or unit in UNITS[1:10]):
        return TENS[tens] + UNITS.index(unit)

    if not unit and words in UNITS[1:]:
        return UNITS.index(words)

    raise ValueError(f"not a number in words below one hundred: {words!r}")


class GeneratedAgentTests(unittest.TestCase):
    """AC1 and AC4: the committed agents of both targets are exactly what the builder makes from the neutral source."""

    def test_ac4_the_claude_and_codex_agents_match_their_source(self) -> None:
        expected = build_targets.expected_files(REPO_ROOT)

        for rel in (CLAUDE_SOURCE, CODEX_SOURCE):
            with self.subTest(agent=rel):
                self.assertIn(rel, expected)
                self.assertEqual((REPO_ROOT / rel).read_text(encoding="utf-8"), expected[rel])


class InstalledAgentTests(CodexTestCase):
    """AC5: the new managed items reach a machine through the real installer, idempotently, and leave with it."""

    def assert_installed(self) -> None:
        claude = self.home / CLAUDE_REL
        codex = self.home / CODEX_REL

        self.assertTrue(claude.is_symlink())
        self.assertEqual(os.readlink(claude), str(self.repo_real / CLAUDE_SOURCE))
        self.assertFalse(codex.is_symlink())
        self.assertEqual(codex.read_bytes(), (self.repo / CODEX_SOURCE).read_bytes())

    def test_ac5_installing_both_targets_adds_the_role_and_a_rerun_changes_nothing(self) -> None:
        self.install("--target", "all")
        self.assert_installed()
        before = snapshot(self.home)

        rerun = self.install("--target", "all")

        self.assertEqual(re.findall(r"done: (\d+) linked, (\d+) copied, (\d+) backed up", rerun.stdout),
                         [("0", "0", "0")])
        self.assertEqual(snapshot(self.home), before)
        self.assert_installed()

    def test_ac5_rerunning_the_installer_upgrades_a_machine_installed_without_the_role(self) -> None:
        self.install("--target", "all")
        (self.home / CLAUDE_REL).unlink()
        (self.home / CODEX_REL).unlink()

        # Without --target, the installer reinstalls the recorded targets, the way an upgrade is documented.
        upgrade = self.run_script("install.sh")

        self.assert_ok(upgrade)
        self.assertEqual(re.findall(r"done: (\d+) linked, (\d+) copied, 0 backed up", upgrade.stdout),
                         [("1", "1")])
        self.assert_installed()

    def test_ac5_uninstalling_both_targets_removes_the_role(self) -> None:
        self.install("--target", "all")

        self.assert_ok(self.run_script("uninstall.sh", "--target", "all"))

        self.assert_absent(self.home / CLAUDE_REL)
        self.assert_absent(self.home / CODEX_REL)

    def test_ac5_the_installer_help_states_the_counts_it_installs(self) -> None:
        claude = self.install("--target", "claude")
        (claude_links,) = re.findall(r"(\d+) linked", claude.stdout)
        self.assert_ok(self.run_script("uninstall.sh", "--target", "claude"))
        codex = self.install("--target", "codex")
        codex_links, codex_copies = re.search(r"(\d+) linked, (\d+) copied", codex.stdout).groups()
        usage = " ".join(self.run_script("install.sh", "--help").stdout.split())

        stated = re.search(r"\(claude: ([a-z-]+) items .*?; codex: ([a-z-]+) items .*?The ([a-z-]+) Codex custom agents",
                           usage)
        self.assertIsNotNone(stated, usage)
        self.assertEqual([number_from_words(word) for word in stated.groups()],
                         [int(claude_links), int(codex_links) + int(codex_copies), int(codex_copies)])


def role_invocation(verdict: str, cycle: int = 1) -> str:
    return invocation(ROLE, cycle, verdict)


def rejected_records() -> list[str]:
    """Every record the role must not write: estimates, findings and a verdict other than `none`."""
    return [
        role_invocation("findings"),
        role_invocation("approved"),
        finding("F1", 1, ROLE, "improvement"),
        estimate(ROLE),
        line(rec="estimate_blocked", role=ROLE, blocked_reason="too_large"),
    ]


class ExtractedRecordTests(CommandTestCase):
    """AC6: the extractor accepts the role's invocation with the verdict `none` and rejects its estimates and
    findings, from a local file and from an issue comment alike."""

    def assert_counted(self, row: dict[str, str]) -> None:
        # The invocation with the verdict `none` is the only valid record; the five forbidden ones are each rejected.
        self.assertEqual((row["records_valid"], row["records_rejected"], row["invocations"]), ("1", "5", "1"))
        self.assertEqual({row["role"] for row in self.rows("role_effort")}, {ROLE})
        self.assertEqual(self.rows("findings"), [])

    def test_ac6_a_local_file_keeps_only_the_invocation_with_the_verdict_none(self) -> None:
        local = self.local(1, [header(1), role_invocation("none"), *rejected_records()])

        self.extract(issue(1, events=[DOING]), local_dir=local)

        self.assert_counted(self.row(1))

    def test_ac6_an_issue_comment_keeps_only_the_invocation_with_the_verdict_none(self) -> None:
        self.extract(issue(1, [comment([header(1), role_invocation("none"), *rejected_records()], at("11:00"))], [DOING]))

        self.assert_counted(self.row(1))

    def test_ac6_the_role_runs_beside_the_architect_without_a_planned_estimate(self) -> None:
        records = [header(1), invocation("architect", 1, "none"), role_invocation("none")]

        self.assertEqual(self.run_pages([page([issue(1, [comment(records, at("11:00"))], [DOING])])]), 0, self.stderr)

        effort = {row["role"]: row for row in self.rows("role_effort")}
        self.assertEqual(set(effort), {"architect", ROLE})
        self.assertEqual((effort[ROLE]["cycle"], effort[ROLE]["invocations"], effort[ROLE]["estimate_min"],
                          effort[ROLE]["planned"]), ("1", "1", "", ""))


class TranscriptRoleTests(TelemetryCommandTestCase):
    """AC6: a transcript of the role, linked by its issue line, is measured as the role and not as `other`."""

    def test_ac6_a_linked_transcript_of_the_role_is_measured_as_the_role(self) -> None:
        self.linked("archrev", "10:00", "10:04", ROLE)

        effort = self.effort(issue(1, [comment([header(1), role_invocation("none")], at("11:00"))], [DOING]))

        self.assertIn((ROLE, "1", "execution"), effort)
        self.assertNotIn("other", {role for role, _, _ in effort})
        self.assertEqual(effort[ROLE, "1", "execution"]["source"], "transcript")


if __name__ == "__main__":
    unittest.main()
