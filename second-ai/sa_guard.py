"""The before/after comparison of the repository (decision record 0008, decision 8, as amended). Git state, Git
configuration and hooks, and the tracked and new non-ignored files are compared; a difference discards the result,
and nothing is reverted. Files are compared by their metadata (type and mode, size, modification and change times,
inode) and never opened, so the comparison stays fast in a large repository: a file that is only touched counts as
changed. Ignored entries are compared the same way and only counted, except a Git rule file among them."""

from __future__ import annotations

import hashlib
import os
from typing import NamedTuple

import sa_git

MAX_IGNORED = 200000
# Below the common Git directory: files that can make Git run code, or that change what it does.
GIT_FILES = ("config", "config.worktree", "logs/refs/stash")
GIT_DIRECTORIES = ("hooks", "info")
# Below .git/modules, in each submodule's Git directory.
MODULE_FILES = ("config", "config.worktree")
MODULE_SKIPPED = ("objects", "refs", "logs", "lfs")
# A new or changed one among the ignored entries can hide new files from the comparison.
RULE_FILES = (".gitignore", ".gitattributes")


class Fingerprint(NamedTuple):
    # Everything whose change discards the result, by name.
    state: dict[str, object]
    # Path -> hash of the metadata of every ignored entry that was listed; an ignored directory is one entry.
    ignored: dict[str, int]
    # True when the listing of ignored entries stopped at MAX_IGNORED.
    ignored_partial: bool


class Comparison(NamedTuple):
    changed: bool
    ignored_changes: int
    ignored_check: str


def fingerprint(toplevel: str) -> Fingerprint:
    """The state of the working tree <toplevel> and of its Git directories. Raises sa_git.GitError or OSError."""
    git_dir = _directory(toplevel, "--git-dir")
    common = _directory(toplevel, "--git-common-dir")
    state: dict[str, object] = {
        "head": _output(toplevel, "symbolic-ref", "--quiet", "HEAD") + _output(toplevel, "rev-parse", "--verify", "--quiet", "HEAD"),
        "refs": _output(toplevel, "for-each-ref", "--format=%(objectname) %(refname)"),
        "index": _output(toplevel, "ls-files", "--stage", "-z"),
        "worktree config": _metadata(os.path.join(git_dir, "config.worktree")),
        "modules": _modules(os.path.join(common, "modules")),
        "worktrees": _worktrees(os.path.join(common, "worktrees")),
    }

    for name in GIT_FILES:
        state[name] = _metadata(os.path.join(common, name))

    for name in GIT_DIRECTORIES:
        state[name] = _tree(os.path.join(common, name))

    files = sa_git.run(toplevel, "ls-files", "-z", "--cached", "--others", "--exclude-standard")

    if files.returncode != 0:
        raise sa_git.GitError("git failed")

    for path in sorted(set(sa_git.entries(files.stdout))):
        state[f"file {path}"] = _metadata(os.path.join(toplevel, path))

    # --directory: an ignored directory, such as a dependency or build directory, is one entry and is not walked.
    # Not --no-empty-directory, which also hides the files of a directory that holds only ignored files.
    ignored = sa_git.run(toplevel, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", "--directory",
                         max_entries=MAX_IGNORED)

    if ignored.returncode != 0 and not ignored.truncated:
        raise sa_git.GitError("git failed")

    paths = _leaves(sa_git.entries(ignored.stdout)[:MAX_IGNORED])

    return Fingerprint(state, {path: hash(_metadata(os.path.join(toplevel, path.rstrip("/")))) for path in paths},
                       ignored.truncated)


def compare(before: Fingerprint, after: Fingerprint) -> Comparison:
    partial = before.ignored_partial or after.ignored_partial
    # A listing cut at its bound may hold other paths each time: then only the paths in both are compared.
    paths = before.ignored.keys() & after.ignored.keys() if partial else before.ignored.keys() | after.ignored.keys()
    changed = [path for path in paths if before.ignored.get(path) != after.ignored.get(path)]
    rules = any(os.path.basename(path.rstrip("/")) in RULE_FILES for path in changed)

    return Comparison(before.state != after.state or rules, len(changed), "partial" if partial else "complete")


def _leaves(paths: list[str]) -> list[str]:
    """<paths> without the directories that Git walked and listed together with the ignored files below them."""
    parents = {path[:index + 1] for path in paths for index, character in enumerate(path[:-1]) if character == "/"}

    return [path for path in paths if path not in parents]


def _directory(toplevel: str, option: str) -> str:
    path = sa_git.text(toplevel, "rev-parse", option)

    if path is None:
        raise sa_git.GitError("git failed")

    return os.path.realpath(os.path.join(toplevel, path))


def _output(toplevel: str, *arguments: str) -> str:
    output = sa_git.run(toplevel, *arguments)

    return f"{output.returncode}:{hashlib.sha256(output.stdout).hexdigest()};"


def _metadata(path: str) -> tuple[int, int, int, int, int] | None:
    """Type and mode, size, modification and change times in nanoseconds, and inode, or None when the path does not
    exist; never follows a link. A write always changes the change time, even when the modification time is put back."""
    try:
        status = os.lstat(path)
    except FileNotFoundError:
        return None

    return (status.st_mode, status.st_size, status.st_mtime_ns, status.st_ctime_ns, status.st_ino)


def _tree(directory: str) -> dict[str, tuple[int, ...] | None]:
    """The metadata of every entry below <directory>, without following links."""
    found = {}

    for root, subdirectories, names in os.walk(directory):
        for name in subdirectories + names:
            path = os.path.join(root, name)
            found[os.path.relpath(path, directory)] = _metadata(path)

    return found


def _modules(directory: str) -> dict[str, tuple[int, ...] | None]:
    """The configuration and hooks of the submodules' Git directories (a submodule's name may hold slashes, so every
    directory is looked at, except the object, ref and log stores)."""
    found = {}

    for root, subdirectories, names in os.walk(directory):
        if os.path.basename(root) == "hooks":
            found.update({os.path.join(root, path): metadata for path, metadata in _tree(root).items()})
            subdirectories.clear()

            continue

        subdirectories[:] = [name for name in subdirectories if name not in MODULE_SKIPPED]
        found.update({os.path.join(root, name): _metadata(os.path.join(root, name))
                      for name in names + subdirectories if name in MODULE_FILES or name == "hooks"})

    return found


def _worktrees(directory: str) -> dict[str, tuple[int, ...] | None]:
    """The configuration of each linked worktree."""
    try:
        names = sorted(os.listdir(directory))
    except FileNotFoundError:
        return {}

    return {name: _metadata(os.path.join(directory, name, "config.worktree")) for name in names}
