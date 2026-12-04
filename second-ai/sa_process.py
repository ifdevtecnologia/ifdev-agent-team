"""Starts the second AI's process (decision record 0008): in a new private scratch directory outside the repository,
with an allowlisted environment and an empty HOME, its own process group, the prompt by standard input, bounded
output and a time limit that stops the whole group."""

from __future__ import annotations

import contextlib
import os
import selectors
import shutil
import signal
import stat
import subprocess
import tempfile
import time
from typing import NamedTuple

import sa_git

PREFIX = "ifdev-second-ai-"
# Copied from the session when set; everything else, credentials and proxies included, stays out.
ALLOWED_VARIABLES = ("LANG", "LC_ALL", "LC_CTYPE", "LC_MESSAGES", "LC_COLLATE", "LC_NUMERIC", "LC_TIME", "TZ")
NESTED_VARIABLE = "IFDEV_SECOND_AI"
MAX_STDOUT = 2 * 1024 * 1024
MAX_STDERR = 1024 * 1024
PROBE_SECONDS = 10
CHUNK = 64 * 1024


class Outcome(NamedTuple):
    returncode: int | None
    stdout: bytes
    stderr: bytes
    timed_out: bool
    # True when an output went past its bound and the reading stopped.
    overflow: bool
    seconds: float


class UnsafeLocation(Exception):
    """No temporary directory outside the repository is available."""


def within(path: str, parent: str) -> bool:
    return path == parent or path.startswith(parent.rstrip("/") + "/")


def leftovers(base: str) -> list[str]:
    """Scratch directories of earlier runs that were stopped before removing theirs. They are reported, never deleted."""
    try:
        names = sorted(os.listdir(base))
    except OSError:
        return []

    found = []

    for name in names:
        path = os.path.join(base, name)

        try:
            status = os.lstat(path)
        except OSError:
            continue

        if name.startswith(PREFIX) and stat.S_ISDIR(status.st_mode) and status.st_uid == os.geteuid():
            found.append(path)

    return found


def scratch_base(repositories: tuple[str, ...]) -> str:
    """The temporary directory of the session, or /tmp when that one is inside the repository."""
    for base in (tempfile.gettempdir(), "/tmp"):
        real = os.path.realpath(base)

        if os.path.isdir(real) and not any(within(real, repository) for repository in repositories):
            return real

    raise UnsafeLocation()


class Scratch(NamedTuple):
    root: str
    # The working directory of the process, empty when it starts.
    work: str
    home: str
    tmp: str


def make_scratch(base: str) -> Scratch:
    """A new directory, mode 0700, holding the empty working directory, the empty home and the temporary directory."""
    root = tempfile.mkdtemp(prefix=PREFIX, dir=base)
    scratch = Scratch(root, *(os.path.join(root, name) for name in ("work", "home", "tmp")))

    for path in scratch[1:]:
        os.mkdir(path, 0o700)

    return scratch


def remove_scratch(scratch: Scratch) -> None:
    """Removes the scratch directory, also what the process left there without write or read permission. What still
    cannot be removed is reported by the next run, as a leftover."""
    for directory, subdirectories, _ in os.walk(scratch.root):
        for name in subdirectories:
            path = os.path.join(directory, name)

            if not os.path.islink(path):
                with contextlib.suppress(OSError):
                    os.chmod(path, 0o700)

    shutil.rmtree(scratch.root, ignore_errors=True)


def executable(name: str, repositories: tuple[str, ...]) -> str | None:
    """The executable from the absolute entries of PATH, skipping any entry or target inside the repository."""
    for entry in sa_git.absolute_path_entries():
        if any(within(os.path.realpath(entry), repository) for repository in repositories):
            continue

        found = shutil.which(name, path=entry)

        if found and not any(within(os.path.realpath(found), repository) for repository in repositories):
            return found

    return None


def environment(scratch: Scratch, repositories: tuple[str, ...], additions: dict[str, str]) -> dict[str, str]:
    """The child's whole environment: the allowlisted names, the adapter's own additions, and then the values that
    nothing may replace."""
    path = os.pathsep.join(entry for entry in sa_git.absolute_path_entries()
                           if not any(within(os.path.realpath(entry), repository) for repository in repositories))
    env = {name: os.environ[name] for name in ALLOWED_VARIABLES if name in os.environ}
    env.update(additions)
    env.update({"PATH": path, "HOME": scratch.home, "TMPDIR": scratch.tmp,
                NESTED_VARIABLE: "1"})

    return env


def start(argv: list[str], stdin: bytes, scratch: Scratch, env: dict[str, str], seconds: float) -> Outcome:
    """Runs <argv> without a shell, in the working directory of <scratch>, and stops its process group at the time limit or when an output
    goes past its bound."""
    began = time.monotonic()
    process = subprocess.Popen(argv, cwd=scratch.work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, start_new_session=True, close_fds=True)
    stdout, stderr = process.stdout.fileno(), process.stderr.fileno()
    outputs = {stdout: bytearray(), stderr: bytearray()}
    bounds = {stdout: MAX_STDOUT, stderr: MAX_STDERR}
    timed_out = overflow = False
    pending = memoryview(stdin)

    with selectors.DefaultSelector() as selector:
        for stream in (process.stdout, process.stderr):
            selector.register(stream, selectors.EVENT_READ)

        os.set_blocking(process.stdin.fileno(), False)
        selector.register(process.stdin, selectors.EVENT_WRITE)

        while len(selector.get_map()) and not overflow:
            remaining = began + seconds - time.monotonic()

            if remaining <= 0:
                timed_out = True

                break

            for key, _ in selector.select(min(remaining, 1.0)):
                if key.fileobj is process.stdin:
                    pending = _write(process, selector, pending)

                    continue

                chunk = os.read(key.fd, CHUNK)

                if not chunk:
                    selector.unregister(key.fileobj)

                    continue

                outputs[key.fd] += chunk
                overflow |= len(outputs[key.fd]) > bounds[key.fd]

    returncode = _finish(process, timed_out or overflow, began + seconds)

    return Outcome(returncode, bytes(outputs[stdout]), bytes(outputs[stderr]),
                   timed_out or (returncode is None and not overflow), overflow, round(time.monotonic() - began, 1))


def _write(process: subprocess.Popen, selector: selectors.BaseSelector, pending: memoryview) -> memoryview:
    try:
        written = os.write(process.stdin.fileno(), pending[:CHUNK])
        pending = pending[written:]
    except BlockingIOError:
        return pending
    except BrokenPipeError:
        # The process stopped reading: the rest of the prompt is not needed.
        pending = pending[:0]

    if not pending:
        selector.unregister(process.stdin)
        process.stdin.close()

    return pending


def _finish(process: subprocess.Popen, stop: bool, deadline: float) -> int | None:
    """The exit status, or None when the process outlived the time limit. The whole group is stopped in the end, so
    a descendant that kept the group does not stay behind."""
    try:
        if not stop:
            try:
                return process.wait(max(deadline - time.monotonic(), 0))
            except subprocess.TimeoutExpired:
                return None

        return None
    finally:
        _kill_group(process)

        for stream in (process.stdin, process.stdout, process.stderr):
            if not stream.closed:
                stream.close()


def _kill_group(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass

    process.wait()
