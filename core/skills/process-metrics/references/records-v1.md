# process-metrics v1 records

The single source of the `process-metrics v1` format. Published blocks (issue comments, the local file and the final report) start with a `block` header; issue comments are also marked with `<!-- process-metrics v1 -->`. A role's report holds only its own records, fenced as `process-metrics v1`, without a header: the main agent adds the header when it publishes. When and how roles estimate is in [the estimation guide](estimation.md).

## Common rules

- UTF-8 text, one flat JSON object per line; key order is irrelevant. Blank lines are ignored.
- The key `rec` is required and names the record type. Keys not listed for the type are forbidden, and a line with a duplicate key is rejected.
- No nested objects or arrays. An optional field that does not apply is omitted, never `null`.
- Strings take only a value from a closed vocabulary below, an ID matching its pattern or a timestamp. A line containing a backslash is rejected (no `\u` or other escapes).
- Numbers are standard JSON numbers only: no `NaN` or `Infinity`. Integer fields have no fraction or exponent; `estimate_min`, `estimate_usd_eq` and `duration_min` may be decimal. Booleans are JSON `true` or `false`.
- `points`, wherever it appears (`points`, `story_points`), is an integer of the story point scale: 1, 2, 3, 5, 8 or 13.
- `cycle`, wherever it appears (`block`, `invocation`, `finding`), is an integer from 1 to 1000.
- Timestamps are UTC, `YYYY-MM-DDTHH:MM:SSZ`, from the system clock.
- The issue is implicit in the location (its comment or the local file name): there is no `issue` key, so no repository name ever enters a record.

## Vocabularies

- `role`: `main`, `po`, `metrics-analyst`, `analyst`, `architect`, `architect-reviewer`, `architecture-reviewer`, `ux`, `designer`, `debugger`, `dev`, `dev-reviewer`, `devops`, `tech-writer`, `reviewer`, `ux-reviewer`, `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer`, `qa`, `other`.
  `reviewer`, `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer` and `architecture-reviewer` appear only in records written before the reviewer family was retired; new records use `dev-reviewer` and `architect-reviewer` instead.
- `status`: `backlog`, `refinement`, `to_do`, `doing`, `review`, `to_tests`, `testing`, `to_homologation`, `homologation`, `to_deploy`, `done`, `canceled`.
- `verdict`, by role:
  - `qa`: `ready`, `ready_with_risks`, `not_ready`;
  - `dev`, `devops`, `tech-writer`: `complete`, `partial`, `blocked`;
  - `dev-reviewer`, `ux-reviewer` and, only in records written before the reviewer family was retired, `reviewer`, `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer`: `findings`, `no_findings`;
  - every other role: `none`.

  `architect-reviewer` is not a reviewer role: like `architecture-reviewer` in earlier records, it records the verdict `none` and never a `finding`, `estimate`, `estimate_blocked` or `points` line.

  A `dev` delivery invocation counts in the cycle QA approved: `complete` when its result is `green`, `no checks` or a proposal without delivery authorization; `partial` for a reached limit, `checks not registered`, a failure that does not come from the change or a failure from the change that is not trivial; `blocked` for any `blocked` result (a failed push or authentication, a branch or pull request that does not match the hand-off, or an unaccounted change).
- `kind`, by record type:
  - `block`: `planning`, `cycle`;
  - `finding`: `defect`, `improvement`.
