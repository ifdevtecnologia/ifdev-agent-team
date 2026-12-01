# 0007. Shared measurement code as standard-library leaf modules in the benchmark package

- **Status:** Accepted (2026-11-29)
- **Date:** 2026-11-29
- **Issue:** #90 (epic #26). Reused by #82 (comment extractor) and #83 (telemetry of real sessions); builds on #76 (transcript format) and the [measurement plan](../benchmark/measurement-plan.md)'s §4.7.
- **Labels:** **[V]** verified locally; **[A]** assumption.

## Context

The benchmark harness needs `runs.csv` and `role_costs.csv` (plan §4.7): per-role tokens and active time from Claude Code transcripts, cost from a versioned price table, and a reconciliation against the reported `total_cost_usd`. The `process-metrics` work needs the same pieces for real sessions: #83 reads the user's own transcripts with the same role taxonomy, prices and active-time formula, and #82 reads the records with the same ID and vocabulary checks. Writing them twice would let the two measurements drift apart, for example in how a response split into several lines is deduplicated or which idle cap applies.

The harness is generic Python 3.9+ code that uses only the standard library and is never installed ([ADR 0001](0001-benchmark-protocol.md)); the instrument of [ADR 0006](0006-process-metrics-instrument.md) is a skill with no code of its own yet.

## Options considered

- **A. Leaf modules in `benchmark/bench/` (chosen).** The shared pieces live next to the harness, import only the standard library and each other, and a test enforces that boundary. #82 and #83 import them later from a top-level `process-metrics/` directory by adding `benchmark/` to `sys.path`.
- **B. A new top-level shared package** (for example `measure/`): a cleaner name, but a third code location, its own test and lint wiring and a decision on packaging before any second consumer exists.
- **C. Copy the code into each consumer:** the simplest start, and the drift the shared code is meant to avoid.

## Decision

