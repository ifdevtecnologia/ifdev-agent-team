"""The effort per role and the cost of planning, over the issues that were measured completely (issue #84)."""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import NamedTuple

from pm_cohort import (
    MEASURE_REASONS,
    NO_SERIES,
    Series,
    complete_issues,
    grouped,
    has_run,
    issue_series,
    measure_reason,
    per_role,
    series_of,
    tally,
)
from pm_dataset import TOKEN_TYPES, IssueData, Row
from pm_document import (
    COUNT,
    DISTRIBUTION_COLUMNS,
    MINUTES,
    PERCENT,
    TOKENS,
    USD,
    Block,
    Cell,
    Context,
    Estimate,
    Heading,
    Line,
    Number,
    Raw,
    Table,
    Text,
    WithInterval,
    counters,
    distribution_cells,
    marks,
    series_cell,
)
from pm_runs import ESTIMATION
from pm_shared import ROLES, ratio_of_sums
from pm_tables import DECLARED, NONE, PLANNED_ISSUE, TRANSCRIPT


class Amount(NamedTuple):
    column: str
    kind: str


TIME = Amount("active_min", MINUTES)
COST = Amount("cost_usd_eq", USD)
ALL_TOKENS = Amount("tokens_total", TOKENS)
SHARED_AMOUNTS = (TIME, COST, ALL_TOKENS)
AMOUNTS = (*SHARED_AMOUNTS, *(Amount(column, TOKENS) for column in TOKEN_TYPES), Amount("invocations_transcript", COUNT))


def amount_of(rows: Sequence[Row], amount: Amount) -> float | None:
    """The measured amount of some rows; None when one of them is unknown (a cost without a price)."""
    values = [row[amount.column] for row in rows if row["source"] == TRANSCRIPT]

    return None if None in values else math.fsum(values)


@dataclass(frozen=True)
class RoleEffort:
    role: str
    series: Series
    rows: tuple[Row, ...]


def role_efforts(issue: IssueData) -> list[RoleEffort]:
    """The roles with measured work in one issue: who worked, so `dev` and `devops` are not merged."""
    found = []

    for role, rows in per_role(issue).items():
        if any(row["source"] == TRANSCRIPT for row in rows):
            runs = [run for run in issue.linked_runs() if run["role"] == role]
            found.append(RoleEffort(role, series_of(runs), tuple(rows)))

    return found


# Shares of the month


@dataclass(frozen=True)
class ShareRow:
    series: Series
    role: str
    # By the column of the amount.
    shares: Mapping[str, Estimate]


def _shares(context: Context, series: Series, role: str, issues: Sequence[IssueData]) -> ShareRow:
    """The sum of the role's amounts over the sum of every role's, of the issues whose amounts are all known."""
    shares = {}

    for amount in SHARED_AMOUNTS:
        pairs = []

        for issue in issues:
            rows = issue.role_rows()
            whole = amount_of(rows, amount)

            if whole is not None:
                pairs.append((amount_of([row for row in rows if row["role"] == role], amount), whole))

        shares[amount.column] = context.estimate(f"effort_share_{amount.column}.role.{role}", series, pairs, ratio_of_sums)

    return ShareRow(series, role, shares)


def share_rows(context: Context, complete: Sequence[IssueData]) -> list[ShareRow]:
    rows = []

    for series, issues in grouped(complete, issue_series):
        working = {effort.role for issue in issues for effort in role_efforts(issue)}
        rows += [_shares(context, series, role, issues) for role in ROLES if role in working]

    return rows or [_shares(context, NO_SERIES, NO_SERIES.model, ())]


# Tables


def _share_table(context: Context, complete: Sequence[IssueData]) -> Table:
    columns = [f"col_{part}_{amount.column}" for amount in SHARED_AMOUNTS for part in ("n", "share")]
    rows = []

    for row in share_rows(context, complete):
        found = [row.shares[amount.column] for amount in SHARED_AMOUNTS]
        cells = [cell for estimate in found for cell in (Number(estimate.n), WithInterval(estimate, PERCENT))]
        rows.append((Raw(row.role), series_cell(row.series), *cells, marks(min(estimate.n for estimate in found))))

    return Table("table_effort_shares", ("col_role", "col_series", *columns, "col_mark"), tuple(rows))


def _amount_cells(context: Context, scope: str, series: Series, amount: Amount, values: Sequence[float]) -> tuple[Cell, ...]:
    found = context.distribution(f"effort_{amount.column}.{scope}", series, values)

    return (
        Number(found.n),
        Number(math.fsum(values) if values else None, amount.kind),
        *distribution_cells(found, amount.kind),
        marks(found.n),
    )


def _amount_table(context: Context, complete: Sequence[IssueData]) -> Table:
    """One row per role, series and amount: the amounts of one role do not have the same unit."""
    efforts = [effort for issue in complete for effort in role_efforts(issue)]
    rows = []

    for role in [role for role in ROLES if any(effort.role == role for effort in efforts)] or [NO_SERIES.model]:
        for series, mine in grouped([effort for effort in efforts if effort.role == role], lambda effort: effort.series):
            for amount in AMOUNTS:
                amounts = [amount_of(effort.rows, amount) for effort in mine]
                values = [value for value in amounts if value is not None]
                rows.append((Raw(role), Text(f"amount_{amount.column}"), series_cell(series),
                             *_amount_cells(context, f"role.{role}", series, amount, values)))

    columns = ("col_role", "col_amount", "col_series", "col_n", "col_sum", *DISTRIBUTION_COLUMNS, "col_mark")

    return Table("table_effort_amounts", columns, tuple(rows))


