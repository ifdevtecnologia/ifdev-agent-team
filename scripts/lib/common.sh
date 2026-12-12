# shellcheck shell=bash
# Shared helpers for install.sh and uninstall.sh. Sourced, never executed directly.
# Kept compatible with Bash 3.2 (macOS default): no mapfile, no empty-array expansion.

# Managed items as "<source relative to the repository>|<destination relative to $HOME>|<targets>",
# where <targets> is the comma-separated list of install targets that own the item. An item with
# several owners is shared: uninstalling one of them keeps it while another owner stays recorded.
# Only these exact paths are ever linked or unlinked; their parent directories are never replaced.
MANAGED_ITEMS=(
  "dist/claude/CLAUDE.md|.claude/CLAUDE.md|claude"
  "core/rules/engineering-principles.md|.claude/rules/engineering-principles.md|claude"
  "core/rules/testing.md|.claude/rules/testing.md|claude"
  "core/rules/git-workflow.md|.claude/rules/git-workflow.md|claude"
  "dist/claude/agents/po.md|.claude/agents/po.md|claude"
  "dist/claude/agents/analyst.md|.claude/agents/analyst.md|claude"
  "dist/claude/agents/architect.md|.claude/agents/architect.md|claude"
  "dist/claude/agents/architect-reviewer.md|.claude/agents/architect-reviewer.md|claude"
  "dist/claude/agents/ux.md|.claude/agents/ux.md|claude"
  "dist/claude/agents/designer.md|.claude/agents/designer.md|claude"
  "dist/claude/agents/devops.md|.claude/agents/devops.md|claude"
  "dist/claude/agents/tech-writer.md|.claude/agents/tech-writer.md|claude"
  "dist/claude/agents/debugger.md|.claude/agents/debugger.md|claude"
  "dist/claude/agents/metrics-analyst.md|.claude/agents/metrics-analyst.md|claude"
  "dist/claude/agents/ux-reviewer.md|.claude/agents/ux-reviewer.md|claude"
  "dist/claude/agents/dev.md|.claude/agents/dev.md|claude"
  "dist/claude/agents/dev-reviewer.md|.claude/agents/dev-reviewer.md|claude"
  "dist/claude/agents/qa.md|.claude/agents/qa.md|claude"
  "core/skills/work-session|.claude/skills/work-session|claude"
  "core/skills/verify-changes|.claude/skills/verify-changes|claude"
  "core/skills/flutter-dev|.claude/skills/flutter-dev|claude"
  "core/skills/web-dev|.claude/skills/web-dev|claude"
  "core/skills/supabase-dev|.claude/skills/supabase-dev|claude"
  "core/skills/safe-refactor|.claude/skills/safe-refactor|claude"
  "core/skills/java-spring-dev|.claude/skills/java-spring-dev|claude"
  "core/skills/e2e-testing|.claude/skills/e2e-testing|claude"
  "core/skills/process-metrics|.claude/skills/process-metrics|claude"
  "core/skills/second-ai|.claude/skills/second-ai|claude"
  "core/skills/delivery|.claude/skills/delivery|claude"
  "core/skills/change-review|.claude/skills/change-review|claude"
  "core/skills/secure-code-review|.claude/skills/secure-code-review|claude"
  "core/skills/privacy-review|.claude/skills/privacy-review|claude"
  "core/skills/db-review|.claude/skills/db-review|claude"
  "core/skills/api-review|.claude/skills/api-review|claude"
  "core/skills/performance-review|.claude/skills/performance-review|claude"
  "core/skills/ux-review|.claude/skills/ux-review|claude"
  "core/skills/architecture-review|.claude/skills/architecture-review|claude"
  "core/skills/design-review|.claude/skills/design-review|claude"
  "core/skills/product-metrics|.claude/skills/product-metrics|claude"
  "core/skills/visual-identity|.claude/skills/visual-identity|claude"
  "core/skills/devops|.claude/skills/devops|claude"
  "core/skills/tech-writing|.claude/skills/tech-writing|claude"
  "core/skills/debugging|.claude/skills/debugging|claude"
  "core/skills/discovery|.claude/skills/discovery|claude"
  # Reader of the toolkit settings and runtime of the second validation, the same for every tool
  # (decision records 0008 and 0009). They are kept out of ~/.config/ifdev-agent-team, the owner's
  # directory, which no item may touch: install.sh only creates config.md there when it is absent.
  "settings|.local/share/ifdev-agent-team/settings|claude,codex"
  "second-ai|.local/share/ifdev-agent-team/second-ai|claude,codex"
  # Codex target: the global instructions (rules included), one custom agent file per role and
  # the skills in the shared Agent Skills directory.
  "dist/codex/AGENTS.md|.codex/AGENTS.md|codex"
  "dist/codex/agents/po.toml|.codex/agents/po.toml|codex"
  "dist/codex/agents/analyst.toml|.codex/agents/analyst.toml|codex"
  "dist/codex/agents/architect.toml|.codex/agents/architect.toml|codex"
  "dist/codex/agents/architect-reviewer.toml|.codex/agents/architect-reviewer.toml|codex"
  "dist/codex/agents/ux.toml|.codex/agents/ux.toml|codex"
  "dist/codex/agents/designer.toml|.codex/agents/designer.toml|codex"
  "dist/codex/agents/devops.toml|.codex/agents/devops.toml|codex"
  "dist/codex/agents/tech-writer.toml|.codex/agents/tech-writer.toml|codex"
  "dist/codex/agents/debugger.toml|.codex/agents/debugger.toml|codex"
  "dist/codex/agents/metrics-analyst.toml|.codex/agents/metrics-analyst.toml|codex"
  "dist/codex/agents/ux-reviewer.toml|.codex/agents/ux-reviewer.toml|codex"
  "dist/codex/agents/dev.toml|.codex/agents/dev.toml|codex"
  "dist/codex/agents/dev-reviewer.toml|.codex/agents/dev-reviewer.toml|codex"
  "dist/codex/agents/qa.toml|.codex/agents/qa.toml|codex"
  "core/skills/work-session|.agents/skills/work-session|codex"
  "core/skills/verify-changes|.agents/skills/verify-changes|codex"
  "core/skills/flutter-dev|.agents/skills/flutter-dev|codex"
  "core/skills/web-dev|.agents/skills/web-dev|codex"
  "core/skills/supabase-dev|.agents/skills/supabase-dev|codex"
  "core/skills/safe-refactor|.agents/skills/safe-refactor|codex"
  "core/skills/java-spring-dev|.agents/skills/java-spring-dev|codex"
  "core/skills/e2e-testing|.agents/skills/e2e-testing|codex"
  "core/skills/process-metrics|.agents/skills/process-metrics|codex"
  "core/skills/second-ai|.agents/skills/second-ai|codex"
  "core/skills/delivery|.agents/skills/delivery|codex"
  "core/skills/change-review|.agents/skills/change-review|codex"
  "core/skills/secure-code-review|.agents/skills/secure-code-review|codex"
  "core/skills/privacy-review|.agents/skills/privacy-review|codex"
  "core/skills/db-review|.agents/skills/db-review|codex"
  "core/skills/api-review|.agents/skills/api-review|codex"
  "core/skills/performance-review|.agents/skills/performance-review|codex"
  "core/skills/ux-review|.agents/skills/ux-review|codex"
  "core/skills/architecture-review|.agents/skills/architecture-review|codex"
  "core/skills/design-review|.agents/skills/design-review|codex"
  "core/skills/product-metrics|.agents/skills/product-metrics|codex"
  "core/skills/visual-identity|.agents/skills/visual-identity|codex"
  "core/skills/devops|.agents/skills/devops|codex"
  "core/skills/tech-writing|.agents/skills/tech-writing|codex"
  "core/skills/debugging|.agents/skills/debugging|codex"
  "core/skills/discovery|.agents/skills/discovery|codex"
)

