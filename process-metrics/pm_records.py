"""The `process-metrics v1` line grammar: strict parsing of one record line.

The format is defined once, in core/skills/process-metrics/references/records-v1.md; a test holds
the vocabularies, bounds and fields below to it. A line is accepted as it is or rejected: nothing
is repaired, filled in or rounded.
"""

from __future__ import annotations

import datetime
import json
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, field

from pm_shared import ROLES

QA = "qa"
# The reviewer generated from the `dev` role (decision record 0011), a reviewer role like `reviewer`. The one generated
# from the `architect`, `architect-reviewer`, is in no list below: like `architecture-reviewer`, its verdict is `none`.
DEV_REVIEWER = "dev-reviewer"
REVIEWER_ROLES = (
    "reviewer",
    DEV_REVIEWER,
    "ux-reviewer",
    "security-reviewer",
    "api-reviewer",
    "privacy-reviewer",
    "db-reviewer",
    "performance-reviewer",
)
FINDING_ROLES = (QA, *REVIEWER_ROLES)
# The Dev role, held by dev or devops: one estimable unit.
DEV_UNIT = frozenset(("dev", "devops"))
ESTIMATORS = ("dev", "devops", *FINDING_ROLES)
# The roles that vote the story's points: the estimators and the architect, when it ran, who estimates no part of its own.
VOTERS = (*ESTIMATORS, "architect")
# The scale of story points; a story a role would size above it must be split (estimate_blocked too_large).
STORY_POINTS = (1, 2, 3, 5, 8, 13)
DELIVERY_VERDICTS = ("complete", "partial", "blocked")
REVIEW_VERDICTS = ("findings", "no_findings")
VERDICTS = {
    QA: ("ready", "ready_with_risks", "not_ready"),
    **dict.fromkeys(("dev", "devops", "tech-writer"), DELIVERY_VERDICTS),
    **dict.fromkeys(REVIEWER_ROLES, REVIEW_VERDICTS),
}
OTHER_VERDICTS = ("none",)
# The one field each kind of block header requires besides `kind`; the other kind's field is forbidden.
BLOCK_FIELDS = {"planning": "requested_by", "cycle": "cycle"}
FINDING_KINDS = ("defect", "improvement")
VOCABULARIES = {
    "role": ROLES,
    "status": (
        "backlog",
        "refinement",
        "to_do",
        "doing",
        "review",
        "to_tests",
        "testing",
        "to_homologation",
        "homologation",
        "to_deploy",
        "done",
        "canceled",
    ),
    "source": ("declared",),
    "severity": ("critical", "high", "medium", "low"),
    "class": ("main", "alternative", "exception", "scope_requirement", "scope_implementation"),
    "criterion_type": ("main", "alternative", "exception"),
    "evidence": ("failing_test", "failing_check", "reproduction"),
    "classified_by": (QA,),
    "resolution": ("applied", "deferred", "rejected", "open"),
    "reason": ("wrong", "out_of_scope", "not_worth"),
    "requested_by": ("po", "dev"),
    "assumption": ("assumes_existing_tests", "assumes_reuse", "assumes_checks_blocked", "assumes_unfamiliar_area"),
    "blocked_reason": ("missing_criteria", "ambiguous_criteria", "missing_decision", "missing_context", "too_large"),
    "basis": ("median", "highest", "architect", "upper_middle"),
}
# Inclusive bounds of the integer fields.
INTEGERS = {"cycle": (1, 1000), "checks_run": (0, 1000), "checks_blocked": (0, 1000), "estimate_tokens": (1, 100_000_000)}
# Decimal fields: more than 0, up to the inclusive maximum.
DECIMALS = {"estimate_min": 10080, "duration_min": 10080, "estimate_usd_eq": 10000}
PATTERNS = {
    "id": re.compile(r"F[1-9][0-9]{0,2}"),
    "criterion": re.compile(r"AC[1-9][0-9]{0,2}"),
    "root_cause_key": re.compile(r"RC[1-9][0-9]{0,2}"),
}
TIMESTAMP = re.compile(r"([0-9]{4})-([0-9]{2})-([0-9]{2})T([0-9]{2}):([0-9]{2}):([0-9]{2})Z")
# Longer than any integer within the bounds; avoids converting huge numbers.
MAX_INTEGER_DIGITS = 32
TEST_BUG_FIELDS = ("criterion", "criterion_type", "class", "evidence", "root_cause_key", "classified_by")
DECLARED_FIELDS = ("source", "duration_min")

Check = Callable[[object], bool]
Record = Mapping[str, object]


def is_timestamp(value: object) -> bool:
    """A UTC time written as YYYY-MM-DDTHH:MM:SSZ that exists in the calendar."""
    match = TIMESTAMP.fullmatch(value) if isinstance(value, str) else None

    if match is None:
        return False

    try:
        datetime.datetime(*(int(part) for part in match.groups()))
    except ValueError:
        return False

    return True


def _one_of(values: tuple[str, ...]) -> Check:
    return lambda value: isinstance(value, str) and value in values


def _matches(pattern: re.Pattern) -> Check:
    return lambda value: isinstance(value, str) and pattern.fullmatch(value) is not None


def _integer(minimum: int, maximum: int) -> Check:
    return lambda value: isinstance(value, int) and not isinstance(value, bool) and minimum <= value <= maximum


def _decimal(maximum: int) -> Check:
    return lambda value: isinstance(value, (int, float)) and not isinstance(value, bool) and 0 < value <= maximum


