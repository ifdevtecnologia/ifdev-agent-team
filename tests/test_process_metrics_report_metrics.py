"""Tests of the numbers of the monthly report on synthetic CSV files: the hand-checked values of issue #84, before
they are formatted, and how they are displayed."""

from __future__ import annotations

import sys
import unittest
from unittest import mock

from process_metrics_report_support import (
    AS_OF,
    EXTRACTOR_DIR,
    MONTH,
    OTHER_MODEL,
    PRICES,
    QUALITY_SERIES,
    SERIES,
    Document,
    Extraction,
    ReportTestCase,
    bug,
    effort,
    escaped,
    estimate,
    estimation,
    finding,
    invocation,
    issue,
    mark_keys,
    not_run,
    value,
)

sys.path.insert(0, str(EXTRACTOR_DIR))

import pm_cohort  # noqa: E402
import pm_dataset  # noqa: E402
import pm_document  # noqa: E402
import pm_efficiency  # noqa: E402
import pm_effort  # noqa: E402
import pm_flow  # noqa: E402
import pm_quality  # noqa: E402
import pm_render  # noqa: E402
import pm_trend  # noqa: E402

AXES = ("time", "cost", "tokens")
SHA = "a" * 40


def spread(cell: object) -> tuple:
    return cell.low, cell.high


def medians(row: dict) -> list:
    return [value(row[f"col_{axis}_median"]) for axis in AXES]


def example() -> Extraction:
    """p1#101 of the specification: dev in two cycles, reviewer, and qa that did not run."""
    return Extraction([issue(101)], [
        effort(101, "dev", 1, minutes=30, usd=0.9, tokens=(60000, 10000, 2000, 5), **estimate(40, 1, 100000, 1.25, 1.5, 1.2)),
        effort(101, "dev", 2, minutes=20, usd=0.6, tokens=(40000, 6000, 2000, 5)),
        effort(101, "reviewer", minutes=5, usd=0.25, tokens=(20000, 5000, 5000, 5), **estimate(10, 0.25, 20000, 0.5, 1, 1.5)),
        not_run(101, "qa"),
    ], runs=[invocation(101), invocation(101, "reviewer")])


def devs(ratios: list, start: int = 1, month: str = "2026-11", **run: object) -> Extraction:
    """One issue per ratio, the same in the three axes."""
    numbers = range(start, start + len(ratios))

    return Extraction(
        [issue(number, homologated=f"{month}-10T14:00:00Z") for number in numbers],
        [effort(number, "dev", minutes=1, **estimate(10, 1, 100, ratio, ratio, ratio))
         for number, ratio in zip(numbers, ratios)],
        runs=[invocation(number, **run) for number in numbers],
    )


class MonthTests(ReportTestCase):
    def test_ac27_the_month_is_the_utc_month_of_the_first_homologation(self) -> None:
        issues = [issue(1, homologated="2026-11-30T23:59:59Z"), issue(2, homologated="2026-12-01T00:00:00Z"),
                  issue(3, homologated="2026-11-01T00:00:00Z", last_to_homologation_at="2026-12-02T00:00:00Z"),
                  issue(4, homologated=None), issue(5, closed_reason="not_planned"), issue(6, closed_reason="duplicate"),
                  issue(7, closed_at="2026-11-20T00:00:00Z", closed_reason="completed")]
        document = self.build(Extraction(issues))
        self.assertEqual(document.counts("table_cohort"),
                         {"canceled": 2, "no_homologation_date": 1, "other_month": 1, "cohort": 3})
        self.assertEqual(document.counts("table_measurement")["open_issues"], 2)

    def test_ac27_a_month_is_in_progress_until_the_next_one_starts(self) -> None:
        for as_of, expected in (("2026-11-30", True), ("2026-12-01", False)):
            self.assertEqual("line_in_progress" in self.build(Extraction(), as_of=as_of).lines(), expected)

    def test_months_across_years(self) -> None:
        self.assertEqual(pm_cohort.next_month("2026-12").isoformat(), "2027-01-01")
        self.assertTrue(pm_cohort.is_consecutive("2026-12", "2027-01"))
        self.assertFalse(pm_cohort.is_consecutive("2026-11", "2027-01"))


class SeriesTests(ReportTestCase):
    def test_ac28_components(self) -> None:
        run = {"model_id": OTHER_MODEL, "models": 1, "tool": "claude-code", "toolkit_sha": None,
               "price_table_version": PRICES, "idle_cap_s": 60}
        cases = (
            ([], "unmeasured,unmeasured,unmeasured,unmeasured,unmeasured"),
            ([run], f"{OTHER_MODEL},claude-code,unknown,{PRICES},60"),
            ([run, {**run, "model_id": "claude-opus-5-5", "idle_cap_s": 300, "price_table_version": "v2"}],
             f"claude-opus-5-5+{OTHER_MODEL},claude-code,unknown,{PRICES}+v2,60+300"),
            ([{**run, "model_id": None, "models": 2}], f"several,claude-code,unknown,{PRICES},60"),
            ([{**run, "model_id": None, "models": 0}], f"none,claude-code,unknown,{PRICES},60"),
            ([{**run, "toolkit_sha": SHA}], f"{OTHER_MODEL},claude-code,{SHA},{PRICES},60"),
        )

        for runs, expected in cases:
            self.assertEqual(pm_cohort.series_of(runs).key, expected)

    def test_ac28_different_series_are_never_pooled(self) -> None:
        both = devs([1.0, 2.0, 3.0])
        other = devs([9.0], start=4, model_id=OTHER_MODEL)

        for name, rows in both.rows.items():
            rows += other.rows[name]

        rows = self.build(both).rows("table_eff_issue")
        self.assertEqual([(row["col_series"].text, row["col_n"].value) for row in rows],
                         [(SERIES.label, 3), (SERIES._replace(model=OTHER_MODEL).label, 1)])
        self.assertEqual([medians(row) for row in rows], [[2.0] * 3, [9.0] * 3])

    def test_ac28_a_new_price_version_breaks_costs_but_not_quality(self) -> None:
        extraction = Extraction([issue(1), issue(2)], [effort(1, "qa"), effort(2, "qa")],
                                runs=[invocation(1, "qa"), invocation(2, "qa", price_table_version="v2")])
        prices = [mock.Mock(version=version, model_id="claude-opus-5-5") for version in (PRICES, "v2")]

        with mock.patch.object(pm_dataset, "load_prices", return_value=prices):
            document = self.build(extraction)

        self.assertEqual([row["col_n"].value for row in document.rows("table_gp2")], [1, 1])
        (row,) = document.rows("table_escapes")
        self.assertEqual((row["col_series"].text, row["col_n_m4"].value),
                         (f"{SERIES.model} · claude-code · unknown · n/a · n/a", 2))

    def test_ac29_a_filled_toolkit_breaks_the_series(self) -> None:
        extraction = Extraction([issue(1), issue(2)], [effort(1, "qa"), effort(2, "qa")],
                                runs=[invocation(1, "qa"), invocation(2, "qa", toolkit_sha=SHA)])
        series = [row["col_series"].text for row in self.build(extraction).rows("table_escapes")]
        self.assertEqual(len(series), 2)
        self.assertIn(SHA, series[0] + series[1])
        self.assertIn("note_toolkit", self.build(extraction).lines())

    def test_ac28_every_metric_row_shows_a_series_and_every_row_an_n(self) -> None:
        document = self.build(example())

        for block in document.blocks:
            if isinstance(block, pm_document.Table) and "col_counter" not in block.columns:
                self.assertIn("col_series", block.columns, block.caption)
                self.assertIn("col_mark", block.columns, block.caption)
                self.assertTrue(any(name.startswith("col_n") or name.endswith("_n") for name in block.columns), block.caption)
                position = block.columns.index("col_series")

                for row in block.rows:
                    self.assertEqual(row[position].text.count(" · "), 4)


