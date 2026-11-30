"""The versioned price table, `benchmark/prices.csv` (plan §4.7, "Price table and reconciliation").

Shared measurement code (decision record 0007): standard library and the other shared modules only.
One row per (`price_table_version`, `model_id`) with USD prices per million tokens. Prices come from
the owner (`source` = `owner`) or from a cited public page (`source` = its https URL) and are never
invented; a change of prices adds a new version instead of editing an old one.
"""

from __future__ import annotations

import math
import re
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path

from bench.csvio import CsvFormatError, is_iso_date, read_rows
from bench.transcripts import MessageUsage, TokenCounts

DEFAULT_PRICES = Path(__file__).resolve().parent.parent / "prices.csv"
HEADER = (
    "price_table_version",
    "model_id",
    "effective_date",
    "input_usd_per_mtok",
    "output_usd_per_mtok",
    "cache_creation_usd_per_mtok",
    "cache_read_usd_per_mtok",
    "source",
)
PRICE_FIELDS = HEADER[3:7]
VERSION = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
MODEL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:-]{0,127}$")
SOURCE = re.compile(r"^(?:owner|https://[^\s,\"']+)$")
PER_TOKENS = 1_000_000
# Upper bound of a price per million tokens: with token counts bounded by transcripts.MAX_TOKENS, every
# cost stays a finite float, so message_cost cannot overflow.
MAX_PRICE_USD_PER_MTOK = 1_000_000


class PriceTableError(CsvFormatError):
    """An invalid price table or version; the message names the line and the field."""


@dataclass(frozen=True)
class PriceRow:
    version: str
    model_id: str
    effective_date: str
    input: float
    output: float
    cache_creation: float
    cache_read: float
    source: str


def _price(text: str, line: int, name: str) -> float:
    try:
        value = float(text)
    except ValueError:
        raise PriceTableError(line, name, "not a number") from None

    if not math.isfinite(value) or not 0 <= value <= MAX_PRICE_USD_PER_MTOK:
        raise PriceTableError(line, name, f"must be a number from 0 to {MAX_PRICE_USD_PER_MTOK}")

    return value


def _row(line: int, fields: dict[str, str]) -> PriceRow:
    for name, pattern in (("price_table_version", VERSION), ("model_id", MODEL_ID), ("source", SOURCE)):
        if not pattern.fullmatch(fields[name]):
            raise PriceTableError(line, name, "empty or invalid value")

    if not is_iso_date(fields["effective_date"]):
        raise PriceTableError(line, "effective_date", "must be an ISO date (YYYY-MM-DD)")

    prices = [_price(fields[name], line, name) for name in PRICE_FIELDS]

    return PriceRow(fields["price_table_version"], fields["model_id"], fields["effective_date"], *prices, fields["source"])


def load_prices(path: Path = DEFAULT_PRICES) -> list[PriceRow]:
    """Every row of the table, checked; raises PriceTableError at the first problem."""
    try:
        lines = read_rows(path, HEADER)
    except CsvFormatError as error:
        raise PriceTableError(error.line, error.field, error.message) from None

    rows, seen = [], set()

    for line, fields in lines:
        row = _row(line, fields)
        key = (row.version, row.model_id)

        if key in seen:
            raise PriceTableError(line, "model_id", f"duplicate pair ({row.version}, {row.model_id})")

        seen.add(key)
        rows.append(row)

    return rows


def resolve_version(rows: Sequence[PriceRow], requested: str | None = None) -> str:
    """<requested> when the table has it; otherwise the version with the latest effective date."""
    versions: dict[str, str] = {}

    for row in rows:
        versions[row.version] = max(versions.get(row.version, row.effective_date), row.effective_date)

    if requested is not None:
        if requested not in versions:
            raise PriceTableError(0, "price_table_version", f"unknown version {requested!r}")

        return requested

    if not versions:
        raise PriceTableError(0, "price_table_version", "the price table has no rows")

    latest = max(versions.values())
    candidates = sorted(version for version, date in versions.items() if date == latest)

    if len(candidates) > 1:
        raise PriceTableError(0, "price_table_version", f"versions {', '.join(candidates)} share the latest date; choose one")

    return candidates[0]


def prices_for(rows: Iterable[PriceRow], version: str) -> dict[str, PriceRow]:
    """model_id → row, for one version."""
    return {row.model_id: row for row in rows if row.version == version}


def message_cost(tokens: TokenCounts, row: PriceRow) -> float:
    return (
        tokens.input * row.input
        + tokens.output * row.output
        + tokens.cache_creation * row.cache_creation
        + tokens.cache_read * row.cache_read
    ) / PER_TOKENS


def cost_of(messages: Iterable[MessageUsage], table: dict[str, PriceRow]) -> float | None:
    """Sum of each message's tokens × its model's prices, or None when any message with tokens has
    a model without price in <table> (nothing is invented). Messages without any token cost nothing
    whatever their model (for example Claude Code's `<synthetic>` messages)."""
    total = 0.0

    for message in messages:
        if message.tokens == TokenCounts():
            continue

        row = table.get(message.model) if message.model else None

        if row is None:
            return None

        total += message_cost(message.tokens, row)

    return total
