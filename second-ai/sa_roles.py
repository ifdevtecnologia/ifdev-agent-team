"""The roles another AI may run in place of the conducting AI's (decision record 0010): which roles they are, the
family each belongs to, and the definition sent in the prompt of a role run. A definition is the toolkit's own file of
the role and of the rules it cites, read at run time from the checkout that runs the engine, through the command's
reader, which checks each file it opens. It is sent neutralized: without its front matter and without the paragraphs
that only the conducting tool and the toolkit's records follow, which the AI that runs the role cannot use. Nothing
here starts a process."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import NamedTuple

from sa_phases import PHASE_ROLES
from ts_schema import KNOWN_AIS

# The families of the roles another AI may run: each has its own options of `run` and its own answer.
REVIEWERS = "review"
ARCHITECT = "architect"
ARCHITECTURE_REVIEWER = "architecture-reviewer"
FAMILIES = (REVIEWERS, ARCHITECT, ARCHITECTURE_REVIEWER)
# The phases some conducting AI lets another AI run, in the order of the phases, and their roles.
DELEGATED_PHASES = tuple(phase for phase in PHASE_ROLES
                         if any(phase in known.delegates_phases for known in KNOWN_AIS.values()))
ROLES = {role: phase for phase in DELEGATED_PHASES for role in PHASE_ROLES[phase]}
# The rules of the toolkit (core/rules), the only ones a definition may cite; a test keeps them equal to that directory.
KNOWN_RULES = ("engineering-principles", "git-workflow", "testing")
AGENTS, RULES = "agents", "rules"
# A definition larger than this cannot be the toolkit's own.
MAX_DEFINITION = 256 * 1024
# The heading of the answer a role definition describes: the prompt maps it to the JSON of the run.
OUTPUT = "\n## Output\n"
CITED_RULE = re.compile(r"the `([a-z-]+)` rule")
FRONT_MATTER = re.compile(r"\A---\n.*?\n---\n", re.S)
# The same patterns as the benchmark's removal of the toolkit's records instrument (benchmark/bench/isolate.py, kept
# equal by a test; the engine cannot import the harness): the paragraph of a role that points to its estimation mode,
# and the bullet of a rule about publishing the records.
POINTER = re.compile(
    r"^When the prompt starts with `issue <repo>#<n> phase=[a-z]+`, (?:[^\n`]|`(?!process-metrics`))*`process-metrics` skill"
    r"[^\n]*\n\n",
    re.M,
)
BULLET = re.compile(r"^- (?:[^\n`]|`(?!process-metrics`))*`process-metrics`[^\n]*\n", re.M)
INSTRUMENT_TOKEN = re.compile(r"process[- ]metrics", re.IGNORECASE)
# What a neutralized definition must no longer hold: the records instrument, a phase line of its prompts, or a path of
# a conducting tool.
LEFTOVERS = (INSTRUMENT_TOKEN, re.compile(r"phase="), re.compile(r"~/\.claude|\.codex\b", re.IGNORECASE))

Reader = Callable[[str, str], bytes]


class Unusable(Exception):
    """A role definition, or a rule it cites, cannot be read, trusted or neutralized. The message holds no value."""


class Definition(NamedTuple):
    role: str
    # The neutralized definition of the role.
    text: str
    # (name, neutralized text) of each rule the definition cites, in the order of their first citation.
    rules: tuple[tuple[str, str], ...]


def family(role: str) -> str | None:
    """The family of <role>, or None when it is not a role another AI may run."""
    if role not in ROLES:
        return None

    return role if role in (ARCHITECT, ARCHITECTURE_REVIEWER) else REVIEWERS


def load(role: str, read: Reader) -> Definition:
    """The neutralized definition of <role> and of the rules it cites, through <read>(directory, name), which returns
    the bytes of core/<directory>/<name>.md or raises OSError. Raises Unusable."""
    text = neutral(_read(read, AGENTS, role))

    if OUTPUT not in text:
        raise Unusable("the role definition has no Output section")

    return Definition(role, text, tuple((name, neutral(_read(read, RULES, name))) for name in cited(text)))


def cited(text: str) -> tuple[str, ...]:
    """The rules of the toolkit that <text> cites, each once, in the order of their first citation."""
    return tuple(dict.fromkeys(name for name in CITED_RULE.findall(text) if name in KNOWN_RULES))


def neutral(text: str) -> str:
    """<text> without its front matter, the estimation pointer and the records bullet. Raises Unusable when anything of
    the records instrument, of a phase line or of a conducting tool's paths is left."""
    text = BULLET.sub("", POINTER.sub("", FRONT_MATTER.sub("", text, count=1)))

    if any(pattern.search(text) for pattern in LEFTOVERS):
        raise Unusable("the definition cannot be neutralized")

    return text.strip() + "\n"


def _read(read: Reader, directory: str, name: str) -> str:
    try:
        data = read(directory, name)
    except OSError:
        raise Unusable("the definition cannot be read") from None

    if len(data) > MAX_DEFINITION:
        raise Unusable("the definition is too large")

    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise Unusable("the definition is not UTF-8 text") from None
