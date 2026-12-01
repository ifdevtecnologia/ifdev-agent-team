"""The columns and rows of issues.csv, role_effort.csv and findings.csv (issue #82) and of escaped_defects.csv
(issue #104), and the rows of invocations.csv (issue #83).

An empty cell is an unknown value, never zero. Cost, tokens and the active time of every invocation
but the main agent's declared Dev work come from the runs of the local transcripts; without them
their columns stay empty.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import replace
from typing import NamedTuple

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
    cycle_at,
    cycle_ends,
    estimated_before,
    estimates,
    final_resolutions,
    first_doing,
    first_to_homologation,
    has_label,
    last_to_homologation,
    matching_roles,
    not_run,
    planned_value,
    read_blocks,
    recurrent_findings,
)
from pm_records import FINDING_KINDS, FINDING_ROLES, PATTERNS, TIMESTAMP, VOCABULARIES, Record
from pm_runs import (
    COLUMNS,
    ESTIMATION,
    EXECUTION,
    INVOCATIONS_FILE,
    LINKED,
    NOT_LOADED,
    Run,
    run_row,
    sort_key,
    token_cells,
)
from pm_shared import ROLES, Column, TokenCounts

ISSUES_FILE = "issues.csv"
ROLE_EFFORT_FILE = "role_effort.csv"
FINDINGS_FILE = "findings.csv"
ESCAPED_FILE = "escaped_defects.csv"
TRANSCRIPT = "transcript"
DECLARED = "declared"
NONE = "none"
MIXED = "mixed"
PLANNED_ISSUE = "planned"
NO_PLANNING = "no_planning"
AMBIGUOUS_ORIGIN = "ambiguous_origin"
BEFORE_HOMOLOGATION = "before_homologation"
NO_ORIGIN = "no_origin"
ORIGIN_LINKS = (LINKED, AMBIGUOUS_ORIGIN, BEFORE_HOMOLOGATION, NO_ORIGIN)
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
    _id("first_to_homologation_at", TIMESTAMP),
    _vocab("first_to_homologation_source", MOMENT_SOURCES),
    _id("last_to_homologation_at", TIMESTAMP),
    _vocab("last_to_homologation_source", MOMENT_SOURCES),
    _id("closed_at", TIMESTAMP),
    _vocab("closed_reason", [reason for reason in CLOSED_REASONS.values() if reason]),
    Column("escaped_tracked", "bool"),
    *_many("int", "cycles", "findings", "defects", "improvements", "test_bugs", "recurrences", "unresolved_findings"),
    *_many("int", "invocations", "records_valid", "records_rejected", "blocks_duplicate", "blocks_conflict"),
    *_many("int", "comments_malformed", "comments_edited"),
    Column("coverage", "float"),
)
ROLE_COLUMNS = (
    *KEY_COLUMNS,
    _vocab("role", ROLES, nullable=False),
    Column("cycle", "int"),
    _vocab("phase", (ESTIMATION, EXECUTION), nullable=False),
    _vocab("planned", (PLANNED, UNPLANNED, PLANNED_NOT_RUN)),
    *_many("int", "invocations", "invocations_by_main", "invocations_transcript", "checks_run", "checks_blocked"),
    *_many("float", "estimate_min", "estimate_usd_eq"),
    Column("estimate_tokens", "int"),
    *_many("float", "active_min", "cost_usd_eq"),
    *_many("int", "tokens_input", "tokens_output", "tokens_cache_creation", "tokens_cache_read", "tokens_total"),
    *_many("float", "eff_time", "eff_cost", "eff_tokens"),
    _vocab("source", (TRANSCRIPT, DECLARED, NONE), nullable=False),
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
ESCAPED_COLUMNS = (
    *KEY_COLUMNS,
    Column("origin_issue_number", "int"),
    _id("opened_at", TIMESTAMP, nullable=False),
    _vocab("link", ORIGIN_LINKS, nullable=False),
)
FINDING_FIELDS = ("role", "kind", "severity", "test_bug", "criterion", "criterion_type", "class", "evidence",
                  "root_cause_key", "classified_by")
CHECK_FIELDS = ("checks_run", "checks_blocked")
ESTIMATE_FIELDS = ("estimate_min", "estimate_usd_eq", "estimate_tokens")

Row = dict[str, object]


class EffortKey(NamedTuple):
    """The key of a role_effort.csv row within its issue; cycle 0 stands for the empty cycle."""

    role: str
    cycle: int
    phase: str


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
    first_homologation = first_to_homologation(board, records)
    last_homologation = last_to_homologation(board, records)
    scope_change = has_label(issue.labels) if issue.exported else None
    cells: Row = {
        "planning_status": NO_PLANNING,
        "first_doing_at": doing.at,
        "first_doing_source": doing.source,
        "scope_change": scope_change,
        "eff_eligible": False,
        "first_to_homologation_at": first_homologation.at,
        "first_to_homologation_source": first_homologation.source,
        "last_to_homologation_at": last_homologation.at,
        "last_to_homologation_source": last_homologation.source,
        "closed_at": issue.closed_at,
        "closed_reason": issue.closed_reason,
        "escaped_tracked": _escaped_tracked(issue, first_homologation.at),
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


def _escaped_tracked(issue: Issue, homologated_at: str | None) -> bool | None:
    """Whether the escaped defects of the issue were being labelled when it reached homologation."""
    if not issue.exported or homologated_at is None:
        return None

    since = issue.repo.escaped_tracking_since

    return since is not None and homologated_at >= since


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


def _effort_cells(invocations: Sequence[Record], runs: Sequence[Run]) -> Row:
    """The actuals of one row: the sums of its runs; without any, the declared duration, known only when the
    main agent did all of the work itself."""
    if runs:
        costs = [run.cost_usd_eq for run in runs]

        return {
            "active_min": math.fsum(run.active_min for run in runs),
            "cost_usd_eq": None if None in costs else math.fsum(costs),
            **token_cells(sum((run.tokens for run in runs), TokenCounts())),
            "source": TRANSCRIPT,
        }

    if not invocations or not all(record["dev_by_main"] for record in invocations):
        return {"source": NONE}

    return {"active_min": math.fsum(record["duration_min"] for record in invocations), "source": DECLARED}


def _effort_row(issue: Issue, key: EffortKey, invocations: Sequence[Record], runs: Sequence[Run] | None) -> Row:
    """<runs> is None without telemetry, when how many there are is unknown."""
    return {
        **_key(issue),
        "role": key.role,
        "cycle": key.cycle or None,
        "phase": key.phase,
        "invocations": len(invocations),
        "invocations_by_main": sum(1 for record in invocations if record["dev_by_main"]),
        "invocations_transcript": None if runs is None else len(runs),
        **{name: sum(record[name] for record in invocations) if invocations else None for name in CHECK_FIELDS},
        **_effort_cells(invocations, runs or ()),
    }


def _effort_rows(issue: Issue, records: IssueRecords, runs: Sequence[Run] | None) -> dict[EffortKey, Row]:
    """The row of every role, cycle and phase with a valid invocation record or a run."""
    recorded: dict[EffortKey, list[Record]] = {}
    measured: dict[EffortKey, list[Run]] = {}

    for record in records.of_type("invocation"):
        recorded.setdefault(EffortKey(record["role"], record["cycle"], EXECUTION), []).append(record)

    for run in runs or ():
        measured.setdefault(EffortKey(run.role, run.cycle or 0, str(run.phase)), []).append(run)

    return {
        key: _effort_row(issue, key, recorded.get(key, ()), None if runs is None else measured.get(key, ()))
        for key in {**recorded, **measured}
    }


def _estimate_tokens(tokens: TokenCounts) -> int:
    """Tokens as the estimates count them: without cache reads."""
    return tokens.input + tokens.cache_creation + tokens.output


def _efficiencies(role: str, estimate: Record, records: IssueRecords, runs: Sequence[Run], matching: frozenset) -> Row:
    """Every execution of the matching roles over <role>'s estimate; empty when a recorded one has no run or a run
    is incomplete. The main agent's own Dev work has a declared time, but neither cost nor tokens."""
    recorded = [record for record in records.of_type("invocation") if record["role"] in matching]
    by_main = [record for record in recorded if record["dev_by_main"]]
    mine = [run for run in runs if run.phase == EXECUTION and run.role in matching]

    if len(mine) < len(recorded) - len(by_main) or any(run.incomplete for run in mine):
        return {}

    times = [run.active_min for run in mine] + [record["duration_min"] for record in by_main]
    cells = {"eff_time": efficiency(estimate["estimate_min"], times)}

    if by_main:
        return cells

    return {
        **cells,
        "eff_cost": efficiency(estimate["estimate_usd_eq"], [run.cost_usd_eq for run in mine]),
        "eff_tokens": efficiency(estimate["estimate_tokens"], [_estimate_tokens(run.tokens) for run in mine]),
    }