def _is_bool(value: object) -> bool:
    return isinstance(value, bool)


def _story_points(value: object) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value in STORY_POINTS


CHECKS: dict[str, Check] = {
    **{name: _one_of(values) for name, values in VOCABULARIES.items()},
    **{name: _integer(*bounds) for name, bounds in INTEGERS.items()},
    **{name: _decimal(maximum) for name, maximum in DECIMALS.items()},
    **{name: _matches(pattern) for name, pattern in PATTERNS.items()},
    "at": is_timestamp,
    "dev_by_main": _is_bool,
    "test_bug": _is_bool,
    "points": _story_points,
    # Narrowed by role or record type in the conditional rules below.
    "verdict": lambda value: isinstance(value, str),
    "kind": lambda value: isinstance(value, str),
}


def _block_rule(record: Record) -> bool:
    expected = BLOCK_FIELDS.get(str(record["kind"]))

    return expected is not None and set(record) == {"rec", "kind", expected}


def _invocation_rule(record: Record) -> bool:
    declared = [name for name in DECLARED_FIELDS if name in record]

    if record["verdict"] not in VERDICTS.get(str(record["role"]), OTHER_VERDICTS):
        return False

    if not record["dev_by_main"]:
        return not declared

    return record["role"] == "dev" and len(declared) == len(DECLARED_FIELDS)


def _estimator_rule(record: Record) -> bool:
    return record["role"] in ESTIMATORS


def _voter_rule(record: Record) -> bool:
    return record["role"] in VOTERS


def _finding_rule(record: Record) -> bool:
    if record["role"] not in FINDING_ROLES or record["kind"] not in FINDING_KINDS:
        return False

    if not record["test_bug"]:
        return not any(name in record for name in TEST_BUG_FIELDS)

    if record["role"] != QA or record["kind"] != "defect":
        return False

    if not all(name in record for name in ("class", "evidence", "root_cause_key")):
        return False

    if "criterion" not in record:
        return "classified_by" in record and "criterion_type" not in record

    return ("criterion_type" in record) != ("classified_by" in record)


def _resolution_rule(record: Record) -> bool:
    return (record["resolution"] == "rejected") == ("reason" in record)


def _no_rule(_record: Record) -> bool:
    return True


@dataclass(frozen=True)
class Spec:
    required: tuple[str, ...]
    optional: tuple[str, ...]
    rule: Callable[[Record], bool]


SPECS = {
    "block": Spec(("kind",), ("cycle", "requested_by"), _block_rule),
    "invocation": Spec(
        ("role", "cycle", "verdict", "checks_run", "checks_blocked", "dev_by_main"), DECLARED_FIELDS, _invocation_rule
    ),
    "transition": Spec(("status", "at"), (), _no_rule),
    "estimate": Spec(("role", "estimate_min", "estimate_usd_eq", "estimate_tokens"), ("assumption",), _estimator_rule),
    "estimate_blocked": Spec(("role", "blocked_reason"), (), _voter_rule),
    "points": Spec(("role", "points"), (), _voter_rule),
    "story_points": Spec(("points", "basis"), (), _no_rule),
    "finding": Spec(("role", "cycle", "id", "kind", "severity", "test_bug"), TEST_BUG_FIELDS, _finding_rule),
    "resolution": Spec(("id", "resolution"), ("reason",), _resolution_rule),
}


def is_valid(record: Record) -> bool:
    """Whether a decoded JSON object follows every v1 rule of its record type."""
    rec = record.get("rec")
    spec = SPECS.get(rec) if isinstance(rec, str) else None

    if spec is None:
        return False

    names = set(record) - {"rec"}
    required = set(spec.required)

    if not required <= names or not names <= required | set(spec.optional):
        return False

    return all(CHECKS[name](record[name]) for name in names) and spec.rule(record)


@dataclass(frozen=True)
class Line:
    """One line of a block; <record> is empty when the line is not a strict JSON object."""

    valid: bool
    record: Record = field(default_factory=dict)


def _unique_pairs(pairs: list[tuple[str, object]]) -> dict[str, object]:
    found = dict(pairs)

    if len(found) != len(pairs):
        raise ValueError("duplicate key")

    return found


def _refuse_constant(_name: str) -> None:
    raise ValueError("non-standard number")


def _bounded_int(text: str) -> int:
    if len(text) > MAX_INTEGER_DIGITS:
        raise ValueError("oversized number")

    return int(text)


def strict_json(text: str) -> object:
    """Standard JSON without duplicate keys, NaN, Infinity or oversized integers; raises ValueError, whose
    message callers never show."""
    try:
        return json.loads(
            text, object_pairs_hook=_unique_pairs, parse_constant=_refuse_constant, parse_int=_bounded_int
        )
    except RecursionError:
        raise ValueError("nested too deeply") from None


def parse_line(text: str) -> Line:
    if "\\" in text:
        return Line(False)

    try:
        record = strict_json(text)
    except ValueError:
        return Line(False)

    if not isinstance(record, dict):
        return Line(False)

    return Line(is_valid(record), record)


def is_header_line(text: str) -> bool:
    """Whether a local file line starts a block. A line that cannot be parsed counts as a header when it holds
    the header's `"block"` value, so that the lines after a broken header never join the block before it."""
    line = parse_line(text)

    return line.record.get("rec") == "block" if line.record else '"block"' in text
