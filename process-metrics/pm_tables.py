"""The columns and rows of issues.csv, role_effort.csv and findings.csv (issue #82).

An empty cell is an unknown value, never zero. Real cost, tokens and the active time of every
invocation but the main agent's declared Dev work come later, from local telemetry (#83): their
columns exist and stay empty.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence

from pm_inputs import ALIAS, CLOSED_REASONS, KINDS, Issue
from pm_reader import (
    BOARD,
    COMMENT,
    LOCAL,
    PLANNED,
    PLANNED_NOT_RUN,
    TRANSITION,
    UNPLANNED,
    IssueRecords,
    board_events,
    estimated_before,
    estimates,
    final_resolutions,
    first_doing,
    last_to_homologation,
    matching_roles,
    not_run,
    planned_value,
    read_blocks,
    recurrent_findings,
    scope_changed,
)
from pm_records import FINDING_KINDS, FINDING_ROLES, PATTERNS, TIMESTAMP, VOCABULARIES, Record
from pm_shared import ROLES, Column

ISSUES_FILE = "issues.csv"
ROLE_EFFORT_FILE = "role_effort.csv"
FINDINGS_FILE = "findings.csv"
EXECUTION = "execution"
DECLARED = "declared"
NONE = "none"
MIXED = "mixed"
PLANNED_ISSUE = "planned"
NO_PLANNING = "no_planning"
MOMENT_SOURCES = (BOARD, TRANSITION)


def _id(name: str, pattern: re.Pattern, nullable: bool = True) -> Column:
    return Column(name, "id", pattern=pattern, nullable=nullable)


def _vocab(name: str, values: Sequence[str], nullable: bool = True) -> Column:
    return Column(name, "vocab", vocab=tuple(values), nullable=nullable)


def _many(kind: str, *names: str) -> tuple[Column, ...]:
    return tuple(Column(name, kind) for name in names)


KEY_COLUMNS = (_id("repo_alias", ALIAS, nullable=False), Column("issue_number", "int", nullable=False))
ISSUE_COLUMNS = (
    *KEY_COLUMNS,
    _vocab("repo_kind", KINDS, nullable=False),
    _vocab("source", (COMMENT, LOCAL, MIXED, NONE), nullable=False),
    _vocab("planning_status", (PLANNED_ISSUE, NO_PLANNING), nullable=False),
    _vocab("requested_by", VOCABULARIES["requested_by"]),
    _id("planning_created_at", TIMESTAMP),
    _id("first_doing_at", TIMESTAMP),
    _vocab("first_doing_source", MOMENT_SOURCES),
    *_many("bool", "estimate_before_doing", "scope_change", "eff_eligible"),
    _id("last_to_homologation_at", TIMESTAMP),
    _vocab("last_to_homologation_source", MOMENT_SOURCES),
    _id("closed_at", TIMESTAMP),
    _vocab("closed_reason", [reason for reason in CLOSED_REASONS.values() if reason]),
    *_many("int", "cycles", "findings", "defects", "improvements", "test_bugs", "recurrences", "unresolved_findings"),
    *_many("int", "invocations", "records_valid", "records_rejected", "blocks_duplicate", "blocks_conflict"),
    *_many("int", "comments_malformed", "comments_edited"),
    Column("coverage", "float"),
)
ROLE_COLUMNS = (
    *KEY_COLUMNS,
    _vocab("role", ROLES, nullable=False),
    Column("cycle", "int"),
    _vocab("phase", ("estimation", EXECUTION), nullable=False),
    _vocab("planned", (PLANNED, UNPLANNED, PLANNED_NOT_RUN)),
    *_many("int", "invocations", "invocations_by_main"),
    *_many("float", "estimate_min", "estimate_usd_eq"),
    Column("estimate_tokens", "int"),
    *_many("float", "active_min", "cost_usd_eq"),
    *_many("int", "tokens_input", "tokens_output", "tokens_cache_creation", "tokens_cache_read", "tokens_total"),
    *_many("float", "eff_time", "eff_cost", "eff_tokens"),
    _vocab("source", ("transcript", DECLARED, NONE), nullable=False),
)
FINDING_COLUMNS = (
    *KEY_COLUMNS,
    Column("cycle", "int", nullable=False),
    _id("finding_id", PATTERNS["id"], nullable=False),
    _vocab("role", FINDING_ROLES, nullable=False),
    _vocab("kind", FINDING_KINDS, nullable=False),
    _vocab("severity", VOCABULARIES["severity"], nullable=False),
    Column("test_bug", "bool", nullable=False),
    _id("criterion", PATTERNS["criterion"]),
    _vocab("criterion_type", VOCABULARIES["criterion_type"]),
    _vocab("class", VOCABULARIES["class"]),
    _vocab("evidence", VOCABULARIES["evidence"]),
    _id("root_cause_key", PATTERNS["root_cause_key"]),
    _vocab("classified_by", VOCABULARIES["classified_by"]),
    Column("recurrence", "bool"),
    _vocab("resolution", VOCABULARIES["resolution"]),
    _vocab("reason", VOCABULARIES["reason"]),
)
FINDING_FIELDS = ("role", "kind", "severity", "test_bug", "criterion", "criterion_type", "class", "evidence",
                  "root_cause_key", "classified_by")
ESTIMATE_FIELDS = ("estimate_min", "estimate_usd_eq", "estimate_tokens")

Row = dict[str, object]


def _key(issue: Issue) -> Row:
    return {"repo_alias": issue.repo.alias, "issue_number": issue.number}


def _source(records: IssueRecords) -> str:
    sources = {kept.block.source for kept in records.kept}

    if not sources:
        return NONE

    return sources.pop() if len(sources) == 1 else MIXED


def _planning_cells(issue: Issue, records: IssueRecords) -> Row:
    """Planning and times. A local planning block has no trustworthy time and an edited comment lost it, so
    neither can show that the estimates came before the move to Doing."""
    board = board_events(issue.board, issue.repo.project)
    doing = first_doing(board, records)
    homologation = last_to_homologation(board, records)
    scope_change = scope_changed(issue.labels) if issue.exported else None
    cells: Row = {
        "planning_status": NO_PLANNING,
        "first_doing_at": doing.at,
        "first_doing_source": doing.source,
        "scope_change": scope_change,
        "eff_eligible": False,
        "last_to_homologation_at": homologation.at,
        "last_to_homologation_source": homologation.source,
        "closed_at": issue.closed_at,
        "closed_reason": issue.closed_reason,
    }

    if records.planning is None:
        return cells

    block = records.planning.block
    created_at = block.created_at or None
    before = None if block.edited else estimated_before(created_at, doing.at)

    return {
        **cells,
        "planning_status": PLANNED_ISSUE,
        "requested_by": records.planning.header["requested_by"],
        "planning_created_at": created_at,
        "estimate_before_doing": before,
        "eff_eligible": not scope_change and (block.source == LOCAL or before is True),
    }


def _quality_cells(records: IssueRecords) -> Row:
    """Counts from the cycle blocks; unknown without any."""
    if not records.cycles:
        return {}

    findings = records.of_type("finding")
    kinds = [record["kind"] for record in findings]
    resolved = final_resolutions(records)

    return {
        # The highest header, as a lost block must not look like a cycle that never happened.
        "cycles": records.cycles[-1].header["cycle"],
        "findings": len(findings),
        "defects": kinds.count("defect"),
        "improvements": kinds.count("improvement"),
        "test_bugs": len({record["root_cause_key"] for record in findings if record["test_bug"]}),
        "recurrences": len(set(recurrent_findings(records).values())),
        "unresolved_findings": sum(1 for record in findings if record["id"] not in resolved),
        "invocations": len(records.of_type("invocation")),
    }


def issue_row(issue: Issue, records: IssueRecords) -> Row:
    return {
        **_key(issue),
        "repo_kind": issue.repo.kind,
        "source": _source(records),
        **_planning_cells(issue, records),
        **_quality_cells(records),
        "records_valid": records.valid,
        "records_rejected": records.rejected,
        "blocks_duplicate": records.blocks_duplicate,
        "blocks_conflict": records.blocks_conflict,
        "comments_malformed": issue.malformed,
        "comments_edited": issue.edited,
        "coverage": records.coverage,
    }


def efficiency(estimate: float, actuals: Sequence[float | None]) -> float | None:
    """The sum of the actuals over the estimate; None unless every invocation has an actual."""
    if not actuals or any(actual is None for actual in actuals):
        return None

    ratio = math.fsum(actuals) / estimate

    # A subnormal estimate is valid, but its ratio may not be a number.
    return ratio if math.isfinite(ratio) else None


def _active_min(invocations: Sequence[Record]) -> float | None:
    """The declared duration, known only when the main agent did all of the work itself."""
    if not invocations or not all(record["dev_by_main"] for record in invocations):
        return None

    return math.fsum(record["duration_min"] for record in invocations)


def _execution_row(issue: Issue, role: str, cycle: int | None, planned: str | None, invocations: Sequence[Record]) -> Row:
    active_min = _active_min(invocations)

    return {
        **_key(issue),
        "role": role,
        "cycle": cycle,
        "phase": EXECUTION,
        "planned": planned,
        "invocations": len(invocations),
        "invocations_by_main": sum(1 for record in invocations if record["dev_by_main"]),
        "active_min": active_min,
        "source": NONE if active_min is None else DECLARED,
    }


def _run_rows(issue: Issue, records: IssueRecords, estimated: Iterable[str]) -> dict[tuple[str, int], Row]:
    """{(role, cycle): row} of every role and cycle with a valid invocation."""
    groups: dict[tuple[str, int], list[Record]] = {}

    for record in records.of_type("invocation"):
        groups.setdefault((record["role"], record["cycle"]), []).append(record)

    rows = {}

    for (role, cycle), group in groups.items():
        planned = planned_value(role, estimated) if records.planning is not None else None
        rows[role, cycle] = _execution_row(issue, role, cycle, planned, group)

    return rows


def _eff_time(role: str, records: IssueRecords, estimated: Mapping[str, Record]) -> float | None:
    matching = matching_roles(role, estimated)
    actuals = [record.get("duration_min") for record in records.of_type("invocation") if record["role"] in matching]

    return efficiency(estimated[role]["estimate_min"], actuals)


def role_rows(issue: Issue, records: IssueRecords, eff_eligible: bool) -> list[Row]:
    """One execution row per role and cycle that ran, and one without a cycle per estimated role that did not;
    each estimate and its efficiency are on the role's first row only."""
    estimated = estimates(records)
    rows = _run_rows(issue, records, estimated)
    idle = not_run(estimated, {role for role, _ in rows})

    for role, estimate in estimated.items():
        # Cycle 0 stands for the empty cycle of an estimated role with no invocation of its own.
        first = min((key for key in rows if key[0] == role), default=(role, 0))

        if first not in rows:
            rows[first] = _execution_row(issue, role, None, PLANNED_NOT_RUN if role in idle else PLANNED, ())

        rows[first].update((name, estimate[name]) for name in ESTIMATE_FIELDS)
        rows[first]["eff_time"] = _eff_time(role, records, estimated) if eff_eligible else None

    return [rows[key] for key in sorted(rows)]


