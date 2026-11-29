"""Tests for the price table (benchmark/prices.csv and benchmark/bench/prices.py, issue #90 AC1-AC3, AC8,
AC9 and AC27). Prices other than the committed table are synthetic."""

from __future__ import annotations

import math
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

from benchmark_support import BENCH_DIR

sys.path.insert(0, str(BENCH_DIR))

from bench.prices import (  # noqa: E402
    DEFAULT_PRICES,
    HEADER,
    PriceTableError,
    cost_of,
    load_prices,
    message_cost,
    prices_for,
    resolve_version,
)
from bench.transcripts import MessageUsage, TokenCounts  # noqa: E402

HEADER_LINE = ("price_table_version,model_id,effective_date,input_usd_per_mtok,output_usd_per_mtok,"
               "cache_creation_usd_per_mtok,cache_read_usd_per_mtok,source")
SOURCE = "https://platform.claude.com/docs/en/about-claude/pricing"
# The Anthropic pricing page accessed on 2026-11-29: base input, output, 5-minute cache write, cache hit.
PUBLISHED = {
    "claude-fable-5-2": (8, 40, 10, 0.20),
    "claude-opus-5-5": (4, 20, 5, 0.20),
    "claude-sonnet-5-5": (2, 10, 2.50, 0.10),
    "claude-haiku-5-5": (0.10, 0.50, 0.125, 0.01),
}
SYNTHETIC = "v1,claude-test-1,2026-01-01,1,2,3,4,owner\n"


class PriceTableTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-prices-"))
        self.addCleanup(shutil.rmtree, self.tmp, True)

    def table(self, body: str, header: str = HEADER_LINE) -> Path:
        path = self.tmp / "prices.csv"
        path.write_text(f"{header}\n{body}" if header else body, encoding="utf-8")

        return path


class CommittedTableTests(PriceTableTestCase):
    def test_ac1_committed_table_has_the_exact_header_and_one_numeric_row_per_pair(self) -> None:
        self.assertEqual(DEFAULT_PRICES, BENCH_DIR / "prices.csv")
        self.assertEqual(DEFAULT_PRICES.read_text(encoding="utf-8").splitlines()[0], HEADER_LINE)
        self.assertEqual(",".join(HEADER), HEADER_LINE)

        rows = load_prices()

        self.assertEqual(len({(row.version, row.model_id) for row in rows}), len(rows))

        for row in rows:
            for value in (row.input, row.output, row.cache_creation, row.cache_read):
                self.assertIsInstance(value, float)

    def test_ac3_committed_rows_match_the_cited_public_source(self) -> None:
        rows = load_prices()

        self.assertEqual({row.model_id: (row.input, row.output, row.cache_creation, row.cache_read) for row in rows}, PUBLISHED)

        for row in rows:
            with self.subTest(model=row.model_id):
                self.assertEqual((row.version, row.effective_date, row.source), ("2026-11-29", "2026-11-29", SOURCE))

        self.assertEqual(resolve_version(rows), "2026-11-29")


class LoadTests(PriceTableTestCase):
    def test_ac1_synthetic_table_is_read(self) -> None:
        rows = load_prices(self.table(SYNTHETIC + "v1,claude-test-2,2026-01-01,0.5,0,1e-1,0.25,https://example.test/p\n"))

        self.assertEqual([(r.model_id, r.input, r.output, r.cache_creation, r.cache_read) for r in rows],
                         [("claude-test-1", 1.0, 2.0, 3.0, 4.0), ("claude-test-2", 0.5, 0.0, 0.1, 0.25)])

    def test_ac2_invalid_tables_name_the_line_and_the_field(self) -> None:
        cases = {
            "missing column": (SYNTHETIC, HEADER_LINE.replace(",source", ""), 1, "source"),
            "empty file": ("", "", 1, "header"),
            "header only order": (SYNTHETIC, "model_id,price_table_version" + HEADER_LINE[len("price_table_version,model_id"):], 1, "header"),
            "non ISO date": ("v1,claude-test-1,01/02/2026,1,2,3,4,owner\n", HEADER_LINE, 2, "effective_date"),
            "impossible date": ("v1,claude-test-1,2026-02-30,1,2,3,4,owner\n", HEADER_LINE, 2, "effective_date"),
            "negative": ("v1,claude-test-1,2026-01-01,-1,2,3,4,owner\n", HEADER_LINE, 2, "input_usd_per_mtok"),
            "not a number": ("v1,claude-test-1,2026-01-01,1,two,3,4,owner\n", HEADER_LINE, 2, "output_usd_per_mtok"),
            "infinite": ("v1,claude-test-1,2026-01-01,1,2,inf,4,owner\n", HEADER_LINE, 2, "cache_creation_usd_per_mtok"),
            "nan": ("v1,claude-test-1,2026-01-01,1,2,3,nan,owner\n", HEADER_LINE, 2, "cache_read_usd_per_mtok"),
            "above the maximum": ("v1,claude-test-1,2026-01-01,1e300,2,3,4,owner\n", HEADER_LINE, 2, "input_usd_per_mtok"),
            "empty source": ("v1,claude-test-1,2026-01-01,1,2,3,4,\n", HEADER_LINE, 2, "source"),
            "free-text source": ("v1,claude-test-1,2026-01-01,1,2,3,4,the owner said so\n", HEADER_LINE, 2, "source"),
            "http source": ("v1,claude-test-1,2026-01-01,1,2,3,4,http://example.test\n", HEADER_LINE, 2, "source"),
            "empty version": (",claude-test-1,2026-01-01,1,2,3,4,owner\n", HEADER_LINE, 2, "price_table_version"),
            "newline in source": ('v1,claude-test-1,2026-01-01,1,2,3,4,"owner\n"\n', HEADER_LINE, 2, "source"),
            "duplicate pair": (SYNTHETIC + SYNTHETIC, HEADER_LINE, 3, "model_id"),
            "short row": ("v1,claude-test-1,2026-01-01,1,2,3,4\n", HEADER_LINE, 2, "row"),
        }

        for name, (body, header, line, field) in cases.items():
            with self.subTest(case=name), self.assertRaises(PriceTableError) as raised:
                load_prices(self.table(body, header))

            self.assertEqual((raised.exception.line, raised.exception.field), (line, field), name)
            self.assertIn(field, str(raised.exception))

    def test_ac2_missing_file_is_an_error(self) -> None:
        with self.assertRaises(PriceTableError):
            load_prices(self.tmp / "absent.csv")


