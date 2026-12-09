"""The extractor's reader held to the v1 reference (AC4) and to the scenarios of test_process_metrics.py.

The scenario classes run again with their helpers replaced by the extractor, so the helpers (the rules as
the content tests state them) and the extractor (the first real reader) cannot drift apart."""

from __future__ import annotations

import re
import sys
import unittest
from unittest import mock

import test_process_metrics as helpers
from process_metrics_support import EXTRACTOR_DIR, MARKER, REPO_ROOT, at, header, planning

sys.path.insert(0, str(EXTRACTOR_DIR))

import pm_cohort  # noqa: E402
import pm_reader  # noqa: E402
import pm_records  # noqa: E402

REFERENCE = (REPO_ROOT / "core/skills/process-metrics/references/records-v1.md").read_text(encoding="utf-8")


class Kept(dict):
    """The helpers' {(kind, cycle): records} with the extractor's view it came from."""

    issue: pm_reader.IssueRecords


def record_errors(record: dict) -> list[str]:
    return [] if pm_records.is_valid(record) else ["invalid"]


def parse_line(text: str) -> tuple[dict | None, list[str]]:
    parsed = pm_records.parse_line(text)

    return dict(parsed.record) or None, [] if parsed.valid else ["invalid"]


def reconstruct(blocks: list[list[str]]) -> tuple[Kept, dict[str, int]]:
    read = pm_reader.read_blocks(
        pm_reader.Block(tuple(lines), pm_reader.COMMENT, order, at("12:00"), "octo-user") for order, lines in enumerate(blocks)
    )
    kept = Kept({(k.header["kind"], k.header.get("cycle")): k.records for k in read.kept})
    kept.issue = read

    return kept, {
        "duplicates": read.blocks_duplicate,
        "rejected": read.rejected - read.invalid_findings - read.invalid_resolutions,
        "invalid_findings": read.invalid_findings,
        "invalid_resolutions": read.invalid_resolutions,
    }


def planning_status(kept: Kept) -> dict[str, str] | str:
    if kept.issue.planning is None:
        return "no_planning"

    estimated = pm_reader.estimates(kept.issue)
    ran = {record["role"] for record in kept.issue.of_type("invocation")}
    unplanned = {role for role in ran if pm_reader.planned_value(role, estimated) == "unplanned"}

    return {**dict.fromkeys(unplanned, "unplanned"),
            **dict.fromkeys(pm_reader.not_run(estimated, ran), "planned_not_run")}


def final_resolutions(kept: Kept) -> dict[str, str]:
    return {key: record["resolution"] for key, record in pm_reader.final_resolutions(kept.issue).items()}


def unresolved(kept: Kept) -> set[str]:
    return {record["id"] for record in kept.issue.of_type("finding")} - set(final_resolutions(kept))


def count_test_bugs(kept: Kept) -> tuple[int, int]:
    keys = {record["root_cause_key"] for record in kept.issue.of_type("finding") if record["test_bug"]}

    return len(keys), len(set(pm_reader.recurrent_findings(kept.issue).values()))


def first_doing(board_doing: list[str], kept: dict) -> str | None:
    records = kept.issue if isinstance(kept, Kept) else pm_reader.IssueRecords()

    return pm_reader.first_doing([pm_reader.BoardEvent(moment, "Doing", "b") for moment in board_doing], records).at


def estimated_late(created_at: str | None, doing_at: str | None) -> bool | None:
    before = pm_reader.estimated_before(created_at, doing_at)

    return None if before is None else not before


def reader_order(sources: list[tuple]) -> list[list[str]]:
    blocks = [pm_reader.Block(tuple(lines), source, order, created) for source, created, order, lines in sources]

    return [list(block.lines) for block in sorted(blocks, key=pm_reader.precedence)]


def local_file_blocks(text: str) -> list[list[str]]:
    return [list(block.lines) for block in pm_reader.local_blocks(text)]


ADAPTERS = {
    "record_errors": record_errors,
    "parse_line": parse_line,
    "reconstruct": reconstruct,
    "planning_status": planning_status,
    "planned_estimates": lambda kept: pm_reader.estimates(kept.issue),
    "final_resolutions": final_resolutions,
    "unresolved": unresolved,
    "count_test_bugs": count_test_bugs,
    "earliest_doing": lambda kept: first_doing([], kept),
    "first_doing": first_doing,
    "estimated_late": estimated_late,
    "reader_order": reader_order,
    "local_file_blocks": local_file_blocks,
}


