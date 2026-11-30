"""Tokens, models and active time from Claude Code transcripts (issue #76, plan §4.7).

Shared measurement code (decision record 0007): standard library and the other shared modules only.

Layout under `<config dir>/projects/<encoded project>/`: `<session>.jsonl` is the main agent's
transcript, and `<session>/subagents/agent-<id>.jsonl` with `agent-<id>.meta.json` each subagent's.

Privacy: transcripts hold prompts, code and tool output. Only a closed list of paths is read per
line (`type`, `timestamp`, `permissionDecision.source`, `message.id`, `message.model` and the four
token counts of `message.usage`); nothing else is kept, logged or copied, and from a subagent's
meta file only `agentType` is read. Files are opened without following links, only when they are
regular files inside the expected root, and read line by line.

Opt-in, off in the benchmark: with a pattern for the line that opens an invocation, `isMeta`, `origin.kind`
and the first line of a user message (the first two of a resume follow-up) are read too, and only the
pattern's groups are kept.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import stat
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field, replace
from pathlib import Path
from typing import BinaryIO

from bench.taxonomy import role_of

DEFAULT_IDLE_CAP_MS = 300_000
# Problems recorded for a transcript or meta file; the file (or the bad line) is skipped.
# `not_read` is set by a caller that chose not to read the transcripts (for example while their writer may still run).
# `too_large` needs a caller that gave a limit.
PROBLEMS = ("missing", "symlink", "not_regular", "outside_root", "not_read", "too_large", "truncated", "malformed",
            "meta_missing")
UNREADABLE = ("missing", "symlink", "not_regular", "outside_root", "not_read", "too_large")
MESSAGE_ID = re.compile(r"^[A-Za-z0-9_-]{1,128}$")
MODEL = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:\[\]-]{0,127}$")
SESSION_ID = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
SUBAGENT_FILE = re.compile(r"^agent-[A-Za-z0-9_-]{1,64}\.jsonl$")
TIMESTAMP = re.compile(r"^(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})(?:\.(\d{1,6}))?(Z|[+-]\d{2}:\d{2})$")
HUMAN_SOURCE_PREFIX = "user_"
META_MAX_BYTES = 1_000_000
# A longer transcript line is skipped (to its newline) and recorded as malformed, so memory stays bounded.
MAX_LINE_BYTES = 64 * 1024 * 1024
# Decoding errors of hostile JSON: invalid syntax and numbers too long (ValueError), nesting too deep (RecursionError).
JSON_ERRORS = (ValueError, RecursionError)
# Largest token count accepted for one message; a line with a count outside 0..MAX_TOKENS is malformed.
MAX_TOKENS = 10**12
TIMED_TYPES = ("assistant", "user")
# The origin of the message that resumes a subagent. Its first line is the harness's own text, so the
# opening line may come second.
FOLLOW_UP_ORIGIN = "coordinator"
FOLLOW_UP_LINES = 2


class TokenCountError(ValueError):
    """A token count outside 0..MAX_TOKENS: the line's counts are not used."""


@dataclass(frozen=True)
class TokenCounts:
    input: int = 0
    output: int = 0
    cache_creation: int = 0
    cache_read: int = 0

    def __add__(self, other: TokenCounts) -> TokenCounts:
        return TokenCounts(
            self.input + other.input,
            self.output + other.output,
            self.cache_creation + other.cache_creation,
            self.cache_read + other.cache_read,
        )


@dataclass(frozen=True)
class MessageUsage:
    """<segment> is where the message first appeared (see Transcript.openings)."""

    message_id: str
    model: str | None
    tokens: TokenCounts
    segment: int = 0


@dataclass(frozen=True)
class Event:
    """A timed `assistant` or `user` line; <ends_human_wait> marks a tool result a person approved."""

    at_ms: int
    ends_human_wait: bool = False
    segment: int = 0


@dataclass(frozen=True)
class TimeSplit:
    """Where the intervals between consecutive events went, in milliseconds."""

    active: int = 0
    human_wait: int = 0
    idle: int = 0


