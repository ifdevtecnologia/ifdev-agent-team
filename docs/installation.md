# Installation, upgrade and uninstall

For anyone installing the agent team on a machine. The short version is in the [README quick start](../README.md#-quick-start).

## Prerequisites

- Bash (3.2 or newer), `git`, standard POSIX utilities (`ln`, `mv`, `cp`, `chmod`, `mkdir`, `readlink`, `mktemp`; and, for the `codex` target, a working `shasum` or `sha256sum` to checksum the agent copies) and `python3` (standard library only). `scripts/install.sh` uses it (3.9 or newer) to create your [settings file](second-ai.md) when it is absent, and both `scripts/install.sh` and `scripts/uninstall.sh` use it to remove the notification hook entries that earlier versions added to `~/.claude/settings.json` (see [Upgrade](#upgrade)); no pinned Python dependency is needed for this.
- For validation, lint and tests only: Python 3.9+ and the pinned development tools, see [development.md](development.md#prerequisites).
- To let agents open pull requests: the GitHub CLI, authenticated once by you in your own terminal (`gh auth login`, then `gh auth status`); agents never run the login or read its token.
- Claude Code and/or Codex, installed separately. This toolkit does not install or configure them.

## Install

```bash
git clone https://github.com/ifdevtecnologia/ifdev-agent-team.git
cd ifdev-agent-team
./scripts/install.sh --target claude --dry-run   # review the plan; changes nothing
./scripts/install.sh --target claude             # or --target codex, or --target all for both
./scripts/validate.sh                            # optional: validate the checkout (needs the dev dependency)
```

The entry-point scripts are versioned with the executable bit (the validator enforces it). If your checkout lost it, `bash scripts/install.sh` works the same way.

The clone location is free: links point to wherever the repository lives, so keep the checkout in place after installing. The one exception is the Codex custom agents (`~/.codex/agents/<role>.toml`): they are installed as regular-file copies, because Codex does not load a symlinked agent file (it lists the agent, but starting it fails with "agent type is currently not available").

## Targets

`--target` chooses what to install: `claude`, `codex` or `all` (both); repeat it to choose several. The installed targets are recorded in `~/.ifdev-ai-tools/targets`, so a later bare `./scripts/install.sh` reinstalls them. A machine installed before targets were recorded (any link to this checkout) is treated as `claude`; on a machine with nothing installed, a bare `./scripts/install.sh` refuses and changes nothing until you choose a target.

| Target | Roles run as | Read-only roles | Status |
| --- | --- | --- | --- |
| `claude` (Claude Code) | subagents of the same name | enforced (edit tools blocked) | supported |
| `codex` (OpenAI Codex CLI) | custom agents started with `spawn_agent` and `fork_turns: "none"` | by instruction only | supported; custom agent registration still needs a manual check in a Codex session |

The exact items of each target are listed in [development.md](development.md#layout): forty-five links for `claude`, and for `codex` twenty-eight links plus the fourteen agent copies (the `settings` and `second-ai` runtimes are shared by both).

## What the installer guarantees

- Uses only `$HOME`, without elevated privileges, and resolves the repository root from the script's own location.
- Creates symlinks (copies for the Codex custom agents) for exactly the destinations of the chosen targets and the missing parent directories. It never links or replaces `~/.claude`, `~/.codex`, `~/.claude/skills`, `~/.claude/agents`, `~/.codex/agents`, `~/.codex/skills`, `~/.agents`, `~/.agents/skills`, `~/.local` or `~/.local/share` as a whole, and never touches the base `~/.codex/config.toml`, so unknown siblings (your settings, other skills and agents) are preserved. In `~/.config/ifdev-agent-team`, where your [toolkit settings](second-ai.md) live, it only creates `config.md` from `config.example.md` when that file is absent (mode 0600, in directories created with mode 0700, linked into place so it never overwrites); an existing file, in any state, is left untouched, and nothing there is ever changed or removed. When your home directory or `~/.config` is a symbolic link, belongs to another user or can be written by its group or by others, it does not create the file, warns `not created: …` and installs the rest; when `~/.config/ifdev-agent-team` is, it reports `refused` and stops before any change.
- Checks prerequisites, every source, every destination and every parent directory before changing anything. It refuses symlinked parent directories (for example `~/.claude/rules` or `~/.local/share` pointing elsewhere) to avoid writing outside `$HOME` or into third-party trees, and a managed source below a symlinked directory of the checkout, so every link loads content from the checkout itself.
- A destination that already links to this repository is left as is. A link to an item's old path in this checkout (listed in `MOVED_ITEMS` in `scripts/lib/common.sh`) is relinked to the new path without a backup. A real file, a directory, a foreign symlink or a dangling symlink is **moved** (not deleted) to a unique backup directory before linking.
- Never creates `~/.claude/settings.json`. When `claude` is selected or recorded, or a run removes a retired link below `~/.claude/hooks`, it removes the three notification hook entries that earlier versions added there (`Stop`, `StopFailure`, `Notification`, exactly as they installed them), before any link, keeping every other key, hook and event semantically unchanged; an entry you edited (another path) is kept. The file is rewritten in full through a same-directory temporary file and an atomic rename, so its exact original bytes and whitespace are not preserved, only its meaning and permissions, and it is backed up first into its own `~/.ifdev-ai-tools/backups/<timestamp>-<unique>-hooks/` directory. Without those entries it reads the file and changes nothing. A preflight (invalid JSON, a non-object top level, a malformed managed-hooks shape, an unsafe symlinked path or a symlinked `~/.claude`) refuses before any change.
- For `codex`: each custom agent is written as a regular file through a temporary file in `~/.codex/agents/` and an atomic rename, and its SHA-256 checksum is recorded in `~/.ifdev-ai-tools/copies`. A copy that still matches its record is the toolkit's: a rerun updates it in place without a backup, and a link to this checkout's agent file (left by earlier versions) is replaced with a copy the same way. A file equal to the current agent is adopted: it is left in place, reported as `adopted:` (`--dry-run` says `would adopt:`) and its checksum is recorded, so it counts as the toolkit's copy and `uninstall.sh` removes it. A record that is not a well-formed SHA-256 digest is ignored, a record whose copy was replaced by a symbolic link is dropped the next time the record file is rewritten, and a checksum tool that fails its self-test (hashing a known input) makes the `codex` target refuse before changing anything; a file whose checksum cannot be computed is never taken for the toolkit's. Anything else at that path, including a copy you edited, a file you wrote with the same generated header or a link elsewhere, is backed up first. An existing `~/.codex/AGENTS.md` is backed up and replaced like any other destination, and an existing `~/.codex/AGENTS.override.md` (which Codex reads instead) is left untouched with a warning. The custom agents are read-only by instruction only: Codex does not enforce read-only roles.
- Removes links left by retired (renamed or removed) items, listed in `RETIRED_ITEMS` in `scripts/lib/common.sh`, only when the link still points exactly to this checkout's old source; a file, a directory or a link to anywhere else at that path is kept and reported. For example, the old `senior-reviewer.md` link in `~/.claude/agents/` is removed after its rename to `reviewer.md`, the agents of the reviewer family the review pairs replaced (`reviewer`, the five specialized reviewers and `architecture-reviewer`) are removed from `~/.claude/agents/` and `~/.codex/agents/`, and so are the removed Codex supervision's `supervise-claude` skill directory link (in the Codex skills directory) and its `~/.codex/ifdev-autonomous.config.toml` profile link, and the removed notifications' links in `~/.claude/hooks/` and `~/.codex/notify/` (the emptied directories stay). A directory link is removed as a link only: nothing inside the old source directory is followed or deleted. A retired Codex agent is a copy: it is removed only while it still matches its recorded checksum, an edited one is kept and reported, and its record is dropped either way (left for a later run when `codex` is not selected).
- Is idempotent: a second run reports every managed item as unchanged and creates no backup. The summary counts links (`linked`), Codex agent copies written or updated (`copied`), backups and unchanged items separately.
- Uses a lock directory (`~/.ifdev-ai-tools/lock`) so concurrent runs cannot collide, held only while an actual change (a link, a Codex agent copy or its checksum record, or a hooks removal) is being applied. If a run is interrupted hard, the message explains how to remove the stale lock after confirming no run is active.
- `--dry-run` prints the plan, including the old hook entries that would be removed and whether the settings file would be created (`would create`), is `present`, would be `skipped` or is `refused`, and makes no changes at all (no directories, backups or locks).

## Backups and manual restoration

The state directory keeps the project's former name, `~/.ifdev-ai-tools`, so machines installed before the rename keep their lock and backups. Backups go to `~/.ifdev-ai-tools/backups/YYYYMMDD-HHMMSS-<unique>/`, preserving the relative path, for example `.../.claude/CLAUDE.md` or `.../.claude/skills/work-session/`. Each backup directory has a `MANIFEST` listing the moved paths. The toolkit never restores backups automatically; restoration is manual and deliberate, one `MANIFEST` entry at a time:

```bash
./scripts/uninstall.sh                          # remove this toolkit's links first
backup="$HOME/.ifdev-ai-tools/backups/<chosen-backup>"
cat "$backup/MANIFEST"                          # review what was moved
item=".claude/CLAUDE.md"                        # one entry from MANIFEST
# The destination must be completely absent: no file, directory or (even dangling) symlink.
if [ -e "$HOME/$item" ] || [ -L "$HOME/$item" ]; then
  echo "conflict: $HOME/$item exists; resolve it manually, nothing was moved" >&2
else
  mv -n -- "$backup/$item" "$HOME/$item"
fi
```

Repeat the check for every item; never move a backup over an existing destination. On a conflict, compare both versions and decide yourself what to keep (for example rename the current one first); the backup stays where it is until you do. Backups are never removed automatically; delete them yourself once you no longer need them.

## Check the installation

```bash
./scripts/status.sh                 # the recorded targets
./scripts/status.sh --target codex  # or one target
```

Read-only: it never writes, never takes the installer lock and never follows a symlinked parent directory (it reports it). It prints the toolkit version of this checkout (the latest released section of `CHANGELOG.md` plus `git describe` and the short commit, with a note when Unreleased already lists changes), then one line per managed item of the selected targets.

| State | Meaning | What to do |
| --- | --- | --- |
| `ok` | links to this checkout, or a Codex agent copy equal to the current file | nothing |
| `outdated` | links to an item's old path, or a Codex agent copy of an older version or not yet recorded as the toolkit's | rerun `./scripts/install.sh` |
| `modified` | a Codex agent copy you edited since it was installed | keep it, or rerun the installer (it backs your copy up first) |
| `missing` | nothing at that path | rerun `./scripts/install.sh` |
| `broken` | a dangling link | rerun `./scripts/install.sh`: a foreign dangling link is backed up and replaced; if it stops on a missing source, update or re-clone the checkout first |
| `foreign` | a file or link that is not this toolkit's | decide yourself; the installer would back it up and replace it |
| `unsafe-parent` | a parent directory is a symlink or not a directory | replace it with a real directory |

The exit status is 0 when everything is `ok`, 1 when something needs attention (including an existing `~/.codex/AGENTS.override.md`, which Codex reads instead of the installed `AGENTS.md`) and 2 on invalid usage. Links left by retired items are not reported; the installer removes them.

## Upgrade

- **Update:** `git pull`, then `./scripts/install.sh`. The links already point to the updated files, but the Codex custom agents are copies: they change only when the installer runs again, which updates every unmodified copy and backs up a copy you edited.
- **Rerun the installer when a release adds, moves or retires managed items:** `./scripts/install.sh` (idempotent). A bare run reinstalls the recorded targets. Until you rerun it, the global instructions tell the main agent to report a missing agent and run its role in a separate context. The **Upgrade** notes in [CHANGELOG.md](../CHANGELOG.md) say when a release needs it.
- **Moved sources:** the old paths `claude/CLAUDE.md`, `claude/rules`, `claude/skills` and `claude/agents` are compatibility links to the new locations in `dist/` and `core/`, kept for one release so a plain `git pull` keeps old installs working. Rerunning `./scripts/install.sh` moves your links to the new sources without backups and records the `claude` target.
- **Codex agents installed as links by an earlier version:** Codex lists them but cannot start them. Rerun `./scripts/install.sh`; it replaces each link to this checkout with a copy, without a backup.
- **A personal skill with the name of a new managed skill:** a reinstall moves it, like anything else at a managed path, to the backup directory, and `--dry-run` lists it as a backup first. Rename it and restore it from the backup to keep it. The agents read the installed global copy by path; rename a project skill with the same name to avoid confusion.
- **Adding Codex to an existing install:** `./scripts/install.sh --target codex` once; review `--dry-run` first if you keep your own `~/.codex/AGENTS.md`, because it is moved to the backups, not merged.
- **Moved checkout:** run `./scripts/install.sh --target claude` (or your targets) again from the new location; the old, now dangling links are backed up and replaced. A bare run may refuse there, because nothing links to the new location yet and a checkout installed before targets were recorded has no recorded target.
- **Retired reviewer family:** the `reviewer`, `security-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer`, `api-reviewer` and `architecture-reviewer` agents were replaced by the `dev-reviewer` with a review skill and by the `architect-reviewer`. Rerunning `./scripts/install.sh` removes their links in `~/.claude/agents/` and their unmodified copies in `~/.codex/agents/`; a copy you edited or a file of yours at one of those paths is kept and reported once. If your project's instructions name them, switch to the `dev-reviewer` with the matching review skill and to the `architect-reviewer`.
- **Removed notifications:** earlier versions shipped their own desktop, sound and bell notifications (a Claude Code hook and an opt-in Codex `notify` adapter); Claude Code and your terminal or editor notify you on their own. Rerun `./scripts/install.sh` right after the `git pull`: until then the hook entries in `~/.claude/settings.json` point to a script that no longer exists. It removes those entries (with a backup) and the old links; an entry you edited by hand, with another path, stays and must be removed by hand. If you added the `notify` line to `~/.codex/config.toml`, remove it yourself: the toolkit never edits that file. The `## Notifications` section of your settings file is ignored and can be deleted, and `IFDEV_AGENT_NOTIFY` and `IFDEV_AGENT_SOUND` no longer have any effect.
- **Removed Codex supervision:** earlier versions shipped an optional Codex supervisor (the `supervise-claude` skill and the opt-in `ifdev-autonomous` profile). It was removed because the team now covers complete deliveries on its own; rerunning `./scripts/install.sh` removes its old links (see the Upgrade notes in the changelog).

## Uninstall

```bash
./scripts/uninstall.sh --dry-run
./scripts/uninstall.sh
```

- Without `--target`, removes the recorded targets (every target when none is recorded) and updates `~/.ifdev-ai-tools/targets`; `--target claude` or `--target codex` removes one.
- The shared `settings` and `second-ai` runtimes are kept while the other target stays recorded. The old notification hook entries are removed when `claude` is selected or still recorded, or when the run removes an old hook link in `~/.claude/hooks/`, before any link.
- Never removes your settings file, `~/.config/ifdev-agent-team/config.md`, or its directory.
- Removes only symlinks that point exactly to this checkout's managed items (and to moved and retired items' old sources), the Codex agent copies that still match their recorded checksum (a copy you edited is kept and reported) together with their records in `~/.ifdev-ai-tools/copies`, and only the three hook entries earlier versions added to `~/.claude/settings.json` (backed up first, every other key, hook and event left untouched; the file itself is never deleted, and without those entries it is not changed or backed up).
- `--dry-run` prints the plan, including each record of a managed Codex agent copy it would forget from `~/.ifdev-ai-tools/copies` (`would forget the copy record: …`) and, when that file holds malformed records or records of copies since replaced by a symbolic link, that it would drop them; records of retired copies are dropped without being listed. It makes no changes at all (no directories, backups, locks or record changes).
- Keeps real files, directories, symlinks to other locations, sibling configuration, parent directories and backups.
- Refuses to operate through symlinked parent directories (including `~/.ifdev-ai-tools` and its `backups/` directory, checked before anything else) and through an unsafe `~/.claude/settings.json` (invalid JSON, non-object top level or a symlink), and lists existing backups at the end.

## What the toolkit owns

The repository owns only the linked items of the installed targets (forty-five for `claude` and twenty-eight for `codex`; two of them are shared) and the Codex agent copies that still match their recorded checksum (fourteen); in `~/.claude/settings.json`, only the three hook entries earlier versions added, which it removes. It does not version or manage the base Codex `config.toml`, the rest of `~/.claude/settings.json`, or other Claude or Codex permissions, authentication, caches, plugins, histories, built-in or third-party skills, or project trust configuration; those stay machine-local and untouched, except a skill or other item already at one of the managed paths, which is moved to the backups as described above (rename it and restore it from the backup if you want to keep it). Installing and uninstalling never change permissions, sandbox settings or command authority.

## Troubleshooting

- **A bare `./scripts/install.sh` refuses on a new machine:** choose a target with `--target claude`, `--target codex` or `--target all`.
- **The installer refuses a symlinked parent directory:** a directory such as `~/.claude/rules`, `~/.local` or `~/.local/share` points elsewhere. The installer will not write through it; replace it with a real directory yourself, then rerun. The parents of the retired items of every target are checked on every run, so a symlinked `~/.codex/agents` or `~/.claude/agents` stops the installer and the uninstaller even on a machine with only the other target.
- **The installer refuses `~/.claude/settings.json`:** fix the JSON (or replace the symlink with a real file); nothing was changed.
- **A stale lock after a hard interruption:** confirm no run is active, then remove `~/.ifdev-ai-tools/lock` as the error message explains.
- **Codex lists a team agent but reports "agent type is currently not available":** the agent file is a symlink from an earlier version; rerun `./scripts/install.sh` to replace it with a copy.
- **Codex ignores the global instructions:** an existing `~/.codex/AGENTS.override.md` takes precedence; the installer warns about it and leaves it untouched.
- **Links are dangling after moving the checkout:** see [Moved checkout](#upgrade).