class OnExtractor:
    """Runs an existing scenario class on the extractor instead of the test helpers."""

    def setUp(self) -> None:
        patcher = mock.patch.multiple(helpers, **ADAPTERS)
        patcher.start()
        self.addCleanup(patcher.stop)
        super().setUp()


class RecordRulesOnExtractor(OnExtractor, helpers.RecordRulesTest):
    pass


class FindingRulesOnExtractor(OnExtractor, helpers.FindingRulesTest):
    pass


class EstimateRulesOnExtractor(OnExtractor, helpers.EstimateRulesTest):
    pass


class ResolutionReaderOnExtractor(OnExtractor, helpers.ResolutionReaderTest):
    pass


class PlanningReaderOnExtractor(OnExtractor, helpers.PlanningReaderTest):
    pass


class ReaderSequenceOnExtractor(OnExtractor, helpers.ReaderSequenceTest):
    pass


class LocalFileExampleOnExtractor(OnExtractor, helpers.LocalFileExampleTest):
    pass


class VocabularyTests(unittest.TestCase):
    """AC4: the extractor's tables equal the reference's lists, table and bounds."""

    def listed(self, name: str) -> tuple[str, ...]:
        text = next(row for row in REFERENCE.splitlines() if row.startswith(f"- `{name}`:"))

        # Only the list itself: an explanation may follow the first period.
        return tuple(re.findall(r"`([a-z_-]+)`", text.split(":", 1)[1].split(".", 1)[0]))

    def test_ac4_vocabularies_match_the_reference(self) -> None:
        for name, values in pm_records.VOCABULARIES.items():
            with self.subTest(name=name):
                self.assertEqual(self.listed(name), values)

    def test_ac4_verdicts_and_kinds_match_the_reference(self) -> None:
        lines = REFERENCE.splitlines()
        start = lines.index("- `verdict`, by role:")
        found = {}

        for row in lines[start + 1:start + 4]:
            roles, values = row.split(":", 1)
            found.update(dict.fromkeys(re.findall(r"`([a-z-]+)`", roles), tuple(re.findall(r"`([a-z_]+)`", values))))

        self.assertEqual(found, pm_records.VERDICTS)
        self.assertIn("  - every other role: `none`.", lines)
        self.assertEqual(pm_records.OTHER_VERDICTS, ("none",))
        self.assertIn("  - `block`: `planning`, `cycle`;", lines)
        self.assertEqual(tuple(pm_records.BLOCK_FIELDS), ("planning", "cycle"))
        self.assertIn("  - `finding`: `defect`, `improvement`.", lines)
        self.assertEqual(pm_records.FINDING_KINDS, ("defect", "improvement"))

    def test_ac4_fields_match_the_record_table(self) -> None:
        table = {}

        for row in helpers.TABLE_ROW.finditer(REFERENCE):
            table[row["rec"]] = tuple(set(re.findall(r"`([a-z_]+)`", row[name])) for name in ("required", "optional"))

        # The table's own header row.
        del table["rec"]
        self.assertEqual(table, {rec: (set(s.required), set(s.optional)) for rec, s in pm_records.SPECS.items()})

    def test_ac4_numeric_bounds_are_the_stated_ones(self) -> None:
        for text in (
            "`cycle`, wherever it appears (`block`, `invocation`, `finding`), is an integer from 1 to 1000",
            "(integers, 0 to 1000)",
            "`estimate_tokens` integer from 1 to 100000000",
            "`estimate_min` (active AI minutes) > 0 and at most 10080",
            "`estimate_usd_eq` > 0 and at most 10000",
            "`duration_min` (> 0, at most 10080)",
        ):
            self.assertIn(text, REFERENCE)

        self.assertEqual(pm_records.INTEGERS, {name: spec[1:] for name, spec in helpers.NUMBERS.items() if spec[0]})
        self.assertEqual(pm_records.DECIMALS, {name: spec[2] for name, spec in helpers.NUMBERS.items() if not spec[0]})

    def test_ac4_bounds_are_enforced_at_the_edges(self) -> None:
        base = {"rec": "estimate", "role": "dev", "estimate_min": 1, "estimate_usd_eq": 1, "estimate_tokens": 1}

        for name, accepted, refused in (
            ("estimate_tokens", (1, 100_000_000), (0, 100_000_001, 1.0, True)),
            ("estimate_min", (0.001, 10080), (0, 10080.01, True, -1)),
            ("estimate_usd_eq", (0.0000001, 10000), (0, 10000.5)),
        ):
            for value in accepted:
                self.assertTrue(pm_records.is_valid({**base, name: value}), (name, value))

            for value in refused:
                self.assertFalse(pm_records.is_valid({**base, name: value}), (name, value))

    def test_ac4_example_lines_are_accepted_and_only_misplaced_in_a_block(self) -> None:
        examples = helpers.fenced(REFERENCE, "jsonl")
        self.assertTrue(examples)

        for text in examples:
            with self.subTest(line=text):
                self.assertTrue(pm_records.parse_line(text).valid)

        # As one cycle 2 block: the second header, the estimates, the blocked estimate, the vote and the story points
        # are misplaced.
        kept, counts = reconstruct([examples])
        self.assertEqual(counts["rejected"], 6)
        self.assertEqual(len(kept[("cycle", 2)]), len(examples) - 7)

    def test_marker_is_the_published_one(self) -> None:
        self.assertEqual(pm_reader.MARKER, MARKER)
        self.assertIn(f"`{MARKER}`", REFERENCE)