class SmallNTests(ReportTestCase):
    def test_ac15_what_each_n_shows(self) -> None:
        ratios = [0.4 + 0.1 * number for number in range(20)]

        for n, has_quartiles, has_interval in ((1, 0, 0), (3, 0, 0), (4, 1, 0), (5, 1, 1), (19, 1, 1), (20, 1, 1)):
            with self.subTest(n=n):
                (row,) = self.build(devs(ratios[:n])).rows("table_eff_issue")
                self.assertEqual(row["col_time_n"].value, n)
                estimate = row["col_time_median"].estimate
                self.assertIsNotNone(estimate.value)
                self.assertEqual(estimate.low is not None, bool(has_interval))
                self.assertEqual(row["col_time_quartiles"].low is not None, bool(has_quartiles))
                self.assertEqual(row["col_time_geometric"].value is not None, n > 1)
                self.assertEqual("mark_small_n" in mark_keys(row), n < 20)

    def test_ac15_n_0_shows_nothing(self) -> None:
        (row,) = self.build(Extraction()).rows("table_eff_issue")
        self.assertEqual(medians(row), [None] * 3)
        self.assertEqual((row["col_n"].value, mark_keys(row)), (0, ("mark_small_n",)))

    def test_ac14_the_interval_is_the_golden_one(self) -> None:
        """The stream is of the row alone: its metric with the scope, its month and its series."""
        ratios = [0.5, 0.8, 1.1, 1.4, 2.2, 3.0]
        (row,) = self.build(devs(ratios)).rows("table_eff_issue")
        context = pm_document.Context(84, MONTH)
        self.assertEqual(row["col_time_median"].estimate, context.estimate(
            "eff_time.issue", SERIES, ratios, pm_document.median))
        golden = context.estimate("eff_time.issue", mock.Mock(key="S1"), ratios, pm_document.median)
        self.assertAlmostEqual(golden.low, 0.65)
        self.assertAlmostEqual(golden.high, 2.60)
        self.assertAlmostEqual(row["col_time_geometric"].value, 1.263342, places=6)
        self.assertEqual((row["col_time_within"].part, row["col_time_within"].whole), (4, 6))
        self.assertEqual(spread(row["col_time_quartiles"]), (0.875, 2.0))

    def test_ac14_the_order_of_the_rows_of_the_files_changes_nothing(self) -> None:
        ratios = [0.5, 0.8, 1.1, 1.4, 2.2, 3.0]
        extraction = devs(ratios)
        first = self.report(extraction)

        for rows in extraction.rows.values():
            rows.reverse()

        self.assertEqual(self.report(extraction), first)

    def test_ac17_another_metric_row_changes_no_interval(self) -> None:
        extraction = devs([0.5, 0.8, 1.1, 1.4, 2.2])
        before = self.build(extraction).rows("table_eff_issue")
        extraction.rows["role_effort.csv"] += [
            effort(number, "reviewer", minutes=5, planned="unplanned") for number in range(1, 6)]
        after = self.build(extraction)
        self.assertEqual(after.rows("table_eff_issue"), before)
        self.assertEqual(len(after.rows("table_effort_shares")), 2)

    def test_ac16_a_zero_ratio_is_kept_and_counted(self) -> None:
        document = self.build(devs([0.0, 1.0]))
        (row,) = document.rows("table_eff_issue")
        self.assertEqual((value(row["col_time_median"]), row["col_time_geometric"].value), (0.5, None))
        # Three axes, in the row of the issues and in the one of dev.
        self.assertEqual(document.counts("table_eff_exclusions")["zero_ratio"], 6)

    def test_ac16_an_interval_with_too_many_discarded_resamples_is_unknown(self) -> None:
        context = pm_document.Context(84, MONTH)
        # A resample without the only decided issue happens about a third of the time.
        found = context.estimate("M6b", SERIES, [(1, 1), (0, 0), (0, 0), (0, 0), (0, 0)], pm_quality.ratio_of_sums)
        self.assertEqual((found.value, found.low, found.high), (1.0, None, None))
        self.assertEqual(pm_render.render_cell(pm_document.WithInterval(found, "percent"), {}), "100.0% [n/a]")


class DisplayTests(unittest.TestCase):
    def test_ac30_formats(self) -> None:
        cases = ((1.25, "minutes", "1.2"), (0.875, "ratio", "0.88"), (1.23456, "usd", "1.2346"), (1234.5, "tokens", "1234"),
                 (2 / 3, "percent", "66.7%"), (0.1125, "percent", "11.2%"), (4, "hours", "4.00"), (3, "count", "3"),
                 (0, "usd", "0"), (0.0, "percent", "0%"), (0.00001, "usd", "0.0000"), (None, "ratio", "n/a"))

        for number, kind, expected in cases:
            self.assertEqual(pm_render.format_number(number, kind), expected)

    def test_ac15_intervals(self) -> None:
        cases = ((pm_document.Estimate(0), "n/a"), (pm_document.Estimate(1, 1.1), "1.10"),
                 (pm_document.Estimate(4, 1.1), "1.10 [n/a (N < 5)]"), (pm_document.Estimate(5, 1.1), "1.10 [n/a]"),
                 (pm_document.Estimate(6, 1.25, 0.65, 2.6), "1.25 [0.65; 2.60]"))

        for found, expected in cases:
            self.assertEqual(pm_render.render_cell(pm_document.WithInterval(found, "ratio"), {}), expected)

        self.assertEqual(pm_render.render_cell(pm_document.Fraction(4, 6), {}), "4/6 (66.7%)")
        self.assertEqual(pm_render.render_cell(pm_document.Spread(0.875, 2, "ratio"), {}), "0.88–2.00")


