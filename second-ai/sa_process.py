"""Starts the second AI's process (decision record 0008): in a new private scratch directory outside the repository,
with an allowlisted environment and an empty HOME, its own process group, the prompt by standard input, bounded
output and a time limit that stops the whole group. The working directory holds the HOME and the TMPDIR of the
process, the only places a writing sandbox lets its commands write, and the directory of the answer file sits beside
it, out of their reach."""

from __future__ import annotations

import contextlib
import fcntl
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
from sa_git import within

PREFIX = "ifdev-second-ai-"
# The directories of proposed tests waiting for `apply` (sa_tests.stage), reported apart from the scratch directories.
STAGED_PREFIX = PREFIX + "staged-"
# Copied from the session when set; everything else, credentials and proxies included, stays out.
ALLOWED_VARIABLES = ("LANG", "LC_ALL", "LC_CTYPE", "LC_MESSAGES", "LC_COLLATE", "LC_NUMERIC", "LC_TIME", "TZ")
NESTED_VARIABLE = "IFDEV_SECOND_AI"
MAX_STDOUT = 2 * 1024 * 1024
MAX_STDERR = 1024 * 1024
PROBE_SECONDS = 10
CHUNK = 64 * 1024
# In the scratch directory, beside the working directory: its run holds an exclusive lock on it until the directory is
# removed, so that runs going on at the same time (the roles of a phase, decision record 0010) never report each
# other's directory as a leftover.
LOCK_FILE = "lock"


class Outcome(NamedTuple):
    returncode: int | None
    stdout: bytes
    stderr: bytes
    timed_out: bool
    # True when an output went past its bound and the reading stopped.
    overflow: bool
    seconds: float


# What the AI loads at its start from its working directory or its HOME (check H10): written there during a run,
# they could change what the AI does next.
INSTRUCTION_NAMES = ("agents.md", "agents.override.md", ".agents", ".codex")


class UnsafeLocation(Exception):
    """No temporary directory outside the repository is available, or a writing sandbox could write in the
    repository."""


def leftovers(base: str) -> list[str]:
    """Scratch directories of earlier runs that were stopped before removing theirs, not those of runs still going on,
    which hold their lock. They are reported, never deleted."""
    return [path for path in _owned(base) if not os.path.basename(path).startswith(STAGED_PREFIX) and not _live(path)]


