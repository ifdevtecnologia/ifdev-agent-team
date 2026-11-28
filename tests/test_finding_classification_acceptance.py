"""QA acceptance tests for issue #81, finding classification in the process-metrics instrument.

Each test is named after the acceptance criterion it proves (AC1 to AC29 of the confirmed requirements, story
criteria 1 to 5). They read the instruction text an agent reads and run the record checker of
test_process_metrics as the oracle; the installer test runs the real install.sh with a temporary HOME passed only
to the subprocess (see test_install.py).
"""

from __future__ import annotations

import json
import re
import unittest

from test_install import InstallerTestCase
from test_process_metrics import (
    GUIDE,
    KINDS,
    REFERENCE,
    ROLES,
    SCHEMA,
    SKILL,
    VOCABULARIES,
    block_layout_errors,
    count_test_bugs,
    final_resolutions,
    parse_line,
    qa_key_errors,
    read,
    reconstruct,
    role_block_errors,
    unpublished_resolutions,
    unresolved,
    verdicts,
)

CRITERIA = {"AC1", "AC2", "AC3"}
CLAUDE_SKILL = ".claude/skills/process-metrics"
CODEX_SKILL = ".agents/skills/process-metrics"
LINK = re.compile(r"\]\(([^)#:]+)(?:#[^)]*)?\)")


def line(**fields: object) -> str:
    return json.dumps(fields, separators=(",", ":"))


def invocation(role: str, cycle: int, verdict: str) -> str:
    return line(
        rec="invocation", role=role, cycle=cycle, verdict=verdict, checks_run=3, checks_blocked=0, dev_by_main=False
    )


def review_finding(role: str, cycle: int, label: str, kind: str, severity: str) -> str:
    return line(rec="finding", role=role, cycle=cycle, id=label, kind=kind, severity=severity, test_bug=False)


def test_bug(cycle: int, label: str, key: str, cls: str, **criterion: str) -> str:
    """A qa test bug; criterion holds `criterion` and `criterion_type`, or only `criterion`, or nothing."""
    fields = {
        "rec": "finding",
        "role": "qa",
        "cycle": cycle,
        "id": label,
        "kind": "defect",
        "severity": "medium",
        "test_bug": True,
        **criterion,
        "class": cls,
        "evidence": "failing_test",
        "root_cause_key": key,
    }

    if "criterion_type" not in criterion:
        fields["classified_by"] = "qa"

    return line(**fields)


def resolution(finding_id: str, value: str, reason: str | None = None) -> str:
    return line(rec="resolution", id=finding_id, resolution=value, **({"reason": reason} if reason else {}))


def renumber(role_blocks: list[list[str]], next_free: int) -> tuple[list[str], dict[tuple[str, str], str]]:
    """The main agent's re-serialization: each accepted finding gets the next free issue-wide F<n> in acceptance
    order, nothing else changes. Labels are local to a role, so the map is keyed by (role, local label)."""
    published: list[str] = []
    ids: dict[tuple[str, str], str] = {}

    for block in role_blocks:
        for raw in block:
            record = json.loads(raw)

            if record["rec"] == "finding":
                ids[(record["role"], record["id"])] = f"F{next_free + len(ids)}"
                record["id"] = ids[(record["role"], record["id"])]

            published.append(line(**record))

    return published, ids


