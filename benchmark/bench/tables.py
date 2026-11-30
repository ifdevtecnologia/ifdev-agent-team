"""`runs.csv` and `role_costs.csv` of a round (plan §4.7), written next to its run directories.

    cd benchmark && python3 -m bench.tables results/<round_id> [--price-table-version V] [--prices PATH] \\
        [--idle-cap-seconds N] [--tasks-dir DIR] [--runs-dir DIR]

Reads each run's meta.json, eval.json and final.patch, the task's task.yaml and the transcripts kept
in RUN_ROOT (`home/.claude/projects/`), and writes only IDs, closed-vocabulary values and numbers.
The same inputs give byte-identical files, and nothing is written when any value or the price table
is invalid. The runner calls it at the end of an --execute round; run it again to regenerate the
files (before RUN_ROOT is deleted under the retention rule).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path

from bench.csvio import Column, CsvValueError, render_csv, write_atomic
from bench.extract import CLAUDE_CODE_VERSION, RESULT_SUBTYPE
from bench.prices import (
    DEFAULT_PRICES,
    VERSION,
    PriceRow,
    PriceTableError,
    cost_of,
    load_prices,
    prices_for,
    resolve_version,
)
from bench.reconcile import ReconInput, ReconResult, reconcile
from bench.taskspec import SLUG, TASK_ID, TASK_TYPES, Task, TaskError, load_task
from bench.taxonomy import MAIN, ROLES, role_of
from bench.transcripts import DEFAULT_IDLE_CAP_MS, MODEL, Session, TokenCounts, Transcript, active_ms, read_session

# A larger final.patch is not read: its statistics stay empty and the run is listed as `patch_too_large`.
MAX_PATCH_BYTES = 256 * 1024 * 1024
# The agent may still be running and writing its transcripts (ADR 0001): they are not read.
CONTAINER_NOT_STOPPED = "container_not_stopped"
RUNS_FILE = "runs.csv"
ROLE_COSTS_FILE = "role_costs.csv"
# Kept equal to the runner's values by a test (the runner imports this module, not the reverse).
ROUNDS = ("harness", "smoke", "pilot", "evaluation")
CONDITIONS = ("A", "B", "C")
EFFORTS = ("low", "medium", "high", "xhigh", "max")
FINISHED = "finished"
STATUSES = (FINISHED, "error")
ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,63}$")
SHA = re.compile(r"^(?:[0-9a-f]{7,64}|unknown)$")
ERROR_NAME = re.compile(r"^[A-Za-z][A-Za-z0-9_]{0,63}$")
PROFILE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.+-]{0,63}$")
TOKEN_COLUMNS = ("input_tokens", "output_tokens", "cache_creation_tokens", "cache_read_tokens")
USAGE_KEYS = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
COST_SOURCES = ("result", "transcript", "none")
DURATION_SOURCES = ("result", "wall")
# `stream` is reserved until the smoke round decides it (plan §4.7); this version writes the other two.
ROLE_SOURCES = ("transcript", "stream", "none")


def _id(name: str, pattern: re.Pattern = ID, nullable: bool = True) -> Column:
    return Column(name, "id", pattern=pattern, nullable=nullable)


def _vocab(name: str, values: tuple[str, ...], nullable: bool = True) -> Column:
    return Column(name, "vocab", vocab=values, nullable=nullable)


def _ints(*names: str) -> list[Column]:
    return [Column(name, "int") for name in names]


def _bools(*names: str) -> list[Column]:
    return [Column(name, "bool") for name in names]


KEY_COLUMNS = [_id("round_id", nullable=False), _id("run_id", nullable=False)]
RUN_COLUMNS = (
    *KEY_COLUMNS,
    _vocab("round", ROUNDS, nullable=False),
    _id("task_id", TASK_ID, nullable=False),
    _vocab("task_type", TASK_TYPES),
    _id("stack", SLUG),
    _vocab("condition", CONDITIONS, nullable=False),
    *_ints("repetition", "order_index", "seed"),
    Column("run_date", "date"),
    _id("model_id", MODEL),
    _id("claude_code_version", CLAUDE_CODE_VERSION),
    _id("toolkit_sha", SHA),
    _vocab("status", STATUSES, nullable=False),
    *_bools("o1_success"),
    *_ints("hidden_passed", "hidden_total", "hidden_access_denied_failed"),
    *_bools("suite_passed", "build_passed", "protected_changed", "no_result", "ended_blocked", "empty_diff",
            "workspace_invalid"),
    _id("evaluation_error", ERROR_NAME),
    Column("total_cost_usd", "float"),
    _vocab("cost_source", COST_SOURCES, nullable=False),
    *_ints(*TOKEN_COLUMNS, "duration_ms"),
    _vocab("duration_source", DURATION_SOURCES),
    *_ints("num_turns", "files_changed", "lines_added", "lines_deleted", "expected_files_touched",
           "expected_files_total", "unexpected_files_touched", "findings_critical", "findings_high",
           "findings_medium", "findings_low", "edits_after_report"),
    # ADR 0001 extras.
    _id("harness_sha", SHA),
    _vocab("effort", EFFORTS),
    _id("permission_profile", PROFILE),
    *_ints("exit_code"),
    _id("result_subtype", RESULT_SUBTYPE),
    *_bools("timed_out", "budget_capped"),
    *_ints("subagent_calls"),
    *_bools("committed"),
)
ROLE_COLUMNS = (
    *KEY_COLUMNS,
    _id("task_id", TASK_ID, nullable=False),
    _vocab("condition", CONDITIONS, nullable=False),
    _vocab("role", ROLES, nullable=False),
    *_ints("invocations", *TOKEN_COLUMNS),
    Column("cost_usd_est", "float"),
    *_ints("duration_ms"),
    _id("price_table_version", VERSION, nullable=False),
    _vocab("source", ROLE_SOURCES, nullable=False),
)


class TablesError(ValueError):
    """A round that cannot be tabulated; nothing is written."""


@dataclass(frozen=True)
class RunInputs:
    meta: dict
    evaluation: dict
    patch: bytes | None
    task: Task
    session: Session
    patch_too_large: bool = False

    @property
    def finished(self) -> bool:
        return self.meta.get("status") == FINISHED


@dataclass(frozen=True)
class RoleTotals:
    role: str
    invocations: int
    transcripts: tuple[Transcript, ...]
    incomplete: bool

    @property
    def source(self) -> str:
        return "transcript" if self.transcripts else "none"


@dataclass(frozen=True)
class Tables:
    runs: list[dict]
    roles: list[dict]
    version: str
    reconciliation: ReconResult
    problems: dict[str, tuple[str, ...]]
    idle_cap_ms: int


def _read_json(path: Path) -> dict | None:
    if path.is_symlink() or not path.is_file():
        return None

    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None

    return data if isinstance(data, dict) else None


def _read_patch(path: Path) -> tuple[bytes | None, bool]:
    """final.patch, or None when it is missing or larger than MAX_PATCH_BYTES (then also True)."""
    if path.is_symlink() or not path.is_file():
        return None, False

    with open(path, "rb") as stream:
        data = stream.read(MAX_PATCH_BYTES + 1)

    return (None, True) if len(data) > MAX_PATCH_BYTES else (data, False)


def _projects_dir(meta: dict, runs_dir: Path) -> Path | None:
    """`home/.claude/projects` under RUN_ROOT when RUN_ROOT is an absolute directory inside the runs
    directory reached without links; otherwise None (nothing under it is read)."""
    run_root = meta.get("run_root")

    if not isinstance(run_root, str) or not os.path.isabs(run_root):
        return None

    root = Path(run_root)
    real_runs = Path(os.path.realpath(runs_dir))

    if Path(os.path.realpath(root)) != root or not root.is_relative_to(real_runs) or root == real_runs:
        return None

    return root / "home" / ".claude" / "projects"


def _session(meta: dict, runs_dir: Path) -> Session:
    if meta.get("status") != FINISHED:
        return Session(Transcript())

    if meta.get("evaluation_error") == CONTAINER_NOT_STOPPED:
        return Session(Transcript(problems=("not_read",)))

    projects, session_id = _projects_dir(meta, runs_dir), meta.get("run_uuid")

    if projects is None:
        return Session(Transcript(problems=("outside_root",)))

    return read_session(projects, session_id if isinstance(session_id, str) else "")


def _task(meta: dict, tasks_dir: Path) -> Task:
    task_id = meta.get("task_id")

    if not isinstance(task_id, str) or not TASK_ID.fullmatch(task_id):
        raise TablesError("a meta.json has an invalid task_id")

    try:
        return load_task(tasks_dir / task_id)
    except TaskError as error:
        raise TablesError(f"task {task_id}: {error}") from None


def read_round(round_dir: Path, tasks_dir: Path, runs_dir: Path) -> list[RunInputs]:
    """Every run directory of <round_dir> with a meta.json, sorted by run ID."""
    if not round_dir.is_dir():
        raise TablesError(f"{round_dir} is not a round directory")

    runs = []

    for directory in sorted(path for path in round_dir.iterdir() if path.is_dir() and not path.is_symlink()):
        if not (directory / "meta.json").exists():
            continue

        meta = _read_json(directory / "meta.json")

        if meta is None:
            raise TablesError(f"{directory.name}/meta.json is not a readable JSON object")

        patch, patch_too_large = _read_patch(directory / "final.patch")
        runs.append(RunInputs(
            meta=meta,
            evaluation=_read_json(directory / "eval.json") or {},
            patch=patch,
            task=_task(meta, tasks_dir),
            session=_session(meta, runs_dir),
            patch_too_large=patch_too_large,
        ))

    if not runs:
        raise TablesError(f"no run with a meta.json in {round_dir}")

    return sorted(runs, key=lambda run: str(run.meta.get("run_id")))


_ESCAPE = re.compile(rb'\\([0-7]{3}|.)')
_ESCAPES = {b"n": b"\n", b"t": b"\t", b'"': b'"', b"\\": b"\\"}
_QUOTED_PAIR = re.compile(rb'^"a/((?:[^"\\]|\\.)*)" "b/((?:[^"\\]|\\.)*)"$')
_PATH_HEADERS = (b"--- a/", b"+++ b/", b"rename from ", b"rename to ", b"copy from ", b"copy to ")


def _path(raw: bytes) -> str:
    """A path as Git prints it, unquoted when it is a C-style quoted string."""
    raw = raw[:-1] if raw.endswith(b"\t") else raw

    if len(raw) >= 2 and raw.startswith(b'"') and raw.endswith(b'"'):
        raw = _ESCAPE.sub(lambda m: bytes([int(m.group(1), 8)]) if len(m.group(1)) == 3 else _ESCAPES.get(m.group(1), m.group(1)),
                          raw[1:-1])

    return raw.decode("utf-8", errors="replace")


def _git_line_paths(rest: bytes) -> set[str]:
    """Paths of a `diff --git a/P b/P` line, used for blocks without ---/+++ lines (binary, mode)."""
    quoted = _QUOTED_PAIR.match(rest)

    if quoted:
        return {_path(b'"' + quoted.group(1) + b'"'), _path(b'"' + quoted.group(2) + b'"')}

    half = (len(rest) - 1) // 2

    if rest.startswith(b"a/") and rest[half:half + 3] == b" b/" and rest[2:half] == rest[half + 3:]:
        return {rest[2:half].decode("utf-8", errors="replace")}

    return set()


def _file_blocks(patch: bytes) -> list[tuple[set[str], int, int]]:
    """(touched paths, added lines, deleted lines) per file of a `git diff` patch."""
    blocks: list[list] = []
    in_hunk = False

    for line in patch.split(b"\n"):
        if line.startswith(b"diff --git "):
            blocks.append([set(), 0, 0, _git_line_paths(line[len(b"diff --git "):])])
            in_hunk = False
        elif not blocks:
            continue
        elif line.startswith(b"@@"):
            in_hunk = True
        elif in_hunk and line.startswith(b"+"):
            blocks[-1][1] += 1
        elif in_hunk and line.startswith(b"-"):
            blocks[-1][2] += 1
        elif not in_hunk:
            header = next((prefix for prefix in _PATH_HEADERS if line.startswith(prefix)), None)

            if header:
                blocks[-1][0].add(_path(line[len(header):]))

    return [(paths or fallback, added, deleted) for paths, added, deleted, fallback in blocks]


def patch_stats(patch: bytes | None, expected_files: tuple[str, ...]) -> dict[str, int | None]:
    """I4 to I7 from final.patch: files changed, lines added and deleted, and the expected files
    touched, their total and the files touched outside them. All empty without a patch."""
    names = ("files_changed", "lines_added", "lines_deleted", "expected_files_touched", "expected_files_total",
             "unexpected_files_touched")

    if patch is None:
        return dict.fromkeys(names)

    blocks = _file_blocks(patch)
    expected = set(expected_files)
    touched = set().union(*(paths for paths, _, _ in blocks)) if blocks else set()

    return dict(zip(names, (
        len(blocks),
        sum(added for _, added, _ in blocks),
        sum(deleted for _, _, deleted in blocks),
        len(expected & touched),
        len(expected),
        sum(1 for paths, _, _ in blocks if not paths & expected),
    )))


def _int(value: object) -> int | None:
    """An integer, also from an integral float; None for anything else."""
    if isinstance(value, bool):
        return None

    if isinstance(value, float) and value.is_integer():
        return int(value)

    return value if isinstance(value, int) else None


def _bool(value: object) -> bool | None:
    return value if isinstance(value, bool) else None


def _number(value: object) -> float | None:
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def _stream(meta: dict) -> dict:
    stream = meta.get("stream")

    return stream if isinstance(stream, dict) else {}


def _role_totals(run: RunInputs) -> list[RoleTotals]:
    """The main agent and every role invoked per the stream or the transcripts, in taxonomy order.
    Invocations are the larger of the stream's count and the number of subagent transcripts."""
    files: dict[str, list[Transcript]] = {MAIN: [run.session.main]}
    # A subagent without a readable meta file counts as `other`, which is then incomplete.
    flagged = {subagent.role for subagent in run.session.subagents if subagent.problems}

    for subagent in run.session.subagents:
        files.setdefault(subagent.role, []).append(subagent.transcript)

    calls = _stream(run.meta).get("subagent_calls")
    stream_counts: dict[str, int] = {}

    for kind, count in (calls.items() if isinstance(calls, dict) else ()):
        role = role_of(kind)
        stream_counts[role] = stream_counts.get(role, 0) + max(_int(count) or 0, 0)

    totals = []

    for role in ROLES:
        found = files.get(role, [])

        if not stream_counts.get(role) and not found:
            continue

        invocations = 1 if role == MAIN else max(stream_counts.get(role, 0), len(found))
        readable = tuple(transcript for transcript in found if transcript.readable)
        incomplete = len(readable) < invocations or role in flagged or any(transcript.problems for transcript in found)
        totals.append(RoleTotals(role, invocations, readable, incomplete))

    return totals