class EfficiencyTests(ReportTestCase):
    def test_ac31_the_efficiencies_of_an_issue(self) -> None:
        document = self.build(example())
        (row,) = document.rows("table_eff_issue")

        for found, expected in zip(medians(row), (1.10, 1.40, 1.25)):
            self.assertAlmostEqual(found, expected)

        self.assertEqual([row["col_n"].value, row["col_time_n"].value], [1, 1])
        (line,) = document.rows("table_eff_issues")
        self.assertEqual((line["col_project"].text, line["col_issue"].text, line["col_status"].text), ("p1", "#101", "`measured`"))

    def test_ac31_the_three_axes_come_first_with_the_same_columns(self) -> None:
        blocks = self.build(example()).blocks
        table = next(block for block in blocks if isinstance(block, pm_document.Table))
        self.assertEqual(table.caption, "table_eff_issue")
        groups = [[name[len(f"col_{axis}_"):] for name in table.columns if name.startswith(f"col_{axis}_")] for axis in AXES]
        self.assertEqual(groups, [["n", "median", "quartiles", "geometric", "within"]] * 3)
        self.assertEqual(table.columns[2:-1], tuple(f"col_{axis}_{name}" for axis in AXES for name in groups[0]))
        headings = [block.key for block in blocks if isinstance(block, pm_document.Heading)]
        self.assertEqual(headings[:2], ["title", "heading_efficiencies"])

    def test_ac31_per_role(self) -> None:
        document = self.build(example())
        self.assertEqual(medians(document.row("table_eff_role", role="dev")), [1.25, 1.5, 1.2])
        self.assertEqual(medians(document.row("table_eff_role", role="reviewer")), [0.5, 1.0, 1.5])
        self.assertEqual(len(document.rows("table_eff_role")), 2)

    def test_ac32_the_funnel_counts_each_issue_once(self) -> None:
        late = {"eff_eligible": False}
        issues = [issue(1, planning_status="no_planning", estimate_before_doing=None, **late),
                  issue(2, estimate_before_doing=False, scope_change=True, **late), issue(3, scope_change=True, **late),
                  issue(4, estimate_before_doing=None, **late), issue(5),
                  issue(6, estimate_before_doing=None, scope_change=None, escaped_tracked=None)]
        document = self.build(Extraction(issues))
        self.assertEqual(document.counts("table_eff_funnel"), {
            "no_planning": 1, "estimated_late": 1, "scope_change": 1, "order_undetermined": 1, "eligible": 2})
        counts = document.counts("table_eff_exclusions")
        self.assertEqual((counts["order_not_checkable"], counts["scope_unknown"], counts["nothing_ran"]), (1, 1, 2))

    def test_ac32_an_unknown_axis_makes_the_axis_of_the_issue_unknown(self) -> None:
        def two(number: int, *ratios: object) -> list:
            return [effort(number, "dev", **estimate(10, 1, 100, 1, 1, 1)),
                    effort(number, "reviewer", **estimate(10, 1, 100, *ratios))]

        document = self.build(Extraction([issue(number) for number in (1, 2, 3, 4)], [
            *two(1, None, None, None), *two(2, 1, None, 1), *two(3, 1, 1, None), *two(4, 1, 1, 1)]))
        counts = document.counts("table_eff_exclusions")
        self.assertEqual([counts[name] for name in ("unmeasured", "missing_cost", "missing_tokens")], [1, 2, 2])
        (row,) = document.rows("table_eff_issue")
        self.assertEqual([row[f"col_{axis}_n"].value for axis in AXES], [3, 2, 2])
        self.assertIn("mark_axes_n", mark_keys(row))
        self.assertEqual([row["col_n"].value for row in document.rows("table_eff_role")], [4, 3])

    def test_ac32_an_estimate_written_as_zero(self) -> None:
        extraction = Extraction([issue(1)], [effort(1, "dev", **estimate(10, 0, 100, 1, 4000000, 1))])
        document = self.build(extraction)
        self.assertEqual(document.counts("table_eff_exclusions")["zero_estimate"], 1)
        self.assertEqual(medians(document.rows("table_eff_issue")[0]), [1.0, None, 1.0])

    def test_the_issue_table_says_measured_only_with_a_known_axis(self) -> None:
        extraction = Extraction([issue(1), issue(2), issue(3)], [
            effort(1, "dev", **estimate(10, 1, 100)), effort(2, "dev", **estimate(10, 1, 100, None, 1)),
            not_run(3, "dev")])
        rows = self.build(extraction).rows("table_eff_issues")
        self.assertEqual([row["col_status"].text for row in rows], ["`unmeasured`", "`measured`", "`nothing_ran`"])

    def test_ac16_an_issue_at_either_end_of_the_range_is_inside(self) -> None:
        """16 over 8 and 4 over 8, from ratios that are written with 6 decimals; just outside stays outside."""
        cases = ((2.666667, 1.6, 2.0, 1), (0.666667, 0.4, 0.5, 1), (0.333333, 0.6, 0.5, 1),
                 (2.666669, 1.6, 2.000001, 0), (0.333331, 0.6, 0.499999, 0))

        for dev, reviewer, expected, inside in cases:
            with self.subTest(dev=dev):
                issues = [issue(number) for number in (1, 2)]
                roles = [row for number in (1, 2) for row in (
                    effort(number, "dev", **estimate(3, 3, 3, dev, dev, dev)),
                    effort(number, "reviewer", **estimate(5, 5, 5, reviewer, reviewer, reviewer)))]
                (row,) = self.build(Extraction(issues, roles)).rows("table_eff_issue")
                self.assertEqual(medians(row), [expected] * 3)
                self.assertEqual([row[f"col_{axis}_within"].part for axis in AXES], [2 * inside] * 3)

    def test_ac33_planned_not_run_and_unplanned(self) -> None:
        extraction = example()
        extraction.rows["role_effort.csv"] += [effort(101, "ux-reviewer", cycle, minutes=90, planned="unplanned")
                                               for cycle in (1, 2)]
        document = self.build(extraction)
        self.assertAlmostEqual(medians(document.rows("table_eff_issue")[0])[0], 1.10)
        counts = document.counts("table_eff_exclusions")
        self.assertEqual((counts["planned_not_run: qa"], counts["unplanned: ux-reviewer"]), (1, 1))

    def test_ac32_an_issue_whose_roles_all_did_not_run(self) -> None:
        document = self.build(Extraction([issue(1)], [not_run(1, "dev"), not_run(1, "qa")]))
        self.assertEqual(document.counts("table_eff_exclusions")["nothing_ran"], 1)
        self.assertEqual(document.rows("table_eff_issue")[0]["col_n"].value, 0)

    def test_ac33_dev_and_devops_are_one_unit_unless_both_are_estimated(self) -> None:
        one = self.dataset(Extraction([issue(1)], [
            effort(1, "dev", minutes=5, **estimate(10, 1, 100, 1, 1, 1)), effort(1, "devops", minutes=5)])).issues[0]
        (unit,) = pm_efficiency.role_units(one)
        self.assertEqual((unit.role, len(unit.rows)), ("dev", 2))
        both = self.dataset(Extraction([issue(1)], [effort(1, role, **estimate(10, 1, 100, 1, 1, 1))
                                                    for role in ("dev", "devops")])).issues[0]
        self.assertEqual([(unit.role, len(unit.rows)) for unit in pm_efficiency.role_units(both)], [("dev", 1), ("devops", 1)])

    def test_ac34_dev_by_the_main_agent_leaves_the_headline(self) -> None:
        extraction = Extraction([issue(1)], [
            effort(1, "dev", runs=0, source="declared", active_min=20, invocations_by_main=1, **estimate(10, 1, 100, 2.0)),
            effort(1, "reviewer", **estimate(10, 1, 100, 0.5, 0.5, 0.5))], runs=[invocation(1, "reviewer")])
        document = self.build(extraction)
        self.assertEqual(document.rows("table_eff_issue")[0]["col_n"].value, 0)
        self.assertEqual(document.counts("table_eff_exclusions")["dev_by_main"], 1)
        self.assertEqual([row["col_role"].text for row in document.rows("table_eff_role")], ["reviewer"])
        (row,) = document.rows("table_eff_by_main")
        self.assertEqual(value(row["col_time_median"]), 2.0)
        line = document.lines()["line_effort_by_main"]
        self.assertEqual((line["minutes"].value, line["issues"].value), (20, 1))
        self.assertEqual(document.counts("table_effort_counters")["dev_by_main"], 1)

    def test_ac35_rework(self) -> None:
        document = self.build(example())
        self.assertAlmostEqual(value(document.row("table_rework", axis="col_time")["col_median"]), 20 / 55)
        self.assertAlmostEqual(value(document.row("table_rework", axis="col_cost")["col_median"]), 0.6 / 1.75)
        # Without the cache reads, as the estimates.
        self.assertAlmostEqual(value(document.row("table_rework", axis="col_tokens")["col_median"]), 48000 / 150000)
        self.assertIn("note_eff_cost_bias", document.lines())
        self.assertIn("note_eff_cost_bias", self.build(Extraction()).lines())

    def test_ac35_work_outside_a_known_cycle_makes_it_unknown(self) -> None:
        extraction = example()
        extraction.rows["role_effort.csv"].append(effort(101, "dev", None, minutes=1, records=0))
        row = self.build(extraction).row("table_rework", axis="col_time")
        self.assertEqual((row["col_n"].value, value(row["col_median"])), (0, None))

    def test_ac35_unplanned_roles_are_not_rework(self) -> None:
        extraction = example()
        extraction.rows["role_effort.csv"].append(effort(101, "ux-reviewer", 2, minutes=100, planned="unplanned"))
        row = self.build(extraction).row("table_rework", axis="col_time")
        self.assertAlmostEqual(value(row["col_median"]), 20 / 55)


