"""QA acceptance tests of the monthly report (issue #84): the commands as the owner runs them, each in its own process,
and the numbers of the written files against values computed here. Each test is named after the criterion it proves."""

from __future__ import annotations

import copy
import datetime
import itertools
import os
import random
import re
import statistics
import subprocess
import sys
import unittest
from collections import Counter
from pathlib import Path

from process_metrics_report_support import (
    AS_OF,
    EXTRACTOR_DIR,
    FILES,
    LANGUAGES,
    MONTH,
    OTHER_MODEL,
    PRICES,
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
    not_run,
    numbers,
)
from process_metrics_support import (
    CONFIG,
    REPO,
    ExtractorTestCase,
    at,
    board,
    comment,
    header,
    issue_line,
    label,
    line,
    reference,
    reply,
    resolution,
    said,
    transition,
)
from process_metrics_support import bug as record_bug
from process_metrics_support import defect as exported_defect
from process_metrics_support import invocation as record
from process_metrics_support import issue as exported

REPORT = EXTRACTOR_DIR / "pm_report.py"
MODES = ((), ("-OO",))
SERIES = f"claude-opus-5-5 · claude-code · unknown · {PRICES} · 300"
OTHER = SERIES.replace("claude-opus-5-5", OTHER_MODEL)
QUALITY = "claude-opus-5-5 · claude-code · unknown · n/a · n/a"
PER_ISSUE = "Efficiency per issue"
PER_ROLE = "Efficiency per role"
LABEL = "(descriptive, no control group)"
# Whole captions, as others start with the same words.
ESCAPES = f"M1 and M4** {LABEL}"
IMMATURE = f"M1 and M4, immature until 2026-12-31** {LABEL}"
M1 = "M1: escaped defects per issue [95%]"
M4 = "M4: bugs found in testing per issue [95%]"
SMALL = "N < 20: descriptive only"
AXES = ("Time", "Cost", "Tokens")
TOO_FEW = "[n/a (N < 5)]"
HEADINGS = ["Efficiencies", "Effort per role", "Planning cost", "Quality", "Flow", "Trend", "Coverage and exclusions", "Limitations"]
SENTINEL = "zq9sentinel"


# Expected values, without the code under test


def quartiles(values: list) -> tuple:
    return tuple(statistics.quantiles(values, n=4, method="inclusive"))


def type7(ordered: list, p: float) -> float:
    position = (len(ordered) - 1) * p
    below = int(position)

    if below + 1 == len(ordered):
        return ordered[below]

    return ordered[below] + (ordered[below + 1] - ordered[below]) * (position - below)


def bootstrap(units: list, statistic, key: str) -> tuple:
    """(low, high, discarded) as the specification writes the procedure."""
    stream = random.Random(key)
    size = len(units)
    found = [statistic([units[int(stream.random() * size)] for _ in range(size)]) for _ in range(10_000)]
    known = sorted(value for value in found if value is not None)

    return type7(known, 0.025), type7(known, 0.975), len(found) - len(known)


def share(pairs: list) -> float | None:
    whole = sum(pair[1] for pair in pairs)

    return sum(pair[0] for pair in pairs) / whole if whole else None


def interval(metric: str, units: list, statistic, seed: int = 84, month: str = MONTH, series: str = SERIES) -> str:
    low, high, _ = bootstrap(units, statistic, f"{seed}|{metric}|{month}|{series.replace(' · ', ',')}")

    return f"[{low:.2f}; {high:.2f}]"


class Rendered:
    """The tables of one written report, by the start of their caption."""

    def __init__(self, text: str) -> None:
        self.text = text
        self.tables: list[tuple[str, list[str], list[list[str]]]] = []
        lines = text.splitlines()

        for number, caption in enumerate(lines):
            if caption.startswith("**") and number + 2 < len(lines) and lines[number + 2].startswith("| "):
                rows = [row[2:-2].split(" | ") for row in itertools.takewhile(lambda row: row.startswith("| "), lines[number + 2:])]
                self.tables.append((caption, rows[0], rows[2:]))

    def all(self, caption: str) -> list[list[dict[str, str]]]:
        return [[dict(zip(columns, row)) for row in rows] for title, columns, rows in self.tables
                if title.startswith(f"**{caption}")]

    def rows(self, caption: str, **where: str) -> list[dict[str, str]]:
        return [row for row in self.all(caption)[0] if all(row[name] == want for name, want in where.items())]

    def row(self, caption: str, **where: str) -> dict[str, str]:
        (found,) = self.rows(caption, **where)

        return found

    def counts(self, caption: str) -> dict[str, int]:
        return {row["Counter"].strip("`"): int(row["Count"]) for row in self.rows(caption)}

    def medians(self, caption: str = PER_ISSUE, **where: str) -> list[str]:
        row = self.row(caption, **where)

        return [row[f"{axis}: median [95%]"] for axis in AXES]


class ReportProcessTestCase(ReportTestCase):
    """The report in its own process, where warnings are errors."""

    def process(self, *extra: object, options: tuple = (), month: str = MONTH, as_of: str = AS_OF,
                env: dict | None = None) -> subprocess.CompletedProcess:
        argv = [sys.executable, "-W", "error", *options, REPORT, *self.argv(month, as_of), *extra]

        return subprocess.run([str(arg) for arg in argv], capture_output=True, text=True, timeout=300, check=False, env=env)

    def rendered(self, extraction: Extraction | None, *extra: object, **kwargs: object) -> Rendered:
        if extraction is not None:
            extraction.write(self.csv)

        result = self.process(*extra, **kwargs)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        month = kwargs.get("month", MONTH)

        return Rendered((self.out / f"report-{month}.en.md").read_text(encoding="utf-8"))

    def bytes(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.out.iterdir()}


def measured(number: int, ratio: float, month: str = MONTH, model: str | None = None, **cells: object) -> tuple:
    """(issue, role row, run) of an issue whose only role has the same ratio in the three axes."""
    run = {} if model is None else {"model_id": model}

    return (issue(number, homologated=f"{month}-10T14:00:00Z", **cells),
            effort(number, "dev", minutes=round(10 * ratio, 6), usd=ratio, tokens=(round(100 * ratio), 0, 0, 0),
                   **estimate(10, 1, 100, ratio, ratio, ratio)),
            invocation(number, **run))


def extraction(rows: list[tuple]) -> Extraction:
    issues, roles, runs = zip(*rows)

    return Extraction(issues, roles, runs=runs)


SIX = [0.5, 0.8, 1.1, 1.4, 2.2, 3.0]