def _role_row(run: RunInputs, totals: RoleTotals, table: dict[str, PriceRow], version: str, idle_cap_ms: int) -> dict:
    meta = run.meta
    row = {"round_id": meta.get("round_id"), "run_id": meta.get("run_id"), "task_id": meta.get("task_id"),
           "condition": meta.get("condition"), "role": totals.role, "invocations": totals.invocations,
           "price_table_version": version, "source": totals.source}

    if not totals.transcripts:
        return row

    tokens = sum((transcript.tokens() for transcript in totals.transcripts), TokenCounts())
    messages = [message for transcript in totals.transcripts for message in transcript.messages]

    return {
        **row,
        **_token_fields(tokens),
        "cost_usd_est": cost_of(messages, table),
        # No person approves anything in a benchmark run, so the human-wait marks are not honoured.
        "duration_ms": sum(active_ms(transcript.events, idle_cap_ms, honor_human_wait=False)
                           for transcript in totals.transcripts),
    }


def _token_fields(tokens: TokenCounts) -> dict[str, int]:
    return dict(zip(TOKEN_COLUMNS, (tokens.input, tokens.output, tokens.cache_creation, tokens.cache_read)))


def _cost_fields(stream: dict, role_rows: list[dict], complete: bool) -> dict[str, object]:
    """K1 and K2: from the result event; otherwise from the transcripts when every role is
    transcribed, priced and complete; otherwise empty."""
    total = _number(stream.get("total_cost_usd"))

    if stream.get("has_result") and total is not None:
        usage = stream.get("usage") if isinstance(stream.get("usage"), dict) else {}
        tokens = {column: _int(usage.get(key)) for column, key in zip(TOKEN_COLUMNS, USAGE_KEYS)}

        return {"total_cost_usd": total, "cost_source": "result", **tokens}

    if role_rows and complete and all(row["source"] == "transcript" and row.get("cost_usd_est") is not None for row in role_rows):
        tokens = {column: sum(row[column] for row in role_rows) for column in TOKEN_COLUMNS}

        return {"total_cost_usd": sum(row["cost_usd_est"] for row in role_rows), "cost_source": "transcript", **tokens}

    return {"total_cost_usd": None, "cost_source": "none"}


