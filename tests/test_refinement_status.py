"""The Refinement board status (issue #164): the git-workflow rule, the `refinement` value of the v1 records and
the readers that must derive the same times with it."""

from __future__ import annotations

import re
import sys
import unittest

from process_metrics_support import (
    EXTRACTOR_DIR,
    MARKER,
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
from test_process_metrics import GIT_WORKFLOW_BULLET

sys.path.insert(0, str(EXTRACTOR_DIR))
sys.path.insert(0, str(REPO_ROOT / "benchmark"))

import pm_records  # noqa: E402
from bench.isolate import INSTRUMENT_EDITS  # noqa: E402

RULE = (REPO_ROOT / "core/rules/git-workflow.md").read_text(encoding="utf-8")
CODEX = (REPO_ROOT / "dist/codex/AGENTS.md").read_text(encoding="utf-8")
REFERENCE = (REPO_ROOT / "core/skills/process-metrics/references/records-v1.md").read_text(encoding="utf-8")
# The other eleven rows of the status table, as they were before Refinement.
EARLIER_ROWS = (
    "| Backlog | Captured, not yet prioritized or refined |",
    "| To Do | Prioritized and refined, with acceptance criteria; ready to start |",
    "| Doing | Being implemented on a task branch |",
    "| Review | Independent review of the diff: the Reviewer, once per review skill that applies |",
    "| To Tests | No material review findings left; waiting for QA |",
    "| Testing | QA verifies against the acceptance criteria, then the pull request's checks run |",
    "| To Homologation | Verified; pull request open for human review and merge, waiting for a preview or staging, "
    "or, for a task without a pull request, its result waiting for the user's confirmation |",
    "| Homologation | Available (preview or staging) for the user or client to validate |",
    "| To Deploy | Merged and approved in homologation; waiting for an authorized deployment |",
    "| Done | Deployed, merged when there is nothing to deploy, or, for a task without a pull request, its result "
    "confirmed by the user |",
    "| Canceled | Discarded; will not be done |",
)
ROLE_NAMES = ("analyst", "architect", "designer", "dev", "qa", "reviewer", "po", "ux", "main agent")
NEW_SENTENCES = (
    "Taking an item out of Backlog is a prioritization decision for the user: to Refinement when its requirements, "
    "technical decisions or design still have to be defined, or straight to To Do when it is already refined.",
    "The user's request to refine an item authorizes the main agent to move it from Refinement to To Do once its "
    "acceptance criteria and decisions are confirmed, without asking again for that move and whether or not delivery "
    "is authorized; while a blocking question waits for the user, the item stays in Refinement.",
    "On a board whose `Status` field has no Refinement option, the agent reports it, proposes adding the option "
    "(which needs explicit authorization) and continues without that move.",
)


def table_rows(text: str) -> list[str]:
    start = text.index("| Status | Meaning |")
    rows = []

    for row in text[start:].splitlines()[2:]:
        if not row.startswith("|"):
            break

        rows.append(row)

    return rows


def listed_statuses() -> tuple[str, ...]:
    text = next(row for row in REFERENCE.splitlines() if row.startswith("- `status`:"))

    return tuple(re.findall(r"`([a-z_]+)`", text.split(":", 1)[1].split(".", 1)[0]))


class RuleTests(unittest.TestCase):
    """AC1 to AC6 and AC12: the git-workflow rule and its generated copy."""

    def test_ac1_refinement_row_sits_between_backlog_and_to_do(self) -> None:
        rows = table_rows(RULE)
        self.assertEqual(len(rows), 12)
        self.assertTrue(rows[1].startswith("| Refinement | "), rows[1])
        self.assertEqual(tuple(rows[:1] + rows[2:]), EARLIER_ROWS)

    def test_ac1_refinement_meaning_names_no_role(self) -> None:
        meaning = table_rows(RULE)[1].split("|")[2].lower()

        for name in ROLE_NAMES:
            with self.subTest(role=name):
                self.assertIsNone(re.search(rf"\b{name}\b", meaning))

    def test_ac2_to_ac6_moves_are_stated(self) -> None:
        for sentence in NEW_SENTENCES:
            with self.subTest(sentence=sentence[:40]):
                self.assertEqual(RULE.count(sentence), 1)

    def test_refinement_move_does_not_depend_on_delivery_authorization(self) -> None:
        bullets = [row for row in RULE.splitlines() if row.startswith("- ")]
        (refinement,) = [row for row in bullets if "Refinement" in row]
        self.assertTrue(refinement.startswith("- Taking an item out of Backlog"), refinement)
        self.assertIn("whether or not delivery is authorized", refinement)
        self.assertNotIn("authorizes delivery", refinement)
        (delivery,) = [row for row in bullets if row.startswith("- When the task or an adopted workflow authorizes delivery, the main agent")]
        self.assertTrue(delivery.endswith("without asking again for each move."), delivery)

    def test_old_backlog_sentence_is_gone(self) -> None:
        self.assertNotIn("Moving an item from Backlog to To Do", RULE)

    def test_ac12_generated_copy_carries_the_new_text(self) -> None:
        for text in (*NEW_SENTENCES, table_rows(RULE)[1]):
            with self.subTest(text=text[:40]):
                self.assertIn(text, CODEX)

    def test_ac12_one_process_metrics_bullet_unchanged(self) -> None:
        citing = [row for row in RULE.splitlines() if "process-metrics" in row]
        self.assertEqual(citing, [GIT_WORKFLOW_BULLET])

    def test_ac12_benchmark_isolation_still_removes_one_bullet(self) -> None:
        (pattern,) = [fragment for rel, rule, fragment in INSTRUMENT_EDITS if rel.endswith("git-workflow.md")]
        stripped, count = pattern.subn("", RULE)
        self.assertEqual(count, 1)
        self.assertNotIn("process-metrics", stripped)


class VocabularyTests(unittest.TestCase):
    """AC7, AC8 and AC11: the `refinement` value in the reader and in the reference."""

    LINE = '{"rec":"transition","status":"%s","at":"2026-01-05T08:00:00Z"}'

    def test_ac7_refinement_transition_is_accepted(self) -> None:
        self.assertTrue(pm_records.parse_line(self.LINE % "refinement").valid)

    def test_ac7_reader_and_reference_list_it_between_backlog_and_to_do(self) -> None:
        statuses = pm_records.VOCABULARIES["status"]
        self.assertEqual(listed_statuses(), statuses)
        self.assertEqual(statuses[:3], ("backlog", "refinement", "to_do"))

    def test_ac8_evolution_states_an_additive_v1_value(self) -> None:
        evolution = REFERENCE[REFERENCE.index("## Evolution"):]
        (bullet,) = [row for row in evolution.splitlines() if row.startswith("- `refinement`")]

        for phrase in ("new `status` value", "kept `v1`", f"`{MARKER}`", "counts its transition lines as rejected",
                       "No time the readers derive changes",
                       "from Doing to the first entry into To Homologation"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, bullet)

    def test_ac8_marker_stays_v1(self) -> None:
        self.assertEqual(MARKER, "<!-- process-metrics v1 -->")
        self.assertIn(f"`{MARKER}`", REFERENCE)

    def test_ac11_values_outside_the_vocabulary_stay_rejected(self) -> None:
        for value in ("refining", "Refinement", "to-do", ""):
            with self.subTest(value=value):
                self.assertFalse(pm_records.parse_line(self.LINE % value).valid)


class ReaderTests(ExtractorTestCase):
    """AC9 to AC11: the extractor derives the same times with Refinement moves."""

    PLAN = comment(planning("dev"), at("07:00"), 1)
    REST = (transition("doing", at("10:00")), invocation("dev", 1, "complete"), invocation("qa", 1, "ready"),
            transition("to_homologation", at("13:00")), transition("to_homologation", at("15:00")))
    TIMES = ("first_doing_at", "first_doing_source", "estimate_before_doing", "first_to_homologation_at",
             "first_to_homologation_source", "last_to_homologation_at", "last_to_homologation_source", "cycles",
             "invocations", "records_rejected")

    def extracted(self, *lines: str, events: list[dict] = ()) -> tuple[dict[str, str], list[dict[str, str]]]:
        block = comment([header(1), *lines], at("15:01"), 2)
        self.extract(issue(1, [self.PLAN, block], list(events)))

        return self.rows("issues")[0], self.rows("role_effort")

    def test_ac9_refinement_and_to_do_before_doing_change_no_derived_time(self) -> None:
        moves = (transition("refinement", at("08:00")), transition("to_do", at("09:00")))
        without, without_effort = self.extracted(*self.REST)
        with_moves, with_effort = self.extracted(*moves, *self.REST)
        self.assertEqual({name: with_moves[name] for name in self.TIMES}, {name: without[name] for name in self.TIMES})
        self.assertEqual(with_effort, without_effort)
        self.assertEqual((with_moves["first_doing_at"], with_moves["first_to_homologation_at"],
                          with_moves["last_to_homologation_at"], with_moves["records_rejected"]),
                         (at("10:00"), at("13:00"), at("15:00"), "0"))
        self.assertEqual(int(with_moves["records_valid"]), int(without["records_valid"]) + 2)

    def test_ac10_board_refinement_event_does_not_touch_the_first_doing(self) -> None:
        refinement = board("Refinement", at("08:00"))

        for events in ([board("Doing", at("10:30"))], []):
            with self.subTest(board_doing=bool(events)):
                without, _ = self.extracted(*self.REST, events=events)
                with_event, _ = self.extracted(*self.REST, events=[refinement, *events])
                names = ("first_doing_at", "first_doing_source")
                self.assertEqual([with_event[name] for name in names], [without[name] for name in names])

    def test_ac11_an_unknown_status_is_rejected_and_the_block_kept(self) -> None:
        row, _ = self.extracted(transition("refining", at("08:00")), *self.REST)
        self.assertEqual((row["records_rejected"], row["first_doing_at"], row["invocations"]), ("1", at("10:00"), "2"))


if __name__ == "__main__":
    unittest.main()