class LineTests(unittest.TestCase):
    """AC8: a line is strict JSON under the v1 rules, or rejected."""

    VALID = '{"rec":"transition","status":"doing","at":"2026-01-05T15:00:00Z"}'
    COUNT = ('{"rec":"invocation","role":"qa","cycle":1,"verdict":"ready","checks_run":%s,"checks_blocked":0,'
             '"dev_by_main":false}')

    def test_ac8_valid_lines(self) -> None:
        for text in (self.VALID, f"  {self.VALID}\t", f"{self.VALID}\r", self.COUNT % "0"):
            self.assertTrue(pm_records.parse_line(text).valid, text)

    def test_ac8_rejected_lines(self) -> None:
        cases = {
            "duplicate key": self.VALID.replace('"status"', '"rec":"transition","status"'),
            "unknown key": self.VALID.replace("}", ',"note":"x"}'),
            "nested object": self.VALID.replace('"doing"', '{"a":1}'),
            "nested array": self.VALID.replace('"doing"', '["doing"]'),
            "null": self.VALID.replace('"doing"', "null"),
            "backslash": self.VALID.replace("doing", "do\\u0069ng"),
            "NaN": self.COUNT % "NaN",
            "Infinity": self.COUNT % "-Infinity",
            "fraction in an integer": self.COUNT % "1.0",
            "exponent in an integer": self.COUNT % "1e2",
            "boolean as number": self.COUNT % "true",
            "text as number": self.COUNT % '"1"',
            "oversized": self.COUNT % ("9" * 5000),
            "out of bounds": self.COUNT % "1001",
            "number as boolean": (self.COUNT % "1").replace("false", "0"),
            "unhashable rec": '{"rec":["block"]}',
            "no rec": "{}",
            "array": "[]",
            "deep nesting": "[" * 100_000,
            "trailing data": self.VALID + " x",
            "comma": self.VALID + ",",
            "byte order mark": "﻿" + self.VALID,
            "next line character": self.VALID + "\x85",
            "line separator": self.VALID + " " + self.VALID,
            "impossible date": self.VALID.replace("01-05", "13-45"),
            "offset": self.VALID.replace("00Z", "00+00:00"),
            "other digits": self.VALID.replace("2026", "٢٠٢٦"),
            "infinite decimal": ('{"rec":"estimate","role":"dev","estimate_min":1e400,"estimate_usd_eq":1,'
                                 '"estimate_tokens":1}'),
        }

        for name, text in cases.items():
            with self.subTest(case=name):
                self.assertFalse(pm_records.parse_line(text).valid)


