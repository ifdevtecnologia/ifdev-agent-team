#!/usr/bin/env python3
"""Extracts `process-metrics v1` records into issues.csv, role_effort.csv, findings.csv and
escaped_defects.csv and, from local Claude Code transcripts, the measured invocations into invocations.csv.

    python3 process-metrics/pm_extract.py --export F [--export F ...] --config C --out DIR [--local-dir D]
        [--transcripts DIR ...] [--previous F] [--idle-cap-seconds N] [--price-table-version V]

Reads only the given files and never uses the network. Every input must not be a link and, but for the
transcripts, must be outside any Git repository. All inputs are checked and the five files rendered
before anything is written; the same inputs give byte-identical files. The output and the errors hold
only counts, file roles, ordinals and categories, never content. See docs/process-metrics.md.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path
from typing import NoReturn

from pm_files import InputError, check_directory, check_output_directory
from pm_inputs import LOCAL_DIR, Issue, load_config, load_export, load_local, merge_issues
from pm_reader import has_label
from pm_runs import INVOCATIONS_FILE
from pm_shared import CsvValueError, render_csv, write_atomic
from pm_tables import ESCAPED_FILE, FINDINGS_FILE, ISSUES_FILE, ORIGIN_LINKS, ROLE_EFFORT_FILE, build_tables
from pm_telemetry import DEFAULT_IDLE_CAP_SECONDS, Options, load_telemetry, summary_lines

OUT = "out"
FILES = (ISSUES_FILE, ROLE_EFFORT_FILE, FINDINGS_FILE, ESCAPED_FILE, INVOCATIONS_FILE)
INPUT_ERROR = 2
INTERNAL_ERROR = 3


def extract(
    exports: list[Path], config_path: Path, out: Path, local_dir: Path | None, options: Options
) -> list[str]:
    """Writes the five files and returns the summary lines."""
    check_output_directory(out, FILES, OUT)

    if local_dir is not None:
        check_directory(local_dir, LOCAL_DIR)

    config = load_config(config_path)
    loaded = []
    exported = set()

    for ordinal, path in enumerate(exports, start=1):
        place = f"export {ordinal}"
        repo, found = load_export(path, config, place)
        exported.add(repo)
        loaded.append((place, found))

    local = load_local(local_dir, config) if local_dir is not None else []
    without_export = {issue.repo for issue in local} - exported
    issues = merge_issues(loaded, local)
    telemetry = load_telemetry(options, config)
    tables = build_tables(issues, None if telemetry is None else telemetry.runs)
    rendered = {}

    for name in FILES:
        columns, rows = tables[name]

        try:
            rendered[name] = render_csv(columns, rows)
        except CsvValueError:
            raise InputError(name, "invalid_value") from None

    try:
        out.mkdir(mode=0o700, exist_ok=True)

        for name, text in rendered.items():
            write_atomic(out / name, text)
    except OSError:
        raise InputError(OUT, "not_writable") from None

    rows = {name: rows for name, (_, rows) in tables.items()}
    lines = _summary(rows, issues) + [f"local_repositories_without_export: {len(without_export)}"]

    if telemetry is None:
        return lines

    return lines + summary_lines(telemetry.counts, rows[INVOCATIONS_FILE], rows[ROLE_EFFORT_FILE])


def _summary(rows: dict[str, list], issues: list[Issue]) -> list[str]:
    counters = ("records_valid", "records_rejected", "blocks_duplicate", "blocks_conflict", "comments_malformed",
                "comments_edited")

    links = [row["link"] for row in rows[ESCAPED_FILE]]

    return [f"{name}: {len(rows[name])} rows" for name in FILES] + [
        f"{counter}: {sum(row[counter] for row in rows[ISSUES_FILE])}" for counter in counters
    ] + [
        f"issues_skipped: {sum(issue.skipped for issue in issues)}",
        f"board_events_unknown_project: {sum(event.project is None for issue in issues for event in issue.board)}",
        *(f"escaped_{link}: {links.count(link)}" for link in ORIGIN_LINKS),
        f"escaped_labels_untrusted: {sum(_labelled_by_others(issue) for issue in issues)}",
    ]


def _labelled_by_others(issue: Issue) -> bool:
    """Whether the issue has the `escaped-defect` label, but not by a trusted login."""
    return has_label(issue.escaped + issue.escaped_untrusted) and not has_label(issue.escaped)


# A literal: `python -OO` strips docstrings.
DESCRIPTION = (
    "Extracts process-metrics v1 records into issues.csv, role_effort.csv, findings.csv, escaped_defects.csv and "
    "invocations.csv."
)


class _Parser(argparse.ArgumentParser):
    """Reports a usage error without the arguments, which may hold a path: argparse repeats them."""

    def error(self, message: str) -> NoReturn:
        words = set(re.findall(r"[\w-]+", message))
        named = [option for option in re.findall(r"--[a-z-]+", self.format_help()) if option in words]
        options = f" ({', '.join(dict.fromkeys(named))})" if named else ""
        self.print_usage(sys.stderr)
        self.exit(INPUT_ERROR, f"error: arguments: missing_or_invalid{options}\n")


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = _Parser(prog="pm_extract.py", description=DESCRIPTION)
    parser.add_argument("--export", type=Path, action="append", required=True, help="GitHub export (repeatable)")
    parser.add_argument("--config", type=Path, required=True, help="the owner's config")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--local-dir", type=Path, help="the PROCESS_METRICS_DIR of the local record files")
    parser.add_argument("--transcripts", type=Path, action="append", default=[],
                        help="a Claude Code project directory with subagent transcripts (repeatable)")
    parser.add_argument("--previous", type=Path, help="an earlier invocations.csv, for transcripts that are gone")
    parser.add_argument("--idle-cap-seconds", default=DEFAULT_IDLE_CAP_SECONDS,
                        help="longer intervals are idle time (default: %(default)s)")
    parser.add_argument("--price-table-version", help="a version of benchmark/prices.csv (default: the latest)")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        options = Options(args.transcripts, args.previous, args.idle_cap_seconds, args.price_table_version)
        lines = extract(args.export, args.config, args.out, args.local_dir, options)
    except InputError as error:
        print(f"error: {error}", file=sys.stderr)

        return INPUT_ERROR
    except Exception as error:
        # A traceback could show the content of a comment, so only the type is reported.
        print(f"error: internal: {type(error).__name__}", file=sys.stderr)

        return INTERNAL_ERROR

    print("\n".join(lines))

    return 0


if __name__ == "__main__":
    sys.exit(main())
