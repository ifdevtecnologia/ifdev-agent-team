"""The trend: the headline values of each month, one block per unbroken series (issue #84)."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Sequence
from typing import Protocol, TypeVar

from pm_cohort import Series, cohort_of, is_mature
from pm_dataset import Dataset
from pm_document import (
    RATIO,
    Block,
    Cell,
    Context,
    Heading,
    Line,
    Number,
    Raw,
    Table,
    WithInterval,
    series_cell,
)
from pm_efficiency import AXES, EfficiencyRow, eligible_efficiencies, issue_rows
from pm_quality import ESCAPE_COLUMNS, GP1, MonthQuality, escape_cells


class SeriesRow(Protocol):
    series: Series
    n: int


AnyRow = TypeVar("AnyRow", bound=SeriesRow)
MonthRows = tuple[str, Sequence[AnyRow]]


def blocks(months: Iterable[MonthRows]) -> list[list[tuple[str, AnyRow]]]:
    """The rows of each series, month by month. A month with only other series ends the block of a series: what comes
    after another series is a new block, so nothing connects the two."""
    found: list[list[tuple[str, AnyRow]]] = []
    running: dict[Series, list[tuple[str, AnyRow]]] = {}

    for month, rows in months:
        current = {}

        for row in rows:
            if not row.n:
                continue

            block = running.get(row.series)

            if block is None:
                block = []
                found.append(block)

            block.append((month, row))
            current[row.series] = block

        running = current or running

    return found


def _tables(
    caption: str, columns: tuple[str, ...], found: Iterable[Sequence[tuple[str, AnyRow]]],
    cells: Callable[[str, AnyRow], tuple[Cell, ...]]
) -> list[Block]:
    tables = [
        Table(caption, ("col_month", *columns), tuple((Raw(month), *cells(month, row)) for month, row in block),
              {"block": str(number)})
        for number, block in enumerate(found, start=1)
    ]

    return tables or [Table(caption, ("col_month", *columns), (), {"block": "1"})]


def month_efficiencies(seed: int, dataset: Dataset, months: Iterable[str]) -> list[MonthRows]:
    return [
        (month, issue_rows(Context(seed, month), eligible_efficiencies(cohort_of(dataset, month)))) for month in months
    ]


def _efficiency_cells(row: EfficiencyRow) -> tuple[Cell, ...]:
    medians = [cell for ratios in row.axes
               for cell in (Number(ratios.n), WithInterval(ratios.distribution.median, RATIO))]

    return series_cell(row.series), *medians, row.marks


def trend_blocks(
    efficiencies: Iterable[MonthRows], qualities: Iterable[MonthQuality], warned: set, as_of: str
) -> list[Block]:
    mature = [quality for quality in qualities if is_mature(quality.month, as_of)]
    quality_marks = {quality.month: quality.mark for quality in mature}
    medians = tuple(f"col_{axis.name}_{column}" for axis in AXES for column in ("n", "median"))

    def quality_cells(month: str, row) -> tuple[Cell, ...]:
        return escape_cells(row, GP1 if (month, row.series) in warned else None, quality_marks[month])

    return [
        Heading("heading_trend"),
        Line("note_trend"),
        *_tables("table_trend_eff", ("col_series", *medians, "col_mark"), blocks(efficiencies),
                 lambda month, row: _efficiency_cells(row)),
        *_tables("table_trend_escapes", ESCAPE_COLUMNS, blocks((quality.month, quality.rows) for quality in mature),
                 quality_cells),
    ]
