"""The adapter contract of the second validation (decision record 0008). The settings registry (ts_schema.KNOWN_AIS)
says which AIs exist, their capabilities and their executable; an AI has an adapter when a module named
`sa_adapter_<ai>.py` (the AI's name in lowercase) sits next to this one. Adding an adapter for a known AI is adding
that module: nothing else in the engine or the settings changes.

An adapter module defines:

- `READ_SCOPE`: what the AI's commands can read, as verified by the isolation checks, `project_only` or
  `user_files`. The result reports it and never claims more.
- `VERIFIED`: when and with which version of the AI's CLI the read scope was verified, for the consent text.
- `PROVIDER`: the company that receives what the AI reads, named in the consent text.
- `LOCAL_DATA`: one sentence for the consent text on what the AI's CLI keeps on this computer, or "".
- `SANDBOXES`: the sandboxes of SANDBOXES the adapter runs, each with the platforms (prefixes of `sys.platform`) where
  the isolation checks verified it, or None for every platform. The engine chooses the sandbox of each kind; a kind
  that asks for `scratch_write` where it was not verified runs with `read_only`, and an adapter without either is
  `no_adapter` for that kind.
- `PARALLEL_RUNS` (optional, False when absent): True only when a check verified that several runs of the AI may go
  on at the same time with the same tool home, for the roles of a phase run by another AI (decision record 0010).
  `plan` reports it, and the main agent starts those runs one at a time without it.
- `STDOUT_TAIL`: None to read the whole standard output (at most 2 MiB, past which the run is `bad_output`), or a
  number of bytes when the answer comes from a file: only that many last bytes of the standard output are kept,
  for `failure`, and its length is not bounded.
- `command(job) -> Command`: the arguments after the executable and the environment variables the AI needs, for
  the job's sandbox, with the answer file, if any, in the job's `output` directory. The prompt always goes by standard
  input; a shell is never used. It is called first, and must start nothing.
- `preflight(job, probe) -> str | None`: checks that start no model, with `probe(arguments)` running the AI's
  executable with those arguments in the same isolated environment as the run, the variables of `command(job)`
  included (10 seconds, bounded output; a probe stopped at that limit, or by a signal, has a negative exit status).
  It returns None, or one of PREFLIGHT_REASONS.
- `parse(job, completed) -> Answer`: the JSON text of the answer and the model the AI reported, if any, after an
  exit status 0. It raises ValueError when the output cannot be read, which is `bad_output`.
- `failure(completed) -> str | None`: after another exit status, one of FAILURE_REASONS when the output shows that
  known failure, or None, which is `exit_error`. Nothing is retried.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from types import ModuleType
from typing import NamedTuple

READ_SCOPES = ("project_only", "user_files")
# read_only: the commands of the AI write nothing. scratch_write: they write only in their working directory, which
# holds the HOME and TMPDIR of the process; the repository stays read-only.
READ_ONLY, SCRATCH_WRITE = "read_only", "scratch_write"
SANDBOXES = (READ_ONLY, SCRATCH_WRITE)
PREFLIGHT_REASONS = ("not_authenticated", "unsafe_tool_home", "exit_error")
FAILURE_REASONS = ("model_unavailable",)
FUNCTIONS = ("preflight", "command", "parse", "failure")
PREFIX = "sa_adapter_"


class Job(NamedTuple):
    kind: str
    # The working tree to validate, read by absolute path.
    repository: str
    model: str | None
    effort: str | None
    # The private directory the process starts in.
    scratch: str
    # The home directory of the user, the one the settings were read from.
    home: str
    # One of SANDBOXES, chosen by the engine for the kind and the platform.
    sandbox: str
    # A private directory outside the working directory, for an answer file: the commands of the AI cannot write in it.
    output: str


class Command(NamedTuple):
    arguments: tuple[str, ...]
    env: dict[str, str]


class Completed(NamedTuple):
    returncode: int
    stdout: bytes
    stderr: bytes


class Answer(NamedTuple):
    text: str
    # None when the AI does not report the model it used.
    model: str | None


Probe = Callable[[list], Completed]


class AdapterError(Exception):
    """An adapter module that does not follow the contract: a fault of the toolkit, not of the run."""


def load(ai: str, directory: str, read: Callable[[str], bytes]) -> ModuleType | None:
    """The adapter of <ai> from its source file in <directory>, or None when it has none, compiled from the bytes that
    <read> returns for that file (the command's own reader, which checks the file it opens). A cache or a package of
    the same name is never used."""
    name = f"{PREFIX}{ai.lower()}"
    source = os.path.join(directory, f"{name}.py")

    if not os.path.isfile(source):
        return None

    module = ModuleType(name)
    module.__file__ = source
    exec(compile(read(source), source, "exec", dont_inherit=True), module.__dict__)

    if not _follows_contract(module):
        raise AdapterError("the adapter does not follow the contract")

    return module


def _follows_contract(module: ModuleType) -> bool:
    tail = getattr(module, "STDOUT_TAIL", 0)

    return getattr(module, "READ_SCOPE", None) in READ_SCOPES \
        and all(isinstance(getattr(module, name, None), str) for name in ("VERIFIED", "PROVIDER", "LOCAL_DATA")) \
        and (tail is None or (type(tail) is int and tail > 0)) \
        and type(getattr(module, "PARALLEL_RUNS", False)) is bool \
        and _valid_sandboxes(getattr(module, "SANDBOXES", None)) \
        and all(callable(getattr(module, function, None)) for function in FUNCTIONS)


def _valid_sandboxes(value: object) -> bool:
    return isinstance(value, dict) and set(value) <= set(SANDBOXES) and all(
        platforms is None or (isinstance(platforms, tuple) and platforms and all(
            isinstance(platform, str) and platform for platform in platforms)) for platforms in value.values())


def parallel(adapter: ModuleType | None) -> bool:
    """Whether the runs of <adapter>'s AI may go on at the same time: False without an adapter or the declaration."""
    return adapter is not None and getattr(adapter, "PARALLEL_RUNS", False)


def sandbox(adapter: ModuleType, wanted: str, platform: str) -> str | None:
    """The sandbox for a kind that asks for <wanted> on <platform>: <wanted> where the adapter has it verified there,
    else read_only where it has that, else None."""
    for name in dict.fromkeys((wanted, READ_ONLY)):
        if name not in adapter.SANDBOXES:
            continue

        platforms = adapter.SANDBOXES[name]

        if platforms is None or platform.startswith(platforms):
            return name

    return None
