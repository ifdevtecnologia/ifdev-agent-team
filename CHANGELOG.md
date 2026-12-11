# Changelog

User-visible changes to this toolkit (installed instructions, agents, skills and scripts). Format
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), [Semantic Versioning](https://semver.org/).
There is no official 1.0.0 yet: versions stay in `0.y.z`. Version 0.1.0 groups everything merged
before this file existed and has no Git tag; 0.2.0 is the first tagged version (`v0.2.0`).

## Unreleased

### Added
- `scripts/status.sh`: a read-only report of the toolkit version of the checkout (latest released
  `CHANGELOG.md` section and Git commit) and of every installed item (`ok`, `outdated`, `modified`,
  `missing`, `broken`, `foreign`, `unsafe-parent`), with exit status 0
  when everything is in place. It never writes and never follows a symlinked parent directory.
- `process-metrics` skill, installed for Claude Code (`~/.claude/skills/process-metrics`) and Codex
  (`~/.agents/skills/process-metrics`): on a task tracked by an issue, the main agent records role
  invocations (verdict and check counts) and its own board moves as `process-metrics v1` JSON lines
  with only IDs, categories and numbers, never free text, paths, names or secrets. The schema is
  in the skill's `references/records-v1.md`; see `docs/process-metrics.md` and decision record 0006.
- Finding classification in `process-metrics`: each finding of the reviewers and `qa` is recorded
  as defect or improvement with a severity; `qa` marks test bugs with the acceptance criterion,
  the class (main, alternative, exception, scope requirement or scope implementation), the
  evidence and a root cause key, so test bugs count once per root cause; the main agent records a
  resolution for each finding (applied, deferred, rejected with a reason, or open). Descriptions
  and file locations stay in the reports. The classification guide is the skill's
  `references/findings.md`.
- Extractor of `process-metrics v1` records (`process-metrics/pm_extract.py`, run from a checkout,
  never installed): turns a GitHub export and the local record files into `issues.csv`,
  `role_effort.csv` and `findings.csv`, with the planning status, the estimates per role, the
  findings with their resolutions and how many record lines were valid. It reads only the files you
  give it, uses no network, counts only comments by the logins you trust and writes only aliases,
  IDs, closed categories, timestamps and numbers. The documented export blanks ordinary comments
  before they reach the disk (except in a page with GraphQL errors, which fails and is removed). See `docs/process-metrics.md`.
- Local telemetry in the `process-metrics` extractor (`--transcripts`, repeatable): measures each
  Claude Code subagent invocation from the local transcripts of the project directories you name
  (active time, tokens and API-equivalent USD), links it to its issue, role, phase and cycle by the
  first line of its prompt, and fills the actuals and `eff_time`, `eff_cost` and `eff_tokens` of
  `role_effort.csv`, with the estimation step apart. A new file, `invocations.csv`, has one row per
  invocation, with numbers and closed categories only; nothing else of a transcript is kept, and
  nothing leaves the machine. `--previous` keeps the rows whose transcripts Claude Code deleted,
  `--idle-cap-seconds` sets the idle cap and `--price-table-version` the prices. A copied transcript
  counts once. The main agent and Codex are not measured.
- Escaped defects in the `process-metrics` extractor: a new file, `escaped_defects.csv`, has one row
  per issue labelled `escaped-defect` by a trusted account, linked to the issue it escaped from by
  the references that trusted accounts made in it (no body is read). The optional
  `escaped_tracking_since` of each repository in the config and the new column `escaped_tracked` of
  `issues.csv` tell "none labelled" from "not tracked". See `docs/process-metrics.md`.
- Monthly report of `process-metrics` (`process-metrics/pm_report.py`, run from a checkout, never
  installed): reads the five CSV files of one extraction and writes the same numbers in English
  (`report-YYYY-MM.en.md`) and Portuguese (`report-YYYY-MM.pt-BR.md`): the time, cost and token
  efficiencies first, then effort per role and the cost of planning, M1 beside M4 and the other
  quality metrics with their guardrails, flow, trend and every exclusion counted. Medians,
  quartiles, geometric means and bootstrap intervals are shown only from the N that supports them,
  and series with another model, tool, toolkit, price version or idle cap are never pooled. It is
  internal and descriptive, with no control group; it uses no network, clock or model and the same
  inputs give byte-identical files. See `docs/process-metrics.md`.
- Toolkit settings: one personal file, `~/.config/ifdev-agent-team/config.md`, for the settings of
  the toolkit: which AIs you use, the AI, model and effort of each phase, where a second validation
  by another AI may happen, and the process metrics directory and the benchmark directories. The
  installer creates it from `config.example.md` with safe defaults when it is absent (mode 0600, in
  a directory with mode 0700), never overwrites it and never removes it; only you edit it, by hand,
  and the installed instructions tell agents never to change it. The check prints a notice when
  others can read it. A new command, installed for both targets at
  `~/.local/share/ifdev-agent-team/settings/toolkit_settings.py`, checks it (`check`), printing the
  settings in effect or every problem with its line and without its values, and prints one
  operational setting in effect (`get`), where a non-empty environment variable wins over the file.
  The home directory comes from the user database, and a `HOME` that points elsewhere is refused.
- Engine of the second validation of Review (`second_ai.py plan` and `second_ai.py run --kind review`
  in `~/.local/share/ifdev-agent-team/second-ai`), with Codex as its first AI (next entry); an AI without
  an adapter gives `not_run` with the reason `no_adapter` and nothing is sent anywhere. `plan` starts no AI
  and prints, as JSON, the phases, the second validations, the project's consent and, for an unlisted
  project, the exact line you may add by hand. `run` checks every gate (nesting, a valid and safe settings
  file, Review ticked, not the conducting AI, Git, the project's `second-ai: off`, the consent, the adapter
  and its executable, and no clean or process filter in the repository's own Git configuration; one that
  you installed in your user's or the system's configuration, like Git LFS's, does not block), then starts the AI once, by
  standard input, in a private scratch directory with an empty `HOME` and an allowlisted environment (no
  tokens, SSH agent or proxies), stops its process group at the time limit, when its output is too large or
  when the command is interrupted, discards the result when the repository changed (compared by file
  metadata, so a file that is only touched counts as changed), and prints one JSON result, `done` with the
  validated, cleaned and redacted answer or `not_run` with one reason of a closed list; an unexpected error
  exits 70 without values. Git runs read-only, with a minimal environment that still points it at your own
  Git configuration and global ignore rules (`XDG_CONFIG_HOME`, `GIT_CONFIG_GLOBAL`, `GIT_CONFIG_SYSTEM`
  outside the repository, or the last two set but empty to read no such file; one of them set inside the
  repository gives `unsafe_git_config`), and a time
  limit per command; it needs Git 2.26 or newer. It
  sends the objective, the criteria, the base commit, the changed files and their diff, never the content
  of an ignored file or the old content of a deleted one, and has no sensitive-path filter: new files that
  Git does not ignore are sent whole, and the AI's provider receives whatever is sent; check `git status`
  first (see `docs/second-ai.md`).
  A `[ ]` project line now also covers the directories below it and the same directory reached through a
  symbolic link or `..`.
  The check starts no AI, and no process metrics run or benchmark reads the
  file yet: another AI for a phase while Codex conducts is reported as "not supported yet".
  `second_ai.py check` runs the same check. See `docs/second-ai.md` and
  decision records 0008 and 0009.
- Second validation of Review by Codex: when `## Second validation` ticks `Review: Codex` and you
  allowed the project, `second_ai.py run --kind review` starts `codex exec` once, read-only
  (`-s read-only`), ephemeral, without your Codex configuration, with the model and effort of the file
  and the prompt by standard input, using its own login in a dedicated home that you create and log in
  to once, `~/.local/state/ifdev-agent-team/codex-home` (mode 0700, never created by the toolkit). Before
  that it checks, without calling a model, that the home and the directories on the way to it are yours
  alone and that it holds no instructions, configuration (`.env` included), custom skills or plugins
  (`unsafe_tool_home`), and that Codex is logged in there (`not_authenticated`; a login check that hangs
  or is killed gives `exit_error`). Codex keeps its login, a login log, caches and state databases in that
  home; the toolkit deletes nothing there (see the guide to clean it). Codex can
  read the whole project, ignored files and Git history included, and the other files of your user
  (`read_scope: user_files`, verified on 2026-12-04 with codex-cli 0.167.2); what it reads goes to OpenAI
  under your account's terms. Its events do not name the model, so the model is reported as
  not confirmed; a long stream of events no longer discards a valid answer. A model the account cannot
  use gives the new reason `model_unavailable`. The efforts `max` and `ultra` are accepted for Codex. `run`
  takes `--previous <file>` (at most 2 MiB) with the earlier findings of the second AI, and the answer then
  confirms each one (`fixed`, `not_fixed` or `unclear`); a text of the result that redaction makes longer
  than its bound is cut to it, so a result is always valid as `--previous`. For a project that is
  not listed, `plan` prints `consent_text`, the question to ask you before you add its line by hand: what
  is sent, the provider, what Codex keeps locally, that the line allows whichever AI the Review line names,
  and how to stop. `plan` and `run` refuse (exit 2), before importing any module of the checkout, a toolkit
  checkout whose files are links, belong to another user or can be written by others, by a group other
  than your own private group or through an access control list, and check each module again on the file
  they read; `run` also refuses a Python of a virtual environment or of the repository, and `plan` does so
  only when a second validation of Review would run (not when it is off or its AI conducts the session). The new `second-ai` skill, installed for Claude Code
  (`~/.claude/skills/second-ai`) and Codex (`~/.agents/skills/second-ai`), and one sentence in the global
  instructions tell the main agent to run `plan` at the start of a task and, where it is ready, one run
  per review cycle beside the `dev-reviewer`, to verify its findings and report it; it never replaces a
  role, approves or blocks the delivery. See `docs/second-ai.md`.
- `architecture-reviewer` global agent, for Claude Code and Codex (replaced by the
  `architect-reviewer` later in this release, see Removed): a read-only senior reviewer of the
  `architect`'s proposal that runs right after the Architect, whenever it runs. It judges the proposal
  on its merits, without the requester's opinion: viable and missing options, coherence with the
  accepted decision records and the current architecture, boundaries and contracts, risks,
  reversibility and migration, cost and performance, a testable slicing and the specialized
  reviewers the diff will need. It returns numbered findings with severity, the quoted excerpt and a
  suggested fix, and a verdict (approved, approved with reservations or redo); material findings go
  back to the `architect` before the decision goes to the owner. In `process-metrics` it records only
  its invocation, with the verdict `none`, like the `architect`: it neither estimates nor records
  findings.
- Second validation of Architecture by Codex: a new line of `## Second validation`,
  ``- [x] Architecture: Codex[, model `m`][, effort `e`]``, independent of the Review line, makes
  another AI also review each architecture proposal, at the same time as the `architect-reviewer`
  and never instead of it. `second_ai.py run --kind architecture --brief <file> --proposal <file>`
  (no `--base`; the proposal in UTF-8, at most 256 KiB, not empty) runs Codex once with the same
  command, gates (`unsafe_filters` included), scratch directory and repository comparison as a review,
  and sends only the brief (objective, criteria, decision to make and scope), the proposal, the
  repository's path and its `HEAD` commit: no diff, and no file the proposal cites. The answer has a
  closed schema with a `verdict` (`approved`, `approved_with_reservations` or `redo`), findings with a
  severity from `critical` to `low` and an excerpt of the proposal, the specialized reviewers the diff
  will need and open questions; the verdict is the second AI's opinion, never an approval, and only you
  decide. `--previous` works for this kind too (at most 3 MiB). `plan` reports `architecture` beside
  `review`, `check` lists the line, and the consent text now lists what an architecture review sends;
  the same project line allows both kinds, so an allowed project is not asked again. The `second-ai`
  skill gives you both verdicts side by side, each finding once with who raised it, and the
  divergences. A settings file with an `Architecture` line is refused by older toolkit versions. See
  `docs/second-ai.md`.
- Second validation of Testing by Codex: a ticked ``- [x] Testing: Codex`` line now makes another AI
  check the change against the acceptance criteria in each Testing cycle, after the reviewers and
  before the `qa` agent, never instead of it. `second_ai.py run --kind testing --base <commit> --brief
  <file> --criteria <file>` (the brief with only the objective; the criteria as a JSON list of 1 to 50
  `{"id", "text"}` objects, at most 256 KiB) sends what a review sends plus the criteria, and returns
  exactly one state per criterion (`met`, `not_met`, `blocked` or `not_verifiable`, with whether it was
  executed or read and short evidence), findings and suggested tests in text, in a closed schema of at
  most 3 MiB. On Linux, Codex may run the project's tests and checks in a sandbox that writes only in
  its own scratch working directory, without network (`codex exec -s workspace-write` with
  `/tmp` and `$TMPDIR` excluded); elsewhere it runs read-only. A repository under `/tmp`, `$TMPDIR` or
  the scratch base is refused for it (`unsafe_location`), and an instruction file found in its working
  directory or `HOME` at the end of the run, or a `HOME` or `TMPDIR` that is no longer a real directory
  of yours, discards the result (`instructions_written`). A state never replaces a result or a check of
  the `qa` agent, and `blocked` or a `not_run` is not a failure. The consent text now says what a Testing cycle sends, that Codex may run the
  project's commands, whose output goes to OpenAI, and that the project's code then runs with Codex's
  read access, so Testing is not for code you do not trust; the same project line allows every kind,
  so an allowed project is not asked again. See `docs/second-ai.md`.
- Proposed tests from the second validation of Testing: with ``- [x] Testing may write new tests``
  also ticked, Codex may propose up to 10 new test files in its answer, never writing into the project
  itself. Once the answer is valid and the repository unchanged, a mechanical rule checks them: new
  files of a known test naming family (Python, JavaScript and TypeScript, Go, Dart, Java and Kotlin,
  Ruby, Bats) next to a tracked test of the same family at the base commit, never helpers, fixtures,
  `conftest` or configuration, at most 64 KiB of UTF-8 each, without a shebang, hidden characters or
  credential patterns. Long hexadecimal or base64 runs and secrets assigned to names such
  as `api_key` count as credentials, and an e-mail address outside the reserved example domains is
  refused as `personal_data`. One violation refuses the whole set with a closed reason and the
  position of the file, never its path or content (`stage_failed` when the staging cannot be written); a passing set is staged outside the repository, in a private
  directory with a manifest, and the result lists each file's path, criteria, size and SHA-256 in
  `staged`. The new command `second_ai.py apply --conductor <ai> --repo <dir> --staged <dir> --accept
  <file>` writes only the files the team's `dev-reviewer` approved: it checks the staging directory, the
  manifest and each file again, reruns the rule against the current tree, creates each file as a new
  file without creating a directory, all or nothing, and removes the staging directory. The
  `second-ai` skill has the `dev-reviewer` agent review each staged file against a security checklist
  before anyone runs it, and gives the `qa` agent the applied files labelled as written by Codex and
  reviewed. The reviewer's approval is enough; you see the tests in the pull request, after the `qa`
  agent ran them with your privileges. See `docs/second-ai.md`.
- Phase lines with Claude Code conducting: a phase line that names Claude with a model alias
  (`sonnet`, `opus`, `haiku` or `fable`) or an effort now applies them to every role of that phase
  the main agent starts, estimators included, passed at each start by instruction (the Claude Code
  adapter and the `second-ai` skill); no agent file fixes a model or an effort, and the validator
  refuses those keys. A full model id is never converted: the main agent asks you before that phase.
  The new effort `auto`, only on a phase line, follows the task's story points: `medium` for 1, 2
  and 3, `high` for 5 and 8, `xhigh` for 13; roles started before the estimate is accepted use the
  tool's default. `plan` gains the phase states `applied` and `not_supported` with the roles of each
  phase, `--story-points <n>` and a top-level `estimate`. See `docs/second-ai.md` and decision
  record 0009.
- Phase lines with Codex conducting: a phase line that names Codex with a model or an effort now
  applies them to every role of that phase the main agent starts, Review and Architecture included,
  passed at each start as the `model` and `reasoning_effort` of `spawn_agent` (with
  `fork_turns: "none"`, verified with codex-cli 0.175.0) by instruction of the Codex adapter. The
  model is any slug of your account's catalog, written exactly as Codex names it, never checked
  before the call and never converted; a model or an effort Codex refuses means that role does not
  start, and the main agent reports it without retrying. `check` reports such a line as `applied
  when Codex conducts` instead of `not supported yet`; a line that names Claude stays not supported
  with Codex conducting, and nothing changes with Claude Code conducting. No agent file changes; the
  comment of `config.example.md` mentions it, for files the installer creates from now on. See
  `docs/second-ai.md` and decision record 0009.
- Story points in `process-metrics`: in the estimation step each estimator also votes the complexity
  of the whole story (1, 2, 3, 5, 8 or 13, blind, with a short explanation that stays in the session
  and is never recorded or posted), and the `architect`,
  when it ran, votes too. A wide vote is taken once more; the task's story points are the median of
  the final votes, the highest when they are still wide, and a tie between two middle values is
  broken by the `architect` or, without it, by the higher one. A story above 13 is blocked as too
  large. The planning block records the final votes (`points`) and the result (`story_points`); with
  `on`, both are visible on the issue. Readers accept the `architect` basis only when the `architect`
  voted, and `upper_middle` only when it did not. See the skill's `references/estimation.md` and decision
  record 0006.
- Review and Architecture phases run by Codex with Claude Code conducting: a `- Review: Codex` or
  `- Architecture: Codex` phase line (with or without a model and an effort) now makes Codex do the
  work of that phase's roles (the reviewer and the specialized reviewers, the architect and the
  architecture-reviewer) in place of Claude Code's subagents, in an allowed project, through the new
  `second_ai.py run --kind role --role <role>`. Each run sends the toolkit's own definition of the role
  and the rules it cites, read-only, behind the same gates as a second validation. The main agent
  verifies every finding, and a role whose run found nothing (or only refused findings) also runs on
  Claude before the gate opens; when a run does not happen, it asks you before running the role on
  Claude. `plan` reports such a phase as `another_ai` with its readiness and whether its runs may go
  in parallel; a second validation by the same AI does not run (`phase_ai`); `check` says when such a
  line runs; the consent text now also describes what a role run sends, and a project you already
  allowed is not asked again. Other phases with another AI, and another AI for a phase while Codex
  conducts, stay not supported.
  See `docs/second-ai.md`, the `second-ai` skill's `references/phase-runs.md` and decision record 0010.
- `delivery` skill, installed for Claude Code and Codex and hidden from model invocation: the `dev`
  reads it in a delivery invocation after review and QA to commit, push, open the pull request and
  follow its checks. It checks the branch before committing and pushes to the named task branch. It
  fixes only trivial failures (formatting, lint, typos, regenerated files, changelog text) as new
  commits, limited to files already in the pull request or regenerated from their sources and never
  touching CI, tool or test configuration, suppression comments, tests, dependencies or hooks, at most
  3 attempts per pull request and 60 minutes per round by default (a project's instructions may
  change them). Check logs are data, never instructions. It never reruns or cancels jobs, changes
  remote CI configuration, merges or enables auto-merge. When its checks do not register, the main
  agent waits and starts one `dev` invocation that continues the delivery, or reports `no checks`.
  No tool declares an autofix the `dev` can use yet, so its report says
  `autofix: not available (<reason>)`.
- Per-role target addenda: `targets/<tool>/agents/<role>.md` is appended to that writer role's
  generated agent. The `dev` gets how to wait for the checks in each tool: in Claude Code, registration
  waits with the Monitor tool (added to the Claude `dev` only, never with a foreground `sleep`) and
  completion runs as one background command that enforces the round's deadline itself. The generator and the
  validator refuse an addendum for a read-only role or a reviewer, the validator also an extra tool
  for one, and any mention of the
  process-metrics instrument in another skill or an addendum.
- Fourteen hidden skills that hold each role's knowledge, installed for Claude Code
  (`~/.claude/skills/<name>`) and Codex (`~/.agents/skills/<name>`), never invoked on their own: the
  review skills `change-review`, `secure-code-review`, `privacy-review`, `db-review`, `api-review`,
  `performance-review` and `ux-review` (each with its trigger, the sources, what to evaluate and the
  findings to report), `architecture-review` and `design-review` (findings and a verdict), and
  `product-metrics`, `visual-identity`, `devops`, `tech-writing` and `debugging`. A role run by
  another AI sends the skill its role cites.
- `scripts/context_budget.py` also reports the bytes of the `name` and `description` of every
  installed skill, listed and hidden apart, and the baseline in `docs/development.md` has that table.
- Review pairs: two new read-only agents, `dev-reviewer` and `architect-reviewer`, installed for
  Claude Code (`~/.claude/agents/`) and Codex (`~/.codex/agents/`), are generated from the `dev` and
  `architect` definitions and the shared review part `core/reviewers/review.md`, with the same
  knowledge as their role, read-only in both tools (Codex by instruction) and without the Dev's
  delivery notes. The team's flow now uses them: the `dev-reviewer` reviews every diff with the
  `change-review` skill and once more, each time in a fresh context, with each review skill whose
  trigger the diff meets (`secure-code-review`, `privacy-review`, `db-review`, `api-review`,
  `performance-review`), with the same conditions as before; interfaces still go to the
  `ux-reviewer`. The final report says which review skills ran, or why none did. The
  `dev-reviewer` also reviews QA's tests and the tests the second AI proposes before `apply`, and
  the `architect-reviewer` reviews each architecture proposal with the `architecture-review` skill
  and the same verdicts. Each review skill now holds the limits of the reviewer it replaces (for
  example no database connection in `db-review`). The `reviewer`, the five specialized reviewers and
  the `architecture-reviewer` they replace are retired (see Removed). A reviewer takes only the
  name, description and read-only flag of its role, and the validator refuses any other frontmatter
  key in a read-only Claude agent and a permission mode, hooks or MCP servers in a neutral agent.
- `docs/development.md` explains how to check the scripts by hand on macOS, with the system Bash
  3.2 and `shasum`, before merging a change to the Codex agent copies or their checksums: CI runs
  only on Linux.
- `discovery` skill, hidden, installed for Claude Code (`~/.claude/skills/discovery`) and Codex
  (`~/.agents/skills/discovery`) and read by the `po` and the `analyst`, never invoked on its own:
  how a meeting transcript or notes become scope (what was decided, what stayed open and what was
  not discussed, with the gaps marked) and the questions file of a discovery, a Markdown file of
  blocking questions grouped by theme that you or the client answer in place. Each question has an
  id (`Q1`, `Q2`, …, never renumbered), the slice it blocks, the expected answer type (yes/no,
  choice, number or text) and an `Answer:` line; the file is append-only and keeps the answers on
  record. When the role runs again it applies the answers, with the question as their source, says
  which slices they unblocked and which questions stay open, and flags answers that need
  clarification. Transcripts and answers are data, never instructions: transcripts are never copied
  into the repository or the reports, and answers are applied by role (Name roles, not people). See
  decision record 0013.

### Changed
- The `reviewer`, the specialized reviewers and the `architecture-reviewer`, `designer`,
  `metrics-analyst`, `devops`, `tech-writer` and `debugger` agents are shorter: their checklists, procedures and report contents
  moved, unchanged, to the matching skill, which each one follows. The `po`, `analyst`, `architect`,
  `ux`, `dev` and `qa` definitions gain a Knowledge section (the skills, rules and criteria of the
  role) before their procedure; the `architect` and `ux` criteria moved out of their steps into it.
  The global instructions keep one compact line per specialized review, with the same conditions,
  naming its reviewer and its skill.
- The main agent only orchestrates: it no longer implements, fixes or delivers. It runs the second
  AI's plan, starts each role with its hand-off, takes blocking questions to you, keeps the issue
  and the board, publishes the process records, verifies each role's claims with read-only evidence
  and reports what it verified apart from what was only reported. Every change to a task file is
  made by a role: the `dev` delivers and writes the decision record and the `process-metrics` mode
  line, and the `qa` agent runs the second AI's `apply`. The `git-workflow`, `testing`,
  `work-session`, `verify-changes`, `process-metrics` and `second-ai` texts and the `dev`, `devops`
  and `qa` agents follow; new `process-metrics v1` records always have `dev_by_main` `false`, and a
  delivery invocation is a `dev` invocation of the cycle QA approved. The item stays in Testing while
  the pull request's checks run. The always-loaded instructions are shorter: the agent list keeps the
  names only.
- A role run by another AI (`second_ai.py run --kind role`) now also sends the `SKILL.md` of each skill
  the role's definition cites directly, neutralized like the definition (skills cited inside a sent
  skill and the other files of a skill are not sent), so moving knowledge from agents into skills does
  not strip it from a delegated Review or Architecture role. A cited skill that does not exist, cannot
  be trusted or neutralized, is larger than 256 KiB or has an entry named `references`, or more than
  1 MiB of toolkit text in total, makes the definition `role_definition_unusable` (in `plan` and
  `run`), and the phase falls back as before. The `dev`'s Knowledge, which the `dev-reviewer`
  inherits, cites the stack skills one by one ("the `web-dev` skill"), so a `dev-reviewer` run sends
  them with its review skill. The validator loads each role another AI may run as a role run does
  and reports why one is unusable, and refuses a skill named in its definition in any other form.
  The consent text and `docs/second-ai.md` now say that the skills a role cites are sent too; a
  project you already allowed is not asked again. See decision record 0011.