class StatisticsTests(ReportProcessTestCase):
    def test_ac13_ac14_the_golden_ratios_reach_both_files(self) -> None:
        """The specification's six ratios, with the interval of the row's own stream."""
        for options in MODES:
            with self.subTest(options=options):
                report = self.rendered(extraction([measured(n, ratio) for n, ratio in enumerate(SIX, 1)]), options=options)
                row = report.row(PER_ISSUE)

                for found, expected in zip(quartiles(SIX), (0.875, 1.25, 2.0)):
                    self.assertAlmostEqual(found, expected)

                for axis, name in zip(AXES, ("eff_time", "eff_cost", "eff_tokens")):
                    expected = interval(f"{name}.issue", SIX, statistics.median)
                    self.assertEqual(row[f"{axis}: median [95%]"], f"1.25 {expected}")
                    self.assertEqual(row[f"{axis}: P25–P75"], "0.88–2.00")
                    self.assertEqual(row[f"{axis}: geometric mean"], f"{statistics.geometric_mean(SIX):.2f}")
                    self.assertEqual(row[f"{axis}: in [0.5; 2]"], "4/6 (66.7%)")

                role = report.row(PER_ROLE, Role="dev")
                self.assertEqual(role["Time: median [95%]"], f"1.25 {interval('eff_time.role.dev', SIX, statistics.median)}")
                self.assertEqual(row["Mark"], SMALL)

    def test_ac14_the_golden_intervals_with_the_written_procedure(self) -> None:
        low, high, discarded = bootstrap(SIX, statistics.median, "84|eff_time.issue|2026-11|S1")
        self.assertEqual((round(low, 6), round(high, 6), discarded), (0.65, 2.6, 0))
        low, high, _ = bootstrap(SIX, statistics.geometric_mean, "84|eff_time.issue|2026-11|S1")
        self.assertAlmostEqual(low, 0.789410, places=6)
        # 2.039054 (2.0390535...), as accepted; the specification cut it to 2.039053.
        self.assertAlmostEqual(high, 2.039054, places=6)
        low, high, discarded = bootstrap([(2, 3), (0, 0), (1, 2), (3, 3), (0, 1)], share, "84|M6b|2026-11|S1")
        self.assertEqual((round(low, 6), round(high, 6), discarded), (0.25, 0.909091, 6))

    def test_ac14_the_stream_is_of_the_seed_the_metric_the_month_and_the_five_components(self) -> None:
        """M9 has an interval that moves with any part of the key, unlike a median of few issues."""
        returns = [0, 1, 3, 8, 21, 55, 144, 377, 610, 987]
        pairs = [(value, 1) for value in returns]
        data = Extraction([issue(n, cycles=value + 1) for n, value in enumerate(returns, 1)],
                          [effort(n, "reviewer") for n in range(1, len(returns) + 1)])
        row = self.rendered(data).row("M9")
        expected = interval("M9", pairs, share, series=QUALITY)
        self.assertEqual(row["M9: returns per issue [95%]"], f"220.60 {expected}")

        for part in ({"seed": 85}, {"month": "2026-10"}, {"series": SERIES}, {"series": QUALITY.replace(" · ", "|")}):
            self.assertNotEqual(interval("M9", pairs, share, **{"series": QUALITY, **part}), expected)

    def test_ac15_what_each_n_shows(self) -> None:
        for size in (1, 3, 4, 5, 19, 20):
            with self.subTest(n=size):
                values = [round(0.4 + step / 10, 6) for step in range(size)]
                row = self.rendered(extraction([measured(n, ratio) for n, ratio in enumerate(values, 1)])).row(PER_ISSUE)
                middle = f"{statistics.median(values):.2f}"
                shown = {1: middle, 3: f"{middle} {TOO_FEW}", 4: f"{middle} {TOO_FEW}"}.get(
                    size, f"{middle} {interval('eff_time.issue', values, statistics.median)}")
                self.assertEqual((row["N"], row["Time: median [95%]"]), (str(size), shown))
                self.assertEqual(row["Time: P25–P75"] == "n/a", size < 4)
                self.assertEqual((row["Time: geometric mean"] == "n/a", row["Time: in [0.5; 2]"] == "n/a"), (size == 1,) * 2)
                self.assertEqual(row["Mark"], SMALL if size < 20 else "")

    def test_ac16_a_zero_ratio_stays_in_the_median_and_leaves_no_geometric_mean(self) -> None:
        report = self.rendered(extraction([measured(n, ratio) for n, ratio in enumerate([0, 0.5, 1, 2, 3], 1)]))
        row = report.row(PER_ISSUE)
        self.assertTrue(row["Time: median [95%]"].startswith("1.00 ["))
        self.assertEqual((row["Time: geometric mean"], row["Time: in [0.5; 2]"]), ("n/a", "3/5 (60.0%)"))
        # Three axes, per issue and per role.
        self.assertEqual(report.counts("Inside the eligible")["zero_ratio"], 6)

    def test_ac16_the_ends_of_the_range_are_those_of_six_decimals(self) -> None:
        """As S3.3: the range ends are inclusive on the 6-decimal value."""
        values = [0.5, 2, 0.499999, 2.000001]
        row = self.rendered(extraction([measured(n, ratio) for n, ratio in enumerate(values, 1)])).row(PER_ISSUE)
        self.assertEqual(row["Time: in [0.5; 2]"], "2/4 (50.0%)")

    def test_ac16_an_issue_of_exactly_twice_its_estimates_is_inside(self) -> None:
        """8 + 8 minutes over 3 + 5: exactly 2, although 8 / 3 is written as 2.666667."""
        rows = [(issue(number), [
            effort(number, "dev", minutes=8, usd=1, **estimate(3, 1, 1, 2.666667, 1, 1)),
            effort(number, "reviewer", minutes=8, usd=1, **estimate(5, 1, 1, 1.6, 1, 1)),
        ]) for number in (1, 2)]
        row = self.rendered(Extraction([row for row, _ in rows], [role for _, roles in rows for role in roles])).row(PER_ISSUE)
        self.assertEqual(row["Time: median [95%]"], f"2.00 {TOO_FEW}")
        self.assertEqual(row["Time: in [0.5; 2]"], "2/2 (100.0%)")

    def test_ac16_more_than_5_percent_discarded_resamples_have_no_interval(self) -> None:
        """M6b of five issues: with one decided, a third of the resamples (0.8^5) has nothing to divide by; with three,
        1% (0.4^5)."""
        for decided, shown in ((1, "100.0% [n/a]"), (3, "100.0% [100.0%; 100.0%]")):
            with self.subTest(decided=decided):
                findings = [finding(n, 1, kind="improvement", resolution="applied" if n <= decided else "open") for n in range(1, 6)]
                report = self.rendered(Extraction([issue(n) for n in range(1, 6)], [effort(n, "reviewer") for n in range(1, 6)], findings))
                row = report.row("M6b", Role="reviewer")
                self.assertEqual((row["N"], row["`undecided`"], row["M6b: applied of decided [95%]"]),
                                 ("5", str(5 - decided), shown))


class DeterminismTests(ReportProcessTestCase):
    def rows(self) -> list[tuple]:
        return [measured(n, ratio) for n, ratio in enumerate(SIX, 1)]

    def test_ac17_the_same_inputs_give_the_same_bytes_everywhere(self) -> None:
        found = []

        for options, env in itertools.product(MODES, ({"PYTHONHASHSEED": "1", "TZ": "Asia/Tokyo"}, {"PYTHONHASHSEED": "2", "LC_ALL": "C"})):
            self.rendered(extraction(self.rows()), options=options, env={**os.environ, **env})
            found.append(self.bytes())

        self.assertEqual(len(found[0]), 2)
        self.assertTrue(all(files == found[0] for files in found))

    def test_ac17_the_order_of_the_rows_changes_nothing(self) -> None:
        self.rendered(extraction(self.rows()))
        first = self.bytes()
        self.rendered(extraction(self.rows()[::-1]))
        self.assertEqual(self.bytes(), first)

    def test_ac17_another_seed_changes_only_its_number_and_the_intervals(self) -> None:
        default = self.rendered(extraction(self.rows()))
        other = self.rendered(None, "--seed", "0")
        self.assertIn(interval("eff_time.issue", SIX, statistics.median, seed=0), other.row(PER_ISSUE)["Time: median [95%]"])

        def without(report: Rendered, seed: int) -> str:
            return re.sub(r"\[[\d.%]+; [\d.%]+\]", "[]", report.text).replace(f"seed {seed}, B", "seed, B")

        self.assertNotEqual(default.text, other.text)
        self.assertEqual(without(default, 84), without(other, 0))

    def test_ac17_other_roles_series_and_months_change_no_interval(self) -> None:
        alone = self.rendered(extraction(self.rows())).row(PER_ISSUE)
        more = extraction([*self.rows(), *(measured(n, 1.3, "2026-10") for n in range(20, 26)),
                           *(measured(n, 1.7, model=OTHER_MODEL) for n in range(30, 37))])
        report = self.rendered(more)
        self.assertEqual(report.row(PER_ISSUE, Series=SERIES), alone)
        # All values equal: [v; v].
        self.assertEqual(report.row(PER_ISSUE, Series=OTHER)["Time: median [95%]"], "1.70 [1.70; 1.70]")
        self.assertEqual([row["N"] for row in report.rows(PER_ISSUE)], ["7", "6"])
        trend = [row for table in report.all("Efficiency medians per month") for row in table]
        self.assertEqual({(row["Month"], row["Series"]): row["Time: median [95%]"] for row in trend},
                         {("2026-10", SERIES): "1.30 [1.30; 1.30]", (MONTH, SERIES): alone["Time: median [95%]"],
                          (MONTH, OTHER): "1.70 [1.70; 1.70]"})


