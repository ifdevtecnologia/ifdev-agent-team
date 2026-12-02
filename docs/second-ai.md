# Toolkit settings

For the owner of a machine: one personal file for the settings of the toolkit. It says which AIs you use, which AI, model and effort each phase should have, where a second validation by another AI may happen, and where the process metrics and the benchmark keep their files and whether notifications show and sound. The decisions behind it are in [decision record 0009](decisions/0009-toolkit-settings.md), which amends [decision record 0008](decisions/0008-second-ai.md).

## What works today

Only **reading and checking the file**. The check starts no AI, uses no network and changes nothing, and no session reads the file yet:

- running a phase with another AI, or with a chosen model or effort, is **not supported yet**;
- the second validation (Review and Testing) arrives in a later release, and nothing is sent to another AI before that;
- the notifications, the process metrics and the benchmark start reading their settings in a later release; until then they keep using their environment variables only.

You can write the file now; everything that is not executed yet is reported as "not supported yet".

## The file

`~/.config/ifdev-agent-team/config.md`, in the home directory of your user and outside every project. The installer creates it from [`config.example.md`](../config.example.md), at the root of the checkout, when it is absent: in a directory with mode 0700, with mode 0600 and with safe defaults (no AI ticked, no project allowed, a time limit of 20 minutes, notifications on). After that it is your file: installing again, updating and uninstalling never change or remove it, in any state, even when it is not valid. To start again from the defaults, move it away and run the installer again.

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
- Architecture: Claude, model `claude-opus-5.5`, effort `medium`
- Implementation: Claude

## Second validation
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

## Notifications
- Desktop: off
- Sound: on