class EffortTests(ReportTestCase):
    def two(self) -> Extraction:
        return Extraction([issue(101), issue(102)], [
            effort(101, "dev", minutes=50, usd=2, tokens=(1, 2, 3, 4)), effort(101, "reviewer", minutes=5, usd=1),
            effort(102, "dev", minutes=20, usd=3), effort(102, "reviewer", minutes=15, usd=1), effort(102, "qa", minutes=10, usd=1),
        ], runs=[invocation(number, role) for number, role in (
            (101, "dev"), (101, "reviewer"), (102, "dev"), (102, "reviewer"), (102, "qa"))])

    def test_ac36_shares_are_ratios_of_sums(self) -> None:
        document = self.build(self.two())
        shares = {row["col_role"].text: value(row["col_share_active_min"]) for row in document.rows("table_effort_shares")}
        self.assertEqual(list(shares), ["dev", "reviewer", "qa"])

        for role, expected in (("dev", 0.7), ("reviewer", 0.2), ("qa", 0.1)):
            self.assertAlmostEqual(shares[role], expected)

    def test_ac36_amounts_per_role(self) -> None:
        document = self.build(self.two())
        row = document.row("table_effort_amounts", role="reviewer", amount="amount_active_min")
        self.assertEqual((row["col_n"].value, value(row["col_median"]), row["col_sum"].value), (2, 10.0, 20.0))
        tokens = {name: document.row("table_effort_amounts", role="dev", amount=f"amount_{name}")["col_sum"].value
                  for name in (*pm_dataset.TOKEN_TYPES, "tokens_total")}
        self.assertEqual(list(tokens.values()), [1, 2, 3, 4, 10])

    def test_ac37_the_first_reason_why_an_issue_was_not_measured(self) -> None:
        declared = {"runs": 0, "source": "declared", "active_min": 5, "invocations_by_main": 1}
        roles = [
            effort(1, "dev", runs=None),
            not_run(2, "dev"),
            effort(3, "dev", **declared), effort(3, "reviewer", runs=0),
            effort(4, "dev", records=2), effort(4, "main", records=3, runs=0),
            effort(5, "dev"), effort(6, "dev", usd=None), effort(7, "dev"), effort(7, "main", records=3, runs=0),
        ]
        runs = [invocation(4), invocation(5, incomplete=True), invocation(6, cost_usd_eq=None), invocation(7)]
        document = self.build(Extraction([issue(number) for number in range(1, 9)], roles, runs=runs))
        self.assertEqual(document.counts("table_effort_counters"), {
            "no_telemetry": 1, "nothing_ran": 2, "dev_by_main": 1, "missing_transcripts": 1, "incomplete_transcripts": 1,
            "complete": 2, "unpriced": 1, "effort_unknown": 4})

    def test_ac37_an_unpriced_issue_leaves_the_costs_only(self) -> None:
        extraction = self.two()
        extraction.rows["role_effort.csv"][1]["cost_usd_eq"] = None
        row = self.build(extraction).row("table_effort_shares", role="dev")
        self.assertEqual([row[f"col_n_{name}"].value for name in ("active_min", "cost_usd_eq", "tokens_total")], [2, 1, 2])
        self.assertAlmostEqual(value(row["col_share_cost_usd_eq"]), 3 / 5)

    def test_ac46_gp2(self) -> None:
        extraction = Extraction([issue(number) for number in (1, 2, 3)], [
            effort(1, "dev", usd=1.5), effort(1, "qa", usd=0.25), effort(2, "dev", usd=0.8), effort(3, "dev", usd=2.45)],
            runs=[invocation(number) for number in (1, 2, 3)])
        tables = self.build(extraction).tables("table_gp2")
        self.assertEqual(len(tables), 2)
        self.assertEqual(tables[0], tables[1])
        (row,) = self.build(extraction).rows("table_gp2")
        self.assertAlmostEqual(value(row["col_median"]), 1.75)

    def test_ac38_planning(self) -> None:
        roles = []

        for number, planned, worked in ((1, 6, 54), (2, 3, 17)):
            roles += [effort(number, "dev", minutes=worked, **estimate(10, 1, 100)), estimation(number, "dev", planned)]

        # A reviewer that estimated without a transcript, and an issue without telemetry.
        roles += [effort(3, "dev", **estimate(10, 1, 100)), not_run(3, "reviewer"), estimation(3, "dev", 99),
                  effort(4, "dev", runs=None, **estimate(10, 1, 100))]
        runs = [invocation(number, phase="estimation", cycle=None) for number in (1, 2, 3)]
        document = self.build(Extraction([issue(number) for number in (1, 2, 3, 4)], roles, runs=runs))
        row = document.row("table_planning", amount="amount_active_min")
        self.assertEqual(row["col_n"].value, 2)
        self.assertAlmostEqual(value(row["col_planning_median"]), 4.5)
        self.assertAlmostEqual(value(row["col_planning_share"]), 0.125)
        self.assertAlmostEqual(value(row["col_planning_month"]), 9 / 80)
        self.assertEqual(document.counts("table_planning_counters"), {"planning_measured": 2, "planning_partly_measured": 2})

    def planned(self, number: int, **run: object) -> tuple[list, list]:
        roles = [effort(number, "dev", minutes=30, **estimate(10, 1, 100)), estimation(number, "dev", 10)]
        runs = [invocation(number, **run), invocation(number, phase="estimation", cycle=None)]

        return roles, runs

    def test_ac28_planning_shares_break_on_the_execution_series_too(self) -> None:
        roles, runs = (first + second for first, second in zip(self.planned(1), self.planned(2, model_id=OTHER_MODEL)))
        rows = self.build(Extraction([issue(1), issue(2)], roles, runs=runs)).rows("table_planning")
        self.assertEqual([(row["col_series"].text, row["col_n"].value) for row in rows if row["col_amount"].key == "amount_active_min"],
                         [(SERIES.label, 1), (SERIES._replace(model=f"{SERIES.model}+{OTHER_MODEL}").label, 1)])

    def test_ac38_an_incomplete_estimation_run_leaves_the_planning_only(self) -> None:
        roles, runs = self.planned(1)
        runs[1]["incomplete"] = True
        document = self.build(Extraction([issue(1)], roles, runs=runs))
        self.assertEqual(document.counts("table_planning_counters"), {"planning_measured": 0, "planning_partly_measured": 1})
        self.assertEqual(document.counts("table_effort_counters")["complete"], 1)

    def test_ac38_the_share_of_each_issue(self) -> None:
        found = self.dataset(Extraction([issue(1)], [effort(1, "dev", minutes=54), estimation(1, "dev", 6)])).issues[0]
        part, whole = pm_effort.planning_pairs(found, pm_effort.TIME)
        self.assertAlmostEqual(part / whole, 0.10)