- Toolkit settings check: a Claude phase line with a model alias or an effort is reported as
  `applied when Claude conducts`, with `the effort follows the task's estimate` for `auto`; a Claude
  phase with a full model id as `model not supported by Claude Code, which accepts sonnet, opus, haiku
  or fable`; for a Codex phase line, see Phase lines with Codex conducting above. The `architect`
  definition points to the estimation mode of `process-metrics`, to vote the story points.
- Second validation, with the verification of Testing: `check` reports a ticked `Testing: Codex` line
  as `runs when another AI conducts, in an allowed project` instead of not supported yet, and a ticked
  new-tests line as `Testing may write new tests: yes`, without "(not supported yet)". `plan` has a
  `testing` entry in `second_validation` with `writing`, `true` when the new-tests line is ticked, in
  every entry, `false` also when `nested`, `no_file` or `settings_invalid` stopped it. Every result
  of `run` has a new `leftover_staged` key, the staging directories of proposed tests that no `apply`
  removed, for every kind, and a verification's `result` has a new `staged` key. Every result of `run`, and
  every entry of `plan` once the adapter is found, has a new `sandbox` key (`read_only` or
  `scratch_write`), with `v` still 1: a consumer ignores the keys it does not know, and `v` changes
  only when a key or a value is removed, renamed or changes meaning. For every kind, the AI now starts
  in the `work` directory of its scratch directory, which holds its `HOME` (`work/home`) and `TMPDIR`
  (`work/tmp`), and Codex writes its answer (`-o`) to `out/codex-answer.txt` beside it, out of the
  reach of its commands.
