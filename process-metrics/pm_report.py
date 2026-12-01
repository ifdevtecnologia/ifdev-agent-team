#!/usr/bin/env python3
"""Writes the internal monthly report of one extraction, in English and in Portuguese, with the same numbers.

    python3 process-metrics/pm_report.py --input DIR --out DIR --month YYYY-MM --as-of YYYY-MM-DD [--seed N]

Reads only the five CSV files of <input> and the price table, and never uses the network, the clock or a model. Both
directories must exist outside any Git repository. Everything is checked and both files rendered before anything is
written; the same inputs give byte-identical files. The output and the errors hold only counts, file names, ordinals
and categories. See docs/process-metrics.md.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from pm_catalog_en import CATALOG as ENGLISH
from pm_catalog_pt import CATALOG as PORTUGUESE
from pm_cli import Parser, run
from pm_cohort import COHORT_REASONS, cohort_months, cohort_of, cohort_reason, is_mature, matures_on, next_month, tally
from pm_dataset import INPUT, Dataset, check_as_of, load_dataset
from pm_document import Block, Context, Heading, Line, Number, counters
from pm_efficiency import efficiency_blocks, eligible_efficiencies
from pm_effort import cost_table, effort_blocks
from pm_files import InputError, check_directory, check_output_directory
from pm_flow import flow_blocks
from pm_quality import gp5_line, month_quality, quality_blocks, warnings
from pm_render import render
from pm_runs import LINKS
from pm_shared import RESAMPLES, is_iso_date, write_atomic
from pm_trend import month_efficiencies, trend_blocks

OUT = "out"
LANGUAGES = {"en": ENGLISH, "pt-BR": PORTUGUESE}
DEFAULT_SEED = "84"
SEED = re.compile(r"[0-9]{1,18}")
# The last month leaves room for the dates after it.
MONTH = re.compile(r"(?!0000|9999)[0-9]{4}-(?:0[1-9]|1[0-2])")
DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")
FIXED_NOTES = ("note_unit", "note_not_measured", "note_statistics", "note_series", "note_toolkit", "note_usd")
LIMITATIONS = ("note_no_control", "note_declared", "note_selection", "note_labelling", "note_skipped", "note_people", "note_pseudonymous")


def report_files(month: str) -> dict[str, str]:
    """{language: file name}."""
    return {language: f"report-{month}.{language}.md" for language in LANGUAGES}


def _opening(dataset: Dataset, month: str, as_of: str, seed: int) -> list[Block]:
    cohort = cohort_of(dataset, month)
    blocks: list[Block] = [
        Heading("title", {"month": month}, level=1),
        Line("label_line"),
        Line("line_internal"),
        Line("line_period", {"month": month, "as_of": as_of}),
    ]

    if as_of < next_month(month).isoformat():
        blocks.append(Line("line_in_progress"))

    if not is_mature(month, as_of):
        blocks.append(Line("line_immature", {"date": matures_on(month).isoformat()}))

    return [
        *blocks,
        Line("line_cohort", {"n": Number(len(cohort))}),
        Line("line_seed", {"seed": str(seed), "resamples": str(RESAMPLES)}),
        gp5_line(cohort),
        *(Line(note) for note in FIXED_NOTES),
    ]


def _coverage(dataset: Dataset, month: str) -> list[Block]:
    cohort = cohort_of(dataset, month)
    runs = [run for issue in cohort for run in issue.runs]

    return [
        Heading("heading_coverage"),
        counters("table_cohort", tally(COHORT_REASONS, (cohort_reason(issue, month) for issue in dataset.issues))),
        counters("table_measurement", [
            ("open_issues", sum(issue.row["closed_at"] is None for issue in cohort)),
            ("invocations_unpriced", sum(run["cost_usd_eq"] is None for run in runs)),
            ("invocations_incomplete", sum(run["incomplete"] for run in runs)),
        ]),
        counters("table_links", [(link, dataset.links[link]) for link in LINKS]),
    ]


def build_document(dataset: Dataset, month: str, as_of: str, seed: int) -> list[Block]:
    """The whole report, computed once for every language. The month of the report is the last one of the trend, even
    without issues."""
    context = Context(seed, month)
    cohort = cohort_of(dataset, month)
    months = sorted({*cohort_months(dataset, month), month})
    trend = month_efficiencies(seed, dataset, months)
    qualities = month_quality(seed, dataset, months)
    warned = warnings(qualities, as_of)
    efficiencies = eligible_efficiencies(cohort)
    costs = cost_table(context, cohort)

    return [
        *_opening(dataset, month, as_of, seed),
        *efficiency_blocks(context, cohort, efficiencies, trend[-1][1]),
        costs,
        *effort_blocks(context, cohort, costs),
        *quality_blocks(context, dataset, cohort, qualities[-1].rows, warned, as_of),
        *flow_blocks(context, cohort),
        *trend_blocks(trend, qualities, warned, as_of),
        *_coverage(dataset, month),
        Heading("heading_limitations"),
        *(Line(note) for note in LIMITATIONS),
    ]


def _checked_month(month: str, as_of: str) -> None:
    if not MONTH.fullmatch(month):
        raise InputError("month", "invalid")

    if not DATE.fullmatch(as_of) or not is_iso_date(as_of):
        raise InputError("as-of", "invalid")

    if month > as_of[:len(month)]:
        raise InputError("month", "after_as_of")


def report(source: Path, out: Path, month: str, as_of: str, seed: str) -> list[str]:
    """Writes the two files and returns the summary lines."""
    _checked_month(month, as_of)

    if not SEED.fullmatch(seed):
        raise InputError("seed", "not_a_non_negative_integer")

    names = report_files(month)
    check_directory(source, INPUT)
    check_directory(out, OUT)
    check_output_directory(out, tuple(names.values()), OUT)
    dataset = load_dataset(source)
    check_as_of(dataset, as_of)
    document = build_document(dataset, month, as_of, int(seed))
    rendered = {names[language]: render(document, catalog) for language, catalog in LANGUAGES.items()}

    try:
        for name, text in rendered.items():
            write_atomic(out / name, text)
    except OSError:
        raise InputError(OUT, "not_writable") from None

    return [
        f"files: {len(rendered)}",
        f"issues: {len(dataset.issues)}",
        f"cohort: {len(cohort_of(dataset, month))}",
        f"months: {len(cohort_months(dataset, month))}",
    ]


# A literal: `python -OO` strips docstrings.
DESCRIPTION = "Writes the internal monthly process report of one extraction, in English and in Portuguese."


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = Parser(prog="pm_report.py", description=DESCRIPTION)
    parser.add_argument("--input", type=Path, required=True, help="directory with the five CSV files of one extraction")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--month", required=True, help="the month of the report, YYYY-MM")
    parser.add_argument("--as-of", required=True, help="the UTC day of the export, YYYY-MM-DD")
    parser.add_argument("--seed", default=DEFAULT_SEED, help="seed of the bootstrap intervals (default: %(default)s)")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    return run(lambda: report(args.input, args.out, args.month, args.as_of, args.seed))


if __name__ == "__main__":
    sys.exit(main())
