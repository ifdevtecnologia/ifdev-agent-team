"""What every section of the report shares: the months, the issues of a month, the series of a unit and which issues
were measured completely (issue #84)."""

from __future__ import annotations

import datetime
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from typing import NamedTuple, TypeVar

from pm_dataset import Dataset, IssueData, Row, total
from pm_records import DEV_REVIEWER, QA, REVIEWER_ROLES
from pm_shared import MAIN

# How long after the first homologation a defect still counts as escaped.
ESCAPE_WINDOW = datetime.timedelta(days=30)
CANCELED = ("not_planned", "duplicate")
COHORT = "cohort"
COHORT_REASONS = ("canceled", "no_homologation_date", "other_month", COHORT)
NO_TELEMETRY = "no_telemetry"
NOTHING_RAN = "nothing_ran"
DEV_BY_MAIN = "dev_by_main"
COMPLETE = "complete"
MEASURE_REASONS = (NO_TELEMETRY, NOTHING_RAN, DEV_BY_MAIN, "missing_transcripts", "incomplete_transcripts", COMPLETE)
SPECIALIZED = "specialized"
REVIEWER = "reviewer"
# The roles of each origin of findings. The `dev-reviewer` reviews with each review skill in place of the `reviewer` and
# the specialized reviewers (decision record 0011), so its findings are of the `reviewer` origin. The specialized origin
# keeps the findings of the reviewers it replaces, recorded before it, and those of the `ux-reviewer`.
REVIEWER_ORIGIN = (REVIEWER, DEV_REVIEWER)
ORIGINS = {REVIEWER: REVIEWER_ORIGIN, SPECIALIZED: tuple(r for r in REVIEWER_ROLES if r not in REVIEWER_ORIGIN), QA: (QA,)}
NOT_APPLICABLE = "n/a"
UNMEASURED = "unmeasured"

Unit = TypeVar("Unit")


# Months


def month_of(moment: str) -> str:
    return moment[:len("2026-11")]


def next_month(month: str) -> datetime.date:
    """The first day of the month after <month>."""
    year, number = (int(part) for part in month.split("-"))

    return datetime.date(year + number // 12, number % 12 + 1, 1)


def matures_on(month: str) -> datetime.date:
    """The day when every issue of the month has had its 30 days for escaped defects."""
    return next_month(month) + ESCAPE_WINDOW


def is_mature(month: str, as_of: str) -> bool:
    return matures_on(month).isoformat() <= as_of


def is_consecutive(month: str, later: str) -> bool:
    return month_of(next_month(month).isoformat()) == later


def moment(text: str) -> datetime.datetime:
    """A UTC time of a CSV file, with or without milliseconds."""
    return datetime.datetime.fromisoformat(text[:-1])


# Issues of a month


def cohort_reason(issue: IssueData, month: str) -> str:
    homologated_at = issue.row["first_to_homologation_at"]

    if issue.row["closed_reason"] in CANCELED:
        return "canceled"

    if homologated_at is None:
        return "no_homologation_date"

    return COHORT if month_of(homologated_at) == month else "other_month"


def cohort_of(dataset: Dataset, month: str) -> list[IssueData]:
    return [issue for issue in dataset.issues if cohort_reason(issue, month) == COHORT]


def cohort_months(dataset: Dataset, last: str) -> list[str]:
    """The months up to <last> with at least one issue in their cohort."""
    months = {month_of(issue.row["first_to_homologation_at"]) for issue in dataset.issues
              if cohort_reason(issue, last) in ("other_month", COHORT)}

    return sorted(month for month in months if month <= last)


def tally(reasons: Sequence[str], found: Iterable[str]) -> list[tuple[str, int]]:
    """How many times each reason was found, in the order of <reasons>."""
    counts = Counter(found)

    return [(reason, counts[reason]) for reason in reasons]


# Series


class Series(NamedTuple):
    """The key of a series; units with different keys are never aggregated."""

    model: str
    tool: str
    toolkit: str
    price: str
    cap: str

    @property
    def label(self) -> str:
        return " · ".join(self)

    @property
    def key(self) -> str:
        return ",".join(self)

    @property
    def without_prices(self) -> Series:
        """The series of what depends neither on prices nor on the idle cap."""
        return self._replace(price=NOT_APPLICABLE, cap=NOT_APPLICABLE)


NO_SERIES = Series(*[NOT_APPLICABLE] * len(Series._fields))


def _model(run: Row) -> str:
    if run["model_id"] is not None:
        return run["model_id"]

    return "several" if run["models"] > 1 else "none"


def series_of(runs: Sequence[Row]) -> Series:
    """Each component is the distinct values of the runs, joined with +."""
    if not runs:
        return Series(*[UNMEASURED] * len(Series._fields))

    components = (
        sorted({_model(run) for run in runs}),
        sorted({run["tool"] for run in runs}),
        sorted({run["toolkit_sha"] or "unknown" for run in runs}),
        sorted({run["price_table_version"] for run in runs}),
        sorted({run["idle_cap_s"] for run in runs}),
    )

    return Series(*("+".join(map(str, component)) for component in components))


def issue_series(issue: IssueData) -> Series:
    return series_of(issue.linked_runs())


def grouped(units: Iterable[Unit], series: Callable[[Unit], Series]) -> list[tuple[Series, list[Unit]]]:
    """The units of each series, the largest series first; without any unit, one empty series."""
    groups: dict[Series, list[Unit]] = {}

    for unit in units:
        groups.setdefault(series(unit), []).append(unit)

    return sorted(groups.items(), key=lambda item: (-len(item[1]), item[0])) or [(NO_SERIES, [])]


# Populations


def has_recorded(issue: IssueData, roles: Iterable[str]) -> bool:
    """Whether one of the roles ran and published a valid record."""
    return any(row["role"] in roles and row["invocations"] for row in issue.role_rows())


def is_reviewed(issue: IssueData) -> bool:
    return has_recorded(issue, REVIEWER_ROLES)


def _transcripts(row: Row) -> int:
    return row["invocations_transcript"] or 0


def has_run(row: Row) -> bool:
    return bool(row["invocations"] or _transcripts(row))


def per_role(issue: IssueData) -> dict[str, list[Row]]:
    """The execution rows of each role; the main agent is not one that is measured."""
    roles: dict[str, list[Row]] = {}

    for row in issue.role_rows():
        if row["role"] != MAIN:
            roles.setdefault(row["role"], []).append(row)

    return roles


def without_record(rows: Sequence[Row]) -> int:
    """How many more transcripts than records of subagents one role of an issue has; negative when fewer."""
    recorded = total(rows, "invocations") - total(rows, "invocations_by_main")

    return sum(map(_transcripts, rows)) - recorded


def measure_reason(issue: IssueData) -> str:
    """Why the issue was not measured completely, or `complete`."""
    measured = per_role(issue)

    if any(row["invocations_transcript"] is None for row in issue.roles):
        return NO_TELEMETRY

    if not any(has_run(row) for rows in measured.values() for row in rows):
        return NOTHING_RAN

    if any(total(rows, "invocations_by_main") for rows in measured.values()):
        return DEV_BY_MAIN

    if any(without_record(rows) < 0 for rows in measured.values()):
        return "missing_transcripts"

    if any(run["incomplete"] for run in issue.linked_runs()):
        return "incomplete_transcripts"

    return COMPLETE


def complete_issues(cohort: Iterable[IssueData]) -> list[IssueData]:
    return [issue for issue in cohort if measure_reason(issue) == COMPLETE]