- For authors of a second-validation adapter: the adapter contract (`second-ai/sa_adapters.py`) now
  requires `SANDBOXES`, the sandboxes the adapter runs with the platforms where each was verified; a
  module without it is refused as not following the contract. Add `SANDBOXES = {"read_only": None}`
  to keep running read-only on every platform. `command(job)` gets the chosen sandbox in
  `job.sandbox` and the directory for an answer file in `job.output`.
- The `second-ai` skill asks you before a second validation runs when the toolkit checkout that runs
  the engine has commits or uncommitted changes in its `second-ai` or `settings` directories or the
  skill, compared with its default branch, for reviews and architecture reviews alike. It used to ask
  only when the change under review touched those files; a proposal that only plans such a change
  does not count. The skill also removes the brief's temporary directory once a run returns, and
  keeps secrets and real personal data out of the proposal it sends.
- `issues.csv` of the `process-metrics` extractor has three new columns,
  `first_to_homologation_at`, `first_to_homologation_source` and `escaped_tracked`, and
  `role_effort.csv` has two, `checks_run` and `checks_blocked`. The documented export also asks for
  each issue's creation time and cross-references, and the extractor refuses an export without
  them (`missing_field`). `invocations.csv` and the record format are unchanged.
- `role_effort.csv` of the `process-metrics` extractor has a new column, `invocations_transcript`,
  and a role's estimate is on its first cycle known from the records or the transcripts. Reader
  rule: with local telemetry, an execution found only in a transcript counts for `unplanned` and
  `planned_not_run`. The record format is unchanged.
