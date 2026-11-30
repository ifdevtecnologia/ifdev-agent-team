"""Acceptance tests of issue #90 for `python3 -m bench.tables` (QA, cycle 3), written from the acceptance
criteria: each test drives the command on a synthetic round and checks only its exit code, summary and the
two CSV files. Every value is synthetic and generated in temporary directories."""

from __future__ import annotations

import re
import shutil
import unittest

from benchmark_support import BENCH_DIR
from test_benchmark_tables import MAIN, PRICES, TablesTestCase, assistant, read_csv, stream_summary, user
from test_benchmark_transcripts import FIXTURE, FIXTURE_META

PRICE_HEADER = PRICES.splitlines()[0]
OUTPUTS = ("runs.csv", "role_costs.csv")


class TablesAcceptanceTestCase(TablesTestCase):
    def outputs(self) -> dict[str, bytes]:
        return {name: (self.round_dir / name).read_bytes() for name in OUTPUTS}

    def add_priced_main_run(self, run_id: str, tokens: int, total_cost_usd: object) -> None:
        """A run with only a main session: <tokens> input tokens of claude-test-2 (10 USD per million)."""
        self.add_run(run_id, main=[user(0), assistant("m1", 10, model="claude-test-2", usage=(tokens, 0, 0, 0))],
                     subagents={}, stream=stream_summary(subagent_calls={}, total_cost_usd=total_cost_usd))


class PriceTableAcceptanceTests(TablesAcceptanceTestCase):
    def test_ac2_each_invalid_price_table_fails_naming_line_and_field_and_writes_nothing(self) -> None:
        good = "v1,claude-test-1,2026-01-01,1,2,3,4,owner\n"
        cases = {
            "missing column": (PRICE_HEADER.replace(",source", ""), good.replace(",owner", ""), "line 1: source"),
            "non ISO date": (PRICE_HEADER, good.replace("2026-01-01", "01/01/2026"), "line 2: effective_date"),
            "negative price": (PRICE_HEADER, good.replace(",2,3,", ",-2,3,"), "line 2: output_usd_per_mtok"),
            "non-numeric price": (PRICE_HEADER, good.replace(",3,4,", ",three,4,"), "line 2: cache_creation_usd_per_mtok"),
            "non-finite price": (PRICE_HEADER, good.replace(",4,owner", ",inf,owner"), "line 2: cache_read_usd_per_mtok"),
            "empty source": (PRICE_HEADER, good.replace("owner", ""), "line 2: source"),
            "duplicate pair": (PRICE_HEADER, good + good, "line 3: model_id"),
        }
        self.add_run()

        for name, (header, body, location) in cases.items():
            with self.subTest(case=name):
                self.prices.write_text(f"{header}\n{body}")

                code, out, err = self.tabulate()

                self.assertEqual(code, 2, out + err)
                self.assertIn(location, err)
                self.assertEqual(out, "")
                self.assert_nothing_written()

    def test_ac2_ac27_a_refused_regeneration_leaves_the_previous_files_untouched(self) -> None:
        self.add_run()
        self.tabulated()
        before = self.outputs()

        code, _, err = self.tabulate("--price-table-version", "v2")

        self.assertEqual((code, "unknown version" in err), (2, True))
        self.assertEqual(self.outputs(), before)

        self.prices.write_text(PRICES + "v1,claude-test-3,2026-01-01,1,2,3,4,\n")
        code, _, err = self.tabulate()

        self.assertEqual((code, "line 4: source" in err), (2, True))
        self.assertEqual(self.outputs(), before)
        self.assertEqual(sorted(path.name for path in self.round_dir.iterdir() if path.is_file()), sorted(OUTPUTS))

    def test_ac3_ac6_ac8_issue_76_fixture_priced_with_the_committed_table(self) -> None:
        reviewer_lines = FIXTURE.splitlines()
        self.add_run(main=[user(0), assistant("m1", 10, model="claude-opus-5-5")],
                     subagents={"a0000000000000001": (FIXTURE_META["agentType"], reviewer_lines)})
        self.prices = BENCH_DIR / "prices.csv"

        _, roles, out = self.tabulated("--price-table-version", "2026-11-29")

        reviewer = next(row for row in roles if row["role"] == "reviewer")
        self.assertEqual({key: reviewer[key] for key in ("invocations", "input_tokens", "output_tokens", "cache_creation_tokens",
                                                         "cache_read_tokens", "price_table_version", "source")},
                         {"invocations": "1", "input_tokens": "25", "output_tokens": "480", "cache_creation_tokens": "5300",
                          "cache_read_tokens": "15600", "price_table_version": "2026-11-29", "source": "transcript"})
        # Opus 5.5 on 2026-11-29: (25×4 + 480×20 + 5300×5 + 15600×0.20) / 10^6.
        self.assertEqual(reviewer["cost_usd_est"], "0.03932")
        # The benchmark ignores the human-approval mark (no person in the loop): 90 s + the 120 s approval wait;
        # the 57-minute idle gap stays out.
        self.assertEqual(reviewer["duration_ms"], "210000")
        self.assertIn("price table 2026-11-29", out)


