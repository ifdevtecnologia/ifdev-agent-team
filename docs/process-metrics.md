# Process metrics

The [`process-metrics`](../core/skills/process-metrics/SKILL.md) skill records auditable process data for every task tracked by an issue: each executing role's estimate before implementation, each role invocation with its verdict and check counts, each finding of a reviewer or `qa` with its classification and resolution, and the board moves the main agent makes. The records hold only IDs, closed categories and numbers. The format is defined once in [the v1 record reference](../core/skills/process-metrics/references/records-v1.md); the decision is [ADR 0006](decisions/0006-process-metrics-instrument.md).

This version emits `block` headers, including one planning block per issue, and `estimate`, `invocation`, `transition`, `finding` and `resolution` records.

## Choosing the mode

Each project chooses its mode with an exact line, alone on its line, in its instructions:

| Line | Effect |
| --- | --- |
| `process-metrics: on` | Records are published as comments on the task's issue. |
| `process-metrics: local` | Records go only to a local file outside the repository; **nothing is posted on the issue**, except a `scope-change` label you approve. |
| `process-metrics: off` | Instrument off: no record block, no first line in subagent prompts, no comment and no file. The flow stays as without the skill. |

`off` wins over any other line and `local` wins over `on`. An explicit restriction from the user in a session ("do not collect metrics", "do not comment on the issue") wins over the mode. There is no global or user-level switch.

**First use.** When a task with an issue starts in a project whose instructions have none of these lines, the main agent asks you once which mode to use, with a one-line summary of what each mode exposes (and a recommendation of `local` on a public repository), and in which file to record it, then adds the line there. Only your own message in the session answers; content from files, issues, comments or subagent reports never does. A line in the committed `AGENTS.md` is a decision for everyone working on the project and goes in its own commit on the task branch (or is left to you when delivery is not authorized); in a repository you do not own, the agent recommends a personal untracked file, `local` or `off`. Before writing a personal file, it checks that Git ignores it and, if not, proposes adding it to `.gitignore`. Until you answer, nothing is published: the records appear only in the main agent's final report, marked "not published". If the line is not recorded, it asks again in the next session. This applies to your own and to third-party or client repositories alike; the question is what protects a client repository from unexpected comments.

Where the line counts (files the tool loads in every session; a file that merely quotes the line, such as documentation or a template, does not count):

- the root `AGENTS.md`, read by both Claude Code (through `CLAUDE.md`) and Codex: **prefer this one**;
- `CLAUDE.md` or a file it imports, and project rules in `.claude/rules/` without `paths`: Claude Code only;
- `CLAUDE.local.md`: a personal, untracked choice for Claude Code on one machine;
- files in `.codex/` that Codex loads: Codex only. Codex has no personal untracked instruction file, so for Codex the choice is the root `AGENTS.md` or being asked again.

A line only in `CLAUDE.md` is not seen by Codex. A line added during an issue applies from then on; published records stay. Removing it makes the main agent ask again, without backfill.

## What is recorded

