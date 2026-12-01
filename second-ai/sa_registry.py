"""The AIs the settings file may name and what each one may be assigned to. Adding an AI is one entry
here: the file reader knows no AI by name."""

from __future__ import annotations

from typing import NamedTuple

RUN_PHASE = "run_phase"
SECOND_REVIEW = "second_review"
SECOND_TESTING = "second_testing"


class KnownAI(NamedTuple):
    # Without any capability, the AI is known but has no adapter yet.
    capabilities: frozenset[str] = frozenset()
    efforts: tuple[str, ...] = ()
    executable: str = ""


# Keyed by display name, as written in the file. Claude's efforts come from its help output; Codex's
# are an assumption, to be confirmed by the owner's check of decision record 0008.
KNOWN_AIS = {
    "Claude": KnownAI(
        capabilities=frozenset({RUN_PHASE}),
        efforts=("low", "medium", "high", "xhigh", "max"),
        executable="claude",
    ),
    "Codex": KnownAI(
        capabilities=frozenset({RUN_PHASE, SECOND_REVIEW, SECOND_TESTING}),
        efforts=("minimal", "low", "medium", "high", "xhigh"),
        executable="codex",
    ),
    "Cursor": KnownAI(),
    "Antigravity": KnownAI(),
}
