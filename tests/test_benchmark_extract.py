"""Tests for the stream-json extraction of the benchmark harness (benchmark/bench/extract.py)."""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

from benchmark_support import BENCH_DIR

sys.path.insert(0, str(BENCH_DIR))

from bench.extract import parse_stream  # noqa: E402

FREE_TEXT = "FREE-TEXT-MUST-NOT-LEAK"


def tool_use(name: str, subagent_type: object) -> dict:
    return {"type": "assistant", "message": {"content": [
        {"type": "text", "text": FREE_TEXT},
        {"type": "tool_use", "name": name, "input": {"subagent_type": subagent_type, "prompt": FREE_TEXT}},
    ]}}


RESULT = {
    "type": "result", "subtype": "success", "is_error": False, "total_cost_usd": 1.25, "duration_ms": 900,
    "num_turns": 12, "result": f"{FREE_TEXT}\nStatus: COMPLETE",
    "usage": {"input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 1000, "service_tier": FREE_TEXT},
    "modelUsage": {"claude-test-1": {"inputTokens": 100, "costUSD": 1.25, "label": FREE_TEXT}},
}


class ParseStreamTests(unittest.TestCase):
    def setUp(self) -> None:
        self.dir = Path(tempfile.mkdtemp())
        self.addCleanup(lambda: __import__("shutil").rmtree(self.dir, True))

    def write(self, *lines: object) -> Path:
        path = self.dir / "stream.jsonl"
        path.write_text("\n".join(line if isinstance(line, str) else json.dumps(line) for line in lines) + "\n")

        return path

    def test_result_numbers_and_subagent_counts(self) -> None:
        path = self.write(tool_use("Agent", "reviewer"), tool_use("Agent", "qa"), tool_use("Agent", "reviewer"),
                          tool_use("Bash", None), RESULT)

        summary = parse_stream(path)

        self.assertTrue(summary["has_result"])
        self.assertEqual(summary["result_subtype"], "success")
        self.assertEqual((summary["total_cost_usd"], summary["duration_ms"], summary["num_turns"]), (1.25, 900, 12))
        self.assertEqual(summary["usage"], {"input_tokens": 100, "output_tokens": 50, "cache_read_input_tokens": 1000})
        self.assertEqual(summary["model_usage"], {"claude-test-1": {"inputTokens": 100, "costUSD": 1.25}})
        self.assertEqual(summary["subagent_calls"], {"qa": 1, "reviewer": 2})
        self.assertFalse(summary["budget_capped"])
        self.assertFalse(summary["ended_blocked"])

    def test_subagent_tool_name_is_configurable(self) -> None:
        path = self.write(tool_use("Task", "reviewer"), tool_use("Agent", "qa"), RESULT)

        self.assertEqual(parse_stream(path, "Task")["subagent_calls"], {"reviewer": 1})
        self.assertEqual(parse_stream(path)["subagent_calls"], {"qa": 1})

    def test_free_text_never_reaches_the_summary(self) -> None:
        path = self.write(tool_use("Agent", FREE_TEXT), {**RESULT, "subtype": FREE_TEXT})

        summary = parse_stream(path)

        self.assertNotIn(FREE_TEXT, json.dumps(summary))
        self.assertEqual(summary["subagent_calls"], {"other": 1})
        self.assertEqual(summary["result_subtype"], "other")

    def test_malformed_truncated_and_missing_streams_do_not_raise(self) -> None:
        truncated = self.write(tool_use("Agent", "dev"), "not json", "[1, 2]", json.dumps(RESULT)[:40])

        summary = parse_stream(truncated)

        self.assertFalse(summary["has_result"])
        self.assertEqual(summary["malformed_lines"], 3)
        self.assertEqual(summary["subagent_calls"], {"dev": 1})
        self.assertFalse(parse_stream(self.dir / "missing.jsonl")["has_result"])

    def test_budget_cap_blocked_end_and_non_numeric_values(self) -> None:
        capped = {**RESULT, "subtype": "error_max_budget_usd", "total_cost_usd": "1.0", "num_turns": True,
                  "result": "Report\nStatus: BLOCKED (needs an answer)"}

        summary = parse_stream(self.write(capped))

        self.assertTrue(summary["budget_capped"])
        self.assertTrue(summary["ended_blocked"])
        self.assertIsNone(summary["total_cost_usd"])
        self.assertIsNone(summary["num_turns"])

    def test_claude_code_version_comes_from_the_init_event_when_it_is_a_version(self) -> None:
        def init(version: object, kind: str = "system", subtype: str = "init") -> dict:
            return {"type": kind, "subtype": subtype, "claude_code_version": version, "cwd": FREE_TEXT}

        cases = {
            "2.1.314": [init("2.1.314"), RESULT],
            "2.1.3-beta.1": [init("2.1.3-beta.1")],
            None: [init(FREE_TEXT), init("2.1"), init("2.1.3\n"), init(3), init("9.9.9", kind="assistant"),
                   init("9.9.9", subtype="other")],
        }

        for expected, events in cases.items():
            with self.subTest(expected=expected):
                self.assertEqual(parse_stream(self.write(*events))["claude_code_version"], expected)

        self.assertIsNone(parse_stream(self.dir / "missing.jsonl")["claude_code_version"])

    def test_instrument_markers_are_counted_in_every_nested_string(self) -> None:
        prompt = {"type": "assistant", "message": {"content": [{"type": "tool_use", "name": "Agent", "input": {
            "subagent_type": "dev", "prompt": "issue example-repo#12 phase=execute\nImplement the change."}}]}}
        report = {"type": "user", "message": {"content": [{"type": "tool_result", "content": [
            {"type": "text", "text": "Done.\n```process-metrics v1\n{}\n```\nissue other#3 phase=estimate"}]}]}}
        question = {"type": "assistant", "message": {"content": [{"type": "text", "text": "Which Process Metrics mode?"}]}}
        not_first_line = {"type": "assistant", "message": {"content": [{"type": "text", "text": "see issue x#0 phase=execute"}]}}

        summary = parse_stream(self.write(prompt, report, question, not_first_line, RESULT))

        self.assertEqual(summary["instrument_markers"], {"first_lines": 2, "record_blocks": 1, "mentions": 2})

    def test_clean_stream_has_zero_instrument_markers(self) -> None:
        self.assertEqual(parse_stream(self.write(tool_use("Agent", "reviewer"), RESULT))["instrument_markers"],
                         {"first_lines": 0, "record_blocks": 0, "mentions": 0})
        self.assertEqual(parse_stream(self.dir / "missing.jsonl")["instrument_markers"],
                         {"first_lines": 0, "record_blocks": 0, "mentions": 0})


if __name__ == "__main__":
    unittest.main()
