"""Synthetic CSV files of one extraction for the tests of the monthly report (issue #84), and the report run on them.
Everything is generated in temporary directories."""

from __future__ import annotations

import contextlib
import io
import re
import shutil
import sys
import tempfile
import unittest
from collections import Counter
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXTRACTOR_DIR = REPO_ROOT / "process-metrics"
sys.path.insert(0, str(EXTRACTOR_DIR))

import pm_cohort  # noqa: E402
import pm_dataset  # noqa: E402
import pm_document  # noqa: E402
import pm_report  # noqa: E402
import pm_tables  # noqa: E402
from pm_runs import COLUMNS, INVOCATIONS_FILE  # noqa: E402
from pm_shared import render_csv  # noqa: E402

MONTH = "2026-11"
AS_OF = "2026-12-31"
MODEL = "claude-opus-5-5"
OTHER_MODEL = "claude-sonnet-5-5"
PRICES = "2026-11-29"
SERIES = pm_cohort.Series(MODEL, "claude-code", "unknown", PRICES, "300")
QUALITY_SERIES = SERIES.without_prices
FILES = {
    pm_tables.ISSUES_FILE: pm_tables.ISSUE_COLUMNS,
    pm_tables.ROLE_EFFORT_FILE: pm_tables.ROLE_COLUMNS,
    pm_tables.FINDINGS_FILE: pm_tables.FINDING_COLUMNS,
    pm_tables.ESCAPED_FILE: pm_tables.ESCAPED_COLUMNS,
    INVOCATIONS_FILE: COLUMNS,
}
LANGUAGES = ("en", "pt-BR")


def key(number: int, alias: str = "p1") -> dict:
    return {"repo_alias": alias, "issue_number": number}


def issue(number: int, alias: str = "p1", homologated: str | None = "2026-11-10T14:00:00Z", **cells: object) -> dict:
    """A planned and eligible issue with one cycle block, delivered in the month."""
    source = None if homologated is None else "board"

    return {
        **key(number, alias), "repo_kind": "own", "source": "comment", "planning_status": "planned",
        "requested_by": "po", "planning_created_at": "2026-11-10T09:00:00Z", "first_doing_at": "2026-11-10T10:00:00Z",
        "first_doing_source": "board", "estimate_before_doing": True, "scope_change": False, "eff_eligible": True,
        "first_to_homologation_at": homologated, "first_to_homologation_source": source,
        "last_to_homologation_at": homologated, "last_to_homologation_source": source, "escaped_tracked":
        None if homologated is None else True, "cycles": 1, "findings": 0, "defects": 0, "improvements": 0,
        "test_bugs": 0, "recurrences": 0, "unresolved_findings": 0, "invocations": 0, "records_valid": 0,
        "records_rejected": 0, "blocks_duplicate": 0, "blocks_conflict": 0, "comments_malformed": 0,
        "comments_edited": 0, **cells,
    }


def effort(number: int, role: str, cycle: int | None = 1, alias: str = "p1", minutes: float = 0, usd: float | None = 0,
           tokens: tuple = (0, 0, 0, 0), records: int = 1, runs: int | None = 1, **cells: object) -> dict:
    """An execution row measured from transcripts; <tokens> are input, output, cache creation and cache read."""
    measured = {"source": "none"}

    if runs:
        names = ("tokens_input", "tokens_output", "tokens_cache_creation", "tokens_cache_read")
        measured = {"source": "transcript", "active_min": minutes, "cost_usd_eq": usd, **dict(zip(names, tokens)),
                    "tokens_total": sum(tokens)}

    return {**key(number, alias), "role": role, "cycle": cycle, "phase": "execution", "planned": "planned",
            "invocations": records, "invocations_by_main": 0, "invocations_transcript": runs, **measured, **cells}


def estimate(minutes: float, usd: float, tokens: int, *ratios: float | None) -> dict:
    """The estimate cells, and the efficiencies in time, cost and tokens."""
    names = ("eff_time", "eff_cost", "eff_tokens")

    return {"estimate_min": minutes, "estimate_usd_eq": usd, "estimate_tokens": tokens, **dict(zip(names, ratios))}


