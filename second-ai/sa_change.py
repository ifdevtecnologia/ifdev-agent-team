"""The change handed to the second AI (decision record 0008, decision 4): the base commit, the tracked and the new,
non-ignored files that changed since it, and their diff. Ignored files are never read. A digest identifies the
change. Nothing here writes in the repository: Git runs read-only (sa_git) and the new files are read directly."""

from __future__ import annotations

import hashlib
import os
import stat
from typing import NamedTuple

import sa_git

MAX_DIFF = 256 * 1024
MAX_FILES = 2000
# Git's own rule for a binary file: a NUL byte in the first 8000 bytes.
BINARY_PROBE = 8000


class BaseError(Exception):
    """The base cannot be resolved to a commit with a merge base with HEAD."""


class TooLarge(Exception):
    """More changed files than MAX_FILES."""


class Change(NamedTuple):
    base: str
    # (status, path): A, M, D, T from Git for tracked files, "?" for new ones.
    files: list[tuple[str, str]]
    # None when the diff is larger than MAX_DIFF: the files and the base are given instead.
    diff: str | None
    digest: str


def base_commit(toplevel: str, base: str) -> str:
    """The merge base of <base> and HEAD. Raises BaseError."""
    if not base or base.startswith("-"):
        raise BaseError()

    commit = sa_git.text(toplevel, "rev-parse", "--verify", "--quiet", f"{base}^{{commit}}")
    merge_base = commit and sa_git.text(toplevel, "merge-base", commit, "HEAD")

    if not merge_base:
        raise BaseError()

    return merge_base


def build(toplevel: str, base: str) -> Change:
    """The change of the working tree <toplevel> since <base>. Raises BaseError, TooLarge or sa_git.GitError."""
    commit = base_commit(toplevel, base)
    tracked = _checked(sa_git.run(toplevel, "diff", "--name-status", "-z", "--no-renames", "--no-ext-diff", commit, "--"))
    fields = sa_git.entries(tracked.stdout)
    files = [(status, path) for status, path in zip(fields[::2], fields[1::2])]
    untracked = sa_git.entries(_checked(sa_git.run(toplevel, "ls-files", "-z", "--others", "--exclude-standard")).stdout)
    files += [("?", path) for path in untracked]

    if len(files) > MAX_FILES:
        raise TooLarge()

    diff = _diff(toplevel, commit, untracked)
    digest = hashlib.sha256(commit.encode())

    for status, path in sorted(files, key=lambda item: item[1]):
        digest.update(b"\0" + status.encode() + b"\0" + os.fsencode(path) + b"\0")
        digest.update(b"deleted" if status == "D" else content_digest(os.path.join(toplevel, path)).encode())

    return Change(commit, files, diff, f"sha256:{digest.hexdigest()}")


def _checked(output: sa_git.Output) -> sa_git.Output:
    if output.returncode != 0:
        raise sa_git.GitError("git failed")

    return output


def _diff(toplevel: str, commit: str, untracked: list[str]) -> str | None:
    """The diff of the tracked files from Git and of the new files built here, or None above MAX_DIFF."""
    tracked = sa_git.run(toplevel, "diff", "--no-ext-diff", "--no-textconv", "--no-color", commit, "--", max_bytes=MAX_DIFF)

    if tracked.truncated:
        return None

    _checked(tracked)
    parts = [tracked.stdout]
    size = len(tracked.stdout)

    for path in untracked:
        part = _new_file_diff(toplevel, path, MAX_DIFF - size)

        if part is None:
            return None

        parts.append(part)
        size += len(part)

    return b"".join(parts).decode("utf-8", "replace")


def _new_file_diff(toplevel: str, path: str, budget: int) -> bytes | None:
    """A unified diff that adds <path>, or None when it does not fit in <budget> bytes."""
    name = os.fsencode(path)
    head = b"diff --git a/" + name + b" b/" + name + b"\n"
    full = os.path.join(toplevel, path)

    try:
        status = os.lstat(full)
    except FileNotFoundError:
        return head + b"removed while the change was read\n"

    if stat.S_ISLNK(status.st_mode):
        body = _added(b"new file mode 120000\n", name, os.fsencode(os.readlink(full)) + b"\n\\ No newline at end of file\n")
    elif stat.S_ISREG(status.st_mode):
        mode = b"100755" if status.st_mode & stat.S_IXUSR else b"100644"
        content = _read(full, budget + 1)
        body = (b"new file mode " + mode + b"\nBinary files /dev/null and b/" + name + b" differ\n"
                if b"\0" in content[:BINARY_PROBE] else _added(b"new file mode " + mode + b"\n", name, content))
    else:
        body = b"new file, not a regular file or a link: not shown\n"

    part = head + body

    return part if len(part) <= budget else None


def _added(header: bytes, name: bytes, content: bytes) -> bytes:
    if not content:
        return header

    lines = content.split(b"\n")
    ending = b""

    if lines[-1]:
        ending = b"\n\\ No newline at end of file\n"
    else:
        lines.pop()

    hunk = b"@@ -0,0 +1" + (b"," + str(len(lines)).encode() if len(lines) != 1 else b"") + b" @@\n"

    return header + b"--- /dev/null\n+++ b/" + name + b"\n" + hunk + b"\n".join(b"+" + line for line in lines) + (ending or b"\n")


def _read(path: str, limit: int) -> bytes:
    handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)

    with os.fdopen(handle, "rb") as stream:
        return stream.read(limit)


def content_digest(path: str) -> str:
    """The sha256 of a file's content, of a link's target, or the kind of anything else; never follows a link."""
    try:
        status = os.lstat(path)
    except FileNotFoundError:
        return "missing"

    if stat.S_ISLNK(status.st_mode):
        return "link:" + hashlib.sha256(os.fsencode(os.readlink(path))).hexdigest()

    if not stat.S_ISREG(status.st_mode):
        return "directory" if stat.S_ISDIR(status.st_mode) else "special"

    digest = hashlib.sha256()
    handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)

    with os.fdopen(handle, "rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)

    return "file:" + digest.hexdigest()