def _live(path: str) -> bool:
    """Whether a run holds the lock of the scratch directory <path>. A lock file that cannot be opened or locked for
    another reason does not count as held: the directory is still reported."""
    try:
        handle = os.open(os.path.join(path, LOCK_FILE), os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        return False

    try:
        fcntl.flock(handle, fcntl.LOCK_SH | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    except OSError:
        return False
    finally:
        os.close(handle)

    return False


def staged_leftovers(base: str) -> list[str]:
    """Directories of proposed tests that no `apply` removed. They are reported, never deleted."""
    return [path for path in _owned(base) if os.path.basename(path).startswith(STAGED_PREFIX)]


def _owned(base: str) -> list[str]:
    """The directories of <base> whose name starts with PREFIX and that belong to this user, in order."""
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
    """The temporary directory of the session, when it exists outside the repository."""
    real = os.path.realpath(tempfile.gettempdir())

    if not os.path.isdir(real) or any(within(real, repository) for repository in repositories):
        raise UnsafeLocation()

    return real


def check_writable_location(repositories: tuple[str, ...], base: str, refused: tuple[str, ...] | None = None) -> None:
    """Raises UnsafeLocation when a repository is below the scratch base or a root of <refused>: a writing sandbox
    could write there whatever it is told (check H9). <refused> is None for the real roots, /tmp and the session's
    $TMPDIR; tests give their own."""
    if refused is None:
        # The roots are only compared against, never written to.
        roots = ("/tmp", os.environ.get("TMPDIR", ""))  # NOSONAR
        refused = tuple(os.path.realpath(root) for root in roots if root)  # NOSONAR

    if any(within(repository, root) for repository in repositories for root in (base, *refused)):
        raise UnsafeLocation()


class Scratch(NamedTuple):
    root: str
    # The working directory of the process, empty when it starts but for home and tmp.
    work: str
    home: str
    tmp: str
    # The directory of an answer file, outside the working directory.
    out: str
    # The descriptor of the lock file this run holds until remove_scratch, or -1 without one.
    lock: int = -1


def make_scratch(base: str) -> Scratch:
    """A new directory, mode 0700, holding the working directory, with the empty home and temporary directory inside
    it, and the empty directory of the answer file."""
    root = tempfile.mkdtemp(prefix=PREFIX, dir=base)
    work = os.path.join(root, "work")
    lock = os.open(os.path.join(root, LOCK_FILE), os.O_RDWR | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600)
    fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    scratch = Scratch(root, work, os.path.join(work, "home"), os.path.join(work, "tmp"), os.path.join(root, "out"),
                      lock)

    for path in (scratch.work, scratch.home, scratch.tmp, scratch.out):
        os.mkdir(path, 0o700)

    return scratch


def instructions_written(scratch: Scratch) -> bool:
    """Whether, at the end of a run, the working directory or the home holds a file of INSTRUCTION_NAMES, in any case,
    or cannot be listed, or the home or the temporary directory is no longer a real directory of this user: a link
    there would have let the AI load, or its commands write, what lies elsewhere. Both discard the result with one
    reason, instructions_written. Only names and metadata are read."""
    for directory in (scratch.home, scratch.tmp):
        try:
            status = os.lstat(directory)
        except OSError:
            return True

        if not stat.S_ISDIR(status.st_mode) or status.st_uid != os.geteuid():
            return True

    for directory in (scratch.work, scratch.home):
        try:
            names = os.listdir(directory)
        except OSError:
            return True

        if any(name.lower() in INSTRUCTION_NAMES for name in names):
            return True

    return False


def remove_scratch(scratch: Scratch) -> None:
    """Removes the scratch directory, also what the process left there without write or read permission. What still
    cannot be removed is reported by the next run, as a leftover. Each directory is reached through the descriptor of
    its parent, never through a symbolic link, also when a process that outlived the run swaps one in."""
    for _, subdirectories, _, parent in os.fwalk(scratch.root):
        for name in subdirectories:
            with contextlib.suppress(OSError):
                _allow_owner(name, parent)

    shutil.rmtree(scratch.root, ignore_errors=True)

    if scratch.lock >= 0:
        with contextlib.suppress(OSError):
            os.close(scratch.lock)


def _allow_owner(name: str, parent: int) -> None:
    """Gives the owner every permission on the directory <name> of the directory open at <parent>. A symbolic link of
    that name is refused (Linux) or only the link itself changes (macOS): what it points to is never changed."""
    if os.chmod in os.supports_follow_symlinks:
        os.chmod(name, 0o700, dir_fd=parent, follow_symlinks=False)

        return

    # O_PATH opens even a directory without read permission, and fchmod refuses such a descriptor: its entry in
    # /proc names that directory itself.
    descriptor = os.open(name, os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW, dir_fd=parent)

    try:
        os.chmod(f"/proc/self/fd/{descriptor}", 0o700)
    finally:
        os.close(descriptor)


def environment(scratch: Scratch, repositories: tuple[str, ...], additions: dict[str, str]) -> dict[str, str]:
    """The child's whole environment: the allowlisted names, the adapter's own additions, and then the values that
    nothing may replace."""
    path = os.pathsep.join(sa_git.path_entries(repositories))
    env = {name: os.environ[name] for name in ALLOWED_VARIABLES if name in os.environ}
    env.update(additions)
    env.update({"PATH": path, "HOME": scratch.home, "TMPDIR": scratch.tmp,
                NESTED_VARIABLE: "1"})

    return env


def start(argv: list[str], stdin: bytes, scratch: Scratch, env: dict[str, str], seconds: float,
          stdout_tail: int | None = None) -> Outcome:
    """Runs <argv> without a shell, in the working directory of <scratch>, and stops its process group at the time
    limit, when an output goes past its bound, and also when this command is interrupted. With <stdout_tail>, only
    that many last bytes of the standard output are kept, and its length has no bound."""
    began = time.monotonic()
    process = subprocess.Popen(argv, cwd=scratch.work, env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                               stderr=subprocess.PIPE, start_new_session=True, close_fds=True)

    try:
        return _communicate(process, stdin, began, seconds, stdout_tail)
    finally:
        # Always, so that a descendant that kept the group, or the process of an interrupted run, never stays behind.
        _kill_group(process)

        for stream in (process.stdin, process.stdout, process.stderr):
            if not stream.closed:
                stream.close()


def _communicate(process: subprocess.Popen, stdin: bytes, began: float, seconds: float,
                 stdout_tail: int | None) -> Outcome:
    stdout, stderr = process.stdout.fileno(), process.stderr.fileno()
    outputs = {stdout: bytearray(), stderr: bytearray()}
    bounds = {stdout: stdout_tail or MAX_STDOUT, stderr: MAX_STDERR}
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

                if key.fd == stdout and stdout_tail:
                    del outputs[stdout][:-stdout_tail]

                overflow |= len(outputs[key.fd]) > bounds[key.fd]

    returncode = None if timed_out or overflow else _wait(process, began + seconds)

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


def _wait(process: subprocess.Popen, deadline: float) -> int | None:
    """The exit status, or None when the process outlives the time limit."""
    try:
        return process.wait(max(deadline - time.monotonic(), 0))
    except subprocess.TimeoutExpired:
        return None


def _kill_group(process: subprocess.Popen) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass

    process.wait()