class RefusalTests(ReportProcessTestCase):
    """A run that stops changes no earlier report, prints nothing on stdout and echoes no value."""

    def setUp(self) -> None:
        super().setUp()
        Extraction(
            [issue(1), issue(2)], [effort(1, "dev", **estimate(10, 1, 100, 1, 1, 1)), effort(1, "qa")], [bug(1, 1)],
            [escaped(2, 1, "2026-11-20T00:00:00Z")], [invocation(1), invocation(1, "qa"), invocation(None)],
        ).write(self.csv)
        self.clean = {name: (self.csv / name).read_bytes() for name in FILES}

        for language in LANGUAGES:
            (self.out / f"report-{MONTH}.{language}.md").write_text("earlier", encoding="utf-8")

        self.before = self.bytes()
        self.tried: set[str] = set()

    def assert_stops(self, message: str, *extra: object, **kwargs: object) -> None:
        """<message> is the whole error. Only the first case of each category in a test also runs with -OO."""
        category = message.split(": ")[-1]
        modes = MODES[:1] if category in self.tried else MODES
        self.tried.add(category)

        for options in modes:
            result = self.process(*extra, options=options, **kwargs)
            self.assertEqual((result.returncode, result.stdout), (2, ""), result.stderr)
            self.assertEqual(result.stderr.splitlines()[-1], f"error: {message}")

            for value in (SENTINEL, str(self.tmp), "Traceback"):
                self.assertNotIn(value, result.stderr)

        self.assertEqual(self.bytes(), self.before)

    def restore(self) -> None:
        for name, content in self.clean.items():
            (self.csv / name).write_bytes(content)

    def edit(self, name: str, change) -> None:
        path = self.csv / name
        path.write_text(change(path.read_text(encoding="utf-8")), encoding="utf-8")

    def test_ac22_every_file_is_checked(self) -> None:
        changes = {
            "renamed column": (lambda text: text.replace("issue_number", SENTINEL, 1), "invalid_header_or_row"),
            "extra column": (lambda text: text.replace("\n", f",{SENTINEL}\n", 1), "invalid_header_or_row"),
            "extra field": (lambda text: text.replace("\n", f",{SENTINEL}\n").replace(f",{SENTINEL}\n", "\n", 1), "invalid_header_or_row"),
            "no header": (lambda text: text.split("\n", 1)[1], "invalid_header_or_row"),
            "empty": (lambda text: "", "invalid_header_or_row"),
            "other alias": (lambda text: re.sub(r"(?m)^p1,", f"={SENTINEL}|x,", text, count=1), "row 1: invalid_value"),
            "other number": (lambda text: re.sub(r"(?m)^(p1),\d+", r"\1,01", text, count=1), "row 1: invalid_value"),
        }

        for name, (case, (change, category)) in itertools.product(FILES, changes.items()):
            with self.subTest(file=name, case=case):
                self.edit(name, change)
                # The unlinked invocation, without an issue, is after the linked ones here.
                self.assert_stops(f"{name}: {category}")

            self.restore()

    def test_ac22_bytes_that_are_not_text(self) -> None:
        for name in FILES:
            (self.csv / name).write_bytes(self.clean[name] + b"\xff\xfe")
            self.assert_stops(f"{name}: invalid_text")
            self.restore()

    def test_ac23_files_of_two_extractions(self) -> None:
        for name, message in (("issues.csv", "role_effort.csv: row 1: missing_issue"),
                              ("invocations.csv", "role_effort.csv: row 1: runs_mismatch"),
                              ("role_effort.csv", "invocations.csv: row 1: runs_mismatch"),
                              ("findings.csv", "issues.csv: row 1: findings_mismatch")):
            with self.subTest(file=name):
                self.edit(name, lambda text: text.split("\n", 1)[0] + "\n")
                self.assert_stops(message)

            self.restore()

    def test_ac23_repeated_rows(self) -> None:
        for name in ("issues.csv", "role_effort.csv", "findings.csv", "escaped_defects.csv"):
            with self.subTest(file=name):
                self.edit(name, lambda text: text + text.splitlines()[-1] + "\n")
                self.assert_stops(f"{name}: row {len(self.clean[name].splitlines())}: duplicate_key")

            self.restore()

    def test_ac23_values_outside_the_price_table(self) -> None:
        self.edit("invocations.csv", lambda text: text.replace("claude-opus-5-5", f"claude-{SENTINEL}", 1))
        self.assert_stops("invocations.csv: row 1: unknown_model")
        self.restore()
        self.edit("invocations.csv", lambda text: text.replace(PRICES, "2001-01-01", 1))
        self.assert_stops("invocations.csv: row 1: unknown_price_table_version")

    def test_ac20_arguments_show_no_value(self) -> None:
        seed, usage = "seed: not_a_non_negative_integer", "arguments: missing_or_invalid"

        for message, *extra in ((seed, "--seed", SENTINEL), (seed, "--seed", "1.5"), (seed, "--seed", "-1"),
                                (usage, f"--{SENTINEL}"), (usage, SENTINEL)):
            with self.subTest(extra=extra):
                self.assert_stops(message, *extra)

        for month, as_of, message in (
            (SENTINEL, AS_OF, "month: invalid"), ("2026-13", AS_OF, "month: invalid"), ("2026-1", AS_OF, "month: invalid"),
            (MONTH, SENTINEL, "as-of: invalid"), (MONTH, "2026-11-31", "as-of: invalid"), (MONTH, "20261231", "as-of: invalid"),
            ("2027-01", AS_OF, "month: after_as_of"), (MONTH, "2026-10-31", "month: after_as_of"),
        ):
            with self.subTest(month=month, as_of=as_of):
                self.assert_stops(message, month=month, as_of=as_of)

    def test_ac20_the_day_of_the_export_holds_the_whole_day(self) -> None:
        self.assert_stops("as-of: as_of_before_data", as_of="2026-11-19")
        self.assertEqual(self.process(as_of="2026-11-20").returncode, 0)

    def test_ac21_git_links_and_special_files(self) -> None:
        (self.tmp / SENTINEL).symlink_to(self.csv)
        self.assert_stops("input: missing_or_not_a_directory", "--input", self.tmp / SENTINEL)
        self.assert_stops("input: missing_or_not_a_directory", "--input", self.csv / "issues.csv")
        self.assert_stops("out: missing_or_not_a_directory", "--out", self.tmp / SENTINEL)
        self.assert_stops("out: missing_or_not_a_directory", "--out", self.tmp / "missing" / SENTINEL)
        inside = self.tmp / "repository" / SENTINEL
        inside.mkdir(parents=True)
        (self.tmp / "repository" / ".git").mkdir()
        self.assert_stops("input: inside_git_repository", "--input", inside)
        self.assert_stops("out: inside_git_repository", "--out", inside)
        self.assertEqual(list(inside.iterdir()), [])
        path = self.csv / "findings.csv"
        path.unlink()
        self.assert_stops("findings.csv: missing_unreadable_or_link")
        os.mkfifo(path)
        self.assert_stops("findings.csv: not_a_regular_file")
        path.unlink()
        path.symlink_to(self.tmp / "elsewhere.csv")
        (self.tmp / "elsewhere.csv").write_bytes(self.clean["findings.csv"])
        self.assert_stops("findings.csv: missing_unreadable_or_link")

    def test_ac21_an_output_link_is_not_followed(self) -> None:
        target = self.tmp / "target.md"
        target.write_text("untouched", encoding="utf-8")
        path = self.out / f"report-{MONTH}.pt-BR.md"
        path.unlink()
        path.symlink_to(target)
        self.before = self.bytes()
        self.assert_stops("out: existing_output_not_a_regular_file")
        self.assertEqual(target.read_text(encoding="utf-8"), "untouched")


