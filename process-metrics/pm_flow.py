"""Where calendar time goes: lead time, approval wait and time outside subagents (issue #84)."""

from __future__ import annotations

import datetime
import math
from collections.abc import Callable, Sequence

from pm_cohort import COMPLETE, Series, grouped, issue_series, measure_reason, moment, tally
from pm_dataset import IssueData, Row
from pm_document import (
    DISTRIBUTION_COLUMNS,
    HOURS,
    MINUTES,
    Block,
    Context,
    Heading,
    Line,
    Number,
    Table,
    counters,
    distribution_cells,
    marks,
    series_cell,
)

HOUR = datetime.timedelta(hours=1)
NO_INTERVAL = "no_interval"
MEASURED = "measured"
LEAD_REASONS = ("no_doing", "negative_lead", MEASURED)

Span = tuple[datetime.datetime, datetime.datetime]


def span(issue: IssueData) -> Span | None:
    """From the first move to Doing to the first entry to To Homologation."""
    start, end = issue.row["first_doing_at"], issue.row["first_to_homologation_at"]

    return None if start is None else (moment(start), moment(end))


def lead_reason(issue: IssueData) -> str:
    found = span(issue)

    if found is None:
        return "no_doing"

    return MEASURED if found[0] <= found[1] else "negative_lead"


def lead_hours(issue: IssueData) -> float:
    start, end = span(issue)

    return (end - start) / HOUR


def _clipped(run: Row, within: Span) -> Span:
    """A run that ends before it starts, as its end is cut to the second, has no length."""
    start, end = within

    return max(start, moment(run["started_at"])), min(end, moment(run["ended_at"]))


def has_intervals(issue: IssueData) -> bool:
    return all(run["started_at"] and run["ended_at"] for run in issue.linked_runs())


def outside_hours(issue: IssueData) -> float:
    """The lead time without the union of the runs."""
    within = span(issue)
    covered = datetime.timedelta()
    reached = within[0]

    for start, end in sorted(_clipped(run, within) for run in issue.linked_runs()):
        begin = max(start, reached)

        if end > begin:
            covered += end - begin
            reached = end

    return (within[1] - within[0] - covered) / HOUR


def approval_wait(issue: IssueData) -> float:
    return math.fsum(run["human_wait_min"] for run in issue.linked_runs())


def lead_issues(cohort: Sequence[IssueData]) -> list[IssueData]:
    return [issue for issue in cohort if lead_reason(issue) == MEASURED]


def outside_candidates(cohort: Sequence[IssueData]) -> list[IssueData]:
    return [issue for issue in lead_issues(cohort) if measure_reason(issue) == COMPLETE]


def is_mixed_clock(issue: IssueData) -> bool:
    return issue.row["first_doing_source"] != issue.row["first_to_homologation_source"]


def _lead_series(issue: IssueData) -> Series:
    return issue_series(issue).without_prices


def _table(
    context: Context, caption: str, metric: str, issues: Sequence[IssueData], value: Callable[[IssueData], float],
    kind: str, series: Callable[[IssueData], Series] = issue_series
) -> Table:
    rows = []

    for key, found in grouped(issues, series):
        distribution = context.distribution(metric, key, [value(issue) for issue in found])
        rows.append((series_cell(key), Number(distribution.n), *distribution_cells(distribution, kind),
                     marks(distribution.n)))

    return Table(caption, ("col_series", "col_n", *DISTRIBUTION_COLUMNS, "col_mark"), tuple(rows))


def flow_blocks(context: Context, cohort: Sequence[IssueData]) -> list[Block]:
    candidates = outside_candidates(cohort)
    measured = [issue for issue in candidates if has_intervals(issue)]

    return [
        Heading("heading_flow"),
        Line("note_people"),
        _table(context, "table_lead", "M10.lead", lead_issues(cohort), lead_hours, HOURS, _lead_series),
        _table(context, "table_approval", "M10.approval_wait", [issue for issue in cohort if issue.linked_runs()],
               approval_wait, MINUTES),
        _table(context, "table_outside", "M10.outside_subagents", measured, outside_hours, HOURS),
        counters("table_flow_counters", [
            *tally(LEAD_REASONS, map(lead_reason, cohort)),
            ("mixed_clock", sum(map(is_mixed_clock, lead_issues(cohort)))),
            (NO_INTERVAL, len(candidates) - len(measured)),
        ]),
    ]