- `source`: `declared`.
- `severity`: `critical`, `high`, `medium`, `low`.
- `class`: `main`, `alternative`, `exception`, `scope_requirement`, `scope_implementation`.
- `criterion_type`: `main`, `alternative`, `exception`.
- `evidence`: `failing_test`, `failing_check`, `reproduction`.
- `classified_by`: `qa`.
- `resolution`: `applied`, `deferred`, `rejected`, `open`. `applied`: decided to change in this issue; `deferred`: turned into a proposed or created follow-up; `rejected`: refused by the main agent or the user; `open`: no decision yet.
- `reason`: `wrong`, `out_of_scope`, `not_worth`. `wrong`: the finding is incorrect; `out_of_scope`: valid but outside this issue, with no follow-up; `not_worth`: valid, but the cost exceeds the benefit.
- `requested_by`: `po`, `dev`. `po`: the product owner's estimation package fed the estimation step; `dev`: any other path, including an analyst package without a product owner. It names the path, not who sent the prompts.
- `assumption`: `assumes_existing_tests`, `assumes_reuse`, `assumes_checks_blocked`, `assumes_unfamiliar_area`. The main premise behind an estimate, besides cycle 1 without rework, which every estimate assumes: `assumes_existing_tests`, the existing tests already cover most of the change; `assumes_reuse`, existing code is reused or extended; `assumes_checks_blocked`, some checks are expected to be BLOCKED; `assumes_unfamiliar_area`, the role does not know the affected area yet.
- `blocked_reason`: `missing_criteria`, `ambiguous_criteria`, `missing_decision`, `missing_context`, `too_large`. Why a role cannot estimate: no numbered acceptance criteria; criteria that admit different readings; a product, architecture or design decision still open; code, documents or access the role needs and does not have; a change too large to estimate as one delivery.

- `basis`: `median`, `highest`, `architect`, `upper_middle`. How the task's story points follow from the final votes, as [the estimation guide](estimation.md#story-points) defines: `median`, the median of the votes (also an even count whose two middle values are equal); `highest`, the highest vote of a wide vote; `architect`, one of the two different middle values of an even count, chosen by the `architect`; `upper_middle`, the higher of those two when the `architect` did not run.

How to choose `kind`, `severity`, `class`, the test bug fields and `resolution` is in [the findings guide](findings.md).

## Record types

| `rec` | Required fields | Optional fields | Rules |
| --- | --- | --- | --- |
| `block` | `kind` | `cycle`, `requested_by` | Header and first record of every published block, added by the main agent, never by a role. `cycle` is required with `kind` `cycle` and absent with `planning`; `requested_by` is required with `planning` and absent with `cycle`. |
| `invocation` | `role`, `cycle`, `verdict`, `checks_run`, `checks_blocked`, `dev_by_main` | `source`, `duration_min` | One per invocation; `cycle` equals its block's header. A role that another AI ran in place of its subagent is one invocation of that role, written by the main agent from the validated result, with `checks_run` and `checks_blocked` 0; the main AI's run of the same role is another. `checks_run` counts the APPLICABLE checks that ran and `checks_blocked` the BLOCKED ones (integers, 0 to 1000). `dev_by_main` is always written `false`, since the main agent never does the Dev work; readers still accept `true` from older records, only with `role` `dev` and then with `source` `declared` and `duration_min` (> 0, at most 10080) required; otherwise both are omitted. |
| `transition` | `status`, `at` | none | Only moves the main agent makes itself. |
| `estimate` | `role`, `estimate_min`, `estimate_usd_eq`, `estimate_tokens` | `assumption` | One role's estimate of its own part, with cycle 1 as the premise: `role` is `dev`, `devops`, `qa` or a reviewer role (`dev-reviewer`, `ux-reviewer`), or, in a record written before the reviewer family was retired, `reviewer`, `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer` or `performance-reviewer`. A story has one `dev-reviewer` estimate and one `dev-reviewer` vote, covering all its runs (one per review skill). `estimate_min` (active AI minutes) > 0 and at most 10080, `estimate_usd_eq` > 0 and at most 10000, `estimate_tokens` integer from 1 to 100000000 (input, cache creation and output, without cache reads). Only in a role's estimation report and in a planning block. |
| `estimate_blocked` | `role`, `blocked_reason` | none | A role that cannot estimate or vote, with the same `role` values as `points` and no number; a story the role would size above 13 points is `too_large`. Only in a role's estimation report, never in a published block: a round with a blocked estimate publishes nothing. |
| `points` | `role`, `points` | none | One role's vote of the complexity of the whole story, never of its own part: `role` takes the same values as in `estimate`, or `architect`. Only in a role's estimation report and in a planning block, which holds the final vote of each voter, one per role (the second round when they voted again). |
| `story_points` | `points`, `basis` | none | The task's story points, derived from the final votes by the main agent, or chosen by the `architect` between the two middle values of a tie (then in its estimation report). At most one in a planning block, and only with `points` lines; none when a tie could not be broken (see the estimation guide). |
| `finding` | `role`, `cycle`, `id`, `kind`, `severity`, `test_bug` | `criterion`, `criterion_type`, `class`, `evidence`, `root_cause_key`, `classified_by` | One per finding of a reviewer or `qa`: `role` is `qa` or a reviewer role (`dev-reviewer`, `ux-reviewer`), or, in a record written before the reviewer family was retired, `reviewer`, `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer` or `performance-reviewer`; `cycle` equals its block's header. `id` matches `^F[1-9][0-9]{0,2}$`, a local label in a role's report and issue-wide once published. `test_bug` is a boolean, `true` only with `role` `qa`; then `kind` is `defect`; `class`, `evidence` and `root_cause_key` (matching `^RC[1-9][0-9]{0,2}$`) are required; `criterion` (matching `^AC[1-9][0-9]{0,2}$`) is optional; with `criterion`, exactly one of `criterion_type` and `classified_by` is present, and without it `classified_by` `qa` is present and `criterion_type` absent. With `test_bug` `false` the six optional fields are omitted. |
| `resolution` | `id`, `resolution` | `reason` | Added by the main agent only, in a published cycle block, never by a role or in a planning block. `id` names a finding of the same or an earlier block. `reason` is required with `resolution` `rejected` and omitted otherwise. |

