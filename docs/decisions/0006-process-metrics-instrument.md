# 0006. Process metrics instrument as an on-demand skill with a per-project mode

- **Status:** Accepted (2026-11-27)
- **Date:** 2026-11-27
- **Issue:** #77 (epic #75). Builds on #76 (where actual values are read). Extended by #78 to #81 (estimates, the estimation step, finding classification) and read by #82 (extractor); actual values come from #83 (telemetry).
- **Labels:** **[V]** verified locally; **[A]** assumption.

## Context

The owner wants auditable process data for every task tracked by an issue: how each invocation ended, how the item moved on the board and, in later steps, what each role estimated and which findings were raised. Records go to the issue as append-only comments, with a local file outside the repository as the alternative without remote writes, and public aggregates use only the owner's own projects.

The owner first chose "on by default with an opt-out line". After the reviews of the first implementation, the owner replaced it (2026-11-27) with a **mode chosen per project on first use**: `on`, `local` or `off`, asked once when a project has no mode line, so that client repositories never receive comments without a decision.

The constraint is the always-loaded context ([development.md](../development.md#always-loaded-context-baseline)): `core/instructions.md` and the three rules load in every session for every user, so anything placed there costs context even for projects that turn the instrument off.

## Options considered

- **A. A new always-loaded rule** (`core/rules/process-metrics.md`): simple to reference, but the whole schema and procedure would load in every session, including for projects that turn it off.
- **B. An on-demand skill plus one sentence in the always-loaded files** (chosen): the schema and procedure live in `core/skills/process-metrics/` (`SKILL.md` and a reference read only before writing, checking or publishing records); `core/instructions.md` holds one sentence and `core/rules/git-workflow.md` one bullet covering the issue comments under the delivery authorization.
- **C. Text inside each role definition**: duplicates the format in many files and loads it in every role, against the define-once principle.

## Decision

1. **Format.** Skill `process-metrics`, model-invocable (no `disable-model-invocation`, no Codex policy hiding it), installed for both targets as new managed items: `~/.claude/skills/process-metrics` and `~/.agents/skills/process-metrics`. [`references/records-v1.md`](../../core/skills/process-metrics/references/records-v1.md) is the single source of the `process-metrics v1` schema.
2. **Always-loaded text.** One sentence in `core/instructions.md` (follow the skill on tasks with an issue; the project's instructions choose the mode with `process-metrics: on`, `local` or `off`, and without that line the skill asks the user first; report a missing skill and continue) and one bullet in the Project board section of `core/rules/git-workflow.md` (with the mode `on`, the delivery authorization covers posting the records as new comments in the skill's exact layout on the task's issue only, never editing or deleting earlier ones). Measured with `scripts/context_budget.py`: **+717 bytes (~+179 estimated tokens)** for each target (`claude` 39301 to 40018 bytes, `codex` 39538 to 40255 bytes) [V].
3. **Mode.** Exact lines in the project's instructions loaded every session, with no global or user-level switch: `process-metrics: on` (issue comments), `local` (local file only, never posted) and `off` (no block, no first line, no comment, no file). `off` wins over any other line and `local` over `on`. Without a line, the main agent asks the user once and records the answer in the file the user picks; until then, records go only to its final report, marked "not published". An explicit user restriction in the session wins.
4. **Records.** One flat JSON object per line with closed vocabularies and upper bounds: a `block` header first in every published block (`kind` `planning` or `cycle`, with the cycle number), `invocation` and `transition`. `estimate` (#80), `finding` and `resolution` (#81) are defined but not emitted yet. Only IDs, categories and numbers; the issue is implicit in the location, so no repository name enters a record. Actual time, tokens and cost are never declared by an agent, except a declared `duration_min` when the main agent did the Dev work itself; the only wall-clock times are the `at` of transitions.
5. **Publishing.** At the start of each cycle the main agent fixes the cycle number from the highest header among its own marker comments (comments by other accounts are ignored and never interpreted), the local file and the blocks of the session that were only proposed or reported as not published; a proposed block may be posted once the user approves it in the same session, before any later block, but a proposed or reported block is never pasted in a later session, and a repeated header is a duplicate for readers. It parses and re-serializes every role line, never copying them literally, and posts one comment per cycle end marked `<!-- process-metrics v1 -->`, append-only in normal operation, from a private temporary file outside the repository. Destinations in order: issue comment (mode `on` only), the local file `$PROCESS_METRICS_DIR/<owner>/<repo>/<n>.jsonl` (absolute, not a symlink, outside the repository, directories 0700 and file 0600), the final report marked "not published". Never inside the repository.
6. **Readers.** Cycles come from the headers, never from counting; for a repeated header, a comment block wins over a local block and the earliest comment wins (ties broken by comment ID); for a repeated estimate or finding ID the first wins; rejected lines are counted.
7. **First line.** With the mode `on` or `local`, or not chosen yet, every subagent prompt tied to the issue starts with `issue <repo>#<n> phase=execute` (`phase=estimate` is reserved for #80); it stays local and never enters a record.
8. **Evolution.** A new optional field, vocabulary value or `rec` type keeps `v1`, as does a new required field on a type not emitted yet; making a required field optional, renaming, removing or changing the meaning or type of a field needs `v2` with a new marker. New string fields declare a vocabulary or ID pattern and go through a privacy review.

## Consequences and risks

- With the mode `on`, comments are attributed to the posting GitHub account and show the UTC time of each board move the agent makes (and a declared duration when the main agent did the Dev work itself), visible to anyone who can read the issue, including clients. Mitigation: the mode question on first use, documented modes and deletion ([process-metrics.md](../process-metrics.md)) and the Upgrade note.
- A mode line written only in a Claude-only file is not seen by Codex, and Codex has no personal untracked instruction file; the documentation recommends the root `AGENTS.md` [A: relies on each tool loading the documented files].
- Until the installer is rerun, the always-loaded text names a skill that is not installed; the sentence tells the main agent to report it and continue.
- There is no automatic retention; the user deletes comments or the local file when they choose.
- v1 assumes one posting account per issue. Readers (the #82 extractor) take a list of trusted posting logins from the owner, kept outside the repository; a repeated header from a different trusted login is a conflict to report, not a silent duplicate.
- There is no machine validator for the records yet; the reference examples are parsed by the toolkit's tests, and #82 validates against the reference.
- The benchmark conditions B and C must run without the instrument; the harness removes it from their run `HOME` ([ADR 0001 amendment](0001-benchmark-protocol.md#amendment-toolkit-treatment-for-conditions-b-and-c-96)).

## Out of scope

Changes to the role definitions (#78, #79, #81), the estimation step and the Doing gate (#80), the extractor (#82) and telemetry (#83).

## Amendment: finding classification (#81)

- Status: Accepted (owner decision on publishing, 2026-11-28)
- Date: 2026-11-28

### Context

Decision 4 defined `finding` and `resolution` without emitting them. The owner wants each finding of the reviewers and `qa` classified (defect or improvement, test bug, main, alternative, exception or scope) with its resolution, to follow quality as with a human team. `finding` and `resolution` had never been emitted, so new required fields on them stay additive under decision 8 and keep `v1`. Findings of the security and privacy reviewers are sensitive while open: with the mode `on`, every finding's role, kind, severity and classification and its resolution with the rejection reason, open and deferred ones included, become visible to anyone who can read the issue.

### Options considered

- **Publish and document** (chosen by the owner): findings are published like every other record; the first-use question and the documentation warn that every finding's role, kind, severity, classification and resolution with the rejection reason are published, open and deferred ones included, and recommend `local` on public repositories.
- **Keep security and privacy findings local only:** a second destination rule per role, and the public record would undercount defects.
- **A separate `security` field:** severity already signals it, and the field would expose the same information.

### Decision

1. **Records.** `finding` requires `role` (`qa` or a reviewer role), `cycle`, `id`, `kind` (`defect` or `improvement`; `kind` now has a vocabulary per record type), `severity` (`critical`, `high`, `medium`, `low`) and `test_bug`. A test bug (`test_bug` `true`, only from `qa`, always a defect) adds `class`, `evidence`, `root_cause_key` (`RC<n>`), the `criterion` (`AC<n>`; the main agent accepts it omitted only when the issue has no numbered criteria or for a `scope_requirement` caused by a missing criterion) and, with a criterion, exactly one of `criterion_type` (copied from a marked criterion) and `classified_by` `qa`; without one, `classified_by` `qa`. `resolution` requires `id` and `resolution` (`applied`, `deferred`, `rejected`, `open`), with `reason` (`wrong`, `out_of_scope`, `not_worth`) only for `rejected`. Every new field is a closed vocabulary, a boolean or an ID pattern.
2. **Classification guide.** The rules for choosing the values (defect versus improvement with its tie-break, the test bug definition and what is not one, the ordered class tree with the scope subtypes, root cause keys) live in [`references/findings.md`](../../core/skills/process-metrics/references/findings.md), read only by the roles that report findings and by the main agent when it checks them. The always-loaded text and the role definitions do not change (0 bytes of growth).
3. **Labels and resolutions.** Roles label their findings locally (`F1`, `F2`...), the same label in the report and in the line; the main agent renumbers them issue-wide when it publishes and adds a `resolution` for each finding of the cycle (`open` while undecided) and a new one when an earlier decision changes. Only the main agent writes resolutions, only in cycle blocks.
4. **Readers.** A repeated finding id: the lowest cycle wins, then line order. Within a block the first resolution of an id wins; across blocks the highest cycle wins; a resolution without a valid finding in the same or an earlier block, or whose finding line in its own block was invalid, is invalid and counted; a finding without a valid resolution is unresolved. Test bugs count once per distinct root cause key; a key with a new line after its latest resolution was `applied` is a recurrence, counted once per key. Preexisting failures produce no finding.
5. **Earlier findings.** From cycle 2 on, reviewer and `qa` prompts list the role's earlier finding ids with their resolution (for `qa` also the root cause keys); the next free ids and keys come from the same sources as `cycle`. A finding still present is cited, not recorded again; `qa` reuses a key only for a real reopen, after `applied`. A reviewer verdict mismatch is reported, the invocation published as received and the mismatched finding lines dropped. IDs, criteria and keys are bounded to three digits.

### Consequences

- With the mode `on`, every finding's classification and resolution, open and deferred ones included, are public on public repositories; the mitigation is the documented warning and the recommendation of `local`. Combined with the comment attribution, the records could be used to judge people; the documentation says they are not meant for that. Retention is unchanged: no automatic retention, the user decides.
- A decision taken after the last published block is not recorded: `open` in the closing block means undecided at delivery.
- The affected scenarios of a test bug are separate `finding` lines sharing a root cause key, since records hold no arrays.
- Estimates and the planning block remain defined but not emitted (#80).