class QualityTests(ReportTestCase):
    def three(self) -> Extraction:
        """Three issues with qa, with 0, 1 and 3 test bugs."""
        return Extraction(
            [issue(1), issue(2, recurrences=1), issue(3, cycles=3)],
            [effort(1, "qa", checks_run=4, checks_blocked=1), effort(2, "qa", checks_run=4, checks_blocked=0),
             effort(3, "qa", checks_run=4, checks_blocked=2)],
            [bug(2, 1, "exception"), bug(3, 1, "exception"), bug(3, 2, "main"), bug(3, 3, "scope_requirement")],
        )

    def test_ac39_m4_m4b_and_recurrences(self) -> None:
        (row,) = self.build(self.three()).rows("table_escapes")
        self.assertAlmostEqual(value(row["col_m4"]), 4 / 3)
        self.assertAlmostEqual(value(row["col_m4b"]), 2 / 3)
        self.assertEqual((row["col_n_m4"].value, row["col_recurrences"].value), (3, 1))

    def test_ac39_m5_has_five_classes(self) -> None:
        rows = self.build(self.three()).rows("table_m5")
        self.assertEqual([(row["col_class"].text.strip("`"), row["col_root_causes"].value, value(row["col_share"])) for row in rows], [
            ("main", 1, 0.25), ("alternative", 0, 0), ("exception", 2, 0.5), ("scope_requirement", 1, 0.25),
            ("scope_implementation", 0, 0)])

    def test_ac40_m5_without_root_causes_is_unknown_and_the_counts_are_zero(self) -> None:
        row = self.build(Extraction([issue(1)], [effort(1, "qa")])).rows("table_m5")[0]
        self.assertEqual((row["col_root_causes"].value, value(row["col_share"])), (0, None))

    def test_ac39_the_class_of_a_root_cause_is_the_one_of_its_earliest_finding(self) -> None:
        findings = [bug(1, 10, "main", "RC1", cycle=2), bug(1, 11, "exception", "RC1"), bug(1, 9, "alternative", "RC1", cycle=2),
                    bug(1, 12, "main", "RC2"), bug(1, 2, "exception", "RC2")]
        extraction = Extraction([issue(1)], [effort(1, "qa")], findings)
        document = self.build(extraction)
        self.assertEqual(sorted(pm_quality.bug_classes(self.dataset(extraction).issues[0])), ["exception", "exception"])
        self.assertEqual(document.counts("table_finding_counters")["class_conflict"], 2)
        self.assertEqual(value(document.rows("table_escapes")[0]["col_m4"]), 2)

    def test_ac39_m6_and_m6b(self) -> None:
        resolutions = ["applied"] * 4 + ["rejected", "deferred", "open", None]
        findings = [finding(1 + ordinal % 2, ordinal, kind="improvement", resolution=resolution,
                            reason="not_worth" if resolution == "rejected" else None)
                    for ordinal, resolution in enumerate(resolutions, start=1)]
        document = self.build(Extraction([issue(1), issue(2), issue(3)],
                                         [effort(1, "reviewer"), effort(2, "reviewer"), effort(3, "qa")], findings))
        row = document.row("table_m6", origin="scope_reviewer_origin")
        self.assertEqual((row["col_n"].value, value(row["col_m6"]), value(row["col_m6_raised"])), (2, 2.0, 4.0))
        row = document.row("table_m6b", role="reviewer")
        self.assertAlmostEqual(value(row["col_m6b"]), 4 / 6)
        self.assertEqual((row["col_applied"].value, row["col_decided"].value, row["col_undecided"].value), (4, 6, 2))
        self.assertEqual(document.row("table_m6b", role="scope_all")["col_n"].value, 3)
        self.assertEqual(value(document.row("table_m6b", role="qa")["col_m6b"]), None)

    def test_ac39_m6_groups_the_specialized_reviewers(self) -> None:
        findings = [finding(1, 1, "api-reviewer", "improvement", resolution="applied"),
                    finding(1, 2, "db-reviewer", "improvement", resolution="applied")]
        document = self.build(Extraction([issue(1)], [effort(1, "api-reviewer"), effort(1, "db-reviewer")], findings))
        self.assertEqual(value(document.row("table_m6", origin="scope_specialized")["col_m6"]), 2)
        self.assertIsNone(value(document.row("table_m6", origin="scope_reviewer_origin")["col_m6"]))

    def test_issue_148_ac44_the_dev_reviewer_counts_in_the_reviewer_origin_and_as_its_own_role(self) -> None:
        # Decision record 0011: the `dev-reviewer` replaces the `reviewer` and the specialized reviewers, so its findings
        # are not in the specialized origin, which keeps the earlier records of those reviewers and the `ux-reviewer`.
        findings = [finding(1, 1, "dev-reviewer", "improvement", resolution="applied"),
                    finding(1, 2, "dev-reviewer", severity="high", resolution="rejected", reason="wrong"),
                    finding(2, 3, "reviewer", "improvement", resolution="applied")]
        document = self.build(Extraction([issue(1), issue(2)], [effort(1, "dev-reviewer"), effort(2, "reviewer")], findings))

        row = document.row("table_m6", origin="scope_reviewer_origin")
        self.assertEqual((row["col_n"].value, value(row["col_m6"]), value(row["col_m6_raised"])), (2, 1.0, 1.0))
        self.assertIsNone(value(document.row("table_m6", origin="scope_specialized")["col_m6"]))
        self.assertEqual(value(document.row("table_m7", role="dev-reviewer")["col_m7_high"]), 0.5)
        self.assertEqual(value(document.row("table_gp4", role="dev-reviewer")["col_gp4"]), 0.5)
        self.assertEqual(value(document.row("table_m6b", role="dev-reviewer")["col_m6b"]), 1.0)

    def test_ac39_m7_per_severity_and_role(self) -> None:
        findings = [finding(1, 1, severity="high"), finding(1, 2), finding(2, 3), finding(2, 4, "db-reviewer"),
                    finding(2, 5, "qa"), finding(2, 6, kind="improvement")]
        document = self.build(Extraction([issue(1), issue(2)], [
            effort(1, "reviewer"), effort(2, "reviewer"), effort(2, "db-reviewer"), effort(2, "qa")], findings))
        row = document.row("table_m7", role="scope_all")
        self.assertEqual([value(row[f"col_m7_{name}"]) for name in ("critical", "high", "medium", "low", "total")],
                         [0, 0.5, 0, 1.5, 2.0])
        self.assertEqual(value(document.row("table_m7", role="reviewer")["col_m7_total"]), 1.5)
        self.assertEqual(value(document.row("table_m7", role="db-reviewer")["col_m7_total"]), 0.5)
        self.assertEqual(document.counts("table_finding_counters")["qa_other_defects"], 1)

    def test_ac39_m7_shows_the_reviewers_that_raised_nothing(self) -> None:
        document = self.build(Extraction([issue(1), issue(2)], [effort(1, "reviewer"), effort(2, "db-reviewer")],
                                         [finding(2, 1, "api-reviewer"), finding(2, 2, "db-reviewer", "improvement")]))
        totals = {row["col_role"]: (row["col_n"].value, value(row["col_m7_total"])) for row in document.rows("table_m7")}
        self.assertEqual({getattr(role, "text", "all"): found for role, found in totals.items()},
                         {"all": (2, 0.5), "reviewer": (2, 0), "api-reviewer": (2, 0.5), "db-reviewer": (2, 0)})

    def test_ac40_totals_of_decisions_are_the_sums_of_their_roles(self) -> None:
        """A finding of a reviewer without a record counts in no share, even when another reviewer recorded one."""
        findings = [finding(1, 1, kind="improvement", resolution="applied"),
                    finding(1, 2, "api-reviewer", "improvement", resolution="rejected", reason="wrong"),
                    finding(1, 3, "db-reviewer", "improvement", resolution="rejected", reason="wrong")]
        document = self.build(Extraction([issue(1)], [effort(1, "reviewer"), effort(1, "api-reviewer")], findings))

        for caption, counted in (("table_m6b", "col_applied"), ("table_gp4", "col_wrong")):
            rows = document.rows(caption)
            self.assertEqual((rows[0][counted].value, rows[0]["col_decided"].value), (1, 2))

            for column in (counted, "col_decided", "col_undecided"):
                self.assertEqual(rows[0][column].value, sum(row[column].value for row in rows[1:]))

        self.assertEqual(document.counts("table_finding_counters")["findings_without_invocation"], 1)
        # M6 keeps the group.
        self.assertEqual(value(document.row("table_m6", origin="scope_specialized")["col_m6_raised"]), 2)

    def test_ac39_m9(self) -> None:
        document = self.build(Extraction([issue(1), issue(2), issue(3, cycles=3), issue(4, **dict.fromkeys(pm_dataset.QUALITY_CELLS))]))
        (row,) = document.rows("table_m9")
        self.assertEqual(row["col_n"].value, 3)
        self.assertAlmostEqual(value(row["col_m9"]), 2 / 3)
        self.assertEqual(value(row["col_m9_median"]), 0)
        self.assertAlmostEqual(value(row["col_m9_share"]), 1 / 3)

    def test_ac40_populations_of_qa(self) -> None:
        document = self.build(Extraction(
            [issue(1), issue(2), issue(3), issue(4, **dict.fromkeys(pm_dataset.QUALITY_CELLS))],
            [effort(1, "qa"), effort(2, "qa", records=0), not_run(3, "qa"), effort(4, "qa")]))
        counts = document.counts("table_escape_counters")
        self.assertEqual([counts[name] for name in ("no_cycle_block", "qa_applicable", "qa_not_recorded", "without_qa")],
                         [1, 1, 1, 1])
        self.assertEqual(document.rows("table_escapes")[0]["col_n_m4"].value, 1)

    def test_ac40_findings_outside_their_population_are_counted_apart(self) -> None:
        findings = [finding(1, 1, resolution="applied", kind="improvement"), finding(1, 2), bug(1, 3), finding(2, 1)]
        document = self.build(Extraction([issue(1), issue(2)], [effort(1, "api-reviewer"), effort(2, "reviewer")], findings))
        self.assertEqual(document.counts("table_finding_counters")["findings_without_invocation"], 3)
        self.assertEqual(value(document.row("table_m6", origin="scope_reviewer_origin")["col_m6"]), 0)
        self.assertEqual(document.rows("table_escapes")[0]["col_n_m4"].value, 0)

    def test_ac46_gp3(self) -> None:
        extraction = self.three()
        extraction.rows["role_effort.csv"].append(effort(1, "dev", checks_run=9, checks_blocked=3))
        extraction.rows["issues.csv"].append(issue(4))
        extraction.rows["role_effort.csv"].append(effort(4, "dev"))
        document = self.build(extraction)
        row = document.row("table_gp3", role="qa")
        self.assertEqual((row["col_n"].value, value(row["col_gp3"])), (3, 1.0))
        self.assertAlmostEqual(value(row["col_gp3_share"]), 0.2)
        row = document.row("table_gp3", role="scope_all")
        self.assertEqual((row["col_n"].value, value(row["col_gp3"])), (4, 6 / 4))

    def test_ac46_gp4(self) -> None:
        findings = [finding(1, 1, resolution="rejected", reason="wrong"), finding(1, 2, resolution="rejected", reason="not_worth"),
                    *(finding(1, ordinal, kind="improvement", resolution="applied") for ordinal in range(3, 9)),
                    finding(1, 9, resolution="open"), finding(1, 10, "qa", resolution="rejected", reason="wrong")]
        document = self.build(Extraction([issue(1)], [effort(1, "reviewer"), effort(1, "qa")], findings))
        row = document.row("table_gp4", role="scope_all")
        self.assertEqual((value(row["col_gp4"]), row["col_undecided"].value), (1 / 8, 1))
        self.assertEqual(value(document.row("table_gp4", role="reviewer")["col_gp4"]), 0.125)

    def test_ac46_gp5_is_marked_below_90_percent(self) -> None:
        for valid, rejected, expected in ((45, 5, False), (44, 6, True), (0, 0, False)):
            with self.subTest(valid=valid):
                document = self.build(Extraction([issue(1, records_valid=valid, records_rejected=rejected)], [effort(1, "qa")]))
                lines = document.lines()
                self.assertEqual("line_gp5_incomplete" in lines, expected)

                for caption in ("table_escapes", "table_gp3", "table_m5", "table_m6", "table_m6b", "table_m7", "table_gp4",
                                "table_m9"):
                    self.assertTrue(all(("mark_incomplete" in mark_keys(row)) == expected for row in document.rows(caption)))

                self.assertNotIn("mark_incomplete", mark_keys(document.rows("table_lead")[0]))

                if valid == 45:
                    self.assertAlmostEqual(value(lines["line_gp5"]["share"]), 0.9)

                if not valid:
                    self.assertIsNone(value(lines["line_gp5"]["share"]))

    def test_ac46_executions_without_a_record(self) -> None:
        roles = [effort(1, "dev", records=2, runs=3), effort(1, "reviewer", records=2, runs=1),
                 effort(1, "main", records=0, runs=2), effort(2, "dev", records=1, runs=None)]
        document = self.build(Extraction([issue(1, comments_edited=2), issue(2)], roles))
        counts = document.counts("table_record_counters")
        self.assertEqual((counts["executions_without_record"], counts["comments_edited"]), (1, 2))