@dataclass(frozen=True)
class Transcript:
    """<openings> holds the pattern's groups of each line that opened an invocation: segment 0 is what comes
    before the first one, segment n what follows the nth. <gaps> counts the timed lines without a usable time
    and the usage without a usable message id."""

    messages: tuple[MessageUsage, ...] = ()
    events: tuple[Event, ...] = ()
    problems: tuple[str, ...] = ()
    openings: tuple[tuple[str, ...], ...] = ()
    gaps: int = 0

    @property
    def readable(self) -> bool:
        return not any(problem in UNREADABLE for problem in self.problems)

    def tokens(self) -> TokenCounts:
        return sum((message.tokens for message in self.messages), TokenCounts())


@dataclass(frozen=True)
class Subagent:
    role: str
    transcript: Transcript
    problems: tuple[str, ...] = ()


@dataclass(frozen=True)
class Session:
    main: Transcript
    subagents: tuple[Subagent, ...] = ()


def _count(value: object) -> int:
    """An integer count (0 when absent or not an integer); raises TokenCountError when out of range."""
    if not isinstance(value, int) or isinstance(value, bool):
        return 0

    if not 0 <= value <= MAX_TOKENS:
        raise TokenCountError("token count out of range")

    return value


def _token_counts(usage: dict) -> TokenCounts:
    creation = usage.get("cache_creation_input_tokens")

    if not isinstance(creation, int) or isinstance(creation, bool):
        # One cache-creation price (decision record 0007): the 5-minute and 1-hour writes are summed.
        split = usage.get("cache_creation")
        split = split if isinstance(split, dict) else {}
        creation = _count(split.get("ephemeral_5m_input_tokens")) + _count(split.get("ephemeral_1h_input_tokens"))

    return TokenCounts(
        _count(usage.get("input_tokens")),
        _count(usage.get("output_tokens")),
        _count(creation),
        _count(usage.get("cache_read_input_tokens")),
    )


def parse_timestamp_ms(value: object) -> int | None:
    """Milliseconds since the epoch of an ISO 8601 timestamp with a zone, or None."""
    match = TIMESTAMP.fullmatch(value) if isinstance(value, str) else None

    if not match:
        return None

    base, fraction, zone = match.groups()
    zone = "+00:00" if zone == "Z" else zone

    try:
        moment = datetime.datetime.fromisoformat(f"{base}.{(fraction or '0').ljust(6, '0')}{zone}")
    except ValueError:
        return None

    return int(moment.timestamp() * 1000)


def _usage_of(event: dict) -> MessageUsage | None:
    message = event.get("message")

    if event.get("type") != "assistant" or not isinstance(message, dict):
        return None

    message_id, usage, model = message.get("id"), message.get("usage"), message.get("model")

    if not isinstance(message_id, str) or not MESSAGE_ID.fullmatch(message_id) or not isinstance(usage, dict):
        return None

    return MessageUsage(message_id, model if isinstance(model, str) and MODEL.fullmatch(model) else None, _token_counts(usage))


def _event_of(event: dict) -> Event | None:
    at_ms = parse_timestamp_ms(event.get("timestamp"))

    if event.get("type") not in TIMED_TYPES or at_ms is None:
        return None

    decision = event.get("permissionDecision")
    source = decision.get("source") if isinstance(decision, dict) else None
    human = event.get("type") == "user" and isinstance(source, str) and source.startswith(HUMAN_SOURCE_PREFIX)

    return Event(at_ms, human)


def _safety_problem(path: Path, root: Path) -> str | None:
    """Why <path> must not be opened: a link, not a regular file, or outside <root> once resolved."""
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return "missing"
    except OSError:
        return "not_regular"

    if stat.S_ISLNK(info.st_mode):
        return "symlink"

    if not stat.S_ISREG(info.st_mode):
        return "not_regular"

    resolved = Path(os.path.realpath(path))

    if resolved != path.absolute() or not resolved.is_relative_to(root):
        return "outside_root"

    return None


def _open_safely(path: Path, root: Path):
    """A binary file object for <path>, or the problem that prevents opening it."""
    problem = _safety_problem(path, root)

    if problem:
        return None, problem

    try:
        handle = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except OSError:
        return None, "not_regular"

    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)

        return None, "not_regular"

    return os.fdopen(handle, "rb"), None