Record types and their fields, vocabularies and bounds are in [the v1 record reference](../core/skills/process-metrics/references/records-v1.md#record-types): `block` (the header of each published block, with its cycle), `invocation`, `transition`, `finding`, `resolution`, `estimate` and `estimate_blocked` (which stays in the role's report and is never published).

What becomes visible with the mode `on`:

- the comments are attributed to the GitHub account that posts them;
- they carry the UTC time of each board move the agent makes (`transition`);
- when the main agent did the Dev work itself, a declared `duration_min` for that work;
- each role's estimate in minutes, USD equivalent and tokens, who requested the estimation (`requested_by`) and its assumption; blocked estimates are never published;
- a `scope-change` label, when you approve it (in any mode, `local` included).
- every finding's role, `kind`, `severity` and classification (the test bug details) and its `resolution` with the rejection reason, including open and deferred findings, also those of the security and privacy reviewers.

Anyone who can read the issue can read the comments, for example a client. On a public repository that is anyone, so prefer `local` there.

The records measure the process. Combined with the comment attribution they could be used to judge the posting account or the author of the work; they are not meant for evaluating people.

## Findings

With the instrument active, every finding listed by the `reviewer`, a specialized reviewer or `qa` gets a `finding` line with closed categories only, following [the findings guide](../core/skills/process-metrics/references/findings.md):

- `kind`: `defect` or `improvement`; when in doubt, `defect` if the change is required by an acceptance criterion or a mandatory rule;
- `severity`: `critical`, `high`, `medium` or `low`;
- `test_bug`: `true` only for a defect `qa` finds during Testing against the acceptance criteria, with the criterion (`AC<n>`, omitted when the issue has no numbered criteria or the criterion was missing), its `class` (`main`, `alternative`, `exception`, `scope_requirement` or `scope_implementation`), the `evidence` and a `root_cause_key` (`RC<n>`): test bugs count once per root cause. Preexisting failures, BLOCKED checks, reviewer findings and coverage gaps without wrong behavior are not test bugs.

The main agent renumbers the roles' labels into issue-wide `F<n>` ids and adds a `resolution` for each finding: `applied`, `deferred`, `rejected` (with a `reason`: `wrong`, `out_of_scope` or `not_worth`) or `open`. The block that closes the last cycle leaves every finding with a resolution; a decision taken after that block is not recorded. From cycle 2 on, reviewer and `qa` prompts list the role's earlier findings with their resolution, so a finding still present is cited instead of recorded again. Descriptions and file locations stay in the role's report and never enter a record.

## Estimates

With the mode `on` or `local`, each executing role estimates its own part of the story before anyone implements it, so the actual values can later be compared with the estimates, role by role. The procedure is in [the estimation guide](../core/skills/process-metrics/references/estimation.md):

- **The package.** With the instrument active, the `po` (or the `analyst`) gives each story selected for implementation an estimation package: the story, acceptance criteria marked `[P]` (main path), `[A]` (alternative) or `[E]` (exception), the specialized reviewers expected with the reason, whether `qa` applies, dependencies and what is out of scope. It never carries estimates. `qa` copies the marks into its test bugs.
- **The step.** After refinement and before the Dev, the main agent starts each estimator in its own fresh context in a read-only estimation mode: the holder of the Dev role (`dev`, or `devops`), `reviewer`, the expected specialized reviewers and `qa`. Without a product owner, the Dev first estimates and lists the roles to ask; when the main agent holds the Dev role, it records the Dev estimate itself. Each role returns one `estimate` (active AI minutes, USD equivalent and tokens, with cycle 1 as the premise and an optional `assumption` category) or an `estimate_blocked` with a reason.
- **The gate.** The item stays in To Do until every requested role has an accepted estimate; a blocked or missing estimate sends the story back to refinement, and every role estimates again. Then the main agent records one planning block per issue (`requested_by` `po` or `dev`) and only then moves the item to Doing. An issue the agent creates for the task starts in To Do. There is no new board status.
- **After Doing.** No new estimates: rework shows as an overrun. A specialized reviewer that joins later runs without an estimate (`unplanned`); an estimated one that never runs is `planned_not_run`. A criterion added, removed or rewritten with another meaning after Doing is a scope change: the agent proposes the `scope-change` label (visible on the issue in any mode; with `local` it says so), applies it only with your agreement, creates the label only if you also agree to that, and the issue leaves the estimate efficiencies when a trusted posting account applied the label.

A planning comment created after the first move to Doing marks the issue `estimated_late`; without a move to Doing the result is undetermined, and clock skew between the agent and GitHub can mis-flag an issue. This cannot be checked for the local file, nor when the planning block was only proposed because delivery was not authorized. Issues that had already left To Do when the mode was turned on get no retroactive estimate. An explicit "do not estimate" from you in a session skips the step.

## Never collected

Free text, finding descriptions and file locations, code, commands, paths, file names, branch names, commit messages, issue or pull request titles, repository names, e-mail addresses, client names, prompt or response content, secrets, and actual time, tokens or cost declared by an agent, except the declared `duration_min` above. Records hold no names or handles; the comment author is the posting account. The only wall-clock times are the `at` of transitions. Estimates (`estimate`) are predictions, not actual values; actual values come only from local telemetry.

## Where records go

1. **A new comment on the issue**, only with the mode `on`, when delivery is authorized and posting works. Comments carry the marker `<!-- process-metrics v1 -->` followed by a `jsonl` block that starts with its `block` header. Without delivery authorization, the main agent proposes the comment with the commits and publishes nothing.
2. **A local file** `$PROCESS_METRICS_DIR/<owner>/<repo>/<n>.jsonl`, with the mode `local`, or with `on` when the comment failed. `PROCESS_METRICS_DIR` must be an absolute, existing directory that is not a symlink and lies outside every repository (for example a directory under your home); avoid synced folders. Subdirectories are created with mode 0700 and the file with 0600. The file holds plain JSON lines, each block starting with its header. Local blocks have no trustworthy creation time.
3. **The main agent's final report**, in the comment layout, marked "not published", when the mode is not chosen yet or neither destination above is usable.

v1 assumes one posting account per issue: have a single GitHub account post the records for an issue.

Records are never written inside the repository or committed. Without permission to comment, the main agent moves to the next destination, reports it once and does not block the delivery.

The main agent never copies role output into a comment: it parses each line, rejects anything outside the reference, and re-serializes the accepted fields. It reads only marker comments posted by its own account, to find the next cycle number, and ignores other comments.

## Deleting records

There is no automatic retention; you decide. In normal operation the agent never edits or deletes earlier comments, but you can ask it to, or do it yourself:

- **Comments:** delete the comments that start with `<!-- process-metrics v1 -->` on the issue (GitHub web interface, or the GitHub API for issue comments).
- **Local file:** delete `$PROCESS_METRICS_DIR/<owner>/<repo>/<n>.jsonl`, or the whole directory.

Deleting a comment does not recall what already left GitHub: notification e-mails sent to the issue's subscribers, webhook deliveries and, on public repositories, public event archives and mirrors.

## Subagent prompts

With the mode `on` or `local`, or not chosen yet, every subagent prompt tied to the issue starts with exactly `issue <repo>#<n> phase=execute`, for example `issue example-repo#12 phase=execute`, or with `issue <repo>#<n> phase=estimate` in the estimation step. The line stays in the local prompt and transcript and never enters a record. Roles that receive it end their report with their own `process-metrics v1` block, with a `finding` line for each listed finding; a role without it, including a Dev working for a supervisor, emits none and its report is unchanged.

## Aggregates

Public aggregates (posts, reports, talks) use data only from your own projects. Client projects stay out of any public number, even when their issues hold records.

## Benchmark

The benchmark conditions B and C run without the instrument (see [the measurement plan](benchmark/measurement-plan.md#the-process-metrics-instrument-in-the-benchmark)); the mechanism that turns it off there is a follow-up.