## Benchmark
- Runs directory: `/srv/benchmark/runs`
- Tasks directory: `/srv/benchmark/tasks`
```

The model names and paths are only an example: use the ones your tools accept. The check does not know which models exist.

The form is strict: the title first, then these eight headings (none is required, in any order, each once), one setting per line, exact names. Blank lines may go anywhere, and so may a comment that takes a whole line, `<!-- text -->`, without `--` or `>` in its text. Prose, tabs, invisible characters (variation selectors, as in some emoji, included), a byte order mark and other headings are refused. The file is UTF-8 with LF line endings, at most 64 KiB, and it is used whole or not at all.

- **AIs:** tick the ones you use. An AI that is not listed is not ticked. Every other line that names an AI needs it ticked, even when that line's own box is not.
- **Phases:** Analysis, Architecture, Design, Implementation, Review and Testing. A phase without a line is run by the principal AI, the one that conducts the session. The model and the effort are separate, optional fields, in that order; the effort is never taken from the model's name.
- **Second validation:** Review and Testing are switched on and off separately, and only Codex can do them. `Testing may write new tests` can be ticked only with Testing ticked.
- **Limits:** the time limit of one second validation, from 1 to 60 minutes; 20 without the line.
- **Projects:** where the second validation may happen. `[x]` allows a project, matched by the absolute path of its main working tree and by its origin (`host/owner/repository`); `none` is only for a project with no remote at all, and a project whose origin cannot be written in this form cannot be allowed. `[ ]` forbids it whatever its origin; it must be the project's real path, without links, and it does not cover the directories below it. A project that is not listed is not allowed. A project's own `second-ai: off` still wins.
- **Process metrics, Notifications and Benchmark:** the operational settings below. A path is absolute and normalized: from `/`, without `~`, `.`, `..`, doubled or final slashes, between backquotes.

### Settings

| Section | Line | Value [default] | `get` name | Variable |
| --- | --- | --- | --- | --- |
| AIs | `- [x] Name` or `- [ ] Name` | see [AIs](#ais) [none ticked] | — | — |
| Phases | ``- Phase: AI, model `m`, effort `e` `` | a ticked AI; model and effort optional [the principal AI] | — | — |
| Second validation | `- [x] Review: Codex`, `- [x] Testing: Codex`, `- [x] Testing may write new tests` | Codex only, ticked [off] | — | — |
| Limits | `- Timeout: n minutes` | 1 to 60 [20] | — | — |
| Projects | ``- [x] `path` origin `origin` ``, ``- [ ] `path` `` | allowed or forbidden [none allowed] | — | — |
| Process metrics | ``- Local directory: `path` `` | the directory of the local records [not set] | `metrics.dir` | `PROCESS_METRICS_DIR` |
| Notifications | `- Desktop: on` or `off` | desktop notifications [on] | `notify.desktop` | `IFDEV_AGENT_NOTIFY` (`0` off, `1` on) |
| Notifications | `- Sound: on` or `off` | the notification sound [on] | `notify.sound` | `IFDEV_AGENT_SOUND` (`0` off, `1` on) |
| Benchmark | ``- Runs directory: `path` `` | where the benchmark writes its runs [not set] | `bench.runs-dir` | `BENCH_RUNS_DIR` |
| Benchmark | ``- Tasks directory: `path` `` | where the benchmark reads its tasks [not set] | `bench.tasks-dir` | `BENCH_TASKS_DIR` |

The settings of the AIs come from the file only. For an operational setting, the value in effect is a command's own flag, then its environment variable when it is set and not empty, then the file, then the default. An empty variable counts as absent; any other value that is not valid is an error, and then the file is not used either.

## AIs

| AI | In a phase | In the second validation | Efforts |
| --- | --- | --- | --- |
| Claude | yes | no | `low`, `medium`, `high`, `xhigh`, `max` |
| Codex | yes | Review, Testing | `minimal`, `low`, `medium`, `high`, `xhigh` |
| Cursor | no adapter yet | no adapter yet | none |
| Antigravity | no adapter yet | no adapter yet | none |

The efforts of Codex are an assumption until they are confirmed with the real tool. A model may accept fewer efforts than its AI; the check does not know that.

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
- **A phase with a model or an effort:** `not supported yet`, whichever AI conducts the session.
- **A phase with only an AI:** `runs only when this AI conducts; with another AI conducting, not supported yet`. When that AI conducts, it is the same as leaving the phase out.
- **A phase without a line:** `the principal AI`.
- **Second validation:** `not supported yet` for what is ticked, `off` for the rest.
- **Limits, projects and the operational settings:** the values of the file, `(default)` for a default and `not set` for a path without a value. An environment variable is not shown: `get` gives the value in effect.
- **A notice first** when the group or others can read the file: run `chmod 600` on it.

`check` prints the paths and origins on its standard output. When you run it in your terminal they stay there; when an agent runs it, they enter that agent's session and reach its provider, like anything else the agent reads.

## Reading one setting

```bash
python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/settings/toolkit_settings.py" get notify.desktop
```

`get` takes exactly one `get` name of the [settings table](#settings) and prints the value in effect: `on` or `off`, or the absolute path. The settings of the AIs cannot be read this way. When the variable decides, the file is not read.

| Exit status | Meaning | Output |
| --- | --- | --- |
| 0 | the value in effect | one line |
| 3 | a path that is set nowhere | nothing |
| 1 | not usable: a variable with an invalid value, a file that is invalid, unreadable or unsafe, or a `HOME` that is not your home directory | nothing; the reason is on the error output, never with a value |
| 2 | an unknown name, other arguments, a missing `-I` or `-S`, or an output that cannot be written | nothing |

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
| unknown heading | Only the eight headings of the example exist. |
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
| write the phase as "- Phase: AI", without a checkbox | Delete the line to leave the phase to the principal AI. |
| unknown phase | Only Analysis, Architecture, Design, Implementation, Review and Testing exist. |
| this phase is repeated | Keep one line. |
| write the second validation as "- [x] Review: AI" or "- [x] Testing: AI" | Or the exact text of the new-tests line. |
| only Review and Testing have a second validation | Remove the line. |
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