class EmptyTests(ReportProcessTestCase):
    def test_ac24_header_only_files_give_a_complete_report(self) -> None:
        for options in MODES:
            report = self.rendered(Extraction(), options=options)
            self.assertEqual(re.findall(r"(?m)^#{2,3} (.+)$", report.text), HEADINGS)
            self.assertIn("This report is **descriptive, no control group**.", report.text.split("\n## ")[0])

            for caption, _, rows in report.tables:
                self.assertTrue(caption.endswith("(descriptive, no control group)"), caption)

                for row in rows:
                    with self.subTest(caption=caption, row=row):
                        known = [cell for cell in row if re.search(r"\d", cell) and "`" not in cell and cell != SMALL]
                        self.assertEqual(set(known) - {"0"}, set())

            self.assertNotIn("not tracked)", "".join(str(table) for table in report.tables))

    def test_ac24_a_month_without_issues_beside_one_with_them(self) -> None:
        report = self.rendered(extraction([measured(1, 1.5, "2026-10")]))
        self.assertEqual(report.row(PER_ISSUE)["N"], "0")
        (block,) = report.all("Efficiency medians per month")
        self.assertEqual([(row["Month"], row["Time: median [95%]"]) for row in block], [("2026-10", "1.50")])
        self.assertEqual(report.counts("Every issue of the files"),
                         {"canceled": 0, "no_homologation_date": 0, "other_month": 1, "cohort": 0})


def mixed(seed: int) -> Extraction:
    """Issues with every status the files can hold, in two months and two series."""
    pick = random.Random(seed)
    issues, roles, findings, defects, runs = [], [], [], [], []

    for number in range(1, 41):
        planned = pick.random() < 0.8
        before, scope = pick.choice([True, True, False, None]), pick.choice([False, False, True, None])
        doing = pick.choice(["2026-11-01T10:00:00Z", "2026-11-25T10:00:00Z", None])
        homologated = pick.choice(["2026-11-10T14:00:00Z", "2026-11-20T09:00:00Z", "2026-10-31T23:59:59Z", None])
        tracked = pick.choice([True, True, False, None]) if homologated else None
        has_cycle = pick.random() < 0.8
        quality = {} if has_cycle else dict.fromkeys(("cycles", "findings", "defects", "improvements", "test_bugs", "recurrences",
                                                      "unresolved_findings", "invocations"))
        ended = pick.choice([{}, {}, {"closed_at": "2026-11-28T00:00:00Z", "closed_reason": pick.choice(["completed", "not_planned", "duplicate"])}])
        issues.append(issue(number, alias="p1", homologated=homologated, **{
            "planning_status": "planned" if planned else "no_planning", "estimate_before_doing": before if planned else None,
            "scope_change": scope, "eff_eligible": planned and not scope and before is True, "escaped_tracked": tracked,
            "first_doing_at": doing, "first_doing_source": None if doing is None else pick.choice(["board", "transition"]),
            "records_valid": 9, "records_rejected": pick.randint(0, 2), "cycles": pick.randint(1, 3), **quality, **ended}))
        has_telemetry = pick.random() < 0.8
        model = pick.choice([{}, {"model_id": OTHER_MODEL}])

        for role in pick.sample(["dev", "reviewer", "security-reviewer", "qa"], pick.randint(0, 4)):
            times = pick.choice([0, 1, 1, 2]) if has_telemetry else None
            records = pick.randint(0, 2) if times else 1
            ratios = [pick.choice([0.4, 1.2, 2, None]) for _ in AXES] if planned else []
            cells = estimate(10, 1, 100, *ratios) if planned else {}
            by_main = {"invocations_by_main": 1} if role == "dev" and records and pick.random() < 0.3 else {}
            roles.append(effort(number, role, minutes=5, usd=pick.choice([0.5, None]), records=records, runs=times, **cells, **by_main))
            runs += [invocation(number, role, incomplete=pick.random() < 0.1, **model) for _ in range(times or 0)]

            if has_cycle and role != "dev" and pick.random() < 0.6:
                ordinal = len(findings) + 1
                findings.append(bug(number, ordinal) if role == "qa" else finding(number, ordinal, role, resolution=pick.choice(
                    ["applied", "rejected", "open", None]), reason=None))

        if planned and pick.random() < 0.3:
            roles.append({**not_run(number, "db-reviewer"), "invocations_transcript": 0 if has_telemetry else None})

    runs += [invocation(None), invocation(None, link="ambiguous_repository")]

    for number in range(1, 21):
        link = pick.choice(["linked", "linked", "no_origin", "ambiguous_origin", "before_homologation"])
        defects.append(escaped(number, pick.randint(1, 40) if link == "linked" else None,
                               pick.choice(["2026-10-30T00:00:00Z", "2026-11-20T00:00:00Z", "2026-12-20T00:00:00Z"]), link))

    return Extraction(issues, roles, findings, defects, runs)


class FunnelTests(ReportProcessTestCase):
    def test_the_funnels_add_up_and_both_files_agree(self) -> None:
        """AC27, AC32, AC37, AC38, AC40, AC44, AC45, AC48 and AC54 on generated data."""
        for seed in range(4):
            with self.subTest(seed=seed):
                data = mixed(seed)
                report = self.rendered(data)
                cohort = [row for row in data.rows["issues.csv"] if (row["first_to_homologation_at"] or "").startswith(MONTH)
                          and row.get("closed_reason") not in ("not_planned", "duplicate")]
                every = report.counts("Every issue of the files")
                self.assertEqual((sum(every.values()), every["cohort"]), (40, len(cohort)))
                self.assertEqual(list(every), ["canceled", "no_homologation_date", "other_month", "cohort"])
                funnel = report.counts("Population of the efficiencies")
                self.assertEqual(sum(funnel.values()), len(cohort))
                self.assertEqual(funnel, {
                    "no_planning": 0, "estimated_late": 0, "scope_change": 0, "order_undetermined": 0, "eligible": 0,
                    **Counter(map(self.eligibility, cohort))})
                effort_counts = report.counts("Issues measured completely")
                self.assertEqual(sum(count for name, count in effort_counts.items() if name not in ("unpriced", "effort_unknown")), len(cohort))
                planning = report.counts("Planned issues")
                self.assertEqual(sum(planning.values()), sum(row["planning_status"] == "planned" for row in cohort))
                self.assert_escapes(report, data, cohort)
                flow = report.counts("Issues with a lead time")
                self.assertEqual(flow["no_doing"] + flow["negative_lead"] + flow["measured"], len(cohort))
                self.assertEqual(sum(int(row["N"]) for row in report.rows("Lead time")), flow["measured"])
                self.assertEqual(sum(report.counts("Measured invocations of the files").values()), len(data.rows["invocations.csv"]))
                issue_rows = report.rows("Issues of the month")
                self.assertEqual(len(issue_rows), len(cohort))
                statuses = Counter(row["Status"].strip("`") for row in issue_rows)
                shown = sum(int(row["N"]) for row in report.rows(PER_ISSUE))
                self.assertEqual(statuses["measured"], shown)
                self.assertEqual(sum(statuses[name] for name in ("measured", "unmeasured", "nothing_ran", "dev_by_main")), funnel["eligible"])
                self.assert_rows_have_n(report)
                self.assert_same_in_portuguese(report.text)

    def eligibility(self, row: dict) -> str:
        reasons = {"no_planning": row["planning_status"] == "no_planning", "estimated_late": row["estimate_before_doing"] is False,
                   "scope_change": row["scope_change"] is True, "order_undetermined": not row["eff_eligible"], "eligible": True}

        return next(name for name, applies in reasons.items() if applies)

    def assert_escapes(self, report: Rendered, data: Extraction, cohort: list) -> None:
        counts = report.counts("Population of M1 and M4")
        self.assertEqual(sum(counts[name] for name in ("no_cycle_block", "qa_applicable", "qa_not_recorded", "without_qa")), len(cohort))
        rows = [row for row in report.rows(ESCAPES) if row["N (M4)"] != "0"]
        self.assertEqual(sum(int(row["N (M4)"]) for row in rows), counts["qa_applicable"])
        self.assertEqual(sum(int(row["N (M1)"]) for row in rows), counts["qa_applicable"] - counts["not_exported"] - counts["not_tracked"])
        linked = [row for row in data.rows["escaped_defects.csv"] if row["link"] == "linked"]
        others = [row for row in data.rows["escaped_defects.csv"] if row["link"] != "linked" and row["opened_at"].startswith(MONTH)]
        reasons = ("no_origin", "ambiguous_origin", "before_homologation", "origin_outside_cohort", "origin_without_qa",
                   "origin_not_exported", "origin_not_tracked", "after_window", "counted")
        self.assertEqual(sum(counts[name] for name in reasons), len(linked) + len(others))

    def assert_rows_have_n(self, report: Rendered) -> None:
        """AC30: each row of a metric has N, the mark below 20 and, of a series, its five components (AC28)."""
        for caption, columns, rows in report.tables:
            if columns == ["Counter", "Count"]:
                continue

            for row in rows:
                sizes = [int(cell) for column, cell in zip(columns, row) if re.search(r"\bN\b", column) and cell.isdigit()]
                self.assertTrue(sizes, caption)
                self.assertEqual(SMALL in row[columns.index("Mark")], min(sizes) < 20, (caption, row))
                self.assertEqual(row[columns.index("Series")].count(" · "), 4, caption)

    def assert_same_in_portuguese(self, english: str) -> None:
        portuguese = (self.out / f"report-{MONTH}.pt-BR.md").read_text(encoding="utf-8")
        pairs = list(itertools.zip_longest(english.splitlines(), portuguese.splitlines(), fillvalue=SENTINEL))

        for one, other in pairs:
            self.assertEqual(re.match(r"#* ?", one).group(), re.match(r"#* ?", other).group())

            if one.startswith("|"):
                self.assertEqual([numbers(cell) for cell in one.split("|")], [numbers(cell) for cell in other.split("|")])
                # Codes, series and unknown values are the same text.
                for cell, translated in zip(one.split("|"), other.split("|")):
                    if "`" in cell or " · " in cell or cell.strip() == "n/a":
                        self.assertEqual(cell, translated)
            else:
                self.assertEqual(sorted(numbers(one)), sorted(numbers(other)))


