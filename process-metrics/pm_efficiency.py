"""The efficiencies: actuals over estimates in time, cost and tokens, per issue and per role (issue #84)."""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Sequence
from dataclasses import dataclass
from typing import NamedTuple

from pm_cohort import (
    DEV_BY_MAIN,
    NO_SERIES,
    NOTHING_RAN,
    Series,
    grouped,
    has_run,
    issue_series,
    series_of,
    tally,
)
from pm_dataset import IssueData, Key, Row, total
from pm_document import (
    DISTRIBUTION_COLUMNS,
    PERCENT,
    RATIO,
    Block,
    Cell,
    Context,
    Fraction,
    Heading,
    Line,
    Marks,
    Number,
    Ratios,
    Raw,
    Table,
    Text,
    counters,
    distribution_cells,
    marks,
    series_cell,
)
from pm_reader import PLANNED_NOT_RUN, UNPLANNED, matching_roles
from pm_shared import FLOAT_DECIMALS, ROLES
from pm_tables import PLANNED_ISSUE

ELIGIBLE = "eligible"
FUNNEL = ("no_planning", "estimated_late", "scope_change", "order_undetermined", ELIGIBLE)
MEASURED = "measured"


class Axis(NamedTuple):
    name: str
    ratio: str
    estimate: str
    # What the estimate predicts: the tokens leave the cache reads out, as the estimates do.
    actual: tuple[str, ...]
    # The counter of the issues whose efficiency is unknown.
    unknown: str


AXES = (
    Axis("time", "eff_time", "estimate_min", ("active_min",), "unmeasured"),
    Axis("cost", "eff_cost", "estimate_usd_eq", ("cost_usd_eq",), "missing_cost"),
    Axis("tokens", "eff_tokens", "estimate_tokens", ("tokens_input", "tokens_cache_creation", "tokens_output"),
         "missing_tokens"),
)
TIME = AXES[0]


@dataclass(frozen=True)
class RoleUnit:
    """One estimate and the executions that match it: `dev` and `devops` are one unit unless both were estimated."""

    role: str
    estimate: Row
    rows: tuple[Row, ...]
    series: Series

    @property
    def is_run(self) -> bool:
        return self.estimate["planned"] != PLANNED_NOT_RUN

    @property
    def is_by_main(self) -> bool:
        return total(self.rows, "invocations_by_main") > 0


@dataclass(frozen=True)
class IssueEfficiency:
    key: Key
    series: Series
    # `measured`, `nothing_ran` or `dev_by_main`.
    status: str
    ratios: dict[str, float | None]
    rework: dict[str, float | None]
    units: tuple[RoleUnit, ...]

    @property
    def shown_status(self) -> str:
        """Without any known axis, nothing was measured."""
        return TIME.unknown if self.status == MEASURED and not self.is_shown else self.status

    @property
    def is_shown(self) -> bool:
        return any(ratio is not None for ratio in self.ratios.values())


def eligibility(issue: IssueData) -> str:
    """Where the issue falls in the population of the efficiencies."""
    if issue.row["planning_status"] != PLANNED_ISSUE:
        return "no_planning"

    if issue.row["estimate_before_doing"] is False:
        return "estimated_late"

    if issue.row["scope_change"]:
        return "scope_change"

    return ELIGIBLE if issue.row["eff_eligible"] else "order_undetermined"


def role_units(issue: IssueData) -> list[RoleUnit]:
    executions = issue.role_rows()
    estimates = {row["role"]: row for row in executions if row["estimate_min"] is not None}
    units = []

    for role, estimate in estimates.items():
        matching = matching_roles(role, estimates)
        rows = tuple(row for row in executions if row["role"] in matching)
        runs = [run for run in issue.linked_runs() if run["role"] in matching]
        units.append(RoleUnit(role, estimate, rows, series_of(runs)))

    return units


def _issue_ratio(units: Sequence[RoleUnit], axis: Axis) -> float | None:
    """The actuals of all units over their estimates, rounded like the ratios that they come from: the error of those
    must not move an issue out of a range. An estimate written as 0 lost its actual with it."""
    ratios = [unit.estimate[axis.ratio] for unit in units]
    estimates = [unit.estimate[axis.estimate] for unit in units]

    if None in ratios or 0 in estimates:
        return None

    actual = math.fsum(ratio * estimate for ratio, estimate in zip(ratios, estimates))

    return round(actual / math.fsum(estimates), FLOAT_DECIMALS)


def _rework(units: Sequence[RoleUnit], axis: Axis) -> float | None:
    """The share of the actuals that came after cycle 1; None when the cycle of any is unknown."""
    rows = [row for unit in units for row in unit.rows if has_run(row)]
    actuals = [[row[column] for column in axis.actual] for row in rows]

    if any(None in cells for cells in actuals) or any(row["cycle"] is None for row in rows):
        return None

    everything = math.fsum(sum(cells) for cells in actuals)
    later = math.fsum(sum(cells) for row, cells in zip(rows, actuals) if row["cycle"] > 1)

    return later / everything if everything else None


