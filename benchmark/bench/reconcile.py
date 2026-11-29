"""Reconciliation of the per-role cost estimates with the reported total (plan §4.7).

Shared measurement code (decision record 0007): standard library only. For each run, the
difference in percent between the sum of its roles' `cost_usd_est` and its `total_cost_usd`; over
all reconciled runs, the difference between the sums and the gate verdict (within ±5%, inclusive,
after rounding to two decimals). Runs that cannot be compared are excluded and counted by reason.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from decimal import ROUND_HALF_UP, Decimal, localcontext

DEFAULT_TOLERANCE_PCT = 5.0
CENT = Decimal("0.01")
# Enough digits to quantize any ratio of two finite floats (about 10**632 at most) to the cent.
PRECISION = 700
# Exclusion reasons, in the order they are checked; a run counts under its first reason only.
REASONS = (
    "cost_source_not_result",
    "total_cost_missing_or_zero",
    "role_source_none",
    "role_unpriced",
    "transcript_incomplete",
)
VERDICTS = ("pass", "fail", "no_data")


@dataclass(frozen=True)
class ReconInput:
    """One run: where its total came from, the total, and each role's source and estimate.
    <incomplete> marks a run whose transcripts had skipped lines or invocations without a transcript."""

    run_id: str
    cost_source: str
    total_cost_usd: float | None
    role_sources: Sequence[str]
    role_costs: Sequence[float | None]
    incomplete: bool = False


@dataclass(frozen=True)
class ReconResult:
    per_run: tuple[tuple[str, Decimal], ...]
    aggregate_pct: Decimal | None
    verdict: str
    excluded: dict[str, int]


def _decimal(value: float) -> Decimal:
    return Decimal(repr(value))


def _pct(estimate: Decimal, total: Decimal) -> Decimal:
    with localcontext() as context:
        context.prec = PRECISION

        return ((estimate - total) / total * 100).quantize(CENT, rounding=ROUND_HALF_UP)


def exclusion_reason(item: ReconInput) -> str | None:
    if item.cost_source != "result":
        return "cost_source_not_result"

    if item.total_cost_usd is None or item.total_cost_usd <= 0:
        return "total_cost_missing_or_zero"

    if any(source == "none" for source in item.role_sources):
        return "role_source_none"

    if any(cost is None for cost in item.role_costs):
        return "role_unpriced"

    if item.incomplete:
        return "transcript_incomplete"

    return None


def reconcile(items: Iterable[ReconInput], tolerance_pct: float = DEFAULT_TOLERANCE_PCT) -> ReconResult:
    per_run, excluded = [], Counter()
    estimate_sum = total_sum = Decimal(0)

    for item in items:
        reason = exclusion_reason(item)

        if reason:
            excluded[reason] += 1
            continue

        estimate = sum((_decimal(cost) for cost in item.role_costs), Decimal(0))
        total = _decimal(item.total_cost_usd)
        per_run.append((item.run_id, _pct(estimate, total)))
        estimate_sum += estimate
        total_sum += total

    if not per_run:
        return ReconResult((), None, "no_data", dict(excluded))

    aggregate = _pct(estimate_sum, total_sum)
    verdict = "pass" if abs(aggregate) <= _decimal(tolerance_pct) else "fail"

    return ReconResult(tuple(per_run), aggregate, verdict, dict(excluded))
