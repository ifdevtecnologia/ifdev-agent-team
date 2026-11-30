"""One invocation measured from local transcripts (issue #83) and its row in invocations.csv.

`invocation` is already the record type that a role's report emits, so the measured one is a run here.
"""

from __future__ import annotations

import csv
import re
from dataclasses import dataclass, replace
from pathlib import Path

from pm_files import InputError, read_text
from pm_inputs import ALIAS
from pm_records import TIMESTAMP, is_timestamp
from pm_shared import (
    MODEL_ID,
    ROLES,
    VERSION,
    Column,
    CsvFormatError,
    TokenCounts,
    format_value,
    parse_rows,
)

INVOCATIONS_FILE = "invocations.csv"
PREVIOUS = "previous"
ESTIMATION = "estimation"
EXECUTION = "execution"
LINKED = "linked"
NOT_LOADED = "issue_not_loaded"
NO_LINE = "no_line"
UNCONFIGURED = "unconfigured_repository"
AMBIGUOUS = "ambiguous_repository"
LINKS = (LINKED, NOT_LOADED, NO_LINE, UNCONFIGURED, AMBIGUOUS)
TOOL = "claude-code"
MOMENT = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}\.[0-9]{3}Z")
SECONDS_LENGTH = len("2026-01-05T10:00:00")
TOOLKIT_SHA = re.compile(r"[0-9a-f]{40}")


@dataclass(frozen=True)
class Run:
    """The fields are the columns of the same name; a run without an issue has no times either. <link> and
    <cycle> depend on the issues of the extraction."""

    link: str
    role: str
    active_min: float
    human_wait_min: float
    idle_min: float
    idle_cap_s: int
    tokens: TokenCounts
    cost_usd_eq: float | None
    price_table_version: str
    model_id: str | None
    models: int
    incomplete: bool
    repo_alias: str | None = None
    issue_number: int | None = None
    phase: str | None = None
    cycle: int | None = None
    started_at: str | None = None
    ended_at: str | None = None
    toolkit_sha: str | None = None

    @property
    def started_second(self) -> str | None:
        """The start as the records write times."""
        return None if self.started_at is None else second_of(self.started_at)


def second_of(moment: str) -> str:
    return f"{moment[:SECONDS_LENGTH]}Z"


def _numbers(kind: str, *names: str) -> tuple[Column, ...]:
    return tuple(Column(name, kind, nullable=False) for name in names)


COLUMNS = (
    Column("repo_alias", "id", pattern=ALIAS),
    Column("issue_number", "int"),
    Column("role", "vocab", vocab=ROLES, nullable=False),
    Column("phase", "vocab", vocab=(ESTIMATION, EXECUTION)),
    Column("cycle", "int"),
    Column("link", "vocab", vocab=LINKS, nullable=False),
    Column("started_at", "id", pattern=MOMENT),
    # Only the start tells rows apart, so only it needs the milliseconds.
    Column("ended_at", "id", pattern=TIMESTAMP),
    *_numbers("float", "active_min", "human_wait_min", "idle_min"),
    *_numbers("int", "idle_cap_s", "tokens_input", "tokens_output", "tokens_cache_creation", "tokens_cache_read",
              "tokens_total"),
    Column("cost_usd_eq", "float"),
    Column("price_table_version", "id", pattern=VERSION, nullable=False),
    Column("model_id", "id", pattern=MODEL_ID),
    Column("models", "int", nullable=False),
    Column("tool", "vocab", vocab=(TOOL,), nullable=False),
    Column("toolkit_sha", "id", pattern=TOOLKIT_SHA),
    Column("incomplete", "bool", nullable=False),
)
NAMES = tuple(column.name for column in COLUMNS)
FIELD_NAMES = tuple(name for name in NAMES if name in Run.__dataclass_fields__)
PARSERS = {"int": int, "float": float, "bool": lambda text: text == "true"}


def token_cells(tokens: TokenCounts) -> dict[str, object]:
    return {
        "tokens_input": tokens.input,
        "tokens_output": tokens.output,
        "tokens_cache_creation": tokens.cache_creation,
        "tokens_cache_read": tokens.cache_read,
        "tokens_total": tokens.input + tokens.output + tokens.cache_creation + tokens.cache_read,
    }


def run_row(run: Run) -> dict[str, object]:
    return {**{name: getattr(run, name) for name in FIELD_NAMES}, **token_cells(run.tokens), "tool": TOOL}


def sort_key(row: dict[str, object]) -> tuple:
    """Every column in order, an empty cell first."""
    return tuple((row[name] is not None, 0 if row[name] is None else row[name]) for name in NAMES)


# Rows of an earlier file


def _value(column: Column, text: str) -> object:
    """The value of a cell; raises ValueError unless writing it again gives the same text."""
    value = PARSERS.get(column.kind, str)(text) if text else None
    is_negative = column.kind in ("int", "float") and value is not None and value < 0

    if is_negative or format_value(column, value) != text:
        raise ValueError("not a value the extractor writes")

    return value


def _parse_run(cells: dict[str, str]) -> Run:
    row = {column.name: _value(column, cells[column.name]) for column in COLUMNS}
    tokens = TokenCounts(row["tokens_input"], row["tokens_output"], row["tokens_cache_creation"], row["tokens_cache_read"])
    run = Run(tokens=tokens, **{name: row[name] for name in FIELD_NAMES})

    if row["tokens_total"] != run_row(run)["tokens_total"]:
        raise ValueError("not the sum of the tokens")

    if not all(is_timestamp(second_of(moment)) for moment in (run.started_at, run.ended_at) if moment is not None):
        raise ValueError("not a time")

    if run.link in (LINKED, NOT_LOADED) and (run.repo_alias is None or not run.issue_number or run.phase is None):
        raise ValueError("a linked row without its issue")

    return run


def load_previous(path: Path) -> list[Run]:
    """The runs of an earlier invocations.csv that name an issue, to be linked and placed in a cycle again."""
    try:
        rows = parse_rows(read_text(path, PREVIOUS, "invalid_text"), NAMES)
    except (CsvFormatError, csv.Error):
        raise InputError(PREVIOUS, "invalid_header_or_row") from None

    runs = []

    for ordinal, (_, cells) in enumerate(rows, start=1):
        try:
            runs.append(_parse_run(cells))
        except (ValueError, OverflowError):
            raise InputError(f"{PREVIOUS}: row {ordinal}", "invalid_value") from None

    return [replace(run, link=LINKED, cycle=None) for run in runs if run.link in (LINKED, NOT_LOADED)]