class EfficiencyTests(ReportProcessTestCase):
    def test_ac32_one_unknown_axis_of_one_role_leaves_only_that_axis_of_the_issue(self) -> None:
        report = self.rendered(Extraction([issue(1), issue(2)], [
            effort(1, "dev", minutes=10, usd=None, **estimate(10, 1, 100, 1, None, 1)),
            effort(1, "reviewer", minutes=30, usd=1, **estimate(10, 1, 100, 3, 1, 3)),
            effort(2, "dev", minutes=20, usd=3, **estimate(10, 1, 100, 2, 3, 2)),
        ]))
        row = report.row(PER_ISSUE)
        self.assertEqual([row[f"{axis}: N"] for axis in AXES], ["2", "1", "2"])
        # Never partial: the cost of issue 1 is not the 1.00 of its reviewer.
        self.assertEqual(report.medians(), [f"2.00 {TOO_FEW}", "3.00", f"2.00 {TOO_FEW}"])
        self.assertEqual(row["Mark"], f"{SMALL}; axes with different N")
        counts = report.counts("Inside the eligible")
        self.assertEqual([counts[name] for name in ("unmeasured", "missing_cost", "missing_tokens")], [0, 1, 0])
        self.assertEqual(report.row(PER_ROLE, Role="reviewer")["Cost: median [95%]"], "1.00")

    def test_ac33_planned_not_run_is_on_neither_side(self) -> None:
        report = self.rendered(Extraction([issue(101)], [
            effort(101, "dev", 1, minutes=30, usd=0.9, tokens=(60000, 10000, 2000, 5), **estimate(40, 1, 100000, 1.25, 1.5, 1.2)),
            effort(101, "dev", 2, minutes=20, usd=0.6, tokens=(40000, 6000, 2000, 5)),
            effort(101, "reviewer", minutes=5, usd=0.25, tokens=(20000, 5000, 5000, 5), **estimate(10, 0.25, 20000, 0.5, 1, 1.5)),
            not_run(101, "qa"), effort(101, "ux-reviewer", minutes=99, usd=9, planned="unplanned"),
        ]))
        self.assertEqual(report.medians(), ["1.10", "1.40", "1.25"])
        counts = report.counts("Inside the eligible")
        self.assertEqual((counts["planned_not_run: qa"], counts["unplanned: ux-reviewer"]), (1, 1))
        rework = {row["Axis"]: row["Median [95%]"] for row in report.rows("Rework")}
        self.assertEqual(rework, {"Time": "36.4%", "Cost": f"{0.6 / 1.75:.1%}", "Tokens": f"{48000 / 150000:.1%}"})
        self.assertEqual({row["Role"] for row in report.rows(PER_ROLE)}, {"dev", "reviewer"})

    def test_ac34_dev_by_the_main_agent_leaves_the_headline_in_all_axes(self) -> None:
        report = self.rendered(Extraction([issue(1), issue(2)], [
            effort(1, "dev", records=1, runs=0, source="declared", active_min=30, invocations_by_main=1, **estimate(20, 1, 100, 1.5)),
            effort(1, "reviewer", minutes=5, usd=1, **estimate(10, 1, 100, 0.5, 1, 1)),
            effort(2, "dev", minutes=20, usd=3, **estimate(10, 1, 100, 2, 3, 2)),
        ]))
        self.assertEqual(report.medians(), ["2.00", "3.00", "2.00"])
        self.assertEqual(report.medians(PER_ROLE, Role="dev"), ["2.00", "3.00", "2.00"])
        self.assertEqual(report.medians(PER_ROLE, Role="reviewer"), ["0.50", "1.00", "1.00"])
        main = report.row("Dev work by the main agent")
        self.assertEqual((main["Time: N"], main["Time: median [95%]"]), ("1", "1.50"))
        self.assertEqual(report.counts("Inside the eligible")["dev_by_main"], 1)
        self.assertEqual(report.counts("Issues measured completely")["dev_by_main"], 1)
        self.assertIn("30.0 declared minutes (N = 1)", report.text)
        self.assertEqual({row["Role"] for row in report.rows("Effort per role")}, {"dev"})

    def test_ac28_series_are_never_pooled(self) -> None:
        keys = {"model": {"model_id": OTHER_MODEL}, "several": {"model_id": None, "models": 2}, "none": {"model_id": None, "models": 0},
                "toolkit": {"toolkit_sha": "a" * 40}, "cap": {"idle_cap_s": 600}}
        rows = [measured(1, 1), *(measured(n, n) for n in range(2, 2 + len(keys)))]

        for (_, _, run), cells in zip(rows[1:], keys.values()):
            run.update(cells)

        report = self.rendered(extraction(rows))
        found = report.rows(PER_ISSUE)
        self.assertEqual(sorted(row["Series"] for row in found), sorted([
            SERIES, OTHER, SERIES.replace("claude-opus-5-5", "several"), SERIES.replace("claude-opus-5-5", "none"),
            SERIES.replace("unknown", "a" * 40), SERIES.replace("300", "600")]))
        self.assertEqual({row["N"] for row in found}, {"1"})
        # The lead time does not depend on the idle cap, so those two issues are one series.
        self.assertEqual(sorted(row["N"] for row in report.rows("Lead time")), ["1", "1", "1", "1", "2"])

    def test_ac37_each_issue_has_the_first_reason_why_it_was_not_measured(self) -> None:
        main = {"invocations_by_main": 1}
        report = self.rendered(Extraction([issue(n) for n in range(1, 9)], [
            effort(1, "dev", runs=None, **main), not_run(2, "dev"),
            effort(3, "dev", records=1, runs=0, source="declared", active_min=9, **main), effort(3, "qa", runs=0),
            # One record of reviewer more than its transcripts, which those of qa do not make up for.
            effort(4, "reviewer", records=2, runs=1), effort(4, "qa", records=1, runs=2),
            effort(5, "dev", 1, records=1, runs=0), effort(5, "dev", 2, records=1, runs=2),
            effort(6, "dev"), effort(7, "dev", usd=None)],
            runs=[invocation(6, incomplete=True)]))
        self.assertEqual(report.counts("Issues measured completely"), {
            "no_telemetry": 1, "nothing_ran": 2, "dev_by_main": 1, "missing_transcripts": 1, "incomplete_transcripts": 1,
            "complete": 2, "unpriced": 1, "effort_unknown": 3})

    def test_ac36_ac38_effort_and_planning(self) -> None:
        report = self.rendered(Extraction([issue(101), issue(102)], [
            effort(101, "dev", minutes=50), effort(101, "reviewer", minutes=5), effort(102, "dev", minutes=20),
            effort(102, "reviewer", minutes=15), effort(102, "qa", minutes=10)]))
        shares = {row["Role"]: row["Minutes: share [95%]"] for row in report.rows("Share of the measured effort")}
        self.assertEqual(shares, {role: f"{part} {TOO_FEW}" for role, part in
                                  (("dev", "70.0%"), ("reviewer", "20.0%"), ("qa", "10.0%"))})
        row = report.row("Effort per role", Role="reviewer", Amount="Active minutes")
        self.assertEqual((row["N"], row["Median [95%]"]), ("2", f"10.0 {TOO_FEW}"))
        pairs = {101: (6, 54), 102: (3, 17)}
        report = self.rendered(Extraction([issue(n) for n in pairs], [row for n, (plan, work) in pairs.items() for row in (
            estimation(n, "dev", plan), effort(n, "dev", minutes=work, **estimate(10, 1, 100, 1, 1, 1)))]))
        row = report.row("Cost of the estimation step", Amount="Active minutes")
        self.assertEqual((row["Planning: median [95%]"], row["Share of the issue: median [95%]"], row["Share of the month [95%]"]),
                         (f"4.5 {TOO_FEW}", f"12.5% {TOO_FEW}", f"11.2% {TOO_FEW}"))


