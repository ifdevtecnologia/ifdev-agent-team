"""The v1 reader rules: from the blocks of one issue to its kept records and what follows from them.

The rules are the "Readers" section of core/skills/process-metrics/references/records-v1.md.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import NamedTuple

from pm_records import DEV_UNIT, ESTIMATORS, STORY_POINTS, Record, is_header_line, parse_line

MARKER = "<!-- process-metrics v1 -->"
FENCE = "```"
OPENING = FENCE + "jsonl"
BLANK = " \t\r"
COMMENT = "comment"
LOCAL = "local"
BOARD = "board"
TRANSITION = "transition"
PLANNED = "planned"
UNPLANNED = "unplanned"
PLANNED_NOT_RUN = "planned_not_run"
APPLIED = "applied"
DOING = ("Doing", "doing")
TO_HOMOLOGATION = ("To Homologation", "to_homologation")
# The records a planning block holds besides its header.
PLANNING_RECORDS = ("estimate", "points", "story_points")
# Scale positions of the highest and the lowest vote further apart than this make a wide vote, decided by the highest.
WIDE_SPREAD = 2
# The voter who breaks a tie; its vote in a planning block says it ran.
ARCHITECT = "architect"


@dataclass(frozen=True)
class Block:
    """The lines of one published block and where they come from; a local block has no login and no time."""

    lines: tuple[str, ...]
    source: str
    order: int
    created_at: str = ""
    login: str | None = None
    edited: bool = False


@dataclass
class KeptBlock:
    block: Block
    header: Record
    records: list[Record] = field(default_factory=list)
    # Ids of the finding lines of this block that were rejected or repeated.
    dropped_ids: set[str] = field(default_factory=set)
    rejected: int = 0


@dataclass
class IssueRecords:
    planning: KeptBlock | None = None
    cycles: list[KeptBlock] = field(default_factory=list)
    blocks_duplicate: int = 0
    blocks_conflict: int = 0
    # Lines of blocks whose header is invalid or missing.
    headerless_lines: int = 0
    invalid_findings: int = 0
    invalid_resolutions: int = 0

    @property
    def kept(self) -> list[KeptBlock]:
        return ([self.planning] if self.planning else []) + self.cycles

    @property
    def valid(self) -> int:
        return sum(len(kept.records) for kept in self.kept)

    @property
    def rejected_in_kept(self) -> int:
        return sum(kept.rejected for kept in self.kept) + self.invalid_findings + self.invalid_resolutions

    @property
    def rejected(self) -> int:
        return self.rejected_in_kept + self.headerless_lines

    @property
    def coverage(self) -> float | None:
        """Valid share of the record lines of the kept blocks, headers excluded; None without any line."""
        total = self.valid + self.rejected_in_kept

        return self.valid / total if total else None

    def of_type(self, rec: str) -> list[Record]:
        """The kept records of one type, in cycle order and then line order."""
        return [record for kept in self.kept for record in kept.records if record["rec"] == rec]


@dataclass(frozen=True)
class BoardEvent:
    """<project> is the node id of the board, unique on GitHub; None when the token cannot see it."""

    at: str
    status: str
    project: str | None


class Moment(NamedTuple):
    """A time of the issue and whether the board or a transition gave it."""

    at: str | None = None
    source: str | None = None


@dataclass(frozen=True)
class LabelEvent:
    at: str
    added: bool


def non_blank_lines(text: str) -> list[str]:
    """Lines split on LF only, as other separators (U+2028, form feed) are content of the line."""
    return [line for line in text.replace("\r\n", "\n").split("\n") if line.strip(BLANK)]


def comment_lines(body: str) -> list[str] | None:
    """The record lines of a marker comment in the exact published layout; None in any other layout."""
    lines = body.replace("\r\n", "\n").rstrip().split("\n")

    if len(lines) < 4 or lines[0] != MARKER or lines[1] != OPENING or lines[-1] != FENCE:
        return None

    inner = lines[2:-1]

    # A fence inside would end the block earlier, so the rest would be prose or a second block.
    if any(line.lstrip().startswith(FENCE) for line in inner):
        return None

    return [line for line in inner if line.strip(BLANK)] or None


def local_blocks(text: str) -> list[Block]:
    """The blocks of a local file, each starting at its header; lines before the first header form one
    headerless block."""
    groups: list[list[str]] = []

    for line in non_blank_lines(text):
        if is_header_line(line) or not groups:
            groups.append([])

        groups[-1].append(line)

    return [Block(tuple(lines), LOCAL, order) for order, lines in enumerate(groups)]


def precedence(block: Block) -> tuple[bool, str, int]:
    """Comments before local blocks; comments by creation time, then comment ID; local blocks in file order."""
    return (block.source != COMMENT, block.created_at, block.order)


def _header(block: Block) -> Record | None:
    first = parse_line(block.lines[0])

    return first.record if first.valid and first.record["rec"] == "block" else None


def _misplaced(header: Record, record: Record) -> bool:
    if header["kind"] == "planning":
        return record["rec"] not in PLANNING_RECORDS

    if record["rec"] in ("block", "estimate_blocked", *PLANNING_RECORDS):
        return True

    return record.get("cycle", header["cycle"]) != header["cycle"]


def _keep(block: Block, header: Record) -> KeptBlock:
    kept = KeptBlock(block, header)

    for text in block.lines[1:]:
        line = parse_line(text)

        if line.valid and not _misplaced(header, line.record):
            kept.records.append(line.record)
            continue

        kept.rejected += 1
        _note_dropped_finding(kept, line.record)

    return kept


def _note_dropped_finding(kept: KeptBlock, record: Record) -> None:
    finding_id = record.get("id")

    if record.get("rec") == "finding" and isinstance(finding_id, str):
        kept.dropped_ids.add(finding_id)


def _apply_finding_rules(issue: IssueRecords) -> None:
    """Drops repeated findings (lowest cycle, then line order, wins), then the resolutions that have no valid
    finding so far or whose own block holds only rejected or repeated lines for that id."""
    known: set[str] = set()

    for kept in issue.cycles:
        valid_here: set[str] = set()
        records = []

        for record in kept.records:
            if record["rec"] == "finding" and record["id"] in known:
                issue.invalid_findings += 1
                kept.dropped_ids.add(record["id"])
                continue

            if record["rec"] == "finding":
                known.add(record["id"])
                valid_here.add(record["id"])

            records.append(record)

        orphaned = kept.dropped_ids - valid_here
        kept.records = [
            record for record in records
            if record["rec"] != "resolution" or (record["id"] in known and record["id"] not in orphaned)
        ]
        issue.invalid_resolutions += len(records) - len(kept.records)


def read_blocks(blocks: Iterable[Block]) -> IssueRecords:
    """The kept records of one issue: one block per header, the first in reader precedence."""
    issue = IssueRecords()
    kept: dict[tuple, KeptBlock] = {}

    for block in sorted(blocks, key=precedence):
        header = _header(block)

        if header is None:
            issue.headerless_lines += len(block.lines)
            continue

        key = (header["kind"], header.get("cycle"))
        first = kept.get(key)

        if first is None:
            kept[key] = _keep(block, header)
            continue

        issue.blocks_duplicate += 1

        if block.login is not None and block.login != first.block.login:
            issue.blocks_conflict += 1

    issue.planning = kept.pop(("planning", None), None)
    issue.cycles = [kept[key] for key in sorted(kept)]
    _apply_finding_rules(issue)

    if issue.planning is not None:
        _apply_story_points_rule(issue.planning)

    return issue


def _apply_story_points_rule(planning: KeptBlock) -> None:
    """Keeps the first `story_points` of the planning block only when its votes allow it; a later one, or one the
    votes do not allow, is rejected."""
    found = votes(planning.records)
    allowed = allowed_story_points(list(found.values()), ARCHITECT in found)
    first = True
    records = []

    for record in planning.records:
        if record["rec"] == "story_points":
            keep = first and (record["points"], record["basis"]) in allowed
            first = False

            if not keep:
                planning.rejected += 1
                continue

        records.append(record)

    planning.records = records


def votes(records: Iterable[Record]) -> dict[str, int]:
    """{role: points} of the `points` records: a repeated role keeps its first vote."""
    found: dict[str, int] = {}

    for record in records:
        if record["rec"] == "points":
            found.setdefault(record["role"], record["points"])

    return found


def allowed_story_points(final_votes: Sequence[int], architect_voted: bool) -> set[tuple[int, str]]:
    """The (points, basis) pairs that the final votes of the estimation step allow (the estimation guide): the highest
    for a wide vote; otherwise the median, or, for an even count with different middle values, either middle chosen by
    the architect when it voted, or the higher one when it did not. Nothing without a vote."""
    if not final_votes:
        return set()

    ordered = sorted(final_votes)
    lowest, highest = ordered[0], ordered[-1]

    if STORY_POINTS.index(highest) - STORY_POINTS.index(lowest) > WIDE_SPREAD:
        return {(highest, "highest")}

    lower, upper = ordered[(len(ordered) - 1) // 2], ordered[len(ordered) // 2]

    if lower == upper:
        return {(lower, "median")}

    if architect_voted:
        return {(lower, ARCHITECT), (upper, ARCHITECT)}

    return {(upper, "upper_middle")}


def story_points(issue: IssueRecords) -> int | None:
    """The task's story points from its planning block; None without a planning block or an accepted `story_points`."""
    accepted = issue.planning.records if issue.planning else []

    return next((record["points"] for record in accepted if record["rec"] == "story_points"), None)


