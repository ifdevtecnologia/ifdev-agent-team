# Personal AI settings

For the owner of a machine: a personal file that says which AIs you use, which AI, model and effort each phase should have, and where a second validation by another AI may happen. The decisions behind it are in [decision record 0008](decisions/0008-second-ai.md).

## What works today

Only **reading and checking the file**. The check starts no AI, uses no network and changes nothing, and no session reads the file yet:

- running a phase with another AI, or with a chosen model or effort, is **not supported yet**;
- the second validation (Review and Testing) arrives in a later release, and nothing is sent to another AI before that.

You can write the file now; everything that is not executed yet is reported as "not supported yet".

## The file

`$HOME/.config/ifdev-agent-team/ai.md`, in your home directory and outside every project. You create and edit it yourself: installing, updating and uninstalling the toolkit never create, change or remove it. No project setting or environment variable (`XDG_CONFIG_HOME` included) overrides it, except that `HOME` selects the home directory: when it is not the home directory of your user, for example because a project's environment changed it, the first line of the check says so, since the file it read may not be yours.

There is no field for tokens, keys or passwords, and unknown fields are refused. Do not put secrets in it: what you write in a model or a path is printed when the file is valid.

Create the directory, write the file in it and make sure that only you can write both:

```bash
mkdir -p ~/.config/ifdev-agent-team
chmod go-w ~/.config/ifdev-agent-team
```

```markdown
# AI settings v1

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
```

```bash
chmod go-w ~/.config/ifdev-agent-team/ai.md   # an editor may create it writable by your group
```

The check looks at the file and at its own directory. Your home directory and `~/.config` themselves are not checked: do not let anyone else write there.

The model names are only an example: use the ones your tool accepts. The check does not know which models exist.

The form is strict: these five headings (only `## AIs` is required, in any order, each once), one setting per line, exact names. Blank lines may go anywhere; comments, prose, tabs, invisible characters (variation selectors, as in some emoji, included) and other headings are refused.

- **AIs:** tick the ones you use. An AI that is not listed is not ticked. Every other line that names an AI needs it ticked, even when that line's own box is not.
- **Phases:** Analysis, Architecture, Design, Implementation, Review and Testing. A phase without a line is run by the principal AI, the one that conducts the session. The model and the effort are separate, optional fields, in that order; the effort is never taken from the model's name.
- **Second validation:** Review and Testing are switched on and off separately. `Testing may write new tests` can be ticked only with Testing ticked.
- **Limits:** the time limit of one second validation, from 1 to 60 minutes; 20 without the line.
- **Projects:** where the second validation may happen. `[x]` allows a project, matched by the absolute path of its main working tree and by its origin (`host/owner/repository`); `none` is only for a project with no remote at all, and a project whose origin cannot be written in this form cannot be allowed. `[ ]` forbids it whatever its origin; it must be the project's real path, without links, and it does not cover the directories below it. A project that is not listed is not allowed.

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
python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/second-ai/second_ai.py" check
```

It needs Python 3.9 or newer, with no other package, and refuses to run without these two options:

- `-I` keeps Python from loading modules of the current directory or of `PYTHON*` variables;
- `-S` keeps it from running the startup files (`.pth`) of the packages of an environment.

`-B` avoids writing caches in the checkout, and the command never reads them. The options cannot protect you from `python3` itself: it must not come from a project, so leave any virtual environment first (or write the full path of your system's Python). The command loads its own modules only from the source files of its `second-ai/` directory, so other files placed there, also ones that Git ignores, are not loaded instead of them. What remains is a direct edit of those source files: do not let anyone else write in the checkout.

| Exit status | Meaning |
| --- | --- |
| 0 | the file is valid and the settings in effect are printed, or there is no file |
| 1 | the file has problems, all listed; nothing in it is used |
| 2 | wrong arguments, a missing `-I` or `-S`, or an output that cannot be written; it says nothing about the file |

With a valid file, the output says:

- **AIs:** `on` or `off`, and for the ones that are on whether their executable is found in the absolute directories of `PATH`. It is only looked for, never started, and it does not change the result.
- **A phase with a model or an effort:** `not supported yet`, whichever AI conducts the session.
- **A phase with only an AI:** `runs only when this AI conducts; with another AI conducting, not supported yet`. When that AI conducts, it is the same as leaving the phase out.
- **A phase without a line:** `the principal AI`.
- **Second validation:** `not supported yet` for what is ticked, `off` for the rest.
- **Limits and projects:** the values that will apply. The paths and origins are shown only here, in your terminal.

### Problems

A problem is shown as `line <n>: <message>`, or `file: <message>` when it is about the whole file. Messages never repeat a value of the file, and nothing is corrected, guessed or partly used. A problem that depends on a refused line appears after that line is fixed.

| Problem of the file | What to do |
| --- | --- |
| HOME is not set to an absolute path | Run the command from a normal session of your user. |
| the directory of the file is a symbolic link or not a directory | Use a real directory; `~/.config` itself may be a link. |
| the directory of the file belongs to another user | The directory must belong to the user that runs the command. |
| the directory of the file can be written by its group or by others | `chmod go-w ~/.config/ifdev-agent-team` |
| the file is a symbolic link | Keep the file itself at that path, not a link to it. |
| the file is not a regular file | A directory, pipe, socket or device is at that path. |
| the file or its directory cannot be read | Give your user permission to read both. |
| the file belongs to another user | The file must belong to the user that runs the command. |
| the file can be written by its group or by others | `chmod go-w ~/.config/ifdev-agent-team/ai.md` |
| the file is larger than 64 KiB | Remove what is not a setting. |
| the file is not UTF-8 text | Save it as UTF-8. |

| Problem of a line | What to do |
| --- | --- |
| the first line must be exactly "# AI settings v1" | Blank lines may come before it; a byte order mark may not. |
| this version of the settings is not known; the rest of the file was not read | Update the toolkit, or write the file for version 1. |
| the line has a tab, a carriage return or another control or invisible character | Use spaces and plain line endings (LF). |
| unknown heading | Only the five headings of the example exist. |
| this section is repeated | Keep one. |
| the section "## AIs" is missing | It is the only required section. |
| this line is not inside a known section | Prose, comments and lines below an unknown heading are refused. |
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
| unknown limit | Only `- Timeout: <n> minutes` exists. |
| the timeout must be from 1 to 60 whole minutes | For example `- Timeout: 20 minutes`. |
| this limit is repeated | Keep one line. |
| write the project as "- [x] `path` origin `origin`" (allowed) or "- [ ] `path`" (forbidden) | An allowed project needs its origin; a forbidden one has none. |
| the project path must be absolute and normalized | From `/`, without `~`, `.`, `..`, doubled or final slashes. |
| the origin must be "host/owner/repository" or "none" | Lowercase host; no scheme, user, port or `.git`. |
| this project is repeated | A path appears once, allowed or forbidden. |
