"""Tests for the shared statistics (benchmark/bench/stats.py, issue #84 AC13 to AC18)."""

from __future__ import annotations

import sys
import unittest

from benchmark_support import BENCH_DIR

sys.path.insert(0, str(BENCH_DIR))

from bench import stats  # noqa: E402

FOUR = (0.5, 1.1, 1.4, 2.2)
SIX = (0.5, 0.8, 1.1, 1.4, 2.2, 3.0)
EFF_KEY = "84|eff_time.issue|2026-11|S1"
# (applied, decided) of five issues.
DECISIONS = ((2, 3), (0, 0), (1, 2), (3, 3), (0, 1))


class DescriptiveTests(unittest.TestCase):
    def test_ac13_golden_quantiles(self) -> None:
        for values, expected in ((FOUR, (0.95, 1.25, 1.60)), (SIX, (0.875, 1.25, 2.0))):
            with self.subTest(values=values):
                found = [stats.quantile(values, p) for p in (0.25, 0.5, 0.75)]

                for value, golden in zip(found, expected):
                    self.assertAlmostEqual(value, golden, places=12)

                self.assertEqual(stats.median(values), found[1])

    def test_quantiles_of_one_value_and_of_unsorted_values(self) -> None:
        self.assertEqual([stats.quantile([3.5], p) for p in (0, 0.25, 1)], [3.5] * 3)
        self.assertEqual(stats.median((3, 1, 2)), 2)
        self.assertEqual(stats.median((4, 1, 3, 2)), 2.5)

    def test_ac13_golden_geometric_means(self) -> None:
        self.assertEqual(f"{stats.geometric_mean(FOUR):.6f}", "1.140849")
        self.assertEqual(f"{stats.geometric_mean(SIX):.6f}", "1.263342")

    def test_ac16_a_zero_ratio_has_no_geometric_mean(self) -> None:
        self.assertIsNone(stats.geometric_mean([1.0, 0.0, 2.0]))

    def test_ac13_golden_shares_in_range(self) -> None:
        self.assertEqual([stats.count_within(values, 0.5, 2) for values in (FOUR, SIX)], [3, 4])

    def test_ac16_the_ends_of_the_range_are_inside(self) -> None:
        self.assertEqual(stats.count_within((0.5, 2, 0.499999, 2.000001), 0.5, 2), 2)

    def test_ratio_of_sums(self) -> None:
        self.assertAlmostEqual(stats.ratio_of_sums(DECISIONS), 0.666667, places=6)
        self.assertEqual(stats.ratio_of_sums([(0, 3)]), 0)

        for empty in ((), ((0, 0),), ((2, 0),)):
            self.assertIsNone(stats.ratio_of_sums(empty))

    def test_no_values_is_an_error(self) -> None:
        for call in (lambda: stats.median([]), lambda: stats.geometric_mean([]),
                     lambda: stats.bootstrap_interval([], stats.median, "k")):
            with self.assertRaises(ValueError):
                call()


class BootstrapTests(unittest.TestCase):
    def assert_interval(self, found: stats.Interval, low: str, high: str, discarded: int) -> None:
        self.assertEqual((f"{found.low:.6f}", f"{found.high:.6f}", found.discarded), (low, high, discarded))

    def test_ac14_golden_intervals(self) -> None:
        self.assert_interval(stats.bootstrap_interval(SIX, stats.median, EFF_KEY), "0.650000", "2.600000", 0)
        self.assert_interval(stats.bootstrap_interval(SIX, stats.geometric_mean, EFF_KEY), "0.789410", "2.039054", 0)
        self.assert_interval(
            stats.bootstrap_interval(DECISIONS, stats.ratio_of_sums, "84|M6b|2026-11|S1"), "0.250000", "0.909091", 6)
        self.assert_interval(stats.bootstrap_interval([1.3] * 6, stats.median, EFF_KEY), "1.300000", "1.300000", 0)

    def test_ac17_one_key_gives_one_interval(self) -> None:
        first = stats.bootstrap_interval(SIX, stats.geometric_mean, EFF_KEY)
        self.assertEqual(stats.bootstrap_interval(SIX, stats.geometric_mean, EFF_KEY), first)
        self.assertNotEqual(stats.bootstrap_interval(SIX, stats.geometric_mean, "85" + EFF_KEY[2:]), first)

    def test_ac16_more_than_5_percent_discarded_has_no_interval(self) -> None:
        for discarded, is_shown in ((499, True), (500, True), (501, False)):
            with self.subTest(discarded=discarded):
                values = iter([None] * discarded + [1.0] * (stats.RESAMPLES - discarded))
                found = stats.bootstrap_interval([1, 2], lambda _, values=values: next(values), "k")
                self.assertEqual(found.discarded, discarded)
                self.assertEqual((found.low, found.high), (1.0, 1.0) if is_shown else (None, None))


if __name__ == "__main__":
    unittest.main()