class FindingFlowAcceptanceTest(unittest.TestCase):
    """AC13, AC15 to AC18, AC21 to AC23, story criteria 1, 2 and 4: two cycles from role blocks to reader metrics."""

    def setUp(self) -> None:
        self.reviewer_1 = [
            invocation("reviewer", 1, "findings"),
            review_finding("reviewer", 1, "F1", "defect", "high"),
            review_finding("reviewer", 1, "F2", "improvement", "low"),
        ]
        self.security_1 = [invocation("security-reviewer", 1, "no_findings")]
        self.qa_1 = [
            invocation("qa", 1, "not_ready"),
            test_bug(1, "F1", "RC1", "main", criterion="AC1", criterion_type="main"),
            # A second scenario failing for the same root cause shares its key.
            test_bug(1, "F2", "RC1", "alternative", criterion="AC2"),
            # A coverage gap without wrong behavior is not a test bug (AC14).
            review_finding("qa", 1, "F3", "improvement", "low"),
        ]
        self.findings_1, self.ids_1 = renumber([self.reviewer_1, self.security_1, self.qa_1], 1)
        self.cycle_1 = [
            line(rec="block", kind="cycle", cycle=1),
            *self.findings_1,
            resolution("F1", "applied"),
            resolution("F2", "rejected", "not_worth"),
            resolution("F3", "applied"),
            resolution("F4", "applied"),
            resolution("F5", "deferred"),
            line(rec="transition", status="doing", at="2026-01-05T15:00:00Z"),
        ]
        # Cycle 2: the reviewer cites F1, still present, without a new line; qa reopens RC1 (applied in cycle 1)
        # and finds a scenario no criterion covers. Its local labels start above the highest id its prompt lists.
        self.reviewer_2 = [invocation("reviewer", 2, "findings")]
        self.qa_2 = [
            invocation("qa", 2, "not_ready"),
            test_bug(2, "F6", "RC1", "main", criterion="AC1", criterion_type="main"),
            test_bug(2, "F7", "RC2", "scope_requirement"),
        ]
        self.findings_2, self.ids_2 = renumber([self.reviewer_2, self.qa_2], 6)
        self.cycle_2 = [
            line(rec="block", kind="cycle", cycle=2),
            *self.findings_2,
            resolution("F6", "applied"),
            resolution("F7", "open"),
            resolution("F1", "deferred"),
            line(rec="transition", status="to_homologation", at="2026-01-06T10:00:00Z"),
        ]

    def test_ac15_ac16_role_blocks_hold_their_invocation_and_one_line_per_new_finding(self) -> None:
        for block in (self.reviewer_1, self.security_1, self.qa_1, self.qa_2):
            with self.subTest(block=block[0]):
                self.assertEqual([error for raw in block for error in parse_line(raw)[1]], [])
                self.assertEqual(role_block_errors(block), [])

        self.assertEqual(role_block_errors(self.reviewer_2, cites_earlier=True), [])
        self.assertNotEqual(role_block_errors(self.reviewer_2, cites_earlier=False), [])

    def test_ac18_qa_keys_follow_the_next_free_key_and_a_reopen_reuses_an_applied_key(self) -> None:
        self.assertEqual(qa_key_errors(self.qa_1, 1, CRITERIA), [])
        self.assertEqual(qa_key_errors(self.qa_2, 2, CRITERIA, {"RC1": "applied"}), [])
        self.assertNotEqual(qa_key_errors(self.qa_2, 2, CRITERIA, {"RC1": "open"}), [])
        skipped = [raw.replace('"RC2"', '"RC3"') for raw in self.qa_2]
        self.assertNotEqual(qa_key_errors(skipped, 2, CRITERIA), [])

    def test_ac17_main_agent_renumbers_labels_issue_wide_changing_no_other_field(self) -> None:
        expected = {
            ("reviewer", "F1"): "F1",
            ("reviewer", "F2"): "F2",
            ("qa", "F1"): "F3",
            ("qa", "F2"): "F4",
            ("qa", "F3"): "F5",
        }
        self.assertEqual(self.ids_1, expected)

        for original, published in zip(self.reviewer_1 + self.security_1 + self.qa_1, self.findings_1):
            with self.subTest(line=original):
                before, after = json.loads(original), json.loads(published)
                before.pop("id", None)
                after.pop("id", None)
                self.assertEqual(before, after)
                self.assertEqual(parse_line(published)[1], [])

    def test_ac13_ac21_each_cycle_block_is_valid_and_resolves_its_own_findings(self) -> None:
        for block in (self.cycle_1, self.cycle_2):
            with self.subTest(header=block[0]):
                self.assertEqual([error for raw in block for error in parse_line(raw)[1]], [])
                self.assertEqual(block_layout_errors(block), [])
                self.assertEqual(unpublished_resolutions(block), [])

    def test_ac22_ac23_criterion_4_readers_keep_the_latest_decision_and_none_is_left_unresolved(self) -> None:
        kept, counts = reconstruct([self.cycle_2, self.cycle_1])

        self.assertEqual(set(counts.values()), {0})
        expected = {
            "F1": "deferred",
            "F2": "rejected",
            "F3": "applied",
            "F4": "applied",
            "F5": "deferred",
            "F6": "applied",
            "F7": "open",
        }
        self.assertEqual(final_resolutions(kept), expected)
        self.assertEqual(unresolved(kept), set())

    def test_ac11_criterion_2_test_bugs_count_once_per_root_cause_with_one_recurrence(self) -> None:
        kept, _ = reconstruct([self.cycle_1, self.cycle_2])

        self.assertEqual(count_test_bugs(kept), (2, 1))

    def test_ac22_a_decision_for_a_finding_published_later_is_invalid(self) -> None:
        early = [*self.cycle_1, resolution("F6", "applied")]
        kept, counts = reconstruct([early, self.cycle_2])

        self.assertEqual(counts["invalid_resolutions"], 1)
        self.assertEqual(final_resolutions(kept)["F6"], "applied")