class BlockTests(unittest.TestCase):
    def test_ac5_layout_accepts_crlf_and_trailing_whitespace_only(self) -> None:
        exact = f"{MARKER}\n```jsonl\n{header(1)}\n\n```"

        for text in (exact, exact + "\n\n  ", exact.replace("\n", "\r\n")):
            self.assertEqual(pm_reader.comment_lines(text), [header(1)])

    def test_ac6_other_layouts_are_dropped_whole(self) -> None:
        exact = f"{MARKER}\n```jsonl\n{header(1)}\n```"

        for text in (
            MARKER,
            exact + "\nprose",
            exact.replace(MARKER, MARKER + "\nprose"),
            exact.replace(MARKER, MARKER + " "),
            exact.replace("```jsonl", "```json"),
            exact.replace("\n```", "", 1),
            exact + "\n```jsonl\n" + header(2) + "\n```",
            exact + "\n\n" + exact,
            exact[:-3],
            exact.replace("```jsonl\n" + header(1), header(1)),
            f"{MARKER}\n```jsonl\n{header(1)}\n  ```\nprose\n```",
            f"{MARKER}\n```jsonl\n```",
            f"{MARKER}\n```jsonl\n\n```",
        ):
            with self.subTest(text=text):
                self.assertIsNone(pm_reader.comment_lines(text))

    def test_ac9_an_invalid_header_rejects_its_block_only(self) -> None:
        body = helpers.ReaderSequenceTest.BLOCKS[1]

        for first in ('{"rec":"block","kind":"cycle"}', '{"rec":"block","kind":"cycle","cycle":1,"cycle":1}', body[1]):
            with self.subTest(header=first):
                kept, counts = reconstruct([[first, *body[1:]], planning("dev")])
                self.assertEqual(list(kept), [("planning", None)])
                self.assertEqual(counts["rejected"], len(body))

    def test_ac9_second_header_other_cycle_and_misplaced_lines_are_rejected(self) -> None:
        body = helpers.ReaderSequenceTest.BLOCKS[1]
        other_cycle = [text.replace('"cycle":1', '"cycle":2') for text in body[1:3]]
        kept, counts = reconstruct([[*body, header(2), *other_cycle, planning("qa")[1]]])
        self.assertEqual((list(kept), counts["rejected"]), ([("cycle", 1)], 4))
        self.assertEqual(len(kept[("cycle", 1)]), len(body) - 1)

        kept, counts = reconstruct([[*planning("dev"), body[3], body[4]]])
        self.assertEqual((len(kept[("planning", None)]), counts["rejected"]), (1, 2))

    def test_a_broken_local_header_never_joins_the_block_before_it(self) -> None:
        first, second = helpers.ReaderSequenceTest.BLOCKS[1], helpers.ReaderSequenceTest.BLOCKS[2]

        for broken in ('{"rec":"block","kind":"cycle","cycle":2,"cycle":2}', '{"rec":"block","kind'):
            with self.subTest(header=broken):
                blocks = pm_reader.local_blocks("\n".join([*first, "", broken, *second[1:]]))
                read = pm_reader.read_blocks(blocks)
                self.assertEqual([list(block.lines) for block in blocks], [first, [broken, *second[1:]]])
                self.assertEqual((len(read.cycles), read.headerless_lines), (1, len(second)))

    def test_lines_before_the_first_local_header_are_rejected(self) -> None:
        body = helpers.ReaderSequenceTest.BLOCKS[1]
        read = pm_reader.read_blocks(pm_reader.local_blocks("\n".join([body[1], *body])))
        self.assertEqual((read.headerless_lines, read.valid), (1, len(body) - 1))

    def test_ac22_coverage_counts_the_lines_of_kept_blocks(self) -> None:
        body = helpers.ReaderSequenceTest.BLOCKS[1]
        kept, _ = reconstruct([[*body, "not json"], ["no header"]])
        self.assertEqual((kept.issue.coverage, kept.issue.rejected), (4 / 5, 2))
        self.assertIsNone(reconstruct([[header(1)]])[0].issue.coverage)