class EscapeTests(ReportProcessTestCase):
    DELIVERED = "2026-11-10T14:00:00Z"

    def report_of(self, *opened: str, tracked: tuple = (True,), bugs: tuple = (), month: str = MONTH, as_of: str = "2027-01-31",
                  extra: tuple = ()) -> Rendered:
        numbers_ = range(1, len(tracked) + 1)
        sources = range(50, 50 + len(opened))

        return self.rendered(Extraction(
            [*(issue(n, escaped_tracked=value) for n, value in zip(numbers_, tracked)), *(issue(n, homologated=None) for n in sources)],
            [effort(n, "qa") for n in numbers_], [bug(n, 1) for n in bugs],
            [*(escaped(n, 1, moment) for n, moment in zip(sources, opened)), *extra]), month=month, as_of=as_of)

    def test_ac41_the_window_is_exactly_30_days(self) -> None:
        start = datetime.datetime.fromisoformat(self.DELIVERED[:-1])
        report = self.report_of(*(f"{(start + delta).isoformat()}Z" for delta in (
            datetime.timedelta(), datetime.timedelta(days=30), datetime.timedelta(days=30, seconds=1), datetime.timedelta(seconds=-1))))
        counts = report.counts("Population of M1 and M4")
        self.assertEqual((counts["counted"], counts["after_window"], counts["before_homologation"]), (2, 1, 1))
        self.assertEqual(report.row(ESCAPES)[M1], "2.00")

    def test_ac41_the_hand_checked_example(self) -> None:
        report = self.report_of("2026-11-13T14:00:00Z", "2026-12-09T14:00:00Z", "2026-12-11T14:00:00Z", tracked=(True,) * 4)
        self.assertEqual(report.row(ESCAPES)[M1], f"0.50 {TOO_FEW}")
        self.assertEqual(report.counts("Population of M1 and M4")["after_window"], 1)

    def test_ac42_m4_and_m1_have_their_own_n_and_untracked_is_never_zero(self) -> None:
        report = self.report_of(tracked=(True, True, True, True, False), bugs=(1, 5))
        row = report.row(ESCAPES)
        self.assertEqual([row[name] for name in ("N (M4)", "N (M1)")], ["5", "4"])
        self.assertTrue(row[M4].startswith("0.40 ["))
        self.assertEqual(row[M1], f"0 {TOO_FEW}")
        self.assertEqual(report.counts("Population of M1 and M4")["not_tracked"], 1)

        for tracked in ((False, False), (None, None), (False, None)):
            with self.subTest(tracked=tracked):
                row = self.report_of("2026-11-13T14:00:00Z", tracked=tracked).row(ESCAPES)
                self.assertEqual((row["N (M1)"], row[M1]), ("0", "n/a (not tracked)"))

    def test_ac43_maturity_and_m4_never_without_m1(self) -> None:
        for as_of, mature in (("2026-12-30", False), ("2026-12-31", True)):
            with self.subTest(as_of=as_of):
                report = self.report_of(bugs=(1,), as_of=as_of)
                caption, other = (ESCAPES, IMMATURE) if mature else (IMMATURE, ESCAPES)
                self.assertEqual(report.row(caption)[M4], "1.00")
                self.assertEqual(report.all(other), [])
                self.assertEqual("immature" in report.text.split("## Efficiencies")[0], not mature)
                trend = [row for table in report.all("M1 and M4 of the mature months") for row in table]
                self.assertEqual([row["Month"] for row in trend], [MONTH] if mature else [])

                for _, columns, _ in report.tables:
                    self.assertEqual(any(column.startswith("M4:") for column in columns), any(column.startswith("M1:") for column in columns))

    def test_ac44_a_defect_without_an_origin_counts_in_the_month_it_was_opened(self) -> None:
        opened = {51: "2026-11-30T23:59:59Z", 52: "2026-12-01T00:00:00Z"}
        for link in ("no_origin", "ambiguous_origin", "before_homologation"):
            with self.subTest(link=link):
                data = Extraction([issue(n, homologated=None) for n in opened], defects=[escaped(n, None, moment, link) for n, moment in opened.items()])
                self.assertEqual(self.rendered(data).counts("Population of M1 and M4")[link], 1)

    def test_ac44_reasons_why_a_linked_defect_does_not_count(self) -> None:
        report = self.rendered(Extraction(
            [issue(1), issue(2), issue(3, homologated="2026-10-10T00:00:00Z"), issue(4, closed_reason="duplicate"), issue(5, escaped_tracked=None),
             issue(6, escaped_tracked=False), *(issue(n, homologated=None) for n in range(51, 57))],
            [effort(n, "qa") for n in (1, 3, 4, 5, 6)], defects=[escaped(50 + n, n, "2026-11-20T00:00:00Z") for n in range(1, 7)]))
        counts = report.counts("Population of M1 and M4")
        self.assertEqual({name: counts[name] for name in ("counted", "origin_without_qa", "origin_outside_cohort", "origin_not_exported", "origin_not_tracked")},
                         {"counted": 1, "origin_without_qa": 1, "origin_outside_cohort": 2, "origin_not_exported": 1, "origin_not_tracked": 1})