def role_rows(issue: Issue, records: IssueRecords, eff_eligible: bool, runs: Sequence[Run] | None = None) -> list[Row]:
    """One row per role, cycle and phase that ran, and one without a cycle per estimated role that did not; each
    estimate and its efficiencies are on the role's first known cycle only. Estimation rows hold actuals only."""
    estimated = estimates(records)
    rows = _effort_rows(issue, records, runs)
    ran = {key.role for key in rows if key.phase == EXECUTION}
    idle = not_run(estimated, ran)

    for key, row in rows.items():
        if key.phase == EXECUTION and records.planning is not None:
            row["planned"] = planned_value(key.role, estimated)

    for role, estimate in estimated.items():
        known = [key for key in rows if key.role == role and key.phase == EXECUTION and key.cycle]
        first = min(known, default=EffortKey(role, 0, EXECUTION))

        if first not in rows:
            rows[first] = _effort_row(issue, first, (), None if runs is None else ())
            rows[first]["planned"] = PLANNED_NOT_RUN if role in idle else PLANNED

        rows[first].update((name, estimate[name]) for name in ESTIMATE_FIELDS)

        if eff_eligible:
            rows[first].update(_efficiencies(role, estimate, records, runs or (), matching_roles(role, estimated)))

    return [rows[key] for key in sorted(rows)]