# Sources that moved to a new path (decision record 0004), as "<old source>|<destination>". A
# destination that is still an exact link to this checkout's old source belongs to the toolkit:
# install.sh relinks it to the new source without a backup and uninstall.sh removes it. The old
# paths stay resolvable for one release through the tracked compatibility links in claude/.
MOVED_ITEMS=(
  "claude/CLAUDE.md|.claude/CLAUDE.md"
  "claude/rules/engineering-principles.md|.claude/rules/engineering-principles.md"
  "claude/rules/testing.md|.claude/rules/testing.md"
  "claude/rules/git-workflow.md|.claude/rules/git-workflow.md"
  "claude/agents/po.md|.claude/agents/po.md"
  "claude/agents/analyst.md|.claude/agents/analyst.md"
  "claude/agents/architect.md|.claude/agents/architect.md"
  "claude/agents/ux.md|.claude/agents/ux.md"
  "claude/agents/designer.md|.claude/agents/designer.md"
  "claude/agents/devops.md|.claude/agents/devops.md"
  "claude/agents/tech-writer.md|.claude/agents/tech-writer.md"
  "claude/agents/debugger.md|.claude/agents/debugger.md"
  "claude/agents/metrics-analyst.md|.claude/agents/metrics-analyst.md"
  "claude/agents/ux-reviewer.md|.claude/agents/ux-reviewer.md"
  "claude/agents/dev.md|.claude/agents/dev.md"
  "claude/agents/qa.md|.claude/agents/qa.md"
  "claude/skills/work-session|.claude/skills/work-session"
  "claude/skills/verify-changes|.claude/skills/verify-changes"
  "claude/skills/flutter-dev|.claude/skills/flutter-dev"
  "claude/skills/web-dev|.claude/skills/web-dev"
  "claude/skills/supabase-dev|.claude/skills/supabase-dev"
  "claude/skills/safe-refactor|.claude/skills/safe-refactor"
  "claude/skills/java-spring-dev|.claude/skills/java-spring-dev"
  "claude/skills/e2e-testing|.claude/skills/e2e-testing"
)