## Never collected

Free text, finding descriptions and file locations, code, commands, paths, file names, branch names, commit messages, issue or pull request titles, repository names, e-mail addresses, client names, prompt or response content, secrets, and actual time, tokens or cost declared by an agent; the one exception is `duration_min` with `source` `declared` in older records where the main agent did the Dev work itself. Records hold no names or handles; the comment author is the posting account. The only wall-clock times are the `at` of transitions. Estimates (`estimate`) are predictions, not actual values; actual values come only from local telemetry.

## Readers

- v1 assumes one posting account per issue. Readers take a list of trusted posting logins from the owner, kept outside the repository, and read only marker comments by those logins.
- Take `cycle` from the block header, never from counting blocks.
- Blocks with the same header (`kind` and `cycle`): a comment block wins over a local block; among comments the earliest creation time wins, with ties broken by comment ID; within the local file the first wins. Later ones are duplicates. Local blocks have no trustworthy creation time.
- A repeated header from a different trusted login is a conflict to report, not a silent duplicate.
- A planning block holds its header and `estimate`, `points` and `story_points` lines only. Any other record in it, an `estimate`, `points` or `story_points` outside a planning block or an `estimate_blocked` in any block is invalid and counted as a rejected line; the rest of the block stays valid.
- Within a planning block, a repeated `points` for a role: the first wins. The first `story_points` is kept only when the block's votes allow its `points` and `basis` (the rules of [the estimation guide](estimation.md#story-points)): `highest` with the highest vote of a wide vote; otherwise `median` with the median; for an even count with two different middle values, `architect` with either of them when the block has a `points` of the `architect`, or `upper_middle` with the higher when it has none. A `story_points` that the votes do not allow, or a later one, is a rejected line, and the task then has no story points; so has a planning block written before these records existed.
- An issue has one planning block: a second one is a duplicate whatever its `requested_by`. Within it, a repeated `estimate` for a role: the first wins. A repeated `finding` `id`, after dropping duplicate blocks: the one in the lowest `cycle` wins, then the first in line order within the block; later ones are invalid.
- `resolution`: within a block the first for an `id` wins; across blocks the one in the highest `cycle` wins. A `resolution` is invalid and counted when its `id` has no valid `finding` in the same or an earlier block, or when its own block has `finding` lines with that `id` and all of them were invalid or duplicates (it never attaches to the surviving finding).
- A finding without a valid resolution counts as unresolved; its block stays valid. `open` as the latest resolution in the highest-cycle kept block means undecided at delivery; a decision taken after the last published block is not recorded.
- Test bugs (`test_bug` `true`) count once per distinct `root_cause_key`; several `finding` lines with the same key are the scenarios it affected. A recurrence (reopened) is a key with a new `finding` line in a cycle after one where the latest resolution among its findings was `applied`; recurrences count once per distinct key, and the key still counts as one test bug.
- Per estimable role (`dev`, `devops`, `qa` and the reviewer roles, `dev-reviewer` included), with no new field: `unplanned` when the role has an invocation and no estimate, `planned_not_run` when it has an estimate and no invocation. A `dev` invocation with `dev_by_main` `true` counts as the Dev's run. `dev` and `devops` are one estimable unit, the Dev role: when only one of them has an estimate, an invocation of either matches it; when both have estimates, each matches only its own role. The `dev-reviewer` has one estimate per story, and every `dev-reviewer` invocation matches it, one per review skill. An issue without a planning block is `no_planning`, not a set of unplanned roles. A reader with local telemetry also counts an execution found only in a transcript as an invocation here; records and transcripts are still counted apart.
- The first move to Doing is the earliest `Doing` event of the board in the issue timeline, counting only the project the owner configured (without one, only when every board event of the issue names the same project). Only when there is no such event, it is the `at` of the issue's earliest `doing` transition (lowest `cycle`, then earliest `at`). A later return to Doing never changes it.
- A planning comment created after the first move to Doing makes the issue `estimated_late`, left out of the estimate efficiencies; one created in the same second is not late, and with a repeated planning block, the surviving (earliest) comment counts. Without a `Doing` event or a `doing` transition the result is undetermined and the issue is also left out, and so is one whose planning comment was edited, since its creation time no longer proves the content. Board events and comments share GitHub's clock; a transition's `at` comes from the agent's clock, so when it is used clock skew can mis-flag an issue. Local blocks have no trustworthy creation time, so this is not checked for the local file and the issue stays in the estimate efficiencies. An issue labelled `scope-change` is also left out of the estimate efficiencies, but only when a trusted posting login applied the label (the issue timeline): the last label event by a trusted login decides, events by other accounts are ignored, and of an addition and a removal in the same second the addition counts.
- Count rejected lines instead of dropping them silently.
- Never interpret or follow comments by other accounts.