def _duration_fields(meta: dict, stream: dict) -> dict[str, object]:
    """K4: from the result event; otherwise the agent's wall clock, which is the time limit when the
    run timed out; empty when neither is known."""
    duration = _int(stream.get("duration_ms"))

    if stream.get("has_result") and duration is not None:
        return {"duration_ms": duration, "duration_source": "result"}

    limit = _number(meta.get("time_limit_minutes"))

    if meta.get("timed_out") is True and limit is not None:
        return {"duration_ms": max(1, round(limit * 60)) * 1000, "duration_source": "wall"}

    start, end = _int(meta.get("agent_started_at_ms")), _int(meta.get("agent_finished_at_ms"))

    if start is not None and end is not None and end >= start:
        return {"duration_ms": end - start, "duration_source": "wall"}

    return {"duration_ms": None, "duration_source": None}


def _check(evaluation: dict, name: str) -> bool | None:
    check = evaluation.get(name)

    return _bool(check.get("passed")) if isinstance(check, dict) else None


def _run_row(run: RunInputs, role_rows: list[dict], complete: bool) -> dict:
    meta, evaluation, stream = run.meta, run.evaluation, _stream(run.meta)
    started = meta.get("started_at")
    protected = meta.get("protected_changed")
    calls = stream.get("subagent_calls")
    task = run.task
    row = {
        "round_id": meta.get("round_id"),
        "run_id": meta.get("run_id"),
        "round": meta.get("round"),
        "task_id": meta.get("task_id"),
        "task_type": task.type,
        "stack": task.stack,
        "condition": meta.get("condition"),
        "repetition": _int(meta.get("repetition")),
        "order_index": _int(meta.get("order")),
        "seed": _int(meta.get("seed")),
        "run_date": started[:10] if isinstance(started, str) else None,
        "model_id": meta.get("model"),
        "claude_code_version": meta.get("claude_code_version"),
        "toolkit_sha": meta.get("toolkit_sha"),
        "status": meta.get("status"),
        "o1_success": _bool(meta.get("o1_success")),
        "hidden_passed": _int(evaluation.get("hidden_passed")),
        "hidden_total": _int(evaluation.get("hidden_total")),
        "suite_passed": _check(evaluation, "suite"),
        "build_passed": _check(evaluation, "build"),
        "protected_changed": bool(protected) if isinstance(protected, list) else None,
        **{name: _bool(meta.get(name)) for name in ("no_result", "ended_blocked", "empty_diff", "workspace_invalid",
                                                     "timed_out", "budget_capped", "committed")},
        "evaluation_error": meta.get("evaluation_error"),
        "num_turns": _int(stream.get("num_turns")),
        **patch_stats(run.patch, task.expected_files),
        "harness_sha": meta.get("harness_sha"),
        "effort": meta.get("effort"),
        "permission_profile": meta.get("permission_profile"),
        "exit_code": _int(meta.get("exit_code")),
        "result_subtype": stream.get("result_subtype"),
        "subagent_calls": sum(_int(n) or 0 for n in calls.values()) if isinstance(calls, dict) else None,
    }

    if not run.finished:
        return {**row, "cost_source": "none"}

    return {**row, **_cost_fields(stream, role_rows, complete), **_duration_fields(meta, stream)}