class GuardrailTests(ReportProcessTestCase):
    GP1 = "G-P1: M4 fell and M1 rose since the month before"

    def months(self, bugs: tuple, escapes: tuple, names: tuple = ("2026-10", "2026-11"), models: tuple = ("", ""),
               as_of: str = "2026-12-31") -> bool:
        """Whether November has the warning, with two issues and these bugs and escapes in each month."""
        issues, roles, findings, defects, runs = [], [], [], [], []

        for index, month in enumerate(names):
            for number in (10 * index + 1, 10 * index + 2):
                issues.append(issue(number, homologated=f"{month}-10T14:00:00Z"))
                roles.append(effort(number, "qa"))
                runs.append(invocation(number, "qa", **({"model_id": models[index]} if models[index] else {})))

            findings += [bug(10 * index + 1, ordinal) for ordinal in range(1, bugs[index] + 1)]

            for ordinal in range(escapes[index]):
                source = 100 + 10 * index + ordinal
                issues.append(issue(source, homologated=None))
                defects.append(escaped(source, 10 * index + 1, f"{month}-11T00:00:00Z"))

        report = self.rendered(Extraction(issues, roles, findings, defects, runs), as_of=as_of, month=names[-1])
        marked = [row["Month"] for table in report.all("M1 and M4 of the mature months") for row in table if self.GP1 in row["Mark"]]
        own = [row for row in report.rows(IMMATURE if as_of < "2026-12-31" else ESCAPES) if self.GP1 in row["Mark"]]
        self.assertEqual(marked, [names[-1]] if own else [])

        return bool(own)

    def test_ac46_gp1_edges(self) -> None:
        self.assertTrue(self.months((2, 1), (0, 1)))

        for name, kwargs in {
            "M4 unchanged": {"bugs": (1, 1), "escapes": (0, 1)}, "M1 unchanged": {"bugs": (2, 1), "escapes": (1, 1)},
            "both fell": {"bugs": (2, 1), "escapes": (2, 1)}, "both rose": {"bugs": (1, 2), "escapes": (0, 1)},
            "immature": {"bugs": (2, 1), "escapes": (0, 1), "as_of": "2026-12-30"},
            "another series": {"bugs": (2, 1), "escapes": (0, 1), "models": ("", OTHER_MODEL)},
            "a month between": {"bugs": (2, 1), "escapes": (0, 1), "names": ("2026-09", "2026-11")},
        }.items():
            with self.subTest(name):
                self.assertFalse(self.months(**kwargs))

    def test_ac46_gp2_gp3_and_gp4(self) -> None:
        costs = {1: 1.75, 2: 0.8, 3: 2.45}
        blocked = {1: 1, 2: 0, 3: 2}
        findings = [finding(1, ordinal, resolution="rejected", reason="wrong") if ordinal == 1 else
                    finding(1, ordinal, resolution="rejected", reason="not_worth") if ordinal == 2 else
                    finding(1, ordinal, kind="improvement", resolution="applied" if ordinal < 6 else "deferred") for ordinal in range(1, 9)]
        findings += [finding(1, 9, resolution="open"), finding(1, 10), bug(1, 11, resolution="rejected", reason="wrong")]
        report = self.rendered(Extraction([issue(n) for n in costs], [
            *(effort(n, "qa", usd=usd, checks_run=4, checks_blocked=blocked[n]) for n, usd in costs.items()),
            effort(1, "reviewer", checks_run=3, checks_blocked=0)], findings))
        self.assertEqual(report.row("G-P2")["Median [95%]"], f"1.7500 {TOO_FEW}")
        row = report.row("G-P3", Role="qa")
        self.assertEqual([row["N"], *list(row.values())[3:5]], ["3", f"1.00 {TOO_FEW}", f"20.0% {TOO_FEW}"])
        every = report.row("G-P3", Role="all roles")
        self.assertEqual(list(every.values())[4], f"{3 / 18:.1%} {TOO_FEW}")
        row = report.row("G-P4", Role="all roles")
        self.assertEqual([row[name] for name in ("Wrong", "Decided", "`undecided`", "G-P4: wrong of decided [95%]")], ["1", "8", "2", "12.5%"])
        self.assertEqual(report.rows("G-P4", Role="qa"), [])

    def test_ac46_gp5_is_an_integer_comparison_over_the_cohort(self) -> None:
        for valid, rejected, marked in ((45, 5, False), (44, 6, True), (9, 1, False), (0, 0, False), (0, 1, True)):
            with self.subTest(valid=valid, rejected=rejected):
                data = Extraction([issue(1, records_valid=valid, records_rejected=rejected), issue(2, homologated=None, records_rejected=99)],
                                  [effort(1, "qa", minutes=1)])
                report = self.rendered(data)
                row = report.row(ESCAPES)
                self.assertEqual("incomplete" in row["Mark"], marked)
                shown = f"{valid / (valid + rejected):.1%}" if valid else "0%" if rejected else "n/a"
                self.assertIn(f"G-P5, valid record lines: {shown} ({valid} of {valid + rejected}; N = 1)", report.text)
                # What is measured, not declared, has no mark.
                self.assertFalse(any("incomplete" in row["Mark"] for row in report.rows("Effort per role")))

    def test_ac39_quality(self) -> None:
        bugs = {2: ["exception"], 3: ["exception", "main", "scope_requirement"]}
        findings = [bug(n, ordinal, name) for n, names in bugs.items() for ordinal, name in enumerate(names, 1)]
        improvements = ["applied"] * 4 + ["rejected", "deferred", "open", None]
        findings += [finding(1 + index % 2, 20 + index, kind="improvement", resolution=value, reason="not_worth" if value == "rejected" else None)
                     for index, value in enumerate(improvements)]
        findings += [finding(1 + index % 2, 40 + index, severity=severity) for index, severity in enumerate(["high", "low", "low", "low"])]
        report = self.rendered(Extraction(
            [issue(1), issue(2), issue(3, cycles=3, recurrences=2)],
            [*(effort(n, "qa") for n in (1, 2, 3)), effort(1, "reviewer"), effort(2, "reviewer")], findings))
        row = report.row(ESCAPES)
        self.assertEqual((row[M4], row["M4b: issues with a bug [95%]"], row["Recurrences"]), (f"1.33 {TOO_FEW}", f"66.7% {TOO_FEW}", "2"))
        classes = {row["Bug class"]: (row["Root causes"], row["Share [95%]"].split()[0]) for row in report.rows("M5")}
        self.assertEqual(classes, {"`main`": ("1", "25.0%"), "`alternative`": ("0", "0%"), "`exception`": ("2", "50.0%"),
                                   "`scope_requirement`": ("1", "25.0%"), "`scope_implementation`": ("0", "0%")})
        # Issue #144: the `reviewer` origin also holds the `dev-reviewer`.
        m6 = report.row("M6:", Origin="reviewer and dev-reviewer")
        self.assertEqual((m6["N"], m6["M6: applied per issue [95%]"], m6["M6: raised per issue [95%]"]), ("2", f"2.00 {TOO_FEW}", f"4.00 {TOO_FEW}"))
        m6b = report.row("M6b", Role="reviewer")
        self.assertEqual((m6b["M6b: applied of decided [95%]"], m6b["`undecided`"]), (f"66.7% {TOO_FEW}", "2"))
        m7 = report.row("M7", Role="all roles")
        self.assertEqual([m7[f"M7 {name} [95%]"].split()[0] for name in ("critical", "high", "medium", "low", "all severities")],
                         ["0", "0.50", "0", "1.50", "2.00"])
        m9 = report.row("M9")
        self.assertEqual([m9[name].split()[0] for name in ("M9: returns per issue [95%]", "M9: median [95%]", "M9: issues with rework [95%]")],
                         ["0.67", "0", "33.3%"])


class FlowTests(ReportProcessTestCase):
    def test_ac45_lead_approval_and_outside(self) -> None:
        runs = [invocation(1, start="2026-11-10T10:00:00.000Z", end="2026-11-10T11:00:00Z", human_wait_min=1.5),
                invocation(1, start="2026-11-10T10:30:00.000Z", end="2026-11-10T11:30:00Z", human_wait_min=2),
                # Clipped to the lead time, and one whose truncated end precedes its start.
                invocation(1, start="2026-11-10T13:30:00.000Z", end="2026-11-10T14:30:00Z"),
                invocation(1, start="2026-11-10T12:00:00.900Z", end="2026-11-10T12:00:00Z")]
        report = self.rendered(Extraction([issue(1)], [effort(1, "dev", records=4, runs=4)], runs=runs))
        self.assertEqual([report.row(caption)["Median [95%]"] for caption in ("Lead time", "Approval wait", "Outside subagents")],
                         ["4.00", "3.5", "2.00"])
        self.assertNotRegex(report.text, "(?i)human wait")
        self.assertIn("a lower bound", report.text)

    def test_ac45_exclusions(self) -> None:
        doing = {1: None, 2: "2026-11-10T14:00:01Z", 3: "2026-11-10T14:00:00Z", 4: "2026-11-10T10:00:00Z"}
        report = self.rendered(Extraction(
            [issue(n, first_doing_at=moment, first_doing_source=None if moment is None else "transition") for n, moment in doing.items()],
            [effort(4, "dev")], runs=[invocation(4, end=None)]))
        counts = report.counts("Issues with a lead time")
        self.assertEqual(counts, {"no_doing": 1, "negative_lead": 1, "measured": 2, "mixed_clock": 2, "no_interval": 1})


DAY = "2026-01-05T"


