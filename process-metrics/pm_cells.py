"""Strict reading of the CSV files that the extractor wrote: a cell is accepted only when writing its value again
gives the same text."""

from __future__ import annotations

import csv
from collections.abc import Callable, Sequence
from pathlib import Path
from typing import TypeVar

from pm_files import InputError, read_text
from pm_shared import Column, CsvFormatError, format_value, parse_rows

INVALID_VALUE = "invalid_value"
PARSERS = {"int": int, "float": float, "bool": lambda text: text == "true"}

Parsed = TypeVar("Parsed")


def parse_value(column: Column, text: str) -> object:
    """The value of a cell; raises ValueError unless writing it again gives the same text."""
    value = PARSERS.get(column.kind, str)(text) if text else None
    is_negative = column.kind in ("int", "float") and value is not None and value < 0

    if is_negative or format_value(column, value) != text:
        raise ValueError("not a value the extractor writes")

    return value


def row_place(place: str, ordinal: int) -> str:
    return f"{place}: row {ordinal}"


def read_table(
    path: Path, place: str, names: Sequence[str], parse: Callable[[dict[str, str]], Parsed]
) -> list[Parsed]:
    """The parsed rows of a file whose header is exactly <names>; <parse> raises ValueError for a row it refuses."""
    try:
        rows = parse_rows(read_text(path, place, "invalid_text"), names)
    except (CsvFormatError, csv.Error):
        raise InputError(place, "invalid_header_or_row") from None

    found = []

    for ordinal, (_, cells) in enumerate(rows, start=1):
        try:
            found.append(parse(cells))
        except (ValueError, OverflowError):
            raise InputError(row_place(place, ordinal), INVALID_VALUE) from None

    return found