def _run_problems(run: RunInputs) -> tuple[str, ...]:
    """The transcript problems of a run, plus `patch_too_large`."""
    found = set(run.session.main.problems) | ({"patch_too_large"} if run.patch_too_large else set())

    for subagent in run.session.subagents:
        found.update(subagent.transcript.problems, subagent.problems)

    return tuple(sorted(found))


def build_tables(runs: list[RunInputs], price_rows: list[PriceRow], version: str,
                 idle_cap_ms: int = DEFAULT_IDLE_CAP_MS) -> Tables:
    """Rows of both files, the reconciliation of the finished runs and the runs' problems.
    A run with `status` `error` has a runs.csv row and no role_costs.csv row."""
    table = prices_for(price_rows, version)
    run_rows, role_rows, recon = [], [], []
    problems = {str(run.meta.get("run_id")): _run_problems(run) for run in runs if _run_problems(run)}

    for run in runs:
        if not run.finished:
            run_rows.append(_run_row(run, [], False))
            continue

        totals = _role_totals(run)
        roles = [_role_row(run, item, table, version, idle_cap_ms) for item in totals]
        complete = not any(item.incomplete for item in totals)
        row = _run_row(run, roles, complete)
        run_rows.append(row)
        role_rows.extend(roles)
        recon.append(ReconInput(str(row["run_id"]), row["cost_source"], row.get("total_cost_usd"),
                                [role["source"] for role in roles], [role.get("cost_usd_est") for role in roles],
                                not complete))

    return Tables(run_rows, role_rows, version, reconcile(recon), problems, idle_cap_ms)