def finding_rows(issue: Issue, records: IssueRecords) -> list[Row]:
    resolutions = final_resolutions(records)
    recurrent = recurrent_findings(records)
    rows = []

    for record in records.of_type("finding"):
        resolution = resolutions.get(record["id"], {})
        rows.append({
            **_key(issue),
            "cycle": record["cycle"],
            "finding_id": record["id"],
            **{name: record.get(name) for name in FINDING_FIELDS},
            "recurrence": record["id"] in recurrent if record["test_bug"] else None,
            "resolution": resolution.get("resolution"),
            "reason": resolution.get("reason"),
        })

    return sorted(rows, key=lambda row: (row["cycle"], int(row["finding_id"][1:])))


def build_tables(issues: Iterable[Issue]) -> dict[str, tuple[tuple[Column, ...], list[Row]]]:
    """{file name: (columns, rows)}, in the order of <issues>; skipped issues have no row."""
    issue_rows: list[Row] = []
    roles: list[Row] = []
    findings: list[Row] = []

    for issue in (issue for issue in issues if not issue.skipped):
        records = read_blocks(issue.blocks)
        row = issue_row(issue, records)
        issue_rows.append(row)
        roles += role_rows(issue, records, bool(row["eff_eligible"]))
        findings += finding_rows(issue, records)

    return {
        ISSUES_FILE: (ISSUE_COLUMNS, issue_rows),
        ROLE_EFFORT_FILE: (ROLE_COLUMNS, roles),
        FINDINGS_FILE: (FINDING_COLUMNS, findings),
    }