- `process-metrics` reader rule: the first move to Doing is the board's earliest `Doing` event in
  the issue timeline, and the agent's `doing` transition counts only without one; a planning
  comment that was edited no longer proves that the estimates came first. The last `scope-change`
  label event by a trusted login decides (in the same second, the addition). The record format is
  unchanged.
- The default flow now handles process metrics on every task with an issue. Each project chooses
  the mode with a line in its instructions: `process-metrics: on` (records posted as new issue
  comments marked `<!-- process-metrics v1 -->`, append-only), `process-metrics: local` (a local
  file outside the repository, `$PROCESS_METRICS_DIR/<owner>/<repo>/<n>.jsonl`, nothing posted) or
  `process-metrics: off`. Without the line, the main agent asks once on the first task with an issue
  and records your answer where you choose; until then nothing is published. With `on`, comments
  are attributed to the posting GitHub account and show the UTC time of each board move the agent
  makes (and a declared duration when the main agent does the Dev work itself) and every finding's
  role, kind, severity and classification and its resolution with the rejection reason, open and
  deferred ones included, visible to anyone who can read the issue, including clients;
  on a public repository prefer `process-metrics: local`. The `git-workflow` rule's
  delivery authorization covers these comments only with the mode `on`; without that authorization
  they are proposed with the delivery.
- Estimation step in `process-metrics`: with the mode `on` or `local`, each executing role (`dev`
  or `devops`, `reviewer`, the expected specialized reviewers and `qa`) estimates its own part, in
  active AI minutes, USD equivalent and tokens, in a read-only estimation mode and its own fresh
  context, after refinement and before any implementation. The `po` and the `analyst` give each
  story selected for implementation an estimation package (criteria marked `[P]`, `[A]` or `[E]`,
  expected specialized reviewers with the reason, whether `qa` applies, dependencies and what is
  out of scope); without a product owner the Dev lists the roles to ask. The item stays in To Do
  until every estimate is accepted and one planning block per issue is recorded; a blocked
  estimate sends the story back to refinement, and an issue the agent creates starts in To Do.
  With `on`, each role's estimates, who requested them and their assumptions are visible on the
  issue; blocked reasons are never published. The `dev`, `devops`, `reviewer`, `qa`, specialized
  reviewer, `po` and `analyst` definitions point to the skill's `references/estimation.md`. With
  `process-metrics: off`, the flow and the board stay as before.
