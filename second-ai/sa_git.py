"""Runs Git for the second validation (decision record 0008): read-only calls only, without optional locks, the
file system monitor or hooks, so that reading the repository never writes in it or runs its code."""

from __future__ import annotations

import os
import shutil
import subprocess
from typing import NamedTuple

# Every call: no optional lock (the index is never refreshed), no fsmonitor process, no hook, no untracked cache.
OPTIONS = ("-c", "core.fsmonitor=false", "-c", "core.hooksPath=/dev/null", "-c", "core.untrackedCache=false")
CHUNK = 64 * 1024


class GitError(Exception):
    """Git is missing or a call failed. Its message never holds a value of the repository."""


class Output(NamedTuple):
    returncode: int
    stdout: bytes
    # True when the reading stopped at its bound.
    truncated: bool


def absolute_path_entries() -> list[str]:
    """The absolute entries of PATH: the directory the command runs in never counts."""
    return [entry for entry in os.environ.get("PATH", "").split(os.pathsep) if entry.startswith("/")]


def environment() -> dict[str, str]:
    """The session's environment without any GIT_ variable, which could point Git at another repository or index."""
    env = {name: value for name, value in os.environ.items() if not name.startswith("GIT_")}
    env.update({"GIT_OPTIONAL_LOCKS": "0", "GIT_TERMINAL_PROMPT": "0", "LC_ALL": "C"})

    return env


def run(directory: str, *arguments: str, max_bytes: int | None = None, max_entries: int | None = None) -> Output:
    """Runs `git -C <directory> <arguments>`. The output stops at <max_bytes> bytes or <max_entries> NUL-ended entries,
    and the process is then stopped. Raises GitError when Git cannot be started."""
    executable = shutil.which("git", path=os.pathsep.join(absolute_path_entries()))

    if executable is None:
        raise GitError("git is not installed")

    try:
        process = subprocess.Popen(
            [executable, "-C", directory, *OPTIONS, *arguments], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL, env=environment(),
        )
    except OSError:
        raise GitError("git cannot be started") from None

    chunks: list[bytes] = []
    size = entries = 0
    truncated = False

    with process:
        while True:
            chunk = process.stdout.read1(CHUNK)

            if not chunk:
                break

            chunks.append(chunk)
            size += len(chunk)
            entries += chunk.count(b"\0")

            if (max_bytes is not None and size > max_bytes) or (max_entries is not None and entries > max_entries):
                truncated = True
                process.kill()

                break

        process.stdout.close()
        returncode = process.wait()

    return Output(returncode, b"".join(chunks), truncated)


def text(directory: str, *arguments: str) -> str | None:
    """The first line of a call's output, or None when it fails."""
    output = run(directory, *arguments)

    if output.returncode != 0:
        return None

    return os.fsdecode(output.stdout).split("\n", 1)[0]


def entries(data: bytes) -> list[str]:
    """The paths of a NUL-separated output."""
    return [os.fsdecode(item) for item in data.split(b"\0") if item]