class VersionTests(PriceTableTestCase):
    def rows(self, body: str):
        return load_prices(self.table(body))

    def test_default_is_the_version_with_the_latest_effective_date(self) -> None:
        rows = self.rows("old,claude-test-1,2026-01-01,1,1,1,1,owner\nnew,claude-test-1,2026-03-01,2,2,2,2,owner\n"
                         "new,claude-test-2,2026-02-01,2,2,2,2,owner\n")

        self.assertEqual(resolve_version(rows), "new")
        self.assertEqual(resolve_version(rows, "old"), "old")
        self.assertEqual(set(prices_for(rows, "new")), {"claude-test-1", "claude-test-2"})

    def test_ac27_unknown_version_tie_and_empty_table_are_refused(self) -> None:
        tie = self.rows("a,claude-test-1,2026-01-01,1,1,1,1,owner\nb,claude-test-1,2026-01-01,1,1,1,1,owner\n")

        for rows, requested, message in ((tie, "zzz", "unknown version"), (tie, None, "share the latest date"),
                                         ([], None, "no rows")):
            with self.subTest(message=message), self.assertRaises(PriceTableError) as raised:
                resolve_version(rows, requested)

            self.assertIn(message, str(raised.exception))


class CostTests(PriceTableTestCase):
    def test_ac8_cost_is_tokens_times_the_message_model_price_per_million(self) -> None:
        rows = load_prices(self.table(SYNTHETIC + "v1,claude-test-2,2026-01-01,10,20,30,40,owner\n"))
        table = prices_for(rows, "v1")
        messages = [
            MessageUsage("m1", "claude-test-1", TokenCounts(1_000_000, 500_000, 0, 250_000)),
            MessageUsage("m2", "claude-test-2", TokenCounts(100, 0, 1000, 0)),
        ]

        self.assertAlmostEqual(message_cost(messages[0].tokens, table["claude-test-1"]), 1 + 1 + 1)
        self.assertAlmostEqual(cost_of(messages, table), 3 + (100 * 10 + 1000 * 30) / 1_000_000)
        self.assertEqual(cost_of([], table), 0.0)

    def test_messages_without_tokens_cost_nothing_whatever_their_model(self) -> None:
        table = prices_for(load_prices(self.table(SYNTHETIC)), "v1")
        priced = MessageUsage("m1", "claude-test-1", TokenCounts(1_000_000))

        self.assertEqual(cost_of([priced, MessageUsage("m2", None, TokenCounts()),
                                  MessageUsage("m3", "claude-unknown-9", TokenCounts())], table), 1.0)
        self.assertIsNone(cost_of([priced, MessageUsage("m4", "claude-unknown-9", TokenCounts(cache_read=1))], table))

    def test_cost_at_the_largest_accepted_values_is_finite(self) -> None:
        rows = load_prices(self.table("v1,claude-test-1,2026-01-01,1000000,1000000,1000000,1000000,owner\n"))
        tokens = TokenCounts(10**12, 10**12, 2 * 10**12, 10**12)

        cost = cost_of([MessageUsage(f"m{i}", "claude-test-1", tokens) for i in range(1000)], prices_for(rows, "v1"))

        self.assertTrue(math.isfinite(cost))

    def test_ac9_unpriced_or_unknown_model_gives_no_cost(self) -> None:
        table = prices_for(load_prices(self.table(SYNTHETIC)), "v1")

        self.assertIsNone(cost_of([MessageUsage("m1", "claude-test-1", TokenCounts(1)),
                                   MessageUsage("m2", "claude-unpriced-9", TokenCounts(1))], table))
        self.assertIsNone(cost_of([MessageUsage("m1", None, TokenCounts(1))], table))


if __name__ == "__main__":
    unittest.main()
