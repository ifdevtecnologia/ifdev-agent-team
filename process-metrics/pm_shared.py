"""The shared measurement code of decision record 0007, imported from benchmark/.

`process-metrics` is not a valid package name, so this directory is flat: its modules are named
`pm_*`, and this one is the only place that adds benchmark/ to the import path.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "benchmark"))

from bench.csvio import (  # noqa: E402
    FLOAT_DECIMALS,
    Column,
    CsvFormatError,
    CsvValueError,
    format_value,
    is_iso_date,
    parse_rows,
    render_csv,
    write_atomic,
)
from bench.prices import (  # noqa: E402
    MODEL_ID,
    VERSION,
    PriceRow,
    PriceTableError,
    cost_of,
    load_prices,
    prices_for,
    resolve_version,
)
from bench.stats import (  # noqa: E402
    RESAMPLES,
    Interval,
    bootstrap_interval,
    count_within,
    geometric_mean,
    median,
    quantile,
    ratio_of_sums,
)
from bench.taxonomy import MAIN, OTHER, ROLES  # noqa: E402
from bench.transcripts import (  # noqa: E402
    DEFAULT_IDLE_CAP_MS,
    SESSION_ID,
    SUBAGENT_FILE,
    Event,
    MessageUsage,
    TimeSplit,
    TokenCounts,
    Transcript,
    read_subagent_role,
    read_transcript,
    split_ms,
)

__all__ = [
    "DEFAULT_IDLE_CAP_MS",
    "FLOAT_DECIMALS",
    "MAIN",
    "MODEL_ID",
    "OTHER",
    "RESAMPLES",
    "ROLES",
    "SESSION_ID",
    "SUBAGENT_FILE",
    "VERSION",
    "Column",
    "CsvFormatError",
    "CsvValueError",
    "Event",
    "Interval",
    "MessageUsage",
    "PriceRow",
    "PriceTableError",
    "TimeSplit",
    "TokenCounts",
    "Transcript",
    "bootstrap_interval",
    "cost_of",
    "count_within",
    "format_value",
    "geometric_mean",
    "is_iso_date",
    "load_prices",
    "median",
    "parse_rows",
    "prices_for",
    "quantile",
    "ratio_of_sums",
    "read_subagent_role",
    "read_transcript",
    "render_csv",
    "resolve_version",
    "split_ms",
    "write_atomic",
]