class ReconciliationAcceptanceTests(TablesAcceptanceTestCase):
    def reconcile_one(self, tokens: int, total_cost_usd: object) -> tuple[list[dict], str]:
        for directory in (self.round_dir, self.runs_dir):
            for path in directory.iterdir():
                if path.is_dir():
                    shutil.rmtree(path)
                else:
                    path.unlink()

        self.add_priced_main_run("T01_B_r1", tokens, total_cost_usd)
        runs, _, out = self.tabulated()

        return runs, out

    def test_ac21_gate_boundaries_after_rounding_half_up(self) -> None:
        # Estimate = tokens × 10 / 10^6 USD against a total of 1 USD.
        cases = {
            105_000: ("+5.00%", "pass"),
            95_000: ("-5.00%", "pass"),
            105_004: ("+5.00%", "pass"),
            105_005: ("+5.01%", "fail"),
            94_999: ("-5.00%", "pass"),
            94_994: ("-5.01%", "fail"),
        }

        for tokens, (pct, verdict) in cases.items():
            with self.subTest(tokens=tokens):
                _, out = self.reconcile_one(tokens, 1.0)

                self.assertIn(f"  T01_B_r1 {pct}", out)
                self.assertIn(f"reconciliation: 1 runs, aggregate {pct}, verdict {verdict}", out)

    def test_ac22_zero_or_missing_total_is_excluded_and_both_files_are_written(self) -> None:
        # A missing total falls back to the transcripts (AC16), so the run is excluded by its cost source.
        for total, reason in ((0, "total_cost_missing_or_zero"), (0.0, "total_cost_missing_or_zero"),
                              (None, "cost_source_not_result")):
            with self.subTest(total=total):
                runs, out = self.reconcile_one(105_000, total)

                self.assertIn(f"excluded {reason}: 1", out)
                self.assertIn("verdict no_data", out)
                self.assertEqual(len(runs), 1)

    def test_ac21_ac22_tiny_positive_total_does_not_crash_the_command(self) -> None:
        # A positive total far below one cent is not zero: it must be reconciled or excluded, never raise.
        runs, out = self.reconcile_one(105_000, 1e-30)

        self.assertEqual(len(runs), 1)
        self.assertIn("reconciliation:", out)


class RoundAcceptanceTests(TablesAcceptanceTestCase):
    def test_ac14_run_directories_without_meta_are_left_out_and_the_others_written(self) -> None:
        self.add_run("T01_B_r1")
        (self.round_dir / "T01_A_r1").mkdir()
        (self.round_dir / "T01_A_r1" / "stream.jsonl").write_text("{}\n")

        runs, roles, out = self.tabulated()

        self.assertEqual([row["run_id"] for row in runs], ["T01_B_r1"])
        self.assertEqual({row["run_id"] for row in roles}, {"T01_B_r1"})
        self.assertIn("runs.csv: 1 rows", out)

    def test_ac13_finished_run_without_any_transcript_still_has_its_main_row(self) -> None:
        self.add_run(main=None, subagents={}, stream=stream_summary(subagent_calls={}))
        self.add_run("T01_C_r1", "C", status="error")

        runs, roles, out = self.tabulated()

        self.assertEqual([(row["run_id"], row["role"], row["source"], row["invocations"], row["input_tokens"]) for row in roles],
                         [("T01_B_r1", "main", "none", "1", "")])
        self.assertEqual([row["status"] for row in runs], ["finished", "error"])
        self.assertIn("excluded role_source_none: 1", out)
        self.assertIn("problems T01_B_r1: missing", out)

    def test_ac19_every_value_written_follows_the_common_rules(self) -> None:
        self.add_run("T01_B_r1", main=[*MAIN, assistant("m3", 30, usage=(1, 0, 0, 0))])
        self.add_run("T01_A_r1", "A", stream=stream_summary(has_result=False, total_cost_usd=None, duration_ms=None))
        self.add_run("T01_C_r1", "C", status="error")

        self.tabulated()

        for name in OUTPUTS:
            text = (self.round_dir / name).read_text(encoding="utf-8")
            self.assertTrue(text.endswith("\n"), name)
            self.assertNotIn("\r", text, name)

            for row in read_csv(self.round_dir / name):
                for column, value in row.items():
                    with self.subTest(file=name, column=column):
                        self.assertNotIn(value, ("None", "True", "False", "null", "nan", "inf"))
                        self.assertIsNone(re.fullmatch(r"-?[0-9.]+[eE][-+]?[0-9]+", value), value)
                        self.assertNotIn(",", value)


if __name__ == "__main__":
    unittest.main()
