# Toolkit settings

For the owner of a machine: one personal file for the settings of the toolkit. It says which AIs you use, which AI, model and effort each phase should have, where a second validation by another AI may happen, and where the process metrics and the benchmark keep their files. The decisions behind it are in [decision record 0009](decisions/0009-toolkit-settings.md), which amends [decision record 0008](decisions/0008-second-ai.md).

## What works today

**Reading and checking the file**, and the **second validations of Architecture, Review and Testing by Codex**:

- with Claude Code conducting, a phase line that names Claude with a model alias (`sonnet`, `opus`, `haiku` or `fable`) or an effort applies them to every role of that phase that the main agent starts (see [Phase lines](#phase-lines)); with Codex conducting, a phase line that names Codex with a model of your account's catalog or an effort does the same, in every phase; with effort `auto`, the effort follows the task's estimate in story points. With Claude Code conducting, a Review or Architecture phase line that names Codex makes Codex run that phase's roles in place of Claude's, in an allowed project (see [Phases run by another AI](#phases-run-by-another-ai)). Running another phase with another AI, any phase with another AI while Codex conducts, and a full model id for Claude are **not supported yet**: the main agent asks you before such a phase;
- the second validation of Review (a review of the change) and the second validation of Architecture (a review of each architecture proposal, see [The review of an architecture proposal](#the-review-of-an-architecture-proposal)) run with Codex, through its commands `plan` and `run` (see [The second validation](#the-second-validation)) and the `second-ai` skill, which tells the main agent when to run them (see [In a session](#in-a-session)). The second validation of Testing checks the change against its acceptance criteria in each Testing cycle (see [The verification of a change against its criteria](#the-verification-of-a-change-against-its-criteria)); with `Testing may write new tests` ticked, it may also propose new test files, which enter the project only after the team's reviewer approves them (see [Proposed tests](#proposed-tests)). Codex needs its own login, made once by you (see [Codex](#codex));
- the process metrics take their local directory from `PROCESS_METRICS_DIR` when it is not empty, otherwise from the `metrics.dir` setting (see [Reading one setting](#reading-one-setting) and [Process metrics](process-metrics.md#where-records-go));
- the benchmark starts reading its settings in a later release; until then it keeps using its environment variables only.

You can write the file now; everything that is not executed yet is reported as "not supported yet".

## The file

`~/.config/ifdev-agent-team/config.md`, in the home directory of your user and outside every project. The installer creates it from [`config.example.md`](../config.example.md), at the root of the checkout, when it is absent: in a directory with mode 0700, with mode 0600 and with safe defaults (no AI ticked, no project allowed, a time limit of 20 minutes). After that it is your file: installing again, updating and uninstalling never change or remove it, in any state, even when it is not valid. To start again from the defaults, move it away and run the installer again.

Only you edit it, by hand, in a text editor. No tool and no agent writes in it: a project is allowed for the second validation only by a line that you wrote yourself. Your home directory comes from the user database of the system, never from `HOME`: when `HOME` is set to another directory, for example because a project's environment changed it, the commands below refuse and read nothing. No project setting or environment variable (`XDG_CONFIG_HOME` included) selects another file.

There is no field for tokens, keys or passwords, and unknown fields are refused. Do not put secrets in it: what you write in a model or a path is printed when the file is valid. Keep it readable by you only (`chmod 600 ~/.config/ifdev-agent-team/config.md`; the check prints a notice otherwise), and do not version it in a dotfiles repository: its paths and origins are personal.

```markdown
# Toolkit settings v1
<!-- Personal settings of the toolkit. -->

## AIs
- [x] Claude
- [x] Codex
- [ ] Cursor
- [ ] Antigravity

## Phases
- Architecture: Claude, model `opus`, effort `medium`
- Implementation: Claude
- Review: Claude, effort `auto`

## Second validation
- [x] Architecture: Codex, effort `high`
- [x] Review: Codex, model `gpt-6.2-astra`, effort `medium`
- [x] Testing: Codex
- [ ] Testing may write new tests

## Limits
- Timeout: 20 minutes

## Projects
- [x] `/srv/code/app` origin `github.com/acme/app`
- [x] `/srv/code/no-remote` origin `none`
- [ ] `/srv/code/client-app`

## Process metrics
- Local directory: `/srv/process-metrics`

## Benchmark
- Runs directory: `/srv/benchmark/runs`
- Tasks directory: `/srv/benchmark/tasks`
```

The model names and paths are only an example: use the ones your tools accept. The check does not know which models exist, except the aliases Claude Code accepts for a phase: `sonnet`, `opus`, `haiku` and `fable`.

The form is strict: the title first, then these seven headings (none is required, in any order, each once), one setting per line, exact names. Blank lines may go anywhere, and so may a comment that takes a whole line, `<!-- text -->`, without `--` or `>` in its text. Prose, tabs, invisible characters (variation selectors, as in some emoji, included), a byte order mark and other headings are refused, except `## Notifications`, a section of earlier versions: it may hold only `- Desktop: ` and `- Sound: ` lines, whatever their value, besides blank lines and comments (any other line is an unknown setting, as in any section), nothing in it is used, and the check notes that it can be removed. The file is UTF-8 with LF line endings, at most 64 KiB, and it is used whole or not at all.

- **AIs:** tick the ones you use. An AI that is not listed is not ticked. Every other line that names an AI needs it ticked, even when that line's own box is not.
- **Phases:** Analysis, Architecture, Design, Implementation, Review and Testing. A phase without a line is run by the principal AI, the one that conducts the session. The model and the effort are separate, optional fields, in that order; the effort is never taken from the model's name. The effort `auto` is accepted only on a phase line: the effort then follows the task's estimate (see [Phase lines](#phase-lines)). For Claude, a phase applies only a model alias (`sonnet`, `opus`, `haiku` or `fable`); a full model id stays valid in the file, is never converted and is reported as not supported. For Codex, a phase applies any model, a slug of your account's catalog written exactly as Codex names it; the check never validates it, and Codex accepts or refuses it only when a role starts. A toolkit older than this release refuses a file with the effort `auto`.
- **Second validation:** Architecture, Review and Testing are switched on and off separately, and only Codex can do them. Each line decides only for its own kind: a ticked Review does not switch on the review of architecture proposals or the Testing one, nor the reverse. `Testing may write new tests` can be ticked only with Testing ticked; it lets the second AI propose new test files, which the team's reviewer reviews before they are written (see [Proposed tests](#proposed-tests)).
- **Limits:** the time limit of one second validation, from 1 to 60 minutes; 20 without the line.
- **Projects:** where the second validation may happen. `[x]` allows a project, matched by the absolute path of its main working tree and by its origin (`host/owner/repository`); `none` is only for a project with no remote at all, and a project whose origin cannot be written in this form cannot be allowed. `[ ]` forbids it whatever its origin, and it also covers the directories below it and the same directory reached through a symbolic link or `..` (an allowed line, instead, must be the main working tree's real path, without links). A project that is not listed is not allowed. A project's own `second-ai: off` still wins.
- **Process metrics and Benchmark:** the operational settings below. A path is absolute and normalized: from `/`, without `~`, `.`, `..`, doubled or final slashes, between backquotes.

### Settings

| Section | Line | Value [default] | `get` name | Variable |
| --- | --- | --- | --- | --- |
| AIs | `- [x] Name` or `- [ ] Name` | see [AIs](#ais) [none ticked] | — | — |
| Phases | ``- Phase: AI, model `m`, effort `e` `` | a ticked AI; model and effort optional, effort `auto` follows the task's estimate [the principal AI] | — | — |
| Second validation | `- [x] Architecture: Codex`, `- [x] Review: Codex`, `- [x] Testing: Codex`, `- [x] Testing may write new tests` | Codex only, ticked [off] | — | — |
| Limits | `- Timeout: n minutes` | 1 to 60 [20] | — | — |
| Projects | ``- [x] `path` origin `origin` ``, ``- [ ] `path` `` | allowed or forbidden [none allowed] | — | — |
| Process metrics | ``- Local directory: `path` `` | the directory of the local records [not set] | `metrics.dir` | `PROCESS_METRICS_DIR` |
| Benchmark | ``- Runs directory: `path` `` | where the benchmark writes its runs [not set] | `bench.runs-dir` | `BENCH_RUNS_DIR` |
| Benchmark | ``- Tasks directory: `path` `` | where the benchmark reads its tasks [not set] | `bench.tasks-dir` | `BENCH_TASKS_DIR` |

The settings of the AIs come from the file only. For an operational setting, the value in effect is a command's own flag, then its environment variable when it is set and not empty, then the file, then the default. An empty variable counts as absent; any other value that is not valid is an error, and then the file is not used either.

## AIs

| AI | In a phase | In the second validation | Efforts |
| --- | --- | --- | --- |
| Claude | yes, with a model alias `sonnet`, `opus`, `haiku` or `fable` | no | `low`, `medium`, `high`, `xhigh`, `max` |
| Codex | yes | Architecture, Review, Testing | `minimal`, `low`, `medium`, `high`, `xhigh`, `max`, `ultra` |
| Cursor | no adapter yet | no adapter yet | none |
| Antigravity | no adapter yet | no adapter yet | none |

The efforts of Codex were verified on 2026-12-04 with codex-cli 0.167.2: its models list `low` to `max`, most of them also `ultra`, and its API also lists `minimal`. A model may accept fewer efforts than its AI; the check does not know that, and a run with an effort the model refuses ends with `exit_error` (a role started by `spawn_agent` does not start, see [Phase lines](#phase-lines)).

## Checking it

Once the toolkit is [installed](installation.md) for any target:

```bash
python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/settings/toolkit_settings.py" check
```

`python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/second-ai/second_ai.py" check` runs the same check.

It needs Python 3.9 or newer, with no other package, and refuses to run without these two options:

- `-I` keeps Python from loading modules of the current directory or of `PYTHON*` variables;
- `-S` keeps it from running the startup files (`.pth`) of the packages of an environment.

`-B` avoids writing caches in the checkout, and the command never reads them. The options cannot protect you from `python3` itself: it must not come from a project, so leave any virtual environment first (or write the full path of your system's Python). The command loads its own modules only from the source files of the `settings/` directory of its own checkout, so other files placed there, also ones that Git ignores, are not loaded instead of them. What remains is a direct edit of those source files: do not let anyone else write in the checkout.

| Exit status | Meaning |
| --- | --- |
| 0 | the file is valid and the settings in effect are printed, or there is no file |
| 1 | the file has problems, all listed, or `HOME` is not your home directory; nothing in the file is used |
| 2 | wrong arguments, a missing `-I` or `-S`, or an output that cannot be written; it says nothing about the file |

With a valid file, the output says:

- **AIs:** `on` or `off`, and for the ones that are on whether their executable is found in the absolute directories of `PATH`. It is only looked for, never started, and it does not change the result.
- **A Claude phase with a model alias or without a model, and an effort or a model:** `applied when Claude conducts; with another AI conducting, the main agent asks first`, with `the effort follows the task's estimate` added for the effort `auto`.
- **A Claude phase with a full model id:** `model not supported by Claude Code, which accepts sonnet, opus, haiku or fable; the main agent asks first`. The model is never converted.
- **A Codex phase with a model or an effort:** `applied when Codex conducts; with another AI conducting, the main agent asks first`, with `the effort follows the task's estimate` added for the effort `auto`. The model is never checked: Codex accepts or refuses it when a role starts.
- **A Review or Architecture phase that names Codex:** `runs the roles in place of the main AI's when Claude conducts, in an allowed project`, then `, and when this AI conducts` without a model or an effort, or `, and applied when this AI conducts` with one, then `; otherwise the main agent asks first` (see [Phases run by another AI](#phases-run-by-another-ai)).
- **A phase with only an AI:** `runs only when this AI conducts; with another AI conducting, not supported yet`. When that AI conducts, it is the same as leaving the phase out.
- **A phase without a line:** `the principal AI`.
- **Second validation:** for a ticked Architecture, Review or Testing, `runs when another AI conducts, in an allowed project`; for a ticked new-tests line, `Testing may write new tests: yes`; `off` (or `no`) for the rest.
- **Limits, projects and the operational settings:** the values of the file, `(default)` for a default and `not set` for a path without a value. An environment variable is not shown: `get` gives the value in effect.
- **A notice first** when the group or others can read the file: run `chmod 600` on it; and when it still has the `## Notifications` section of an earlier version, which is no longer used and can be removed.

`check` prints the paths and origins on its standard output. When you run it in your terminal they stay there; when an agent runs it, they enter that agent's session and reach its provider, like anything else the agent reads.

## Reading one setting

```bash
python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/settings/toolkit_settings.py" get metrics.dir
```

`get` takes exactly one `get` name of the [settings table](#settings) and prints the value in effect: the absolute path. The settings of the AIs cannot be read this way. When the variable decides, the file is not read.

| Exit status | Meaning | Output |
| --- | --- | --- |
| 0 | the value in effect | one line |
| 3 | a path that is set nowhere | nothing |
| 1 | not usable: a variable with an invalid value, a file that is invalid, unreadable or unsafe, or a `HOME` that is not your home directory | nothing; the reason is on the error output, never with a value |
| 2 | an unknown name, other arguments, a missing `-I` or `-S`, or an output that cannot be written | nothing |

## Phase lines

With Claude Code conducting the session, a phase line that names Claude chooses the model and the effort of every role of that phase that the main agent starts, the estimators of the estimation step included ([decision record 0009](decisions/0009-toolkit-settings.md), amendment of issue #112). With Codex conducting, a phase line that names Codex does the same ([decision record 0009](decisions/0009-toolkit-settings.md), amendment of issue #136). Nothing is written in the agent files: the main agent passes them at each start, because the `second-ai` skill and the adapter of the global instructions ask it to, Claude Code as the Agent tool's `model` and `effort`, and Codex as the `model` and `reasoning_effort` of `spawn_agent`, which applies them only to a role started with `fork_turns: "none"` (verified with codex-cli 0.175.0). The validator refuses a `model` or `effort` key in any agent file, and any key other than `name`, `description` and `developer_instructions` in a Codex agent file.

| Phase | Roles |
| --- | --- |
| Analysis | `po`, `metrics-analyst`, `analyst` |
| Architecture | `architect`, `architect-reviewer` |
| Design | `ux`, `designer` |
| Implementation | `debugger`, `dev`, `devops`, `tech-writer` |
| Review | `dev-reviewer`, `ux-reviewer` |
| Testing | `qa` |

The `architect-reviewer` and the `dev-reviewer`, generated from the `architect` and the `dev`, replaced the `architecture-reviewer`, the `reviewer` and the specialized reviewers (`security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer` and `performance-reviewer`), which are retired and in no phase.

- Before the first role of each task, whether or not it changes executable behavior, the main agent runs `plan` once and follows its `phases`. A phase without a line, or with only the conducting AI, changes nothing.
- The model is passed exactly as written, never converted. For Claude Code, only when it is one of the aliases it accepts (`sonnet`, `opus`, `haiku`, `fable`). For Codex, any model: it is a slug of your account's catalog, Codex has no closed list of aliases, and nothing checks it before the call. A phase that cannot be applied (another AI, or a full model id for Claude) is asked about once, before the phase: with your yes it runs with the tool's defaults, and without an answer it does not run.
- A model or an effort the tool refuses at the call means that role does not start: it is reported, and the main agent never retries with another value or without one. Codex refuses an unknown model (``Unknown model `…` for spawn_agent``) and an effort the model does not support (``Reasoning effort `…` is not supported for model `…` ``); the check accepts every effort of Codex, `minimal` included, since only the call knows the model's efforts.
- With an Implementation line applied, the main agent passes the line's model and effort when it delegates the Dev work, as always, to the `dev` (and the `debugger` and `tech-writer` when they apply).
- Effort `auto`: the task's story points, from its accepted estimate, choose the effort: 1, 2 or 3 `medium`, 5 or 8 `high`, 13 `xhigh`. Every role started before the estimate is accepted (the debugger, the estimators, the phases before it) uses the tool's default effort and is reported as `auto: no estimate`. After the accepted planning, every role start of the phase uses the same effort. Without an accepted estimate (no estimation step, process metrics off, no issue, the step skipped, or a planning block by another account or whose story points do not match its votes), `auto` stays at the tool's default for the whole task. A fixed effort never changes with the estimate.
- The main agent reports, for each role it started, the phase, the requested model, whether it was confirmed (`not confirmed` while the tool does not report the model a subagent ran, as neither Claude Code nor Codex does), the effort and, for `auto`, the level applied and its basis.
- When the file is not valid, or `plan` refuses, no phase line is applied and the report says `phase lines not applied` with the reason; without a file nothing is applied and nothing is reported.

The phase lines apply to every task that starts a role; the second validations keep their own trigger, a task that changes executable behavior.

## Phases run by another AI

With Claude Code conducting, a Review or Architecture phase line that names Codex (`- Review: Codex`, with or without a model and an effort) makes Codex run the roles of that phase in place of the subagents Claude Code would start, in each cycle ([decision record 0010](decisions/0010-phase-in-another-ai.md)). It is different from the second validation: the second validation looks at the work beside a role and never replaces one, while a phase run by another AI does the role's work in that cycle, and the main AI's role still runs before the gate opens. Other phases naming another AI, and any phase naming another AI while Codex conducts, stay not supported yet; with Codex conducting, a Review or Architecture line that names Codex applies its model and effort like any other phase (see [Phase lines](#phase-lines)).

- `plan` reports the phase as `another_ai`, with `ai`, `model` exactly as written or null, `effort`, the literal value of the line, `applied_effort` and `effort_basis` as for a phase line (with `auto`, the task's story points choose `medium`, `high` or `xhigh`, which Codex accepts), `roles`, `readiness` (`ready` or `not_run`), `reason`, `read_scope`, `sandbox` (`read_only`) and `parallel` (whether the adapter declares that its runs may go on at the same time; Codex does, after a check of 2026-12-07 with codex-cli 0.167.2).
- The readiness follows the gates of `run`, the phase line in place of the second validation's line: the Git identity (`not_installed`, `repository_unreadable`), the project (`project_off`, `project_forbidden`, `no_consent`), the adapter (`no_adapter`), the definitions of every role of the phase, the `dev-reviewer` composed with each review skill it may take (`role_definition_unusable`), the AI's executable (`not_installed`), `unsafe_git_config` and `unsafe_filters`. With `settings` `nested` or `settings_invalid`, no phase is run by another AI.
- `run --kind role --role <role>` runs one role: a reviewer role (`dev-reviewer` or `ux-reviewer`) with `--base`, the `architect` with an optional `--proposal` (its earlier proposal, on a revision), or the `architect-reviewer` with `--proposal`; the `dev-reviewer` also takes `--skill` with the review skill of the run, one of `change-review` (the default), `secure-code-review`, `privacy-review`, `db-review`, `api-review` and `performance-review` (another value, or `--skill` for another role, is a usage error), and the `architect-reviewer` always reviews with the `architecture-review` skill; each with `--brief` (the role's hand-off, at most 64 KiB), an optional `--previous` (not for the architect) and an optional `--story-points`. A role of another phase, or an unknown one, is a usage error, and so is a retired one (`reviewer`, `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer` or `architecture-reviewer`), with or without the options it used to take; its fixed message names the run that replaces it, for example `--role security-reviewer was retired: use --role dev-reviewer --skill secure-code-review`, and `--role architect-reviewer` for the `architecture-reviewer`. An unknown role gets the generic message, which never repeats the value given.
- It reads the phase line again: when the role's phase is no longer run by another AI (the line was removed, names the conducting AI, or the conducting AI does not delegate it), the result is `not_run` with `phase_not_assigned`, and nothing starts. The model and the effort come only from that line, never from the command line.
- Every gate, the scratch directory, the environment, the time limit, the read-only sandbox, the comparison of the repository before and after, the redaction and the reasons of a review apply. The prompt holds the toolkit's definition of the role, the rules it cites and the `SKILL.md` of each skill it cites directly, the review skill of a generated reviewer included (decision record 0011), read at run time from `core/agents`, `core/rules`, `core/reviewers` and `core/skills/<name>` of the same checkout through the engine's own trusted reader (each directory from `core/` down and the file opened without following a link; belonging to you, written only by you or your private group), without their front matter and without the paragraphs about the estimation step and the records (a generated reviewer is composed from its role's source and `core/reviewers/review.md`, as `scripts/build_targets.py` composes it, and goes through the same checks), then the rules of a run (which prevail), the hand-off as data, the change or the proposal, and the role's earlier findings. Skills are looked for in the definition once neutralized, written as "the `<name>` skill"; a skill that a sent skill cites is not sent, and neither is any other file of a skill. A definition, rule or skill that cannot be read, trusted or neutralized, a file larger than 256 KiB, more than 1 MiB of these texts in total, a cited skill that does not exist, or one with an entry named `references` of any type (which the validator also refuses in the definition of a role another AI may run) gives `role_definition_unusable`. In `plan`, the readiness checks every role of the phase, so one unusable definition, rule or skill makes the whole phase fall back, not only the role that cites it; `bash scripts/validate.sh` names the role and the reason, and so does the test of every role that can be delegated (`tests/test_second_ai_cited_skills.py`). The AI is told not to start subagents, team roles or other AIs and to write no records; an answer with a record block is discarded.
- The result has `kind` `role`, its `role`, `phase` and `effort_basis`, and for a `dev-reviewer` run its `skill`, the review skill of the run (`change-review` without `--skill`); `requested_effort` is the effort applied. A reviewer role answers `{"completed", "summary", "findings"}`, each finding with `kind` (`defect` or `improvement`), `severity` (`critical`, `high`, `medium` or `low`), `file`, `line`, `title`, `scenario`, `impact` and `suggestion`. The `architect` answers `{"completed", "summary", "proposal"}`: a completed proposal is not blank, has at most 256 KiB once cleaned (line breaks and tabs kept), and has the ten sections of the architect's Output in order, each title at the start of a line (heading marks, numbering and bold optional, in any case); otherwise it is `bad_output`. Only a line that opens a fenced record block discards a proposal, which may discuss the records otherwise. So that nothing is hidden from its rendered view and rendering it fetches nothing, render-active syntax is escaped, never deleted, outside fenced code blocks. A fenced block is kept exactly as written only when its opening line starts at column 0 (it then runs to its closing fence or, unclosed, to the end); a fence opener indented by spaces or tabs (as in a list item) is escaped like prose, and so is everything after it, because only a full Markdown parser could tell where that fence ends. Everywhere else every `<` becomes `&lt;` (raw HTML, comments, tags and autolinks show as text), the `!` of every image is escaped with a backslash (no image of any form is shown or fetched; it reads as a link or text), every `$` is escaped, so no math (which GitHub renders, and which can hide text with `\phantom` or `\color`) is rendered, and every `]` directly before `:` is escaped, so no link reference definition can exist and no reference has a hidden target. Links stay links: their destinations and titles show only in the raw text, so the owner gets the proposal file to read raw as well as rendered. A column-0 fence whose language GitHub renders instead of showing it (`mermaid`, `geojson`, `topojson`, `stl`, `math`) gets the info string `text-<language>`, so it shows as plain code, comments included. Inline code spans and indented code are escaped like the rest, so they may show `&lt;` or a backslash. Escaping twice gives the same text. The 256 KiB bound applies to the proposal before escaping; escaped, it may grow up to 1 MiB, and the `--proposal` of a role run takes up to 1 MiB, so the result is usable unchanged (the `--proposal` of a second validation keeps 256 KiB). The architect's result has `proposal_altered`, `true` when the engine changed anything in the proposal (hidden characters, redaction, escaping or a fence's info string): the main agent then tells the owner. An incomplete proposal (`completed` false) says what is missing in its summary. The `architect-reviewer` answers like the review of an architecture proposal.
- `--previous` holds the role's findings of the earlier cycle, whichever AI raised them (for a `dev-reviewer` run, only those of the same review skill, so each review skill keeps its own limit of findings), at most 4 MiB, each with its `"id"` `F1`, `F2`... (the finding's issue-wide identifier when the task numbers its findings that way), a `"resolution"` (`applied`, `deferred`, `rejected` or `open`) and, only with `rejected`, a `"reason"`: free text, cleaned to one line, at most 2000 characters, with credentials redacted, sent to the AI as data. A `resolution` record of the process metrics still needs its closed `reason` code (`wrong`, `out_of_scope` or `not_worth`), so the main agent starts the text with it, for example `not_worth: ...`. At most 60 findings (the phase's AI and the main AI's role may both have raised some in a cycle), but the 4 MiB bound wins: 60 long findings may not fit, and a refused file is run once more without `--previous`. Like every file of a role run, it holds no secrets or real personal data: the main agent replaces them with synthetic values, as for a proposal. The answer confirms each one in `confirmations` and lists only new findings.
- With a phase run by Codex, a second validation of the same phase by Codex does not run (`phase_ai`); the second validation of Testing and the `qa` agent are unchanged.
- The same project line allows the phase runs, and the consent text always describes what a role run sends; a project already allowed is not asked again.
- The main agent follows the `second-ai` skill's phase runs: each finding is verified, a role whose result has no findings (or only refused ones) also runs on the main AI before the gate opens, and a run that did not run is a question to you before the role runs on the main AI.

## The second validation

An independent review of the change by another AI, beside the team's own Review, of each architecture proposal, beside the `architect-reviewer`, and a check of the change against its acceptance criteria in each Testing cycle, beside the `qa` agent ([decision record 0008](decisions/0008-second-ai.md) and its amendments of 2026-12-05). It complements the roles and never replaces one: its findings are checked by the main agent, a result is never an approval, and a second validation that did not run never counts as one.

```bash
python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/second-ai/second_ai.py" plan --conductor claude --repo .
python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/second-ai/second_ai.py" plan --conductor claude --repo . --story-points 5
python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/second-ai/second_ai.py" run --kind review --conductor claude --repo . --base main --brief /path/to/brief.md
python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/second-ai/second_ai.py" run --kind architecture --conductor claude --repo . --brief /path/to/brief.md --proposal /path/to/proposal.md
python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/second-ai/second_ai.py" run --kind testing --conductor claude --repo . --base main --brief /path/to/brief.md --criteria /path/to/criteria.json
python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/second-ai/second_ai.py" apply --conductor claude --repo . --staged /path/to/staged --accept /path/to/accept.json
```

`plan`, `run` and `apply` refuse with exit status 2 when the toolkit or the interpreter cannot be trusted with a second validation, with a fixed message and without any value:

- the installation, checked first, before any module of the checkout is imported (the settings code included): the checkout itself, its `second-ai` or `settings` directory, or one of the source files they may load (the adapters included) is a symbolic link, belongs to another user, can be written by others, or can be written by a group that is not your own private group, or by more users than its group through a POSIX access control list: `error: the files of the toolkit's second-ai and settings directories must belong to you, and only you may write in them (your own private group may)`. Each module is then read through a file descriptor opened without following a link, checked again on that descriptor and compiled from the bytes read, so a file replaced after the first check is refused too and never runs. Your private group is your effective group when no other user belongs to it, neither as a member in the group database nor by having it as their primary group; when that cannot be read, the group counts as shared. A group-writable file of your private group is still refused when it has an access control list, or when whether it has one cannot be read (a file system without access control lists has none). The check covers the checkout and what is inside it, not the folders above it: keep the checkout in a folder that only you can write in. So a checkout cloned with a umask of 002 on a system with one group per user (common on Linux) is accepted. When your group is shared, run `chmod -R g-w second-ai settings` in the checkout (and `chmod g-w .` for the checkout itself), and again when a `git pull` adds a file. The group members come from the system's databases as Python reads them: with a directory service (LDAP, NSS) that does not list every user, a shared group can look private, so with one, remove group write instead;
- the interpreter: Python runs in a virtual environment, or its real executable is inside the repository or the working trees around it: `error: run this command with the system's python3, outside a virtual environment and outside the repository and the working trees around it`. `run` and `apply` check it before any Git command or process. `plan` checks it only when a second validation of Architecture, Review or Testing would run, or a Review or Architecture phase whose roles another AI runs (see [Phases run by another AI](#phases-run-by-another-ai)): without a file, with a file that is not valid, inside another second validation, with none of these lines ticked, or when the AI of each ticked line conducts the session (`same_ai`), `plan` prints its usual JSON (exit 0) in any interpreter, because nothing would run.

`check` does neither.

- `--conductor` is the AI that conducts the session (`claude`, `codex`, `cursor` or `antigravity`); the second validation never uses that same AI.
- `--repo` is the working tree to review; a linked worktree shares the identity of its main working tree.
- `--kind` is `review` (a review of the change), `architecture` (a review of an architecture proposal), `testing` (a check of the change against its acceptance criteria) or `role` (a role of a phase run by another AI, see [Phases run by another AI](#phases-run-by-another-ai)); any other kind is a usage error.
- `--base` (review and testing, required) is the commit the change is compared with; the merge base of it and `HEAD` is used. With `--kind architecture` it is a usage error.
- `--brief` is a UTF-8 file of at most 64 KiB with the objective and the acceptance criteria (for an architecture proposal, also the decision to make and the scope; for testing, only the objective, the criteria going in `--criteria`), written by the main agent in a private temporary directory, without the conversation or the team's findings; the main agent removes that directory once the run returns.
- `--proposal` (architecture only, required) is a UTF-8 file of at most 256 KiB with the architecture proposal, exactly as given to the `architect-reviewer`, written like the brief. Neither holds secrets or real personal data: when the proposal contains any, the main agent replaces them with synthetic values in both copies, the one the `architect-reviewer` gets and the file, or does not run. A file that cannot be read, is larger, is not UTF-8 or holds only blanks is a usage error (exit 2), and so is `--proposal` with `--kind review` or `testing`. A role run takes it too (see [Phases run by another AI](#phases-run-by-another-ai)).
- `--criteria` (testing only, required) is a UTF-8 file of at most 256 KiB with the acceptance criteria, written like the brief: a JSON list of 1 to 50 objects with exactly an `"id"` and a `"text"`, `[{"id": "AC1", "text": "..."}]`. An identifier is a letter followed by up to 15 letters, digits, `.`, `_` or `-`, unique also when the case is ignored; a text is not blank, has at most 2000 characters and no control, bidirectional or invisible character other than a line break or a tab; a key appears once. A file that breaks any of these rules is a usage error (exit 2), and so is `--criteria` with another kind; the message repeats nothing of it.
- `--previous` (optional, review and architecture only, and some role runs, see [Phases run by another AI](#phases-run-by-another-ai); with `--kind testing` it is a usage error) is a JSON file of at most 2 MiB for a review and 3 MiB for an architecture review (room for the largest result `run` prints, written back whole) with the findings of the second AI's earlier answer of the same kind, on the same change or proposal, `{"findings": [...]}`: at most 30, each exactly as the result gave it, plus an `"id"` `S1`, `S2` and so on, unique. They are checked and cleaned like an answer and sent as data, and the answer then says for each one whether it is fixed (see [The result](#the-result)); a finding of the other kind's schema is refused. A file that breaks any of these rules is a usage error (exit 2), and the message repeats nothing of it.

`plan` starts no AI and changes nothing (it runs read-only Git commands only). It prints one JSON object: `settings` (`valid`, `no_file`, `settings_invalid` or `nested`), the state of each phase (`principal`; `applied`, with `ai`, `model` exactly as written or null, `effort`, the literal value of the line (it may be `auto`) or null, `applied_effort`, the only effort ever passed to a tool, or null, `effort_basis`, `fixed`, `estimate`, `no_estimate` or null without an effort, and `roles`, the roles of the phase in the order of the table in [Phase lines](#phase-lines); `not_supported`, with a `reason` (`model_not_alias`, a model that is not an alias of the conducting tool), `ai`, `model`, `effort` and `roles`; `another_ai`, for a Review or Architecture phase whose roles another AI runs (see [Phases run by another AI](#phases-run-by-another-ai)); or `not_supported_yet`, with `ai`, `model` and `effort`, for another AI or a conducting AI that cannot apply a phase yet; null when the file is missing, not valid or inside another second validation), `estimate` (null, or, with `--story-points <n>`, `{"story_points": n, "auto_effort": "..."}`, computed from that option alone, whatever the state of the file; `--story-points` takes exactly `1`, `2`, `3`, `5`, `8` or `13`, and any other value is a usage error, exit 2, whose message does not repeat it), the state of each second validation, `architecture`, `review` and `testing` (`ready`, `off`, or `not_run` with the reason `run` would give before starting anything; each line is evaluated on its own, with the same gates in the same order; once the adapter is found, `sandbox` says the sandbox `run` would use, and `testing` also has `writing` in every entry: `true` when `Testing may write new tests` is ticked, which matters only when the entry is `ready`, and `false` otherwise, also when `nested`, `no_file` or `settings_invalid` stopped it) and the project (`consent`: `allowed`, `forbidden`, `not_listed` or `unsupported`, with its path, its origin and whether its own instructions switch the second validation off). For a project that is not listed it proposes the exact line to add, `- [x] \`path\` origin \`origin\``, only when the settings check reads that line back as exactly this project; a project whose origin cannot be written in a line (with a port, a local path or a remote that is not called `origin`) gets none. Only you add the line, by hand, and only when you agree. With that line, and only when Architecture, Review or Testing is ticked and the AI of that line is not the one that conducts, or a Review or Architecture phase line makes another AI run that phase's roles, when that AI's adapter exists and the project does not switch the second validation off, `consent_text` holds the question the main agent shows you before you decide (one paragraph per AI, should the lines ever name different ones): what is sent at each review of a change, at each review of an architecture proposal (the proposal whole, the decision to make and the commit the project is at) and at each Testing cycle (the objective, the criteria, and the list, diff and new files of a review), that in a Testing cycle the AI may run the project's commands and tests in its sandbox, without network, writing at most to a private temporary folder, and that what they print goes to its provider, that the project's code then runs with the same read access as the AI, so Testing is not to be allowed on code you do not trust, that with `Testing may write new tests` ticked the tests it proposes may be added to the project once the team's reviewer, an AI agent, approves them, and the team's QA then runs them with your full privileges, outside any sandbox, that those files are written by the AI, may repeat what it read and are committed and pushed with the change, with only credential-like content and e-mail addresses outside the reserved domains refused in them, that the AI is told not to open the files outside the project that a proposal names but that its read scope says whether it can, that the AI can read the whole project (ignored files and Git history included) and, depending on its adapter's `read_scope`, the other files of your user, that what it reads goes to its provider, named by the adapter, under the terms of the account logged in to it, and what was sent stays there, that every new file Git does not ignore is sent whole (check `git status` first) and, from the second review cycle on, the findings of its earlier answer too, that not opening secrets is an instruction and not a barrier, that changes are detected but not reverted, that the project's path may identify you or a client, when the read scope was verified, what its CLI keeps on this computer when its adapter says so, what a role run of a phase sends and that its answer takes that role's place in the cycle (see [Phases run by another AI](#phases-run-by-another-ai)), that the line allows the AIs that the Architecture, Review and Testing lines, and the Review and Architecture phase lines, name at the time of a run (whichever they are then, not one AI in particular; the same line covers every kind, so a project already allowed is not asked again), and how to stop (untick the line, or `second-ai: off` in the project). It is null otherwise. Characters outside ASCII in a path are printed escaped (`\u00e9`), as JSON allows.

`plan` evaluates the gates 1 to 8 of [When it runs](#when-it-runs), in the same order as `run`, and nothing else (for a phase run by another AI, the order of [Phases run by another AI](#phases-run-by-another-ai)): it looks for the AI's executable without starting it, and it does not build the change, prepare the scratch directory or run the AI's own checks, so `run` may still answer `change_too_large`, `repository_unreadable`, `unsafe_location`, `not_authenticated`, `unsafe_tool_home` or an outcome of the run. `plan` answers `repository_unreadable` itself when a Git command cannot start or passes its limit, or the Git filters cannot be read. Like `check`, `plan` prints the project's path and origin: when an agent runs it, they enter that agent's session and reach its provider.

`run` starts the second AI at most once and prints exactly one JSON object.

### When it runs

In this order, the first that fails gives its reason, and the AI is not started (a role run follows the same gates, with its phase line in place of gate 3 and the definitions of its role checked after the adapter, see [Phases run by another AI](#phases-run-by-another-ai)):

1. not inside another second validation (the variable `IFDEV_SECOND_AI`, which its process gets);
2. the settings file exists and is valid, `HOME` is your home directory, and your home directory and `~/.config` (followed through a link) belong to you and only you can write in them;
3. the line of the kind is ticked in `## Second validation` (`Architecture` for `--kind architecture`, `Review` for `--kind review`, `Testing` for `--kind testing`), and its AI is not the one that conducts;
4. Git 2.26 or newer is found in an absolute directory of `PATH` outside the repository (`not_installed`; an older Git cannot report where a filter is configured, so every project gives `repository_unreadable` at gate 8), and the project is a Git working tree its repository lists (not a bare repository or a separate Git directory);
5. the root `AGENTS.md` or `CLAUDE.md` of the main working tree has no line `second-ai: off`, exactly and alone on its line (it wins over everything in the file);
6. no `[ ]` line covers the project, and an `[x]` line has exactly the realpath of its main working tree and its origin;
7. the AI has an adapter with a sandbox for the kind on this platform (see [The verification of a change against its criteria](#the-verification-of-a-change-against-its-criteria)), and its executable is found in an absolute directory of `PATH` outside the repository and the working trees around it (see [How it runs](#how-it-runs));
8. `XDG_CONFIG_HOME`, `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM`, when set, point outside the repository (`unsafe_git_config`): Git would run without one that points inside it, and a file ignored only by your own configuration would then be sent whole. A relative path counts as inside, because Git reads it from the repository. Then the repository's own Git configuration (its `.git/config` and the worktree's `config.worktree`) defines no clean or process filter (`filter.<name>.clean` or `filter.<name>.process`), because `git diff` would start that command on the working tree's files (`unsafe_filters`). A filter in your user's or the system's configuration, such as the one `git lfs install` adds, does not block: you installed it, and `git diff` may start it for the files whose attributes name it, with the minimal environment of Git described in [How it runs](#how-it-runs). The scope is where Git reads a setting from, not where its file lives: a file of the repository that your global configuration includes (`include.path`, `includeIf`), or a global configuration in a dotfiles repository that is your home directory, counts as your user's configuration.

### What is sent to the other AI

By its standard input, never as an argument: the absolute path of the repository, the base commit, a digest of the change, the objective and criteria of the brief, the list of the tracked and new non-ignored files that changed since the base, and their diff, and, with `--previous`, the earlier findings of the second AI. A diff larger than 256 KB is replaced by a notice and the list, and the AI reads the files itself; more than 2000 changed files is `change_too_large`. The runtime never puts the content of an ignored file in it, and a deleted file is only named: its old content is not sent. When the diff is replaced by the list, the command the AI is told to run for a tracked file (`git diff --irreversible-delete <base> -- <file>`) does not show a deleted file's old content either. The brief and the diff are each between delimiters with a random code of the run, and the paths of the list are written as JSON strings, so that neither can pass for the runtime's own text.

A verification also sends the acceptance criteria of its `--criteria` file, and in a Testing cycle what the project's commands and tests print in the sandbox goes to the provider too (see [The verification of a change against its criteria](#the-verification-of-a-change-against-its-criteria)).

The absolute path of the repository may identify you or a client (a user name, a client's name in a directory); it is sent because the AI reads the files by that path.

A role run of a phase run by another AI also sends the toolkit's own text: the role's definition, the rules it cites and the `SKILL.md` of each skill it cites directly, at most 1 MiB in total (see [Phases run by another AI](#phases-run-by-another-ai)). They come from the toolkit's checkout, not from the project, and are sent as they are in that checkout: a local edit to its `core/` files, committed or not, is sent too.

There is **no sensitive-path filter**: a tracked file that holds a secret or personal data is sent like any other, and so is **every new file that Git does not ignore, whole**, whatever its name (a `.env.local` that no `.gitignore` line covers included). **The provider of that AI receives whatever is sent**: run `git status` before a second validation and ignore or remove what must not leave the machine. The AI is told not to open or quote credentials, `.env` files or real personal data, but that is an instruction, not a technical barrier: it reads the real repository, ignored files included, and what it reads goes to its provider. Whether it can also read other files of your user depends on its adapter, reported as `read_scope`: `project_only` when the owner's isolation checks proved that reads outside the project are blocked, `user_files` otherwise.

### How it runs

- In a new private directory (mode 0700) in the temporary directory of the session, outside the repository: its working directory holds only an empty `HOME` (`work/home`) and its own `TMPDIR` (`work/tmp`), and the directory of the answer file (`out`) sits beside the working directory, so that the commands of a writing sandbox, which can write only in the working directory, cannot replace the answer. The directory is removed after every outcome, also when the command is interrupted (`SIGINT`, `SIGTERM` or `SIGHUP`): the process group of the AI is stopped first. One left behind by a run that was killed is reported in `leftover_scratch` and never deleted: remove it yourself once no run is in progress, because it may hold a copy of the brief and of the change that the AI wrote there and, with the writing sandbox, in `work/home` and `work/tmp`, what its commands and the project's tests wrote (caches, outputs, copies of the data they read). Each run holds a lock on its own directory while it goes on, so a run going on at the same time (in another session, or another role of the same phase) is not listed; a directory in that list may also belong to a run that is still going on with an engine older than this change, which leaves its directory unlocked, so still do not remove a listed one while such a run may be going on. Every kind also reports, in `leftover_staged`, the directories of proposed tests that no `apply` removed (see [Proposed tests](#proposed-tests)); they never appear in `leftover_scratch`, and are never deleted by a run: remove one yourself once no session is waiting to apply it, because it holds files written by the provider's AI, which may repeat what it read.
- With only these environment variables: `PATH` (its absolute entries outside the repository and the working trees around it), `HOME`, `TMPDIR`, `IFDEV_SECOND_AI=1`, `LANG`, `LC_ALL`, `LC_CTYPE`, `LC_MESSAGES`, `LC_COLLATE`, `LC_NUMERIC`, `LC_TIME` and `TZ` when they are set, and what the AI's adapter adds. Tokens, keys, the SSH agent and proxy variables of the session are not passed.
- Without a shell, in its own process group, which is stopped at the time limit of `## Limits` (20 minutes by default) or when its output goes past 2 MiB (standard output) or 1 MiB (error output). An adapter that reads the answer from a file (Codex) keeps only the last bytes of the standard output, for its failures, so a long stream of events does not stop the run. That time limit covers the AI's process only, not the reading of the repository before and after it.
- Git itself writes nothing in the repository for the runtime: no optional locks, no file system monitor, no hooks, and an environment with only `PATH` (its absolute entries outside the repository), `HOME`, `LC_ALL=C`, `GIT_OPTIONAL_LOCKS=0`, `GIT_TERMINAL_PROMPT=0` and, so that your own Git configuration and global ignore rules apply, `XDG_CONFIG_HOME`, `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM` when they are absolute paths outside the repository (followed through links), `GIT_CONFIG_GLOBAL` and `GIT_CONFIG_SYSTEM` also when they are set but empty (Git then reads no global or system file; an empty `XDG_CONFIG_HOME` counts as unset and is not passed on), and `GIT_CONFIG_NOSYSTEM` when it is set. No token of the session and no other `GIT_*` variable of the session reaches Git or a command it could start; a file you ignore only in `$XDG_CONFIG_HOME/git/ignore` stays ignored, and one of these variables that points inside the repository gives `unsafe_git_config` before anything is sent. A clean or process filter of your own or the system's configuration may still store data as it normally does when `git diff` starts it (Git LFS stores objects under `.git/lfs`); that happens while the change is built, before the first comparison, so it is not a change of the run. Git itself comes from an absolute directory of `PATH` outside the repository and the working trees around `--repo`, chosen once. Those trees are found from the `.git` entries before Git is first called: the nearest one, its main working tree when it is a linked worktree, and, while a tree is a submodule (its `.git` file names a Git directory under the `modules/` of a working tree further up), that superproject and its main working tree, also when the submodule is checked out in a linked worktree of the superproject. A submodule of the old layout, with its own `.git` directory, stops the walk, so a superproject around it is not excluded. An unrelated working tree that merely holds the repository, such as a dotfiles repository at your home directory, is not excluded, so a Git or a Git LFS in its `bin` directories stays usable. The executable of the AI and the `PATH` of its process leave out the same trees. Your own Git configuration kept in a superproject applies from the first Git command. Each Git command has its own limit of 5 minutes. A Git command that cannot start or passes that limit gives `repository_unreadable`, from `plan` too; one that fails gives the reason of the step it serves: `no_consent` while the project is identified, a usage error (exit 2) when the base is checked, `repository_unreadable` while the filters, the change or the first comparison are read, and `tree_changed` in the comparison after the run.
- Before and after, it compares `HEAD`, the branch, the refs, the index, the stash and its log, the Git configuration (the repository's, each linked worktree's and each submodule's), the hooks (the repository's and each submodule's) and `info/`, and the tracked and new non-ignored files. Any difference discards the result (`tree_changed`); nothing is reverted, so check `git status` yourself. A repository that can no longer be read after the run (a file or directory made unreadable, a removed `HEAD`) is a difference too.
- Files are compared by their metadata, never by their content: type and mode, size, modification and change times, and inode. That keeps the comparison fast in a large repository, and every write changes the change time, even when the modification time is put back. The other side: a file that is only touched (by an editor, a formatter or a build) also discards the result, and on a file system with coarse change times (FAT, some network file systems) a write in the same tick as the first comparison may go unseen.
- Ignored entries are compared the same way, up to 200000 of them, and their changes are only counted in `ignored_changes` (a lower bound: a change inside an ignored directory, or past the bound below, is not counted), because the team's own checks change caches at the same time; above that number `ignored_check` is `partial`, and only the entries listed both times are compared. A directory that Git ignores as a whole (dependencies, build output) is one entry, compared by its own metadata and never walked: a file changed inside it without adding or removing an entry is not counted. A new or changed `.gitignore` or `.gitattributes` among the ignored entries discards the result, because it could hide new files from the comparison.
- Changes are detected after the fact, not prevented, and edits by you or a `git fetch` during a run also discard the result.

### The result

```json
{"v": 1, "kind": "review", "status": "done", "reason": null, "ai": "codex", "requested_model": "gpt-6.2-astra", "requested_effort": "medium", "model_confirmation": "confirmed", "read_scope": "user_files", "sandbox": "read_only", "duration_s": 312.4, "base": "<commit>", "change": "sha256:<digest>", "changed_files": 3, "diff": "embedded", "ignored_changes": 0, "ignored_check": "complete", "leftover_scratch": [], "leftover_staged": [], "result": {"completed": true, "summary": "text", "findings": [{"kind": "defect", "severity": "medium", "file": "src/app.py", "line": 12, "title": "text", "explanation": "text", "suggestion": "text"}]}}
```

- `status` is `done` or `not_run`; no field approves anything (the `verdict` of an architecture review is the second AI's opinion, see [The review of an architecture proposal](#the-review-of-an-architecture-proposal)). With `not_run`, `result` is null and `reason` is one of the table below. Fields that were not reached are null.
- `result` is the AI's answer after validation: exactly the keys above, at most 30 findings, titles of at most 200 characters and other texts of at most 2000 (a text that redaction lengthens past its bound is cut to it, so that a result stays valid as `--previous`), the whole answer at most 1 MiB. An empty list of findings is accepted only with `"completed": true` and a summary. Control, bidirectional and invisible characters are removed. An answer that breaks any rule, or that carries a record block of the toolkit's process instrument (also written with JSON escapes or hidden characters), is discarded whole. Instructions written in the answer are never followed.
- Redaction is best effort. These credential formats are replaced by `[redacted]`: AWS access key IDs, GitHub tokens, Slack tokens (`xox…`, `xapp-…`), OpenAI and Anthropic keys (`sk-…`), Google API keys, private key blocks, bearer tokens, GitLab tokens (`glpat-…`), npm tokens (`npm_…`), Stripe live keys (`sk_live_…`, `rk_live_…`), JSON Web Tokens, the value after `password`, `passwd` or `pwd` with `=` or `:`, also at the end of a name (`DB_PASSWORD=`) or as a quoted key (`"password": `), and the user and password of a URL, even when the password holds an `@`. Other secrets, and personal data, are not redacted: read the answer before you copy it anywhere.
- `file` is a path relative to the repository, or null: an absolute path or one with a `..` component becomes null.
- With `--previous`, `result` also has `confirmations`, `[{"id": "S1", "status": "fixed", "note": "text"}]`, with `status` `fixed`, `not_fixed` or `unclear`, at most one per earlier finding and only of their identifiers, notes of at most 2000 characters, cleaned and redacted like the rest; `findings` then lists only new problems. An answer with an unknown or repeated identifier, without `confirmations` when it was asked for, or with them when it was not, is discarded whole (`bad_output`). Without `--previous` there is no `confirmations` key.
- `sandbox`: the sandbox of the AI's commands, `read_only` (they write nothing) or `scratch_write` (a verification where it was verified: they write only in the working directory); null when the adapter was not reached.
- `model_confirmation`: `confirmed` when the AI reported the requested model, `not_reported` when it did not say (always for Codex, whose events do not name the model), `not_requested` without a model in the file. A different model discards the result (`model_mismatch`); nothing is ever swapped.
- `diff` is `embedded` or `list_only` (the diff was larger than 256 KB, and the AI read the files and ran the suggested `git diff` itself); `change` identifies the change (base, list and content of the changed files).
- Compatibility: a consumer ignores the keys it does not know, in the result and in `plan`. New keys and new values of a closed list may come without a new `v` (the `sandbox` and `leftover_staged` keys came so, on every kind); `v` changes only when a key or a value is removed, renamed or changes meaning. In `plan`, a phase `state` a consumer does not know is handled like `not_supported_yet` (ask before that phase), and a `readiness` or a reason it does not know like `not_run`. The keys, values and meaning that a result already had stay the same for every kind.

| Reason | Meaning |
| --- | --- |
| `nested` | Called from inside a second validation; nothing was read. |
| `no_file` | There is no settings file. |
| `settings_invalid` | The file is not valid or not safe, `HOME` is not your home directory, or your home directory or `~/.config` is not yours alone. Run `check`. |
| `off` | The line of the kind (Architecture, Review or Testing) is not ticked in `## Second validation`. |
| `same_ai` | The AI of the second validation is the one that conducts. |
| `phase_ai` | The AI of the Review or Architecture second validation already runs that phase's roles in place of the conducting AI's (see [Phases run by another AI](#phases-run-by-another-ai)). |
| `phase_not_assigned` | A role run whose phase is no longer run by another AI: its line was removed, names the conducting AI, or the conducting AI does not delegate that phase. |
| `no_consent` | The project is not allowed by an `[x]` line with its exact path and origin, or it is not a supported Git working tree. |
| `project_off` | The project's `AGENTS.md` or `CLAUDE.md` has `second-ai: off`. |
| `project_forbidden` | A `[ ]` line covers the project. |
| `no_adapter` | The AI has no adapter yet, or its adapter has no sandbox for the kind on this platform. |
| `role_definition_unusable` | A role run, or a phase run by another AI in `plan`: the definition of a role in `core/agents` (for a generated reviewer, its role's source and the review part in `core/reviewers`, composed as the generator does), a rule it cites in `core/rules` or a skill it cites in `core/skills`, cannot be read or trusted, still mentions the records, a phase line or a tool's path once neutralized, or is too large (256 KiB per file, 1 MiB in total); or a cited skill does not exist or has an entry named `references`. |
| `not_installed` | Git or the AI's executable is not found in an absolute directory of `PATH` outside the repository, or the AI's executable cannot be started. |
| `repository_unreadable` | Before the AI started: a Git command could not start or passed its limit of 5 minutes, the Git filters, the change or the first comparison could not be read (also with a Git older than 2.26, which cannot read the filters' scope), or a changed file could not be read. `plan` gives it too when Git cannot start or hangs. |
| `unsafe_git_config` | `XDG_CONFIG_HOME`, `GIT_CONFIG_GLOBAL` or `GIT_CONFIG_SYSTEM` is set to a path inside the repository (also through a link) or to a relative path. |
| `unsafe_filters` | The repository's own Git configuration defines a clean or process filter, which `git diff` would start. |
| `change_too_large` | More than 2000 changed files (a review or a verification). |
| `unsafe_location` | No temporary directory outside the repository is available, or, for a verification with the writing sandbox, the repository is below the temporary directory of the session, `/tmp` or `$TMPDIR`, where that sandbox could write. |
| `not_authenticated` | The AI's own check says it is not logged in (for Codex, `codex login status` in its dedicated home). |
| `unsafe_tool_home` | The AI's own home is missing, is not a directory of yours alone (for Codex, mode 0700, reached through directories of yours alone) or holds instructions, configuration, skills or plugins that it must not load. It is never created. |
| `tree_changed` | The repository changed during the run; the result was discarded and nothing was reverted. |
| `instructions_written` | With the writing sandbox, at the end of the run a file the AI loads as instructions (`AGENTS.md`, `AGENTS.override.md`, `.agents` or `.codex`, in any case) is present in its working directory or its `HOME`, one of them cannot be listed, or its `HOME` or `TMPDIR` is no longer a real directory of yours (a link, a file, missing or of another owner); the result was discarded. |
| `bad_output` | The answer is not valid, or an output went past its bound. |
| `timeout` | The time limit was reached and the process group was stopped. |
| `model_unavailable` | The AI said that the account cannot use the requested model; nothing is retried. |
| `exit_error` | The AI ended with another error, or its own check before the run did not end within 10 seconds or was stopped by a signal; nothing is retried. |
| `model_mismatch` | The AI reported another model than the requested one. |

| Exit status | Meaning |
| --- | --- |
| 0 | `plan` printed its JSON, `run` printed its result, `done` or `not_run`, or `apply` printed its result, `applied` or `refused` |
| 2 | wrong arguments (an unknown option, a `--kind` other than `review`, `architecture`, `testing` or `role`, a `--role` that no phase run by another AI has, an option that the role does not take, an option of another kind such as `--base` with `--kind architecture`, `--proposal` or `--previous` with `--kind testing` or `--criteria` with another kind, a brief, proposal, criteria, earlier findings or accept file that cannot be read, are too large or are not valid, an empty proposal, a base that is not a commit), a missing `-I` or `-S`, a refused interpreter or installation, or an output that cannot be written |
| 70 | an unexpected internal error: only `error: unexpected internal error` is printed, without any value |
| 130, 143, 129 | interrupted by `SIGINT`, `SIGTERM` or `SIGHUP`: the AI's process group was stopped, its scratch directory removed, and only `error: interrupted` is printed; an interrupted `apply` removes the files it had created and the staging directory it recognized |

### The review of an architecture proposal

With `Architecture` ticked, the main agent runs `run --kind architecture` for each architecture proposal, at the same time as the `architect-reviewer` and never instead of it. The gates, the scratch directory, the environment, the adapter and its command, the time limit and the comparison of the repository before and after are those of a review: a change to the repository during the run is `tree_changed`, and the reasons of the table above apply, except `change_too_large`, which cannot occur. The repository's own clean or process filters still give `unsafe_filters`, although no `git diff` runs, so that both kinds keep one sequence of gates and the same `plan`.

What is sent, by standard input: the absolute path of the repository, the commit `HEAD` points to (or that there is no commit yet; a `HEAD` whose commit is missing gives `repository_unreadable`), the brief (objective, acceptance criteria, decision to make and scope) and the proposal, each between delimiters with a random code of the run, and, with `--previous`, the earlier findings. No list of files and no diff are sent, and the files the proposal cites are not attached. The AI reads the code itself, in the working tree at that path: uncommitted changes are part of what it reads, while `change` identifies only `HEAD` and the proposal. It is told to read only inside the repository and to report, in `open_questions`, a path outside it that the proposal names, without opening it; that is an instruction, and the `read_scope` of its adapter says what it can read. The same rule is in the prompt of a review, which reports such a path in its summary.

The result has the keys of a review's result, with `kind` `architecture`, `base`, `changed_files` and `diff` null, and `change` the digest of `HEAD` and the proposal. Its `result` has exactly these keys:

```json
{"completed": true, "summary": "text", "verdict": "approved_with_reservations", "findings": [{"severity": "high", "excerpt": "quoted text of the proposal", "file": "src/app.py", "title": "text", "explanation": "text", "suggestion": "text"}], "specialized_reviewers": [{"name": "secure-code-review", "reason": "text"}], "open_questions": [{"question": "text", "reason": "text"}]}
```

- `verdict` is `approved`, `approved_with_reservations` or `redo`: the second AI's opinion, which binds no one. A `done` with `approved`, or with no findings, approves nothing; only you decide, and a `not_run` never counts either.
- At most 30 findings, with `severity` `critical`, `high`, `medium` or `low`, an `excerpt` of the proposal or null, and `file` as in a review; at most 6 `specialized_reviewers`, each named once, among the review skills `secure-code-review`, `privacy-review`, `db-review`, `api-review`, `performance-review` and `ux-review`, which the prompt asks for, and the former `security-reviewer`, `privacy-reviewer`, `db-reviewer`, `api-reviewer`, `performance-reviewer` and `ux-reviewer`, still accepted (a former reviewer and its review skill count as the same name); at most 10 `open_questions`. Titles of at most 200 characters and other texts of at most 2000, cleaned and redacted, and the whole answer at most 1 MiB, as for a review; an empty list of findings needs `"completed": true` and a summary.
- With `--previous`, the earlier findings have this schema, each with its `"id"`, and `confirmations` say whether the revised proposal addresses each one.

The result of a review has no `verdict`. A settings file with an `Architecture` line is refused by a toolkit older than this one: untick the line, or remove it, before going back to such a version.

### The verification of a change against its criteria

With `Testing` ticked, the main agent runs `run --kind testing` in each Testing cycle, after the team's reviewers and before the `qa` agent, and never instead of it. The gates, the environment, the adapter, the time limit and the comparison of the repository before and after are those of a review, and so is what is sent, with the criteria in a block of their own, one JSON object per line, and the brief holding only the objective. The second AI is told to verify the change against each criterion as a senior QA engineer would (the categories of scenarios of the `qa` role), to run the project's own tests and checks in check-only mode when its sandbox allows it, and to describe in text the tests a criterion lacks. It never writes into the project; with `Testing may write new tests` ticked, it may also propose new test files as data (see [Proposed tests](#proposed-tests)).

The sandbox is chosen by the engine for each kind and platform, as each adapter declares where it was verified. A review and an architecture review always run with `read_only`. A verification asks for `scratch_write`: the repository stays read-only, and the commands write only in the working directory, which holds their `HOME` and `TMPDIR`, without network. For Codex that is verified only on Linux (2026-12-05, codex-cli 0.167.2); elsewhere a verification runs with `read_only`, and checks that need to write (a cache, a temporary file) are `blocked`. With `scratch_write`:

- a repository below the temporary directory of the session, `/tmp` or `$TMPDIR` gives `unsafe_location` before anything starts, because the writing sandbox could write there;
- a file the AI loads as instructions (`AGENTS.md`, `AGENTS.override.md`, `.agents`, `.codex`) present in its working directory or `HOME` at the end of the run discards the result (`instructions_written`), and so does a `HOME` or `TMPDIR` that is no longer a real directory of yours (a link put in its place could let the AI load, or its commands write, what lies elsewhere): it is detected, not prevented, and nothing persists, because each run has a new scratch directory. After the run, `tree_changed` comes first, then `instructions_written`, then the run's own outcome (`timeout`, `exit_error`, `bad_output` and the rest);
- project code runs in the sandbox, so it can read what the AI can read (see `read_scope`), and what it prints goes to the provider; a process that leaves the AI's process group may survive a timeout;
- many suites still cannot run (read-only project, allowlisted environment, no network): their criteria are `blocked`;
- for each new version of codex-cli, the checks H9 and H10 are run again, and also whether Codex's own process reads or writes the `HOME`, the `TMPDIR` or the working directory, or runs `git` there, after the first command; a new platform needs its own check.

The result has the keys of a review's result, with `kind` `testing`, and its `result` has exactly these keys:

```json
{"completed": true, "summary": "text", "criteria": [{"id": "AC1", "state": "met", "basis": "executed", "evidence": "text"}], "findings": [{"kind": "defect", "severity": "medium", "file": "src/app.py", "line": 12, "title": "text", "explanation": "text", "suggestion": "text"}], "suggested_tests": [{"criteria": ["AC1"], "file": "tests/test_app.py", "title": "text", "description": "text"}], "staged": {"state": "off", "reason": null, "entry": null, "directory": null, "manifest": null, "files": []}}
```

- `criteria` has exactly one entry per criterion of `--criteria`, in their order: `state` `met`, `not_met`, `blocked` or `not_verifiable`, `basis` `executed` (a check the AI ran proves it) or `read` (it only read the code and the tests), and `evidence` of at most 2000 characters. A state is the second AI's opinion, as data: it never replaces a result or a check of the `qa` agent, and `blocked` or `not_verifiable` is not a failure.
- At most 30 findings, as in a review, and at most 30 `suggested_tests`, each for 1 to 50 distinct criteria of the list, with `file` as in a review, a title of at most 200 characters and a description of at most 2000. An answer without findings and without suggested tests needs `"completed": true` and a summary.
- A missing, repeated or unknown identifier, a key outside the schema (a `tests` key included, when `Testing may write new tests` is not ticked), a marker of the process instrument or an answer past its bound is `bad_output`. The answer is at most 3 MiB for a verification, a practical bound for one state per criterion besides the findings; 1 MiB for the other kinds.
- There is no `--previous`: each cycle starts afresh.

### Proposed tests

With `Testing may write new tests` ticked as well, the prompt of a verification adds the rule below and a `tests` key to the schema, `"tests": [{"path": "tests/test_app.py", "criteria": ["AC1"], "content": "..."}]`: new test files, each for 1 to 50 distinct criteria of the list; an empty list is fine. No option of the command line switches it on: only the line does. The second AI never writes into the project: the files are answer data. Without the line, a `tests` key is `bad_output`; with it, an answer without one is `bad_output` too, and so is a test with a key outside the schema, or with a criterion that is not in the list or is named twice. A proposed file also counts as an answer that is not empty.

Only once the answer is valid, the repository unchanged and the model not refused, the engine checks the set against a mechanical location rule. The first violation refuses the whole set: nothing is staged, the result stays `done` with its states, findings and suggestions, and `staged` says `refused`, with the reason and the position (`entry`, from 1) of the first file that broke the rule, never its path or its content (`entry` is null for `too_many` and `stage_failed`). The rule checks the count first, then each file in its order, each check in the order of this table:

| Reason | Meaning |
| --- | --- |
| `too_many` | The set has more than 10 files. |
| `invalid_path` | The path is empty, absolute, longer than 500 characters, or has an empty or `..` component, or a component with a character other than letters, digits, `.`, `_` and `-`. |
| `dot_component` | A component starts with `.`. |
| `duplicate_path` | The path of an earlier file, also when only the case differs. |
| `invalid_name` | The name follows none of the families below, or it is a `conftest`, `__init__`, `setup` or `*.config.*` file, or it is inside a `fixtures`, `helpers`, `__mocks__`, `testdata` or `snapshots` directory, in any case. |
| `no_family_nearby` | Its directory does not hold, at the base commit, a tracked regular file of the same family: a test added after the base, a link or a directory does not count. |
| `parent_unsafe` | Its directory is missing from the working tree, is not a directory, or is reached through a symbolic link. |
| `target_exists` | Its directory already holds that name, also in another case. |
| `not_utf8` | The content cannot be written as UTF-8 (a lone surrogate). |
| `hidden_characters` | A control character other than a tab, a line feed or a carriage return, a bidirectional or other format character, a separator other than the space, or an invisible character, which could make a reviewer read other code (Trojan Source). |
| `shebang` | The content starts with `#!`. |
| `too_large` | More than 64 KiB of UTF-8. |
| `empty_content` | Only blanks. |
| `credential_pattern` | A credential format that the redaction knows, an assigned password or a URL with a password; a literal of 16 characters or more, without blanks, quoted or not, assigned to a name whose last word is `secret`, `token`, `auth`, `passphrase`, `client_secret`, or `key` after `api`, `access`, `private`, `secret`, `signing`, `encryption`, `master`, `session` or `hmac` (`API_KEY`, `SECRET_KEY`, `secretKey`, `SIGNING_KEY`, `clientSecret`, `auth_token`, `export API_TOKEN=…`; not `auth_url`, `token_type`, `MAX_TOKENS` or `author`, nor a call such as `get_token()`); a run of 40 hexadecimal characters or more with digits and letters, such as a Git commit or a SHA-256 written in the test; or a run of 40 base64 or base64url characters or more that mixes digits, upper and lower case and, among its letters and digits, changes between them at least twice in five characters, unlike a long identifier or a path whose segments are words (`/api/v1/Users/42/Orders/7`). A synthetic value counts too: build such values in the test from shorter parts. |
| `personal_data` | An e-mail address outside `example.com`, `example.org`, `example.net` and the domains ending in `.test`, `.invalid` or `.example` (and the domains below them). Any other text shaped like `local@host.domain` counts too, such as `pkg@1.2.3-beta.rc` or `x@self.weights` (write the matrix operator `@` with spaces); an address followed by a colon and a password or a port, with or without a path after the port (`name@host.domain:secret`, `name@host.domain:8080/x`), counts as well. An scp-style SSH remote, where a path with a slash follows the colon, such as `git@github.com:owner/repo.git` or `git@ssh.dev.azure.com:v3/org/project`, does not. Other personal data is left to the reviewer. |
| `stage_failed` | Not a rule: the set passed, but its staging directory could not be written (a full disk, for example); nothing is left, and the result keeps its states, findings and suggestions. |

The families: Python `test_*.py` and `*_test.py`; JavaScript and TypeScript `*.test.*` and `*.spec.*` with `js`, `jsx`, `ts`, `tsx`, `mjs` or `cjs`; Go `*_test.go`; Dart `*_test.dart`; Java and Kotlin `*Test.java`, `*Tests.java`, `*IT.java` and `*Test.kt`; Ruby `*_spec.rb` and `*_test.rb`; Bats `*.bats`. A language without a naming pattern for its test files (Rust, for example) has none, so its tests stay suggestions in text, like helpers, fixtures and configuration. A Git command that cannot start or passes its time limit while the rule reads the base commit gives `repository_unreadable`; a directory the base commit does not have counts as one without a test of the family (`no_family_nearby`).

When the whole set passes, it is staged outside the repository, in a new directory of the scratch base named `ifdev-second-ai-staged-<random>` (mode 0700), with `files/<path>` (mode 0600) and `manifest.json`, which names the base commit, the repository and each file's path, criteria, size and SHA-256. `staged` is then:

```json
{"state": "staged", "reason": null, "entry": null, "directory": "/tmp/ifdev-second-ai-staged-<random>", "manifest": "sha256:<digest of manifest.json>", "files": [{"path": "tests/test_app.py", "criteria": ["AC1"], "size": 120, "sha256": "<digest>"}]}
```

The content of a file is never printed. `state` is `off` without the new-tests line, `none` when the list is empty, `refused` (with a reason of the table above) or `staged`; a `tree_changed`, or any other `not_run`, stages nothing.

`apply --conductor <ai> --repo <dir> --staged <directory> --accept <file>` writes the files the team's reviewer approved; the `qa` agent runs it, with the hash check and the accept file, from the main agent's hand-off. `--staged` is the `directory` of the result, and `--accept` is a JSON file of at most 64 KiB, `{"manifest": "sha256:<digest>", "paths": ["tests/test_app.py"]}`, with the `manifest` of the result and 1 to 10 distinct paths. A file that cannot be read, is larger, is not that object or repeats a key is a usage error (exit 2), and so is a missing or unknown option; the message repeats nothing of it. Otherwise it prints one JSON object, with exit status 0:

```json
{"v": 1, "kind": "apply", "status": "applied", "reason": null, "files": ["tests/test_app.py"]}
```

`status` is `applied` or `refused`, with its `reason`; `files` lists the files written, in the order of the manifest, and is empty when it refused. When the output cannot be written (exit status 2), `apply` may already have written the files and removed the staging directory: check `git status`. In this order, `apply`:

1. passes the gates of a verification: `nested`, `no_file`, `settings_invalid`, `off` (the Testing line or the new-tests line is not ticked), `same_ai`, `not_installed`, `repository_unreadable`, then `project_off`, `project_forbidden` and `no_consent` (also first, for a directory that is not a project), and `unsafe_location` when the temporary directory of the session is inside the repository;
2. checks that `--staged` is a real directory directly in the scratch base (the temporary directory of the session, followed through links), named `ifdev-second-ai-staged-…`, of yours, of mode 0700, and still the same directory once open; reads `manifest.json` through it and checks its digest against `--accept` and that it names this repository; and reads each accepted file once, without following a link, as a regular file of at most 64 KiB whose size and SHA-256 are those of the manifest. Anything else is `staged_changed`, and so is an accepted path that the manifest does not list;
3. runs the whole rule again, on the bytes it read, against the current working tree and the manifest's base commit: a file created or a directory swapped for a link since the run is refused with its reason;
4. creates each accepted file with those same bytes, as a new file (never replacing one, never following a link, mode 0644 less your umask), through its directories opened one by one from the repository without following a link; it never creates a directory. A failure there (`target_exists`, `parent_unsafe`, or `write_failed` for any other error), or an interruption, removes the files this call created, so it writes all or nothing.

Whether it applied or refused, `staged_changed` included, `apply` then removes the staging directory when step 2 recognizes it; a directory it does not recognize is left as it is, and nothing is removed when it runs nested. A file the reviewer rejects is left out of `--accept` and dropped, never edited.

The gate before `apply` is the team's `dev-reviewer`, an AI agent: its approval is enough, and you see the tests only in the pull request, after the `qa` agent has run them. A proposed file may hold text written to fool that reviewer, and once approved the `qa` agent runs it with your full privileges, outside any sandbox, before any human reads it. The files are written by the AI, may repeat what it read (the project's data, ignored files, or files of your user that its read scope reaches), and are committed and pushed with the change: the toolkit refuses in them only content that looks like a credential and e-mail addresses outside the reserved domains, not all personal data, and the reviewer is told to reject real-looking personal data. Untick `Testing may write new tests` to keep proposed tests out.

A settings file whose Testing line, or new-tests line, is ticked is accepted by older toolkits too, which report what they do not run as not supported yet.

### Codex

The adapter of Codex mirrors what the isolation checks of 2026-12-04 verified with codex-cli 0.167.2 ([decision record 0008](decisions/0008-second-ai.md), decision 6). It runs, once per run:

```text
codex exec -s read-only --ephemeral --ignore-user-config --skip-git-repo-check --json -o <scratch>/out/codex-answer.txt [-m <model>] [-c model_reasoning_effort="<effort>"] -
```

or, for a verification on Linux, the writing sandbox bounded to its working directory (checks H9 and H10 of 2026-12-05):

```text
codex exec -s workspace-write -c sandbox_workspace_write.exclude_slash_tmp=true -c sandbox_workspace_write.exclude_tmpdir_env_var=true --ephemeral --ignore-user-config --skip-git-repo-check --json -o <scratch>/out/codex-answer.txt [-m <model>] [-c model_reasoning_effort="<effort>"] -
```

with the prompt on standard input, in the scratch working directory, and `CODEX_HOME` set to its dedicated home, the only variable it adds. The read-only sandbox lets the commands Codex runs write nothing; the writing one lets them write only in the working directory (without the two `exclude` keys, workspace-write would also let them write in `/tmp` and `$TMPDIR`), and never in its dedicated home or the answer's directory, which only Codex's own process writes. Neither has network; `--ignore-user-config` keeps your own Codex configuration out, and no option that bypasses the sandbox or the approvals is ever passed. The final answer is read from the `-o` file: a missing, unreadable, non-UTF-8 or oversized file is `bad_output`.

Codex uses its own login, in a dedicated home that you create and log in to once, in your own terminal (agents never run a login):

```bash
mkdir -p "$HOME/.local/state/ifdev-agent-team"
chmod go-w "$HOME/.local" "$HOME/.local/state" "$HOME/.local/state/ifdev-agent-team"
mkdir -m 700 "$HOME/.local/state/ifdev-agent-team/codex-home"
CODEX_HOME="$HOME/.local/state/ifdev-agent-team/codex-home" codex login --device-auth
CODEX_HOME="$HOME/.local/state/ifdev-agent-team/codex-home" codex login status
```

The path is fixed. Before each run, without calling a model, the adapter checks, reading only metadata and lists of names and opening no file (`unsafe_tool_home`):

- your home directory (followed through a link, as for the settings) and `.local`, `.local/state` and `.local/state/ifdev-agent-team` below it are directories of yours that only you can write in, and none below your home directory is a symbolic link; with a umask of 002, run `chmod g-w` on them;
- the dedicated home is a real directory of yours with mode 0700;
- it holds none of the names you could add to change what Codex loads: `AGENTS.md`, `AGENTS.override.md`, `config.toml`, a name starting with `hooks`, `rules`, `agents` (in any case), and no hidden file other than the `.sandbox_migration` that Codex creates. A `.env` there is refused because Codex loads it and passes its variables to the commands it runs;
- `skills` holds only the `.system` directory that Codex installs, and `plugins` only its `.remote-plugin-install-staging` and `cache`: Codex loads every skill there into its prompt.

Then it runs `codex login status` there (`not_authenticated` unless it says `Logged in`; `exit_error` when that check does not end within 10 seconds or is stopped by a signal, because it then says nothing about the login). That check reads only the local login file: a revoked login shows only in the run, as `exit_error`. The other directories that Codex creates there itself (`cache`, `log`, `tmp`, `shell_snapshots` and others, some with mode 0775) and its database and login files are accepted. An `instructions.md` or a `prompts` directory there is not refused: the checks of 2026-12-04 verified that codex-cli 0.167.2 loads neither into a run.

Codex keeps its own files in that home: the login (`auth.json` and its locks), a login log (`log/codex-login.log`), caches (`cache`, `models_cache.json`) and state databases (`*.sqlite`). After real runs with `--ephemeral`, the checks of 2026-12-04 found no content of a review kept there (empty memory, state and log tables, no shell snapshots), but the toolkit deletes nothing in it. To clean it without logging in again, in your own terminal and while no run is in progress, start a new home with only `auth.json` and set the old one aside, then delete `codex-home.old` yourself once you have checked it. If a `codex-home.old` from an earlier cleanup is still there, check and delete it first, because `mv codex-home codex-home.old` would otherwise move the home inside it:

```bash
cd "$HOME/.local/state/ifdev-agent-team"
mkdir -m 700 codex-home.new
mv codex-home/auth.json codex-home.new/
mv codex-home codex-home.old
mv codex-home.new codex-home
```

What Codex can read: the whole project, ignored files and Git history included, and also the other files of your user on this computer, such as SSH keys, other projects and its own login file, because no setting was found that restricts its reads (`read_scope` is `user_files`). What it reads goes to OpenAI under the terms of the account you logged in with; the toolkit cannot see or prevent what is kept, and what was sent stays with OpenAI. Codex may use its own internal subagents, which cannot be switched off. Its events do not name the model it used, so `model_confirmation` is `not_reported`. A model your account cannot use gives `model_unavailable`; an effort the model does not accept gives `exit_error`. Its JSON events can be long: only their last 256 KiB are kept, to recognize a failure, and the answer comes from its file.

### In a session

The `second-ai` skill, installed for Claude Code and Codex, holds the flow, and one sentence of the global instructions points to it at the start of a task that changes executable behavior:

- the main agent runs `plan` once at the start of the task, and before the first role of every task for the [phase lines](#phase-lines). Without a file, or with the second validations off and no phase line, nothing changes. A phase that cannot be applied is asked about once, before that phase, and is not run without an answer. A ticked `Testing may write new tests` asks nothing more: the Testing line is the opt-in;
- in a project that is not listed, it shows you `consent_text` once per session; only you add the line, by hand, and without your answer nothing runs. A project's `second-ai: off`, a `[ ]` line, a project that no line can allow (`no_consent` without `consent_text`) or a restriction of the session means no run and no question. Your `[x]` line allows whichever AI the Review line names when a review runs, whichever AI the Architecture line names when a proposal is reviewed, whichever AI the Testing line names in a Testing cycle, and whichever AI the Review and Architecture phase lines name when it runs that phase's roles: changing those AIs later uses the same line;
- with Architecture `ready`, it starts one `run --kind architecture` for each cycle of the `architect-reviewer`, in the background at the same time, with a brief of only the objective, the acceptance criteria, the decision to make and the scope, and the proposal exactly as the `architect-reviewer` gets it, both without secrets or real personal data (replaced with synthetic values in both copies of the proposal, or no run), and changes nothing in the working tree (no branch, no decision record written) until it returns. You get one delivery: both verdicts side by side, each finding once, marked as the `architect-reviewer`'s, Codex's or both, the divergences, and the main agent's decision on each finding that only Codex raised; a `not_run` leaves the `architect-reviewer`'s review standing, with the reason;
- with Testing `ready`, it starts one `run --kind testing` per cycle of the `qa` agent, only when the `qa` agent runs, after the reviewers have no material findings left, and waits for it to return before the `qa` agent starts (in the background, waiting for it to return, when the tool limits how long a command it waits for may take), with a brief of only the objective and a criteria file of the numbered acceptance criteria, both without secrets or real personal data, and changes nothing in the working tree until it returns. When the result has staged tests, the `dev-reviewer` agent reviews each staged file first, read-only, against a security checklist that includes real-looking personal data, and approves or rejects it without editing it; the main agent runs `apply` with the approved ones only, and removes the staging, the brief and the criteria file. The `qa` agent gets the applied files, labelled as written by Codex and reviewed (it does not rewrite them), and the suggested tests, as suggestions, not the states or the findings, and runs its full verification; a failing applied test is a finding for the Dev; afterwards the main agent compares the states with the `qa` agent's results per criterion and decides each divergence, with its reason. An interrupted run (exit status 130, 143 or 129, `error: interrupted`) is reported as not run and blocks nothing;
- with Review `ready`, it starts one `run` per review cycle, in the background beside the `dev-reviewer`, with a brief of only the objective and the acceptance criteria, without secrets or real personal data, and the default branch as `--base`, and changes nothing in the working tree until the run returns. From the second cycle on it passes `--previous` with only the second AI's earlier findings, and runs without it, saying so, when `run` refuses that file;
- when the interpreter is refused, it tries once more with the system's `python3` (`command -p -v python3`), then reports the error and goes on without a second validation;
- for a review or an architecture review, it merges duplicate findings with the Reviewer's or the `architect-reviewer`'s (a Testing cycle follows its own item above), verifies in the code each one that only the second AI raised, accepts or refuses each with its reason, and never takes the result as an approval;
- its report gives, per phase and cycle, the AI, the model (confirmed or not), the effort, and the result or `not run` with its reason. A second validation that did not run does not prevent COMPLETE. The decision on each finding stays in the session report; a pull request body gives only the counts;
- when the toolkit checkout that runs the engine has commits or uncommitted changes in the `second-ai` or `settings` directories or the `second-ai` skill, or, for a role run, in `core/agents`, `core/reviewers`, `core/rules` or `core/skills`, compared with its default branch, it asks you before each run of any kind, because the run would use that code; a proposal that only plans such a change does not count.

### Adapters

The settings registry (`settings/ts_schema.py`) says which AIs exist, their capabilities and their executable. Codex is the only AI with an adapter, `second-ai/sa_adapter_codex.py`. An AI has an adapter when a module `sa_adapter_<ai>.py` sits next to `second_ai.py`; its contract is described in `second-ai/sa_adapters.py` (what its commands can read and when that was verified, its provider and what its CLI keeps on this computer for the consent text, its sandboxes and the platforms where each was verified, and whether it needs only the end of the standard output). Adding the adapter of an AI the registry already knows is adding that module and nothing else. Its checks before the run (the login) see the same environment as the run, the variables the adapter adds included. Every module of the runtime is loaded only from its source file in the same checkout, never from a cache or another directory.

## Problems

A problem is shown as `line <n>: <message>`, or `file: <message>` when it is about the whole file. Messages never repeat a value of the file, and nothing is corrected, guessed or partly used. A problem that depends on a refused line appears after that line is fixed.

| Problem of the file | What to do |
| --- | --- |
| the home directory of this user is unknown or not an absolute path | Run the command as a user with a home directory in the user database. |
| HOME is not this user's home directory | Run the command from a normal session of your user, or unset `HOME` in that environment. |
| the directory of the file is a symbolic link or not a directory | Use a real directory; `~/.config` itself may be a link. |
| the directory of the file belongs to another user | The directory must belong to the user that runs the command. |
| the directory of the file can be written by its group or by others | `chmod go-w ~/.config/ifdev-agent-team` |
| the file is a symbolic link | Keep the file itself at that path, not a link to it. |
| the file is not a regular file | A directory, pipe, socket or device is at that path. |
| the file or its directory cannot be read | Give your user permission to read both. |
| the file belongs to another user | The file must belong to the user that runs the command. |
| the file can be written by its group or by others | `chmod go-w ~/.config/ifdev-agent-team/config.md` |
| the file is larger than 64 KiB | Remove what is not a setting. |
| the file is not UTF-8 text | Save it as UTF-8. |

| Problem of a line | What to do |
| --- | --- |
| the first line must be exactly "# Toolkit settings v1" | Blank lines and comments may come before it; a byte order mark may not. |
| this version of the settings is not known; the rest of the file was not read | Update the toolkit, or write the file for version 1. |
| the line has a tab, a carriage return or another control or invisible character | Use spaces and plain line endings (LF). |
| write a comment as a whole line "<!-- text -->", without "--" or ">" in the text | Nothing before or after the comment on its line. |
| unknown heading | Only the seven headings of the example exist (and `## Notifications`, which is ignored). |
| this section is repeated | Keep one. |
| this line is not inside a known section | Prose and lines below an unknown heading are refused. |
| write the AI as "- [x] Name" or "- [ ] Name" | Nothing else on the line. |
| unknown AI | See [AIs](#ais); names are case-sensitive. |
| this AI is repeated | Keep one line. |
| this AI has no adapter yet and cannot be ticked | Leave it unticked or remove it. |
| this AI is not ticked in "## AIs" | Tick the AI or remove this line, also when its own box is not ticked. |
| this AI cannot be used in this line | See [AIs](#ais). |
| after the AI, only a model and then an effort are accepted, once each, in the documented form | ``Claude, model `name`, effort `level` ``; both are optional. |
| invalid model | Up to 100 letters, digits and `.` `_` `:` `/` `-`, starting with a letter or digit. |
| this AI does not accept this effort | See [AIs](#ais). |
| the effort auto is only for a phase | A second validation takes a fixed effort, or none. |
| write the phase as "- Phase: AI", without a checkbox | Delete the line to leave the phase to the principal AI. |
| unknown phase | Only Analysis, Architecture, Design, Implementation, Review and Testing exist. |
| this phase is repeated | Keep one line. |
| write the second validation as "- [x] Architecture: AI", "- [x] Review: AI" or "- [x] Testing: AI" | Or the exact text of the new-tests line. |
| only Architecture, Review and Testing have a second validation | Remove the line. |
| this second validation is repeated | Keep one line. |
| new tests are ticked without a ticked second validation of Testing | Tick Testing too, or untick this line. |
| unknown setting in this section | See the [settings table](#settings) for the lines of each section. |
| this setting is repeated | Keep one line. |
| the timeout must be from 1 to 60 whole minutes | For example `- Timeout: 20 minutes`. |
| write "on" or "off" | In lowercase, nothing else. |
| write the path between backquotes, absolute and normalized | For example ``- Local directory: `/srv/process-metrics` ``. |
| write the project as "- [x] `path` origin `origin`" (allowed) or "- [ ] `path`" (forbidden) | An allowed project needs its origin; a forbidden one has none. |
| the project path must be absolute and normalized | From `/`, without `~`, `.`, `..`, doubled or final slashes. |
| the origin must be "host/owner/repository" or "none" | Lowercase host; no scheme, user, port or `.git`. |
| this project is repeated | A path appears once, allowed or forbidden. |

## When the installer does not create the file

The installer looks for the file first: when it exists, in any state, it is reported as `present` and left untouched. Otherwise it creates it through open directories, never following a link, so a directory replaced while it runs cannot redirect the write.

- When your home directory or `~/.config` is a symbolic link, belongs to another user or can be written by its group or by others, the file is **not created**: the installer warns `not created: …` with the reason and installs everything else. Fix the directory (for example `chmod go-w ~/.config`) and run the installer again, or create the file yourself from `config.example.md`.
- When `~/.config/ifdev-agent-team` is a symbolic link, belongs to another user or can be written by its group or by others, the installer reports `refused` with the reason and **stops without changing anything**: fix that directory (`chmod go-w ~/.config/ifdev-agent-team`, or replace the link with a real directory) and run it again.

`--dry-run` reports `would create`, `present`, `skipped` or `refused`, and writes nothing.