def issue_efficiency(issue: IssueData) -> IssueEfficiency:
    """The efficiencies of an eligible issue."""
    units = tuple(role_units(issue))
    ran = [unit for unit in units if unit.is_run]

    if not ran:
        status = NOTHING_RAN
    elif any(unit.is_by_main for unit in ran):
        status = DEV_BY_MAIN
    else:
        status = MEASURED

    ratios = {axis.name: _issue_ratio(ran, axis) if status == MEASURED else None for axis in AXES}
    rework = {axis.name: None if ratios[axis.name] is None else _rework(ran, axis) for axis in AXES}

    return IssueEfficiency(issue.key, issue_series(issue), status, ratios, rework, units)


def eligible_efficiencies(cohort: Sequence[IssueData]) -> list[IssueEfficiency]:
    return [issue_efficiency(issue) for issue in cohort if eligibility(issue) == ELIGIBLE]


# Rows


@dataclass(frozen=True)
class EfficiencyRow:
    """The three axes of one series, of the issues or of one role."""

    series: Series
    n: int
    axes: tuple[Ratios, ...]
    role: str | None = None

    @property
    def marks(self) -> Marks:
        sizes = {ratios.n for ratios in self.axes}

        return marks(min(sizes), "mark_axes_n" if len(sizes) > 1 else None)


def _row(context: Context, scope: str, series: Series, found: Sequence[dict], role: str | None = None) -> EfficiencyRow:
    """<found> has the ratios of one unit each, by axis."""
    axes = []

    for axis in AXES:
        values = [ratios[axis.name] for ratios in found if ratios[axis.name] is not None]
        axes.append(context.ratios(f"{axis.ratio}.{scope}", series, values))

    return EfficiencyRow(series, len(found), tuple(axes), role)


def issue_rows(context: Context, efficiencies: Sequence[IssueEfficiency]) -> list[EfficiencyRow]:
    shown = [efficiency for efficiency in efficiencies if efficiency.is_shown]

    return [
        _row(context, "issue", series, [unit.ratios for unit in units])
        for series, units in grouped(shown, lambda unit: unit.series)
    ]


def _unit_ratios(unit: RoleUnit) -> dict[str, float | None]:
    return {axis.name: unit.estimate[axis.ratio] for axis in AXES}


def _is_measured(unit: RoleUnit) -> bool:
    return any(ratio is not None for ratio in _unit_ratios(unit).values())


def role_rows(context: Context, efficiencies: Sequence[IssueEfficiency]) -> list[EfficiencyRow]:
    measured = [unit for efficiency in efficiencies for unit in efficiency.units
                if not unit.is_by_main and _is_measured(unit)]
    rows = []

    for role in ROLES:
        mine = [unit for unit in measured if unit.role == role]

        if mine:
            rows += [
                _row(context, f"role.{role}", series, [_unit_ratios(unit) for unit in units], role)
                for series, units in grouped(mine, lambda unit: unit.series)
            ]

    return rows or [_row(context, "role", NO_SERIES, [])]


def by_main_rows(context: Context, efficiencies: Sequence[IssueEfficiency]) -> list[tuple[Series, Ratios]]:
    """The declared time of the Dev work of the main agent, with the measured time of the same unit."""
    units = [unit for efficiency in efficiencies for unit in efficiency.units
             if unit.is_by_main and unit.estimate[TIME.ratio] is not None]

    return [
        (series, context.ratios("eff_time.dev_by_main", series, [unit.estimate[TIME.ratio] for unit in found]))
        for series, found in grouped(units, lambda unit: unit.series)
    ]


# Counters


def _pair_counts(cohort: Sequence[IssueData], value: str) -> list[tuple[str, int]]:
    """The (issue, role) pairs with a value of `planned`, per role, of the issues with planning."""
    pairs = {(issue.key, row["role"]) for issue in cohort if issue.row["planning_status"] == PLANNED_ISSUE
             for row in issue.role_rows() if row["planned"] == value}
    counts = Counter(role for _, role in pairs)

    return [(f"{value}: {role}", counts[role]) for role in ROLES if counts[role]] or [(value, 0)]


