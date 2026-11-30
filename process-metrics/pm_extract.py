#!/usr/bin/env python3
"""Extracts `process-metrics v1` records into issues.csv, role_effort.csv and findings.csv.

    python3 process-metrics/pm_extract.py --export F [--export F ...] --config C --out DIR [--local-dir D]

Reads only the given files and never uses the network. Every input must be outside any Git
repository and not a link. All inputs are checked and the three files rendered before anything is
written; the same inputs give byte-identical files. The output and the errors hold only counts,
file roles, ordinals and categories, never content. See docs/process-metrics.md.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from pm_files import InputError, check_directory, check_output_directory
from pm_inputs import LOCAL_DIR, Issue, load_config, load_export, load_local, merge_issues
from pm_shared import CsvValueError, render_csv, write_atomic
from pm_tables import FINDINGS_FILE, ISSUES_FILE, ROLE_EFFORT_FILE, build_tables

OUT = "out"
FILES = (ISSUES_FILE, ROLE_EFFORT_FILE, FINDINGS_FILE)
INPUT_ERROR = 2
INTERNAL_ERROR = 3


def extract(exports: list[Path], config_path: Path, out: Path, local_dir: Path | None) -> list[str]:
    """Writes the three files and returns the summary lines."""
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
    tables = build_tables(issues)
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

    return _summary({name: rows for name, (_, rows) in tables.items()}, issues) + [
        f"local_repositories_without_export: {len(without_export)}"
    ]


def _summary(rows: dict[str, list], issues: list[Issue]) -> list[str]:
    counters = ("records_valid", "records_rejected", "blocks_duplicate", "blocks_conflict", "comments_malformed",
                "comments_edited")

    return [f"{name}: {len(rows[name])} rows" for name in FILES] + [
        f"{counter}: {sum(row[counter] for row in rows[ISSUES_FILE])}" for counter in counters
    ] + [
        f"issues_skipped: {sum(issue.skipped for issue in issues)}",
        f"board_events_unknown_project: {sum(event.project is None for issue in issues for event in issue.board)}",
    ]


# A literal: `python -OO` strips docstrings.
DESCRIPTION = "Extracts process-metrics v1 records into issues.csv, role_effort.csv and findings.csv."


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="pm_extract.py", description=DESCRIPTION)
    parser.add_argument("--export", type=Path, action="append", required=True, help="GitHub export (repeatable)")
    parser.add_argument("--config", type=Path, required=True, help="the owner's config")
    parser.add_argument("--out", type=Path, required=True, help="output directory")
    parser.add_argument("--local-dir", type=Path, help="the PROCESS_METRICS_DIR of the local record files")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    try:
        lines = extract(args.export, args.config, args.out, args.local_dir)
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