class FindingsGuideAcceptanceTest(unittest.TestCase):
    """AC9, AC12, AC14, AC25: what the guide tells an agent to write produces valid records."""

    def setUp(self) -> None:
        self.guide = read(GUIDE)

    def test_ac9_ac12_every_synthetic_class_example_becomes_a_valid_test_bug(self) -> None:
        section = self.guide.split("Synthetic examples:", 1)[1].split("\n## ", 1)[0]
        # Table rows without the separator and the header.
        rows = [row for row in section.splitlines() if row.startswith("| ") and not row.startswith("| ---")][1:]
        self.assertEqual(len(rows), 6)
        lines = []

        for number, row in enumerate(rows, start=1):
            criterion_cell, _, class_cell = (cell.strip() for cell in row.strip("|").split("|"))
            cls = re.search(r"`([a-z_]+)`", class_cell).group(1)
            mark = re.match(r"(AC\d+)(?:, (main|alternative|exception))?:", criterion_cell)
            fields = {}

            if mark:
                fields["criterion"] = mark.group(1)

            if mark and mark.group(2):
                fields["criterion_type"] = mark.group(2)

            lines.append(test_bug(1, f"F{number}", f"RC{number}", cls, **fields))

        for raw in lines:
            with self.subTest(line=raw):
                self.assertEqual(parse_line(raw)[1], [])

        without = [json.loads(raw)["class"] for raw in lines if "criterion" not in json.loads(raw)]
        self.assertEqual(without, ["scope_requirement"])
        self.assertEqual(qa_key_errors(lines, 1, {f"AC{n}" for n in range(1, 6)}), [])

    def test_ac12_a_marked_main_criterion_never_implemented_is_scope_implementation(self) -> None:
        raw = test_bug(1, "F1", "RC1", "scope_implementation", criterion="AC1", criterion_type="main")

        self.assertEqual(parse_line(raw)[1], [])
        self.assertIn("a criterion marked main that was never implemented is `scope_implementation`", self.guide)

    def test_ac14_a_coverage_gap_is_a_qa_finding_without_test_bug_of_either_kind(self) -> None:
        for kind in KINDS["finding"]:
            with self.subTest(kind=kind):
                self.assertEqual(parse_line(review_finding("qa", 1, "F1", kind, "low"))[1], [])

        gap_as_test_bug = json.loads(test_bug(1, "F1", "RC1", "main", criterion="AC1")) | {"kind": "improvement"}
        self.assertNotEqual(parse_line(line(**gap_as_test_bug))[1], [])

    def test_ac25_guide_names_only_fields_and_values_of_the_v1_reference(self) -> None:
        names = set(SCHEMA) | {"rec"} | {key for required, optional in SCHEMA.values() for key in required | optional}
        values = set().union(*KINDS.values(), *VOCABULARIES.values(), *(verdicts(role) for role in ROLES), ROLES)
        # Booleans and the `testing` rule, which the guide names for mandatory coverage.
        known = names | values | {"true", "false", "testing"}
        tokens = set(re.findall(r"`([a-z_]+)`", self.guide))

        self.assertEqual(tokens - known, set())
        reference = read(REFERENCE)

        for value in sorted(tokens & set().union(*VOCABULARIES.values())):
            with self.subTest(value=value):
                self.assertIn(f"`{value}`", reference)


class InstalledGuideAcceptanceTest(InstallerTestCase):
    """AC25 and story criterion 5: the installed skill carries the guide and its links resolve where agents read it."""

    def test_ac25_installed_skill_links_to_the_findings_guide_on_both_targets(self) -> None:
        self.install("--target", "all")

        for skill in (CLAUDE_SKILL, CODEX_SKILL):
            root = self.home / skill
            self.assertEqual(
                (root / "references/findings.md").read_bytes(),
                (self.repo / "core/skills/process-metrics/references/findings.md").read_bytes(),
            )

            for rel in ("SKILL.md", "references/records-v1.md", "references/findings.md"):
                for target in LINK.findall((root / rel).read_text(encoding="utf-8")):
                    with self.subTest(skill=skill, file=rel, link=target):
                        self.assertTrue((root / rel).parent.joinpath(target).is_file(), target)


class AlwaysLoadedAcceptanceTest(unittest.TestCase):
    """AC26 and AC29: without the first line nothing changes, and the skill stays loadable by its description."""

    def test_ac26_a_role_without_the_first_line_emits_nothing_and_its_report_is_unchanged(self) -> None:
        self.assertIn(
            "A role whose prompt does not start with that line, including a Dev working delegated for a supervisor, "
            "emits no block and no `finding` line, and its report stays as without this skill.",
            read(SKILL),
        )
        self.assertIn("when your prompt starts with `issue <repo>#<n> phase=execute`", read(GUIDE))

    def test_ac29_description_names_findings_within_the_size_limit(self) -> None:
        description = re.search(r'^description: "(?P<text>.*)"$', read(SKILL), re.MULTILINE).group("text")

        self.assertIn("classified findings with their resolutions", description)
        self.assertLessEqual(len(description), 1024)


if __name__ == "__main__":
    unittest.main()