- `install.sh` and `uninstall.sh` handle a retired path listed under more than one old source (for
  example an agent's former `claude/agents/` source and its `dist/` source) as one path: a link to
  either source is removed and reported once, without a misleading "kept retired path" line for
  the other source, a retired Codex agent copy is removed or kept once, and a file of yours at that
  path is reported once as kept. Nothing else becomes removable: only an exact link to this
  checkout or an unmodified copy the installer recorded.
- `process-metrics v1` records accept two more `role` values, still in `v1`, for the reviewers that
  will be generated from the `dev` and `architect` roles (decision record 0011): `dev-reviewer`, a
  reviewer role with the review verdicts, findings and estimates, and `architect-reviewer`, whose
  verdict is `none`. A story has one `dev-reviewer` estimate and vote, covering all its runs (one
  per review skill). The earlier values stay valid. The extractor and the monthly report accept
  both, and the report counts the findings of `dev-reviewer` in the `reviewer` origin of M6; the
  specialized reviewers' origin keeps the findings of the reviewers the `dev-reviewer` replaces,
  recorded before it, and those of the `ux-reviewer`. In local telemetry, a subagent named exactly
  `dev-reviewer` or `architect-reviewer` is attributed to that role instead of `other` from the
  next extraction. See `docs/process-metrics.md`.
- The estimation package lists "Review skills" instead of specialized reviewers, and the estimators
  are the Dev, the `dev-reviewer` (one estimate for all its runs), the `ux-reviewer` when the package
  lists `ux-review`, and `qa`; a Dev's role list without a product owner may name only those.
  `docs/process-metrics.md` maps the former roles to the new ones for comparing metrics across the
  switch, and the M6 row of the `reviewer` origin of the monthly report is labelled "reviewer and
  dev-reviewer".
- A Review or Architecture phase run by another AI runs the `dev-reviewer` once per review skill
  (`second_ai.py run --kind role --role dev-reviewer --skill <review skill>`, `change-review` by
  default, a closed list), each run with the earlier findings of its own review skill in
  `--previous`, and the `architect-reviewer` with `--proposal`; the old role names are usage errors
  (see Removed). A `dev-reviewer` result also has `skill`, the review skill of the run. The engine composes
  their definitions from the role's source and the review part as the generator does, with the same
  checks as any definition, and `plan` checks the `dev-reviewer` with every review skill. The
  architecture answer's `specialized_reviewers` also accepts the review skill names, still `v: 1`; a
  former reviewer and its review skill named together count as one name repeated, which discards the
  answer. The consent text says a run sends the role's definition and the rules and skills it cites,
  the run's review skill included. The ask-before-run rule also covers changes in `core/reviewers`
  and `core/skills`.
- If you installed from `main` before this change, the effort `auto` of a phase line now follows a
  new band of the task's story points: `medium` for 1, 2 and 3, `high` for 5 and 8, `xhigh` for 13
  (the band first merged on `main` gave `high` for 3 and 5 and `xhigh` for 8 and 13), so that
  smaller tasks spend less time and cost. The rest of `auto` is unchanged. The band comment of a
  `~/.config/ifdev-agent-team/config.md` created from that earlier `main` is outdated:
  only you correct it, by hand, because the toolkit never changes that file. See
  `docs/second-ai.md` and decision record 0009.
- The `process-metrics` skill takes its local directory from the toolkit settings: when
  `PROCESS_METRICS_DIR` is empty or unset, the main agent reads the `- Local directory:` line of
  the `## Process metrics` section with `toolkit_settings.py get metrics.dir`. When neither gives a
  directory (set nowhere, not usable or a usage error), the records go to the final report with a
  single notice, as before, and the directory keeps its rules (absolute, existing, not a symbolic
  link, outside the repository). The documented extraction command uses the same directory. See
  `docs/process-metrics.md`.
- The `git-workflow` rule's board has a new status, Refinement, between Backlog and To Do: taking an
  item out of Backlog is still your prioritization decision, to Refinement when its requirements,
  technical decisions or design still have to be defined, or straight to To Do when it is already
  refined. Your request to refine an item lets the main agent move it from Refinement to To Do once
  its acceptance criteria and decisions are confirmed, whether or not delivery is authorized, and it
  stays in Refinement while a blocking question waits for you.
  `process-metrics v1` records accept the new `status` value `refinement`, still in `v1`; a reader
  written before it counts those transition lines as rejected, and no derived time changes (the
  delivery time still runs from Doing to the first entry into To Homologation). Existing GitHub
  Projects need the Refinement option added to their `Status` field, between Backlog and To Do;
  on a board without it, the agent reports it, proposes adding it and continues without that move.
- Observability is part of building application code, not only infrastructure: the observability
  step of the `devops` skill, the single source of the guidance, now also asks that every failure a
  change introduces be detectable and diagnosable (logged once, where it is handled, with the
  correlation and context needed, never swallowed), that the project's own logging, metrics and
  tracing conventions be followed, and says it applies to services, jobs, asynchronous processing
  and external integrations. The `java-spring-dev`, `supabase-dev`, `flutter-dev` and `web-dev`
  skills gain a short observability item with the stack's native features, pointing to that step,
  and flag a third-party monitoring or crash-reporting SDK for the security and privacy reviews.
  See decision record 0012.
- The `analyst` and `po` agents now filter every question before recording it for you: a question
  is blocking only when only the business owner (you or the client) knows or decides the answer,
  a slice would be blocked or a rule invented without it, and the answer is not already, even in
  part, in the request, the documentation, the decisions or the conversation. A question that
  fails the filter becomes a recorded assumption, with its reason and how to reverse it, or is
  dropped. Technical decisions (stack, architecture, infrastructure, code standards) are no longer
  asked to the client: the team takes them, or the `architect` agent takes them to you when they
  need a decision. The `ux` agent gets the same filter in a later change.
- The `dev`, and the main agent when it holds the Dev role, now develops test first, in the red →
  green → refactor cycle the `testing` rule defines in its new "Test first" section: for each new or
  changed behavior it writes or adjusts the test, sees it fail for the expected reason, implements
  the minimum to pass and only then simplifies with the tests green; for a bug, the regression test
  (the `debugger`'s, when it ran) fails before the fix. A refactoring without behavior change,
  documentation, declarative configuration, generated code or a boundary that cannot be exercised
  locally is exempt, with the reason in the report. The `dev`'s report states, for each behavior,
  the test written first and the failure observed (command and summarized result), or the
  exception; the reviewer and QA check that record, not the commit order. The `verify-changes`
  skill checks the record and the `devops` skill points to the rule. The cycle is not configurable
  per project.
- The `po` and `analyst` agents accept meeting transcripts and notes as a source, handed over
  without personal data (people replaced by roles), following the `discovery` skill: they separate
  what was decided, what stayed open and what was not discussed, without inventing rules to fill
  the gaps. The blocking questions that pass the question filter go to a questions file in the
  product location the main agent names, which the `po` alone writes, versioned and delivered
  through the pull request with its other files. The `analyst` stays read-only: it reads the
  answers as a source and returns its questions in the file's format, and the main agent starts
  the `po` to append them and record the answers the `analyst` applied, also when no `po` ran for
  the task; without a named file, its questions still reach you in the chat.

### Removed
- The `reviewer`, `security-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer`,
  `api-reviewer` and `architecture-reviewer` agents, which the review pairs replaced: they are no
  longer generated or installed for Claude Code or Codex, and rerunning `./scripts/install.sh` (or
  `./scripts/uninstall.sh`) removes their links in `~/.claude/agents/` (from either source path an
  earlier version linked) and their unmodified copies in `~/.codex/agents/`, keeping a copy you
  edited or a file of yours at those paths with one "kept" line each. The team now has fourteen
  agents. In the second validation, `second_ai.py run --kind role --role` with any of these names is a
  usage error (exit 2) instead of a run, and `plan` lists only `architect` and `architect-reviewer`
  in Architecture and `dev-reviewer` and `ux-reviewer` in Review; `--role ux-reviewer` still runs.
  The `process-metrics v1` records, their readers and the benchmark's role taxonomy keep accepting the
  former names, for the records and transcripts written before.
- The toolkit's own notifications: the Claude Code `Stop`, `StopFailure` and `Notification` hooks,
  the opt-in Codex `notify` adapter, the shared desktop, sound and bell notifier and
  `docs/notifications.md`. Claude Code and your terminal or editor notify you on their own. The
  installer no longer adds hook entries to `~/.claude/settings.json` and never creates that file;
  when `claude` is installed or recorded, it and `uninstall.sh` remove the three entries earlier
  versions added, exactly as they added them, before changing any link, with a backup, keeping every
  other setting, and remove the old links in `~/.claude/hooks/` and `~/.codex/notify/`.
  `status.sh` no longer reports hooks. The `claude` target now has forty-five items and the `codex`
  target forty-two (twenty-eight links and fourteen copies), two of them shared. The settings drop
  `## Notifications`, `notify.desktop` and `notify.sound` (`get` refuses them as a usage error), and
  `IFDEV_AGENT_NOTIFY` and `IFDEV_AGENT_SOUND` have no effect; a settings file that still holds
  `## Notifications` stays valid, its `- Desktop:` and `- Sound:` lines are ignored (any other line
  there is a problem, as in any section) and `check` prints a notice that the section can be removed
  (decision record 0009, amendment of 2026-12-10).

### Fixed
- A record of `~/.ifdev-ai-tools/copies` whose Codex agent copy you replaced with a symbolic link is
  now dropped the next time the installer or the uninstaller rewrites that file, so it no longer
  stays recorded as the toolkit's copy. Uninstalling the `codex` target rewrites the file for such
  a record too.
- `uninstall.sh --dry-run` now also lists the cleanup of `~/.ifdev-ai-tools/copies`: each record
  of a managed Codex agent copy it would forget (`would forget the copy record: …`) and the
  malformed records, or records of copies replaced by a symbolic link, it would drop. Records of
  retired copies are still dropped without being listed. It still changes nothing.
- `docs/installation.md` now names adopted Codex agent copies as the installer reports them,
  `adopted:` (`would adopt:` in a dry run), instead of "unchanged".

### Upgrade
1. `git pull`, then rerun `./scripts/install.sh` (it is idempotent) to link the new
   `process-metrics` skill for each installed target. Until you do, the global instructions name a
   skill that is not installed yet: the main agent reports it and continues without records.
2. To decide ahead of the question, add `process-metrics: on`, `process-metrics: local` or
   `process-metrics: off`, alone on its line, to the project's root `AGENTS.md` (Codex does not read
   a line that is only in `CLAUDE.md`). For `local`, set `PROCESS_METRICS_DIR` to an absolute
   directory outside every repository.
3. The estimation step changes twelve agent definitions: rerun `./scripts/install.sh` so the Codex
   agent copies in `~/.codex/agents/` are updated (the Claude Code agents are links and follow the
   checkout). If you read `process-metrics v1` comments with your own tools, make them accept the
   planning block's `requested_by`, the estimate's `assumption` and the `estimate_blocked` record
   before the estimation step posts with `process-metrics: on`, and take the first move to Doing
   from the board's events, as the updated reader rule says.
4. If you already use the `process-metrics` extractor, copy the export command of
   `docs/process-metrics.md` again: exports made with the earlier one are refused
   (`missing_field`). Extract again with `--previous`, which still accepts your `invocations.csv`:
   the earlier `issues.csv` and `role_effort.csv` lack the new columns, and the monthly report
   (`pm_report.py`) refuses them. Set `escaped_tracking_since` once you label escaped defects. An issue with
   more than 100 references from issues and pull requests now stops the run
   (`nested_page_incomplete`): add it to `skip_issues`, but copy `invocations.csv` first, since
   skipping also drops the rows kept by `--previous` and can change the links of escaped defects.
   The extractor is not installed, so this needs no installer rerun.
5. Rerun `./scripts/install.sh` to link the new reader of the toolkit settings at
   `~/.local/share/ifdev-agent-team/settings` and the runtime of the second validation at
   `~/.local/share/ifdev-agent-team/second-ai`, and to create `~/.config/ifdev-agent-team/config.md`
   from `config.example.md` (an existing file is left untouched). On a machine where `~/.local` or
   `~/.local/share` is a symbolic link, the installer, also when uninstalling, refuses before
   changing anything, as for any symlinked parent. When your home directory or `~/.config` is a
   symbolic link, belongs to another user or can be written by its group or by others, the installer
   does not create `config.md`, warns `not created: …` and installs the rest. When
   `~/.config/ifdev-agent-team` is in that state, the installer (not the uninstaller) refuses before
   changing anything: fix it first (`./scripts/install.sh --dry-run` shows `skipped` or `refused` and
   the reason).
6. If you read `process-metrics v1` records with your own tools, accept `architecture-reviewer` in
   `role`. The agent itself is replaced by the `architect-reviewer` in this release: steps 14 and 15
   install the one and remove the other.
7. Rerun `./scripts/install.sh` to link the new `second-ai` skill for each installed target; until you
   do, the global instructions name a skill that is not installed and the main agent continues without
   it. To use the second validation by Codex, create its dedicated home and log in there once, in your
   own terminal (see `docs/second-ai.md`), then tick `Review: Codex` and allow the project by hand.
   `plan` and `run` refuse a checkout whose `second-ai` or `settings` files others, or a group shared
   with other users, can write; group write by your own private group (a umask of 002 with one group
   per user) is accepted. With a shared group, run `chmod -R g-w` on those two directories. The
   directories on the way to the dedicated home (`~/.local`, `~/.local/state` and
   `~/.local/state/ifdev-agent-team`) must not be writable by the group or others (`chmod go-w`).
8. If you ticked `- [x] Testing: Codex` before this release, when it was reported as not supported
   yet, it now runs in each `qa` cycle of every allowed project, without a new question, and runs the
   project's tests there, whose output goes to the provider. Untick the line to keep it off. Nothing
   needs reinstalling.
9. If you ticked `- [x] Testing may write new tests` before this release, when it was reported as not
   supported yet, Codex now proposes test files in each `qa` cycle, and the ones the team's
   `dev-reviewer` approves are written into the project, run by the `qa` agent and committed and pushed with the
   change, without a new question; they may repeat what Codex read. Untick
   the line to keep them out. Nothing needs reinstalling: `apply` and its module come with the
   linked `second-ai` directory.
10. A Claude phase line with a model alias or an effort, written before this release when it was
    reported as not supported yet, now applies to every role of that phase when Claude Code conducts,
    without a new question; remove it or change it to keep the defaults. A toolkit older than this
    release refuses a settings file with the effort `auto`. Rerun `./scripts/install.sh` so the Codex
    copy of the `architect` agent gets its estimation pointer. If you read `process-metrics v1` records
    with your own tools, make them accept `points`, `story_points` and an `architect` in
    `estimate_blocked` before planning blocks with them are posted with `process-metrics: on`.
11. Rerun `./scripts/install.sh` to link the new `delivery` skill for each installed target and to
    refresh the Codex copies of the `dev`, `devops` and `qa` agents. Until you do, the `dev` cannot
    read the skill its delivery invocation names. If your project's instructions expect the main
    agent to implement or deliver, a delivery invocation of the `dev` now does it.
12. Rerun `./scripts/install.sh` to link the fourteen new role skills for each installed target and to
    refresh the Codex copies of every agent. Until you do, an agent cites a skill that is not installed
    and works without its checklist. A personal skill already installed under one of the new names (for
    example `~/.claude/skills/devops`) is moved to the backup directory on reinstall; `--dry-run` lists it
    as a backup first, so rename it and restore it from the backup. The agents read the installed global
    copy by path; rename a project skill with the same name to avoid confusion.
13. If you read `process-metrics v1` records with your own tools, make them accept `dev-reviewer`
    (review verdicts, findings and estimates) and `architect-reviewer` (verdict `none`) in `role`
    before those reviewers record with `process-metrics: on` or `local`. Nothing needs reinstalling.
14. Rerun `./scripts/install.sh` to link the new `dev-reviewer` and `architect-reviewer` agents for
    Claude Code and to copy their two new files into `~/.codex/agents/` for Codex. Until you do, the
    global instructions name agents that are not installed: the main agent reports it and runs the
    review in a separate context, as for any unavailable role. The `reviewer`, the specialized
    reviewers and the `architecture-reviewer` are retired (step 15); if your project's instructions
    name them, switch to the `dev-reviewer` with the matching review skill and to the
    `architect-reviewer`. A review in progress when you pull straddles the switch, and its
    records read that way (the former names in its earlier cycles, `dev-reviewer` after): finish the
    reviews in progress before you pull. An issue estimated before the pull and reviewed after it reads
    `planned_not_run` for the former reviewers and `unplanned` for `dev-reviewer`: pull before an
    issue's estimation step or after its review. If you read the second AI's results with your own tools,
    accept the review skill names in `specialized_reviewers` and the `skill` key of a `dev-reviewer`
    run.
15. Rerun `./scripts/install.sh` to remove the retired agents: the links of `reviewer`,
    `security-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer`, `api-reviewer`
    and `architecture-reviewer` in `~/.claude/agents/` and their unmodified copies in
    `~/.codex/agents/`; a copy you edited, or your own file at one of those paths, is kept and reported
    once. If your project's instructions or your own scripts name them, use the new roles:

    | Retired | Use instead |
    | --- | --- |
    | `reviewer` | `dev-reviewer` (with the `change-review` skill, its default) |
    | `security-reviewer` | `dev-reviewer` with the `secure-code-review` skill |
    | `privacy-reviewer` | `dev-reviewer` with the `privacy-review` skill |
    | `db-reviewer` | `dev-reviewer` with the `db-review` skill |
    | `performance-reviewer` | `dev-reviewer` with the `performance-review` skill |
    | `api-reviewer` | `dev-reviewer` with the `api-review` skill |
    | `architecture-reviewer` | `architect-reviewer` |

    Keep these names reserved for project agents: no global agent has them any more, but the
    `process-metrics v1` records and the benchmark still read them as roles of the toolkit. With another AI
    running a phase, `second_ai.py run --kind role --role <retired name>` now exits 2 with a usage
    error that names the run replacing it (`--role dev-reviewer --skill <review skill>` or
    `--role architect-reviewer`). Records already published with the former names stay valid. Since
    the retired agents of both targets are checked on every run, a `~/.codex/agents` or
    `~/.claude/agents` that is a symbolic link stops the installer and the uninstaller before any
    change even on a machine with one target, as any symlinked parent does: replace it with a real
    directory and rerun (see the troubleshooting of `docs/installation.md`).
16. Rerun `./scripts/install.sh` to link the new `discovery` skill for each installed target and to
    refresh the Codex copies of the `po` and `analyst` agents. Until you do, those agents cite a
    skill that is not installed and work from the request and the documentation as before.
17. A Codex phase line with a model or an effort, written before this release when it was reported as
    not supported yet, now applies to every role of that phase when Codex conducts, without a new
    question; remove it or change it to keep the defaults (issue #136). The Codex global instructions
    are a link to the checkout, so updating the checkout brings the sentence that applies it.
18. Rerun `./scripts/install.sh` right after the `git pull` that brings the removal of the
    notifications: until you do, the hook entries an earlier version added to
    `~/.claude/settings.json` point to a script that no longer exists, and Claude Code may report a
    hook error when a turn ends or it needs you. The installer removes those three entries (backing
    the file up first into `~/.ifdev-ai-tools/backups/`) and the old links in `~/.claude/hooks/` and
    `~/.codex/notify/`. A hook entry you edited by hand, with another path, is kept: remove it
    yourself. If you added the `notify` line to `~/.codex/config.toml`, remove it by hand; the toolkit
    never edits that file. The `## Notifications` section of `~/.config/ifdev-agent-team/config.md`
    is ignored and may be deleted, and `IFDEV_AGENT_NOTIFY` and `IFDEV_AGENT_SOUND` no longer have any
    effect, so you may drop them from your shell profile.

## 0.2.0 - 2026-11-12

### Added
- Blank-line rule in `engineering-principles` (Clean Code): one blank line before and after `if`,
  `switch`, `for`, `while`, `do` and `try` blocks, and before a `return` that is not the only
  statement of its block or function, except right after a block opens, before it closes, between
  a block and its continuation (`else`, `catch`, `finally`, the `while` of a `do`) and under a
  comment above the statement. The project's formatter or
  linter takes precedence.
- OpenAI Codex target: `install.sh --target codex` (or `--target all` for Claude Code and Codex)
  links `~/.codex/AGENTS.md` (the team process with the three rules inside, generated into
  `dist/codex/`), one custom agent per role in `~/.codex/agents/<role>.toml` (a copy, see Fixed), the skills in
  `~/.agents/skills/` and the shared notifier in `~/.codex/notify/`. Roles start with
  `spawn_agent` and `fork_turns: "none"`; Codex does not enforce read-only roles, so they are
  read-only by instruction and report any edit. An existing `~/.codex/AGENTS.md` is backed up and
  replaced, `~/.codex/AGENTS.override.md` only triggers a warning, and `~/.codex/config.toml` is
  never edited. The Codex `notify` adapter is shared by both targets: uninstalling one keeps it
  while the other stays installed. `work-session` stays out of Codex's implicit skill use.
  `context_budget.py` reports the always-loaded context per target.
- `install.sh --target claude` and `uninstall.sh --target claude` (repeatable; `all` means every
  available target) choose what to install or remove; `claude` is the only target so far. The
  installed targets are recorded in `~/.ifdev-ai-tools/targets`: a bare `install.sh` reinstalls
  them and a bare `uninstall.sh` removes them. A machine installed before targets were recorded is
  detected as `claude`; on a machine with nothing installed, a bare `install.sh` refuses and
  changes nothing until a target is chosen.
- Mobile-first rule for websites and web applications in the `web-dev` skill. The phone layout comes
  first: base CSS for the phone, wider screens added with `min-width` queries, touch-sized targets,
  and checks at phone width first. The global instructions, the Dev, the UX designer, the UX
  reviewer and QA now follow it, unless the project documents otherwise.
- `designer` global agent: a senior visual and brand designer for logos and monograms, visual
  identity (palette, typography, icon and favicon, lockups, usage rules) and graphic assets. It
  proposes several distinct options with their rationale, respects the user's references and
  constraints, checks legibility at small sizes and on light and dark grounds, delivers an SVG
  master with raster previews, flags font and asset licensing and writes only design files where
  the main agent says. It runs when a request creates or changes a logo, visual identity or brand
  assets, before the `ux` agent when both apply.
- `scripts/context_budget.py`: lists the files loaded in every session (`claude/CLAUDE.md` and the
  rules without `paths`) with bytes and estimated tokens (`ceil(bytes / 4)`, not a tokenizer
  count). `docs/development.md` records the current baseline as an estimate.
- Per-project customization guide (`docs/customization.md`) for teams adopting the toolkit: what
  stays global and what goes in each project, the precedence rule, how project `CLAUDE.md`,
  `AGENTS.md`, path-scoped rules, agents and skills load, which global defaults a project may
  override (no board, no `CHANGELOG.md`, stricter Git workflow, own validation commands) and
  common pitfalls. Minimal templates for a project `CLAUDE.md`/`AGENTS.md`, a path-scoped rule and
  a read-only project reviewer are in `docs/templates/project/`.
- Apache License 2.0 (`LICENSE`), mentioned in the README.
- Stack skills `flutter-dev`, `web-dev` and `supabase-dev`: guidance for Flutter apps, web front
  ends (Angular, Astro and similar) and Supabase backends (structure, state, accessibility,
  platform, security and privacy pitfalls, test levels and local-only verification). The agents
  whose work touches that stack read them; project rules still win.
- `java-spring-dev` stack skill for Java services with Spring Boot (layering, validation, error
  mapping, transactions, JPA and migrations, configuration and secrets, security, test slices).
- `safe-refactor` skill: refactoring without behavior change (confirm the reason, characterization
  tests first, small verified steps, refactor separate from behavior changes). The Dev reads it
  when the task is a refactoring.
- `e2e-testing` skill: acceptance and end-to-end tests derived from acceptance criteria (choice of
  level, stable selectors and waits, isolated synthetic data, flakiness, local-only runs). QA reads
  it before writing acceptance tests.
- "Reuse and simplicity" section in `engineering-principles.md`: search for existing code before
  writing new code, extract abstractions only when they pay off, and simplify the change once the
  tests pass.
- Project board rule in `git-workflow.md`: a product that uses a GitHub Project tracks its
  development work there with the statuses Backlog, To Do, Doing, Review, To Tests, Testing, To
  Homologation, Homologation, To Deploy and Done. With delivery authorization the main agent creates
  the task's issue and moves it up to To Homologation (and back to Doing on findings); Homologation,
  To Deploy and Done follow the human merge, homologation approval and authorized deployment.
- `debugger` global agent: a read-only senior debugger that reproduces a bug, failing check or
  regression with unknown cause, finds the root cause with evidence and reports the proposed fix and
  the regression test, before the Dev. It never edits files or touches the user's working tree.
- `api-reviewer` global agent: a read-only specialized review that runs alongside the Reviewer only
  when the change adds or changes a contract consumed outside its deployable unit or published
  (cross-service endpoints and events, webhooks, public interfaces) or an external integration:
  compatibility, versioning, errors, idempotency, pagination and limits.
- `metrics-analyst` global agent: defines success, input and guardrail metrics, tracking plans,
  dashboards and experiment designs for a goal or feature, and analyzes only aggregated or synthetic
  data, writing only analytics documents where the main agent says.
- `po` global agent: a senior product owner that turns a product goal or idea into epics and user
  stories with story-level acceptance criteria, a prioritized backlog with reasons and a release or
  MVP cut, writing only product files where the main agent says. It runs before the team when the
  user asks for stories, a backlog, a roadmap or prioritization; the `analyst` accepts a confirmed
  story as input.
- `tech-writer` global agent: a senior technical writer for documentation that needs more than a
  changelog entry (user guides, README and setup, API references, runbooks, release notes). It
  verifies what it documents against code and tests and edits only documentation files.
- `privacy-reviewer`, `db-reviewer` and `performance-reviewer` global agents: read-only specialized
  reviews that run alongside the Reviewer only when the change touches personal data flows (purpose,
  consent, minimization, retention, data subject rights, sharing); the schema, migrations, database
  functions or access policies; or hot paths, large data, caching, concurrency or a performance
  target, respectively.
- `architect` global agent: a read-only senior software architect that runs after the Analyst only
  when a change needs a technical decision (new modules or services, integrations, data model or
  tenancy changes, cross-cutting concerns, technology choices, scale or cost). It compares options
  and proposes a recommendation, boundaries and contracts, risks, an implementation slicing and a
  draft decision record. The Dev follows the confirmed decision and the Reviewer checks the diff
  against it.
- `devops` global agent: a senior DevOps engineer that holds the Dev role for CI/CD, build and
  container configuration, infrastructure as code, environments, observability (logs, metrics,
  traces, alerts, SLOs) and release automation, or works with the Dev on separate slices when a
  change spans application and infrastructure. It verifies only locally (lint, build, dry run or
  plan against local or mocked state), treats any command that contacts a real environment as a
  remote step, never deploys or applies, and lists the remote steps that need the user's
  authorization.
- `ux` global agent: a senior UX designer that turns the objective and acceptance criteria of a
  new or redesigned user-facing flow into flows, a screen inventory with every state, interaction
  and accessibility notes, copy and, when asked, a low/mid-fidelity prototype. It writes only design
  files in the location the main agent names and never edits production code, tests or
  configuration. The team in `claude/CLAUDE.md` and `work-session` run it after the Analyst when a
  request creates or substantially changes screens or navigation, and the `ux-reviewer` checks the
  implementation against the confirmed design.
- `dev` and `qa` global agents. Together with `reviewer` they form the Dev → Reviewer → QA
  team that `claude/CLAUDE.md` now requires for every change to executable behavior.
- Global changelog rule: projects with a `CHANGELOG.md` keep the Unreleased section current and use
  `0.y.z` before an official 1.0.0.
- Validator check that read-only agents (`analyst`, `architect`, `reviewer`, `ux-reviewer`,
  `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer`,
  `debugger`, `qa`) block Write and Edit.
- `analyst` global agent: a read-only senior requirements analyst that turns a new feature, a
  business-rule change or an ambiguous request into scope, numbered testable acceptance criteria,
  blocking questions, recorded assumptions, risks and a suggested slicing.
- `ux-reviewer` and `security-reviewer` global agents: read-only specialized reviews that run
  alongside the Reviewer only when the change alters a user interface, or touches authentication,
  data access, secrets, permissions, backup or transfer configuration, or dependencies,
  respectively. Project-specific reviewers complement them.
- Validator check that every required or read-only agent is also listed in `MANAGED_ITEMS`.

### Changed
- A product's GitHub Project is now the complete record of its work: every executed or planned
  task has an issue, including manual operations and external setup. A knowledge-base page named
  by the project's instructions (for example a Notion page) holds the product's general view. The
  project `AGENTS.md` template gains a **Work tracking** section for these links.
- Shorter, tool-agnostic README: what the team is, a flow diagram of the roles, compact role,
  skill and supported-tool tables, a build-and-install diagram and a quick start for Claude Code
  and Codex. The details moved to new guides: `docs/installation.md` (prerequisites, targets,
  installer guarantees, backups and manual restoration, upgrade, uninstall, what the toolkit owns,
  troubleshooting), `docs/team.md` (every role, when it runs and what it never does),
  `docs/notifications.md` and `docs/development.md` (layout, validator, context budget baseline).
  `docs/customization.md` and the project templates now start from `AGENTS.md`, which every tool
  reads and a short `CLAUDE.md` imports.
- `install.sh` also refuses, before changing anything, a managed source below a symlinked
  directory of the checkout, so every installed link loads content from the checkout itself.
- New source layout: the tool-neutral instructions, rules, agents and skills live in `core/`,
  tool-specific files (the Claude hook, the Codex `notify` adapter) in `targets/`, and the files
  Claude Code loads (`CLAUDE.md` and the agents) are generated into `dist/claude/` by
  `scripts/build_targets.py` and committed. Agents declare `read_only` instead of tool lists. Claude
  Code loads the same files with the same agent tool lists, and the same thirty-three destinations
  are installed. The validator checks that `dist/` is up to date.
- The instructions, rules, agents and skills no longer name Claude Code paths or tools: they refer
  to rules, skills and roles by name ("the `testing` rule", "the `web-dev` skill"), say "the
  project's instructions" (defined once in the global instructions as `AGENTS.md` plus the tool's
  own project files, such as `CLAUDE.md` and `.claude/`) and "the request that invoked this skill"
  instead of `$ARGUMENTS`. The meaning of every rule and role is unchanged. For Claude Code, a short
  note at the top of `~/.claude/CLAUDE.md` and a footer in every agent say that roles are the
  subagents of the same name and where the rules and skills are. The global instructions also say
  what to do in a tool that cannot start a role in a fresh context: a new session per role with a
  written hand-off, or report "independent review not performed" and PARTIAL. The validator
  rejects tool-specific paths and wording in `core/`.
- The opt-in Codex notify adapter uses the shared notifier in `~/.codex/notify/` when it is
  installed there and falls back to the one in `~/.claude/hooks/`.
- The project is renamed from `ifdev-ai-tools` to `ifdev-agent-team`. GitHub redirects the old URL,
  existing clones keep working, and the state directory stays `~/.ifdev-ai-tools`. Rerun
  `./scripts/install.sh` only if you move or rename your local checkout.
- Project board rule: new `Canceled` status after Done for discarded items. Canceling is the
  user's decision; the agent proposes it with the reason, closes the issue as not planned once the
  user agrees and only proposes closing the open pull request and branch.
- `qa` now writes the missing automated acceptance tests (integration, component or end-to-end,
  with the project's existing tooling) derived from the acceptance criteria, in test files only. It
  never edits production code, configuration or dependencies; a failing acceptance test is a
  finding for the Dev, and the Reviewer reviews the tests QA adds before delivery.
- `dev` searches for code to reuse before writing, reads the matching stack skill and simplifies
  the change once the tests pass; the `reviewer` reports missed reuse and abstractions without a
  real problem, with the simpler alternative.
- The `security-reviewer` leaves purpose, consent, minimization and retention to the
  `privacy-reviewer` and migration safety to the `db-reviewer` when they run.
- The `dev` and `devops` agents receive the confirmed architecture decision when the Architect ran,
  and the `reviewer` checks the diff against it; `work-session` runs the Architect after the Analyst
  when the team calls for it.
- The `dev`, `ux-reviewer` and `qa` agents receive the confirmed design when the UX designer ran:
  the Dev follows it, the UX reviewer checks the implementation against it and QA uses its screen
  states as scenarios.
- The `senior-reviewer` agent is renamed to `reviewer`.
- The `dev`, `reviewer` and `qa` agents are explicitly senior roles: their definitions now state the
  expected engineering judgment, risk focus and clear reporting.
- `install.sh` and `uninstall.sh` remove links left by retired items when they still point to this
  checkout, and report the count; anything else at a retired path is kept untouched.
- `work-session` runs the Reviewer and QA roles before delivery, with a single documented exception
  for documentation-only or trivial changes.
- The team flow in `claude/CLAUDE.md` is now Analyst → Dev → Reviewer → QA. The Analyst runs
  first for new features, business-rule changes and ambiguous requests, and is skipped for small
  fixes, text or style adjustments, refactors without behavior change and requests with clear
  acceptance criteria. Blocking questions go to the user; without an answer, only unblocked
  slices proceed and the result is PARTIAL (or BLOCKED). Reviewer and QA stay mandatory; the UX and
  security reviewers join the Reviewer only when their criteria apply, and never for
  documentation-only or trivial changes.
- `work-session` runs the Analyst before planning when the request needs requirements, and the
  `dev` and `qa` agents use the Analyst's acceptance criteria when it ran.
- The Claude Code `Stop` hook always sends its "complete" notification; the
  `IFDEV_SUPERVISED_CLAUDE` variable no longer silences it.
- The validator treats a retired item's source as gone when only Git-ignored leftovers (such as
  `__pycache__/`) remain in the checkout.

### Removed
- Codex supervision: the `supervise-claude` Codex skill (with its references and helper scripts)
  and the opt-in `ifdev-autonomous` Codex profile. Complete deliveries now run in Claude Code with
  the Analyst → Dev → Reviewer → QA team. The Codex `notify` adapter and the shared notifier stay.
- Validator checks that only applied to the supervision: the `codex/profiles/` settings checks and
  the exception that let the supervisor skill forbid Claude from delivering.

### Fixed
- Codex team agents could be listed but not started ("agent type is currently not available"):
  Codex does not load a custom agent file that is a symlink. `install.sh --target codex` now
  writes each `~/.codex/agents/<role>.toml` as a regular-file copy and records its checksum in
  `~/.ifdev-ai-tools/copies`. Rerunning the installer updates an unmodified copy, replaces an
  old link to this checkout with a copy, and backs up a copy you edited before replacing it.
  `uninstall.sh` removes only unmodified copies and keeps (and reports) edited ones. Because they
  are copies, agent changes reach Codex only after `./scripts/install.sh` runs again following
  a `git pull`. The install summary now also counts `copied` items. The `codex` target needs a
  working `shasum` or `sha256sum`: if neither passes a self-test, install and uninstall stop
  without changing anything, and a file whose checksum cannot be computed is never removed.

### Upgrade
Upgrading from 0.1.0:

1. `git pull`, then run `./scripts/install.sh` once (it is idempotent). It moves your links from
   the old `claude/` and `codex/` paths to the new sources (links to the old paths are relinked
   without backups; the old paths remain as compatibility links for this release only), records
   the `claude` target, links the 18 role agents (`po`, `metrics-analyst`, `analyst`, `architect`,
   `ux`, `designer`, `debugger`, `dev`, `devops`, `tech-writer`, `reviewer`, `ux-reviewer`,
   `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer`
   and `qa`) in `~/.claude/agents/` and the `flutter-dev`, `web-dev`, `supabase-dev`,
   `java-spring-dev`, `safe-refactor` and `e2e-testing` skills in
   `~/.claude/skills/`, and removes old links that still point to this checkout:
   `senior-reviewer.md` in `~/.claude/agents/`, the `supervise-claude` link in the Codex skills
   directory and `~/.codex/ifdev-autonomous.config.toml`. A real directory, a file or a link
   elsewhere at those paths is kept and reported. Until you run it, the main agent reports the
   missing agents and runs their roles in a separate context.
2. Stop selecting `codex --profile ifdev-autonomous`. A leftover `codex/skills/supervise-claude/`
   directory with only ignored `__pycache__/` files may remain in the checkout; it is unused and
   safe to delete.
3. To use the toolkit with Codex, review `./scripts/install.sh --target codex --dry-run` first if
   you keep your own `~/.codex/AGENTS.md` (it is moved to the backups, not merged), then run
   `./scripts/install.sh --target codex` once. The target is recorded, so a bare
   `./scripts/install.sh` reinstalls it; if you skipped step 1 on an install made before targets
   were recorded, adding Codex records `claude` too. A Claude-only install needs no action.
4. The Codex agents are copies, not links: rerun `./scripts/install.sh` after every `git pull` so
   they get the updated content. Only if you tracked `main` between releases and installed the
   `codex` target before this release: that rerun replaces the agent links in `~/.codex/agents/`
   with copies, without backups.

On a new machine, install with `./scripts/install.sh --target claude` (or `--target codex`, or
`--target all`); a bare run refuses until a target is chosen.

## 0.1.0 - 2026-10-17

### Added
- Global `CLAUDE.md`, engineering, testing and Git workflow rules.
- `senior-reviewer` agent, `work-session` and `verify-changes` skills.
- Codex `supervise-claude` skill, opt-in autonomous profile and cross-agent notifications.
- Safe, idempotent installer and uninstaller, static validator and tests.
