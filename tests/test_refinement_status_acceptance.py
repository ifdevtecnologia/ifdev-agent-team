"""Acceptance tests of the Refinement board status (issue #164), from its acceptance criteria: the local file and the
published comments through the extractor and the report, each in its own process (AC7, AC9 to AC11), and the
user-facing notes (AC13)."""

from __future__ import annotations

import shutil
import subprocess
import sys
import unittest

from process_metrics_support import (
    EXTRACTOR_DIR,
    REPO_ROOT,
    ExtractorTestCase,
    at,
    board,
    comment,
    header,
    invocation,
    issue,
    planning,
    transition,
)

EXTRACT = EXTRACTOR_DIR / "pm_extract.py"
REPORT = EXTRACTOR_DIR / "pm_report.py"
LANGUAGES = ("en", "pt-BR")
CHANGELOG = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
GUIDE = (REPO_ROOT / "docs/process-metrics.md").read_text(encoding="utf-8")
# What the issue row derives from the doing and to_homologation moves and the cycles; records_valid is left out on
# purpose: the two extra lines are valid records.
DERIVED = ("first_doing_at", "first_doing_source", "estimate_before_doing", "first_to_homologation_at",
           "first_to_homologation_source", "last_to_homologation_at", "last_to_homologation_source", "cycles",
           "invocations", "records_rejected", "planning_status")
PRE_DOING = (transition("refinement", at("08:00")), transition("to_do", at("09:00")))


def cycle_one(*before_doing: str) -> list[str]:
    """Cycle 1 of the issue: <before_doing> moves, then Doing at 10:00, two runs and two entries into To Homologation."""
    return [header(1), *before_doing, transition("doing", at("10:00")), invocation("dev", 1, "complete"),
            invocation("qa", 1, "ready"), transition("to_homologation", at("13:00")),
            transition("to_homologation", at("15:00"))]


class PipelineTestCase(ExtractorTestCase):
    def run_extractor(self, *issues: dict, local_blocks: tuple = ()) -> None:
        if self.out.exists():
            shutil.rmtree(self.out)

        argv = self.telemetry_argv(*issues, projects=())

        if local_blocks:
            argv += ["--local-dir", self.local(1, *local_blocks)]

        result = subprocess.run([sys.executable, "-W", "error", str(EXTRACT), *(str(arg) for arg in argv)], cwd=self.tmp,
                                capture_output=True, text=True, timeout=300, check=False)
        self.stdout = result.stdout
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def run_report(self, name: str) -> dict[str, str]:
        out = self.tmp / name
        out.mkdir()
        argv = [sys.executable, "-W", "error", str(REPORT), "--input", str(self.out), "--out", str(out), "--month", "2026-01",
                "--as-of", "2026-03-03"]
        result = subprocess.run(argv, capture_output=True, text=True, timeout=300, check=False)
        self.assertEqual((result.returncode, result.stderr), (0, ""))

        return {language: (out / f"report-2026-01.{language}.md").read_text(encoding="utf-8") for language in LANGUAGES}

    def assert_report_differs_only_in_valid_lines(self, with_moves: dict[str, str], without: dict[str, str]) -> None:
        """The two pre-Doing lines count as valid in G-P5 (7 to 9 lines) and change nothing else in either language."""
        expected = {"en": without["en"].replace("100.0% (7 of 7; N = 1)", "100.0% (9 of 9; N = 1)"),
                    "pt-BR": without["pt-BR"].replace("100.0% (7 de 7; N = 1)", "100.0% (9 de 9; N = 1)")}
        self.assertNotEqual(expected, without)
        self.maxDiff = None
        self.assertEqual(with_moves, expected)

    def issue_row(self) -> dict[str, str]:
        (row,) = self.rows("issues")

        return row


