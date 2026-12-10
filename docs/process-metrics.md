# Process metrics

The [`process-metrics`](../core/skills/process-metrics/SKILL.md) skill records auditable process data for every task tracked by an issue: each executing role's estimate before implementation, each role invocation with its verdict and check counts, each finding of a reviewer or `qa` with its classification and resolution, and the board moves the main agent makes. The records hold only IDs, closed categories and numbers. The format is defined once in [the v1 record reference](../core/skills/process-metrics/references/records-v1.md); the decision is [ADR 0006](decisions/0006-process-metrics-instrument.md).

This version emits `block` headers, including one planning block per issue, and `estimate`, `points`, `story_points`, `invocation`, `transition`, `finding` and `resolution` records.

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

Record types and their fields, vocabularies and bounds are in [the v1 record reference](../core/skills/process-metrics/references/records-v1.md#record-types): `block` (the header of each published block, with its cycle), `invocation`, `transition`, `finding`, `resolution`, `estimate`, `points` (a voter's story points), `story_points` (the task's) and `estimate_blocked` (which stays in the role's report and is never published).

The `role` of a record also accepts the reviewers generated from a role's source ([decision record 0011](decisions/0011-role-restructure.md)), still in `v1`: `dev-reviewer`, a reviewer role with the review verdicts, findings and estimates, and `architect-reviewer`, which is not a reviewer role and records the verdict `none`, like `architecture-reviewer`. A story has one `dev-reviewer` estimate and vote, covering all its runs (one per review skill). The earlier values stay valid. The readers in this repository (the extractor and the monthly report) accept both, and the report counts the findings of `dev-reviewer` in the `reviewer` origin of M6; the specialized reviewers' row keeps the findings of the reviewers the `dev-reviewer` replaces, recorded before it, and those of the `ux-reviewer`. In local telemetry, a subagent named exactly `dev-reviewer` or `architect-reviewer` is attributed to that role instead of `other` from the next extraction.

### Comparing metrics across the switch to the review pairs

From the merge of issue #144 into `main` (the switch of the `dev` and `architect` pairs, in the release that follows 0.2.0 and listed under Unreleased in `CHANGELOG.md` until then), the team's flow starts the reviewers generated from the `dev` and the `architect` instead of the reviewers they replace, so records and transcripts carry the new names from then on, and the older ones keep the former names. To compare a period before the switch with one after it, read the roles this way:

| Before the switch | After the switch |
| --- | --- |
| `reviewer` | `dev-reviewer`, with the `change-review` skill |
| `security-reviewer`, `privacy-reviewer`, `db-reviewer`, `api-reviewer`, `performance-reviewer` | `dev-reviewer`, one run per review skill (`secure-code-review`, `privacy-review`, `db-review`, `api-review`, `performance-review`) |
| `architecture-reviewer` | `architect-reviewer` |
| `ux-reviewer` | `ux-reviewer`, which still reviews interfaces and estimates when the package lists `ux-review`, until the `ux` pair changes its role |

The records keep the name of the role, never the review skill, so the findings of the specialized reviews are no longer told apart from those of the whole diff: after the switch, M6 shows them in the `reviewer` and `dev-reviewer` row, while its specialized reviewers' row keeps only the earlier records and the `ux-reviewer`. One `dev-reviewer` estimate covers every run of a story, where each specialized reviewer used to estimate its own part, so compare the Reviewer's estimates and efficiencies as one group (`reviewer` plus the specialized reviewers before, `dev-reviewer` after). The seven former names stay valid in `v1` and in the readers for the records already published. An issue whose review straddles the switch reads as such, with the former names in its earlier cycles and `dev-reviewer` after; finish the reviews in progress before you pull the switch. An issue estimated before the switch and reviewed after it has a planning block that names `reviewer` or the specialized reviewers while its review runs as `dev-reviewer`, so it reads `planned_not_run` for the former roles and `unplanned` for `dev-reviewer`: pull before an issue's estimation step or after its review.

From the merge of issue #157 into `main` (the retirement of the reviewer family, in the same release), the seven former agents are no longer installed once the installer runs again, and another AI no longer runs them (`--role` with a former name is a usage error), so only the names of the right-hand column can appear in new records and transcripts. Between the two merges the former agents were still installed, so a role started by name could still record a former name. The records, transcripts and benchmark runs from before keep the former names, which `v1`, the readers and the benchmark's role taxonomy still accept.

What becomes visible with the mode `on`:

- the comments are attributed to the GitHub account that posts them;
- they carry the UTC time of each board move the agent makes (`transition`), including moves before Doing, such as out of Refinement, which can show how long an item waited for your answers;
- in older records, from before the main agent stopped doing Dev work, a declared `duration_min` for that work;
- each role's estimate in minutes, USD equivalent and tokens, who requested the estimation (`requested_by`) and its assumption; blocked estimates are never published;
- each voter's story points for the whole story and the task's story points with how they were decided (`basis`);
- a `scope-change` label, when you approve it (in any mode, `local` included).
- every finding's role, `kind`, `severity` and classification (the test bug details) and its `resolution` with the rejection reason, including open and deferred findings, also those of the security and privacy reviews.

Anyone who can read the issue can read the comments, for example a client. On a public repository that is anyone, so prefer `local` there.

The records measure the process. Combined with the comment attribution they could be used to judge the posting account or the author of the work; they are not meant for evaluating people.

## Findings

With the instrument active, every finding listed by the `dev-reviewer` (formerly the `reviewer` or a specialized reviewer), the `ux-reviewer` or `qa` gets a `finding` line with closed categories only, following [the findings guide](../core/skills/process-metrics/references/findings.md):

- `kind`: `defect` or `improvement`; when in doubt, `defect` if the change is required by an acceptance criterion or a mandatory rule;
- `severity`: `critical`, `high`, `medium` or `low`;
- `test_bug`: `true` only for a defect `qa` finds during Testing against the acceptance criteria, with the criterion (`AC<n>`, omitted when the issue has no numbered criteria or the criterion was missing), its `class` (`main`, `alternative`, `exception`, `scope_requirement` or `scope_implementation`), the `evidence` and a `root_cause_key` (`RC<n>`): test bugs count once per root cause. Preexisting failures, BLOCKED checks, reviewer findings and coverage gaps without wrong behavior are not test bugs.

The main agent renumbers the roles' labels into issue-wide `F<n>` ids and adds a `resolution` for each finding: `applied`, `deferred`, `rejected` (with a `reason`: `wrong`, `out_of_scope` or `not_worth`) or `open`. The block that closes the last cycle leaves every finding with a resolution; a decision taken after that block is not recorded. From cycle 2 on, reviewer and `qa` prompts list the role's earlier findings with their resolution, so a finding still present is cited instead of recorded again. Descriptions and file locations stay in the role's report and never enter a record.

## Estimates

With the mode `on` or `local`, each executing role estimates its own part of the story before anyone implements it, so the actual values can later be compared with the estimates, role by role. The procedure is in [the estimation guide](../core/skills/process-metrics/references/estimation.md):

- **The package.** With the instrument active, the `po` (or the `analyst`) gives each story selected for implementation an estimation package: the story, acceptance criteria marked `[P]` (main path), `[A]` (alternative) or `[E]` (exception), the review skills expected with the reason, whether `qa` applies, dependencies and what is out of scope. It never carries estimates. `qa` copies the marks into its test bugs.
- **The step.** After refinement and before the Dev, the main agent starts each estimator in its own fresh context in a read-only estimation mode: the holder of the Dev role (`dev`, or `devops`), `dev-reviewer` (one estimate for all its runs), the `ux-reviewer` when the package lists `ux-review`, and `qa`. Without a product owner, the Dev first estimates and lists the roles to ask; Each role returns one `estimate` (active AI minutes, USD equivalent and tokens, with cycle 1 as the premise and an optional `assumption` category) with its vote of the whole story in story points (1, 2, 3, 5, 8 or 13) (with a short explanation of the size, which stays in the session and is never recorded or posted), or an `estimate_blocked` with a reason; a story above 13 is blocked as too large. The `architect`, when it ran, votes too. A wide vote is taken once more, and the task's story points are the median of the final votes, the highest when they stay wide, and in a tie the `architect`'s choice or the higher middle value; the effort `auto` of a phase line follows them (see [the toolkit settings](second-ai.md#phase-lines)).
- **The gate.** The item stays in To Do until every requested role has an accepted estimate; a blocked or missing estimate sends the story back to refinement, and every role estimates again. Then the main agent records one planning block per issue (`requested_by` `po` or `dev`) and only then moves the item to Doing. An issue the agent creates for the task starts in To Do. The estimation step adds no board status.
- **After Doing.** No new estimates: rework shows as an overrun. A review skill that joins later runs in one more `dev-reviewer` run, covered by its estimate, and a role that was not estimated runs without one (`unplanned`); an estimated one that never runs is `planned_not_run`. A criterion added, removed or rewritten with another meaning after Doing is a scope change: the agent proposes the `scope-change` label (visible on the issue in any mode; with `local` it says so), applies it only with your agreement, creates the label only if you also agree to that, and the issue leaves the estimate efficiencies when a trusted posting account applied the label: the last `scope-change` label event by a trusted account decides, events by other accounts are ignored, and of an addition and a removal in the same second the addition counts.

A planning comment created after the first move to Doing marks the issue `estimated_late`; without a move to Doing, or when the planning comment was edited, the result is undetermined. The move is the earliest `Doing` event of the board in the issue timeline; only without one, the agent's earliest `doing` transition counts, and then clock skew between the agent and GitHub can mis-flag an issue. This cannot be checked for the local file, nor when the planning block was only proposed because delivery was not authorized. Issues that had already left To Do when the mode was turned on get no retroactive estimate. An explicit "do not estimate" from you in a session skips the step.

## Never collected

Free text, finding descriptions and file locations, code, commands, paths, file names, branch names, commit messages, issue or pull request titles, repository names, e-mail addresses, client names, prompt or response content, secrets, and actual time, tokens or cost declared by an agent, except the declared `duration_min` above. Records hold no names or handles; the comment author is the posting account. The only wall-clock times are the `at` of transitions. Estimates (`estimate`) are predictions, not actual values; actual values come only from local telemetry.

## Where records go

1. **A new comment on the issue**, only with the mode `on`, when delivery is authorized and posting works. Comments carry the marker `<!-- process-metrics v1 -->` followed by a `jsonl` block that starts with its `block` header. Without delivery authorization, the main agent proposes the comment with the commits and publishes nothing.
2. **A local file** `<local directory>/<owner>/<repo>/<n>.jsonl`, with the mode `local`, or with `on` when the comment failed. The local directory is `PROCESS_METRICS_DIR` when it is not empty, otherwise the `- Local directory:` line of the `## Process metrics` section of your [toolkit settings](second-ai.md#settings) file, which the agent reads with `toolkit_settings.py get metrics.dir`; when neither gives a usable directory (any exit status of the reader other than 0, such as 3 when it is set nowhere, 1 when it is not usable and 2 on a usage error, or a reader that cannot run), the records go to the final report, with a single notice. The local directory must be an absolute, existing directory that is not a symlink and lies outside every repository (for example a directory under your home); avoid synced folders. Subdirectories are created with mode 0700 and the file with 0600. The file holds plain JSON lines, each block starting with its header. Local blocks have no trustworthy creation time.
3. **The main agent's final report**, in the comment layout, marked "not published", when the mode is not chosen yet or neither destination above is usable.

v1 assumes one posting account per issue: have a single GitHub account post the records for an issue.

Records are never written inside the repository or committed. Without permission to comment, the main agent moves to the next destination, reports it once and does not block the delivery.

The main agent never copies role output into a comment: it parses each line, rejects anything outside the reference, and re-serializes the accepted fields. It reads only marker comments posted by its own account, to find the next cycle number, and ignores other comments.

## Extracting records

`process-metrics/pm_extract.py` turns the records, and optionally your local Claude Code transcripts, into five CSV files. It runs from a checkout of this repository with Python 3.9+ and no other dependency, is never installed, uses no network and reads only the files you pass. Keep the export, the config and the output outside every Git repository; the extractor refuses paths inside one, and an input or output that is a link.

You need the GitHub CLI (`gh`), authenticated with access to the repository's issues and the `read:project` scope (`gh auth refresh -s read:project`). Without access to a board its events come without a project and never count; the summary shows how many (`board_events_unknown_project`). `gh`'s built-in `--jq` needs no `jq` installation.

**1. Config**, a JSON file of yours, for example `$HOME/.config/process-metrics/config.json` (directory 0700, file 0600):

```json
{"trusted_logins":["octo-user"],"repos":{"example-owner/example-repo":{"alias":"p1","kind":"own","project":"PVT_exampleId","skip_issues":[]}}}
```

- `trusted_logins`: the accounts that post your records. Only their comments, their labels and the issue references they made count, and an empty list is an error.
- `alias`: stands for the repository in the output (`^[a-z0-9][a-z0-9-]{0,31}$`, unique). Make it unique across all your configs and never reuse it for another repository, not even after removing the first: `--previous` knows a repository only by its alias, and a reused one would mix two projects without an error. Pick a meaningless one, such as `p1`; one equal to the sanitized name of a configured repository or owner, or to a trusted login, is refused.
- `kind`: `own` or `client`.
- `project` (optional): the node id of the board whose events count, from `gh project list --owner OWNER --format json` (the `id` field, `PVT_...`). Project numbers are not used: two owners can have the same one. Without it, an issue's board events count only when all of them come from one project.
- `skip_issues` (optional): numbers of issues that are not read and get no row, also when they have a local file. The summary counts them (`issues_skipped`).
- `escaped_tracking_since` (optional): the date (`YYYY-MM-DD`, UTC, for example `"escaped_tracking_since":"2026-12-01"`) since when you label the escaped defects of this repository (see [Escaped defects](#escaped-defects)). Set it when the `escaped-defect` label exists and you use it; until then leave it out, so that "nobody was labelling" is never read as "no defect escaped".

The config is the key that links the aliases back to repositories and accounts: keep it private and never next to the CSV files.

A subagent prompt names a repository without its owner, so two configured repositories whose sanitized names are equal (two owners' `api`, or `my.app` and `my-app`) leave the transcripts of both unlinked (`ambiguous_repository`): put them in separate runs, each with its own config.

**2. Export and extract** every repository of the config in one run. Replace the repositories in the first `for` list, the project directories in the second one (see [Local telemetry](#local-telemetry); remove that loop if you do not want it) and the checkout path (bash or zsh). For another config, such as a client's, change `config` and `out` together, with its repositories, project directories and `local_dir`: the earlier `invocations.csv` is taken from `out`. The output goes to a directory of its own, and the exports are removed whether or not the extraction works:

```bash
(
  umask 077
  work="$(mktemp -d)" || exit 1
  trap 'find "$work" -type f -name "export-*.jsonl" -delete; rmdir "$work"' EXIT
  trap 'exit 1' HUP INT TERM
  config="$HOME/.config/process-metrics/config.json"
  out="$HOME/process-metrics-csv"
  local_dir="${PROCESS_METRICS_DIR:-$(python3 -I -S -B "/path/to/ifdev-agent-team/settings/toolkit_settings.py" get metrics.dir)}"
  [ -n "$local_dir" ] || exit 1
  set --
  n=0
  for repository in "OWNER/REPO" "OWNER/OTHER-REPO"; do
    n=$((n + 1))
    set -- "$@" --export "$work/export-$n.jsonl"
    gh api graphql --paginate -f o="${repository%/*}" -f r="${repository#*/}" -f query='query($o:String!,$r:String!,$endCursor:String){repository(owner:$o,name:$r){nameWithOwner issues(first:50,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{number createdAt closedAt stateReason comments(first:100){pageInfo{hasNextPage} nodes{databaseId createdAt lastEditedAt author{__typename login} body}} timelineItems(first:100,itemTypes:[PROJECT_V2_ITEM_STATUS_CHANGED_EVENT,LABELED_EVENT,UNLABELED_EVENT]){pageInfo{hasNextPage} nodes{__typename ... on ProjectV2ItemStatusChangedEvent{createdAt status project{id}} ... on LabeledEvent{createdAt label{name} actor{__typename login}} ... on UnlabeledEvent{createdAt label{name} actor{__typename login}}}} references:timelineItems(first:100,itemTypes:[CROSS_REFERENCED_EVENT]){pageInfo{hasNextPage} nodes{__typename ... on CrossReferencedEvent{createdAt isCrossRepository actor{__typename login} source{__typename ... on Issue{number}}}}}}}}}' --jq '(.data.repository.issues.nodes[]?.comments.nodes[]? | select((.body | type) == "string" and (.body | startswith("<!-- process-metrics v1 -->") | not)) | .body) |= "" | del(.data.repository.issues.nodes[]?.references.nodes[]? | select(.isCrossRepository? == true or .source?.__typename? == "PullRequest"))' > "$work/export-$n.jsonl" || exit 1
  done
  for slug in "PROJECT-SLUG" "WORKTREE-SLUG"; do
    set -- "$@" --transcripts "$HOME/.claude/projects/$slug"
  done
  if [ -f "$out/invocations.csv" ]; then
    set -- "$@" --previous "$out/invocations.csv"
  fi
  python3 "/path/to/ifdev-agent-team/process-metrics/pm_extract.py" "$@" --config "$config" --out "$out" --local-dir "$local_dir"
)
```

Each run replaces the five CSV files in `--out`, so a run with one repository drops the rows of the others: pass one `--export` per repository in the same run, or use another `--out`. That includes the measured rows whose transcripts are gone: a run on the same `--out` without `--previous` loses them, and one without `--transcripts` and `--previous` leaves `invocations.csv` with its header only. Keep a private copy of `invocations.csv` if you cannot afford to lose it, and remember it when you delete data (see [Deleting records](#deleting-records)).

The export is one JSON page per line. It asks for no title, no issue body, no URL and, of an issue that mentions another, only its number, and the `--jq` filter blanks the body of every comment that does not start with the records' marker, so ordinary comments do not reach the disk; it also drops the mentions made by pull requests and from other repositories. The export still holds the logins of those who commented, labelled an issue or mentioned it in another issue of the repository, label names, the numbers of those issues and the bodies of marker comments by anyone. When GitHub answers with GraphQL errors, `gh` may print that page unfiltered; the command then fails and the file is removed. Treat the export as confidential and do not keep copies. Set `TMPDIR` if your temporary directory is inside a repository or synced.

`local_dir` is `PROCESS_METRICS_DIR` when it is not empty, otherwise the `metrics.dir` of your toolkit settings; when neither gives one, the command stops before exporting anything. `--local-dir` is optional; remove it and the two `local_dir` lines when you have no local files. Use it with the exports of all of its repositories: an issue of a repository without an export still gets rows, with its board, labels and closing unknown, and the summary counts those repositories (`local_repositories_without_export`). `--local-dir` must hold only files of repositories in the config, so it mixes every repository in it into the run: keep a separate local directory (`local_dir`) and run (config and `--out`) for each client.

Every input is checked before anything is written. The same inputs give byte-identical files, with mode 0600. Exit status:

| Status | Meaning |
| --- | --- |
| 0 | Files written; rejected record lines are counted in the summary and do not change the status. |
| 2 | Wrong usage or an input problem; nothing written (or, with `out: not_writable`, not every file). |
| 3 | Internal error, shown by its type only. |

An input error names only the file role, an ordinal and a category, such as `export 1: issue 3: nested_page_incomplete`. The issue ordinal follows the order of the issues in the export, not their numbers, and the local file ordinal follows the sorted paths. Common cases:

- `nested_page_incomplete`: the issue has more than 100 comments, more than 100 board and label events or more than 100 references from issues and pull requests, and reading part of them would give wrong results. A smaller page does not help: list the affected issues with the command below, add their numbers to `skip_issues` (they leave the dataset) and run again. Mentions by pull requests and from other repositories fill the 100 references too. Before you skip an issue, copy `invocations.csv`: skipping also drops the rows that `--previous` keeps. Skipping can also change the links of [escaped defects](#escaped-defects).
- `incomplete_pages` or `graphql_errors`: the export stopped before the end; export again.
- `missing_field` of an `export`: it lacks a field, most often because it was made with an earlier version of the command: copy the command again and export again. An issue that still fails with `missing_field` or `invalid_field` after a fresh export goes in `skip_issues`, with the same care.
- `unmapped_repository` or `unconfigured_repository`: an export or a local file of a repository that is not in the config.

This command writes no file and prints only the numbers of the issues that cause `nested_page_incomplete`:

```bash
gh api graphql --paginate -f o="OWNER" -f r="REPO" -f query='query($o:String!,$r:String!,$endCursor:String){repository(owner:$o,name:$r){issues(first:50,after:$endCursor){pageInfo{hasNextPage endCursor} nodes{number comments(first:100){pageInfo{hasNextPage}} timelineItems(first:100,itemTypes:[PROJECT_V2_ITEM_STATUS_CHANGED_EVENT,LABELED_EVENT,UNLABELED_EVENT]){pageInfo{hasNextPage}} references:timelineItems(first:100,itemTypes:[CROSS_REFERENCED_EVENT]){pageInfo{hasNextPage}}}}}}' --jq '.data.repository.issues.nodes[] | select(.comments.pageInfo.hasNextPage or .timelineItems.pageInfo.hasNextPage or .references.pageInfo.hasNextPage) | .number'
```

| File | One row per |
| --- | --- |
| `issues.csv` | exported issue, or issue that has only a local file |
| `role_effort.csv` | `repo_alias`, `issue_number`, `role`, `cycle` and `phase` (this is its key) |
| `findings.csv` | valid finding |
| `escaped_defects.csv` | exported issue labelled `escaped-defect` (key: `repo_alias` and `issue_number`) |
| `invocations.csv` | invocation found in the local transcripts (header only without `--transcripts` and `--previous`) |

How to read them:

- An **empty cell is unknown**, never zero. The quality counts and `invocations` of `issues.csv` are empty for an issue without a cycle block; `scope_change` is empty for one that is not in the export.
- `first_to_homologation_at` is the first entry to To Homologation and `last_to_homologation_at` the last one, after the returns. Each looks at the board's events and, only without any, at the agent's transitions (lowest cycle first for the first entry, highest for the last).
- `first_doing_source`, `first_to_homologation_source` and `last_to_homologation_source` say whether the board or the agent's transition (`board`, `transition`) gave the time.
- `estimate_before_doing` is empty without planning, for a local or edited planning block and without a move to Doing. `eff_eligible` is true only for a planned issue without a known scope change whose estimates came first, or whose planning block is local (its time cannot be checked).
- `closed_reason` is `completed`, `not_planned` or `duplicate`, and empty for an open issue or when GitHub gives none.
- `escaped_tracked` is true when the first entry to To Homologation was on or after 00:00:00Z of the repository's `escaped_tracking_since`, and false when it was earlier or the config has no date. It is empty without that entry and for an issue that is not in the export.
- `cycles` is the highest cycle header, not the number of blocks. `records_rejected` also counts repeated findings, orphan resolutions and every line of a block without a valid header; duplicate blocks are counted only in `blocks_duplicate`.
- `coverage` is valid lines ÷ (valid + rejected lines) of the kept blocks, headers excluded; a block without a valid header is not kept, so it lowers no coverage. Invocations that published no block are not visible here.
- `comments_edited` counts the trusted marker comments that were edited, the malformed ones included.
- In `role_effort.csv`, `estimate_*` and `eff_*` are on one `execution` row per estimated role, its estimate row: the role's first cycle known from the records or the transcripts or, when no cycle is known, its row with an empty `cycle`. So a transcript can move the estimate to an earlier cycle and turn `planned_not_run` into `planned`, and an estimator that ran only in a transcript is `unplanned`, but a role never has two estimate rows. When a `dev` estimate is matched by a `devops` run (or the reverse), its `planned` is `planned`.
- A row with an empty `cycle` holds executions whose cycle cannot be told, an estimated role without a run, or, with `phase` `estimation`, the actuals of the estimation step. There is one `estimation` row per role, without estimates, and no efficiency counts it.
- `source` says where a row's actuals come from: `transcript`; `declared`, only `active_min`, when the main agent did all the Dev work of the row; or `none`. A row with both kinds is `transcript`, sums only the subagents and has `invocations_by_main` above 0. Without `--transcripts` and `--previous`, only the declared values exist and `invocations_transcript` is empty.
- `invocations` counts the records and `invocations_transcript` the measured invocations; partial sums are shown as they are, so compare the two. `checks_run` and `checks_blocked` are the sums over the same records, Dev work by the main agent included, and empty on a row without records.
- `eff_time`, `eff_cost` and `eff_tokens` are all the execution actuals of the role (of `dev` and `devops` together, when they are one unit) in every cycle ÷ its estimate, of eligible issues only. They are empty when there are fewer transcripts than records of subagents, when a transcript is `incomplete` or when a value is unknown. With Dev work by the main agent, `eff_time` adds its declared time, and `eff_cost` and `eff_tokens` are empty.
- `eff_tokens` uses input, cache creation and output tokens, as the estimates do; `tokens_total` also has the cache reads, so never divide it by `estimate_tokens`. `eff_time` × `estimate_min` is the total of the measured and the declared minutes: when the main agent did part of the work, it is more than the sum of the `active_min` of the role's rows, which leave the declared part out of `transcript` rows. `eff_cost` may be biased upward: the actual cost includes cache reads, and the estimates do not say whether theirs does.
- `invocations_missing` in the summary is the shortfall of transcripts per issue and role, while the efficiencies compare `dev` and `devops` together when they are one unit: a `dev` record whose only transcript is of a `devops` counts as missing and still has its efficiencies.

### Escaped defects

An escaped defect is one found after the work reached To Homologation. Opening an issue for it is not enough: label that issue `escaped-defect` and mention in it the issue it escaped from, for example `Refs #12`. The label and the mention must be by an account in `trusted_logins`; the mention may be in the body or in a comment, in the same repository. GitHub records it as a cross-reference on the mentioned issue, and the extractor reads only that event, never the text.

`escaped_defects.csv` has one row per labelled issue, with its creation time in `opened_at`. The last `escaped-defect` label event by a trusted account decides (the case of the name does not matter; of an addition and a removal in the same second, the addition counts): remove the label to take a defect out. A closed duplicate still counts until you remove its label. `link` says whether the origin is known; only `linked` fills `origin_issue_number`:

| `link` | Of the mentioned issues in the same run's export |
| --- | --- |
| `linked` | exactly one had reached To Homologation (first entry) when the defect was opened |
| `ambiguous_origin` | two or more had |
| `before_homologation` | none had, but at least one did later |
| `no_origin` | none ever did, or there is no such mention |

- Any trusted mention counts, not only `Refs`, and a later one can change the link: mention other delivered issues in a defect issue only when you must. Mentions by pull requests, from other repositories or by untrusted accounts, bots and deleted accounts never link, and neither does an issue in `skip_issues` or one that has only a local file.
- The label and the mention are visible to anyone who can read the issue, in any mode (also `local`), and stay in its timeline.
- If an account outside the list was the first to mention the origin in the defect issue, a later mention there by a trusted one may add nothing: GitHub was observed to keep one event per pair of issues. Open your own defect issue and mention the origin there.
- To correct a wrong link, remove the label and open a new defect issue that mentions only the right origin: removing a mention may not remove its event. Its `opened_at` is then the creation time of the new issue. Do not use `skip_issues` for it: with a candidate origin skipped, `ambiguous_origin` can turn into `linked` to the other one.
- Mentions must come from the defect issue: a mention of it in the origin does not link.
- The summary counts the rows of each link (`escaped_linked`, `escaped_ambiguous_origin`, `escaped_before_homologation`, `escaped_no_origin`) and the issues that have the label only by an account outside the list (`escaped_labels_untrusted`), which get no row.
- No rows can mean that none was labelled: read it together with `escaped_tracked`.

### Local telemetry

With `--transcripts`, the extractor measures the subagents of Claude Code from the transcripts that it keeps on your machine: active time, tokens and **API-equivalent USD** (the tokens at the prices of `benchmark/prices.csv`, not what a subscription charges). Nothing is discovered and nothing leaves the machine: only the directories you name are read.

- **Finding the directory.** Claude Code has one directory per project in `$HOME/.claude/projects` (or in `$CLAUDE_CONFIG_DIR/projects`), named after the absolute path with every character other than letters and digits replaced by `-`: `/work/my.app` is `-work-my-app`. Each worktree and each subdirectory where you started a session has its own: list the names there and pass `--transcripts` once for each one of the repositories of the config. A client's directories go in that client's own run. A directory that is missing, a link or repeated stops the run.
- **When.** Run while no session of these projects is active: a transcript that is still being written cannot be told from a finished one.
- **What is read.** Every `<session>/subagents/agent-*.jsonl` and its `.meta.json`; never the main agent's transcript or other files. Each line is parsed whole in memory, and only these fields of it are used: `type`, `timestamp`, `permissionDecision.source`, `message.id`, `message.model`, the token counts of `message.usage` and, for user messages, `isMeta`, `origin.kind` and the first line of the first prompt (the first two of a resume), of which only `issue <repo>#<n> phase=...` is kept. From the meta file only `agentType` is used. A skipped line may have been the first prompt, so after one only a resume links the transcript. Links, special files, files over 1 GiB and unreadable files are skipped and counted.
- **First run and `--previous`.** Claude Code deletes old transcripts (after about 30 days by default; its `cleanupPeriodDays` setting). `--previous FILE` names the `invocations.csv` of your last extraction and keeps its linked rows whose transcript is gone, with their stored numbers; a transcript that still exists replaces its row, or removes it when it is now a copy (see the limitations). On the first run there is no file yet, so there is no `--previous`: the command above adds it from the second run on, taking the file of the same `--out` before it is replaced. Run at least once a month. It belongs to the same config: never pass the file of another one. It must be a regular file outside every Git repository, as the extractor wrote it; a missing or changed file is an error, so nothing is lost silently. Unlinked rows are not kept, and rows of an issue now in `skip_issues` are dropped and counted.
- **`--idle-cap-seconds`** (300 by default): a longer interval between two lines is idle time as a whole. An interval of any length that ends in a tool use you approved by hand is human wait. Both are left out of `active_min` and shown in `idle_min` and `human_wait_min`.
- **`--price-table-version`**: a version of the price table (default: the latest).

`process-metrics: off`, or a session where you asked for no metrics, does **not** exclude a transcript: a directory you name is read whole. A prompt sent without the line adds only unlinked rows (`no_line`), as do your own experiments and other work in the same directory. Prompts sent before you turned the mode off or asked for no metrics, or while no mode was chosen, carry it and are linked. To leave work out, add its issue to `skip_issues` or do not pass its directory. Unlinked rows must never feed a public number.

Each transcript gives one invocation, plus one per resume whose message carries the line again. Columns of `invocations.csv`:

| Column | Meaning |
| --- | --- |
| `link` | `linked`; `issue_not_loaded` (an issue in no export or local file); or, without an issue, `no_line`, `unconfigured_repository` or `ambiguous_repository` |
| `role`, `phase` | the subagent type (`other` outside the team's roles); `estimation` or `execution`, empty without an issue |
| `cycle` | of an execution: the first cycle whose last recorded board move is after the start; empty when the blocks do not tell |
| `started_at`, `ended_at` | UTC, empty without an issue; the start has milliseconds, since it tells the rows of `--previous` apart, and the end is cut to the second |
| `active_min`, `human_wait_min`, `idle_min`, `idle_cap_s` | the time and the cap used |
| `tokens_*`, `cost_usd_eq`, `price_table_version` | tokens by type and API-equivalent USD; the cost is empty when a model has no price |
| `model_id`, `models` | the only model when the price table has it, otherwise `other`, and empty with several; how many models used tokens |
| `tool`, `toolkit_sha` | `claude-code`; empty for now |
| `incomplete` | the transcript has malformed or truncated lines, or lines that lost their time or message id, or some of its messages are counted in another transcript |

Using `invocations.csv` with the other files:

- Join only `linked` rows: to `role_effort.csv` on `repo_alias`, `issue_number`, `role`, `cycle` and `phase` (an empty cycle equals an empty cycle), many to one, and to `issues.csv` on `repo_alias` and `issue_number`. An `issue_not_loaded` row has no match. Do not add up the two files: `role_effort.csv` already sums these rows.
- With `--previous`, a file can mix `price_table_version` and `idle_cap_s` values: kept rows have the ones of their own run, and `role_effort.csv` sums them without showing it. Before comparing costs or times, check that each column has one value, or group by it. To measure again with one version and cap, the transcripts must still exist.

The summary counts what was read, skipped, unlinked, unpriced, incomplete and missing. Many `invocations_no_line` after an update of Claude Code usually mean that its undocumented format changed, the wrapper line of resumed subagents included.

Limitations:

- The main agent is not measured, so totals leave out the orchestration and the Dev work it did itself. Codex transcripts are not read: those roles stay `none` and count in `invocations_missing`.
- A role that waits for a nested subagent overlaps it: active minutes are effort, not wall clock. A nested subagent belongs to an issue only through its own line.
- A forked subagent has no line of its own and stays unlinked until a resume carries one. A message copied to several transcripts counts once: first in the invocations with a line, in path order, and only then in those without one, so a fork never takes a message of a linked invocation that still exists. An invocation whose messages are all copies has no row and is counted (`invocations_repeated_across_transcripts`). One with some copies is `incomplete` and keeps its whole time, so its `active_min` may overlap another row's; it counts in `invocations_transcript`, so `invocations_missing` may be understated, but the efficiencies of its role stay empty. Between two copies that both carry the line, the first by path counts, whichever is the original. When the transcript that counts a message is deleted, a surviving copy may count it again next to the kept row, since no message id is stored. An invocation without any message cannot be told from a copy and counts.
- Roles that run before the first cycle (`analyst`, `architect`, `architect-reviewer`, and `architecture-reviewer` in records written before the reviewer family was retired) count in cycle 1. A cycle without a board move in its block leaves later starts without a cycle. A wrong issue number in a prompt attributes the work to the wrong issue and cannot be detected.
- Deleting a subagent's `.meta.json` turns its role into `other`, so with `--previous` both rows stay.
- One cache-write price (5 minutes) and no tiered prices, as in the benchmark.
- Renaming an alias in the config makes `--previous` fail until you rename it in that file too.

The CSV files hold aliases, IDs, closed categories, timestamps and numbers, never names, logins, titles or text. They are **pseudonymous, not anonymous**: on a public repository the issue numbers and timestamps (the starts in `invocations.csv` to the millisecond) are enough to find the repository (a defect's `opened_at` is its public creation time), and the config reverses the aliases. Do not commit or publish them, least of all those of client projects; the [monthly report](#monthly-report) is internal too, and a public one (#105) should drop or coarsen the issue numbers and timestamps. Like the records, they are not meant for evaluating people.

## Monthly report

`process-metrics/pm_report.py` turns the five CSV files of **one** extraction into a Markdown report of one month, internal, in English (`report-YYYY-MM.en.md`) and in Portuguese (`report-YYYY-MM.pt-BR.md`). Both files have the same numbers: the result is computed once and rendered twice. It runs from a checkout with Python 3.9+, is never installed and uses no network, clock or model. It reads only those files and `benchmark/prices.csv`: never the config, an export or a transcript.

```bash
python3 "/path/to/ifdev-agent-team/process-metrics/pm_report.py" --input "$HOME/process-metrics-csv" --out "$HOME/process-metrics-csv" --month 2026-11 --as-of 2026-12-31
```

- `--input` and `--out`: existing directories outside every Git repository, not links; they may be the same. The files are written with mode 0600 and replaced on each run.
- `--month`: the month (UTC) to detail. `--as-of`: the UTC day of the export, since the CSV files carry none. It decides whether the month is in progress and whether M1 is mature, so give the real day: one in the future cannot be detected, and one before a homologation, closing or defect of the data stops the run (`as_of_before_data`).
- `--seed` (84 by default, an integer from 0): of the bootstrap intervals. The same inputs and seed give byte-identical files, and another seed changes only the intervals.

Exit statuses are those of the extractor: 2 for wrong usage or an input problem, with nothing written (or, with `out: not_writable`, not every file), and 3 for an internal error. An input error names only the file, a row ordinal and a category. The files must be exactly as the **current** extractor writes them: a file with an earlier header or an edited cell is refused (`invalid_header_or_row`, `invalid_value`), and so are a repeated key (`duplicate_key`), an empty cell that the extractor always fills (`missing_value`), a model or a price version that is not in `benchmark/prices.csv` (`unknown_model`, `unknown_price_table_version`) and files that do not match each other (`missing_issue`, `findings_mismatch`, `link_mismatch`, or `runs_mismatch` when the linked rows of `invocations.csv` are not the ones that `role_effort.csv` counts), as those of different extractions usually do not. Not every mix can be detected. Extract again instead of editing.

Time grows with the issues and the rows: about 1 second for a month with a dozen issues, and half a minute for 200 (measured once, on one machine).

How to read it:

- **Unit and month.** The unit is the issue, never the invocation or the finding. An issue is in the month of its **first** entry to To Homologation, with all its work, whatever its dates. Open issues count; canceled ones do not.
- **Series.** Every row of a metric shows model, tool, toolkit version, price table version and idle cap. Rows with different values are never pooled, so few issues can give many rows with N = 1. The toolkit version is `unknown` for now. Quality and lead time show `n/a` for the last two, which do not change them. `several` is an issue with more than one model in an invocation, `none` one without tokens and `unmeasured` one without linked transcripts; `+` joins the values of one issue.
- **Small N.** With N = 1 only the value is shown; a median from 2, quartiles (P25–P75) from 4 and the 95% interval (percentile bootstrap over issues) from 5; below 20 the row is marked as descriptive only. `n/a` is unknown or not computable, and `0` is a true zero. With real data, a first report that is mostly `n/a` is the correct one.
- **Efficiencies** are actual ÷ estimate: 1 as estimated, above 1 an overrun. An issue's efficiency is over the estimated roles that ran; if one of them has an unknown axis, the issue's axis is unknown. `planned_not_run` roles are on neither side. Dev work by the main agent has only a declared time, so the issue leaves the three axes and the time has a table of its own.
- **Effort and planning** use only issues measured completely (planning shares have the series of the estimation and the execution together); the others are counted by the first reason (`no_telemetry`, `nothing_ran`, `dev_by_main`, `missing_transcripts`, `incomplete_transcripts` of an execution; an incomplete estimation run takes the issue out of the planning cost only). The shares are of the measured subagent effort: the main agent and Codex are not measured.
- **M1 and M4** are always on the same row. M1 counts the [escaped defects](#escaped-defects) opened within 30 days (30 × 24 hours, inclusive) after the first entry to To Homologation, over the issues with recorded QA that are exported and `escaped_tracked`; without any, it is `n/a (not tracked)`, never 0. Until every issue of the month had its 30 days, the table is marked as immature and the month is not in the trend.
- **Guardrails** stand by what they watch: G-P1 marks a fall of M4 with a rise of M1 between two consecutive mature months of one series; G-P2 is the API-equivalent USD per issue; G-P3 the blocked checks; G-P4 the findings of reviewers rejected as wrong, without those of `qa`; G-P5 the valid share of the record lines, below 90% of which the declared metrics are marked as incomplete. G-P5 also counts the lines of blocks without a valid header, so it can be lower than `coverage`.
- **Flow.** The approval wait is a lower bound: only the manual tool approvals inside subagents. The time outside subagents mixes human time, queue and the main agent.
- **Trend.** Months up to `--month`; each block is one series without another in between.

Counters (the names are the same in both languages):

| Counter | Counts |
| --- | --- |
| `canceled`, `no_homologation_date`, `other_month`, `cohort` | every row of `issues.csv`, once |
| `open_issues`, `invocations_unpriced`, `invocations_incomplete` | issues of the month still open; their linked invocations (estimation included) without a cost or incomplete |
| `linked`, `issue_not_loaded`, `no_line`, `unconfigured_repository`, `ambiguous_repository` | every row of `invocations.csv`, once (see [Local telemetry](#local-telemetry)) |
| `comments_malformed`, `comments_edited`, `blocks_conflict` | the sums of these columns of `issues.csv`, of the issues of the month |
| `no_planning`, `estimated_late`, `scope_change`, `order_undetermined`, `eligible` | every issue of the month, once |
| `order_not_checkable`, `scope_unknown` | eligible issues with a local planning block, or without an export |
| `nothing_ran`, `dev_by_main` | eligible issues without any efficiency |
| `unmeasured`, `missing_cost`, `missing_tokens` | of the other eligible issues, those with an unknown time, cost or token efficiency; one issue can be in all three |
| `zero_estimate` | issues with an estimate written as 0, whose axis is unknown |
| `zero_ratio` | efficiencies equal to 0 in the rows per issue and per role; they leave the geometric mean of their row unknown |
| `planned_not_run`, `unplanned` | issues per role, of the planned issues |
| `unpriced`, `effort_unknown` | completely measured issues without a cost; rows of work without a measured or declared time |
| `planning_measured`, `planning_partly_measured` | planned issues in the planning cost, or not |
| `no_cycle_block`, `qa_applicable`, `qa_not_recorded`, `without_qa` | every issue of the month, once; only `qa_applicable` is in M4 |
| `not_exported`, `not_tracked` | `qa_applicable` issues that are not in M1 |
| `no_origin`, `ambiguous_origin` and, without an origin, `before_homologation` | defects by the month they were opened in: they belong to no other |
| `origin_outside_cohort`, `origin_without_qa`, `origin_not_exported`, `origin_not_tracked`, `before_homologation`, `after_window`, `counted` | every linked defect of the files, once; the first includes the origins of other months |
| `findings_without_invocation` | findings whose role recorded no invocation in the issue: they are in no M6b or G-P4, and in M6 and M7 only when another role of the group recorded one (M6: `reviewer` or `dev-reviewer`, any specialized reviewer, or `qa`; M7: any reviewer role, specialized or not) |
| `class_conflict`, `qa_other_defects` | root causes with more than one class; `qa` defects that are not test bugs |
| `undecided` | findings without a resolution, or `open`, left out of the share of their row |
| `executions_without_record` | transcripts without a record, an upper bound, since a resume counts too |
| `no_doing`, `negative_lead`, `mixed_clock`, `no_interval` | issues without a lead time; with GitHub's and the agent's clock mixed; without a time of an invocation |

The report is internal: do not commit, publish or share it. It has aliases and issue numbers, so it is pseudonymous like the CSV files, and a row with N = 1 is one identifiable issue, with its time, its cost and its findings, open security and privacy ones included. A report that mixes projects must not go to any one client. The public version is #105. Issues in `skip_issues` are invisible in it, and it has no control group, so it never says that the toolkit causes a result. It is not meant for evaluating people and not valid for evaluating people: with one developer, the approval wait and the lead time are about that person.

## Deleting records

There is no automatic retention; you decide. In normal operation the agent never edits or deletes earlier comments, but you can ask it to, or do it yourself:

- **Comments:** delete the comments that start with `<!-- process-metrics v1 -->` on the issue (GitHub web interface, or the GitHub API for issue comments).
- **Extraction files:** deleting a comment or a local file leaves its copy in the CSV files and in any export you kept: extract again (the files are replaced) or delete them. The same goes for the `escaped-defect` label: the row leaves `escaped_defects.csv` with the next extraction. Removing the label does not erase its history or the mention from the issue timeline. The documented command removes its exports; delete any other one, since it names the accounts that commented on, labelled or mentioned the issues. The extractor never copies or deletes a transcript. Delete the five CSV files when you no longer need them, and the config with them. The monthly reports (`report-YYYY-MM.*.md`) are copies of those numbers, with aliases and issue numbers: after removing data, every report written from an extraction that had it must be written again or deleted, of any month, since the trend repeats earlier months and the funnel, link and defect counters cover all the files. A run that stops leaves the earlier reports in place.
- **Measured rows:** `--previous` keeps them without a time limit, and deleting a transcript, a comment or an issue does not remove them. Add the issue to `skip_issues` and extract again: that is the durable way, since it also drops rows that come back from a transcript or a private copy. Lines deleted from `invocations.csv` by hand (in a text editor; a spreadsheet rewrites the cells, and the file is then refused) come back from both. Delete or clean every private copy too. `issue_not_loaded` rows are kept as well, so an issue removed from the export still has its rows. After removing a repository from the config, the extraction stops with `unconfigured_alias` until you delete its lines from the file.
- **Local file:** delete `<local directory>/<owner>/<repo>/<n>.jsonl` (`PROCESS_METRICS_DIR`, or else the `metrics.dir` of your toolkit settings), or the whole directory.

Deleting a comment does not recall what already left GitHub: notification e-mails sent to the issue's subscribers, webhook deliveries and, on public repositories, public event archives and mirrors.

## Subagent prompts

With the mode `on` or `local`, or not chosen yet, every subagent prompt tied to the issue starts with exactly `issue <repo>#<n> phase=execute`, for example `issue example-repo#12 phase=execute`, or with `issue <repo>#<n> phase=estimate` in the estimation step. The line stays in the local prompt and transcript and never enters a record; the extractor reads it there, only when you pass the directory with `--transcripts`, and writes the alias instead of the repository. Roles that receive it end their report with their own `process-metrics v1` block, with a `finding` line for each listed finding; a role without it, including a Dev working for a supervisor, emits none and its report is unchanged.

## Aggregates

Public aggregates (posts, reports, talks) use data only from your own projects. Client projects stay out of any public number, even when their issues hold records, and so do the unlinked rows of `invocations.csv`, whose project is unknown.

## Benchmark

The benchmark conditions B and C run without the instrument (see [the measurement plan](benchmark/measurement-plan.md#the-process-metrics-instrument-in-the-benchmark)); the mechanism that turns it off there is a follow-up.