class EscapeTests(ReportTestCase):
    def origins(self, count: int = 4, month: str = "2026-10", **cells: object) -> Extraction:
        numbers = range(1, count + 1)

        return Extraction([issue(number, homologated=f"{month}-10T14:00:00Z", **cells) for number in numbers],
                          [effort(number, "qa") for number in numbers])

    def defects(self, extraction: Extraction, *rows: dict) -> Extraction:
        for row in rows:
            extraction.rows["escaped_defects.csv"].append(row)
            extraction.rows["issues.csv"].append(issue(row["issue_number"], homologated=None))

        return extraction

    def test_ac41_the_window_is_30_days_inclusive(self) -> None:
        extraction = self.defects(self.origins(), escaped(51, 1, "2026-10-13T14:00:00Z"),
                                  escaped(52, 2, "2026-11-08T14:00:00Z"), escaped(53, 3, "2026-11-10T14:00:00Z"))
        document = self.build(extraction, "2026-10")
        self.assertEqual(value(document.rows("table_escapes")[0]["col_m1"]), 0.5)
        counts = document.counts("table_escape_counters")
        self.assertEqual((counts["after_window"], counts["counted"]), (1, 2))

        for second, expected in (("14:00:00", "counted"), ("14:00:01", "after_window")):
            edge = self.defects(self.origins(), escaped(51, 1, f"2026-11-09T{second}Z"))
            self.assertEqual(self.build(edge, "2026-10").counts("table_escape_counters")[expected], 1)

    def test_ac42_untracked_issues_are_not_zeros(self) -> None:
        extraction = self.origins(5)
        extraction.rows["issues.csv"][0]["escaped_tracked"] = False
        document = self.build(extraction, "2026-10")
        (row,) = document.rows("table_escapes")
        self.assertEqual((row["col_n_m4"].value, row["col_n_m1"].value, value(row["col_m1"])), (5, 4, 0))
        self.assertEqual(document.counts("table_escape_counters")["not_tracked"], 1)
        (row,) = self.build(self.origins(escaped_tracked=False), "2026-10").rows("table_escapes")
        self.assertEqual((row["col_m1"].key, row["col_n_m1"].value), ("not_tracked", 0))
        reports = self.report(self.origins(escaped_tracked=False), month="2026-10")
        self.assertIn("n/a (not tracked)", reports["en"])
        self.assertIn("n/a (não rastreado)", reports["pt-BR"])

    def test_ac43_m4_is_never_apart_from_m1(self) -> None:
        document = self.build(self.origins())

        for block in document.blocks:
            if isinstance(block, pm_document.Table) and "col_m4" in block.columns:
                self.assertIn("col_m1", block.columns)
            elif isinstance(block, pm_document.Table):
                self.assertNotIn("col_m4b", block.columns)

    def test_ac43_an_immature_month_has_its_own_table(self) -> None:
        for as_of, shown, absent in (("2026-12-30", "table_escapes_immature", "table_escapes"),
                                     ("2026-12-31", "table_escapes", "table_escapes_immature")):
            document = self.build(self.origins(month="2026-11"), as_of=as_of)
            self.assertEqual((len(document.tables(shown)), len(document.tables(absent))), (1, 0))
            self.assertEqual(document.tables(shown)[0].params, {"date": "2026-12-31"})
            self.assertEqual(len(document.rows("table_trend_escapes")), as_of == "2026-12-31")

    def test_ac44_defects_outside_the_numerator(self) -> None:
        extraction = self.origins(3)
        extraction.rows["issues.csv"][0]["escaped_tracked"] = None
        extraction.rows["issues.csv"] += [issue(4, homologated="2026-10-10T14:00:00Z"),
                                          issue(5, homologated="2026-10-10T14:00:00Z", closed_reason="not_planned"),
                                          issue(6, homologated="2026-09-10T14:00:00Z")]
        opened = "2026-10-20T00:00:00Z"
        self.defects(
            extraction, escaped(61, None, opened, "no_origin"), escaped(62, None, opened, "ambiguous_origin"),
            escaped(63, None, opened, "before_homologation"), escaped(64, None, "2026-11-01T00:00:00Z", "no_origin"),
            escaped(65, 4, opened), escaped(66, 5, opened), escaped(67, 6, opened), escaped(68, 1, opened),
            escaped(69, 2, opened))
        counts = self.build(extraction, "2026-10").counts("table_escape_counters")
        self.assertEqual({name: counts[name] for name in pm_quality.DEFECT_REASONS}, {
            "no_origin": 1, "ambiguous_origin": 1, "before_homologation": 1, "origin_outside_cohort": 2,
            "origin_without_qa": 1, "origin_not_exported": 1, "origin_not_tracked": 0, "after_window": 0, "counted": 1})
        self.assertEqual(counts["not_exported"], 1)

    def test_a_defect_opened_before_its_origin_was_delivered_does_not_count(self) -> None:
        extraction = self.defects(self.origins(), escaped(51, 1, "2026-10-10T13:59:59Z"))
        counts = self.build(extraction, "2026-10").counts("table_escape_counters")
        self.assertEqual((counts["before_homologation"], counts["counted"]), (1, 0))

    def quality(self, month: str, m4: float | None, m1: float | None, series: pm_cohort.Series = QUALITY_SERIES):
        rows = (pm_quality.EscapeRow(series, pm_document.Estimate(3, m4), pm_document.Estimate(3), 0,
                                     pm_document.Estimate(3, m1)),)

        return pm_quality.MonthQuality(month, rows, None)

    def test_ac46_gp1_needs_both_moves_in_consecutive_mature_months(self) -> None:
        before = self.quality("2026-09", 1.0, 0.0)
        cases = (
            (self.quality("2026-10", 0.5, 0.5), True), (self.quality("2026-10", 1.0, 0.5), False),
            (self.quality("2026-10", 0.5, 0.0), False), (self.quality("2026-10", 0.5, None), False),
            (self.quality("2026-11", 0.5, 0.5), False),
            (self.quality("2026-10", 0.5, 0.5, QUALITY_SERIES._replace(toolkit=SHA)), False),
        )

        for later, expected in cases:
            self.assertEqual(bool(pm_quality.warnings([before, later], AS_OF)), expected, later)

        self.assertEqual(pm_quality.warnings([before, cases[0][0]], "2026-11-29"), set())
        self.assertEqual(pm_quality.warnings([before, cases[0][0]], "2026-12-01"), {("2026-10", QUALITY_SERIES)})

    def test_ac46_gp1_is_on_the_row_of_m4_and_in_the_trend(self) -> None:
        def month(name: str, start: int) -> tuple[list, list]:
            numbers = (start, start + 1)

            return ([issue(number, homologated=f"2026-{name}-10T14:00:00Z") for number in numbers],
                    [effort(number, "qa") for number in numbers])

        issues, roles = (first + second for first, second in zip(month("09", 1), month("10", 11)))
        extraction = self.defects(Extraction(issues, roles, [bug(1, 1)]), escaped(51, 11, "2026-10-11T00:00:00Z"))
        document = self.build(extraction, "2026-10")
        self.assertIn("mark_gp1", mark_keys(document.rows("table_escapes")[0]))
        trend = document.rows("table_trend_escapes")
        self.assertEqual(["mark_gp1" in mark_keys(row) for row in trend], [False, True])