# Formerly managed items, as "<old source>|<destination>". Their sources no longer exist; install.sh and
# uninstall.sh remove a destination only when it is still an exact link to this checkout's
# old source, and leave anything else at that path untouched. A destination may be listed once per
# old source (for example a legacy source and its later dist/ source); plan_retired groups them.
RETIRED_ITEMS=(
  "claude/agents/senior-reviewer.md|.claude/agents/senior-reviewer.md"
  # Codex supervision, removed together with its opt-in profile. A directory link is removed
  # as a link only; whatever the old source directory still holds is never followed.
  "codex/skills/supervise-claude|.codex/skills/supervise-claude"
  "codex/profiles/ifdev-autonomous.config.toml|.codex/ifdev-autonomous.config.toml"
  # The reviewer family the review pairs replaced (decision record 0011, decisions 1 and 11): each Claude agent under
  # its pre-0004 source, when it had one (architecture-reviewer came later), and its dist/ source, and each Codex copy.
  "claude/agents/reviewer.md|.claude/agents/reviewer.md"
  "dist/claude/agents/reviewer.md|.claude/agents/reviewer.md"
  "claude/agents/security-reviewer.md|.claude/agents/security-reviewer.md"
  "dist/claude/agents/security-reviewer.md|.claude/agents/security-reviewer.md"
  "claude/agents/privacy-reviewer.md|.claude/agents/privacy-reviewer.md"
  "dist/claude/agents/privacy-reviewer.md|.claude/agents/privacy-reviewer.md"
  "claude/agents/db-reviewer.md|.claude/agents/db-reviewer.md"
  "dist/claude/agents/db-reviewer.md|.claude/agents/db-reviewer.md"
  "claude/agents/performance-reviewer.md|.claude/agents/performance-reviewer.md"
  "dist/claude/agents/performance-reviewer.md|.claude/agents/performance-reviewer.md"
  "claude/agents/api-reviewer.md|.claude/agents/api-reviewer.md"
  "dist/claude/agents/api-reviewer.md|.claude/agents/api-reviewer.md"
  "dist/claude/agents/architecture-reviewer.md|.claude/agents/architecture-reviewer.md"
  "dist/codex/agents/reviewer.toml|.codex/agents/reviewer.toml"
  "dist/codex/agents/security-reviewer.toml|.codex/agents/security-reviewer.toml"
  "dist/codex/agents/privacy-reviewer.toml|.codex/agents/privacy-reviewer.toml"
  "dist/codex/agents/db-reviewer.toml|.codex/agents/db-reviewer.toml"
  "dist/codex/agents/performance-reviewer.toml|.codex/agents/performance-reviewer.toml"
  "dist/codex/agents/api-reviewer.toml|.codex/agents/api-reviewer.toml"
  "dist/codex/agents/architecture-reviewer.toml|.codex/agents/architecture-reviewer.toml"
  # The toolkit's own notifications (issue #155): the notifier, the Claude hook under its pre-0004
  # and its targets/ source, and the Codex notify adapter under both sources. Their entries in
  # ~/.claude/settings.json are removed first (remove_claude_hooks), so the hook never goes before them.
  "scripts/agent-notify.sh|.claude/hooks/agent-notify.sh"
  "claude/hooks/agent-notify-hook.sh|.claude/hooks/agent-notify-hook.sh"
  "targets/claude/hooks/agent-notify-hook.sh|.claude/hooks/agent-notify-hook.sh"
  "codex/notify/agent-notify-codex.sh|.codex/notify/agent-notify-codex.sh"
  "targets/codex/notify/agent-notify-codex.sh|.codex/notify/agent-notify-codex.sh"
  "scripts/agent-notify.sh|.codex/notify/agent-notify.sh"
)
RETIRED_PLAN=()
RETIRED_REMOVED=0

