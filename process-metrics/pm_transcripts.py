"""The subagent transcripts of the given Claude Code project directories (issue #83): finds the files,
reads them with the shared reader and splits each one into invocations, one file in memory at a time (of an
invocation without a line, its times and messages stay until every file was read).

Only `<session>/subagents/agent-*.jsonl` and its meta file are opened, never the main agent's transcript.
"""

from __future__ import annotations

import datetime
import os
import re
from collections import Counter
from collections.abc import Iterable, Iterator, Sequence
from dataclasses import dataclass, replace
from pathlib import Path

from pm_files import InputError, list_directory, require_directory
from pm_shared import (
    OTHER,
    SESSION_ID,
    SUBAGENT_FILE,
    Event,
    MessageUsage,
    TimeSplit,
    Transcript,
    read_subagent_role,
    read_transcript,
    split_ms,
)

TRANSCRIPTS = "transcripts"
MAX_TRANSCRIPTS = 100_000
MAX_TRANSCRIPT_BYTES = 1024**3
# The first line of a subagent prompt tied to an issue; the form is the one of the records reference.
ISSUE_LINE = re.compile(r"issue ([a-z0-9-]{1,32})#([1-9][0-9]{0,9}) phase=(estimate|execute)")
EPOCH = datetime.datetime(1970, 1, 1, tzinfo=datetime.timezone.utc)
# Why a transcript was not read. The shared reader reports a file that cannot be opened as `not_regular`.
UNREADABLE = "not_regular_or_unreadable"
SKIPPED = {
    "symlink": "symlink",
    "outside_root": "outside_root",
    "too_large": "too_large",
    "not_regular": UNREADABLE,
    "missing": UNREADABLE,
    "unexpected_name": "unexpected_name",
}
SKIPPED_COUNTERS = tuple(f"transcripts_skipped_{category}" for category in dict.fromkeys(SKIPPED.values()))
COUNTERS = ("transcripts_read", "transcripts_empty", "transcripts_without_meta", *SKIPPED_COUNTERS,
            "messages_repeated_across_transcripts")


@dataclass(frozen=True)
class Invocation:
    """<line> is the repository, issue number and phase of the line that opened it; None without one. A
    <repeated> invocation has messages, all of them counted in another transcript: it is a copy."""

    line: tuple[str, ...] | None
    role: str
    started_at: str | None
    ended_at: str | None
    time: TimeSplit
    messages: Sequence[MessageUsage]
    incomplete: bool
    repeated: bool = False


@dataclass(frozen=True)
class _File:
    path: Path
    root: Path


def _skip(counts: Counter, problem: str) -> None:
    counts[f"transcripts_skipped_{SKIPPED[problem]}"] += 1


def _roots(directories: Iterable[Path]) -> list[tuple[Path, str]]:
    """The resolved directories with their places, in an order that does not depend on the arguments'."""
    roots: dict[Path, str] = {}

    for ordinal, directory in enumerate(directories, start=1):
        place = f"{TRANSCRIPTS} {ordinal}"
        require_directory(directory, place)
        root = Path(os.path.realpath(directory))

        if root in roots:
            raise InputError(place, "repeated_directory")

        roots[root] = place

    return sorted(roots.items())


def _names(session: os.DirEntry, counts: Counter) -> list[str]:
    """The sorted names in the session's `subagents` directory, when both are directories and not links."""
    directory = Path(session.path) / "subagents"

    try:
        if session.is_symlink() or directory.is_symlink():
            _skip(counts, "symlink")

            return []

        return sorted(os.listdir(directory)) if session.is_dir(follow_symlinks=False) else []
    except FileNotFoundError:
        return []
    except OSError:
        _skip(counts, "not_regular")

        return []


def _session_files(session: os.DirEntry, root: Path, counts: Counter) -> list[_File]:
    files = []

    for name in _names(session, counts):
        if SUBAGENT_FILE.fullmatch(name):
            files.append(_File(Path(session.path) / "subagents" / name, root))
        elif name.startswith("agent-") and name.endswith(".jsonl"):
            _skip(counts, "unexpected_name")

    return files