1. **Shared modules** in `benchmark/bench/`, each importing only the standard library and the other shared modules (`tests/test_benchmark_taxonomy.py` checks the imports with the `ast` module):
   - `taxonomy.py`: `main`, the 18 agent names in the order of the records-v1 role vocabulary, and `other`; `role_of` maps anything outside them (`general-purpose`, namespaced agents) to `other`. A test fails when `core/agents/` or the records-v1 role line diverges.
   - `prices.py`: the `prices.csv` header, reader and checks (exact header, ISO dates, finite non-negative prices, `source` = `owner` or an https URL, unique `(price_table_version, model_id)`), the default version (the latest `effective_date`; a tie or an unknown version is an error) and the cost of a message (four token types × the message model's prices ÷ 10^6); a run with any unpriced model gets no cost.
   - `transcripts.py`: safe reading (no links, regular files only, inside the expected root, line by line), deduplication by `message.id` (last line wins), a closed list of paths read per line, the role from `agentType` only, and active time: the sum of intervals between consecutive events, leaving out those longer than the idle cap (300 s by default, configurable) and those ending in a tool result a person approved. The function honours the human-approval marks by default (for real sessions, #83); the benchmark has no person in the loop and turns them off, so only the idle cap applies there.
   - `csvio.py`: the §4.7 conventions (typed columns, IDs by regular expression, closed vocabularies, `true`/`false`, empty null, at most six decimals and no exponent), every value checked before anything is written, errors that never repeat the value, atomic replacement.
   - `reconcile.py`: per-run and aggregate difference in percent, rounded half up to two decimals, the gate verdict (±5%, inclusive) and exclusions counted by reason.
2. **Benchmark-only code** stays out of the shared modules: `tables.py` (`runs.csv` columns, the patch statistics, the cost and duration fallbacks, the `python3 -m bench.tables` command), the stream parser's `claude_code_version`, and the runner, which records the version and the agent's start and end times in `meta.json` and writes both files at the end of an `--execute` round.
3. **One cache-creation price** per model: the transcripts' 5-minute and 1-hour cache writes are summed and priced at the 5-minute rate, Claude Code's default. The 1-hour rate and tiered prices (Haiku above 100,000 prompt tokens) are not modelled; the ±5% reconciliation shows whether that matters [A].
4. **Role source.** `role_costs.csv` writes `transcript` or `none`; `stream` stays reserved until the smoke round shows whether the stream carries the subagents' usage.

5. **Location of the extractor (#82, confirmed 2026-11-30):** the top-level `process-metrics/` directory of option A, never a managed item and left out of the benchmark's toolkit export. It is flat (the name is not a valid package name), its modules are named `pm_*` so that they never collide with `bench` or the standard library, and only `pm_shared.py` adds `benchmark/` to `sys.path`. It reuses `taxonomy` and `csvio`; a test limits its imports to the standard library, its own modules and the shared modules.

## Amendment: telemetry of real sessions (#83)

Confirmed 2026-11-30.

1. **Same run.** Telemetry is an option of the extractor (`--transcripts`, repeatable), not a second command: the extractor already has the issues, cycles and estimates, so `role_effort.csv` is computed once. It adds one file, `invocations.csv`, with one row per measured invocation.
2. **Reuse.** `pm_shared.py` also imports `transcripts` and `prices`. `transcripts.read_transcript` gains two opt-in parameters, off in the benchmark, whose outputs stay identical: a pattern for the line that opens an invocation, which splits a transcript into segments, and a file size limit. Reading content is limited to the first line of the first user message and the first two lines of a resume follow-up (`isMeta` true and `origin.kind` `coordinator`); only the pattern's groups are kept, and after a skipped line, which may have been the first message, only a follow-up opens an invocation. `split_ms` gives the active, human-wait and idle time, and `active_ms` is its active part. `csvio.parse_rows` reads CSV text that the caller opened.
3. **Directories.** The owner names each project directory and nothing is discovered. Transcript directories are exempt from the outside-Git check, since the owner cannot move them and nothing is written there.
4. **Format evidence.** A count-only check of 250 real transcripts (#83) [V]: the first user message is a string in all but the forked subagents, and a resume follow-up has one constant line of the harness before the prompt. Both are undocumented and may change; the summary's `invocations_no_line` shows it.
5. **Retention.** `--previous` carries the rows whose transcripts are gone, as numbers, since Claude Code deletes old transcripts.
6. **Copies.** A message counts once: in the invocations with a line, in path order, and then in those without one, so an unlinked fork never takes the place of the linked measurement. An invocation whose messages were all counted is a copy without a row, counted in the summary; one that lost some is incomplete. The efficiencies therefore never use a message twice within a run. Partial rows may still overlap in `active_min` and `invocations_transcript`, and `invocations_missing` may be understated.
7. **Evolution.** `invocations.csv` is also an input (`--previous`), so a change of its columns must keep reading the headers of every earlier version, with the new cells empty or derived and a test per header, never by guessing. Rows of `benchmark/prices.csv` are append-only: a version or model that an earlier file may name is never edited or removed. The other CSV files (`issues.csv`, `role_effort.csv`, `findings.csv` and `escaped_defects.csv`, #104) can be extracted again at any time, so the report (#84) reads them strictly by the current header, without readers for earlier ones.

## Amendment: descriptive statistics (#84)

Accepted by the owner on 2026-11-30.

`benchmark/bench/stats.py` joins the shared modules (standard library only): type-7 quantiles, median, geometric mean, share in a range, ratio of sums and the 95% percentile bootstrap, with a stream per row seeded by a text key. The monthly report of `process-metrics` uses it through `pm_shared.py`, and the benchmark report (#30) can reuse it, so the two do not drift. `pm_*` modules still import no `random`.

## Consequences

- **Gains.** One implementation of the taxonomy, prices, transcript reading, active time and CSV rules for the benchmark and the instrument; the import test keeps the shared modules free of harness dependencies.
- **Costs.** `process-metrics/` will import from `benchmark/`, a directory named after its first consumer; the harness's tests and lint cover the shared code.
- **Revisit when:** a second consumer needs packaging or installation (move the modules to their own package); the smoke round shows that the cache-write split or tiered prices break the ±5% gate; Claude Code changes the transcript layout.
