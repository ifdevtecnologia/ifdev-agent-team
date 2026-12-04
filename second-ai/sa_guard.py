"""The before/after comparison of the repository (decision record 0008, decision 8). Git state, Git configuration
and hooks, and the content of tracked and new non-ignored files are compared; a difference discards the result,
and nothing is reverted. Ignored files are compared by metadata only, never opened, and only counted."""

from __future__ import annotations

import hashlib
import os
import stat
from typing import NamedTuple

import sa_git
from sa_change import content_digest

MAX_IGNORED = 200000
# Below the common Git directory: files that can make Git run code, or that change what it does.
GIT_FILES = ("config", "config.worktree", "logs/refs/stash")
GIT_DIRECTORIES = ("hooks", "info")


class Fingerprint(NamedTuple):
    # Everything whose change discards the result, by name.
    state: dict[str, str]
    # Path -> (type, mode, size, mtime, ctime, inode) of every ignored entry that was listed.
    ignored: dict[str, tuple]
    # True when the listing of ignored entries stopped at MAX_IGNORED.
    ignored_partial: bool


class Comparison(NamedTuple):
    changed: bool
    ignored_changes: int
    ignored_check: str


def fingerprint(toplevel: str) -> Fingerprint:
    """The state of the working tree <toplevel> and of its Git directories. Raises sa_git.GitError."""
    git_dir = _directory(toplevel, "--git-dir")
    common = _directory(toplevel, "--git-common-dir")
    state = {
        "head": _output(toplevel, "symbolic-ref", "--quiet", "HEAD") + _output(toplevel, "rev-parse", "--verify", "--quiet", "HEAD"),
        "refs": _output(toplevel, "for-each-ref", "--format=%(objectname) %(refname)"),
        "index": _output(toplevel, "ls-files", "--stage", "-z"),
        "worktree config": content_digest(os.path.join(git_dir, "config.worktree")),
    }

    for name in GIT_FILES:
        state[name] = content_digest(os.path.join(common, name))

    for name in GIT_DIRECTORIES:
        state[name] = _tree_digest(os.path.join(common, name))

    files = sa_git.run(toplevel, "ls-files", "-z", "--cached", "--others", "--exclude-standard")

    if files.returncode != 0:
        raise sa_git.GitError("git failed")

    for path in sorted(set(sa_git.entries(files.stdout))):
        state[f"file {path}"] = _mode(os.path.join(toplevel, path)) + content_digest(os.path.join(toplevel, path))

    ignored = sa_git.run(toplevel, "ls-files", "-z", "--others", "--ignored", "--exclude-standard", max_entries=MAX_IGNORED)
    paths = sa_git.entries(ignored.stdout)[:MAX_IGNORED]

    return Fingerprint(state, {path: _metadata(os.path.join(toplevel, path)) for path in paths}, ignored.truncated)


def compare(before: Fingerprint, after: Fingerprint) -> Comparison:
    partial = before.ignored_partial or after.ignored_partial
    # A listing cut at its bound may hold other paths each time: then only the paths in both are compared.
    paths = before.ignored.keys() & after.ignored.keys() if partial else before.ignored.keys() | after.ignored.keys()
    ignored_changes = sum(1 for path in paths if before.ignored.get(path) != after.ignored.get(path))

    return Comparison(before.state != after.state, ignored_changes, "partial" if partial else "complete")


def _directory(toplevel: str, option: str) -> str:
    path = sa_git.text(toplevel, "rev-parse", option)

    if path is None:
        raise sa_git.GitError("git failed")

    return os.path.realpath(os.path.join(toplevel, path))


def _output(toplevel: str, *arguments: str) -> str:
    output = sa_git.run(toplevel, *arguments)

    return f"{output.returncode}:{hashlib.sha256(output.stdout).hexdigest()};"


def _mode(path: str) -> str:
    try:
        return f"{os.lstat(path).st_mode:o}:"
    except FileNotFoundError:
        return ""


def _tree_digest(directory: str) -> str:
    digest = hashlib.sha256()

    for root, subdirectories, names in os.walk(directory):
        subdirectories.sort()

        for name in sorted(names + [entry for entry in subdirectories if os.path.islink(os.path.join(root, entry))]):
            path = os.path.join(root, name)
            digest.update(os.fsencode(os.path.relpath(path, directory)) + b"\0" + _mode(path).encode())
            digest.update(content_digest(path).encode() + b"\0")

    return digest.hexdigest()


def _metadata(path: str) -> tuple:
    try:
        status = os.lstat(path)
    except FileNotFoundError:
        return ("missing",)

    return (stat.S_IFMT(status.st_mode), status.st_mode, status.st_size, status.st_mtime_ns, status.st_ctime_ns, status.st_ino)
