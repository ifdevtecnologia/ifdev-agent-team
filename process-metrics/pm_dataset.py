"""The five CSV files of one extraction, as the report reads them (issue #84): exactly what the extractor writes
now, checked cell by cell and against each other. Errors name a file, a row ordinal and a category, never a value."""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pm_cells import parse_value, read_table, row_place
from pm_files import InputError
from pm_records import TIMESTAMP, is_timestamp
from pm_runs import EXECUTION, INVOCATIONS_FILE, LINKED, NAMES, parse_run, run_row
from pm_shared import OTHER, Column, PriceTableError, load_prices
from pm_tables import (
    DECLARED,
    ESCAPED_COLUMNS,
    ESCAPED_FILE,
    ESTIMATE_FIELDS,
    FINDING_COLUMNS,
    FINDINGS_FILE,
    ISSUE_COLUMNS,
    ISSUES_FILE,
    NONE,
    ROLE_COLUMNS,
    ROLE_EFFORT_FILE,
    TRANSCRIPT,
)

INPUT = "input"
MISSING_VALUE = "missing_value"
MISSING_ISSUE = "missing_issue"
RUNS_MISMATCH = "runs_mismatch"
KEY = ("repo_alias", "issue_number")
ROLE_KEY = (*KEY, "role", "cycle", "phase")
TOKEN_TYPES = ("tokens_input", "tokens_output", "tokens_cache_creation", "tokens_cache_read")
# Columns the extractor fills together, or not at all.
QUALITY_CELLS = ("cycles", "findings", "defects", "improvements", "test_bugs", "recurrences", "unresolved_findings",
                 "invocations")
SOURCE_CELLS = {TRANSCRIPT: ("active_min", *TOKEN_TYPES, "tokens_total"), DECLARED: ("active_min",), NONE: ()}
TEST_BUG_CELLS = ("class", "root_cause_key")
# Columns the extractor always fills, although their definition allows an empty cell.
ISSUE_CELLS = ("eff_eligible", "records_valid", "records_rejected", "blocks_duplicate", "blocks_conflict",
               "comments_malformed", "comments_edited")
ROLE_CELLS = ("invocations", "invocations_by_main")

Row = Mapping[str, object]
Key = tuple[str, int]


@dataclass(frozen=True)
class IssueData:
    """One row of issues.csv and the rows of the other files that belong to it."""

    row: Row
    roles: tuple[Row, ...]
    findings: tuple[Row, ...]
    runs: tuple[Row, ...]

    @property
    def key(self) -> Key:
        return key_of(self.row)

    def role_rows(self, phase: str = EXECUTION) -> list[Row]:
        return [row for row in self.roles if row["phase"] == phase]

    def linked_runs(self, phase: str = EXECUTION) -> list[Row]:
        return [row for row in self.runs if row["phase"] == phase]


@dataclass(frozen=True)
class Dataset:
    """The issues are sorted by key."""

    issues: tuple[IssueData, ...]
    escaped: tuple[Row, ...]
    links: Counter


def key_of(row: Row) -> Key:
    return row["repo_alias"], row["issue_number"]


def role_key(row: Row) -> tuple:
    return tuple(row[column] for column in ROLE_KEY)


def total(rows: Sequence[Row], column: str) -> int:
    """The sum of a column that is never unknown; an empty cell of checks, for example, has no record behind it."""
    return sum(row[column] or 0 for row in rows)


def _parser(columns: Sequence[Column]) -> Callable[[dict[str, str]], Row]:
    moments = [column.name for column in columns if column.pattern is TIMESTAMP]

    def parse(cells: dict[str, str]) -> Row:
        row = {column.name: parse_value(column, cells[column.name]) for column in columns}

        if not all(row[name] is None or is_timestamp(row[name]) for name in moments):
            raise ValueError("not a time")

        return row

    return parse


def _check_each(name: str, rows: Sequence[Row], category: str, is_valid: Callable[[Row], bool]) -> None:
    for ordinal, row in enumerate(rows, start=1):
        if not is_valid(row):
            raise InputError(row_place(name, ordinal), category)


def _check_unique(name: str, rows: Sequence[Row], columns: Sequence[str]) -> None:
    seen: set[tuple] = set()

    def is_new(row: Row) -> bool:
        key = tuple(row[column] for column in columns)
        is_first = key not in seen
        seen.add(key)

        return is_first

    _check_each(name, rows, "duplicate_key", is_new)


def _filled(row: Row, columns: Sequence[str]) -> bool:
    return all(row[column] is not None for column in columns)


def _all_or_none(row: Row, columns: Sequence[str]) -> bool:
    return len({row[column] is None for column in columns}) == 1


def _is_issue_complete(row: Row) -> bool:
    has_source = (row["first_to_homologation_at"] is None) == (row["first_to_homologation_source"] is None)

    return _filled(row, ISSUE_CELLS) and _all_or_none(row, QUALITY_CELLS) and has_source


def _is_role_complete(row: Row) -> bool:
    measured = SOURCE_CELLS[row["source"]]

    return _filled(row, (*ROLE_CELLS, *measured)) and _all_or_none(row, ESTIMATE_FIELDS)


def _is_finding_complete(row: Row) -> bool:
    return not row["test_bug"] or _filled(row, TEST_BUG_CELLS)