class PairedReviewerVocabularyTests(unittest.TestCase):
    """Issue #148 AC44 (decision record 0011, decision 10): the records accept the generated reviewers additively, in
    v1: `dev-reviewer` as a reviewer role and `architect-reviewer` with the verdict `none`."""

    @staticmethod
    def invocation(role: str, verdict: str) -> dict:
        return {"rec": "invocation", "role": role, "cycle": 1, "verdict": verdict, "checks_run": 0, "checks_blocked": 0,
                "dev_by_main": False}

    @staticmethod
    def finding(role: str, **extra: object) -> dict:
        return {"rec": "finding", "role": role, "cycle": 1, "id": "F1", "kind": "defect", "severity": "medium",
                "test_bug": False, **extra}

    @staticmethod
    def estimate(role: str) -> dict:
        return {"rec": "estimate", "role": role, "estimate_min": 10, "estimate_usd_eq": 0.5, "estimate_tokens": 20000}

    def test_ac44_the_dev_reviewer_is_a_reviewer_role_with_findings_and_estimates(self) -> None:
        role = "dev-reviewer"

        for verdict in ("findings", "no_findings"):
            with self.subTest(verdict=verdict):
                self.assertTrue(pm_records.is_valid(self.invocation(role, verdict)))

        for verdict in ("none", "complete", "ready"):
            with self.subTest(refused=verdict):
                self.assertFalse(pm_records.is_valid(self.invocation(role, verdict)))

        self.assertTrue(pm_records.is_valid(self.finding(role)))
        self.assertTrue(pm_records.is_valid(self.finding(role, kind="improvement", severity="low")))
        # Only `qa` records test bugs.
        test_bug = self.finding(role, test_bug=True, **{"class": "main"}, evidence="failing_test", root_cause_key="RC1",
                                classified_by="qa")
        self.assertFalse(pm_records.is_valid(test_bug))
        self.assertTrue(pm_records.is_valid(self.estimate(role)))
        self.assertTrue(pm_records.is_valid({"rec": "points", "role": role, "points": 5}))
        self.assertTrue(pm_records.is_valid({"rec": "estimate_blocked", "role": role, "blocked_reason": "too_large"}))
        self.assertEqual(pm_reader.planned_value(role, []), "unplanned")
        self.assertEqual(pm_reader.planned_value(role, [role]), "planned")
        self.assertEqual(pm_reader.not_run([role, "reviewer"], ["reviewer"]), {role})

    def test_ac44_the_architect_reviewer_takes_only_the_verdict_none(self) -> None:
        role = "architect-reviewer"

        self.assertTrue(pm_records.is_valid(self.invocation(role, "none")))

        for verdict in ("findings", "no_findings", "complete", "ready"):
            with self.subTest(refused=verdict):
                self.assertFalse(pm_records.is_valid(self.invocation(role, verdict)))

        for name, record in {
            "finding": self.finding(role),
            "estimate": self.estimate(role),
            "points": {"rec": "points", "role": role, "points": 3},
            "estimate_blocked": {"rec": "estimate_blocked", "role": role, "blocked_reason": "too_large"},
        }.items():
            with self.subTest(refused=name):
                self.assertFalse(pm_records.is_valid(record))

        self.assertIsNone(pm_reader.planned_value(role, []))

    def test_ac44_the_earlier_values_stay_valid(self) -> None:
        for role in ("reviewer", "security-reviewer", "api-reviewer", "privacy-reviewer", "db-reviewer",
                     "performance-reviewer", "ux-reviewer"):
            with self.subTest(role=role):
                self.assertTrue(pm_records.is_valid(self.invocation(role, "findings")))
                self.assertTrue(pm_records.is_valid(self.finding(role)))
                self.assertTrue(pm_records.is_valid(self.estimate(role)))

        for role in ("architecture-reviewer", "architect", "analyst"):
            with self.subTest(role=role):
                self.assertTrue(pm_records.is_valid(self.invocation(role, "none")))

    def test_ac44_the_format_stays_v1(self) -> None:
        evolution = " ".join(REFERENCE.split("## Evolution", 1)[1].split())

        self.assertEqual(pm_reader.MARKER, "<!-- process-metrics v1 -->")
        self.assertIn("`dev-reviewer` and `architect-reviewer`, the reviewers generated from the `dev` and `architect` "
                      "roles, are new `role` values, so they kept `v1`", evolution)
        self.assertIn("The earlier values stay valid.", evolution)

    def test_ac44_the_dev_reviewer_findings_are_of_the_reviewer_origin(self) -> None:
        # The specialized origin keeps the reviewers the `dev-reviewer` replaces, for the findings recorded before it, and
        # the `ux-reviewer`, which still raises findings there until its own pair.
        self.assertEqual(pm_cohort.ORIGINS["reviewer"], ("reviewer", "dev-reviewer"))
        self.assertEqual(set(pm_cohort.ORIGINS["specialized"]),
                         {"ux-reviewer", "security-reviewer", "api-reviewer", "privacy-reviewer", "db-reviewer",
                          "performance-reviewer"})
        self.assertEqual(pm_cohort.ORIGINS["qa"], ("qa",))
        self.assertEqual(sorted(role for roles in pm_cohort.ORIGINS.values() for role in roles),
                         sorted(pm_records.FINDING_ROLES))


if __name__ == "__main__":
    unittest.main()