def _placed(run: Run, ends: Mapping[int, str | None]) -> Run:
    return replace(run, cycle=cycle_at(ends, run.started_second)) if run.phase == EXECUTION else run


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


def _origin_cells(opened_at: str, candidates: Sequence[tuple[int, str | None]]) -> Row:
    """The issue the defect escaped from, among the (number, first homologation) of the issues it mentions."""
    delivered = [(number, moment) for number, moment in candidates if moment is not None]
    origins = [number for number, moment in delivered if moment <= opened_at]

    if len(origins) == 1:
        return {"origin_issue_number": origins[0], "link": LINKED}

    if origins:
        return {"link": AMBIGUOUS_ORIGIN}

    return {"link": BEFORE_HOMOLOGATION if delivered else NO_ORIGIN}


def escaped_rows(loaded: Sequence[tuple[Issue, str | None]]) -> list[Row]:
    """One row per issue labelled `escaped-defect`, in the order of <loaded>: the issues and their first
    homologation."""
    candidates: dict[tuple[str, int], list[tuple[int, str | None]]] = {}

    for issue, homologated_at in loaded:
        for source in issue.references:
            candidates.setdefault((issue.repo.alias, source), []).append((issue.number, homologated_at))

    return [
        {
            **_key(issue),
            "opened_at": issue.created_at,
            **_origin_cells(issue.created_at, candidates.get((issue.repo.alias, issue.number), ())),
        }
        for issue, _ in loaded if has_label(issue.escaped)
    ]


def build_tables(
    issues: Iterable[Issue], runs: Sequence[Run] | None = None
) -> dict[str, tuple[tuple[Column, ...], list[Row]]]:
    """{file name: (columns, rows)}, in the order of <issues>; skipped issues have no row. <runs> is None without
    telemetry."""
    issue_rows: list[Row] = []
    loaded: list[tuple[Issue, str | None]] = []
    roles: list[Row] = []
    findings: list[Row] = []
    run_rows: list[Row] = []
    runs_of: dict[tuple, list[Run]] = {}

    for run in runs or ():
        runs_of.setdefault((run.repo_alias, run.issue_number), []).append(run)

    for issue in (issue for issue in issues if not issue.skipped):
        records = read_blocks(issue.blocks)
        ends = cycle_ends(records)
        mine = [_placed(run, ends) for run in runs_of.pop((issue.repo.alias, issue.number), ())]
        row = issue_row(issue, records)
        issue_rows.append(row)
        loaded.append((issue, row["first_to_homologation_at"]))
        roles += role_rows(issue, records, bool(row["eff_eligible"]), None if runs is None else mine)
        findings += finding_rows(issue, records)
        run_rows += [run_row(run) for run in mine]

    for run in (run for group in runs_of.values() for run in group):
        run_rows.append(run_row(replace(run, link=NOT_LOADED) if run.link == LINKED else run))

    return {
        ISSUES_FILE: (ISSUE_COLUMNS, issue_rows),
        ROLE_EFFORT_FILE: (ROLE_COLUMNS, roles),
        FINDINGS_FILE: (FINDING_COLUMNS, findings),
        ESCAPED_FILE: (ESCAPED_COLUMNS, escaped_rows(loaded)),
        INVOCATIONS_FILE: (COLUMNS, sorted(run_rows, key=sort_key)),
    }
