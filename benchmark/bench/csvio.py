"""CSV conventions of the measurement files (plan §4.7, "Common rules").

Shared measurement code (decision record 0007): standard library only. UTF-8, comma-separated, a
mandatory header row, booleans `true`/`false`, null as an empty field and numbers with a decimal
point. There is no free-text column: every text value is an ID matching a regular expression or a
value of a closed vocabulary. Every value is checked before anything is written, errors name the
row and the column but never repeat the rejected value, and files are replaced atomically.
"""

from __future__ import annotations

import csv
import datetime
import io
import math
import os
import re
import tempfile
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

KINDS = ("id", "vocab", "int", "float", "bool", "date")
ISO_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
# Enough for prices per million tokens and costs in USD; never in exponent notation.
FLOAT_DECIMALS = 6


class CsvValueError(ValueError):
    """A value that does not fit its column; the message names the row and column, not the value."""


class CsvFormatError(ValueError):
    """A file that does not follow the conventions: missing header or column, wrong field count."""

    def __init__(self, line: int, field: str, message: str) -> None:
        super().__init__(f"line {line}: {field}: {message}" if line > 0 else f"{field}: {message}")
        self.line = line
        self.field = field
        self.message = message


@dataclass(frozen=True)
class Column:
    name: str
    kind: str
    pattern: re.Pattern | None = None
    vocab: tuple[str, ...] = ()
    nullable: bool = True

    def __post_init__(self) -> None:
        if self.kind not in KINDS:
            raise ValueError(f"unknown column kind {self.kind!r}")

        if (self.kind == "id") != (self.pattern is not None) or (self.kind == "vocab") != bool(self.vocab):
            raise ValueError(f"column {self.name}: an id needs a pattern and a vocab needs values")


def is_iso_date(value: object) -> bool:
    if not isinstance(value, str) or not ISO_DATE.fullmatch(value):
        return False

    try:
        datetime.date.fromisoformat(value)
    except ValueError:
        return False

    return True


def _format_float(value: float) -> str:
    text = f"{value:.{FLOAT_DECIMALS}f}".rstrip("0").rstrip(".")

    return "0" if text in ("", "-0") else text


def _invalid(column: Column) -> str:
    if column.kind in ("id", "vocab"):
        return "text outside its pattern or vocabulary"

    return f"not a valid {column.kind}"


def format_value(column: Column, value: object) -> str:
    """The CSV text of <value> in <column>; raises CsvValueError when it does not fit."""
    if value is None:
        if not column.nullable:
            raise CsvValueError("must not be empty")

        return ""

    kind = column.kind
    ok = (
        (kind == "bool" and isinstance(value, bool))
        or (kind == "int" and isinstance(value, int) and not isinstance(value, bool))
        or (kind == "float" and isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value))
        or (kind == "date" and is_iso_date(value))
        or (kind == "vocab" and isinstance(value, str) and value in column.vocab)
        or (kind == "id" and isinstance(value, str) and column.pattern is not None and bool(column.pattern.fullmatch(value)))
    )

    if not ok:
        raise CsvValueError(_invalid(column))

    if kind == "bool":
        return "true" if value else "false"

    if kind == "float":
        return _format_float(float(value))

    return str(value)


def render_csv(columns: Sequence[Column], rows: Sequence[Mapping[str, object]]) -> str:
    """The whole file as text, after checking every value of every row (row 1 is the first data row)."""
    out = io.StringIO()
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow([column.name for column in columns])

    for number, row in enumerate(rows, start=1):
        unknown = sorted(set(row) - {column.name for column in columns})

        if unknown:
            raise CsvValueError(f"row {number}: unknown column {unknown[0]}")

        fields = []

        for column in columns:
            try:
                fields.append(format_value(column, row.get(column.name)))
            except CsvValueError as error:
                raise CsvValueError(f"row {number}: column {column.name}: {error}") from None

        writer.writerow(fields)

    return out.getvalue()


def write_atomic(path: Path, text: str) -> None:
    """Writes <text> to a temporary file next to <path>, then renames it over <path>."""
    handle, temporary = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)

    try:
        with os.fdopen(handle, "w", encoding="utf-8", newline="") as stream:
            stream.write(text)

        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def read_rows(path: Path, header: Sequence[str]) -> list[tuple[int, dict[str, str]]]:
    """(line number, row) pairs of a CSV file whose header is exactly <header>."""
    try:
        text = path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError) as error:
        raise CsvFormatError(0, "file", f"cannot read: {type(error).__name__}") from None

    return parse_rows(text, header)


def parse_rows(text: str, header: Sequence[str]) -> list[tuple[int, dict[str, str]]]:
    """(line number, row) pairs of CSV text whose header is exactly <header>."""
    reader = csv.reader(io.StringIO(text, newline=""))
    found = next(reader, None)

    if not found:
        raise CsvFormatError(1, "header", "the file is empty or has no header row")

    missing = [name for name in header if name not in found]

    if missing:
        raise CsvFormatError(1, missing[0], "missing column")

    if list(found) != list(header):
        raise CsvFormatError(1, "header", "unexpected column or order; expected " + ",".join(header))

    rows = []

    while True:
        # The line where the record starts (a quoted field may span several lines).
        line = reader.line_num + 1
        fields = next(reader, None)

        if fields is None:
            break

        if not fields:
            continue

        if len(fields) != len(header):
            raise CsvFormatError(line, "row", f"expected {len(header)} fields, found {len(fields)}")

        rows.append((line, dict(zip(header, fields))))

    return rows
