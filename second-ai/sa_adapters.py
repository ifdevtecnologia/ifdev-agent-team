"""The adapter contract of the second validation (decision record 0008). The settings registry (ts_schema.KNOWN_AIS)
says which AIs exist, their capabilities and their executable; an AI has an adapter when a module named
`sa_adapter_<ai>.py` (the AI's name in lowercase) sits next to this one. Adding an adapter for a known AI is adding
that module: nothing else in the engine or the settings changes.

An adapter module defines:

- `READ_SCOPE`: what the AI's commands can read, as verified by the owner's isolation checks, `project_only` or
  `user_files`. The result reports it and never claims more.
- `command(job) -> Command`: the arguments after the executable and the environment variables the AI needs. The
  prompt always goes by standard input; a shell is never used. It is called first, and must start nothing.
- `preflight(probe) -> str | None`: checks that start no model, with `probe(arguments)` running the AI's executable
  with those arguments in the same isolated environment as the run, the variables of `command(job)` included
  (10 seconds, bounded output). It returns None, or one of PREFLIGHT_REASONS.
- `parse(completed) -> Answer`: the JSON text of the answer and the model the AI reported, if any. It raises
  ValueError when the output cannot be read, which is `bad_output`.
"""

from __future__ import annotations

import os
from collections.abc import Callable
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_file_location
from types import ModuleType
from typing import NamedTuple

READ_SCOPES = ("project_only", "user_files")
PREFLIGHT_REASONS = ("not_authenticated", "unsafe_tool_home")
PREFIX = "sa_adapter_"


class Job(NamedTuple):
    kind: str
    # The working tree to validate, read by absolute path.
    repository: str
    model: str | None
    effort: str | None
    # The private directory the process starts in.
    scratch: str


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


def load(ai: str, directory: str) -> ModuleType | None:
    """The adapter of <ai> from its source file in <directory>, or None when it has none. A cache or a package of the
    same name is never used."""
    name = f"{PREFIX}{ai.lower()}"
    source = os.path.join(directory, f"{name}.py")

    if not os.path.isfile(source):
        return None

    spec = spec_from_file_location(name, source, loader=SourceFileLoader(name, source))
    module = module_from_spec(spec)
    spec.loader.exec_module(module)

    if getattr(module, "READ_SCOPE", None) not in READ_SCOPES or not all(
        callable(getattr(module, function, None)) for function in ("preflight", "command", "parse")
    ):
        raise AdapterError("the adapter does not follow the contract")

    return module
