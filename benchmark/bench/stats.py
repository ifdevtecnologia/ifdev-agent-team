"""Descriptive statistics of the measurement reports (decision record 0007, amendment of #84).

Shared measurement code: standard library only. Quantiles are type 7 (linear interpolation) and work
from one value on, which `statistics.quantiles` does not before Python 3.13. There is no arithmetic
mean of ratios and no hypothesis test.
"""

from __future__ import annotations

import math
import random
from collections.abc import Callable, Sequence
from typing import NamedTuple, TypeVar

RESAMPLES = 10_000
LOWER, UPPER = 0.025, 0.975
# One discarded resample in this many is the most an interval tolerates.
DISCARD_LIMIT = 20

Unit = TypeVar("Unit")


class Interval(NamedTuple):
    """The bounds are None when too many resamples had no statistic."""

    low: float | None
    high: float | None
    discarded: int


def quantile(values: Sequence[float], p: float) -> float:
    ordered = sorted(values)

    if not ordered:
        raise ValueError("no values")

    position = (len(ordered) - 1) * p
    below = math.floor(position)
    above = math.ceil(position)

    return ordered[below] + (ordered[above] - ordered[below]) * (position - below)


def median(values: Sequence[float]) -> float:
    return quantile(values, 0.5)


def geometric_mean(values: Sequence[float]) -> float | None:
    """None when a value is zero: leaving it out would bias the result upward."""
    if not values:
        raise ValueError("no values")

    if 0 in values:
        return None

    return math.exp(math.fsum(math.log(value) for value in values) / len(values))


def count_within(values: Sequence[float], low: float, high: float) -> int:
    """How many values are in [low, high], both ends included."""
    return sum(low <= value <= high for value in values)


def ratio_of_sums(pairs: Sequence[tuple[float, float]]) -> float | None:
    """The sum of the numerators over the sum of the denominators; None when there is nothing to divide by."""
    denominator = math.fsum(pair[1] for pair in pairs)

    return math.fsum(pair[0] for pair in pairs) / denominator if denominator else None


def bootstrap_interval(
    units: Sequence[Unit], statistic: Callable[[Sequence[Unit]], float | None], key: str, resamples: int = RESAMPLES
) -> Interval:
    """The 95% percentile interval of <statistic>, resampling whole <units> with replacement, in their order.

    <key> seeds a stream of its own, so one interval never changes another. A resample without a statistic is
    discarded and counted.
    """
    if not units:
        raise ValueError("no units")

    rng = random.Random(key)
    size = len(units)
    found = []

    for _ in range(resamples):
        value = statistic([units[int(rng.random() * size)] for _ in range(size)])

        if value is not None:
            found.append(value)

    discarded = resamples - len(found)

    if discarded * DISCARD_LIMIT > resamples:
        return Interval(None, None, discarded)

    return Interval(quantile(found, LOWER), quantile(found, UPPER), discarded)
