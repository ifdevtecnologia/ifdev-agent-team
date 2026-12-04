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
CHUNK = 1024 * 1024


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
    """The change of the working tree <toplevel> since <base>. Raises BaseError, TooLarge, sa_git.GitError or
    OSError."""
    commit = base_commit(toplevel, base)
    # Each tracked file is two entries, its status and its path; the listings stop as soon as the bound is passed.
    tracked = _listing(sa_git.run(toplevel, "diff", "--name-status", "-z", "--no-renames", "--no-ext-diff", commit, "--",
                                  max_entries=2 * MAX_FILES))
    fields = sa_git.entries(tracked.stdout)
    files = [(status, path) for status, path in zip(fields[::2], fields[1::2])]
    untracked = sa_git.entries(_listing(sa_git.run(toplevel, "ls-files", "-z", "--others", "--exclude-standard",
                                                   max_entries=MAX_FILES - len(files))).stdout)
    files += [("?", path) for path in untracked]

    if len(files) > MAX_FILES:
        raise TooLarge()

    diff, new_digests = _diff(toplevel, commit, untracked)
    digest = hashlib.sha256(commit.encode())

    for status, path in sorted(files, key=lambda item: item[1]):
        digest.update(b"\0" + status.encode() + b"\0" + os.fsencode(path) + b"\0")
        content = new_digests[path] if status == "?" else content_digest(os.path.join(toplevel, path))
        digest.update(b"deleted" if status == "D" else content.encode())

    return Change(commit, files, diff, f"sha256:{digest.hexdigest()}")


def _listing(output: sa_git.Output) -> sa_git.Output:
    if output.truncated:
        raise TooLarge()

    return _checked(output)


def _checked(output: sa_git.Output) -> sa_git.Output:
    if output.returncode != 0:
        raise sa_git.GitError("git failed")

    return output


def _diff(toplevel: str, commit: str, untracked: list[str]) -> tuple[str | None, dict[str, str]]:
    """The diff of the tracked files from Git and of the new files built here (None above MAX_DIFF), and the content
    digest of each new file, from the same single reading."""
    # --irreversible-delete: a deleted file is named, and its old content is not sent.
    tracked = sa_git.run(toplevel, "diff", "--no-ext-diff", "--no-textconv", "--no-color", "--irreversible-delete", commit,
                         "--", max_bytes=MAX_DIFF)
    parts: list[bytes] | None = None if tracked.truncated else [_checked(tracked).stdout]
    size = len(tracked.stdout)
    digests = {}

    for path in untracked:
        digests[path], part = _new_file(toplevel, path, MAX_DIFF - size if parts is not None else -1)

        if parts is None:
            continue

        if part is None:
            parts = None
        else:
            parts.append(part)
            size += len(part)

    return (None if parts is None else b"".join(parts).decode("utf-8", "replace")), digests


def _new_file(toplevel: str, path: str, budget: int) -> tuple[str, bytes | None]:
    """The content digest of the new file <path> (as content_digest() gives it) and a unified diff that adds it, or
    None when that diff does not fit in <budget> bytes."""
    name = os.fsencode(path)
    head = b"diff --git a/" + name + b" b/" + name + b"\n"
    full = os.path.join(toplevel, path)

    try:
        status = os.lstat(full)
    except FileNotFoundError:
        return "missing", head + b"removed while the change was read\n"

    if stat.S_ISLNK(status.st_mode):
        target = os.fsencode(os.readlink(full))
        digest = "link:" + hashlib.sha256(target).hexdigest()
        body = _added(b"new file mode 120000\n", name, target + b"\n\\ No newline at end of file\n")
    elif stat.S_ISREG(status.st_mode):
        mode = b"100755" if status.st_mode & stat.S_IXUSR else b"100644"
        digest, content = _read(full, budget + 1)
        body = (b"new file mode " + mode + b"\nBinary files /dev/null and b/" + name + b" differ\n"
                if content is None else _added(b"new file mode " + mode + b"\n", name, content))
    else:
        digest = "directory" if stat.S_ISDIR(status.st_mode) else "special"
        body = b"new file, not a regular file or a link: not shown\n"

    part = head + body

    return digest, (part if len(part) <= budget else None)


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


def _read(path: str, keep: int) -> tuple[str, bytes | None]:
    """The content digest of the file <path>, read once, and its first <keep> bytes, or None for a binary file (a NUL
    byte in the first BINARY_PROBE bytes, of which only those are kept)."""
    digest = hashlib.sha256()
    handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)

    with os.fdopen(handle, "rb") as stream:
        kept = stream.read(BINARY_PROBE)
        digest.update(kept)
        binary = b"\0" in kept

        for chunk in iter(lambda: stream.read(CHUNK), b""):
            digest.update(chunk)

            if not binary and len(kept) < keep:
                kept += chunk[:keep - len(kept)]

    return "file:" + digest.hexdigest(), (None if binary else kept[:max(keep, 0)])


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

    return _read(path, 0)[0]