def estimates(issue: IssueRecords) -> dict[str, Record]:
    """The planning estimates by role: a repeated role keeps its first estimate."""
    found: dict[str, Record] = {}

    for record in issue.of_type("estimate"):
        found.setdefault(record["role"], record)

    return found


def matching_roles(role: str, estimated: Iterable[str]) -> frozenset:
    """The roles whose invocations match <role>'s estimate: dev and devops are one unit unless both were
    estimated."""
    if role in DEV_UNIT and not DEV_UNIT <= set(estimated):
        return DEV_UNIT

    return frozenset((role,))


def planned_value(role: str, estimated: Iterable[str]) -> str | None:
    """`planned` or `unplanned` for a role that ran; None for a role that is never estimated."""
    if role not in ESTIMATORS:
        return None

    estimated = set(estimated)

    return PLANNED if matching_roles(role, estimated) & estimated else UNPLANNED


def not_run(estimated: Iterable[str], ran: Iterable[str]) -> set[str]:
    estimated, ran = set(estimated), set(ran)

    return {role for role in estimated if not matching_roles(role, estimated) & ran}


def board_events(events: Sequence[BoardEvent], project: str | None) -> list[BoardEvent]:
    """The events of the configured project; without one, all of them only when they name the same project."""
    if project is not None:
        return [event for event in events if event.project == project]

    projects = {event.project for event in events}

    return list(events) if len(projects) == 1 and None not in projects else []