def find_transcripts(directories: Iterable[Path], counts: Counter) -> list[_File]:
    files: list[_File] = []

    for root, place in _roots(directories):
        for entry in list_directory(root, place):
            if SESSION_ID.fullmatch(entry.name):
                files += _session_files(entry, root, counts)

            if len(files) > MAX_TRANSCRIPTS:
                raise InputError(place, "too_many_transcripts")

    return files


def _read(file: _File) -> Transcript:
    try:
        return read_transcript(file.path, file.root, ISSUE_LINE, MAX_TRANSCRIPT_BYTES)
    except OSError:
        return Transcript(problems=("not_regular",))


def _role(file: _File, counts: Counter) -> str:
    meta = file.path.with_suffix(".meta.json")

    try:
        role, problem = read_subagent_role(meta, file.root)
    except OSError:
        role, problem = OTHER, "meta_missing"

    counts["transcripts_without_meta"] += problem is not None

    return role


def _moment(at_ms: int) -> str | None:
    """UTC with milliseconds; None for a time that does not fit the calendar once in UTC."""
    try:
        return (EPOCH + datetime.timedelta(milliseconds=at_ms)).isoformat(timespec="milliseconds").replace("+00:00", "Z")
    except OverflowError:
        return None


def _split(transcript: Transcript, role: str, idle_cap_ms: int) -> Iterator[Invocation]:
    """The invocations of one transcript: what comes before the first opening line, and one per such line."""
    events_of: dict[int, list[Event]] = {}
    messages_of: dict[int, list[MessageUsage]] = {}

    for event in transcript.events:
        events_of.setdefault(event.segment, []).append(event)

    for message in transcript.messages:
        messages_of.setdefault(message.segment, []).append(message)

    for segment, line in enumerate((None, *transcript.openings)):
        events, messages = events_of.get(segment, []), messages_of.get(segment, [])

        if line is None and not events and not messages:
            continue

        times = [event.at_ms for event in events]
        started_at = _moment(min(times)) if times else None
        ended_at = _moment(max(times)) if times else None
        incomplete = any((
            transcript.problems,
            transcript.gaps,
            times and None in (started_at, ended_at),
        ))

        yield Invocation(line, role, started_at, ended_at, split_ms(events, idle_cap_ms), messages, incomplete)


def _without_repeats(invocation: Invocation, seen: set[str], counts: Counter) -> Invocation:
    """<invocation> without the messages in <seen>, which gains the others; incomplete when it lost only some."""
    fresh = [message for message in invocation.messages if message.message_id not in seen]
    repeats = len(invocation.messages) - len(fresh)
    counts["messages_repeated_across_transcripts"] += repeats
    seen.update(message.message_id for message in fresh)

    return replace(
        invocation,
        messages=fresh,
        incomplete=invocation.incomplete or repeats > 0,
        repeated=repeats > 0 and not fresh,
    )


def read_invocations(directories: Iterable[Path], idle_cap_ms: int, counts: Counter) -> Iterator[Invocation]:
    """The invocations of every transcript in a fixed order, those with a line first; a message id counts in the first
    invocation only. So a copy without a line, as a fork makes, never takes the place of the linked invocation."""
    seen: set[str] = set()
    without_line: list[Invocation] = []

    for file in find_transcripts(directories, counts):
        transcript = _read(file)

        if not transcript.readable:
            _skip(counts, transcript.problems[0])
            continue

        counts["transcripts_read"] += 1

        if not (transcript.events or transcript.messages or transcript.openings):
            counts["transcripts_empty"] += 1
            continue

        for invocation in _split(transcript, _role(file, counts), idle_cap_ms):
            if invocation.line is None:
                without_line.append(invocation)
            else:
                yield _without_repeats(invocation, seen, counts)

    for invocation in without_line:
        yield _without_repeats(invocation, seen, counts)