def _check_rows(tables: Mapping[str, Sequence[Row]]) -> None:
    _check_unique(ISSUES_FILE, tables[ISSUES_FILE], KEY)
    _check_unique(ROLE_EFFORT_FILE, tables[ROLE_EFFORT_FILE], ROLE_KEY)
    _check_unique(FINDINGS_FILE, tables[FINDINGS_FILE], (*KEY, "finding_id"))
    _check_unique(ESCAPED_FILE, tables[ESCAPED_FILE], KEY)
    _check_each(ISSUES_FILE, tables[ISSUES_FILE], MISSING_VALUE, _is_issue_complete)
    _check_each(ROLE_EFFORT_FILE, tables[ROLE_EFFORT_FILE], MISSING_VALUE, _is_role_complete)
    _check_each(FINDINGS_FILE, tables[FINDINGS_FILE], MISSING_VALUE, _is_finding_complete)


def _check_issues(tables: Mapping[str, Sequence[Row]]) -> None:
    known = {key_of(row) for row in tables[ISSUES_FILE]}

    for name in (ROLE_EFFORT_FILE, FINDINGS_FILE, ESCAPED_FILE):
        _check_each(name, tables[name], MISSING_ISSUE, lambda row: key_of(row) in known)

    _check_each(INVOCATIONS_FILE, tables[INVOCATIONS_FILE], MISSING_ISSUE,
                lambda row: row["link"] != LINKED or key_of(row) in known)
    _check_each(ESCAPED_FILE, tables[ESCAPED_FILE], "link_mismatch",
                lambda row: (row["link"] == LINKED) == (row["origin_issue_number"] is not None))
    _check_each(ESCAPED_FILE, tables[ESCAPED_FILE], MISSING_ISSUE,
                lambda row: row["link"] != LINKED or (row["repo_alias"], row["origin_issue_number"]) in known)


def _check_runs(roles: Sequence[Row], runs: Sequence[Row]) -> None:
    """The extractor counts in each row of role_effort.csv the linked runs it writes, those kept from an earlier file
    and those without a cycle included, so files of two extractions do not match."""
    linked = Counter(role_key(row) for row in runs if row["link"] == LINKED)
    known = {role_key(row) for row in roles}
    _check_each(ROLE_EFFORT_FILE, roles, RUNS_MISMATCH,
                lambda row: linked[role_key(row)] == (row["invocations_transcript"] or 0))
    _check_each(INVOCATIONS_FILE, runs, RUNS_MISMATCH, lambda row: row["link"] != LINKED or role_key(row) in known)


def _check_findings(issues: Sequence[Row], findings: Mapping[Key, list[Row]]) -> None:
    def is_counted(row: Row) -> bool:
        mine = findings.get(key_of(row), [])
        keys = {finding["root_cause_key"] for finding in mine if finding["test_bug"]}

        return not mine if row["findings"] is None else (row["findings"], row["test_bugs"]) == (len(mine), len(keys))

    _check_each(ISSUES_FILE, issues, "findings_mismatch", is_counted)


def _check_prices(runs: Sequence[Row]) -> None:
    try:
        prices = load_prices()
    except PriceTableError:
        raise InputError("price-table", "invalid") from None

    models = {None, OTHER, *(price.model_id for price in prices)}
    versions = {price.version for price in prices}
    _check_each(INVOCATIONS_FILE, runs, "unknown_model", lambda row: row["model_id"] in models)
    _check_each(INVOCATIONS_FILE, runs, "unknown_price_table_version", lambda row: row["price_table_version"] in versions)


def _by_issue(rows: Sequence[Row]) -> dict[Key, list[Row]]:
    found: dict[Key, list[Row]] = {}

    for row in rows:
        found.setdefault(key_of(row), []).append(row)

    return found


def load_dataset(directory: Path) -> Dataset:
    tables: dict[str, list[Row]] = {}

    for name, columns in ((ISSUES_FILE, ISSUE_COLUMNS), (ROLE_EFFORT_FILE, ROLE_COLUMNS),
                          (FINDINGS_FILE, FINDING_COLUMNS), (ESCAPED_FILE, ESCAPED_COLUMNS)):
        names = [column.name for column in columns]
        tables[name] = read_table(directory / name, name, names, _parser(columns))

    tables[INVOCATIONS_FILE] = read_table(
        directory / INVOCATIONS_FILE, INVOCATIONS_FILE, NAMES, lambda cells: run_row(parse_run(cells)))
    _check_rows(tables)
    _check_issues(tables)
    _check_runs(tables[ROLE_EFFORT_FILE], tables[INVOCATIONS_FILE])
    _check_prices(tables[INVOCATIONS_FILE])
    findings = _by_issue(tables[FINDINGS_FILE])
    _check_findings(tables[ISSUES_FILE], findings)
    roles = _by_issue(tables[ROLE_EFFORT_FILE])
    runs = _by_issue([row for row in tables[INVOCATIONS_FILE] if row["link"] == LINKED])
    issues = [
        IssueData(row, *(tuple(rows.get(key_of(row), ())) for rows in (roles, findings, runs)))
        for row in sorted(tables[ISSUES_FILE], key=key_of)
    ]

    return Dataset(tuple(issues), tuple(tables[ESCAPED_FILE]), Counter(row["link"] for row in tables[INVOCATIONS_FILE]))


def check_as_of(dataset: Dataset, as_of: str) -> None:
    """The report cannot describe a day before the data it reads."""
    names = ("first_to_homologation_at", "last_to_homologation_at", "closed_at")
    moments = [issue.row[name] for issue in dataset.issues for name in names]
    moments += [row["opened_at"] for row in dataset.escaped]

    # ISO times compare as text; a time starts with its UTC day.
    if any(moment is not None and moment[:len(as_of)] > as_of for moment in moments):
        raise InputError("as-of", "as_of_before_data")