def first_doing(events: Sequence[BoardEvent], issue: IssueRecords) -> Moment:
    return _first_move(DOING, events, issue)


def first_to_homologation(events: Sequence[BoardEvent], issue: IssueRecords) -> Moment:
    return _first_move(TO_HOMOLOGATION, events, issue)


def _first_move(names: tuple[str, str], events: Sequence[BoardEvent], issue: IssueRecords) -> Moment:
    """The earliest event of the board; without one, the earliest transition (lowest cycle, then `at`)."""
    board, status = names
    moments = [event.at for event in events if event.status == board]

    if moments:
        return Moment(min(moments), BOARD)

    return _transition_at(issue.cycles, status, min)


def last_to_homologation(events: Sequence[BoardEvent], issue: IssueRecords) -> Moment:
    """The latest To Homologation event of the board; without one, the latest transition (highest cycle first)."""
    board, status = TO_HOMOLOGATION
    moments = [event.at for event in events if event.status == board]

    if moments:
        return Moment(max(moments), BOARD)

    return _transition_at(reversed(issue.cycles), status, max)


def _transition_at(cycles: Iterable[KeptBlock], status: str, choose) -> Moment:
    for kept in cycles:
        moments = [
            record["at"] for record in kept.records if record["rec"] == TRANSITION and record["status"] == status
        ]

        if moments:
            return Moment(choose(moments), TRANSITION)

    return Moment()


def cycle_ends(issue: IssueRecords) -> dict[int, str | None]:
    """{cycle header: the latest transition of its block}; None for a block without one."""
    return {
        kept.header["cycle"]: max((record["at"] for record in kept.records if record["rec"] == TRANSITION), default=None)
        for kept in issue.cycles
    }


def cycle_at(ends: Mapping[int, str | None], moment: str | None) -> int | None:
    """The first cycle that ends after <moment>, given in seconds as the records are; None when the blocks do not
    tell. An issue whose only block is a first cycle without a transition has only that cycle."""
    if ends == {1: None}:
        return 1

    known = [end for _, end in sorted(ends.items()) if end is not None]

    if moment is None or known != sorted(set(known)):
        return None

    for cycle in range(1, len(ends) + 1):
        end = ends.get(cycle)

        if end is None:
            return None

        if moment < end:
            return cycle

    return None


def estimated_before(planning_created_at: str | None, doing_at: str | None) -> bool | None:
    """False when the planning comment was created after the move to Doing; None when it cannot be told."""
    if planning_created_at is None or doing_at is None:
        return None

    return planning_created_at <= doing_at


def has_label(events: Iterable[LabelEvent]) -> bool:
    """Whether the last event of one label added it; with two in the same second, the one that added it counts,
    which keeps a `scope-change` issue out of the estimate efficiencies and an escaped defect counted."""
    last = max(events, key=lambda event: (event.at, event.added), default=None)

    return last is not None and last.added


def _block_resolutions(kept: KeptBlock) -> dict[str, Record]:
    """The resolutions of one block: the first for each id wins."""
    found: dict[str, Record] = {}

    for record in kept.records:
        if record["rec"] == "resolution":
            found.setdefault(record["id"], record)

    return found


def final_resolutions(issue: IssueRecords) -> dict[str, Record]:
    """{finding id: its resolution record}: across blocks the highest cycle wins."""
    final: dict[str, Record] = {}

    for kept in issue.cycles:
        final.update(_block_resolutions(kept))

    return final


def recurrent_findings(issue: IssueRecords) -> dict[str, str]:
    """{finding id: root cause key} of the test bugs raised again in a cycle after one where the latest
    resolution among the findings of their key was `applied`."""
    recurrent: dict[str, str] = {}
    key_of: dict[str, str] = {}
    latest: dict[str, str] = {}

    for kept in issue.cycles:
        keys = {
            record["id"]: record["root_cause_key"]
            for record in kept.records
            if record["rec"] == "finding" and record["test_bug"]
        }
        recurrent.update((finding, key) for finding, key in keys.items() if latest.get(key) == APPLIED)
        key_of.update(keys)
        latest.update(
            (key_of[finding], resolution["resolution"])
            for finding, resolution in _block_resolutions(kept).items()
            if finding in key_of
        )

    return recurrent