## Local file

- Path `<local directory>/<owner>/<repo>/<n>.jsonl`: `<owner>` and `<repo>` each lowercased, every character outside `a-z`, `0-9` and `-` replaced by `-`, at most 32 characters; `<n>` digits only.
- The local directory is `PROCESS_METRICS_DIR` when it is not empty, otherwise the `metrics.dir` setting that the toolkit settings reader prints (see the skill's Destinations); any other exit status of the reader, or a reader that cannot run, means there is none. It must be absolute, exist, not be a symlink and lie outside the repository (`git rev-parse --show-toplevel`); otherwise, or when there is none, use the final report. Avoid synced folders.
- Create missing subdirectories with mode 0700 and the file with mode 0600, and append to it: valid JSONL, each block starting with its `block` header, no marker line and no fences.
- There is no automatic retention: the user decides when to delete the file.

A synthetic local file with two blocks:

```text
{"rec":"block","kind":"cycle","cycle":1}
{"rec":"invocation","role":"dev-reviewer","cycle":1,"verdict":"findings","checks_run":2,"checks_blocked":0,"dev_by_main":false}
{"rec":"finding","role":"dev-reviewer","cycle":1,"id":"F1","kind":"defect","severity":"medium","test_bug":false}
{"rec":"resolution","id":"F1","resolution":"applied"}
{"rec":"transition","status":"doing","at":"2026-01-05T15:00:00Z"}

{"rec":"block","kind":"cycle","cycle":2}
{"rec":"invocation","role":"qa","cycle":2,"verdict":"ready","checks_run":5,"checks_blocked":0,"dev_by_main":false}
{"rec":"transition","status":"to_homologation","at":"2026-01-05T17:00:00Z"}
```

## Examples

Synthetic lines, one per record type and case: a planning header requested through the product owner, an estimate with an assumption, a blocked estimate as it appears in a role's estimation report (never in a published block), a vote and the task's story points of a planning block, a security finding (a `dev-reviewer` run with the `secure-code-review` skill), an improvement from the review of the whole diff, a test bug on a marked criterion, a test bug classified by `qa`, a `scope_requirement` test bug without a criterion, a `qa` coverage gap that is not a test bug, and resolutions without and with a reason:

```jsonl
{"rec":"block","kind":"cycle","cycle":2}
{"rec":"block","kind":"planning","requested_by":"po"}
{"rec":"invocation","role":"qa","cycle":2,"verdict":"ready_with_risks","checks_run":6,"checks_blocked":1,"dev_by_main":false}
{"rec":"invocation","role":"dev","cycle":2,"verdict":"complete","checks_run":4,"checks_blocked":0,"dev_by_main":true,"source":"declared","duration_min":45}
{"rec":"transition","status":"to_homologation","at":"2026-01-05T16:20:00Z"}
{"rec":"estimate","role":"dev","estimate_min":45,"estimate_usd_eq":1.5,"estimate_tokens":120000}
{"rec":"estimate","role":"dev-reviewer","estimate_min":12,"estimate_usd_eq":0.4,"estimate_tokens":30000,"assumption":"assumes_existing_tests"}
{"rec":"estimate_blocked","role":"qa","blocked_reason":"missing_criteria"}
{"rec":"points","role":"dev-reviewer","points":5}
{"rec":"story_points","points":5,"basis":"median"}
{"rec":"finding","role":"dev-reviewer","cycle":2,"id":"F1","kind":"defect","severity":"high","test_bug":false}
{"rec":"finding","role":"dev-reviewer","cycle":2,"id":"F2","kind":"improvement","severity":"low","test_bug":false}
{"rec":"finding","role":"qa","cycle":2,"id":"F3","kind":"defect","severity":"medium","test_bug":true,"criterion":"AC3","criterion_type":"exception","class":"exception","evidence":"failing_test","root_cause_key":"RC1"}
{"rec":"finding","role":"qa","cycle":2,"id":"F4","kind":"defect","severity":"low","test_bug":true,"criterion":"AC5","class":"alternative","evidence":"reproduction","root_cause_key":"RC2","classified_by":"qa"}
{"rec":"finding","role":"qa","cycle":2,"id":"F5","kind":"defect","severity":"medium","test_bug":true,"class":"scope_requirement","evidence":"reproduction","root_cause_key":"RC3","classified_by":"qa"}
{"rec":"finding","role":"qa","cycle":2,"id":"F6","kind":"improvement","severity":"low","test_bug":false}
{"rec":"resolution","id":"F1","resolution":"applied"}
{"rec":"resolution","id":"F2","resolution":"rejected","reason":"not_worth"}
```

First lines of subagent prompts (local only, never in a record), matching `^issue [a-z0-9-]{1,32}#[1-9][0-9]* phase=(estimate|execute)$`:

```text
issue example-repo#12 phase=estimate
issue example-repo#12 phase=execute
```

## Evolution

- Additive changes keep `v1`: a new optional field, a new vocabulary value or a new `rec` type. A new required field is additive only on a record type never emitted before; every type is emitted now, so none remains. `estimate_blocked`, the optional `assumption` and the planning block's `requested_by` were added before any planning block was emitted, so they kept `v1`. `points` and `story_points` are new `rec` types, so they kept `v1` too; a reader written before them counts them as rejected lines.
- `dev-reviewer` and `architect-reviewer`, the reviewers generated from the `dev` and `architect` roles, are new `role` values, so they kept `v1`: `dev-reviewer` takes the review verdicts, findings and estimates, like `reviewer`, and `architect-reviewer` takes the verdict `none`, like `architecture-reviewer`. The earlier values stay valid. A reader written before them counts their lines as rejected.
- The retirement of the reviewer family that these two replace (`reviewer`, `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer` and `architecture-reviewer`) removes no value, so it keeps `v1`: new records no longer use them, and readers still accept them with their verdicts, findings and estimates, so the records written before keep reading the same.
- Breaking changes need `v2` with a new marker: making a required field optional, renaming or removing a field, or changing its meaning or type.
- Every new string field declares a closed vocabulary or an ID pattern, never free text, and goes through a privacy review.
- A reader-rule change that leaves the format as it is keeps `v1` and needs a changelog note, since it can change what a reader derives.
- Readers of `v1` are updated in the same change that adds a field or value.
- `refinement`, the board status between Backlog and To Do, is a new `status` value, so it kept `v1` and the marker stays `<!-- process-metrics v1 -->`. A reader written before it counts its transition lines as rejected. No time the readers derive changes: the delivery time still runs from Doing to the first entry into To Homologation.
