"""The report in one language: Markdown from the language-neutral document and one catalog of texts (issue #84)."""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence

from pm_cohort import NOT_APPLICABLE
from pm_document import (
    DECIMALS,
    MIN_INTERVAL,
    PERCENT,
    Block,
    Cell,
    Fraction,
    Heading,
    Line,
    Marks,
    Number,
    Raw,
    Spread,
    Table,
    Text,
    WithInterval,
)

Catalog = Mapping[str, str]


def format_number(value: float | None, kind: str) -> str:
    """Rounded half to even, for display only; a true zero is 0 and an unknown value n/a."""
    if value is None:
        return NOT_APPLICABLE

    if kind == PERCENT:
        return f"{value * 100:.{DECIMALS[kind]}f}%" if value else "0%"

    return f"{value:.{DECIMALS[kind]}f}" if value else "0"


def _spread(cell: Spread) -> str:
    if cell.low is None:
        return NOT_APPLICABLE

    return f"{format_number(cell.low, cell.kind)}–{format_number(cell.high, cell.kind)}"


def _interval(cell: WithInterval) -> str:
    estimate = cell.estimate
    value = format_number(estimate.value, cell.kind)

    if estimate.value is None or estimate.n < 2:
        return value

    if estimate.n < MIN_INTERVAL:
        return f"{value} [{NOT_APPLICABLE} (N < {MIN_INTERVAL})]"

    if estimate.low is None:
        return f"{value} [{NOT_APPLICABLE}]"

    return f"{value} [{format_number(estimate.low, cell.kind)}; {format_number(estimate.high, cell.kind)}]"


def _fraction(cell: Fraction) -> str:
    if cell.part is None:
        return NOT_APPLICABLE

    return f"{cell.part}/{cell.whole} ({format_number(cell.part / cell.whole, PERCENT)})"


def render_cell(cell: Cell, catalog: Catalog) -> str:
    if isinstance(cell, Raw):
        return cell.text

    if isinstance(cell, Text):
        return catalog[cell.key]

    if isinstance(cell, Marks):
        return "; ".join(catalog[key] for key in cell.keys)

    if isinstance(cell, Number):
        return format_number(cell.value, cell.kind)

    if isinstance(cell, Spread):
        return _spread(cell)

    return _interval(cell) if isinstance(cell, WithInterval) else _fraction(cell)


def _filled(key: str, params: Mapping[str, object], catalog: Catalog) -> str:
    values = {name: value if isinstance(value, str) else render_cell(value, catalog) for name, value in params.items()}

    return catalog[key].format(**values)


def _row(cells: Sequence[str]) -> str:
    return f"| {' | '.join(cells)} |"


def _table(table: Table, catalog: Catalog) -> str:
    """The caption always ends with the fixed label."""
    lines = [
        f"**{_filled(table.caption, table.params, catalog)}** ({catalog['label_descriptive']})",
        "",
        _row([catalog[column] for column in table.columns]),
        _row(["---"] * len(table.columns)),
        *(_row([render_cell(cell, catalog) for cell in row]) for row in table.rows),
    ]

    return "\n".join(lines)


def _heading(heading: Heading, catalog: Catalog) -> str:
    return f"{'#' * heading.level} {_filled(heading.key, heading.params, catalog)}"


def _line(line: Line, catalog: Catalog) -> str:
    return _filled(line.key, line.params, catalog)


RENDERERS: dict[type, Callable[..., str]] = {Heading: _heading, Line: _line, Table: _table}


def render(blocks: Sequence[Block], catalog: Catalog) -> str:
    return "\n\n".join(RENDERERS[type(block)](block, catalog) for block in blocks) + "\n"