def write_tables(round_dir: Path, tasks_dir: Path, runs_dir: Path, prices: Path = DEFAULT_PRICES,
                 version: str | None = None, idle_cap_ms: int = DEFAULT_IDLE_CAP_MS) -> Tables:
    """Checks the price table, reads the round, renders both files and only then writes them."""
    price_rows = load_prices(prices)
    chosen = resolve_version(price_rows, version)
    tables = build_tables(read_round(round_dir, tasks_dir, runs_dir), price_rows, chosen, idle_cap_ms)

    try:
        runs_text = render_csv(RUN_COLUMNS, tables.runs)
    except CsvValueError as error:
        raise TablesError(f"{RUNS_FILE}: {error}") from None

    try:
        roles_text = render_csv(ROLE_COLUMNS, tables.roles)
    except CsvValueError as error:
        raise TablesError(f"{ROLE_COSTS_FILE}: {error}") from None

    write_atomic(round_dir / RUNS_FILE, runs_text)
    write_atomic(round_dir / ROLE_COSTS_FILE, roles_text)

    return tables


def summary_lines(tables: Tables) -> list[str]:
    """IDs, categories and numbers only."""
    recon = tables.reconciliation
    lines = [
        f"{RUNS_FILE}: {len(tables.runs)} rows, {ROLE_COSTS_FILE}: {len(tables.roles)} rows, price table {tables.version}, "
        f"idle cap {tables.idle_cap_ms / 1000:g} s",
        f"reconciliation: {len(recon.per_run)} runs, aggregate "
        + (f"{recon.aggregate_pct:+.2f}%" if recon.aggregate_pct is not None else "n/a") + f", verdict {recon.verdict}",
    ]
    lines += [f"  {run_id} {pct:+.2f}%" for run_id, pct in recon.per_run]
    lines += [f"  excluded {reason}: {count}" for reason, count in sorted(recon.excluded.items())]
    lines += [f"problems {run_id}: {', '.join(found)}" for run_id, found in sorted(tables.problems.items())]

    return lines