class FlowTests(ReportTestCase):
    def runs(self, **cells: object) -> list:
        day = "2026-11-10T"

        return [invocation(1, "dev", f"{day}10:00:00.000Z", f"{day}11:00:00Z", human_wait_min=1.5),
                invocation(1, "reviewer", f"{day}10:30:00.000Z", f"{day}11:30:00Z", human_wait_min=2.0),
                invocation(1, "qa", **{"start": f"{day}13:30:00.000Z", "end": f"{day}14:30:00Z", **cells})]

    def one(self, *extra: dict, **cells: object) -> Extraction:
        roles = [effort(1, role, minutes=50, runs=runs)
                 for role, runs in (("dev", 1), ("reviewer", 1), ("qa", 1 + len(extra)))]

        return Extraction([issue(1)], roles, runs=[*self.runs(**cells), *extra])

    def test_ac45_lead_time_approval_wait_and_time_outside_subagents(self) -> None:
        document = self.build(self.one())
        self.assertEqual(value(document.rows("table_lead")[0]["col_median"]), 4.0)
        self.assertEqual(document.rows("table_lead")[0]["col_series"].text, QUALITY_SERIES.label)
        self.assertEqual(value(document.rows("table_outside")[0]["col_median"]), 2.0)
        self.assertEqual(value(document.rows("table_approval")[0]["col_median"]), 3.5)

    def test_ac45_an_invocation_that_ends_before_it_starts_has_no_length(self) -> None:
        extra = invocation(1, "qa", "2026-11-10T12:00:00.900Z", "2026-11-10T12:00:00Z")
        self.assertEqual(value(self.build(self.one(extra)).rows("table_outside")[0]["col_median"]), 2.0)

    def test_ac45_runs_outside_the_lead_time_change_nothing(self) -> None:
        extra = [invocation(1, "qa", f"2026-11-{day}T09:00:00.000Z", f"2026-11-{day}T09:30:00Z") for day in ("09", "11")]
        self.assertEqual(value(self.build(self.one(*extra)).rows("table_outside")[0]["col_median"]), 2.0)

    def test_ac45_counters(self) -> None:
        issues = [issue(1), issue(2, first_doing_at=None, first_doing_source=None),
                  issue(3, first_doing_at="2026-11-10T14:00:01Z"), issue(4, first_doing_source="transition")]
        extraction = Extraction(issues, [effort(1, "dev")], runs=[invocation(1, end=None)])
        document = self.build(extraction)
        self.assertEqual(document.counts("table_flow_counters"), {
            "no_doing": 1, "negative_lead": 1, "measured": 2, "mixed_clock": 1, "no_interval": 1})
        self.assertEqual(document.rows("table_outside")[0]["col_n"].value, 0)

    def test_ac45_only_completely_measured_issues_have_a_time_outside(self) -> None:
        self.assertEqual(self.build(self.one(incomplete=True)).rows("table_outside")[0]["col_n"].value, 0)

    def test_ac45_no_text_calls_them_human_wait(self) -> None:
        for report in self.report(self.one()).values():
            self.assertNotRegex(report, r"(?i)human wait|espera humana")

    def test_a_span_without_runs_is_outside(self) -> None:
        (found,) = self.dataset(Extraction([issue(1)])).issues
        self.assertEqual(pm_flow.outside_hours(found), 4.0)


