# 0009. Toolkit settings in `~/.config/ifdev-agent-team/config.md`

- **Status:** Accepted (2026-12-02)
- **Date:** 2026-12-02
- **Issue:** #101 and #119. Amends 0008 (decision 1 superseded; decisions 3 and 7 amended). Decision 7
  was amended by the owner on 2026-12-02, after review.
- **Approval:** the owner chose the format, path, title, installer seeding, hand-written consent and
  no `ai.md` support on 2026-12-02; two independent reviews.
- **Amended by:** the amendment of 2026-12-05 (issue #124, accepted by the owner on 2026-12-05): the
  `Architecture` line of `## Second validation`.
- **Amended by:** the amendment of 2026-12-05 (issue #111, accepted by the owner on 2026-12-05): the
  `Testing` line of `## Second validation` runs.
- **Amended by:** the amendment of 2026-12-06 (issue #112, accepted by the owner on 2026-12-06): a phase's
  model and effort apply when Claude conducts, and the effort `auto` follows the task's story points.
- **Amended by:** 0010 (issue #113, accepted by the owner on 2026-12-07): a Review or Architecture phase line that
  names another AI runs that phase's roles in place of the conducting AI's.
- **Amended by:** the amendment of 2026-12-09 (issue #140, decided by the owner on 2026-12-07): the
  band of the effort `auto`.
- **Amended by:** the amendment of 2026-12-10 (issue #136, acceptance criteria confirmed for implementation on
  2026-12-10): a phase's model and effort also apply when Codex conducts, with any model slug.

## Context

Personal settings were split between `~/.config/ifdev-agent-team/ai.md` (0008, never released) and
loose environment variables (`PROCESS_METRICS_DIR`, `IFDEV_AGENT_NOTIFY`, `IFDEV_AGENT_SOUND`,
`BENCH_RUNS_DIR`, `BENCH_TASKS_DIR`). The owner wants one file, created by the installer.
`config.env` was rejected: it invites `source`, which executes `$(…)` in values, it resembles the
`.env` files every rule treats as secrets, and it needs a new parser and indexed keys for lists. A
file inside the checkout was rejected because the active agent can write it and Git tools reach it.

## Decision

1. **File.** `config.md` in the home directory of the effective user, below
   `.config/ifdev-agent-team/`. Strict Markdown: the 0008 grammar (`sa_config.py`) with the title
   `# Toolkit settings v1`, whole-line comments `<!-- text -->` (no `--` or `>` in the text), no
   required section and three new sections. UTF-8, LF, at most 64 KiB, no BOM. Refused characters:
   those where `str.isprintable()` is false, plus `sa_config.INVISIBLE`. Unknown headings, prose,
   repeated sections or lines are refused. Problems are reported as `line n:` or `file:`, never
   with a value. The file is applied whole or not at all. `ai.md` is not read, migrated or reported.
2. **Home.** Every reader takes the home from `pwd.getpwuid(os.geteuid()).pw_dir`, which must be
   absolute. When `HOME` is set and its realpath differs, `get`, `check` and the future `plan`
   and `run` refuse, with `file: HOME is not this user's home directory`, without reading anything.
   Only the module API accepts another home (`main(argv, home=…)`), for tests. Nothing in argv or
   the environment does.
3. **Neutral reader.** A new top-level `settings/` directory, Python 3.9+ standard library, flat
   modules: `ts_schema.py` (sections, settings, AI registry, moved from `sa_registry.py`),
   `ts_read.py` (home, descriptor-checked read), `ts_parse.py` and the command
   `toolkit_settings.py` (`check`, `get`), run only as `python3 -I -S -B`. It is a new managed item,
   `settings|.local/share/ifdev-agent-team/settings|claude,codex`. `second-ai/` imports it and
   never the reverse; `second_ai.py check` delegates to the same check.
4. **Same-revision use.** Code in the checkout (the benchmark, `process-metrics/`, `second-ai/`)
   loads `settings/` from its own realpath, with the source-only finder `second_ai.py` already uses.
   `agent-notify.sh` resolves its own link with a `readlink` loop (Bash 3.2, at most 40 hops) and
   calls `<checkout>/settings/toolkit_settings.py`. A skill calls
   `<skill directory>/../../../settings/toolkit_settings.py`, which the kernel resolves through the
   skill's link to the same checkout. None of them use whatever happens to be installed elsewhere.
5. **Precedence.** Second-AI settings come from the file only. The project's `second-ai: off` and
   session restrictions still win (0008). Operational settings: the command flag, then a non-empty
   environment variable, then the file, then the default. An empty variable means absent. An
   invalid non-empty value is an error. When the variable decides, the file is not read.
6. **Consent.** Project lines are written only by the user, by hand. They are never seeded,
   inferred or appended by any tool, and agents never edit the file.
7. **Seeding** (amended by the owner on 2026-12-02, after review). When the file is absent, the
   installer copies the bytes of `config.example.md` (checkout root) through
   `scripts/lib/seed_settings.py`, run with `python3 -I -S -B`:
   - first, without checking the home directory or `.config`, look for `config.md` (`lstat`): an
     existing file, in any state, is left untouched and reported as `present`, whatever the state
     of those two directories. An existing `ifdev-agent-team` is opened with
     `O_DIRECTORY|O_NOFOLLOW` and checked on its descriptor first;
   - a home directory or `.config` that is a symbolic link, belongs to another user or is group- or
     other-writable is skipped: the file is not created, a warning without values says why
     (`not created: …`) and the rest of the installation goes on;
   - otherwise open the home directory and open or create (0700) `.config` and `ifdev-agent-team`
     relative to the open descriptors, with `O_DIRECTORY|O_NOFOLLOW`, so nothing is ever written
     through a link;
   - `ifdev-agent-team` keeps the strict rule: a symbolic link, another owner or a group- or
     other-writable mode (checked with `fstat` on its descriptor) is refused and the installer stops
     before changing anything else;
   - write a temporary file with `O_CREAT|O_EXCL|O_NOFOLLOW`, mode 0600, and `fsync` it;
   - `os.link` it to `config.md` with `dir_fd` on both sides, which never overwrites; then
     `unlink` the temporary file. Once linked, a failure to tidy up is only a warning.

   The dry run reports `would create`, `present`, `skipped` or `refused` and writes nothing.
   Uninstall never removes the file or its directory. Because the creation works on descriptors,
   replacing a directory between the checks and the creation cannot redirect the write. The first
   version refused an unsafe home directory or `.config` and stopped the installer even when the
   file already existed; the owner chose to skip instead, so a linked `.config` (common with dotfile
   managers) or a group-writable home does not block the installation.

8. **Example.** `config.example.md` has safe defaults: `## AIs` with Claude and Codex unticked,
   `- Timeout: 20 minutes`, `- Desktop: on`, `- Sound: on`. Every other line is a commented,
   synthetic example. Tests require that it parses to the defaults, that every setting appears in
   it (active or commented) and that every commented example parses once uncommented.
9. **Failures.** Second AI: an invalid or unsafe file means not run, with the reason
   `settings invalid`. Notifications fail closed: an explicit variable still wins; otherwise a
   failure of the reader, the file, Python or the environment value turns off the file-controlled
   channel (desktop, sound). The bell is not file-controlled. The hook always exits 0. Process
   metrics: the next destination. Benchmark: refuse to run.

### Settings

| Section | Line | Value [default] | `get` name | Variable |
|---|---|---|---|---|
| AIs | `- [x] Name` or `- [ ] Name` | Claude, Codex; Cursor and Antigravity known but cannot be ticked [none ticked] | — | — |
| Phases | `- Phase: AI[, model \`m\`][, effort \`e\`]` | Phase is one of Analysis, Architecture, Design, Implementation, Review, Testing; AI is Claude or Codex and must be ticked; model `[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}`; effort from the registry; may name the principal AI, model or effort "not supported yet" [principal AI] | — | — |
| Second validation | `- [x] Architecture: Codex…`, `- [x] Review: Codex…`, `- [x] Testing: Codex…`, `- [x] Testing may write new tests` | Codex only, must be ticked; new tests need a ticked Testing [off] | — | — |
| Limits | `- Timeout: n minutes` | 1–60 [20] | — | — |
| Projects | `- [x] \`path\` origin \`origin\``, `- [ ] \`path\`` | absolute normalized path (no `~`, `.`, `..`, `//`, final `/`), compared exactly with the realpath of the main worktree (parent of `git rev-parse --git-common-dir`); origin is `host/owner/repo` or `none`; identity = the path string; a repeat is refused [none allowed] | — | — |
| Process metrics | `- Local directory: \`path\`` | absolute normalized [none] | `metrics.dir` | `PROCESS_METRICS_DIR` |
| Notifications | `- Desktop: on\|off` | [on] | `notify.desktop` | `IFDEV_AGENT_NOTIFY` (`0` off, `1` on) |
| Notifications | `- Sound: on\|off` | [on] | `notify.sound` | `IFDEV_AGENT_SOUND` (`0` off, `1` on) |
| Benchmark | `- Runs directory: \`path\`` | absolute normalized [none] | `bench.runs-dir` | `BENCH_RUNS_DIR` |
| Benchmark | `- Tasks directory: \`path\`` | absolute normalized [none] | `bench.tasks-dir` | `BENCH_TASKS_DIR` |

Codex efforts remain an assumption until confirmed with the real tool.

**Amendment (2026-12-05, issue #124).** `## Second validation` gains its own line
``- [x] Architecture: Codex[, model `m`][, effort `e`]``, for the review of each architecture
proposal by another AI (0008, amendment of the same date), independent of the Review line: each
line switches on only its own kind. It follows the grammar of the other lines: a new capability,
`second_architecture`, that only Codex has (Claude gives "this AI cannot be used in this line"),
an AI that must be ticked in `## AIs`, and no repeat. The messages that list the lines now name
Architecture, Review and Testing, in the order of the phases. `check` reports a ticked
Architecture line as running when another AI conducts, in an allowed project, like Review. The
same `[x]` project line allows both kinds, so a project already allowed is not asked again, and
the consent text lists what an architecture review sends. No setting, section, managed item or
installer step is added. A toolkit older than this amendment refuses a file with the line. The
status of this record stays Accepted.

**Amendment (2026-12-05, issue #111).** The `Testing` line now switches on the check of the change
against its acceptance criteria in each Testing cycle (0008, amendment of the same date): `check`
reports a ticked Testing line as running when another AI conducts, in an allowed project, like
Architecture and Review. `Testing may write new tests` switches on proposed tests: `check`
reports it as `yes` and `plan` says `writing` `true`; it is still refused without a ticked
Testing. The same `[x]` project line allows all three
kinds (owner Q3), so a project already allowed is not asked again, and the consent text says what a
Testing cycle sends, that the AI may run the project's commands and tests in its sandbox without
network and that their output goes to its provider, and that with the new-tests line the tests it
proposes may be added after the team's reviewer approves them. No setting, section, managed item or
installer step is added; the lines already existed, so older toolkits accept the file. The status
of this record stays Accepted.

**Amendment (2026-12-06, issue #112).** With Claude Code conducting, a phase line that names Claude
applies its model and effort to every role of the phase that the main agent starts, the estimators
included; another AI for a phase, and any phase line with Codex conducting (#136), stay not supported.

1. **Aliases only, never converted.** The registry gains, per AI, the models its tool accepts for a
   role it starts while it conducts (`phase_models`; Claude: `sonnet`, `opus`, `haiku`, `fable`, the
   closed list of the Agent tool on 2026-12-06, which refuses a full id before starting anything). A
   full model id stays valid in the file: `check` reports it as not supported by Claude Code, citing
   the aliases, and `plan` as `not_supported` with the fixed reason `model_not_alias` and the model
   byte-exact. The model is never converted.
2. **Effort `auto`.** Accepted only on a phase line (`the effort auto is only for a phase` on a
   second validation line, exit 1). Its effort comes from the task's story points: 1 or 2 `medium`,
   3 or 5 `high`, 8 or 13 `xhigh`. The story points are decided by the estimation step (0006,
   amendment of the same date); a role started before the accepted estimate uses the tool's default
   effort, and after it every role start of the phase uses the same effort. A fixed effort never
   changes. A toolkit older than this amendment refuses a file with `auto`.
3. **`plan` stays `v` 1.** `principal` and `not_supported_yet` are unchanged; two new states:
   `applied` (`ai`, `model` or null, `effort`, the line's literal value, which may be `auto`,
   `applied_effort`, the only effort ever passed to a tool, `effort_basis` `fixed`, `estimate`,
   `no_estimate` or null, and `roles` in the order of the phase map) and `not_supported` (`reason`,
   `ai`, `model`, `effort`, `roles`). The phase map (`second-ai/sa_phases.py`) puts every agent of the
   toolkit in exactly one phase. `plan --story-points <n>` takes exactly one value of the scale (else
   exit 2, without repeating it) and adds the top-level `estimate` (`story_points`, `auto_effort`),
   a pure function of that option, also when the file is missing or not valid; without the option it
   is null. The engine computes no median: the rules live in the estimation guide.
4. **Applied by instruction.** No agent file fixes a model or an effort (the validator refuses the
   keys). The Claude Code adapter of the global instructions runs `plan` before the first role of
   each task and passes `model` and `applied_effort` of an applied phase as the Agent tool's `model`
   and `effort`; the `second-ai` skill holds the rest: one question before a phase that cannot be
   applied (a yes runs it with neither parameter), no retry when the tool refuses a model, the Dev
   work delegated when Implementation is applied, the sources of the story points, "phase lines not
   applied" when the file is not valid or `plan` refuses, and a report per role start (the model
   stays `not confirmed` until the owner's check C4). The phase lines apply to every task that starts
   a role; the second validations keep their own trigger. The always-loaded Claude text grows by
   251 bytes (~63 estimated tokens; `claude` 41407 to 41658 bytes), the Codex text is unchanged.

No setting, section, managed item or installer step is added (`sa_phases.py` is inside the managed
`second-ai/`). The status of this record stays Accepted.

**Amendment (2026-12-09, issue #140).** The owner changed the band of the effort `auto` on
2026-12-07, so that a 3-point task does not go up to `high` nor an 8-point task to `xhigh` where
the gain is small:

| Story points | Until this amendment | From this amendment |
| --- | --- | --- |
| 1, 2 | `medium` | `medium` |
| 3 | `high` | `medium` |
| 5 | `high` | `high` |
| 8 | `xhigh` | `high` |
| 13 | `xhigh` | `xhigh` |

It supersedes the band of item 2 of the amendment of 2026-12-06, which stays above as history; the
rest of `auto` is unchanged (without an accepted estimate it stays at the tool's default, and a
fixed effort never changes). The band stays in one place, `AUTO_EFFORTS` in
`second-ai/sa_phases.py`. The comment of a `config.md` the installer created before this amendment
still cites the earlier band: only the owner corrects it, by hand, because the toolkit never
changes that file. No setting, section, managed item or installer step is added. The status of
this record stays Accepted.

**Amendment (2026-12-10, issue #136).** With Codex conducting, a phase line that names Codex applies
its model and effort to every role of the phase that the main agent starts, like a Claude line with
Claude Code conducting (amendment of 2026-12-06). It lifts the limit that amendment left for #136.

1. **Any model, never checked offline.** Codex has no closed list of aliases: its model is a slug of
   the account's catalog, which only the call accepts or refuses. The registry says so explicitly
   (`any_phase_model` on `KnownAI`, with `phase_models` empty), instead of reading an empty
   `phase_models` as "cannot apply yet". So a Codex line is `applied` with the model byte-exact,
   never `not_supported` (`model_not_alias` stays Claude's), and `check` reports it as `applied when
   Codex conducts; with another AI conducting, the main agent asks first`. Every effort of the
   registry stays valid, `minimal` included; `auto` follows the same band. The model is never
   converted. Rejected: a list of Codex models (it would go stale with each account and release)
   and a partial state with a warning.
2. **Applied by instruction, through `spawn_agent`.** Verified with codex-cli 0.175.0 in an isolated
   home (`codex debug prompt-input`, no login or model call): `spawn_agent` takes `model` ("Model
   override for the new agent") and `reasoning_effort` ("Omit to inherit the parent effort") per
   call, applies them only with `fork_turns: "none"` and when the applicable `AGENTS.md`
   instructions ask for them, and refuses an unknown model (``Unknown model `…` for spawn_agent``) or
   an effort the model does not support (``Reasoning effort `…` is not supported for model `…` ``)
   at that call. The Codex adapter of the global instructions runs `plan` before the first role of
   each task and passes `model` and `applied_effort` of an applied phase as those two parameters, on
   the `spawn_agent` call that already starts every role with `fork_turns: "none"`, leaving out a
   null one and never converting either; a refused value means the role does not start and is
   reported, never retried with another value or none. The `second-ai` skill, installed for Codex
   too, keeps the rest, the report of each start with its phase, model (`not confirmed`), effort and
   basis included, and its refusal rule now names the effort too. No agent file changes: the validator still refuses any key
   other than `name`, `description` and `developer_instructions` in a Codex agent.
3. **What stays.** With Codex conducting, a line that names Claude stays `not_supported_yet`, and a
   Review or Architecture line that names Codex is `applied`, never `another_ai` (Codex delegates no
   phase, 0010). With Claude Code conducting, every state is unchanged. `plan` stays `v` 1. The
   always-loaded Codex text grows by 389 bytes (~97 estimated tokens; `dist/codex/AGENTS.md` 42718
   to 43107 bytes), so the Codex adapter's size budget goes from 1024 to 1400 bytes (0004); the
   Claude text is unchanged.

No setting, section, managed item or installer step is added. The status of this record stays
Accepted.

### `get` contract

`python3 -I -S -B <reader> get <name>`, with exactly one name from the table above. Second-AI
settings are not exposed through `get`.

| Exit | Meaning | stdout |
|---|---|---|
| 0 | value in effect | one line: `on`/`off`, or the absolute path |
| 3 | path setting not set anywhere | nothing |
| 1 | unusable: invalid variable value, invalid/unreadable/unsafe file, HOME mismatch | nothing; stderr gives the reason, never a value |
| 2 | usage: unknown name, extra arguments, missing `-I`/`-S`, unwritable output | nothing |

## Consequences

- One file outside every repository. The empty HOME of 0008 (decisions 5 and 11) hides it from the
  second AI again. Until reads outside the project are blocked (0008 #6), the second AI may read it,
  as with `ai.md`. The second provider still receives only what 0008 #4 lists, plus the model and
  effort as arguments.
- Residual risk: the active agent's shell can write the file. Only instruction prevents it: the
  installed global instructions say that agents never create, edit or append to it.
- A machine with an unsafe home directory or `.config` gets no file from the installer, only a
  warning; the readers then use the defaults until the user creates it by hand.
- A swapped `HOME` can no longer select another file. Tests use the module API, stub readers or
  explicit variables.
- Behaviour changes: a notification variable other than `0`/`1` is now an error (channel off).
  `bench.runner` now treats an empty `BENCH_*` as absent, as `bench.tables` already did; it used to
  become `Path("")`. A broken reader turns notifications off.
- New managed item and installer step: `MANAGED_ITEMS`, the validator's required files,
  `docs/development.md`, `docs/installation.md`, tests and a CHANGELOG **Upgrade** note (rerun the
  installer).
- 0008: decision 1 is superseded, decision 3 is amended (settings code moves to `settings/`) and
  decision 7 is amended (consent lines by hand only). The rest is unchanged.

## Revisit when

An agent edit is observed, the isolation checks change, a consumer outside Python and Bash appears,
or the reader is needed outside the toolkit.

## Amendment (2026-12-10, issue #155)

The toolkit no longer ships its own notifications, so `## Notifications`, `notify.desktop`,
`notify.sound`, `IFDEV_AGENT_NOTIFY` and `IFDEV_AGENT_SOUND` leave the schema; `get` refuses the
two names as a usage error and the variables are ignored. The file stays applied whole or not at
all with one exception, decided by the owner: a file that still holds the exact heading
`## Notifications` is valid. Its lines follow the rules of every line, and besides blank lines and
comments it accepts only `- Desktop: ` and `- Sound: ` lines, whose values are not checked; any
other line is an unknown setting, as in any section, so a line meant for another section (a
forbidden project, for instance) cannot vanish there. Nothing in the section is used; it may still
appear only once, and any other unknown heading is still refused. `check` alone prints a `notice:`
line that the section can be removed; it is not a problem and changes no exit status, and the
second validation's engine reads the file as if the section were absent. The toolkit never edits
the file to remove it: only the owner does. The rest of this record is unchanged, and its status
stays Accepted.
