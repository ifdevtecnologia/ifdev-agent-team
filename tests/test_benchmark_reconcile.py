"""Tests for the cost reconciliation (benchmark/bench/reconcile.py, issue #90 AC21 and AC22)."""

from __future__ import annotations

import sys
import unittest
from decimal import Decimal

from benchmark_support import BENCH_DIR

sys.path.insert(0, str(BENCH_DIR))

from bench.reconcile import ReconInput, reconcile  # noqa: E402


def run(run_id: str, total: float | None, *costs: float | None, source: str = "result", roles: tuple[str, ...] | None = None,
        incomplete: bool = False) -> ReconInput:
    return ReconInput(run_id, source, total, roles or ("transcript",) * len(costs), costs, incomplete)


class ReconcileTests(unittest.TestCase):
    def test_ac21_exactly_five_percent_passes_and_five_point_zero_one_fails(self) -> None:
        passing = reconcile([run("r1", 1.00, 0.70, 0.35)])
        failing = reconcile([run("r1", 1.00, 0.7001, 0.35)])
        below = reconcile([run("r1", 1.00, 0.95)])

        self.assertEqual((passing.aggregate_pct, passing.verdict), (Decimal("5.00"), "pass"))
        self.assertEqual((failing.aggregate_pct, failing.verdict), (Decimal("5.01"), "fail"))
        self.assertEqual((below.aggregate_pct, below.verdict), (Decimal("-5.00"), "pass"))
        self.assertEqual(reconcile([run("r1", 1.00, 0.9499)]).verdict, "fail")
        self.assertEqual(reconcile([run("r1", 1.00, 0.70, 0.35)], tolerance_pct=4.99).verdict, "fail")

    def test_ac21_per_run_differences_aggregate_over_sums_and_exclusions_by_reason(self) -> None:
        result = reconcile([
            run("r1", 2.00, 1.00, 1.20),
            run("r2", 1.00, 0.90),
            run("r3", 1.00, 0.50, source="transcript"),
            run("r4", 1.00, 0.50, source="none"),
            run("r5", 1.00, None, 0.50),
            run("r6", 1.00, 0.50, 0.10, roles=("transcript", "none")),
            run("r7", 1.00, 0.50, incomplete=True),
        ])

        self.assertEqual(result.per_run, (("r1", Decimal("10.00")), ("r2", Decimal("-10.00"))))
        self.assertEqual(result.aggregate_pct, Decimal("3.33"))
        self.assertEqual(result.verdict, "pass")
        self.assertEqual(result.excluded, {"cost_source_not_result": 2, "role_unpriced": 1, "role_source_none": 1,
                                           "transcript_incomplete": 1})

    def test_ac22_zero_or_missing_total_is_excluded_without_division(self) -> None:
        result = reconcile([run("r1", 0.0, 0.10), run("r2", None, 0.10), run("r3", -1.0, 0.10)])

        self.assertEqual((result.per_run, result.aggregate_pct, result.verdict), ((), None, "no_data"))
        self.assertEqual(result.excluded, {"total_cost_missing_or_zero": 3})
        self.assertEqual(reconcile([]).verdict, "no_data")

    def test_rounding_is_half_up_to_two_decimals(self) -> None:
        self.assertEqual(reconcile([run("r1", 1.00, 1.00005)]).per_run[0][1], Decimal("0.01"))
        self.assertEqual(reconcile([run("r1", 1.00, 1.000049)]).per_run[0][1], Decimal("0.00"))

    def test_a_tiny_positive_total_is_reconciled_without_a_precision_error(self) -> None:
        for total in (1e-30, 5e-324):
            with self.subTest(total=total):
                result = reconcile([run("r1", total, 1.7e308)])

                self.assertEqual(result.verdict, "fail")
                self.assertGreater(result.per_run[0][1], Decimal(10) ** 300)


if __name__ == "__main__":
    unittest.main()