class TrendTests(ReportTestCase):
    def blocks(self, *months: tuple) -> list:
        rows = [(month, [mock.Mock(series=name, n=n) for name, n in found]) for month, found in months]

        return [[(month, row.series) for month, row in block] for block in pm_trend.blocks(rows)]

    def test_ac47_a_series_change_starts_a_block(self) -> None:
        found = self.blocks(("09", [("A", 1)]), ("10", [("B", 1)]), ("11", [("A", 1)]))
        self.assertEqual(found, [[("09", "A")], [("10", "B")], [("11", "A")]])

    def test_ac47_series_that_go_on_stay_in_their_block(self) -> None:
        found = self.blocks(("09", [("A", 2), ("B", 1)]), ("10", [("B", 3), ("A", 1)]), ("11", [("A", 1)]))
        self.assertEqual(found, [[("09", "A"), ("10", "A"), ("11", "A")], [("09", "B"), ("10", "B")]])

    def test_ac47_a_series_that_returns_beside_a_live_one_starts_a_block(self) -> None:
        found = self.blocks(("09", [("A", 2), ("B", 1)]), ("10", [("A", 2)]), ("11", [("A", 2), ("B", 1)]))
        self.assertEqual(found, [[("09", "A"), ("10", "A"), ("11", "A")], [("09", "B")], [("11", "B")]])

    def test_ac47_a_month_without_values_breaks_nothing(self) -> None:
        found = self.blocks(("09", [("A", 1)]), ("10", [("none", 0)]), ("11", [("A", 1)]))
        self.assertEqual(found, [[("09", "A"), ("11", "A")]])

    def test_ac47_months_up_to_the_one_of_the_report(self) -> None:
        extraction = devs([1.0])

        for month, start, ratio in (("2026-09", 10, 2.0), ("2026-12", 20, 3.0)):
            for name, rows in devs([ratio], start, month).rows.items():
                extraction.rows[name] += rows

        rows = self.build(extraction).rows("table_trend_eff")
        self.assertEqual([(row["col_month"].text, medians(row)[0]) for row in rows], [("2026-09", 2.0), (MONTH, 1.0)])
        self.assertEqual([row["col_month"].text for row in self.build(extraction, "2026-10").rows("table_trend_eff")], ["2026-09"])

    def test_ac47_the_trend_has_the_numbers_of_the_month(self) -> None:
        document = self.build(devs([0.5, 0.8, 1.1, 1.4, 2.2]))
        self.assertEqual(document.rows("table_trend_eff")[0]["col_time_median"], document.rows("table_eff_issue")[0]["col_time_median"])

    def test_ac47_a_changed_model_gives_two_tables(self) -> None:
        extraction = devs([1.0])

        for name, rows in devs([2.0], 10, "2026-10", model_id=OTHER_MODEL).rows.items():
            extraction.rows[name] += rows

        tables = self.build(extraction).tables("table_trend_eff")
        self.assertEqual([table.params for table in tables], [{"block": "1"}, {"block": "2"}])


class CoverageTests(ReportTestCase):
    def test_ac48_links_unpriced_and_incomplete(self) -> None:
        runs = [invocation(1, cost_usd_eq=None), invocation(1, "qa", incomplete=True), invocation(2, cost_usd_eq=None),
                invocation(None), invocation(None, link="ambiguous_repository"), invocation(9, link="issue_not_loaded")]
        extraction = Extraction([issue(1), issue(2, homologated=None)],
                                [effort(1, "dev"), effort(1, "qa"), effort(2, "dev")], runs=runs)
        document = self.build(extraction)
        self.assertEqual(document.counts("table_links"), {
            "linked": 3, "issue_not_loaded": 1, "no_line": 1, "unconfigured_repository": 0, "ambiguous_repository": 1})
        counts = document.counts("table_measurement")
        self.assertEqual((counts["invocations_unpriced"], counts["invocations_incomplete"]), (1, 1))

    def test_ac48_fixed_limitations(self) -> None:
        lines = self.build(Extraction()).lines()

        for note in ("note_skipped", "note_no_control", "note_people", "note_labelling", "note_declared", "note_selection"):
            self.assertIn(note, lines)

    def test_every_count_is_a_number(self) -> None:
        document: Document = self.build(example())

        for block in document.blocks:
            if isinstance(block, pm_document.Table) and block.columns == ("col_counter", "col_count"):
                self.assertTrue(all(isinstance(row[1].value, int) for row in block.rows), block.caption)


if __name__ == "__main__":
    unittest.main()
