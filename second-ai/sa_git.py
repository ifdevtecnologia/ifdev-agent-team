"""Runs Git for the second validation (decision record 0008): read-only calls only, without optional locks, the
file system monitor or hooks, with a minimal environment and a time limit, so that reading the repository never
writes in it, runs its code or hands it the session's credentials."""

from __future__ import annotations

import os
import shutil
import stat
import subprocess
import threading
from typing import Any, NamedTuple

# Every call: no optional lock (the index is never refreshed), no fsmonitor process, no hook, no untracked cache.
OPTIONS = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "core.untrackedCache=false")
CHUNK = 64 * 1024
# Generous, for one call in a large repository; it only stops a Git that hangs.
SECONDS = 300
# Where the user's own Git configuration and global ignore rules are, passed only when they point outside the
# repository; GIT_CONFIG_NOSYSTEM is a switch, not a place.
USER_CONFIG = ("XDG_CONFIG_HOME", "GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM")
# Set but empty, these two tell Git to read no file (an empty XDG_CONFIG_HOME counts as unset), so they are passed on.
NO_FILE = ("GIT_CONFIG_GLOBAL", "GIT_CONFIG_SYSTEM")
# A `.git` file and a `commondir` hold one path.
MAX_POINTER = 4096
# The Git executable, the PATH it gets and the repositories they are outside of, chosen by select().
_selected: dict[str, Any] = {"executable": None, "path": None, "repositories": ()}


class GitError(Exception):
    """A call failed or took too long. Its message never holds a value of the repository."""


class GitMissing(GitError):
    """No Git executable outside the repository."""


class Output(NamedTuple):
    returncode: int
    stdout: bytes
    # True when the reading stopped at its bound.
    truncated: bool


def within(path: str, parent: str) -> bool:
    return path == parent or path.startswith(parent.rstrip("/") + "/")


def absolute_path_entries() -> list[str]:
    """The absolute entries of PATH: the directory the command runs in never counts."""
    return [entry for entry in os.environ.get("PATH", "").split(os.pathsep) if entry.startswith("/")]


def path_entries(repositories: tuple[str, ...]) -> list[str]:
    """The absolute entries of PATH that are not inside any of <repositories>, followed through links."""
    return [entry for entry in absolute_path_entries()
            if not any(within(os.path.realpath(entry), repository) for repository in repositories)]


def find(name: str, repositories: tuple[str, ...]) -> str | None:
    """The executable <name> from path_entries(), skipping a target inside any of <repositories>."""
    for entry in path_entries(repositories):
        found = shutil.which(name, path=entry)

        if found and not any(within(os.path.realpath(found), repository) for repository in repositories):
            return found

    return None


def select(repositories: tuple[str, ...], around: tuple[str, ...] = ()) -> None:
    """Chooses, once for the calls that follow, the Git executable and its PATH outside <repositories> and the working
    trees <around> them; the user's configuration is passed to Git when it is outside <repositories>. Raises
    GitMissing."""
    excluded = (*repositories, *around)
    executable = find("git", excluded)

    if executable is None:
        raise GitMissing("git is not installed")

    _selected.update(executable=executable, path=os.pathsep.join(path_entries(excluded)), repositories=repositories)


def enclosing(directory: str) -> tuple[tuple[str, ...], tuple[str, ...]]:
    """(own, outer), found without Git so that a Git planted in them is excluded before the first call. <own> is the
    nearest directory from <directory> up that has a `.git` (the working tree Git would read) and, for a linked
    worktree, its main working tree. <outer> holds, while each tree is a submodule (its `.git` file names a Git
    directory under the `modules/` of a working tree further up), that superproject and its main working tree. An
    unrelated working tree around it, such as a dotfiles repository at the home directory, is in neither."""
    own: tuple[str, ...] = ()
    outer: list[str] = []
    pointer = None
    current = directory

    while True:
        dot_git = os.path.join(current, ".git")

        if os.path.lexists(dot_git):
            if not own:
                own, pointer = (current, *_main_worktree(dot_git)), _pointer(dot_git)
            elif _superproject_of(pointer, dot_git):
                outer += [current, *_main_worktree(dot_git)]
                pointer = _pointer(dot_git)

        parent = os.path.dirname(current)

        if (own and pointer is None) or parent == current:
            return own, tuple(outer)

        current = parent


def _superproject_of(pointer: str, dot_git: str) -> bool:
    """Whether the Git directory <pointer> lies under the `modules/` of the tree whose `.git` entry is <dot_git>: of
    its own Git directory (a submodule checked out in a linked worktree) or of its common one."""
    own = _pointer(dot_git) or os.path.realpath(dot_git)

    return any(within(pointer, os.path.join(place, "modules")) for place in (own, _common_directory(dot_git)))


def _main_worktree(dot_git: str) -> tuple[str, ...]:
    """The main working tree (the parent of the common Git directory) of the worktree whose `.git` file is
    <dot_git>; nothing for a `.git` directory, a file that does not name a common directory or a common directory not
    named `.git` (a submodule's, under its superproject's `.git/modules`)."""
    pointer = _pointer(dot_git)

    if pointer is None or not _first_line(os.path.join(pointer, "commondir")):
        return ()

    common = _common_directory(dot_git)

    return (os.path.dirname(common),) if os.path.basename(common) == ".git" else ()