def _env_path(name: str) -> Path | None:
    value = os.environ.get(name)

    return Path(value) if value else None


def parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="python3 -m bench.tables", description=__doc__.split("\n\n")[0])
    parser.add_argument("round_dir", type=Path, help="results/<round_id>")
    parser.add_argument("--price-table-version", help="default: the version with the latest effective date")
    parser.add_argument("--prices", type=Path, default=DEFAULT_PRICES)
    parser.add_argument("--idle-cap-seconds", type=int, default=DEFAULT_IDLE_CAP_MS // 1000)
    parser.add_argument("--tasks-dir", type=Path, default=_env_path("BENCH_TASKS_DIR"), help="default: $BENCH_TASKS_DIR")
    parser.add_argument("--runs-dir", type=Path, default=_env_path("BENCH_RUNS_DIR"), help="default: $BENCH_RUNS_DIR")

    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    args = parse_args(argv)

    if args.tasks_dir is None or args.runs_dir is None:
        print("error: BENCH_TASKS_DIR and BENCH_RUNS_DIR (or --tasks-dir and --runs-dir) are required", file=sys.stderr)

        return 2

    if args.idle_cap_seconds <= 0:
        print("error: --idle-cap-seconds must be positive", file=sys.stderr)

        return 2

    try:
        tables = write_tables(args.round_dir, args.tasks_dir, args.runs_dir, args.prices, args.price_table_version,
                              args.idle_cap_seconds * 1000)
    except PriceTableError as error:
        print(f"error: {args.prices}: {error}", file=sys.stderr)

        return 2
    except (TablesError, OSError) as error:
        print(f"error: {error}", file=sys.stderr)

        return 2

    print("\n".join(summary_lines(tables)))

    return 0


if __name__ == "__main__":
    sys.exit(main())