def _bounded_lines(stream: BinaryIO) -> Iterator[bytes | None]:
    """The lines of <stream>, each at most MAX_LINE_BYTES; None in place of a longer line, which is
    skipped up to its newline without being kept in memory."""
    limit = MAX_LINE_BYTES

    while True:
        raw = stream.readline(limit + 1)

        if not raw:
            return

        if len(raw) <= limit or raw.endswith(b"\n"):
            yield raw
            continue

        while raw and not raw.endswith(b"\n"):
            raw = stream.readline(limit)

        yield None


def _opening(event: dict, pattern: re.Pattern, is_first: bool) -> tuple[str, ...] | None:
    """The groups of the line of a user message that opens an invocation: the first line of the transcript's
    first user message, or one of the first two lines of a resume follow-up."""
    origin, message = event.get("origin"), event.get("message")
    is_follow_up = event.get("isMeta") is True and isinstance(origin, dict) and origin.get("kind") == FOLLOW_UP_ORIGIN
    content = message.get("content") if isinstance(message, dict) else None

    if not isinstance(content, str) or not (is_first or is_follow_up):
        return None

    limit = 1 if is_first else FOLLOW_UP_LINES
    matches = (pattern.fullmatch(line) for line in content.split("\n", limit)[:limit])
    match = next(filter(None, matches), None)

    return match.groups() if match else None


@dataclass
class _Collector:
    """What the lines of one transcript add up to; without <pattern> everything is in segment 0. A skipped line
    may have been the first user message, so no later one takes its place."""

    pattern: re.Pattern | None
    messages: dict[str, MessageUsage] = field(default_factory=dict)
    events: list[Event] = field(default_factory=list)
    problems: set[str] = field(default_factory=set)
    openings: list[tuple[str, ...]] = field(default_factory=list)
    gaps: int = 0
    first_user_passed: bool = False

    def add_line(self, raw: bytes | None) -> None:
        if raw is None:
            self._skip("malformed")

            return

        if not raw.strip():
            return

        try:
            event = json.loads(raw.decode("utf-8", errors="replace"))
        except JSON_ERRORS:
            self._skip("malformed" if raw.endswith(b"\n") else "truncated")

            return

        if not isinstance(event, dict):
            self._skip("malformed")

            return

        self._add_event(event)

    def _skip(self, problem: str) -> None:
        self.problems.add(problem)
        self.first_user_passed = True

    def _add_event(self, event: dict) -> None:
        try:
            usage = _usage_of(event)
        except TokenCountError:
            self.problems.add("malformed")

            return

        self._add_opening(event)

        if usage is not None:
            first = self.messages.get(usage.message_id)
            segment = first.segment if first else len(self.openings)
            self.messages[usage.message_id] = replace(usage, segment=segment)

        timed = _event_of(event)

        if timed is not None:
            self.events.append(replace(timed, segment=len(self.openings)))

        self.gaps += _has_gap(event, usage, timed)

    def _add_opening(self, event: dict) -> None:
        if self.pattern is None or event.get("type") != "user":
            return

        groups = _opening(event, self.pattern, is_first=not self.first_user_passed)
        self.first_user_passed = True

        if groups is not None:
            self.openings.append(groups)

    def transcript(self) -> Transcript:
        return Transcript(tuple(self.messages.values()), tuple(self.events), tuple(sorted(self.problems)),
                          tuple(self.openings), self.gaps)


def _has_gap(event: dict, usage: MessageUsage | None, timed: Event | None) -> bool:
    if event.get("type") not in TIMED_TYPES:
        return False

    message = event.get("message")
    has_usage = event.get("type") == "assistant" and isinstance(message, dict) and isinstance(message.get("usage"), dict)

    return timed is None or (has_usage and usage is None)