def cost_table(context: Context, cohort: Sequence[IssueData]) -> Table:
    """G-P2: the API-equivalent cost of an issue."""
    priced = [issue for issue in complete_issues(cohort) if amount_of(issue.role_rows(), COST) is not None]
    rows = []

    for series, issues in grouped(priced, issue_series):
        costs = [amount_of(issue.role_rows(), COST) for issue in issues]
        found = context.distribution("G-P2", series, costs)
        rows.append((series_cell(series), Number(found.n), *distribution_cells(found, USD), marks(found.n)))

    return Table("table_gp2", ("col_series", "col_n", *DISTRIBUTION_COLUMNS, "col_mark"), tuple(rows))


# Planning


def is_planning_measured(issue: IssueData) -> bool:
    """Whether every role that estimated has a measured estimation run, none of them incomplete."""
    estimators = {row["role"] for row in issue.role_rows() if row["estimate_min"] is not None}
    measured = {row["role"] for row in issue.role_rows(ESTIMATION) if row["invocations_transcript"]}

    if issue.row["planning_status"] != PLANNED_ISSUE or any(run["incomplete"] for run in issue.linked_runs(ESTIMATION)):
        return False

    return bool(estimators) and estimators <= measured


def planning_pairs(issue: IssueData, amount: Amount) -> tuple[float, float] | None:
    """(estimation, estimation + execution) of one issue; None when one is unknown or there is nothing to divide by."""
    estimation = amount_of(issue.role_rows(ESTIMATION), amount)
    execution = amount_of(issue.role_rows(), amount)

    if estimation is None or execution is None or not estimation + execution:
        return None

    return estimation, estimation + execution


def _planning_row(context: Context, amount: Amount, series: Series, issues: Sequence[IssueData]) -> tuple[Cell, ...]:
    pairs = [pair for pair in (planning_pairs(issue, amount) for issue in issues) if pair is not None]
    metric = f"planning_{amount.column}"
    amounts = context.distribution(f"{metric}.amount", series, [part for part, _ in pairs])
    shares = context.distribution(f"{metric}.share", series, [part / whole for part, whole in pairs])
    month = context.estimate(f"{metric}.month", series, pairs, ratio_of_sums)

    return (
        Text(f"amount_{amount.column}"),
        series_cell(series),
        Number(len(pairs)),
        *distribution_cells(amounts, amount.kind),
        *distribution_cells(shares, PERCENT),
        WithInterval(month, PERCENT),
        marks(len(pairs)),
    )


def _planning_table(context: Context, measured: Sequence[IssueData]) -> Table:
    """The shares are over estimation and execution, so the series is of both."""
    rows = tuple(
        _planning_row(context, amount, series, issues)
        for series, issues in grouped(measured, lambda issue: series_of(issue.runs)) for amount in SHARED_AMOUNTS
    )
    columns = ("col_amount", "col_series", "col_n", "col_planning_median", "col_planning_quartiles",
               "col_planning_share", "col_planning_share_quartiles", "col_planning_month", "col_mark")

    return Table("table_planning", columns, rows)


# Blocks


def _by_main_line(cohort: Sequence[IssueData]) -> Line:
    declared = [(issue.key, row) for issue in cohort for row in issue.role_rows() if row["source"] == DECLARED]
    minutes = math.fsum(row["active_min"] for _, row in declared)

    return Line("line_effort_by_main", {"issues": Number(len({key for key, _ in declared})),
                                        "minutes": Number(minutes, MINUTES)})


def effort_counts(cohort: Sequence[IssueData]) -> list[tuple[str, int]]:
    return [
        *tally(MEASURE_REASONS, map(measure_reason, cohort)),
        ("unpriced", sum(amount_of(issue.role_rows(), COST) is None for issue in complete_issues(cohort))),
        ("effort_unknown", sum(row["source"] == NONE and has_run(row) for issue in cohort for row in issue.role_rows())),
    ]


def effort_blocks(context: Context, cohort: Sequence[IssueData], costs: Table) -> list[Block]:
    complete = complete_issues(cohort)
    planned = sum(issue.row["planning_status"] == PLANNED_ISSUE for issue in cohort)
    planning = [issue for issue in complete if is_planning_measured(issue)]

    return [
        Heading("heading_effort"),
        _share_table(context, complete),
        Line("note_effort"),
        _amount_table(context, complete),
        _by_main_line(cohort),
        costs,
        counters("table_effort_counters", effort_counts(cohort)),
        Heading("heading_planning", level=3),
        _planning_table(context, planning),
        Line("note_planning"),
        counters("table_planning_counters", [("planning_measured", len(planning)),
                                             ("planning_partly_measured", planned - len(planning))]),
    ]