def _pointer(dot_git: str) -> str | None:
    """The realpath of the Git directory that the `.git` file <dot_git> names, or None for anything else."""
    line = _first_line(dot_git)

    if line is None or not line.startswith("gitdir: "):
        return None

    return os.path.realpath(os.path.join(os.path.dirname(dot_git), line[len("gitdir: "):]))


def _common_directory(dot_git: str) -> str:
    """The realpath of the common Git directory of the `.git` entry <dot_git>: the one its `commondir` names, or the
    Git directory itself."""
    git_directory = _pointer(dot_git) or os.path.realpath(dot_git)
    common = _first_line(os.path.join(git_directory, "commondir"))

    return os.path.realpath(os.path.join(git_directory, common)) if common else git_directory


def _first_line(path: str) -> str | None:
    """The first line of the regular file <path>, read up to MAX_POINTER bytes, or None; also None when it holds a NUL
    byte, which no path can."""
    try:
        # O_NONBLOCK: opening a FIFO must not wait for a writer.
        handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return None

    try:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return None

        line = os.fsdecode(os.read(handle, MAX_POINTER)).split("\n", 1)[0].rstrip("\r")
    except OSError:
        return None
    finally:
        os.close(handle)

    return None if "\0" in line else line


def environment() -> dict[str, str]:
    """Only what Git needs: a filter or helper it could start never gets the session's tokens, and no GIT_ variable
    of the session points it at another repository or index; only the ones that say where the user's own
    configuration is are kept."""
    env = {"PATH": _selected["path"] or "", "LC_ALL": "C", "GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0"}

    # The user's own Git configuration (safe.directory, the global excludes file) is read from HOME.
    if os.environ.get("HOME"):
        env["HOME"] = os.environ["HOME"]

    if os.environ.get("GIT_CONFIG_NOSYSTEM"):
        env["GIT_CONFIG_NOSYSTEM"] = os.environ["GIT_CONFIG_NOSYSTEM"]

    # Without them, a file the user ignores only in $XDG_CONFIG_HOME/git/ignore would be sent whole.
    for name in USER_CONFIG:
        if _outside(os.environ.get(name, ""), _selected["repositories"]) or (name in NO_FILE and os.environ.get(name) == ""):
            env[name] = os.environ[name]

    return env


def user_config_inside(repositories: tuple[str, ...]) -> bool:
    """Whether one of USER_CONFIG is set but points inside any of <repositories>: Git would then run without it, and a
    file ignored only by it would be sent. A relative path counts, because Git reads it from the repository."""
    return any(os.environ.get(name) and not _outside(os.environ[name], repositories) for name in USER_CONFIG)


def _outside(path: str, repositories: tuple[str, ...]) -> bool:
    """Whether <path> is absolute and neither it nor its target through links is inside any of <repositories>."""
    if not path.startswith("/"):
        return False

    return not any(within(place, repository) for place in (os.path.normpath(path), os.path.realpath(path))
                   for repository in repositories)


def run(directory: str, *arguments: str, max_bytes: int | None = None, max_entries: int | None = None) -> Output:
    """Runs `git -C <directory> <arguments>`. The output stops at <max_bytes> bytes or <max_entries> NUL-ended entries,
    and the process is then stopped. Raises GitError when Git cannot be started or takes longer than SECONDS."""
    if _selected["executable"] is None:
        select(())

    try:
        process = subprocess.Popen(
            [_selected["executable"], "-C", directory, *OPTIONS, *arguments], stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env=environment(),
        )
    except OSError:
        raise GitError("git cannot be started") from None

    expired = threading.Event()
    timer = threading.Timer(SECONDS, lambda: (expired.set(), process.kill()))
    timer.start()

    try:
        chunks, truncated = _read(process, max_bytes, max_entries)
        returncode = process.wait()
    finally:
        timer.cancel()

        # Also when this command is interrupted: Git never outlives it.
        if process.returncode is None:
            process.kill()
            process.wait()

        process.stdout.close()

    if expired.is_set():
        raise GitError("git took too long")

    return Output(returncode, b"".join(chunks), truncated)


def _read(process: subprocess.Popen, max_bytes: int | None, max_entries: int | None) -> tuple[list[bytes], bool]:
    chunks: list[bytes] = []
    size = entries = 0

    while True:
        chunk = process.stdout.read1(CHUNK)

        if not chunk:
            return chunks, False

        chunks.append(chunk)
        size += len(chunk)
        entries += chunk.count(b"\0")

        if (max_bytes is not None and size > max_bytes) or (max_entries is not None and entries > max_entries):
            process.kill()

            return chunks, True


def text(directory: str, *arguments: str) -> str | None:
    """The first line of a call's output, or None when it fails."""
    output = run(directory, *arguments)

    if output.returncode != 0:
        return None

    return os.fsdecode(output.stdout).split("\n", 1)[0]


def entries(data: bytes) -> list[str]:
    """The paths of a NUL-separated output."""
    return [os.fsdecode(item) for item in data.split(b"\0") if item]
