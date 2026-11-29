"""Tests for runs.csv and role_costs.csv (benchmark/bench/tables.py, issue #90 AC9, AC10, AC12-AC24 and AC27),
from synthetic meta.json, eval.json, final.patch, task.yaml and transcripts generated in temporary directories."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import os
import shutil
import sys
import unittest
import uuid
from pathlib import Path
from unittest import mock

from benchmark_support import AUTH_ENV, AUTH_SENTINEL, BENCH_DIR, TASK_YAML, BenchTestCase, make_task

sys.path.insert(0, str(BENCH_DIR))

from bench import runner, tables  # noqa: E402
from bench.taxonomy import ROLES  # noqa: E402

MARKER = "FREE-TEXT-MUST-NOT-LEAK"
PRICES = ("price_table_version,model_id,effective_date,input_usd_per_mtok,output_usd_per_mtok,cache_creation_usd_per_mtok,"
          "cache_read_usd_per_mtok,source\nv1,claude-test-1,2026-01-01,1,2,3,4,owner\nv1,claude-test-2,2026-01-01,10,10,10,10,owner\n")
RUNS_HEADER = (
    "round_id,run_id,round,task_id,task_type,stack,condition,repetition,order_index,seed,run_date,model_id,"
    "claude_code_version,toolkit_sha,status,o1_success,hidden_passed,hidden_total,hidden_access_denied_failed,"
    "suite_passed,build_passed,protected_changed,no_result,ended_blocked,empty_diff,workspace_invalid,evaluation_error,"
    "total_cost_usd,cost_source,input_tokens,output_tokens,cache_creation_tokens,cache_read_tokens,duration_ms,"
    "duration_source,num_turns,files_changed,lines_added,lines_deleted,expected_files_touched,expected_files_total,"
    "unexpected_files_touched,findings_critical,findings_high,findings_medium,findings_low,edits_after_report,"
    "harness_sha,effort,permission_profile,exit_code,result_subtype,timed_out,budget_capped,subagent_calls,committed"
)
ROLES_HEADER = ("round_id,run_id,task_id,condition,role,invocations,input_tokens,output_tokens,cache_creation_tokens,"
                "cache_read_tokens,cost_usd_est,duration_ms,price_table_version,source")
PATCH = b'''diff --git a/app.txt b/app.txt
index 1111111..2222222 100644
--- a/app.txt
+++ b/app.txt
@@ -1,3 +1,3 @@
-broken
+fixed
 same
--- deleted line that looks like a header
+++ added line that looks like a header
diff --git a/NOTE.txt b/NOTE.txt
new file mode 100644
index 0000000..3333333
--- /dev/null
+++ b/NOTE.txt
@@ -0,0 +1 @@
+note
diff --git a/old.txt b/old.txt
deleted file mode 100644
index 4444444..0000000
--- a/old.txt
+++ /dev/null
@@ -1,2 +0,0 @@
-a
-b
diff --git a/img.bin b/img.bin
new file mode 100644
index 0000000..5555555
GIT binary patch
literal 3
Kcmb=e

literal 0
HcmV?d00001

diff --git "a/sp ace\\303\\251.txt" "b/sp ace\\303\\251.txt"
index 6666666..7777777 100644
--- "a/sp ace\\303\\251.txt"
+++ "b/sp ace\\303\\251.txt"
@@ -1 +1 @@
-x
+y
diff --git a/src/a.txt b/src/b.txt
similarity index 100%
rename from src/a.txt
rename to src/b.txt
'''
TASK = TASK_YAML.format(task_id="T01").replace("expected_files:\n  - app.txt\n",
                                              "expected_files:\n  - app.txt\n  - docs/missing.md\n  - src/a.txt\n")


def stream_summary(**overrides: object) -> dict:
    summary = {
        "has_result": True, "claude_code_version": "2.1.3", "result_subtype": "success", "is_error": False,
        "budget_capped": False, "ended_blocked": False, "total_cost_usd": 0.0221, "duration_ms": 1234, "num_turns": 7,
        "usage": {"input_tokens": 110, "output_tokens": 300, "cache_creation_input_tokens": 1200, "cache_read_input_tokens": 50},
        "model_usage": {}, "subagent_calls": {"reviewer": 1}, "malformed_lines": 0, "instrument_markers": {},
    }
    summary.update(overrides)

    return summary


def assistant(message_id: str, second: int, model: str = "claude-test-1", usage: tuple[int, ...] = (0, 0, 0, 0)) -> dict:
    return {"type": "assistant", "timestamp": f"2026-01-10T10:{second // 60:02d}:{second % 60:02d}.000Z", "cwd": MARKER,
            "gitBranch": MARKER, "message": {"id": message_id, "model": model, "content": [{"type": "text", "text": MARKER}],
                                             "usage": dict(zip(("input_tokens", "output_tokens", "cache_creation_input_tokens",
                                                                "cache_read_input_tokens"), usage))}}


def user(second: int) -> dict:
    return {"type": "user", "timestamp": f"2026-01-10T10:{second // 60:02d}:{second % 60:02d}.000Z", "cwd": MARKER,
            "toolUseResult": {MARKER: MARKER}, "message": {"content": MARKER}}


# Main: m1 (twice, deduplicated) and m2; active time 0→10→12→20 s = 20 s.
MAIN = [user(0), assistant("m1", 10, usage=(100, 50, 1000, 0)), assistant("m1", 10, usage=(100, 50, 1000, 0)), user(12),
        assistant("m2", 20, usage=(10, 20, 0, 50))]
# Reviewer: active time 30→40→41→45 s = 15 s, with a 400 s idle gap that is left out.
REVIEWER = [user(30), assistant("s1", 40, usage=(5, 40, 200, 0)), user(41), assistant("s2", 45, usage=(2, 10, 0, 200)),
            user(445)]


def lines(events: list) -> str:
    return "".join((event if isinstance(event, str) else json.dumps(event)) + "\n" for event in events)


def read_csv(path: Path) -> list[dict[str, str]]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


class TablesTestCase(BenchTestCase):
    def setUp(self) -> None:
        super().setUp()
        make_task(self.tasks_dir, "T01", yaml_text=TASK)
        self.round_dir = self.results_dir / "round1"
        self.round_dir.mkdir(parents=True)
        self.runs_dir.mkdir()
        self.prices = self.tmp / "prices.csv"
        self.prices.write_text(PRICES)

    def add_run(self, run_id: str = "T01_B_r1", condition: str = "B", status: str = "finished", main: list | None = MAIN,
                subagents: dict[str, tuple[str, list]] | None = None, eval_json: dict | None = None,
                patch: bytes | None = PATCH, **meta_overrides: object) -> Path:
        run_root = self.runs_dir / f"{run_id}-abc123"
        session = str(uuid.uuid4())
        project = run_root / "home" / ".claude" / "projects" / "-runs-work"
        project.mkdir(parents=True)

        if main is not None:
            (project / f"{session}.jsonl").write_text(lines(main))

        for name, (agent_type, events) in (subagents if subagents is not None else {"a1": ("reviewer", REVIEWER)}).items():
            directory = project / session / "subagents"
            directory.mkdir(parents=True, exist_ok=True)
            (directory / f"agent-{name}.jsonl").write_text(lines(events))

            if agent_type is not None:
                (directory / f"agent-{name}.meta.json").write_text(json.dumps({"agentType": agent_type, "description": MARKER}))

        finished = status == "finished"
        meta = {
            "run_id": run_id, "run_uuid": session, "round": "harness", "round_id": "round1", "task_id": "T01",
            "condition": condition, "repetition": 1, "order": 3, "seed": 7, "model": "claude-test-1", "effort": "high",
            "run_cap_usd": 15, "time_limit_minutes": 0.5, "permission_profile": "acceptEdits+prompts-none+allowlist-v1",
            "network": "bridge", "harness_sha": "a" * 40, "toolkit_sha": None if condition == "A" else "b" * 40,
            "started_at": "2026-11-28T23:59:59+00:00", "run_root": str(run_root), "status": status,
            "note": MARKER, "finished_at": "2026-11-29T00:10:00+00:00",
        }

        if finished:
            meta.update({
                "base_commit": "c" * 40, "exit_code": 0, "stream": stream_summary(), "claude_code_version": "2.1.3",
                "instrument_leak": False, "evaluation_error": None, "committed": True, "protected_changed": ["tests"],
                "hidden_passed": 1, "hidden_total": 2, "timed_out": False, "budget_capped": False, "no_result": False,
                "ended_blocked": False, "empty_diff": False, "workspace_invalid": False, "o1_success": False,
                "agent_started_at_ms": 1_000, "agent_finished_at_ms": 61_000,
            })
        else:
            meta["error"] = "IsolationError"

        meta.update(meta_overrides)
        run_dir = self.round_dir / run_id
        run_dir.mkdir()
        (run_dir / "meta.json").write_text(json.dumps(meta))

        if finished:
            evaluation = {"hidden_passed": 1, "hidden_total": 2, "suite": {"passed": True, "exit_code": 0},
                          "build": None, "criteria": {"T01-C1": True}, "label": MARKER}
            (run_dir / "eval.json").write_text(json.dumps(evaluation if eval_json is None else eval_json))

            if patch is not None:
                (run_dir / "final.patch").write_bytes(patch)

        return run_root

    def tabulate(self, *extra: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        argv = [str(self.round_dir), "--prices", str(self.prices), "--tasks-dir", str(self.tasks_dir),
                "--runs-dir", str(self.runs_dir), *extra]

        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = tables.main(argv)

        return code, out.getvalue(), err.getvalue()

    def tabulated(self, *extra: str) -> tuple[list[dict], list[dict], str]:
        code, out, err = self.tabulate(*extra)
        self.assertEqual(code, 0, out + err)

        return read_csv(self.round_dir / "runs.csv"), read_csv(self.round_dir / "role_costs.csv"), out

    def assert_nothing_written(self) -> None:
        self.assertFalse((self.round_dir / "runs.csv").exists())
        self.assertFalse((self.round_dir / "role_costs.csv").exists())


class SchemaTests(TablesTestCase):
    def test_ac13_ac14_headers_rows_and_order(self) -> None:
        self.add_run("T01_B_r1", "B")
        self.add_run("T01_A_r1", "A", subagents={"a1": ("general-purpose", REVIEWER)},
                     stream=stream_summary(subagent_calls={"general-purpose": 1}))
        self.add_run("T01_C_r1", "C", status="error")

        runs, roles, _ = self.tabulated()

        self.assertEqual((self.round_dir / "runs.csv").read_text().splitlines()[0], RUNS_HEADER)
        self.assertEqual((self.round_dir / "role_costs.csv").read_text().splitlines()[0], ROLES_HEADER)
        self.assertEqual([row["run_id"] for row in runs], ["T01_A_r1", "T01_B_r1", "T01_C_r1"])
        self.assertEqual([(row["run_id"], row["role"]) for row in roles],
                         [("T01_A_r1", "main"), ("T01_A_r1", "other"), ("T01_B_r1", "main"), ("T01_B_r1", "reviewer")])
        error = runs[2]
        self.assertEqual((error["status"], error["cost_source"], error["total_cost_usd"], error["duration_ms"],
                          error["o1_success"], error["files_changed"]), ("error", "none", "", "", "", ""))

    def test_ac15_ac17_ac18_values_from_meta_eval_patch_and_task(self) -> None:
        self.add_run()

        row = self.tabulated()[0][0]

        expected = {
            "round_id": "round1", "round": "harness", "task_id": "T01", "task_type": "bugfix", "stack": "shell",
            "condition": "B", "repetition": "1", "order_index": "3", "seed": "7", "run_date": "2026-11-28",
            "model_id": "claude-test-1", "claude_code_version": "2.1.3", "toolkit_sha": "b" * 40, "status": "finished",
            "o1_success": "false", "hidden_passed": "1", "hidden_total": "2", "suite_passed": "true", "build_passed": "",
            "protected_changed": "true", "no_result": "false", "evaluation_error": "", "total_cost_usd": "0.0221",
            "cost_source": "result", "input_tokens": "110", "output_tokens": "300", "cache_creation_tokens": "1200",
            "cache_read_tokens": "50", "duration_ms": "1234", "duration_source": "result", "num_turns": "7",
            "files_changed": "6", "lines_added": "4", "lines_deleted": "5", "expected_files_touched": "2",
            "expected_files_total": "3", "unexpected_files_touched": "4", "harness_sha": "a" * 40, "effort": "high",
            "permission_profile": "acceptEdits+prompts-none+allowlist-v1", "exit_code": "0", "result_subtype": "success",
            "timed_out": "false", "budget_capped": "false", "subagent_calls": "1", "committed": "true",
        }
        self.assertEqual({key: row[key] for key in expected}, expected)

        for name in ("hidden_access_denied_failed", "findings_critical", "findings_high", "findings_medium", "findings_low",
                     "edits_after_report"):
            self.assertEqual(row[name], "", name)

    def test_ac17_unknown_version_and_empty_patch(self) -> None:
        self.add_run(claude_code_version=None, patch=b"", protected_changed=[])

        row = self.tabulated()[0][0]

        self.assertEqual(row["claude_code_version"], "")
        self.assertEqual(row["protected_changed"], "false")
        self.assertEqual([row[k] for k in ("files_changed", "lines_added", "expected_files_touched", "expected_files_total",
                                           "unexpected_files_touched")], ["0", "0", "0", "3", "0"])

    def test_patch_stats_without_patch_are_empty(self) -> None:
        self.assertEqual(set(tables.patch_stats(None, ("a",)).values()), {None})

    def test_vocabularies_match_the_runner(self) -> None:
        self.assertEqual((tables.ROUNDS, tables.CONDITIONS, tables.EFFORTS, tables.FINISHED),
                         (runner.ROUNDS, runner.CONDITIONS, runner.EFFORTS, runner.FINISHED))
        self.assertEqual(tuple(c.vocab for c in tables.ROLE_COLUMNS if c.name == "role"), (ROLES,))


class RoleCostTests(TablesTestCase):
    def test_role_rows_tokens_cost_duration_and_version(self) -> None:
        self.add_run()

        _, roles, _ = self.tabulated("--price-table-version", "v1")

        main, reviewer = roles
        self.assertEqual({k: main[k] for k in ("invocations", "input_tokens", "output_tokens", "cache_creation_tokens",
                                               "cache_read_tokens", "duration_ms", "price_table_version", "source")},
                         {"invocations": "1", "input_tokens": "110", "output_tokens": "70", "cache_creation_tokens": "1000",
                          "cache_read_tokens": "50", "duration_ms": "20000", "price_table_version": "v1",
                          "source": "transcript"})
        # (110×1 + 70×2 + 1000×3 + 50×4) / 10^6
        self.assertEqual(main["cost_usd_est"], "0.00345")
        self.assertEqual((reviewer["role"], reviewer["invocations"], reviewer["duration_ms"], reviewer["cost_usd_est"]),
                         ("reviewer", "1", "15000", str((7 * 1 + 50 * 2 + 200 * 3 + 200 * 4) / 1_000_000)))

    def test_idle_cap_is_configurable(self) -> None:
        self.add_run()

        _, roles, _ = self.tabulated("--idle-cap-seconds", "400")

        self.assertEqual(roles[1]["duration_ms"], str(15_000 + 400_000))
        self.assertEqual(self.tabulate("--idle-cap-seconds", "0")[0], 2)

    def test_ac9_unpriced_model_keeps_tokens_leaves_cost_empty_and_excludes_the_run(self) -> None:
        reviewer = [*REVIEWER, assistant("s3", 46, model="claude-unpriced-9", usage=(1, 1, 1, 1))]
        self.add_run(subagents={"a1": ("reviewer", reviewer)})

        _, roles, out = self.tabulated()

        self.assertEqual((roles[1]["cost_usd_est"], roles[1]["input_tokens"], roles[1]["source"]), ("", "8", "transcript"))
        self.assertIn("excluded role_unpriced: 1", out)
        self.assertIn("verdict no_data", out)

    def test_ac10_role_in_the_stream_without_transcript_has_a_row_with_nulls(self) -> None:
        self.add_run(stream=stream_summary(subagent_calls={"reviewer": 1, "qa": 2}))

        _, roles, out = self.tabulated()

        qa = next(row for row in roles if row["role"] == "qa")
        self.assertEqual(qa, {**qa, "invocations": "2", "input_tokens": "", "output_tokens": "", "cache_creation_tokens": "",
                              "cache_read_tokens": "", "cost_usd_est": "", "duration_ms": "", "source": "none"})
        self.assertEqual([row["role"] for row in roles], ["main", "reviewer", "qa"])
        self.assertIn("excluded role_source_none: 1", out)

    def test_invocations_are_the_larger_of_stream_and_transcripts(self) -> None:
        self.add_run(subagents={"a1": ("reviewer", REVIEWER), "a2": ("reviewer", REVIEWER), "a3": ("plugin:x", REVIEWER)},
                     stream=stream_summary(subagent_calls={"reviewer": 1, "general-purpose": 3}))

        _, roles, out = self.tabulated()

        self.assertEqual([(row["role"], row["invocations"]) for row in roles], [("main", "1"), ("reviewer", "2"), ("other", "3")])
        self.assertIn("excluded transcript_incomplete: 1", out)


class FallbackTests(TablesTestCase):
    def test_ac16_without_result_cost_comes_from_transcripts_and_duration_from_the_agent_clock(self) -> None:
        self.add_run(stream=stream_summary(has_result=False, total_cost_usd=None, duration_ms=None, usage={}))

        run = self.tabulated()[0][0]

        expected_cost = (110 + 70 * 2 + 1000 * 3 + 50 * 4 + 7 + 50 * 2 + 200 * 3 + 200 * 4) / 1_000_000
        self.assertEqual((run["cost_source"], run["total_cost_usd"]), ("transcript", str(round(expected_cost, 6))))
        self.assertEqual((run["input_tokens"], run["output_tokens"]), ("117", "120"))
        self.assertEqual((run["duration_source"], run["duration_ms"]), ("wall", "60000"))

    def test_ac16_timed_out_run_without_result_lasts_the_time_limit(self) -> None:
        self.add_run(stream=stream_summary(has_result=False, total_cost_usd=None, duration_ms=None), timed_out=True)

        run = self.tabulated()[0][0]

        self.assertEqual((run["duration_source"], run["duration_ms"]), ("wall", "30000"))

    def test_ac16_without_result_or_transcripts_cost_is_none(self) -> None:
        self.add_run(main=None, subagents={}, stream=stream_summary(has_result=False, total_cost_usd=None, duration_ms=None,
                                                                     subagent_calls={}),
                     agent_started_at_ms=None)

        runs, roles, _ = self.tabulated()
        run = runs[0]

        self.assertEqual((run["cost_source"], run["total_cost_usd"], run["input_tokens"]), ("none", "", ""))
        self.assertEqual((run["duration_source"], run["duration_ms"]), ("", ""))
        self.assertEqual([(row["role"], row["source"]) for row in roles], [("main", "none")])

    def test_ac16_without_result_and_an_unpriced_model_cost_is_none(self) -> None:
        self.add_run(stream=stream_summary(has_result=False, total_cost_usd=None), model="claude-test-3",
                     main=[assistant("m1", 1, model="claude-unpriced-9", usage=(1, 1, 1, 1))])

        self.assertEqual(self.tabulated()[0][0]["cost_source"], "none")


class SafetyTests(TablesTestCase):
    def test_ac12_unsafe_transcripts_are_skipped_and_the_other_runs_continue(self) -> None:
        bad_root = self.add_run("T01_A_r1", "A", stream=stream_summary(subagent_calls={}), subagents={})
        self.add_run("T01_B_r1", "B")
        project = next((bad_root / "home" / ".claude" / "projects").iterdir())
        main = next(project.glob("*.jsonl"))
        target = self.tmp / "elsewhere.jsonl"
        main.rename(target)
        main.symlink_to(target)

        runs, roles, out = self.tabulated()

        self.assertEqual([(row["run_id"], row["role"], row["source"]) for row in roles],
                         [("T01_A_r1", "main", "none"), ("T01_B_r1", "main", "transcript"), ("T01_B_r1", "reviewer", "transcript")])
        self.assertIn("problems T01_A_r1: symlink", out)
        self.assertEqual(len(runs), 2)

    def test_ac12_truncated_lines_and_missing_meta_mark_the_run(self) -> None:
        self.add_run(main=[*MAIN, '{"type": "assistant", "message": {"id": "m9"'], subagents={"a1": (None, REVIEWER)},
                     stream=stream_summary(subagent_calls={}))

        _, roles, out = self.tabulated()

        self.assertEqual([(row["role"], row["source"]) for row in roles], [("main", "transcript"), ("other", "transcript")])
        self.assertIn("problems T01_B_r1: malformed, meta_missing", out)
        self.assertIn("excluded transcript_incomplete: 1", out)

    def test_hostile_json_in_one_run_does_not_stop_the_round(self) -> None:
        self.add_run("T01_A_r1", "A", main=[*MAIN, "[" * 200_000, '{"n": ' + "9" * 5000 + "}"],
                     subagents={"a1": ("reviewer", REVIEWER)})
        (next((self.runs_dir / "T01_A_r1-abc123").rglob("agent-a1.meta.json"))).write_text("[" * 200_000)
        self.add_run("T01_B_r1", "B")

        runs, roles, out = self.tabulated()

        self.assertEqual(len(runs), 2)
        self.assertEqual([(r["run_id"], r["role"]) for r in roles],
                         [("T01_A_r1", "main"), ("T01_A_r1", "reviewer"), ("T01_A_r1", "other"), ("T01_B_r1", "main"),
                          ("T01_B_r1", "reviewer")])
        self.assertEqual(roles[0]["input_tokens"], "110")
        self.assertIn("problems T01_A_r1: malformed, meta_missing", out)

    def test_huge_token_count_in_one_run_does_not_stop_the_round(self) -> None:
        huge = ('{"type": "assistant", "timestamp": "2026-01-10T10:00:30.000Z", "message": {"id": "m9", '
                '"model": "claude-test-1", "usage": {"input_tokens": 1' + "0" * 399 + "}}}")
        self.add_run("T01_A_r1", "A", main=[*MAIN, huge], subagents={}, stream=stream_summary(subagent_calls={}))
        self.add_run("T01_B_r1", "B")

        runs, roles, out = self.tabulated()

        self.assertEqual([r["run_id"] for r in runs], ["T01_A_r1", "T01_B_r1"])
        self.assertEqual((roles[0]["input_tokens"], roles[0]["cost_usd_est"]), ("110", "0.00345"))
        self.assertIn("problems T01_A_r1: malformed", out)
        self.assertIn("excluded transcript_incomplete: 1", out)

    def test_transcripts_of_a_run_whose_container_was_not_confirmed_stopped_are_not_read(self) -> None:
        self.add_run(evaluation_error="container_not_stopped", timed_out=True,
                     stream=stream_summary(has_result=False, total_cost_usd=None, duration_ms=None))

        runs, roles, out = self.tabulated()

        self.assertEqual([(r["role"], r["source"], r["input_tokens"]) for r in roles],
                         [("main", "none", ""), ("reviewer", "none", "")])
        self.assertEqual((runs[0]["cost_source"], runs[0]["evaluation_error"]), ("none", "container_not_stopped"))
        self.assertIn("problems T01_B_r1: not_read", out)
        self.assertIn("excluded cost_source_not_result: 1", out)

    def test_oversized_patch_leaves_its_statistics_empty_and_marks_the_run(self) -> None:
        self.add_run()

        with mock.patch.object(tables, "MAX_PATCH_BYTES", 100):
            runs, _, out = self.tabulated()

        self.assertEqual({runs[0][k] for k in ("files_changed", "lines_added", "expected_files_total")}, {""})
        self.assertIn("problems T01_B_r1: patch_too_large", out)

    def test_benchmark_durations_ignore_human_wait_marks(self) -> None:
        approved = {**user(41), "permissionDecision": {"source": "user_temporary"}}
        self.add_run(subagents={"a1": ("reviewer", [user(30), assistant("s1", 40), approved, assistant("s2", 45)])})

        _, roles, _ = self.tabulated()

        self.assertEqual(roles[1]["duration_ms"], "15000")

    def test_ac12_run_root_outside_the_runs_directory_is_not_read(self) -> None:
        self.add_run(run_root=str(self.tmp / "home"))
        self.add_run("T01_A_r1", "A", run_root="relative/path")

        _, roles, out = self.tabulated()

        self.assertEqual({row["source"] for row in roles if row["role"] == "main"}, {"none"})
        self.assertIn("problems T01_A_r1: outside_root", out)

    def test_ac19_ac20_free_text_and_the_auth_value_never_reach_the_files(self) -> None:
        os.environ[AUTH_ENV] = AUTH_SENTINEL
        leaky = [*MAIN, {**assistant("m7", 25), "message": {"id": "m7", "model": "claude-test-1",
                                                            "content": [{"type": "text", "text": AUTH_SENTINEL}],
                                                            "usage": {"input_tokens": 1, AUTH_SENTINEL: 5}}}]
        self.add_run(main=leaky, stream=stream_summary(subagent_calls={MARKER: 1, "reviewer": 1}, note=MARKER,
                                                       usage={"input_tokens": 1, MARKER: AUTH_SENTINEL}),
                     auth=AUTH_SENTINEL, eval_json={"hidden_passed": 1, "hidden_total": 2, "suite": {"passed": True, "log": MARKER}})

        code, out, err = self.tabulate()

        self.assertEqual(code, 0, out + err)

        for path in (self.round_dir / "runs.csv", self.round_dir / "role_costs.csv"):
            text = path.read_text()
            self.assertNotIn(MARKER, text, path.name)
            self.assertNotIn(AUTH_SENTINEL, text, path.name)

        self.assertNotIn(MARKER, out + err)

    def test_ac19_free_text_in_a_field_that_is_read_stops_without_writing_or_echoing_it(self) -> None:
        for repetition, field in enumerate(("model", "evaluation_error", "claude_code_version", "harness_sha", "started_at"), 1):
            with self.subTest(field=field):
                for path in self.round_dir.iterdir():
                    shutil.rmtree(path)

                self.add_run(f"T01_B_r{repetition}", **{field: f"{MARKER}, with \"quotes\"\nand lines"})

                code, out, err = self.tabulate()

                self.assertEqual(code, 2, out + err)
                self.assertIn("runs.csv: row 1: column", err)
                self.assertNotIn(MARKER, out + err)
                self.assert_nothing_written()


class CommandTests(TablesTestCase):
    def test_ac21_summary_reports_per_run_and_aggregate_reconciliation(self) -> None:
        self.add_run("T01_B_r1", stream=stream_summary(total_cost_usd=0.0050))
        self.add_run("T01_B_r2", stream=stream_summary(total_cost_usd=0.0053))
        self.add_run("T01_A_r1", "A", stream=stream_summary(has_result=False, total_cost_usd=None))

        _, _, out = self.tabulated()

        estimate = 0.00345 + 0.001507
        self.assertIn(f"T01_B_r1 {(estimate - 0.0050) / 0.0050 * 100:+.2f}%", out)
        self.assertIn("reconciliation: 2 runs, aggregate -3.75%, verdict pass", out)
        self.assertIn("price table v1, idle cap 300 s", out)
        self.assertIn("idle cap 400 s", self.tabulate("--idle-cap-seconds", "400")[1])
        self.assertIn("excluded cost_source_not_result: 1", out)

    def test_ac23_regeneration_is_byte_identical(self) -> None:
        self.add_run("T01_B_r1")
        self.add_run("T01_A_r1", "A", status="error")
        self.tabulated()
        first = [(self.round_dir / name).read_bytes() for name in ("runs.csv", "role_costs.csv")]

        self.tabulated()

        self.assertEqual([(self.round_dir / name).read_bytes() for name in ("runs.csv", "role_costs.csv")], first)

    def test_ac24_round_without_meta_fails_and_writes_nothing(self) -> None:
        (self.round_dir / "T01_B_r1").mkdir()
        (self.round_dir / "round.json").write_text("{}")

        code, _, err = self.tabulate()

        self.assertEqual(code, 2)
        self.assertIn("no run with a meta.json", err)
        self.assert_nothing_written()
        self.assertEqual(self.tabulate()[0], 2)

        self.round_dir = self.tmp / "absent"
        self.assertEqual(self.tabulate()[0], 2)

    def test_ac2_ac27_invalid_price_table_or_unknown_version_writes_nothing(self) -> None:
        self.add_run()
        self.prices.write_text(PRICES.replace("v1,claude-test-2,2026-01-01,10", "v1,claude-test-2,2026-01-01,-10"))

        code, _, err = self.tabulate()

        self.assertEqual(code, 2)
        self.assertIn("line 3: input_usd_per_mtok", err)
        self.assert_nothing_written()

        self.prices.write_text(PRICES)
        code, _, err = self.tabulate("--price-table-version", "v9")

        self.assertEqual(code, 2)
        self.assertIn("unknown version", err)
        self.assert_nothing_written()

    def test_unreadable_meta_or_unknown_task_or_missing_directories_fail(self) -> None:
        self.add_run()
        (self.round_dir / "T01_B_r1" / "meta.json").write_text("[]")

        self.assertEqual(self.tabulate()[0], 2)

        (self.round_dir / "T01_B_r1" / "meta.json").write_text(json.dumps({"status": "error", "task_id": "T99"}))
        code, _, err = self.tabulate()

        self.assertEqual(code, 2)
        self.assertIn("task T99", err)
        self.assert_nothing_written()

        out, err_stream = io.StringIO(), io.StringIO()

        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err_stream):
            self.assertEqual(tables.main([str(self.round_dir)]), 2)

        self.assertIn("BENCH_TASKS_DIR and BENCH_RUNS_DIR", err_stream.getvalue())


if __name__ == "__main__":
    unittest.main()