# Install targets that --target accepts, in their canonical order. cursor is deferred (decision
# record 0004) and refused until its items exist.
AVAILABLE_TARGETS="claude codex"
REQUESTED_TARGETS=""
RECORDED_TARGETS=""
# What ~/.ifdev-ai-tools/targets holds; differs from RECORDED_TARGETS only on a legacy install.
STORED_TARGETS=""
# shellcheck disable=SC2034 # used by the scripts that source this library
SELECTED_TARGETS=""

STATE_DIR_REL=".ifdev-ai-tools"
# shellcheck disable=SC2034 # used by the scripts that source this library
BACKUPS_DIR_REL="$STATE_DIR_REL/backups"
# The installed targets, one name per line. Written only under the lock.
TARGETS_FILE_REL="$STATE_DIR_REL/targets"
# The checksum of every copy the installer wrote, as "<checksum> <destination>" lines. A copy is
# the toolkit's own only while its content still matches this record. Written only under the lock.
COPIES_FILE_REL="$STATE_DIR_REL/copies"
LOCK_DIR=""

log() { printf '%s\n' "$*"; }
error() { printf 'error: %s\n' "$*" >&2; }
die() {
  error "$*"
  exit 1
}

item_source() { printf '%s' "${1%%|*}"; }
item_destination() {
  local rest=${1#*|}
  printf '%s' "${rest%%|*}"
}
# Only for MANAGED_ITEMS, the one table with a third field.
item_targets() { printf '%s' "${1##*|}"; }

# True when the space-separated <list> contains <name>.
list_contains() {
  local name
  for name in $1; do
    [[ "$name" == "$2" ]] && return 0
  done
  return 1
}

# True when the managed <item> is owned by a target in the space-separated <targets>.
item_in_targets() {
  local name owners
  owners=$(item_targets "$1")
  for name in $2; do
    list_contains "${owners//,/ }" "$name" && return 0
  done
  return 1
}

# Prints the names of the space-separated <list> in canonical order, without duplicates.
canonical_targets() {
  local name result=""
  for name in $AVAILABLE_TARGETS; do
    list_contains "$1" "$name" && result="${result:+$result }$name"
  done
  printf '%s' "$result"
}

# Validates a --target value (exit 2 on an unsupported one) and adds it to REQUESTED_TARGETS.
add_requested_target() {
  local name=$1
  if [[ "$name" == "all" ]]; then
    REQUESTED_TARGETS=$AVAILABLE_TARGETS
    return 0
  fi
  if ! list_contains "$AVAILABLE_TARGETS" "$name"; then
    error "target '$name' is not supported yet; available targets: $AVAILABLE_TARGETS"
    exit 2
  fi
  REQUESTED_TARGETS=$(canonical_targets "$REQUESTED_TARGETS $name")
}

# Prints the old source of a moved <destination>, or nothing when it did not move.
moved_source() {
  local item
  [[ ${#MOVED_ITEMS[@]} -gt 0 ]] || return 0
  for item in "${MOVED_ITEMS[@]}"; do
    if [[ "$(item_destination "$item")" == "$1" ]]; then
      item_source "$item"
      return 0
    fi
  done
}

# True when <destination> is an exact link to the moved item's old source in this checkout.
is_moved_link() {
  local old
  old=$(moved_source "$1")
  [[ -n "$old" ]] && is_managed_link "$HOME/$1" "$REPO_ROOT/$old"
}

# Reads ~/.ifdev-ai-tools/targets into STORED_TARGETS (empty when the file is absent) and
# RECORDED_TARGETS: the stored targets or, with none stored, claude on a machine installed before
# targets were recorded (decision record 0004). Refuses an unsafe state directory or file and any
# name this checkout does not support.
read_recorded_targets() {
  local file="$HOME/$TARGETS_FILE_REL" problem name
  STORED_TARGETS=""
  problem=$(parent_problem "$STATE_DIR_REL")
  [[ -z "$problem" ]] || die "$problem"
  if [[ -e "$file" || -L "$file" ]]; then
    [[ -f "$file" && ! -L "$file" ]] || die "targets state is not a regular file: $file"
    while IFS= read -r name || [[ -n "$name" ]]; do
      # Tolerates hand edits: surrounding whitespace, CRLF line endings and blank lines.
      name=${name#"${name%%[![:space:]]*}"}
      name=${name%"${name##*[![:space:]]}"}
      [[ -n "$name" ]] || continue
      list_contains "$AVAILABLE_TARGETS" "$name" || die "unsupported target '$name' recorded in $file"
      STORED_TARGETS=$(canonical_targets "$STORED_TARGETS $name")
    done <"$file"
  fi
  file="$HOME/$COPIES_FILE_REL"
  if [[ -e "$file" || -L "$file" ]]; then
    [[ -f "$file" && ! -L "$file" ]] || die "copies state is not a regular file: $file"
  fi
  RECORDED_TARGETS=$STORED_TARGETS
  if [[ -z "$RECORDED_TARGETS" ]] && has_legacy_install; then
    RECORDED_TARGETS="claude"
  fi
}

# True when any destination owned only by claude is an exact link to this checkout, at its current
# or its old (moved) source: a machine installed before targets were recorded, which only had the
# claude items. Shared and codex items are left out, so they never make a machine look like claude.
has_legacy_install() {
  local item destination_rel
  for item in "${MANAGED_ITEMS[@]}"; do
    [[ "$(item_targets "$item")" == "claude" ]] || continue
    destination_rel=$(item_destination "$item")
    if is_managed_link "$HOME/$destination_rel" "$REPO_ROOT/$(item_source "$item")" || is_moved_link "$destination_rel"; then
      return 0
    fi
  done
  return 1
}

# Writes the space-separated <targets> atomically (temporary file, then rename); an empty list
# removes the file. Call only while holding the lock, after read_recorded_targets.
write_recorded_targets() {
  local file="$HOME/$TARGETS_FILE_REL" tmp name
  if [[ -z "$1" ]]; then
    rm -f -- "$file"
    return 0
  fi
  tmp=$(mktemp "$HOME/$STATE_DIR_REL/targets.XXXXXX")
  for name in $1; do
    printf '%s\n' "$name"
  done >"$tmp"
  mv -f -- "$tmp" "$file"
}

# True when the managed <destination> is installed as a regular-file copy instead of a symlink:
# Codex opens custom agent role files without following symlinks, so a linked role fails to load
# ("Symbolic link loop") even though Codex lists it.
is_copied_destination() { [[ "$1" == .codex/agents/*.toml ]]; }

# The SHA-256 tool chosen by require_checksum_command (shasum or sha256sum); empty until a tool
# passed its self-test, which makes every checksum fail, so nothing is ever taken for the toolkit's.
CHECKSUM_TOOL=""
# A well-formed record or digest: anything else (an empty or truncated output, a hand edit) is
# never accepted as proof that a copy is the toolkit's.
CHECKSUM_PATTERN='^sha256:[0123456789abcdef]{64}$'
# SHA-256 of the three bytes "abc" (FIPS 180-2 test vector), for the self-test.
CHECKSUM_SELF_TEST="ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad"

# Hashes stdin with CHECKSUM_TOOL; fails when no tool was chosen.
checksum_stdin() {
  case "$CHECKSUM_TOOL" in
    shasum) shasum -a 256 ;;
    sha256sum) sha256sum ;;
    *) return 1 ;;
  esac
}

# Chooses the first of shasum (macOS) and sha256sum (Linux) that hashes a known input correctly.
# Only the codex target needs it, so a claude-only machine needs no checksum tool. A tool that is
# present but broken refuses like a missing one, before anything is changed.
require_checksum_command() {
  local tool out found=0
  list_contains "$SELECTED_TARGETS" codex || return 0
  for tool in shasum sha256sum; do
    command -v "$tool" >/dev/null 2>&1 || continue
    found=1
    CHECKSUM_TOOL=$tool
    if out=$(printf 'abc' | checksum_stdin 2>/dev/null) && [[ "${out%% *}" == "$CHECKSUM_SELF_TEST" ]]; then
      return 0
    fi
  done
  CHECKSUM_TOOL=""
  [[ "$found" -eq 1 ]] ||
    die "required command not found: shasum or sha256sum (needed for the Codex agent copies)"
  die "shasum and sha256sum failed their SHA-256 self-test (needed for the Codex agent copies)"
}

# Prints "sha256:<digest>" for <file>. Fails closed, printing nothing, unless the tool succeeded and
# printed a well-formed digest. Callers must test the status: "$(...)" does not inherit set -e.
file_checksum() {
  local out sum
  out=$(checksum_stdin 2>/dev/null <"$1") || return 1
  sum="sha256:${out%% *}"
  [[ "$sum" =~ $CHECKSUM_PATTERN ]] || return 1
  printf '%s' "$sum"
}

# Prints the well-formed checksum recorded for the copy at <destination>, or nothing. Tolerates CRLF
# line endings; a malformed record is ignored, so it never proves ownership.
recorded_checksum() {
  local file="$HOME/$COPIES_FILE_REL" sum rel
  [[ -f "$file" && ! -L "$file" ]] || return 0
  while read -r sum rel || [[ -n "$sum" ]]; do
    rel=${rel%$'\r'}
    if [[ "$rel" == "$1" && "$sum" =~ $CHECKSUM_PATTERN ]]; then
      printf '%s' "$sum"
      return 0
    fi
  done <"$file"
}

# True when <destination> is a regular file that still matches the checksum recorded when the
# installer copied it there. A failed checksum means "not the toolkit's".
is_own_copy() {
  local destination="$HOME/$1" recorded actual
  recorded=$(recorded_checksum "$1")
  [[ -n "$recorded" && -f "$destination" && ! -L "$destination" ]] || return 1
  actual=$(file_checksum "$destination") || return 1
  [[ "$actual" == "$recorded" ]]
}

# True when the copies record holds a line that write_copy_record drops: one recorded_checksum
# ignores (malformed, CRLF or for a path that is not a copied destination) or one whose destination
# is now a symlink, which is no longer a copy.
copy_records_need_pruning() {
  local file="$HOME/$COPIES_FILE_REL" line sum rel
  [[ -f "$file" && ! -L "$file" ]] || return 1
  while IFS= read -r line || [[ -n "$line" ]]; do
    sum=${line%% *}
    rel=${line#* }
    if ! [[ "$line" == *" "* && "$sum" =~ $CHECKSUM_PATTERN ]] || ! is_copied_destination "$rel" ||
      [[ -L "$HOME/$rel" ]]; then
      return 0
    fi
  done <"$file"
  return 1
}

# Prints the well-formed records of copied destinations other than <destination>, except those
# whose destination is now a symlink.
print_other_copy_records() {
  local file="$HOME/$COPIES_FILE_REL" sum rel
  [[ -f "$file" ]] || return 0
  while read -r sum rel || [[ -n "$sum" ]]; do
    rel=${rel%$'\r'}
    if [[ "$rel" != "$1" && "$sum" =~ $CHECKSUM_PATTERN && ! -L "$HOME/$rel" ]] && is_copied_destination "$rel"; then
      printf '%s %s\n' "$sum" "$rel"
    fi
  done <"$file"
}

# Records <checksum> for the copy at <destination>, or forgets it when <checksum> is empty, and
# drops every malformed line. Rewrites the record atomically (temporary file, then rename) and
# removes it once empty; a failed write removes its temporary file and stops. Call only while
# holding the lock, after read_recorded_targets.
write_copy_record() {
  local file="$HOME/$COPIES_FILE_REL" tmp
  tmp=$(mktemp "$HOME/$STATE_DIR_REL/copies.XXXXXX") || die "could not create a temporary file next to $file"
  if ! { print_other_copy_records "$1" >"$tmp" && { [[ -z "$2" ]] || printf '%s %s\n' "$2" "$1" >>"$tmp"; }; }; then
    rm -f -- "$tmp"
    die "could not write $file; stopping"
  fi
  if [[ ! -s "$tmp" ]]; then
    rm -f -- "$tmp" "$file"
  elif ! mv -f -- "$tmp" "$file"; then
    rm -f -- "$tmp"
    die "could not update $file; stopping"
  fi
}

require_commands() {
  local cmd
  for cmd in "$@"; do
    command -v "$cmd" >/dev/null 2>&1 || die "required command not found: $cmd"
  done
}

# HOME itself may be a symlink (some systems relocate /home); only paths below it are checked.
require_home() {
  [[ -n "${HOME:-}" ]] || die "HOME is not set"
  [[ "$HOME" == /* ]] || die "HOME must be an absolute path: $HOME"
  [[ "$HOME" != "/" ]] || die "refusing to use / as HOME"
  [[ -d "$HOME" ]] || die "HOME is not a directory: $HOME"
}

# Prints a problem when a directory between <base> (default $HOME) and <relative dir> is a
# symlink or not a directory. Following such a parent could write into, or unlink from, a tree
# outside <base>.
parent_problem() {
  local rel_dir=$1 path=${2:-$HOME} part
  local -a parts
  [[ "$rel_dir" == "." || -z "$rel_dir" ]] && return 0
  IFS=/ read -r -a parts <<<"$rel_dir"
  for part in "${parts[@]}"; do
    path="$path/$part"
    if [[ -L "$path" ]]; then
      printf 'refusing symlinked parent directory: %s\n' "$path"
      return 0
    fi
    if [[ -e "$path" && ! -d "$path" ]]; then
      printf 'parent path is not a directory: %s\n' "$path"
      return 0
    fi
  done
}

# True when <destination> is a symlink whose literal target is exactly <target>.
is_managed_link() {
  local destination=$1 target=$2
  [[ -L "$destination" && "$(readlink -- "$destination")" == "$target" ]]
}

# Classifies every retired item into RETIRED_PLAN (remove, foreign, absent, and for a recorded
# copy remove-copy, kept-copy or forget-copy) without touching the filesystem. A recorded copy is
# left alone (absent) when no checksum tool was chosen, that is when codex is not selected, so its
# record survives until a codex run can check it. Entries that share a destination are then grouped
# (group_retired_plan). Returns non-zero after reporting every unsafe parent. Requires REPO_ROOT.
plan_retired() {
  local item destination_rel destination problem failed=0
  RETIRED_PLAN=()
  # No empty-array expansion (Bash 3.2 with set -u): the list may become empty later.
  [[ ${#RETIRED_ITEMS[@]} -gt 0 ]] || return 0
  for item in "${RETIRED_ITEMS[@]}"; do
    destination_rel=$(item_destination "$item")
    destination="$HOME/$destination_rel"
    problem=$(parent_problem "$(dirname -- "$destination_rel")")
    if [[ -n "$problem" ]]; then
      error "$problem"
      failed=1
      RETIRED_PLAN+=("error")
    elif is_managed_link "$destination" "$REPO_ROOT/$(item_source "$item")"; then
      RETIRED_PLAN+=("remove")
    elif is_copied_destination "$destination_rel" && [[ -n "$(recorded_checksum "$destination_rel")" ]]; then
      if [[ -z "$CHECKSUM_TOOL" ]]; then
        RETIRED_PLAN+=("absent")
      elif is_own_copy "$destination_rel"; then
        RETIRED_PLAN+=("remove-copy")
      elif [[ -e "$destination" || -L "$destination" ]]; then
        RETIRED_PLAN+=("kept-copy")
      else
        RETIRED_PLAN+=("forget-copy")
      fi
    elif [[ -e "$destination" || -L "$destination" ]]; then
      RETIRED_PLAN+=("foreign")
    else
      RETIRED_PLAN+=("absent")
    fi
  done
  group_retired_plan
  return "$failed"
}

# Precedence of a RETIRED_PLAN action within its destination, highest first; 0 for an action that
# changes and prints nothing (absent) or is reported for every entry (error).
retired_action_rank() {
  case "$1" in
    remove) printf 1 ;;
    remove-copy) printf 2 ;;
    kept-copy) printf 3 ;;
    forget-copy) printf 4 ;;
    foreign) printf 5 ;;
    *) printf 0 ;;
  esac
}

# Keeps one acting entry per destination, the one with the lowest rank (the first listed on a tie),
# and turns the other ranked entries of that destination into "silent". So a link removed through
# one old source is not also reported as kept through another, a copy is settled once, and a path
# that no entry owns is reported once. It only demotes: nothing becomes removable that its own
# entry did not classify so, and an entry is silent only while another entry of its destination
# removes, settles or reports that path. Bash 3.2: no associative arrays, and RETIRED_ITEMS is not
# empty when plan_retired calls it.
group_retired_plan() {
  local -a destinations ranks
  local item i j count rank
  for item in "${RETIRED_ITEMS[@]}"; do
    destinations+=("$(item_destination "$item")")
  done
  count=${#destinations[@]}
  for ((i = 0; i < count; i++)); do
    ranks+=("$(retired_action_rank "${RETIRED_PLAN[$i]}")")
  done
  for ((i = 0; i < count; i++)); do
    rank=${ranks[$i]}
    [[ "$rank" -gt 0 ]] || continue
    for ((j = 0; j < count; j++)); do
      [[ "$j" -ne "$i" && "${destinations[$j]}" == "${destinations[$i]}" && "${ranks[$j]}" -gt 0 ]] || continue
      if [[ "${ranks[$j]}" -lt "$rank" ]] || [[ "${ranks[$j]}" -eq "$rank" && "$j" -lt "$i" ]]; then
        RETIRED_PLAN[i]="silent"
        break
      fi
    done
  done
}

# True when applying RETIRED_PLAN changes something: a removal or a copy record to drop.
retired_has_removals() {
  local action
  [[ ${#RETIRED_PLAN[@]} -gt 0 ]] || return 1
  for action in "${RETIRED_PLAN[@]}"; do
    case "$action" in
      remove | remove-copy | kept-copy | forget-copy) return 0 ;;
    esac
  done
  return 1
}

# Applies RETIRED_PLAN (or only reports it when <dry run> is 1), counting removals in
# RETIRED_REMOVED. Absent paths are silent so an up-to-date machine sees no extra output.
apply_retired() {
  local dry_run=$1 item destination_rel destination i=0
  RETIRED_REMOVED=0
  [[ ${#RETIRED_ITEMS[@]} -gt 0 ]] || return 0
  for item in "${RETIRED_ITEMS[@]}"; do
    destination_rel=$(item_destination "$item")
    destination="$HOME/$destination_rel"
    case "${RETIRED_PLAN[$i]}" in
      remove)
        if [[ "$dry_run" -eq 1 ]]; then
          log "would remove retired link: ~/$destination_rel"
        else
          # shellcheck disable=SC2088 # "~/" is display text for the user, not a path to expand
          is_managed_link "$destination" "$REPO_ROOT/$(item_source "$item")" ||
            die "~/$destination_rel changed while removing retired links; stopping"
          rm -- "$destination"
          RETIRED_REMOVED=$((RETIRED_REMOVED + 1))
          log "removed retired link: ~/$destination_rel"
        fi
        ;;
      remove-copy)
        if [[ "$dry_run" -eq 1 ]]; then
          log "would remove retired copy: ~/$destination_rel"
        else
          # shellcheck disable=SC2088 # "~/" is display text for the user, not a path to expand
          is_own_copy "$destination_rel" || die "~/$destination_rel changed while removing retired copies; stopping"
          rm -- "$destination"
          write_copy_record "$destination_rel" ""
          RETIRED_REMOVED=$((RETIRED_REMOVED + 1))
          log "removed retired copy: ~/$destination_rel"
        fi
        ;;
      kept-copy)
        # No longer the toolkit's once kept: its record is dropped.
        [[ "$dry_run" -eq 1 ]] || write_copy_record "$destination_rel" ""
        log "kept retired copy (modified since it was installed): ~/$destination_rel"
        ;;
      forget-copy) [[ "$dry_run" -eq 1 ]] || write_copy_record "$destination_rel" "" ;;
      foreign) log "kept retired path (not a link to this repository): ~/$destination_rel" ;;
      # Another entry of the same destination removes, settles or reports this path.
      silent) ;;
    esac
    i=$((i + 1))
  done
}

# Removes (or, with <dry run> 1, only reports) the notification hook entries that earlier versions
# merged into ~/.claude/settings.json (issue #155), with a backup of the file. Prints one line per
# entry and nothing when there is none; never creates the file. On an unsafe or malformed file it
# prints the reason on stderr and fails before changing anything.
remove_claude_hooks() {
  # No empty-array expansion (kept Bash 3.2 compatible): branch instead of building argv.
  if [[ "$1" -eq 1 ]]; then
    python3 "$SCRIPT_DIR/lib/claude_hooks.py" uninstall --home "$HOME" --dry-run
  else
    python3 "$SCRIPT_DIR/lib/claude_hooks.py" uninstall --home "$HOME"
  fi
}

# True when this run removes those hook entries: claude is selected or recorded, or RETIRED_PLAN
# removes a link below ~/.claude/hooks. So no run removes the hook script while
# ~/.claude/settings.json still runs it. Call after plan_retired.
claude_hooks_in_scope() {
  local item i=0
  list_contains "$SELECTED_TARGETS $RECORDED_TARGETS" claude && return 0
  [[ ${#RETIRED_PLAN[@]} -gt 0 ]] || return 1
  for item in "${RETIRED_ITEMS[@]}"; do
    if [[ "${RETIRED_PLAN[$i]}" == "remove" && "$(item_destination "$item")" == .claude/hooks/* ]]; then
      return 0
    fi
    i=$((i + 1))
  done
  return 1
}

release_lock() {
  if [[ -n "$LOCK_DIR" ]]; then
    rmdir -- "$LOCK_DIR" 2>/dev/null || true
    LOCK_DIR=""
  fi
  return 0
}

# mkdir is atomic and portable (flock is absent on macOS). A crashed run leaves the lock
# behind; the message explains the manual, verified recovery instead of guessing staleness.
acquire_lock() {
  local state_dir="$HOME/$STATE_DIR_REL" problem
  problem=$(parent_problem "$STATE_DIR_REL")
  [[ -z "$problem" ]] || die "$problem"
  mkdir -p -- "$state_dir"
  if ! mkdir -- "$state_dir/lock" 2>/dev/null; then
    die "another install/uninstall run holds $state_dir/lock; if none is active, remove that empty directory and retry"
  fi
  LOCK_DIR="$state_dir/lock"
  trap release_lock EXIT
  trap 'exit 130' INT
  trap 'exit 143' TERM
}