def not_run(number: int, role: str, minutes: float = 10, usd: float = 0.2, tokens: int = 20000) -> dict:
    return effort(number, role, None, records=0, runs=0, planned="planned_not_run", **estimate(minutes, usd, tokens))


def estimation(number: int, role: str, minutes: float, usd: float | None = 0, runs: int = 1) -> dict:
    return effort(number, role, None, minutes=minutes, usd=usd, records=0, runs=runs, phase="estimation", planned=None)


def finding(number: int, ordinal: int, role: str = "reviewer", kind: str = "defect", **cells: object) -> dict:
    return {**key(number), "cycle": 1, "finding_id": f"F{ordinal}", "role": role, "kind": kind, "severity": "low",
            "test_bug": False, **cells}


def bug(number: int, ordinal: int, name: str = "main", cause: str | None = None, **cells: object) -> dict:
    return finding(number, ordinal, "qa", test_bug=True, recurrence=False, root_cause_key=cause or f"RC{ordinal}",
                   **{"class": name, **cells})


def escaped(number: int, origin: int | None, opened: str, link: str = "linked") -> dict:
    return {**key(number), "origin_issue_number": origin, "opened_at": opened, "link": link}


def invocation(number: int | None, role: str = "dev", start: str = "2026-11-10T10:00:00.000Z",
               end: str | None = "2026-11-10T11:00:00Z", **cells: object) -> dict:
    """A linked execution; without <number>, an unlinked one."""
    linked = {**key(number), "phase": "execution", "cycle": 1, "link": "linked", "started_at": start, "ended_at": end}

    return {
        **(linked if number else {"link": "no_line"}), "role": role, "active_min": 0, "human_wait_min": 0,
        "idle_min": 0, "idle_cap_s": 300, "tokens_input": 0, "tokens_output": 0, "tokens_cache_creation": 0,
        "tokens_cache_read": 0, "tokens_total": 0, "cost_usd_eq": 0, "price_table_version": PRICES,
        "model_id": MODEL, "models": 1, "tool": "claude-code", "incomplete": False, **cells,
    }


def missing_runs(roles: list[dict], runs: list[dict]) -> list[dict]:
    """The linked rows of invocations.csv that the rows of role_effort.csv count and <runs> do not have, like the
    first run of their issue."""
    found: Counter = Counter(tuple(run.get(name) for name in pm_dataset.ROLE_KEY) for run in runs)
    added = []

    for row in roles:
        mine = tuple(row[name] for name in pm_dataset.ROLE_KEY)
        template = next((run for run in runs if tuple(run.get(name) for name in pm_dataset.KEY) == mine[:2]),
                        invocation(row["issue_number"]))
        run = {**template, "incomplete": False, "human_wait_min": 0, **dict(zip(pm_dataset.ROLE_KEY, mine))}
        added += [run] * ((row["invocations_transcript"] or 0) - found[mine])

    return added


class Extraction:
    """The rows of the five files. The finding counts of the issues follow from the findings, and the runs that the
    roles count and are not given are added."""

    def __init__(self, issues=(), roles=(), findings=(), defects=(), runs=(), fills_runs: bool = True) -> None:
        self.rows = {name: [dict(row) for row in rows]
                     for name, rows in zip(FILES, (issues, roles, findings, defects, runs))}
        self.fills_runs = fills_runs

        for row in self.rows[pm_tables.ISSUES_FILE]:
            mine = [found for found in findings if pm_dataset.key_of(found) == pm_dataset.key_of(row)]

            if mine and row["cycles"] is not None:
                row["findings"] = len(mine)
                row["test_bugs"] = len({found["root_cause_key"] for found in mine if found["test_bug"]})

    def write(self, directory: Path) -> None:
        runs = self.rows[INVOCATIONS_FILE]

        if self.fills_runs:
            runs += missing_runs(self.rows[pm_tables.ROLE_EFFORT_FILE], runs)

        for name, columns in FILES.items():
            (directory / name).write_text(render_csv(columns, self.rows[name]), encoding="utf-8")


class ReportTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="process-metrics-report-test-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.csv = self.tmp / "csv"
        self.csv.mkdir()
        self.out = self.tmp / "out"
        self.out.mkdir()
        self.stdout = self.stderr = ""

    def argv(self, month: str = MONTH, as_of: str = AS_OF) -> list[object]:
        return ["--input", self.csv, "--out", self.out, "--month", month, "--as-of", as_of]

    def run_main(self, *argv: object) -> int:
        out, err = io.StringIO(), io.StringIO()

        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = pm_report.main([str(arg) for arg in argv])

        self.stdout, self.stderr = out.getvalue(), err.getvalue()

        return status

    def report(self, extraction: Extraction, *extra: object, month: str = MONTH, as_of: str = AS_OF) -> dict[str, str]:
        """{language: text} of a run that must work."""
        extraction.write(self.csv)
        self.assertEqual(self.run_main(*self.argv(month, as_of), *extra), 0, self.stderr)

        return {language: (self.out / f"report-{month}.{language}.md").read_text(encoding="utf-8")
                for language in LANGUAGES}

    def dataset(self, extraction: Extraction) -> pm_dataset.Dataset:
        extraction.write(self.csv)

        return pm_dataset.load_dataset(self.csv)

    def build(self, extraction: Extraction, month: str = MONTH, as_of: str = AS_OF, seed: int = 84) -> Document:
        return Document(pm_report.build_document(self.dataset(extraction), month, as_of, seed))

    def assert_refused(self, message: str, *argv: object) -> None:
        self.assertEqual(self.run_main(*(argv or self.argv())), 2, self.stdout)
        self.assertIn(message, self.stderr)
        self.assertEqual(self.stdout, "")
        self.assertEqual(list(self.out.iterdir()), [])


class Document:
    """Look-ups in the language-neutral report, with the values before formatting."""

    def __init__(self, blocks: list) -> None:
        self.blocks = blocks

    def tables(self, caption: str) -> list:
        return [block for block in self.blocks if isinstance(block, pm_document.Table) and block.caption == caption]

    def rows(self, caption: str) -> list[dict[str, object]]:
        """The cells of each row of the first table with the caption, by column."""
        table = self.tables(caption)[0]

        return [dict(zip(table.columns, row)) for row in table.rows]

    def row(self, caption: str, **where: str) -> dict[str, object]:
        """The only row whose text cells (without `col_`) are <where>."""
        found = [row for row in self.rows(caption) if all(text(row[f"col_{name}"]) == want for name, want in where.items())]

        if len(found) != 1:
            raise AssertionError(f"{len(found)} rows")

        return found[0]

    def counts(self, caption: str) -> dict[str, int]:
        return {row["col_counter"].text.strip("`"): row["col_count"].value for row in self.rows(caption)}

    def lines(self) -> dict[str, object]:
        return {block.key: block.params for block in self.blocks if isinstance(block, pm_document.Line)}


def text(cell: object) -> str:
    return cell.text if isinstance(cell, pm_document.Raw) else cell.key


def value(cell: object) -> float | None:
    """The number of a cell, before formatting."""
    return cell.estimate.value if isinstance(cell, pm_document.WithInterval) else cell.value


def mark_keys(row: dict[str, object]) -> tuple[str, ...]:
    return row["col_mark"].keys


def markdown_tables(report: str) -> list[list[list[str]]]:
    """The cells of every table of a rendered report."""
    tables: list[list[list[str]]] = []
    was_table = False

    for line in report.splitlines():
        is_table = line.startswith("| ")

        if is_table and not was_table:
            tables.append([])

        if is_table:
            tables[-1].append(line[2:-2].split(" | "))

        was_table = is_table

    return tables


def numbers(line: str) -> list[str]:
    return re.findall(r"\d+(?:[.-]\d+)*", line)
