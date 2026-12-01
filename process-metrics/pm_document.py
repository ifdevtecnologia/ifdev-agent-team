"""The report before any language (issue #84): headings, lines and tables that name their texts by key and hold the
numbers as they were computed. Each language renders this one result, so the numbers cannot differ."""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import NamedTuple, Union

from pm_cohort import Series, Unit
from pm_shared import bootstrap_interval, count_within, geometric_mean, median, quantile

# Kinds of numbers, and their decimals.
COUNT = "count"
MINUTES = "minutes"
HOURS = "hours"
USD = "usd"
TOKENS = "tokens"
RATIO = "ratio"
PERCENT = "percent"
DECIMALS = {COUNT: 0, TOKENS: 0, MINUTES: 1, HOURS: 2, USD: 4, RATIO: 2, PERCENT: 1}
MIN_QUARTILES = 4
MIN_INTERVAL = 5
SMALL_N = 20
LOW_RATIO, HIGH_RATIO = 0.5, 2
SMALL = "mark_small_n"


# Statistics of a row


@dataclass(frozen=True)
class Estimate:
    """One value with the interval of its series; the bounds are None when there is none to show."""

    n: int
    value: float | None = None
    low: float | None = None
    high: float | None = None


@dataclass(frozen=True)
class Distribution:
    """What the rows of measured values show; unknown fields are None."""

    median: Estimate
    low: float | None = None
    high: float | None = None

    @property
    def n(self) -> int:
        return self.median.n


@dataclass(frozen=True)
class Ratios:
    """A distribution of ratios of actuals to estimates."""

    distribution: Distribution
    geometric: float | None = None
    within: int | None = None
    zeros: int = 0

    @property
    def n(self) -> int:
        return self.distribution.n


@dataclass(frozen=True)
class Context:
    """The seed and the month of the streams of one month's intervals."""

    seed: int
    month: str

    def estimate(
        self, metric: str, series: Series, units: Sequence[Unit], statistic: Callable[[Sequence[Unit]], float | None]
    ) -> Estimate:
        """<units> are one per issue, in the order of the issues; <metric> holds the scope."""
        if not units:
            return Estimate(0)

        value = statistic(units)

        if value is None or len(units) < MIN_INTERVAL:
            return Estimate(len(units), value)

        interval = bootstrap_interval(units, statistic, f"{self.seed}|{metric}|{self.month}|{series.key}")

        return Estimate(len(units), value, interval.low, interval.high)

    def distribution(self, metric: str, series: Series, values: Sequence[float]) -> Distribution:
        estimate = self.estimate(metric, series, values, median)

        if len(values) < MIN_QUARTILES:
            return Distribution(estimate)

        return Distribution(estimate, quantile(values, 0.25), quantile(values, 0.75))

    def ratios(self, metric: str, series: Series, values: Sequence[float]) -> Ratios:
        distribution = self.distribution(metric, series, values)

        zeros = sum(value == 0 for value in values)

        if len(values) < 2:
            return Ratios(distribution, zeros=zeros)

        return Ratios(distribution, geometric_mean(values), count_within(values, LOW_RATIO, HIGH_RATIO), zeros)


# Cells: the text of every language is in the catalogs, except for the Raw one


@dataclass(frozen=True)
class Raw:
    """An alias, a series, a date or a counter name: the same in every language."""

    text: str


@dataclass(frozen=True)
class Text:
    key: str


@dataclass(frozen=True)
class Number:
    value: float | None
    kind: str = COUNT


@dataclass(frozen=True)
class Spread:
    """The first and third quartiles."""

    low: float | None
    high: float | None
    kind: str


@dataclass(frozen=True)
class WithInterval:
    estimate: Estimate
    kind: str


@dataclass(frozen=True)
class Fraction:
    """k/N and its percentage."""

    part: int | None
    whole: int


class Marks(NamedTuple):
    keys: tuple[str, ...]


Cell = Union[Raw, Text, Number, Spread, WithInterval, Fraction, Marks]


# Blocks


@dataclass(frozen=True)
class Heading:
    key: str
    params: Mapping[str, object] = field(default_factory=dict)
    level: int = 2


@dataclass(frozen=True)
class Line:
    """A paragraph; the parameters are cells or plain text that is the same in every language."""

    key: str
    params: Mapping[str, object] = field(default_factory=dict)


@dataclass(frozen=True)
class Table:
    caption: str
    columns: tuple[str, ...]
    rows: tuple[tuple[Cell, ...], ...]
    params: Mapping[str, object] = field(default_factory=dict)


Block = Union[Heading, Line, Table]


# Columns and cells that several tables share


def marks(smallest: int, *others: str | None) -> Marks:
    """The small-N mark of a row, and the others that apply to it."""
    small = (SMALL,) if smallest < SMALL_N else ()

    return Marks((*small, *(key for key in others if key)))


def series_cell(series: Series) -> Raw:
    return Raw(series.label)


def distribution_cells(distribution: Distribution, kind: str) -> tuple[Cell, ...]:
    return WithInterval(distribution.median, kind), Spread(distribution.low, distribution.high, kind)


DISTRIBUTION_COLUMNS = ("col_median", "col_quartiles")


def counters(caption: str, counts: Iterable[tuple[str, int]]) -> Table:
    """One row per counter; the names are the same in every language."""
    rows = tuple((Raw(f"`{name}`"), Number(count)) for name, count in counts)

    return Table(caption, ("col_counter", "col_count"), rows)