def read_transcript(path: Path, root: Path, opening: re.Pattern | None = None, max_bytes: int | None = None) -> Transcript:
    """Messages deduplicated by `message.id` (the last line of each id wins, since one response is
    split into one line per content block that repeats the usage) and timed events. <root> is the
    resolved directory the file must be inside. Malformed lines are skipped and recorded. With
    <opening>, the lines that fully match it split the transcript into segments; a file larger than
    <max_bytes> is not read."""
    stream, problem = _open_safely(path, root)

    if stream is None:
        return Transcript(problems=(problem,))

    collector = _Collector(opening)

    with stream:
        if max_bytes is not None and os.fstat(stream.fileno()).st_size > max_bytes:
            return Transcript(problems=("too_large",))

        for raw in _bounded_lines(stream):
            collector.add_line(raw)

    return collector.transcript()


def read_subagent_role(meta_path: Path, root: Path) -> tuple[str, str | None]:
    """The role named by `agentType` in a subagent's meta file (anything outside the taxonomy is
    `other`), and `meta_missing` when the file cannot be read safely."""
    stream, problem = _open_safely(meta_path, root)

    if stream is None:
        return role_of(None), "meta_missing"

    with stream:
        data = stream.read(META_MAX_BYTES + 1)

    try:
        meta = json.loads(data.decode("utf-8")) if len(data) <= META_MAX_BYTES else None
    except JSON_ERRORS:
        meta = None

    if not isinstance(meta, dict):
        return role_of(None), "meta_missing"

    return role_of(meta.get("agentType")), None


def split_ms(events: Sequence[Event], idle_cap_ms: int = DEFAULT_IDLE_CAP_MS, honor_human_wait: bool = True) -> TimeSplit:
    """The intervals between consecutive events as active time, human wait and idle time: with
    <honor_human_wait>, a whole interval that ends in a tool result a person approved is human wait; any
    other whole interval longer than <idle_cap_ms> is idle."""
    ordered = sorted(events, key=lambda event: event.at_ms)
    active = human_wait = idle = 0

    for previous, current in zip(ordered, ordered[1:]):
        interval = current.at_ms - previous.at_ms

        if honor_human_wait and current.ends_human_wait:
            human_wait += interval
        elif interval > idle_cap_ms:
            idle += interval
        else:
            active += interval

    return TimeSplit(active, human_wait, idle)


def active_ms(events: Sequence[Event], idle_cap_ms: int = DEFAULT_IDLE_CAP_MS, honor_human_wait: bool = True) -> int:
    """Sum of the intervals between consecutive events, leaving out the intervals longer than
    <idle_cap_ms> and, with <honor_human_wait>, those that end in a tool result a person approved
    (issue #76). The benchmark has no person in the loop and passes False."""
    return split_ms(events, idle_cap_ms, honor_human_wait).active


def _real_dir(directory: Path, root: Path) -> bool:
    """Whether <directory> is a directory inside <root> reached without any link."""
    return directory.is_dir() and Path(os.path.realpath(directory)) == directory.absolute() and directory.is_relative_to(root)


def _sorted_names(directory: Path) -> list[str]:
    try:
        return sorted(path.name for path in directory.iterdir())
    except OSError:
        return []


def read_session(projects: Path, session_id: str) -> Session:
    """The main transcript of <session_id> and its subagents, from the resolved <projects> directory
    (`<config dir>/projects`). A session that is not found gives a main transcript marked `missing`."""
    if not SESSION_ID.fullmatch(session_id):
        return Session(Transcript(problems=("missing",)))

    if not _real_dir(projects, projects):
        return Session(Transcript(problems=("outside_root" if os.path.lexists(projects) else "missing",)))

    for project in (projects / name for name in _sorted_names(projects)):
        main_path = project / f"{session_id}.jsonl"

        if not _real_dir(project, projects) or not os.path.lexists(main_path):
            continue

        subagents = []
        directory = project / session_id / "subagents"
        names = _sorted_names(directory) if _real_dir(directory, projects) else []

        for name in names:
            if SUBAGENT_FILE.fullmatch(name):
                role, problem = read_subagent_role(directory / name.replace(".jsonl", ".meta.json"), projects)
                subagents.append(Subagent(role, read_transcript(directory / name, projects), (problem,) if problem else ()))

        return Session(read_transcript(main_path, projects), tuple(subagents))

    return Session(Transcript(problems=("missing",)))