def exclusion_counts(
    cohort: Sequence[IssueData], efficiencies: Sequence[IssueEfficiency], rows: Sequence[EfficiencyRow]
) -> list[tuple[str, int]]:
    """What is inside the eligible issues, and the roles that were planned or ran on only one side. The zero ratios
    are those of the rows per issue and per role, <rows>."""
    eligible = [issue for issue in cohort if eligibility(issue) == ELIGIBLE]
    statuses = Counter(efficiency.status for efficiency in efficiencies)
    ran = [[unit for unit in efficiency.units if unit.is_run]
           for efficiency in efficiencies if efficiency.status == MEASURED]

    def unknown(axis: Axis) -> int:
        return sum(any(unit.estimate[axis.ratio] is None for unit in units) for units in ran)

    zeros = sum(any(unit.estimate[axis.estimate] == 0 for unit in units for axis in AXES) for units in ran)

    return [
        ("order_not_checkable", sum(issue.row["estimate_before_doing"] is None for issue in eligible)),
        ("scope_unknown", sum(issue.row["scope_change"] is None for issue in eligible)),
        (NOTHING_RAN, statuses[NOTHING_RAN]),
        (DEV_BY_MAIN, statuses[DEV_BY_MAIN]),
        *((axis.unknown, unknown(axis)) for axis in AXES),
        ("zero_estimate", zeros),
        ("zero_ratio", sum(ratios.zeros for row in rows for ratios in row.axes)),
        *_pair_counts(cohort, PLANNED_NOT_RUN),
        *_pair_counts(cohort, UNPLANNED),
    ]


# Blocks

AXIS_COLUMNS = ("n", "median", "quartiles", "geometric", "within")
EFFICIENCY_COLUMNS = tuple(f"col_{axis.name}_{column}" for axis in AXES for column in AXIS_COLUMNS)


def ratio_cells(ratios: Ratios) -> tuple[Cell, ...]:
    return (
        Number(ratios.n),
        *distribution_cells(ratios.distribution, RATIO),
        Number(ratios.geometric, RATIO),
        Fraction(ratios.within, ratios.n),
    )


def _cells(row: EfficiencyRow) -> tuple[Cell, ...]:
    return (
        series_cell(row.series),
        Number(row.n),
        *(cell for ratios in row.axes for cell in ratio_cells(ratios)),
        row.marks,
    )


def _role_cell(row: EfficiencyRow) -> Raw:
    return Raw(row.role or NO_SERIES.model)


def _issue_table(issues: Sequence[IssueData], efficiencies: Sequence[IssueEfficiency]) -> Table:
    found = {efficiency.key: efficiency for efficiency in efficiencies}
    rows = []

    for issue in issues:
        efficiency = found.get(issue.key)
        ratios = {} if efficiency is None else efficiency.ratios
        status = eligibility(issue) if efficiency is None else efficiency.shown_status
        rows.append((
            Raw(issue.key[0]),
            Raw(f"#{issue.key[1]}"),
            series_cell(issue_series(issue)),
            Number(1),
            *(Number(ratios.get(axis.name), RATIO) for axis in AXES),
            Raw(f"`{status}`"),
            marks(1),
        ))

    columns = ("col_project", "col_issue", "col_series", "col_n", *(f"col_{axis.name}" for axis in AXES), "col_status",
               "col_mark")

    return Table("table_eff_issues", columns, tuple(rows))


def _rework_table(context: Context, efficiencies: Sequence[IssueEfficiency]) -> Table:
    rows = []

    for axis in AXES:
        known = [unit for unit in efficiencies if unit.rework[axis.name] is not None]

        for series, units in grouped(known, lambda unit: unit.series):
            found = context.distribution(f"rework_{axis.name}.issue", series, [unit.rework[axis.name] for unit in units])
            rows.append((Text(f"col_{axis.name}"), series_cell(series), Number(found.n),
                         *distribution_cells(found, PERCENT), marks(found.n)))

    return Table("table_rework", ("col_axis", "col_series", "col_n", *DISTRIBUTION_COLUMNS, "col_mark"), tuple(rows))


def efficiency_blocks(
    context: Context, cohort: Sequence[IssueData], efficiencies: Sequence[IssueEfficiency],
    per_issue: Sequence[EfficiencyRow]
) -> list[Block]:
    per_role = role_rows(context, efficiencies)
    main_rows = tuple(
        (series_cell(series), *ratio_cells(ratios), marks(ratios.n))
        for series, ratios in by_main_rows(context, efficiencies)
    )
    time_columns = tuple(f"col_time_{column}" for column in AXIS_COLUMNS)

    return [
        Heading("heading_efficiencies"),
        Table("table_eff_issue", ("col_series", "col_n", *EFFICIENCY_COLUMNS, "col_mark"),
              tuple(_cells(row) for row in per_issue)),
        Table("table_eff_role", ("col_role", "col_series", "col_n", *EFFICIENCY_COLUMNS, "col_mark"),
              tuple((_role_cell(row), *_cells(row)) for row in per_role)),
        Line("note_eff_cost_bias"),
        Line("note_eff_local_order"),
        Table("table_eff_by_main", ("col_series", *time_columns, "col_mark"), main_rows),
        counters("table_eff_funnel", tally(FUNNEL, map(eligibility, cohort))),
        counters("table_eff_exclusions", exclusion_counts(cohort, efficiencies, [*per_issue, *per_role])),
        _issue_table(cohort, efficiencies),
        _rework_table(context, efficiencies),
    ]
