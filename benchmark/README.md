# Benchmark harness

The harness that runs the benchmark protocol of [ADR 0001](../docs/decisions/0001-benchmark-protocol.md): conditions A (no toolkit), B (full toolkit) and C (light mode) on the same tasks, in isolated containers, scored by hidden tests that the agent never sees. It is generic code only (Python 3.9+, standard library), tested in CI with fake `claude` and `docker` executables, and it is not a managed item: the installer never installs it.

> **Model-calling runs need the owner's authorization.** `--execute` against the real `claude` spends money. Each round (smoke, pilot, evaluation, ablations, blind review) needs the owner's explicit authorization, budget and per-run cap, as listed in ADR 0001 ("Cost per round and owner authorization"). Agents build and test the harness with fakes only; they never start a model-calling round.

## Status

| Piece | State |
|---|---|
| `task.yaml` schema and `check_task.py` | done |
| `isolate.py`, `runner.py` (plan, dry run, cost and safety guards, agent container, resume) | done |
| `evaluate.py` (final patch, evaluator containers, protected paths) | done |
| `extract.py` (numbers from the stream-json log) | done |
| `tables.py`, `prices.csv` (`runs.csv`, `role_costs.csv`, reconciliation; [plan's §4.7](../docs/benchmark/measurement-plan.md#47-data-schemas-prices-and-retention)) | done (#90); role `source=stream` reserved until the smoke round |
| `report.py` (bootstrap CIs, sign test, cost ratios, guardrails) | pending; follows the [plan's §4.6](../docs/benchmark/measurement-plan.md#46-statistical-report) (#30) |
| Stack images, pinned Claude Code, egress allowlist network (`docker/`) | #29 |
| Private tasks repository and tasks | #28 |
| `project-claude.md`, `prompt-template.md`, `conditions/C-light.txt` | placeholders until the [measurement plan](../docs/benchmark/measurement-plan.md)'s Appendices A and B (OD-6) and the light-mode definition (OD-1) |

## Layout

```text
benchmark/
  bench/                 runner, isolate, evaluate, extract, tables, check_task, taskspec, containers, gitops,
                         and the shared measurement modules taxonomy, prices, transcripts, csvio, reconcile, stats
  prices.csv             versioned price table (USD per million tokens)
  conditions/C-light.txt light-mode prompt line (placeholder until OD-1)
  project-claude.md      copied as CLAUDE.md into every workspace, identical in A, B and C (placeholder)
  prompt-template.md     prompt; {{TASK_PROMPT}} is replaced by the task's prompt.md (placeholder)
  results/               gitignored: <round-id>/{round.json,runs.csv,role_costs.csv} and <round-id>/<run_id>/{meta.json,prompt.md,stream.jsonl,stderr.log,final.patch,eval.json,eval.log}
```

A file that contains the marker `BENCH-PLACEHOLDER` is a placeholder. The runner refuses condition C while `C-light.txt` is one, and refuses pilot and evaluation rounds while `project-claude.md` or `prompt-template.md` is one.

## Tasks (`$BENCH_TASKS_DIR`, private repository)

```text
$BENCH_TASKS_DIR/<task_id>/
  task.yaml    schema below
  prompt.md    issue-style statement, no solution
  snapshot/    frozen starting tree, synthetic data only
  hidden/      hidden tests, each file mapped to a criterion ID
  reference/   reference solution: an overlay whose files replace or add to a copy of snapshot/ (it cannot delete files)
```

`task.yaml` uses a small subset of YAML, because the standard library has no YAML parser: top-level `key: value` lines, block lists (`  - item`) and one level of `  key: value` mappings, with comments. Quote values that start with a YAML indicator, and do not use escapes, flow collections (`[a, b]`), anchors or multi-line strings. Every file in this subset is valid YAML with the same meaning.

```yaml
id: T01                      # matches the directory name
type: bugfix                 # bugfix, feature, refactor or security (to be checked against plan §4.2)
stack: python
image: bench-python:1        # stack image from #29
commands:
  test: python3 -m unittest discover -s tests   # pre-existing suite
  build: python3 -m compileall -q src            # optional
  hidden: python3 -m unittest {test}             # run once per hidden file; {test} is bench_hidden/<file>, quoted
expected_files:              # files the solution is expected to touch (I4-I7)
  - src/app.py
protected_paths:             # restored from snapshot/ before the checks; changes are flagged
  - tests
criteria:
  - T01-C1
  - T01-C2
hidden_tests:                # every file in hidden/ maps to a criterion, every criterion has a test
  test_c1.py: T01-C1
  test_c2.py: T01-C2
```

Each check (build, suite, each hidden test) runs in its own container on a fresh copy of the workspace, so build output does not reach the other checks: `test` and `hidden` must be self-contained (build first if they need it). `protected_changed` ignores `__pycache__/`, which running the tests creates; protected paths are restored in full either way. List test-runner configuration files (for example `conftest.py`, `pytest.ini`, `package.json` scripts) in `protected_paths`, since agent code runs next to each hidden test.

Check a task without the model (the hidden tests must fail on the snapshot and pass on the reference, which must also pass the pre-existing suite and the build):

```bash
cd benchmark && python3 -m bench.check_task "$BENCH_TASKS_DIR/T01"
```

## Running a round

Prerequisites: Docker, the stack images (#29), `BENCH_TASKS_DIR`, and `BENCH_RUNS_DIR` (an absolute directory outside your home and outside any Git repository; the runner refuses anything else). With `--execute`, the API key variable named by `--auth-env` (default `ANTHROPIC_API_KEY`, OD-2) must be set: it is passed to the container by name only, never as a value on a command line, in `meta.json` or in the logs. The harness refuses to run as root.

Dry run (default): prints the plan, the seed and every `docker`/`claude` command, and starts nothing.

```bash
cd benchmark && python3 -m bench.runner --round smoke --tasks T01 --conditions A,B \
  --model <full-model-id> --effort <level> --run-cap-usd 15 --round-budget-usd 30 \
  --toolkit-sha <toolkit-commit> --seed 1
```

After the owner authorizes the round, the same command with `--execute` runs it. A pilot also needs the plan's prompt files and the egress allowlist network:

```bash
cd benchmark && python3 -m bench.runner --round pilot --tasks T01,T02,T03,T04 --conditions A,B,C --repetitions 2 \
  --model <full-model-id> --effort <level> --run-cap-usd 15 --round-budget-usd 360 \
  --toolkit-sha <toolkit-commit> --network <egress-allowlist-network> --seed <seed> --execute
```

The runner refuses to start, before anything runs, when:

- runs × `--run-cap-usd` exceeds `--round-budget-usd`, or either is missing;
- `--model` is an alias (`opus`, `sonnet`, `...-latest`) instead of a full model ID, or `--effort` is missing;
- condition C is requested while `C-light.txt` is a placeholder (OD-1);
- a `pilot` or `evaluation` round has placeholder prompt files or uses an unrestricted network (`bridge`, `host`, `default`);
- B or C has no `--toolkit-sha`, or the SHA is not a commit;
- `--tasks` repeats an ID, a cap, budget or time limit is not a finite number, or `--network` shares another container's network (`container:...`);
- the round was already started (`results/<round-id>/round.json`) with other parameters: model, effort, caps, tasks, conditions, repetitions, toolkit SHA, network, time limit, seed or prompt files;
- with `--execute`: the API key variable is not set, or `BENCH_RUNS_DIR` is missing or unsafe.

Each run:

1. Creates `RUN_ROOT` under `BENCH_RUNS_DIR` with `home/`, `work/`, `toolkit/` and `out/`. `work/` is the snapshot plus `project-claude.md` as `CLAUDE.md`, committed once with a synthetic author and no remote. For B and C, `toolkit/` is a `git archive` of `--toolkit-sha` without the harness (`benchmark/`, `docs/benchmark/`, `process-metrics/`, `tests/`, ADR 0001 and decision record 0007), installed with `install.sh --target claude` and only `PATH` and the temporary `HOME`. The run's `HOME` is then treated so that B and C run without the `process-metrics` instrument ([ADR 0001 amendment](../docs/decisions/0001-benchmark-protocol.md#amendment-toolkit-treatment-for-conditions-b-and-c-96)): the skill is removed, its sentences are cut from the installed `CLAUDE.md` and `git-workflow` rule and its estimation pointer from each installed agent that has one (an agent of `POINTER_AGENTS` that the toolkit does not install is not counted), and the run fails with `status: error` when the layout is not the expected one or any loaded file still mentions the instrument.
2. Runs `claude -p` (the invocation of ADR 0001) in a container that mounts only `RUN_ROOT`, at the same path, as the host's non-root user, without capabilities and with process, memory and CPU limits. The prompt goes on stdin; the time limit is `--time-limit-minutes` (default 60). If the host has to kill the container, nothing is evaluated until Docker confirms it is gone.
3. Works in a scratch directory under `BENCH_RUNS_DIR`, outside the mounted `RUN_ROOT`: writes `final.patch` (working tree against the base commit, untracked files included, computed in a harness-owned Git directory; host-side Git never reads the agent's `.git`), copies the workspace without special files, always restores the protected paths from the snapshot, and runs build, suite and each hidden test in its own evaluator container without network, each on a fresh copy. Only the hidden checks get the hidden tests.
4. Records `meta.json`: plan entry, seed, model, effort, caps, harness and toolkit SHAs, base commit, exit code, the Claude Code version from the stream's init event (`claude_code_version`, `null` when unknown), the agent's start and end times (`agent_started_at_ms`, `agent_finished_at_ms`), the toolkit treatment (`toolkit_treatment`, `null` in A), the numbers from the stream (cost, tokens, turns, subagent calls, `instrument_markers`) and `instrument_leak` (any instrument marker in the stream; the runner prints `instrument leak <run_id>` and exits 1), hidden results, and the failure flags `timed_out`, `budget_capped`, `no_result`, `ended_blocked`, `empty_diff` and `workspace_invalid`. Any failure flag makes `o1_success` false.

Outputs are written by the host straight to `results/<round-id>/<run_id>/`, outside the mounted `RUN_ROOT`, so the agent cannot change them (`RUN_ROOT/out/` stays empty; this differs from the ADR's layout for that reason). The agent can read the API key from its environment (an accepted risk in the ADR), so the runner replaces the key's value in the outputs and records `auth_value_redacted` in `meta.json`. `RUN_ROOT` is kept (transcripts under `home/.claude/projects/` are needed for per-role costs); delete it under the retention rule of plan §4.7 (90 days, pending the privacy review). Rerunning the same command resumes the round with the seed recorded in `round.json`: finished runs are skipped (an instrument leak they recorded is printed again and still makes the round exit 1), and runs that failed for a harness reason before the agent ran (`status: error`) are retried. A failure after the agent ran (for example files the evaluator cannot read) is final: the run is `finished` with `evaluation_error` or `workspace_invalid` and counts as an O1 failure, so no run is paid for twice.

## Per-run tables (`runs.csv`, `role_costs.csv`)

At the end of an `--execute` round, the runner writes `results/<round-id>/runs.csv` (one row per run with a `meta.json`, finished or error) and `results/<round-id>/role_costs.csv` (for each finished run, a `main` row and one row per role invoked), with the columns of the [plan's §4.7](../docs/benchmark/measurement-plan.md#47-data-schemas-prices-and-retention) and the ADR 0001 extras in the order listed there. They hold only IDs, closed-vocabulary values and numbers; a value that does not fit its column stops the command before anything is written, and the error names the row and column, never the value. If they cannot be written, the runner prints why and exits 1. Regenerate them, byte-identical for the same inputs, before `RUN_ROOT` is deleted:

```bash
cd benchmark && python3 -m bench.tables results/<round-id> [--price-table-version <version>] [--prices <path>] \
  [--idle-cap-seconds 300] [--tasks-dir "$BENCH_TASKS_DIR"] [--runs-dir "$BENCH_RUNS_DIR"]
```

The command refuses, writing nothing, a round without any `meta.json`, an invalid price table (the error names the line and field) and a `--price-table-version` the table does not have. It prints a summary with IDs and numbers only: rows written, the price table version and idle cap used, the reconciliation per run and in aggregate, the exclusions by reason and the runs with problems (in their transcripts, or `patch_too_large`).

**Where the numbers come from:**

- `runs.csv` `total_cost_usd`, the tokens and `duration_ms` come from the stream's `result` event (`cost_source` and `duration_source` `result`). Without one, the cost and tokens are the transcripts' tokens × the price table (`cost_source` `transcript`) when every role was transcribed, priced and read without problems, and otherwise empty (`none`); the duration is the agent's wall clock (`wall`), which is the time limit when the run timed out.
- `task_type` and `stack` come from `task.yaml`; `files_changed`, `lines_added`, `lines_deleted` and the expected-file counts from `final.patch` and `expected_files`. `hidden_access_denied_failed`, `findings_*` and `edits_after_report` stay empty until their sources exist (#28, the findings heuristic).
- `role_costs.csv` reads the transcripts under `RUN_ROOT/home/.claude/projects/`: the main session (`<run_uuid>.jsonl`) and each subagent (`subagents/agent-<id>.jsonl`, with its role from `agent-<id>.meta.json` `agentType`; anything outside the 19 agents and the generated reviewers `architect-reviewer` and `dev-reviewer`, such as `general-purpose`, is `other`). Tokens are deduplicated by `message.id`, `cost_usd_est` is each message's tokens × its model's prices, empty when any model has no price, and `duration_ms` is the active time: intervals between consecutive events, leaving out those longer than the idle cap (300 s). The shared active-time function can also leave out intervals that end in a tool result a person approved (#76, for real sessions); the benchmark does not, since no person is in the loop. Messages without any token (such as Claude Code's `<synthetic>` messages) cost nothing whatever their model. `invocations` is the larger of the stream's count and the number of transcripts.
- `source` is `transcript` when at least one transcript of the role was read, and `none` (numbers empty, the row kept) when none was. `stream` is reserved until the smoke round shows whether the stream carries the subagents' usage.
- Links, special files, paths outside `RUN_ROOT/home/.claude/projects/` and a `RUN_ROOT` outside `BENCH_RUNS_DIR` are never read; malformed, truncated, too deeply nested or oversized lines (over 64 MiB), lines with a token count outside 0 to 10^12 and missing subagent meta files are skipped. The transcripts of a run whose container could not be confirmed stopped (`evaluation_error` `container_not_stopped`) are not read either (`not_read`): their roles are `none`. A `final.patch` over 256 MiB is not read: its statistics stay empty (`patch_too_large`). The run continues and is listed in the summary.

**Reconciliation** (plan §4.7): for each finished run whose cost came from the `result` event, the difference in percent between the sum of its roles' `cost_usd_est` and `total_cost_usd`, rounded half up to two decimals, and the same over the sums of all reconciled runs, with the gate verdict (`pass` within ±5%, inclusive; `fail`; `no_data`). Runs are excluded and counted under the first reason that applies: `cost_source_not_result`, `total_cost_missing_or_zero`, `role_source_none`, `role_unpriced`, `transcript_incomplete` (skipped lines, a missing meta file or fewer transcripts than invocations). A run whose transcripts were not read (`container_not_stopped`) falls under `cost_source_not_result` or `role_source_none`. The report (#30) presents it.

### Price table (`prices.csv`)

Header: `price_table_version,model_id,effective_date,input_usd_per_mtok,output_usd_per_mtok,cache_creation_usd_per_mtok,cache_read_usd_per_mtok,source`, USD per million tokens, one row per version and model. Prices come from the owner (`source` = `owner`) or from a cited public page (`source` = its https URL) and are never invented; a price above 1,000,000 USD per million tokens is refused. **A change of prices adds a new version** with its own `effective_date` and rows; existing rows are never edited, so earlier tables can be regenerated with `--price-table-version`. By default the command uses the version with the latest `effective_date`.

| Version | Source | Accessed | Models |
|---|---|---|---|
| `2026-11-29` | [Anthropic pricing page](https://platform.claude.com/docs/en/about-claude/pricing), "Model pricing" table | 2026-11-29 | `claude-fable-5-2`, `claude-opus-5-5`, `claude-sonnet-5-5`, `claude-haiku-5-5` |

Known limitations ([decision record 0007](../docs/decisions/0007-shared-measurement-code.md)): there is one cache-creation price, the 5-minute cache write (Claude Code's default); the transcripts' 1-hour writes are priced at that rate. Haiku's higher price above 100,000 prompt tokens, data-residency multipliers, fast mode and batch prices are not modelled. The ±5% reconciliation shows whether these matter.

## Assumptions to confirm in the smoke round

From ADR 0001; each is a constant or option in the code:

- the prompt can be passed on stdin, and `stream-json` needs `--verbose`;
- how `--max-budget-usd` ends a run (assumed: a `result` subtype that mentions the budget);
- `total_cost_usd` includes subagents (±5% of transcripts or OTel);
- the subagent tool name (`--subagent-tool`, default `Agent`, formerly `Task`) and the transcripts under `$CLAUDE_CONFIG_DIR/projects/`;
- skills and subagents are usable with `--permission-mode acceptEdits --permission-prompts none` and the tool allowlist;
- the stream carries the subagent prompts and reports and the init event that lists the skills, so `instrument_markers` sees them (otherwise the counting is extended to the transcripts);
- the init event carries `claude_code_version`, and the transcripts follow the layout of #76; whether the stream carries the subagents' usage (role `source=stream`);
- the transcripts' `message.model` values are the model IDs listed in `prices.csv`, and messages that are not model responses (`<synthetic>`) carry no tokens;
- the container variables `DISABLE_AUTOUPDATER` and `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC`, and the API key variable name.

## Tests

```bash
python3 -m unittest discover -s tests -p 'test_benchmark_*.py' -v
```

The tests put fake `docker` and `claude` executables first on `PATH`: the fake `docker` runs the container command locally and logs its arguments, and the fake `claude` writes a synthetic stream and synthetic transcripts. They never call the model or Docker.