class LocalFileTests(PipelineTestCase):
    """AC7, AC9 and AC11 for the local file, the place this toolkit's own records go (mode `local`)."""

    def outputs(self, *before_doing: str, name: str) -> tuple[dict[str, str], list[dict[str, str]], dict[str, str]]:
        self.run_extractor(issue(1), local_blocks=(planning("dev", "qa"), cycle_one(*before_doing)))

        return self.issue_row(), self.rows("role_effort"), self.run_report(name)

    def test_ac9_refinement_moves_in_the_local_file_change_no_derived_time_nor_report(self) -> None:
        without, without_effort, without_report = self.outputs(name="report-without")
        with_moves, with_effort, with_report = self.outputs(*PRE_DOING, name="report-with")

        self.assertEqual(with_moves["source"], "local")
        self.assertEqual({name: with_moves[name] for name in DERIVED}, {name: without[name] for name in DERIVED})
        self.assertEqual((with_moves["first_doing_at"], with_moves["first_to_homologation_at"],
                          with_moves["last_to_homologation_at"], with_moves["records_rejected"]),
                         (at("10:00"), at("13:00"), at("15:00"), "0"))
        self.assertEqual(int(with_moves["records_valid"]), int(without["records_valid"]) + 2)
        self.assertEqual(with_effort, without_effort)
        self.assert_report_differs_only_in_valid_lines(with_report, without_report)

    def test_ac11_a_status_outside_the_vocabulary_in_the_local_file_is_one_rejected_line(self) -> None:
        without, _, _ = self.outputs(name="report-without")
        row, _, _ = self.outputs(transition("refining", at("08:00")), name="report-refining")

        self.assertEqual(row["records_rejected"], "1")
        # The rest of the block stays valid: the same valid lines as without the rejected one.
        self.assertEqual(row["records_valid"], without["records_valid"])
        self.assertEqual({name: row[name] for name in DERIVED if name != "records_rejected"},
                         {name: without[name] for name in DERIVED if name != "records_rejected"})


class PublishedCommentsTests(PipelineTestCase):
    """AC9 and AC10 for the published comments and the board events of the issue timeline together."""

    def outputs(self, comments_before: tuple, events: list[dict], name: str) -> tuple[dict[str, str], dict[str, str]]:
        plan = comment(planning("dev", "qa"), at("07:00"), 1)
        block = comment(cycle_one(*comments_before), at("15:01"), 2)
        self.run_extractor(issue(1, [plan, block], events))

        return self.issue_row(), self.run_report(name)

    def test_ac9_ac10_refinement_in_the_records_and_on_the_board_change_no_derived_time_nor_report(self) -> None:
        later = [board("Doing", at("10:30")), board("To Homologation", at("13:30"))]
        earlier = [board("Refinement", at("08:00")), board("To Do", at("09:00"))]
        without, without_report = self.outputs((), later, "report-without")
        with_moves, with_report = self.outputs(PRE_DOING, [*earlier, *later], "report-with")

        self.assertEqual({name: with_moves[name] for name in DERIVED}, {name: without[name] for name in DERIVED})
        self.assertEqual((with_moves["first_doing_at"], with_moves["first_doing_source"]),
                         (without["first_doing_at"], without["first_doing_source"]))
        self.assertEqual(with_moves["records_rejected"], "0")
        self.assert_report_differs_only_in_valid_lines(with_report, without_report)

    def test_ac10_a_board_refinement_without_a_board_doing_leaves_the_first_doing_to_the_transition(self) -> None:
        # No Doing on the board: a Refinement event taken for Doing would win over the transition at 10:00.
        without, _ = self.outputs((), [], "report-without")
        with_event, _ = self.outputs((), [board("Refinement", at("08:00"))], "report-with")

        self.assertEqual((without["first_doing_at"], without["first_doing_source"]), (at("10:00"), "transition"))
        self.assertEqual((with_event["first_doing_at"], with_event["first_doing_source"]), (at("10:00"), "transition"))


ENTRY_ANCHOR = "The `git-workflow` rule's board has a new status, Refinement"


class UserNotesTests(unittest.TestCase):
    """AC13: the changelog entry and the unambiguous sentence of the process-metrics guide."""

    def test_ac13_the_changelog_entry_describes_the_status_the_value_and_the_existing_boards(self) -> None:
        # Split into entries rather than sections, so the check still holds once a release moves the entry.
        entries = [" ".join(entry.split()) for entry in CHANGELOG.split("\n- ") if entry.startswith(ENTRY_ANCHOR)]
        self.assertEqual(len(entries), 1)

        for phrase in ("new status, Refinement, between Backlog and To Do", "`status` value `refinement`", "still in `v1`",
                       "Existing GitHub Projects need the Refinement option added to their `Status` field"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, entries[0])

    def test_ac13_the_entry_appears_once_in_the_changelog(self) -> None:
        self.assertEqual(CHANGELOG.count(ENTRY_ANCHOR), 1)

    def test_ac13_the_guide_no_longer_says_there_is_no_new_board_status(self) -> None:
        self.assertNotIn("There is no new board status.", GUIDE)
        gate = next(row for row in GUIDE.splitlines() if row.startswith("- **The gate.**"))
        self.assertTrue(gate.endswith("An issue the agent creates for the task starts in To Do. "
                                      "The estimation step adds no board status."), gate)


if __name__ == "__main__":
    unittest.main()