class PipelineTests(ExtractorTestCase):
    """Exports and transcripts through both commands, each in its own process."""

    def work(self, name: str, role: str, number: int, start: str, minutes: int, tokens: tuple) -> None:
        """A transcript with one reply each minute, the tokens in the first."""
        begin = datetime.datetime.fromisoformat(f"{DAY}{start}:00")
        times = [f"{(begin + datetime.timedelta(minutes=step)).isoformat()}Z" for step in range(minutes + 1)]
        self.transcript(name, said(times[0], issue_line(number)), *(
            reply(f"{name}-{step}", moment, tokens if step == 1 else (0, 0, 0, 0)) for step, moment in enumerate(times[1:], 1)), role=role)

    def delivered_issue(self) -> dict:
        """The specification's p1#101: dev in two cycles, reviewer, and qa estimated but not run."""
        self.work("dev1", "dev", 1, "10:00", 30, (30000, 40000, 0, 0))
        self.work("rev", "reviewer", 1, "10:35", 5, (23125, 6875, 0, 100000))
        self.work("dev2", "dev", 1, "11:10", 20, (26250, 23750, 0, 0))
        plan = [line(rec="block", kind="planning", requested_by="po")] + [
            line(rec="estimate", role=role, estimate_min=minutes, estimate_usd_eq=usd, estimate_tokens=tokens)
            for role, minutes, usd, tokens in (("dev", 40, 1, 100000), ("reviewer", 10, 0.25, 20000), ("qa", 10, 0.2, 20000))]
        first = [header(1), record("dev", 1, "complete"), record("reviewer", 1, "findings"),
                 line(rec="finding", role="reviewer", cycle=1, id="F1", kind="defect", severity="high", test_bug=False),
                 resolution("F1", "applied"), transition("doing", at("11:00"))]
        second = [header(2), record("dev", 2, "complete"), transition("to_homologation", at("13:30"))]

        return exported(1, [comment(plan, at("09:00")), comment(first, at("11:00"), 2), comment(second, at("12:00"), 3)],
                        [board("Doing", at("09:30")), board("To Homologation", at("13:30"))])

    def qa_issue(self) -> dict:
        """An issue without planning, with QA, one bug and one escaped defect."""
        self.work("qa", "qa", 2, "15:00", 4, (1000, 0, 0, 0))
        cycle = [header(1), record("qa", 1, "ready_with_risks", run=3, blocked=1), record_bug("F1", 1, "RC1"), resolution("F1", "applied"),
                 transition("to_homologation", at("16:00"))]

        return exported(2, [comment(cycle, at("16:00"))], [board("Doing", at("14:00")), board("To Homologation", at("16:00"))],
                        references=[reference(9), reference(8)])

    def extracted(self, *issues: dict, config: dict, projects: tuple = ("-work",)) -> None:
        argv = [sys.executable, EXTRACTOR_DIR / "pm_extract.py", *self.telemetry_argv(*issues, config=config, projects=projects)]
        result = subprocess.run([str(arg) for arg in argv], capture_output=True, text=True, timeout=300, check=False)
        self.assertEqual((result.returncode, result.stderr), (0, ""))

    def reported(self, options: tuple = (), month: str = "2026-01", as_of: str = "2026-03-03") -> Rendered:
        out = self.tmp / "report"
        out.mkdir(exist_ok=True)
        argv = [sys.executable, "-W", "error", *options, REPORT, "--input", self.out, "--out", out, "--month", month, "--as-of", as_of]
        result = subprocess.run([str(arg) for arg in argv], capture_output=True, text=True, timeout=300, check=False)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertEqual({path.name: path.stat().st_mode & 0o777 for path in out.iterdir()},
                         {f"report-{month}.{language}.md": 0o600 for language in LANGUAGES})

        return Rendered((out / f"report-{month}.en.md").read_text(encoding="utf-8"))

    def config(self) -> dict:
        config = copy.deepcopy(CONFIG)
        config["repos"][REPO]["escaped_tracking_since"] = "2026-01-01"

        return config

    def issues(self) -> list[dict]:
        late = exported(3, [comment([line(rec="block", kind="planning", requested_by="dev"),
                                     line(rec="estimate", role="dev", estimate_min=1, estimate_usd_eq=1, estimate_tokens=1)], at("11:00"))],
                        [board("Doing", at("10:00")), board("To Homologation", at("12:00"))])
        changed = exported(4, [comment([line(rec="block", kind="planning", requested_by="dev"),
                                        line(rec="estimate", role="dev", estimate_min=1, estimate_usd_eq=1, estimate_tokens=1)], at("09:00"))],
                           [board("Doing", at("10:00")), board("To Homologation", at("12:00")), label(at("11:00"))])
        main = exported(5, [comment([line(rec="block", kind="planning", requested_by="dev"),
                                     line(rec="estimate", role="dev", estimate_min=30, estimate_usd_eq=1, estimate_tokens=1)], at("09:00")),
                            comment([header(1), record("dev", 1, "complete", minutes=45)], at("11:00"), 2)],
                        [board("Doing", at("10:00")), board("To Homologation", at("12:00"))])

        return [self.delivered_issue(), self.qa_issue(), late, changed, main,
                exported_defect(8, created="2026-02-04T16:00:01Z"), exported_defect(9, created="2026-02-04T16:00:00Z")]

    def test_the_extractor_and_the_report_give_the_hand_checked_numbers(self) -> None:
        """AC31 to AC37, AC39 to AC41 and AC45 from synthetic exports and transcripts."""
        self.extracted(*self.issues(), config=self.config())

        for options in MODES:
            with self.subTest(options=options):
                report = self.reported(options)
                self.assertEqual(report.medians(), ["1.10", "1.40", "1.25"])
                self.assertEqual(report.row(PER_ISSUE)["Series"], SERIES)
                self.assertEqual(report.medians(PER_ROLE, Role="dev"), ["1.25", "1.50", "1.20"])
                # The cache reads are in the cost (0.1 M at 0.20 USD) and not in the tokens.
                self.assertEqual(report.medians(PER_ROLE, Role="reviewer"), ["0.50", "1.00", "1.50"])
                self.assertEqual({row["Axis"]: row["Median [95%]"] for row in report.rows("Rework")}["Time"], "36.4%")
                self.assertEqual(report.counts("Population of the efficiencies"), {
                    "no_planning": 1, "estimated_late": 1, "scope_change": 1, "order_undetermined": 0, "eligible": 2})
                counts = report.counts("Inside the eligible")
                self.assertEqual((counts["planned_not_run: qa"], counts["dev_by_main"]), (1, 1))
                self.assertEqual(report.row("Dev work by the main agent")["Time: median [95%]"], "1.50")
                row = report.row(ESCAPES)
                self.assertEqual((row["Series"], row[M4], row[M1]), (QUALITY, "1.00", "1.00"))
                escapes = report.counts("Population of M1 and M4")
                self.assertEqual((escapes["counted"], escapes["after_window"]), (1, 1))
                self.assertEqual(report.row("G-P3", Role="qa")["G-P3: blocked share of checks [95%]"], "25.0%")
                measured_counts = report.counts("Issues measured completely")
                # Issues 1 and 2; 3 and 4 have no run; 5 is the main agent's.
                self.assertEqual((measured_counts["complete"], measured_counts["nothing_ran"], measured_counts["dev_by_main"]), (2, 2, 1))
                outside = report.row("Outside subagents")
                # (4 h - 55 min) and (2 h - 4 min).
                self.assertEqual(outside["Median [95%]"], f"{((240 - 55) / 60 + (120 - 4) / 60) / 2:.2f} {TOO_FEW}")

    def test_an_extraction_without_transcripts_is_unknown_not_zero(self) -> None:
        self.extracted(*self.issues(), config=CONFIG, projects=())
        report = self.reported()
        self.assertEqual(report.row(PER_ISSUE)["N"], "0")
        counts = report.counts("Issues measured completely")
        self.assertEqual((counts["no_telemetry"], counts["complete"]), (5, 0))
        row = report.row(ESCAPES)
        self.assertEqual((row["Series"], row[M4], row[M1]), ("unmeasured · unmeasured · unmeasured · n/a · n/a", "1.00", "n/a (not tracked)"))
        self.assertEqual(report.rows("Share of the measured effort")[0]["Role"], "n/a")

    def test_nothing_of_the_exports_but_aliases_and_numbers_is_shown(self) -> None:
        self.extracted(*self.issues(), config=self.config())
        self.reported()

        for path in (self.tmp / "report").iterdir():
            text = path.read_text(encoding="utf-8")

            for value in ("example-owner", "example-repo", "octo-user", "PVT_board1", str(Path(self.tmp).resolve()), "SYNTHETIC"):
                self.assertNotIn(value, text)


if __name__ == "__main__":
    unittest.main()
