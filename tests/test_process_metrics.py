"""Content tests for the process-metrics instrument (issue #77, decision record 0006).

The skill's v1 reference is the single schema source: its examples must follow the rules it states,
its record table must match the checker below, and the marker, the mode lines and the always-loaded
sentences must stay identical wherever they appear. Only repository files are read; nothing is installed.
"""

from __future__ import annotations

import json
import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SKILL = "core/skills/process-metrics/SKILL.md"
REFERENCE = "core/skills/process-metrics/references/records-v1.md"
GUIDE = "core/skills/process-metrics/references/findings.md"
ESTIMATION = "core/skills/process-metrics/references/estimation.md"
DOC = "docs/process-metrics.md"
MARKER = "<!-- process-metrics v1 -->"
MODES = ("process-metrics: on", "process-metrics: local", "process-metrics: off")
LOCAL_NEVER_POSTS = "nothing is posted on the issue"
FIRST_LINE = re.compile(r"^issue [a-z0-9-]{1,32}#[1-9][0-9]* phase=(estimate|execute)$")
INSTRUCTIONS_SENTENCE = (
    "**Process metrics.** On a task tracked by an issue, follow the `process-metrics` skill, which records role runs "
    "and board moves; the project's instructions choose its mode with `process-metrics: on`, `local` or `off`, and "
    "without that line the skill asks the user first. If the skill is not installed, say so in the report and "
    "continue without it. With the mode `on` or `local`, its estimation step runs before the Dev."
)
GIT_WORKFLOW_BULLET = (
    "- When the `process-metrics` mode is `on`, the delivery authorization also covers posting its planning and cycle "
    "records as new comments in the skill's exact layout, marked `<!-- process-metrics v1 -->`, on the task's issue "
    "only, never editing or deleting earlier ones; without that authorization, propose them with the delivery. With "
    "the mode `on` or `local`, an issue the agent creates starts in To Do, and no item moves to Doing before the "
    "skill's planning block is recorded."
)

# The reviewers generated from a role's source (decision record 0011): records accept them before the toolkit installs
# them; `dev-reviewer` is a reviewer role, and `architect-reviewer` takes `none` like the other roles.
PAIRED_REVIEWERS = {"dev-reviewer", "architect-reviewer"}
# The reviewer family issue #157 retired: no longer an agent of the toolkit, but its records stay valid on reading.
RETIRED_ROLES = {"reviewer", "security-reviewer", "privacy-reviewer", "db-reviewer", "performance-reviewer",
                 "api-reviewer", "architecture-reviewer"}
ROLES = ({path.stem for path in (REPO_ROOT / "core/agents").glob("*.md")} | PAIRED_REVIEWERS | RETIRED_ROLES
         | {"main", "other"})
# A record example with a retired role teaches it for new records, unless the text that introduces it says this label.
HISTORICAL_EXAMPLE = "written before the reviewer family was retired"
RETIRED_ROLE_RECORD = re.compile(r'"role"\s*:\s*"(' + "|".join(sorted(RETIRED_ROLES)) + r')"')
STATUSES = {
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
}
REVIEWERS = {
    "reviewer",
    "dev-reviewer",
    "ux-reviewer",
    "security-reviewer",
    "api-reviewer",
    "privacy-reviewer",
    "db-reviewer",
    "performance-reviewer",
}
FINDING_ROLES = REVIEWERS | {"qa"}
# Roles that estimate their own part in the estimation step (issues #78 to #80).
ESTIMATORS = REVIEWERS | {"dev", "devops", "qa"}
# Roles that vote the story points (issue #112): the estimators and the architect, which estimates no part.
VOTERS = ESTIMATORS | {"architect"}
STORY_POINTS = (1, 2, 3, 5, 8, 13)
# The Dev role, held by dev or devops: one estimable unit.
DEV_UNIT = {"dev", "devops"}
TIMESTAMP = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
FINDING_ID = re.compile(r"^F[1-9][0-9]{0,2}$")
CRITERION = re.compile(r"^AC[1-9][0-9]{0,2}$")
ROOT_CAUSE_KEY = re.compile(r"^RC[1-9][0-9]{0,2}$")
# `kind` takes a different vocabulary for each record type that has it.
KINDS = {"block": {"planning", "cycle"}, "finding": {"defect", "improvement"}}
VOCABULARIES = {
    "severity": {"critical", "high", "medium", "low"},
    "class": {"main", "alternative", "exception", "scope_requirement", "scope_implementation"},
    "criterion_type": {"main", "alternative", "exception"},
    "evidence": {"failing_test", "failing_check", "reproduction"},
    "classified_by": {"qa"},
    "resolution": {"applied", "deferred", "rejected", "open"},
    "reason": {"wrong", "out_of_scope", "not_worth"},
    "requested_by": {"po", "dev"},
    "assumption": {"assumes_existing_tests", "assumes_reuse", "assumes_checks_blocked", "assumes_unfamiliar_area"},
    "blocked_reason": {"missing_criteria", "ambiguous_criteria", "missing_decision", "missing_context", "too_large"},
    "basis": {"median", "highest", "architect", "upper_middle"},
}
TEST_BUG_FIELDS = {"criterion", "criterion_type", "class", "evidence", "root_cause_key", "classified_by"}
# Required and optional keys per record type, besides `rec`; checked against the reference's table.
SCHEMA = {
    "block": ({"kind"}, {"cycle", "requested_by"}),
    "invocation": (
        {"role", "cycle", "verdict", "checks_run", "checks_blocked", "dev_by_main"},
        {"source", "duration_min"},
    ),
    "transition": ({"status", "at"}, set()),
    "estimate": ({"role", "estimate_min", "estimate_usd_eq", "estimate_tokens"}, {"assumption"}),
    "estimate_blocked": ({"role", "blocked_reason"}, set()),
    "finding": ({"role", "cycle", "id", "kind", "severity", "test_bug"}, TEST_BUG_FIELDS),
    "resolution": ({"id", "resolution"}, {"reason"}),
    "points": ({"role", "points"}, set()),
    "story_points": ({"points", "basis"}, set()),
}
# (integer only, minimum, inclusive maximum); the minimum is exclusive when it is 0 for a decimal field.
NUMBERS = {
    "cycle": (True, 1, 1000),
    "checks_run": (True, 0, 1000),
    "checks_blocked": (True, 0, 1000),
    "estimate_tokens": (True, 1, 100_000_000),
    "estimate_min": (False, 0, 10080),
    "duration_min": (False, 0, 10080),
    "estimate_usd_eq": (False, 0, 10000),
}
FENCE = re.compile(r"^```(?P<info>[^\n`]*)\n(?P<body>.*?)^```$", re.MULTILINE | re.DOTALL)
TABLE_ROW = re.compile(r"^\| `(?P<rec>[a-z_]+)` \| (?P<required>[^|]*) \| (?P<optional>[^|]*) \|", re.MULTILINE)


def read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def unlabelled_retired_examples(text: str) -> list[tuple[int, str]]:
    """(line number, role) of each record example that names a retired role while the prose line that introduces it,
    the nearest one above that is neither blank, a fence nor a record, lacks HISTORICAL_EXAMPLE."""
    lines = text.split("\n")
    found = []

    for number, line in enumerate(lines):
        match = RETIRED_ROLE_RECORD.search(line)

        if match is None:
            continue

        intro = next((above for above in reversed(lines[:number])
                      if above.strip() and not above.lstrip().startswith(("{", "```", "~~~"))), "")

        if HISTORICAL_EXAMPLE not in intro:
            found.append((number + 1, match.group(1)))

    return found


def fenced(text: str, *infos: str) -> list[str]:
    """Non-empty lines of the fenced blocks whose info string is one of infos."""
    return [
        line
        for block in FENCE.finditer(text)
        if block.group("info").strip() in infos
        for line in block.group("body").splitlines()
        if line.strip()
    ]


class DuplicateKeyError(ValueError):
    pass


def reject_duplicate_keys(pairs: list[tuple[str, object]]) -> dict:
    keys = [key for key, _ in pairs]
    if len(keys) != len(set(keys)):
        raise DuplicateKeyError("duplicate key")

    return dict(pairs)


def reject_constant(name: str) -> None:
    raise ValueError(f"non-standard number {name}")


def parse_line(line: str) -> tuple[dict | None, list[str]]:
    """A record and its violations of the v1 rules, as a careful reader would parse one line."""
    if "\\" in line:
        return None, ["backslash in line"]

    try:
        record = json.loads(line, object_pairs_hook=reject_duplicate_keys, parse_constant=reject_constant)
    except ValueError as error:
        return None, [f"not a JSON object without duplicate keys: {error}"]

    if not isinstance(record, dict):
        return None, ["not a JSON object"]

    return record, record_errors(record)


def verdicts(role: str) -> set[str]:
    if role == "qa":
        return {"ready", "ready_with_risks", "not_ready"}

    if role in {"dev", "devops", "tech-writer"}:
        return {"complete", "partial", "blocked"}

    if role in REVIEWERS:
        return {"findings", "no_findings"}

    return {"none"}


def number_error(key: str, value: object) -> str | None:
    integer, minimum, maximum = NUMBERS[key]
    if isinstance(value, bool) or not isinstance(value, int if integer else (int, float)):
        return f"{key} must be {'an integer' if integer else 'a number'}"

    too_low = value < minimum if integer or minimum else value <= 0
    if too_low or value > maximum:
        return f"{key} out of bounds"

    return None


def record_errors(record: dict) -> list[str]:
    """Violations of the v1 rules stated in the reference, for one parsed record."""
    rec = record.get("rec")
    if rec not in SCHEMA:
        return [f"unknown rec {rec!r}"]

    required, optional = SCHEMA[rec]
    keys = set(record) - {"rec"}
    errors = [f"missing {key}" for key in sorted(required - keys)]
    errors += [f"unknown key {key}" for key in sorted(keys - required - optional)]
    errors += value_errors(record)
    if rec == "block":
        errors += block_errors(record)
    elif rec == "invocation":
        errors += invocation_errors(record)
    elif rec == "estimate":
        errors += [] if record.get("role") in ESTIMATORS else [f"role {record.get('role')!r} does not estimate"]
    elif rec in {"estimate_blocked", "points"}:
        errors += [] if record.get("role") in VOTERS else [f"role {record.get('role')!r} does not vote"]
    elif rec == "finding":
        errors += finding_errors(record)
    elif rec == "resolution":
        errors += resolution_errors(record)

    return errors


def value_errors(record: dict) -> list[str]:
    """Rules shared by every record type: flat values, vocabularies, IDs, numbers and timestamps."""
    errors = []
    for key, value in record.items():
        if value is None or isinstance(value, (dict, list)):
            errors.append(f"{key} must be a flat, non-null value")
        elif isinstance(value, str) and (" " in value or "/" in value):
            errors.append(f"{key} holds free text or a path")

    errors += [error for key in NUMBERS if key in record for error in [number_error(key, record[key])] if error]
    timestamps = [key for key in ("at",) if key in record]
    errors += [f"{key} is not a UTC timestamp" for key in timestamps if not TIMESTAMP.match(str(record[key]))]
    checks = (
        ("role", lambda value: value in ROLES),
        ("status", lambda value: value in STATUSES),
        ("kind", lambda value: value in KINDS.get(record.get("rec"), set())),
        ("source", lambda value: value == "declared"),
        ("id", lambda value: bool(FINDING_ID.fullmatch(str(value)))),
        ("criterion", lambda value: bool(CRITERION.fullmatch(str(value)))),
        ("root_cause_key", lambda value: bool(ROOT_CAUSE_KEY.fullmatch(str(value)))),
        ("points", lambda value: type(value) is int and value in STORY_POINTS),
        *((key, lambda value, allowed=allowed: value in allowed) for key, allowed in VOCABULARIES.items()),
    )
    errors += [f"invalid {key} {record[key]!r}" for key, valid in checks if key in record and not valid(record[key])]

    return errors


def block_errors(record: dict) -> list[str]:
    errors = []

    if record.get("kind") == "cycle" and "cycle" not in record:
        errors.append("a cycle block needs its cycle")

    if record.get("kind") == "cycle" and "requested_by" in record:
        errors.append("requested_by applies only to a planning block")

    if record.get("kind") == "planning" and "cycle" in record:
        errors.append("a planning block has no cycle")

    if record.get("kind") == "planning" and "requested_by" not in record:
        errors.append("a planning block needs requested_by")

    return errors


def invocation_errors(record: dict) -> list[str]:
    errors = []
    if record.get("verdict") not in verdicts(record.get("role", "")):
        errors.append(f"verdict {record.get('verdict')!r} is not valid for role {record.get('role')!r}")

    if not isinstance(record.get("dev_by_main"), bool):
        errors.append("dev_by_main must be a boolean")

    declared = {"source", "duration_min"} & set(record)
    if record.get("dev_by_main") is not True:
        return errors + (["source and duration_min apply only when dev_by_main is true"] if declared else [])

    if record.get("role") != "dev":
        errors.append("dev_by_main is true only with role dev")

    if declared != {"source", "duration_min"}:
        errors.append("dev_by_main true needs source=declared and duration_min")

    return errors


def finding_errors(record: dict) -> list[str]:
    """Conditional rules of a finding: only reviewers and qa, and the test bug fields only on a test bug."""
    errors = [] if record.get("role") in FINDING_ROLES else [f"role {record.get('role')!r} cannot raise a finding"]

    if not isinstance(record.get("test_bug"), bool):
        return errors + ["test_bug must be a boolean"]

    present = TEST_BUG_FIELDS & set(record)

    if record["test_bug"] is False:
        return errors + [f"{key} applies only to a test bug" for key in sorted(present)]

    if record.get("role") != "qa":
        errors.append("only qa raises a test bug")

    if record.get("kind") != "defect":
        errors.append("a test bug is a defect")

    errors += [f"a test bug needs {key}" for key in ("class", "evidence", "root_cause_key") if key not in present]

    if len(present & {"criterion_type", "classified_by"}) != 1:
        errors.append("a test bug has exactly one of criterion_type and classified_by")

    if "criterion_type" in present and "criterion" not in present:
        errors.append("criterion_type copies the mark of a criterion")

    return errors


def resolution_errors(record: dict) -> list[str]:
    rejected = record.get("resolution") == "rejected"

    if rejected and "reason" not in record:
        return ["a rejected finding needs a reason"]

    if not rejected and "reason" in record:
        return ["reason applies only to a rejected finding"]

    return []


PLANNING_RECORDS = {"estimate", "points", "story_points"}


def misplaced(header: dict, record: dict) -> bool:
    """A planning block holds only estimates, votes and the story points, these appear only in a planning block, and
    a blocked estimate never appears in a published block."""
    if record.get("rec") == "estimate_blocked":
        return True

    return (header.get("kind") == "planning") != (record.get("rec") in PLANNING_RECORDS)


def block_layout_errors(lines: list[str]) -> list[str]:
    """A published block starts with its header, every invocation and finding carries the header's cycle, a
    planning block holds only estimates and a cycle block none, and resolutions appear only in a cycle block. A
    finding without a resolution leaves the block valid."""
    records = [parse_line(line)[0] or {} for line in lines]

    if not records or records[0].get("rec") != "block":
        return ["the first record is not a block header"]

    header, body = records[0], records[1:]
    errors = ["a second header inside the block" for record in body if record.get("rec") == "block"]
    errors += [
        f"{record['rec']} cycle differs from the header"
        for record in body
        if record.get("rec") in {"invocation", "finding"} and record.get("cycle") != header.get("cycle")
    ]
    errors += [
        f"a {record.get('rec')} in a {header.get('kind')} block"
        for record in body
        if record.get("rec") != "block" and misplaced(header, record)
    ]
    resolved = {record.get("id") for record in body if record.get("rec") == "resolution"}

    if resolved and header.get("kind") != "cycle":
        errors.append("a resolution outside a cycle block")

    return errors


# The records an estimation report may hold, in any order, by what the role was asked: an estimator's first round, a
# vote taken again, the architect's vote and the architect's choice in a tie (issue #112).
REPORTS = {
    "estimate": ({"estimate", "points"}, {"estimate_blocked"}),
    "revote": ({"points"},),
    "architect": ({"points"}, {"estimate_blocked"}),
    "tie": ({"story_points"},),
}


def estimation_report_errors(lines: list[str], started_role: str, asked: str = "estimate") -> list[str]:
    """The main agent's checks of an estimation report: an estimator gives its `estimate` and its `points` or only an
    `estimate_blocked`; a vote taken again only its `points`; the architect only its `points` or only an
    `estimate_blocked`, and in a tie only one `story_points`; each line once, by the role it started; never a header,
    an invocation or a finding."""
    parsed = [parse_line(line) for line in lines]
    records = [record or {} for record, _ in parsed]
    errors = [error for _, found in parsed for error in found]
    kinds = [record.get("rec") for record in records]

    if len(set(kinds)) != len(kinds) or set(kinds) not in REPORTS[asked]:
        return errors + [f"an estimation report never holds {sorted(map(str, kinds))} when asked for {asked}"]

    errors += [
        f"role {record.get('role')!r} differs from the started role {started_role!r}"
        for record in records
        if record.get("rec") != "story_points" and record.get("role") != started_role
    ]

    return errors


def planning_block(requested_by: str, estimates: list[str]) -> list[str]:
    """The planning block the main agent records once every requested role has an accepted estimate."""
    header = json.dumps({"rec": "block", "kind": "planning", "requested_by": requested_by}, separators=(",", ":"))

    return [header, *estimates]


def planning_status(kept: dict) -> dict[str, str] | str:
    """Reconstructed blocks -> {role: "unplanned" | "planned_not_run"} for the estimable roles that differ, or
    "no_planning" when the issue has no planning block. A dev invocation with dev_by_main counts as the Dev's run, and
    dev and devops are one unit: when only one of them has an estimate, an invocation of either matches it."""
    if ("planning", None) not in kept:
        return "no_planning"

    estimated = set(planned_estimates(kept))
    ran = {
        record["role"]
        for records in cycle_blocks(kept)
        for record in records
        if record["rec"] == "invocation" and record["role"] in ESTIMATORS
    }
    dev_estimates = estimated & DEV_UNIT

    if len(dev_estimates) == 1 and ran & DEV_UNIT:
        ran = (ran - DEV_UNIT) | dev_estimates
    status = dict.fromkeys(sorted(ran - estimated), "unplanned")
    status.update(dict.fromkeys(sorted(estimated - ran), "planned_not_run"))

    return status


def planned_estimates(kept: dict) -> dict[str, dict]:
    """The planning block's estimates by role: a repeated estimate for a role keeps the first."""
    found: dict[str, dict] = {}

    for record in kept.get(("planning", None), []):
        if record["rec"] == "estimate":
            found.setdefault(record["role"], record)

    return found


def earliest_doing(kept: dict) -> str | None:
    """The `at` of the issue's earliest doing transition: lowest cycle, then earliest `at`; None without one."""
    for records in cycle_blocks(kept):
        moments = sorted(record["at"] for record in records if record["rec"] == "transition" and record["status"] == "doing")

        if moments:
            return moments[0]

    return None


def first_doing(board_doing: list[str], kept: dict) -> str | None:
    """The first move to Doing: the board's earliest Doing event (`board_doing`, the times of those of the owner's
    project), and the earliest doing transition only without one."""
    return min(board_doing) if board_doing else earliest_doing(kept)


def estimated_late(planning_created_at: str | None, doing_at: str | None) -> bool | None:
    """True when the surviving planning comment was created after the first move to Doing; None when it cannot be
    told. A local block has no trustworthy creation time: it is not checked and the issue stays in the estimate
    efficiencies. Without a move to Doing the issue stays out of them."""
    if planning_created_at is None or doing_at is None:
        return None

    return planning_created_at > doing_at


def unpublished_resolutions(lines: list[str]) -> list[str]:
    """The main agent's duty when it publishes a cycle block: a resolution for every finding of that cycle."""
    records = [parse_line(line)[0] or {} for line in lines]
    resolved = {record.get("id") for record in records if record.get("rec") == "resolution"}

    return [record["id"] for record in records if record.get("rec") == "finding" and record.get("id") not in resolved]


def role_block_errors(lines: list[str], cites_earlier: bool = False) -> list[str]:
    """A role's own block: one invocation, then its new findings with the same role and cycle; roles never write
    resolutions or headers. A reviewer's verdict agrees with its lines: `findings` needs a new line or an earlier
    id cited in the report text (cites_earlier), `no_findings` has no line."""
    records = [parse_line(line)[0] or {} for line in lines]
    invocations = [record for record in records if record.get("rec") == "invocation"]

    if len(invocations) != 1:
        return ["a role block holds exactly one invocation"]

    invocation = invocations[0]
    findings = [record for record in records if record.get("rec") == "finding"]
    others = [record for record in records if record not in invocations + findings]
    errors = [f"a role never writes a {record.get('rec')}" for record in others]
    errors += [
        "a finding differs from the invocation's role or cycle"
        for record in findings
        if (record.get("role"), record.get("cycle")) != (invocation.get("role"), invocation.get("cycle"))
    ]
    verdict = invocation.get("verdict")

    if invocation.get("role") in REVIEWERS and (verdict == "findings") != bool(findings or cites_earlier):
        errors.append(f"verdict {verdict!r} disagrees with {len(findings)} new finding lines")

    return errors


def qa_key_errors(
    lines: list[str], next_free: int, criteria: set[str], latest: dict[str, str] | None = None,
) -> list[str]:
    """The main agent's checks of a qa block against its prompt: new root cause keys follow the next free key in
    order, a reused key's latest resolution before this cycle (`latest`, by key) is `applied`, and every criterion
    is a confirmed acceptance criterion. When the issue has confirmed numbered criteria, only a scope_requirement
    test bug for a missing criterion omits it."""
    errors = []
    latest = latest or {}
    new_keys = 0

    for record in (parse_line(line)[0] or {} for line in lines):
        if record.get("rec") != "finding" or record.get("test_bug") is not True:
            continue

        number = int(record["root_cause_key"][2:])

        if number == next_free + new_keys:
            new_keys += 1
        elif number > next_free + new_keys:
            errors.append(f"{record['root_cause_key']} skips the next free key")
        elif number < next_free and latest.get(record["root_cause_key"], "applied") != "applied":
            errors.append(f"{record['root_cause_key']} is reused without an applied resolution")

        if "criterion" in record and record["criterion"] not in criteria:
            errors.append(f"{record['criterion']} is not a confirmed acceptance criterion")

        if "criterion" not in record and criteria and record.get("class") != "scope_requirement":
            errors.append("a test bug omits its criterion although the issue has numbered criteria")

    return errors


def reader_order(sources: list[tuple[str, str, int, list[str]]]) -> list[list[str]]:
    """(source, created_at, comment id or file position, lines) -> blocks in reader precedence: comments
    before local blocks, comments by creation time then comment ID, local blocks in file order."""
    comments = sorted((entry for entry in sources if entry[0] == "comment"), key=lambda entry: (entry[1], entry[2]))
    local = sorted((entry for entry in sources if entry[0] == "local"), key=lambda entry: entry[2])

    return [entry[3] for entry in comments + local]


def local_file_blocks(text: str) -> list[list[str]]:
    """Blocks of a local file: each starts at a `block` header; blank lines are ignored."""
    blocks: list[list[str]] = []
    for line in filter(str.strip, text.splitlines()):
        if json.loads(line)["rec"] == "block":
            blocks.append([])

        blocks[-1].append(line)

    return blocks


def unique_blocks(blocks: list[list[str]], counts: dict[str, int]) -> dict[tuple[str, int | None], tuple]:
    """Blocks in reader precedence -> {(kind, cycle): (valid body records, ids of rejected finding lines)}; rejected
    lines and duplicate blocks are counted, and a block whose header is rejected is skipped."""
    unique: dict[tuple[str, int | None], tuple] = {}

    for lines in blocks:
        parsed = [parse_line(line) for line in lines]
        counts["rejected"] += sum(1 for _, errors in parsed if errors)
        records = [record for record, errors in parsed if not errors]
        rejected_ids = {
            str(record.get("id")) for record, errors in parsed if errors and record and record.get("rec") == "finding"
        }

        if not records or records[0]["rec"] != "block":
            continue

        header, *body = records
        key = (header["kind"], header.get("cycle"))

        if key in unique:
            counts["duplicates"] += 1
            continue

        placed = [record for record in body if not misplaced(header, record)]
        counts["rejected"] += len(body) - len(placed)
        unique[key] = (placed, rejected_ids)

    return unique


def reconstruct(blocks: list[list[str]]) -> tuple[dict, dict[str, int]]:
    """Blocks in reader precedence -> ({(kind, cycle): kept records} in cycle order, counts). A repeated finding id
    keeps the one in the lowest cycle, then the first in line order; a resolution is dropped when its id has no
    valid finding so far, or when its own block has finding lines for that id and all were rejected or dropped."""
    counts = dict.fromkeys(("duplicates", "rejected", "invalid_findings", "invalid_resolutions"), 0)
    unique = unique_blocks(blocks, counts)
    kept: dict[tuple[str, int | None], list[dict]] = {}
    known: set[str] = set()

    for key in sorted(unique, key=lambda key: (key[0] == "cycle", key[1] or 0)):
        body, rejected_ids = unique[key]
        valid_here: set[str] = set()
        dropped_here = set(rejected_ids)
        records = []

        for record in body:
            if record["rec"] == "finding" and record["id"] in known:
                counts["invalid_findings"] += 1
                dropped_here.add(record["id"])
                continue

            if record["rec"] == "finding":
                known.add(record["id"])
                valid_here.add(record["id"])

            records.append(record)

        orphaned = dropped_here - valid_here
        resolutions = [record for record in records if record["rec"] == "resolution"]
        invalid = [record for record in resolutions if record["id"] not in known or record["id"] in orphaned]
        counts["invalid_resolutions"] += len(invalid)
        kept[key] = [record for record in records if not any(record is other for other in invalid)]

    return kept, counts


def cycle_blocks(kept: dict) -> list[list[dict]]:
    return [kept[key] for key in sorted(key for key in kept if key[0] == "cycle")]


def block_resolutions(records: list[dict]) -> dict[str, str]:
    """The resolutions of one block: the first for each id wins."""
    found: dict[str, str] = {}

    for record in records:
        if record["rec"] == "resolution":
            found.setdefault(record["id"], record["resolution"])

    return found


def final_resolutions(kept: dict) -> dict[str, str]:
    """Reconstructed blocks -> {finding id: resolution}: across blocks the highest cycle wins."""
    final: dict[str, str] = {}

    for records in cycle_blocks(kept):
        final.update(block_resolutions(records))

    return final


def unresolved(kept: dict) -> set[str]:
    """Finding ids without a valid resolution; their blocks stay valid."""
    findings = {record["id"] for records in kept.values() for record in records if record["rec"] == "finding"}

    return findings - set(final_resolutions(kept))


def count_test_bugs(kept: dict) -> tuple[int, int]:
    """Reconstructed blocks -> (test bugs, recurrences): one test bug per distinct root cause key; a recurrence is a
    key with a new line in a cycle after one where the latest resolution among its findings was applied, counted
    once per key."""
    keys: set[str] = set()
    recurrences: set[str] = set()
    key_of: dict[str, str] = {}
    latest: dict[str, str] = {}

    for records in cycle_blocks(kept):
        test_bugs = [record for record in records if record["rec"] == "finding" and record["test_bug"]]
        block_keys = {record["root_cause_key"] for record in test_bugs}
        recurrences |= {key for key in block_keys if latest.get(key) == "applied"}
        keys |= block_keys
        key_of.update((record["id"], record["root_cause_key"]) for record in test_bugs)

        for finding_id, resolution in block_resolutions(records).items():
            if finding_id in key_of:
                latest[key_of[finding_id]] = resolution

    return len(keys), len(recurrences)


class ReferenceTest(unittest.TestCase):
    def setUp(self) -> None:
        self.reference = read(REFERENCE)
        self.lines = fenced(self.reference, "jsonl")

    def test_every_example_is_a_valid_v1_record(self) -> None:
        self.assertTrue(self.lines)
        for line in self.lines:
            with self.subTest(line=line):
                self.assertEqual(parse_line(line)[1], [])

    def test_examples_cover_every_record_type_and_both_invocation_forms(self) -> None:
        records = [json.loads(line) for line in self.lines]
        self.assertEqual({record["rec"] for record in records}, set(SCHEMA))
        forms = {record["dev_by_main"] for record in records if record["rec"] == "invocation"}
        self.assertEqual(forms, {True, False})
        self.assertEqual({record["kind"] for record in records if record["rec"] == "block"}, {"planning", "cycle"})

    def test_examples_cover_every_finding_and_resolution_case(self) -> None:
        records = [json.loads(line) for line in self.lines]
        findings = [record for record in records if record["rec"] == "finding"]
        test_bugs = [record for record in findings if record["test_bug"]]
        self.assertEqual({record["kind"] for record in findings}, KINDS["finding"])
        self.assertTrue(any(record["role"] in REVIEWERS for record in findings))
        self.assertTrue(any(record["role"] == "qa" and not record["test_bug"] for record in findings))
        self.assertTrue(any("criterion_type" in record for record in test_bugs))
        self.assertTrue(any("classified_by" in record and "criterion" in record for record in test_bugs))
        without_criterion = [record for record in test_bugs if "criterion" not in record]
        self.assertEqual([record["class"] for record in without_criterion], ["scope_requirement"])
        resolutions = [record for record in records if record["rec"] == "resolution"]
        self.assertEqual({"reason" in record for record in resolutions}, {True, False})

    def test_vocabulary_lists_match_the_checker(self) -> None:
        section = self.reference.split("## Vocabularies", 1)[1].split("\n## ", 1)[0]
        flat = re.compile(r"^- `(?P<name>[a-z_]+)`: (?P<values>`[a-z_]+`(?:, `[a-z_]+`)*)\.", re.MULTILINE)
        listed = {row["name"]: set(re.findall(r"`([a-z_]+)`", row["values"])) for row in flat.finditer(section)}
        kinds_section = section.split("- `kind`, by record type:\n", 1)[1].split("\n- ", 1)[0]
        nested = re.compile(r"^  - `(?P<rec>[a-z]+)`: (?P<values>`[a-z_]+`(?:, `[a-z_]+`)*)[;.]$", re.MULTILINE)
        kinds = {row["rec"]: set(re.findall(r"`([a-z_]+)`", row["values"])) for row in nested.finditer(kinds_section)}

        self.assertEqual({name: listed[name] for name in VOCABULARIES}, VOCABULARIES)
        # `role` holds hyphenated values and is compared with the agent files elsewhere.
        self.assertEqual(set(listed) - set(VOCABULARIES), {"source", "status"})
        self.assertEqual(listed["source"], {"declared"})
        self.assertEqual(listed["status"], STATUSES)
        self.assertEqual(kinds, KINDS)

    def test_record_table_matches_the_checker(self) -> None:
        names = re.compile(r"`([a-z_]+)`")
        table = {
            row["rec"]: (set(names.findall(row["required"])), set(names.findall(row["optional"])))
            for row in TABLE_ROW.finditer(self.reference)
            if row["rec"] != "rec"
        }
        self.assertEqual(table, SCHEMA)

    def test_reference_lists_every_vocabulary_value_and_bound(self) -> None:
        values = set().union(ROLES, STATUSES, {"declared"}, *KINDS.values(), *VOCABULARIES.values())
        for value in sorted(values):
            self.assertIn(f"`{value}`", self.reference)
        for pattern in (FINDING_ID, CRITERION, ROOT_CAUSE_KEY):
            self.assertIn(f"`{pattern.pattern}`", self.reference)
        for bound in ("1000", "10080", "10000", "100000000"):
            self.assertIn(bound, self.reference)

    def test_issue_157_the_retired_reviewer_roles_stay_valid_without_an_agent(self) -> None:
        listed = next(line for line in self.reference.splitlines() if line.startswith("- `role`:"))
        evolution = " ".join(self.reference.split("## Evolution", 1)[1].split())

        self.assertIn("removes no value, so it keeps `v1`", evolution)

        for role in sorted(RETIRED_ROLES):
            with self.subTest(role=role):
                self.assertFalse((REPO_ROOT / f"core/agents/{role}.md").exists())
                self.assertIn(f"`{role}`", listed)
                verdict = "none" if role == "architecture-reviewer" else "findings"
                self.assertEqual(record_errors({"rec": "invocation", "role": role, "cycle": 1, "verdict": verdict,
                                                "checks_run": 0, "checks_blocked": 0, "dev_by_main": False}), [])

    def test_issue_157_no_record_example_teaches_a_retired_role_without_the_historical_label(self) -> None:
        documents = sorted([*(REPO_ROOT / "core").rglob("*.md"), *(REPO_ROOT / "docs").rglob("*.md"), REPO_ROOT / "README.md"])
        examples = 0

        for path in documents:
            text = path.read_text(encoding="utf-8")
            examples += len(re.findall(r'"role"\s*:', text))

            with self.subTest(document=path.relative_to(REPO_ROOT).as_posix()):
                self.assertEqual(unlabelled_retired_examples(text), [])

        # Not vacuous: the reference and the skill hold record examples, now with the current reviewer roles.
        self.assertGreater(examples, 10)
        self.assertIn('{"rec":"finding","role":"dev-reviewer","cycle":2,"id":"F1"', self.reference)

    def test_issue_157_the_check_accepts_only_an_example_labelled_historical(self) -> None:
        record = '{"rec":"finding","role":"security-reviewer","cycle":1,"id":"F1"}'
        unlabelled = f"Synthetic lines:\n\n```jsonl\n{record}\n```\n"
        labelled = f"A record {HISTORICAL_EXAMPLE}:\n\n````text\n```process-metrics v1\n{record}\n```\n````\n"

        self.assertEqual(unlabelled_retired_examples(unlabelled), [(4, "security-reviewer")])
        self.assertEqual(unlabelled_retired_examples(labelled), [])
        self.assertEqual(unlabelled_retired_examples(unlabelled.replace("security-reviewer", "dev-reviewer")), [])

    def test_first_line_examples_match_the_grammar(self) -> None:
        examples = [line for line in fenced(self.reference, "text") if line.startswith("issue ")]
        self.assertEqual(len(examples), 2)
        for line in examples:
            self.assertRegex(line, FIRST_LINE)
        self.assertIn(FIRST_LINE.pattern, self.reference)

    def test_never_collected_allows_only_the_declared_duration(self) -> None:
        section = self.reference.split("## Never collected", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`duration_min` with `source` `declared`", section)
        self.assertIn("finding descriptions and file locations", section)
        self.assertNotIn("people", section)
        self.assertNotIn("started_at", self.reference)


class LocalFileExampleTest(unittest.TestCase):
    def test_local_file_example_parses_into_valid_blocks(self) -> None:
        reference = read(REFERENCE)
        section = reference.split("A synthetic local file with two blocks:", 1)[1]
        text = FENCE.search(section).group("body")
        self.assertNotIn(MARKER, text)
        self.assertNotIn("```", text)
        for line in filter(str.strip, text.splitlines()):
            self.assertEqual(parse_line(line)[1], [], line)

        blocks = local_file_blocks(text)
        for lines in blocks:
            self.assertEqual(block_layout_errors(lines), [])
        kept, counts = reconstruct(blocks)
        self.assertEqual(list(kept), [("cycle", 1), ("cycle", 2)])
        self.assertEqual(set(counts.values()), {0})
        self.assertEqual(final_resolutions(kept), {"F1": "applied"})
        self.assertEqual(unresolved(kept), set())


class SkillExamplesTest(unittest.TestCase):
    def setUp(self) -> None:
        self.skill = read(SKILL)

    def test_role_block_example_is_valid(self) -> None:
        lines = fenced(self.skill, "process-metrics v1")
        self.assertEqual([json.loads(line)["rec"] for line in lines], ["invocation", "finding"])

        for line in lines:
            self.assertEqual(parse_line(line)[1], [], line)

        self.assertEqual(role_block_errors(lines), [])

    def test_comment_example_has_the_marker_and_a_header_first(self) -> None:
        comment = re.search(r"<!-- process-metrics v1 -->\n\s*```jsonl\n(?P<body>.*?)\n\s*```", self.skill, re.DOTALL)
        self.assertIsNotNone(comment)
        lines = [line.strip() for line in comment.group("body").splitlines()]
        for line in lines:
            self.assertEqual(parse_line(line)[1], [], line)
        self.assertEqual(block_layout_errors(lines), [])


class RecordRulesTest(unittest.TestCase):
    """The checker rejects what the reference forbids, so passing examples mean something."""

    VALID = {
        "rec": "invocation",
        "role": "qa",
        "cycle": 1,
        "verdict": "ready",
        "checks_run": 2,
        "checks_blocked": 0,
        "dev_by_main": False,
    }
    DEV_BY_MAIN = {**VALID, "role": "dev", "verdict": "complete", "dev_by_main": True, "source": "declared"}

    def test_valid_records_pass(self) -> None:
        self.assertEqual(record_errors(self.VALID), [])
        self.assertEqual(record_errors({**self.DEV_BY_MAIN, "duration_min": 12.5}), [])

    def test_rejects_invalid_invocations(self) -> None:
        cases = {
            "unknown type": {"rec": "note"},
            "unknown key": {"issue": "12"},
            "repository key": {"repo": "example-repo"},
            "null value": {"verdict": None},
            "nested value": {"cycle": {"n": 1}},
            "free text": {"verdict": "looks good"},
            "path": {"role": "core/agents"},
            "verdict of another role": {"verdict": "no_findings"},
            "cycle zero": {"cycle": 0},
            "cycle above the bound": {"cycle": 1001},
            "decimal cycle": {"cycle": 1.5},
            "integer written with a fraction": {"checks_run": 2.0},
            "negative count": {"checks_blocked": -1},
            "count above the bound": {"checks_run": 1001},
            "boolean as count": {"checks_run": True},
            "declared without dev_by_main": {"source": "declared"},
            "wall-clock start": {"started_at": "2026-01-05T14:10:00Z"},
        }
        for name, changes in cases.items():
            with self.subTest(case=name):
                self.assertNotEqual(record_errors({**self.VALID, **changes}), [])
        missing = dict(self.VALID)
        del missing["dev_by_main"]
        self.assertNotEqual(record_errors(missing), [])

    def test_rejects_invalid_declared_dev_work(self) -> None:
        cases = {
            "missing duration": {},
            "zero duration": {"duration_min": 0},
            "duration above the bound": {"duration_min": 10081},
            "another role": {"duration_min": 5, "role": "qa", "verdict": "ready"},
            "another source": {"duration_min": 5, "source": "telemetry"},
        }
        for name, changes in cases.items():
            with self.subTest(case=name):
                self.assertNotEqual(record_errors({**self.DEV_BY_MAIN, **changes}), [])

    def test_rejects_invalid_other_records(self) -> None:
        cases = (
            {"rec": "block", "kind": "cycle"},
            {"rec": "block", "kind": "planning", "cycle": 1},
            {"rec": "block", "kind": "review", "cycle": 1},
            {"rec": "estimate", "role": "dev", "estimate_min": 0, "estimate_usd_eq": 1, "estimate_tokens": 10},
            {"rec": "estimate", "role": "dev", "estimate_min": 5, "estimate_usd_eq": 1, "estimate_tokens": 1.5},
            {"rec": "estimate", "role": "dev", "estimate_min": 5, "estimate_usd_eq": 10001, "estimate_tokens": 10},
            {"rec": "estimate", "role": "dev", "estimate_min": 5, "estimate_usd_eq": 1, "estimate_tokens": 100000001},
            {"rec": "transition", "status": "in_progress", "at": "2026-01-05T14:10:00Z"},
            {"rec": "transition", "status": "doing", "at": "2026-01-05 14:10"},
            {**FindingRulesTest.REVIEW, "id": "F0"},
            {"rec": "resolution", "id": "finding-1", "resolution": "open"},
        )
        for record in cases:
            with self.subTest(record=record):
                self.assertNotEqual(record_errors(record), [])

    def test_rejects_duplicate_keys_and_escapes(self) -> None:
        for line in (
            '{"rec":"transition","status":"doing","status":"done","at":"2026-01-05T14:10:00Z"}',
            '{"rec":"transition","status":"d\\u006fing","at":"2026-01-05T14:10:00Z"}',
            '["rec","transition"]',
            '{"rec":"invocation","role":"qa","cycle":NaN,"verdict":"ready","checks_run":1,"checks_blocked":0,"dev_by_main":false}',
            '{"rec":"estimate","role":"dev","estimate_min":Infinity,"estimate_usd_eq":1,"estimate_tokens":10}',
            "not json",
        ):
            with self.subTest(line=line):
                record, errors = parse_line(line)
                self.assertIsNone(record)
                self.assertNotEqual(errors, [])

    def test_first_line_grammar_rejects_malformed_lines(self) -> None:
        for line in (
            "issue Example_Repo#12 phase=execute",
            "issue example-repo#0 phase=execute",
            "issue example-repo#12 phase=review",
            "issue example-repo#12",
            f"issue {'a' * 33}#1 phase=execute",
        ):
            with self.subTest(line=line):
                self.assertNotRegex(line, FIRST_LINE)


class FindingRulesTest(unittest.TestCase):
    """Findings and resolutions (issue #81): per-type vocabularies and the conditional test bug rules."""

    REVIEW = {
        "rec": "finding",
        "role": "reviewer",
        "cycle": 1,
        "id": "F1",
        "kind": "improvement",
        "severity": "low",
        "test_bug": False,
    }
    MARKED = {
        "rec": "finding",
        "role": "qa",
        "cycle": 1,
        "id": "F2",
        "kind": "defect",
        "severity": "medium",
        "test_bug": True,
        "criterion": "AC3",
        "criterion_type": "main",
        "class": "main",
        "evidence": "failing_check",
        "root_cause_key": "RC1",
    }
    UNMARKED = {key: value for key, value in MARKED.items() if key != "criterion_type"} | {"classified_by": "qa"}

    def test_valid_findings_pass(self) -> None:
        missing_criterion = {key: value for key, value in self.UNMARKED.items() if key != "criterion"}
        cases = (
            self.REVIEW,
            {**self.REVIEW, "role": "security-reviewer", "kind": "defect", "severity": "critical"},
            {**self.REVIEW, "role": "qa"},
            self.MARKED,
            {**self.MARKED, "class": "scope_implementation"},
            self.UNMARKED,
            {**missing_criterion, "class": "scope_requirement"},
        )

        for record in cases:
            with self.subTest(record=record):
                self.assertEqual(record_errors(record), [])

    def test_ids_criteria_and_keys_allow_up_to_three_digits(self) -> None:
        record = {**self.MARKED, "id": "F999", "criterion": "AC999", "root_cause_key": "RC999"}
        self.assertEqual(record_errors(record), [])

    def test_rejects_roles_that_do_not_raise_findings(self) -> None:
        for role in sorted(ROLES - FINDING_ROLES):
            with self.subTest(role=role):
                self.assertNotEqual(record_errors({**self.REVIEW, "role": role}), [])

    def test_kind_vocabulary_depends_on_the_record_type(self) -> None:
        for kind in KINDS["block"]:
            with self.subTest(kind=kind):
                self.assertNotEqual(record_errors({**self.REVIEW, "kind": kind}), [])

        for kind in KINDS["finding"]:
            with self.subTest(kind=kind):
                self.assertNotEqual(record_errors({"rec": "block", "kind": kind, "cycle": 1}), [])

    def test_rejects_invalid_finding_values(self) -> None:
        cases = {
            "missing severity": {"severity": None},
            "severity of another scale": {"severity": "blocker"},
            "missing kind": {"kind": None},
            "test_bug as text": {"test_bug": "false"},
            "test_bug as number": {"test_bug": 0},
            "free text id": {"id": "F1 login"},
            "id above three digits": {"id": "F1000"},
            "id with a trailing newline": {"id": "F1\n"},
            "security flag": {"security": True},
            "scenario list": {"scenarios": ["AC1", "AC2"]},
            "description": {"description": "missing-null-check"},
        }

        for name, changes in cases.items():
            with self.subTest(case=name):
                record = {key: value for key, value in {**self.REVIEW, **changes}.items() if value is not None}
                self.assertNotEqual(record_errors(record), [])

        for role in ("qa", "reviewer"):
            with self.subTest(case=f"missing severity for {role}"):
                record = {key: value for key, value in self.REVIEW.items() if key != "severity"}
                self.assertNotEqual(record_errors({**record, "role": role}), [])

    def test_test_bug_is_qa_only_and_always_a_defect(self) -> None:
        for role in sorted(REVIEWERS):
            with self.subTest(role=role):
                self.assertNotEqual(record_errors({**self.MARKED, "role": role}), [])

        self.assertNotEqual(record_errors({**self.MARKED, "kind": "improvement"}), [])

    def test_test_bug_fields_are_required_on_a_test_bug_and_absent_otherwise(self) -> None:
        for key in ("class", "evidence", "root_cause_key"):
            with self.subTest(missing=key):
                record = {name: value for name, value in self.UNMARKED.items() if name != key}
                self.assertNotEqual(record_errors(record), [])

        for key in sorted(TEST_BUG_FIELDS):
            with self.subTest(present=key):
                self.assertNotEqual(record_errors({**self.REVIEW, key: self.MARKED.get(key, "qa")}), [])

    def test_a_test_bug_of_any_class_may_omit_the_criterion_with_classified_by_qa(self) -> None:
        without = {key: value for key, value in self.UNMARKED.items() if key != "criterion"}

        for value in sorted(VOCABULARIES["class"]):
            with self.subTest(cls=value):
                self.assertEqual(record_errors({**without, "class": value}), [])

        marked_without = {key: value for key, value in self.MARKED.items() if key != "criterion"}
        self.assertNotEqual(record_errors(marked_without), [])

    def test_criterion_type_or_classified_by_exactly_one(self) -> None:
        both = {**self.MARKED, "classified_by": "qa"}
        neither = {key: value for key, value in self.MARKED.items() if key != "criterion_type"}
        type_without_criterion = {key: value for key, value in self.MARKED.items() if key != "criterion"}
        type_without_criterion["class"] = "scope_requirement"

        for record in (both, neither, type_without_criterion):
            with self.subTest(record=record):
                self.assertNotEqual(record_errors(record), [])

        self.assertEqual(record_errors({**self.MARKED, "criterion_type": "exception", "class": "alternative"}), [])

    def test_rejects_invalid_test_bug_values(self) -> None:
        cases = {
            "criterion without AC": {"criterion": "3"},
            "criterion zero": {"criterion": "AC0"},
            "criterion in lowercase": {"criterion": "ac3"},
            "unknown class": {"class": "scope"},
            "scope subtype with a colon": {"class": "scope:requirement"},
            "criterion_type outside main, alternative and exception": {"criterion_type": "scope_requirement"},
            "unknown evidence": {"evidence": "screenshot"},
            "root cause key without RC": {"root_cause_key": "1"},
            "root cause key zero": {"root_cause_key": "RC0"},
            "criterion above three digits": {"criterion": "AC1000"},
            "root cause key above three digits": {"root_cause_key": "RC1000"},
            "criterion with a trailing newline": {"criterion": "AC3\n"},
            "classified_by another role": {"classified_by": "reviewer"},
        }

        for name, changes in cases.items():
            base = self.UNMARKED if "classified_by" in changes else self.MARKED

            with self.subTest(case=name):
                self.assertNotEqual(record_errors({**base, **changes}), [])

    def test_resolution_reason_only_with_rejected(self) -> None:
        for value in sorted(VOCABULARIES["resolution"] - {"rejected"}):
            with self.subTest(resolution=value):
                self.assertEqual(record_errors({"rec": "resolution", "id": "F1", "resolution": value}), [])
                record = {"rec": "resolution", "id": "F1", "resolution": value, "reason": "wrong"}
                self.assertNotEqual(record_errors(record), [])

        for reason in sorted(VOCABULARIES["reason"]):
            with self.subTest(reason=reason):
                record = {"rec": "resolution", "id": "F1", "resolution": "rejected", "reason": reason}
                self.assertEqual(record_errors(record), [])

        cases = (
            {"rec": "resolution", "id": "F1", "resolution": "rejected"},
            {"rec": "resolution", "id": "F1", "resolution": "rejected", "reason": "duplicate"},
            {"rec": "resolution", "id": "F1", "resolution": "fixed"},
            {"rec": "resolution", "id": "F1"},
            {"rec": "resolution", "resolution": "open"},
        )

        for record in cases:
            with self.subTest(record=record):
                self.assertNotEqual(record_errors(record), [])


class RoleBlockTest(unittest.TestCase):
    """A role block holds its invocation and one finding per new finding; resolutions are the main agent's."""

    INVOCATION = '{"rec":"invocation","role":"reviewer","cycle":2,"verdict":"%s","checks_run":2,"checks_blocked":0,"dev_by_main":false}'
    FINDING = '{"rec":"finding","role":"reviewer","cycle":2,"id":"F%d","kind":"defect","severity":"high","test_bug":false}'
    QA = '{"rec":"invocation","role":"qa","cycle":2,"verdict":"not_ready","checks_run":4,"checks_blocked":0,"dev_by_main":false}'

    @staticmethod
    def qa_line(criterion: str, key: str) -> str:
        return json.dumps(FindingRulesTest.MARKED | {"cycle": 2, "criterion": criterion, "root_cause_key": key})

    def test_valid_role_blocks(self) -> None:
        cases = (
            [self.INVOCATION % "findings", self.FINDING % 1, self.FINDING % 2],
            [self.INVOCATION % "no_findings"],
            [self.QA, self.qa_line("AC3", "RC1")],
            [self.QA],
        )

        for lines in cases:
            with self.subTest(lines=lines):
                self.assertEqual(role_block_errors(lines), [])

    def test_reviewer_verdict_must_agree_with_its_findings(self) -> None:
        self.assertNotEqual(role_block_errors([self.INVOCATION % "findings"]), [])
        self.assertNotEqual(role_block_errors([self.INVOCATION % "no_findings", self.FINDING % 1]), [])

    def test_findings_without_new_lines_is_valid_only_when_the_report_cites_an_earlier_id(self) -> None:
        self.assertEqual(role_block_errors([self.INVOCATION % "findings"], cites_earlier=True), [])
        self.assertNotEqual(role_block_errors([self.INVOCATION % "findings"], cites_earlier=False), [])

    def test_rejects_resolutions_headers_and_foreign_findings_in_a_role_block(self) -> None:
        other_role = (self.FINDING % 1).replace('"role":"reviewer"', '"role":"security-reviewer"')
        other_cycle = (self.FINDING % 1).replace('"cycle":2', '"cycle":1')

        for extra in (
            '{"rec":"resolution","id":"F1","resolution":"applied"}',
            '{"rec":"block","kind":"cycle","cycle":2}',
            other_role,
            other_cycle,
        ):
            with self.subTest(extra=extra):
                self.assertNotEqual(role_block_errors([self.INVOCATION % "findings", self.FINDING % 2, extra]), [])

        self.assertNotEqual(role_block_errors([self.FINDING % 1]), [])

    @staticmethod
    def without_criterion(cls: str) -> str:
        record = {key: value for key, value in FindingRulesTest.UNMARKED.items() if key != "criterion"}

        return json.dumps(record | {"cycle": 2, "class": cls, "root_cause_key": "RC4"})

    def test_criterion_is_omitted_only_without_numbered_criteria_or_for_a_missing_one(self) -> None:
        self.assertEqual(qa_key_errors([self.QA, self.without_criterion("main")], 4, set()), [])
        self.assertEqual(qa_key_errors([self.QA, self.without_criterion("scope_requirement")], 4, {"AC1"}), [])
        self.assertNotEqual(qa_key_errors([self.QA, self.without_criterion("exception")], 4, {"AC1"}), [])

    def test_new_root_cause_keys_follow_the_next_free_key_and_criteria_are_confirmed(self) -> None:
        criteria = {"AC1", "AC2", "AC3"}
        valid = [self.QA, self.qa_line("AC1", "RC4"), self.qa_line("AC2", "RC4"), self.qa_line("AC3", "RC5")]
        reopened = [self.QA, self.qa_line("AC1", "RC2")]
        self.assertEqual(qa_key_errors(valid, 4, criteria), [])
        self.assertEqual(qa_key_errors(reopened, 4, criteria), [])
        self.assertEqual(qa_key_errors(reopened, 4, criteria, {"RC2": "applied"}), [])

        for resolution in ("open", "deferred", "rejected"):
            with self.subTest(reused_key_resolution=resolution):
                self.assertNotEqual(qa_key_errors(reopened, 4, criteria, {"RC2": resolution}), [])

        cases = {
            "skips the next free key": [self.QA, self.qa_line("AC1", "RC5")],
            "skips a key after a new one": [self.QA, self.qa_line("AC1", "RC4"), self.qa_line("AC2", "RC6")],
            "far above the next free key": [self.QA, self.qa_line("AC1", "RC999")],
            "criterion not confirmed": [self.QA, self.qa_line("AC9", "RC4")],
            "criterion omitted although the issue has numbered criteria": [self.QA, self.without_criterion("main")],
        }

        for name, lines in cases.items():
            with self.subTest(case=name):
                self.assertNotEqual(qa_key_errors(lines, 4, criteria), [])


class PublishedBlockTest(unittest.TestCase):
    """Findings carry the header's cycle and are resolved in their own cycle block; never in a planning block."""

    HEADER = '{"rec":"block","kind":"cycle","cycle":3}'
    FINDING = '{"rec":"finding","role":"reviewer","cycle":3,"id":"F4","kind":"defect","severity":"low","test_bug":false}'
    OPEN = '{"rec":"resolution","id":"F4","resolution":"open"}'

    def test_the_main_agent_resolves_each_finding_of_the_cycle(self) -> None:
        self.assertEqual(unpublished_resolutions([self.HEADER, self.FINDING, self.OPEN]), [])
        self.assertEqual(unpublished_resolutions([self.HEADER, self.FINDING]), ["F4"])

    def test_an_unresolved_finding_leaves_the_block_valid(self) -> None:
        self.assertEqual(block_layout_errors([self.HEADER, self.FINDING]), [])
        kept, _ = reconstruct([[self.HEADER, self.FINDING]])
        self.assertEqual(unresolved(kept), {"F4"})

    def test_a_cycle_block_may_change_an_earlier_decision(self) -> None:
        earlier = '{"rec":"resolution","id":"F1","resolution":"deferred"}'
        self.assertEqual(block_layout_errors([self.HEADER, self.FINDING, self.OPEN, earlier]), [])

    def test_finding_cycle_must_match_the_header(self) -> None:
        other = self.FINDING.replace('"cycle":3', '"cycle":2')
        self.assertNotEqual(block_layout_errors([self.HEADER, other, self.OPEN]), [])

    def test_no_resolution_or_finding_in_a_planning_block(self) -> None:
        planning = '{"rec":"block","kind":"planning","requested_by":"dev"}'
        self.assertNotEqual(block_layout_errors([planning, self.OPEN]), [])
        self.assertNotEqual(block_layout_errors([planning, self.FINDING, self.OPEN]), [])


class ResolutionReaderTest(unittest.TestCase):
    """A synthetic issue over four cycles: review findings, test bugs, reopened root causes and changing decisions."""

    BAD_LINE = '{"rec":"finding","role":"reviewer","cycle":4,"id":"F10","kind":"defect","severity":"low","test_bug":false,"description":"x"}'
    BLOCKS = [
        [
            '{"rec":"block","kind":"cycle","cycle":1}',
            '{"rec":"finding","role":"reviewer","cycle":1,"id":"F1","kind":"defect","severity":"high","test_bug":false}',
            '{"rec":"finding","role":"reviewer","cycle":1,"id":"F2","kind":"improvement","severity":"low","test_bug":false}',
            '{"rec":"resolution","id":"F1","resolution":"open"}',
            '{"rec":"resolution","id":"F1","resolution":"rejected","reason":"wrong"}',
            '{"rec":"resolution","id":"F2","resolution":"deferred"}',
            # No block has F3's finding yet: invalid.
            '{"rec":"resolution","id":"F3","resolution":"applied"}',
        ],
        [
            '{"rec":"block","kind":"cycle","cycle":2}',
            '{"rec":"finding","role":"qa","cycle":2,"id":"F3","kind":"defect","severity":"medium","test_bug":true,'
            '"criterion":"AC1","class":"main","evidence":"failing_test","root_cause_key":"RC1","classified_by":"qa"}',
            '{"rec":"finding","role":"qa","cycle":2,"id":"F4","kind":"defect","severity":"medium","test_bug":true,'
            '"criterion":"AC2","class":"alternative","evidence":"failing_test","root_cause_key":"RC1","classified_by":"qa"}',
            # A repeated id: cycle 1 keeps F2, and this block's resolution for F2 does not attach to it.
            '{"rec":"finding","role":"qa","cycle":2,"id":"F2","kind":"improvement","severity":"low","test_bug":false}',
            '{"rec":"resolution","id":"F2","resolution":"rejected","reason":"out_of_scope"}',
            '{"rec":"resolution","id":"F3","resolution":"applied"}',
            '{"rec":"resolution","id":"F4","resolution":"applied"}',
            '{"rec":"resolution","id":"F1","resolution":"applied"}',
        ],
        [
            '{"rec":"block","kind":"cycle","cycle":3}',
            '{"rec":"finding","role":"qa","cycle":3,"id":"F5","kind":"defect","severity":"high","test_bug":true,'
            '"criterion":"AC1","class":"main","evidence":"reproduction","root_cause_key":"RC1","classified_by":"qa"}',
            '{"rec":"finding","role":"qa","cycle":3,"id":"F6","kind":"defect","severity":"low","test_bug":true,'
            '"class":"scope_requirement","evidence":"reproduction","root_cause_key":"RC2","classified_by":"qa"}',
            '{"rec":"resolution","id":"F5","resolution":"applied"}',
            '{"rec":"resolution","id":"F6","resolution":"open"}',
        ],
        [
            '{"rec":"block","kind":"cycle","cycle":4}',
            '{"rec":"finding","role":"qa","cycle":4,"id":"F7","kind":"defect","severity":"high","test_bug":true,'
            '"criterion":"AC1","class":"main","evidence":"reproduction","root_cause_key":"RC1","classified_by":"qa"}',
            '{"rec":"finding","role":"qa","cycle":4,"id":"F8","kind":"defect","severity":"low","test_bug":true,'
            '"class":"scope_requirement","evidence":"reproduction","root_cause_key":"RC2","classified_by":"qa"}',
            '{"rec":"finding","role":"reviewer","cycle":4,"id":"F9","kind":"defect","severity":"low","test_bug":false}',
            BAD_LINE,
            '{"rec":"resolution","id":"F7","resolution":"applied"}',
            '{"rec":"resolution","id":"F8","resolution":"open"}',
        ],
    ]

    def setUp(self) -> None:
        # Given newest first, as a listing may return them: findings and resolutions follow cycles, not positions.
        self.kept, self.counts = reconstruct(list(reversed(self.BLOCKS)))

    def test_lines_and_blocks_are_valid_except_the_one_rejected_line(self) -> None:
        lines = [line for block in self.BLOCKS for line in block]
        self.assertEqual([line for line in lines if parse_line(line)[1]], [self.BAD_LINE])

        for block in self.BLOCKS:
            self.assertEqual(block_layout_errors(block), [])

    def test_counts_rejected_lines_repeated_findings_and_invalid_resolutions(self) -> None:
        self.assertEqual(
            self.counts, {"duplicates": 0, "rejected": 1, "invalid_findings": 1, "invalid_resolutions": 2}
        )

    def test_a_repeated_finding_id_keeps_the_lowest_cycle(self) -> None:
        roles = {
            key[1]: [record["role"] for record in records if record["rec"] == "finding" and record["id"] == "F2"]
            for key, records in self.kept.items()
        }

        self.assertEqual(roles[1], ["reviewer"])
        self.assertEqual(roles[2], [])

    def test_first_in_a_block_and_highest_cycle_across_blocks_win(self) -> None:
        first_cycle = final_resolutions(reconstruct(self.BLOCKS[:1])[0])
        final = final_resolutions(self.kept)

        self.assertEqual(first_cycle["F1"], "open")
        self.assertEqual(final["F1"], "applied")
        self.assertEqual(final["F2"], "deferred")

    def test_open_means_undecided_and_a_finding_without_resolution_is_unresolved(self) -> None:
        final = final_resolutions(self.kept)

        self.assertEqual(sorted(key for key, value in final.items() if value == "open"), ["F6", "F8"])
        self.assertEqual(unresolved(self.kept), {"F9"})

    def test_test_bugs_count_per_root_cause_and_recurrences_per_key_after_applied(self) -> None:
        # RC1 reopens twice after `applied` (one recurrence); RC2 gets a new line while still open (no recurrence).
        self.assertEqual(count_test_bugs(self.kept), (2, 1))


class FindingsGuideTest(unittest.TestCase):
    """The classification guide states the business rules of metrics-proposal sections 2.4 to 2.6."""

    def setUp(self) -> None:
        self.guide = read(GUIDE)

    def test_tie_break_and_severity_scale(self) -> None:
        self.assertIn(
            "**When in doubt:** `defect` if the change is required by an acceptance criterion or a mandatory rule, "
            "otherwise `improvement`.",
            self.guide,
        )
        self.assertIn("`critical`, `high`, `medium` or `low`", self.guide)
        self.assertIn("required for `qa` findings too", self.guide)

    def test_what_is_not_a_test_bug(self) -> None:
        table = self.guide.split("Not a test bug:", 1)[1].split("\n## ", 1)[0]
        for phrase in (
            "A finding of `dev-reviewer`, of `reviewer` or of a specialized reviewer",
            "A failure that already happens on the base branch | No `finding`",
            "A BLOCKED check | No `finding`",
            "A coverage gap without wrong behavior",
            "`defect` when the `testing` rule makes the test mandatory",
            "after To Homologation",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, table)

    def test_class_tree_is_ordered_with_scope_first_and_both_subtypes(self) -> None:
        tree = self.guide.split("## Class of a test bug", 1)[1].split("\n## ", 1)[0]
        self.assertIn("the first that holds wins", tree)
        order = ("1. **Scope**", "2. **`exception`**", "3. **`main`**", "4. **`alternative`**")
        steps = [tree.index(step) for step in order]
        self.assertEqual(steps, sorted(steps))
        self.assertIn("`scope_requirement` for (d), and for (b) when the text was ambiguous", tree)
        self.assertIn("`scope_implementation` for (a), (c), and for (b) when the text was clear", tree)

    def test_labels_earlier_findings_root_causes_and_checks(self) -> None:
        for phrase in (
            "Hypotheses, questions and notes are not findings",
            "write the same label as the `id` of its `finding` line",
            "above the highest id your prompt lists",
            "an earlier finding that is still present gets no new line: cite its id in the report",
            "A verdict `findings` with no new line is valid only when the report cites at least one earlier id",
            "reusing its root cause key only when that key's latest resolution before this cycle is `applied`",
            "otherwise cite the id and write no new line",
            "the same `root_cause_key`; readers count it once",
            "Reject a `root_cause_key` above the next free key the `qa` prompt gave plus the new keys introduced",
            "a `criterion` that is not one of the confirmed acceptance criteria",
            "a reused `root_cause_key` whose latest resolution before this cycle is not `applied`",
            "report it in your final report, publish the invocation as received and drop the mismatched finding lines",
            "A test bug has exactly one of the two",
            "may differ from `criterion_type`",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.guide)

    def test_resolution_meanings(self) -> None:
        section = self.guide.split("## Resolutions", 1)[1].split("\n## ", 1)[0]

        for phrase in (
            "`applied`: decided to change in this issue. The change may still be pending when the item returns to "
            "Doing, and a later block may change the decision.",
            "`deferred`: turned into a proposed or created follow-up.",
            "`rejected`: refused by the main agent or the user",
            "`wrong` (the finding is incorrect)",
            "`out_of_scope` (valid but outside this issue, with no follow-up)",
            "`not_worth` (valid, but the cost exceeds the benefit)",
            "`open`: no decision yet.",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, section)

    def test_guide_links_resolve(self) -> None:
        links = {GUIDE: self.guide, SKILL: read(SKILL), REFERENCE: read(REFERENCE)}

        for rel, text in links.items():
            for target in re.findall(r"\]\(([^)#:]+)(?:#[^)]*)?\)", text):
                with self.subTest(file=rel, link=target):
                    self.assertTrue((REPO_ROOT / rel).parent.joinpath(target).exists(), target)

        self.assertIn("(references/findings.md)", read(SKILL))
        self.assertIn("(findings.md)", read(REFERENCE))


class EstimateRulesTest(unittest.TestCase):
    """Estimates, blocked estimates and the planning block (issues #78 to #80): AC1 to AC4 and AC9."""

    ESTIMATE = {"rec": "estimate", "role": "dev", "estimate_min": 30, "estimate_usd_eq": 1.2, "estimate_tokens": 80000}
    BLOCKED = {"rec": "estimate_blocked", "role": "qa", "blocked_reason": "missing_criteria"}
    PLANNING = {"rec": "block", "kind": "planning", "requested_by": "po"}

    def test_every_estimator_may_estimate_or_block_with_any_category(self) -> None:
        for role in sorted(ESTIMATORS):
            with self.subTest(role=role):
                self.assertEqual(record_errors({**self.ESTIMATE, "role": role}), [])
                self.assertEqual(record_errors({**self.BLOCKED, "role": role}), [])

        for assumption in sorted(VOCABULARIES["assumption"]):
            with self.subTest(assumption=assumption):
                self.assertEqual(record_errors({**self.ESTIMATE, "assumption": assumption}), [])

        for reason in sorted(VOCABULARIES["blocked_reason"]):
            with self.subTest(reason=reason):
                self.assertEqual(record_errors({**self.BLOCKED, "blocked_reason": reason}), [])

    def test_roles_outside_the_estimators_never_estimate(self) -> None:
        for role in sorted(ROLES - ESTIMATORS):
            with self.subTest(role=role):
                self.assertNotEqual(record_errors({**self.ESTIMATE, "role": role}), [])

        # #112: the architect votes, so it may also be blocked; no other role outside the estimators may.
        for role in sorted(ROLES - VOTERS):
            with self.subTest(role=role):
                self.assertNotEqual(record_errors({**self.BLOCKED, "role": role}), [])

        self.assertEqual(record_errors({**self.BLOCKED, "role": "architect", "blocked_reason": "too_large"}), [])

    def test_every_voter_votes_on_the_scale_only(self) -> None:
        # #112 (owner decision): story points 1, 2, 3, 5, 8, 13; a larger story is blocked as too_large.
        for role in sorted(VOTERS):
            for points in STORY_POINTS:
                with self.subTest(role=role, points=points):
                    self.assertEqual(record_errors({"rec": "points", "role": role, "points": points}), [])

        for role in sorted(ROLES - VOTERS):
            with self.subTest(role=role):
                self.assertNotEqual(record_errors({"rec": "points", "role": role, "points": 3}), [])

        for points in (0, 4, 21, -1, 5.0, 13.5, True, "5", None):
            with self.subTest(points=points):
                self.assertNotEqual(record_errors({"rec": "points", "role": "qa", "points": points}), [])

        cases = ({"rec": "points", "role": "qa"}, {"rec": "points", "points": 5},
                 {"rec": "points", "role": "qa", "points": 5, "cycle": 1},
                 {"rec": "points", "role": "qa", "points": 5, "estimate_min": 3})

        for record in cases:
            with self.subTest(record=record):
                self.assertNotEqual(record_errors(record), [])

    def test_story_points_have_a_basis_of_the_vocabulary(self) -> None:
        for basis in sorted(VOCABULARIES["basis"]):
            with self.subTest(basis=basis):
                self.assertEqual(record_errors({"rec": "story_points", "points": 8, "basis": basis}), [])

        cases = ({"rec": "story_points", "points": 8}, {"rec": "story_points", "basis": "median"},
                 {"rec": "story_points", "points": 8, "basis": "mean"}, {"rec": "story_points", "points": 21, "basis": "highest"},
                 {"rec": "story_points", "points": 8, "basis": "median", "role": "architect"})

        for record in cases:
            with self.subTest(record=record):
                self.assertNotEqual(record_errors(record), [])

    def test_rejects_invalid_estimates(self) -> None:
        cases = {
            "rework premise is not a category": {"assumption": "assumes_no_rework"},
            "free text assumption": {"assumption": "tests exist"},
            "boolean assumption": {"assumption": True},
            "blocked reason on an estimate": {"blocked_reason": "too_large"},
            "cycle on an estimate": {"cycle": 1},
            "decimal tokens": {"estimate_tokens": 10.5},
        }

        for name, changes in cases.items():
            with self.subTest(case=name):
                self.assertNotEqual(record_errors({**self.ESTIMATE, **changes}), [])

    def test_rejects_invalid_blocked_estimates(self) -> None:
        cases = {
            "unknown reason": {"blocked_reason": "no_time"},
            "free text reason": {"blocked_reason": "criteria unclear"},
            "a number next to the block": {"estimate_min": 10},
            "an assumption next to the block": {"assumption": "assumes_reuse"},
            "cycle": {"cycle": 1},
        }

        for name, changes in cases.items():
            with self.subTest(case=name):
                self.assertNotEqual(record_errors({**self.BLOCKED, **changes}), [])

        self.assertNotEqual(record_errors({"rec": "estimate_blocked", "role": "qa"}), [])

    def test_requested_by_is_required_on_planning_and_forbidden_on_cycle_headers(self) -> None:
        for requested_by in sorted(VOCABULARIES["requested_by"]):
            with self.subTest(requested_by=requested_by):
                self.assertEqual(record_errors({**self.PLANNING, "requested_by": requested_by}), [])

        cases = (
            {"rec": "block", "kind": "planning"},
            {**self.PLANNING, "requested_by": "analyst"},
            {**self.PLANNING, "requested_by": "main"},
            {"rec": "block", "kind": "cycle", "cycle": 1, "requested_by": "dev"},
        )

        for record in cases:
            with self.subTest(record=record):
                self.assertNotEqual(record_errors(record), [])

    def test_a_planning_block_holds_only_estimates_and_a_cycle_block_none(self) -> None:
        estimate = json.dumps(self.ESTIMATE)
        self.assertEqual(block_layout_errors(planning_block("dev", [estimate])), [])
        others = {
            "invocation": json.dumps(RecordRulesTest.VALID),
            "finding": json.dumps(FindingRulesTest.REVIEW),
            "resolution": '{"rec":"resolution","id":"F1","resolution":"open"}',
            "transition": '{"rec":"transition","status":"doing","at":"2026-01-05T15:00:00Z"}',
            "estimate_blocked": json.dumps(self.BLOCKED),
        }

        for name, other in others.items():
            with self.subTest(record=name):
                self.assertNotEqual(block_layout_errors(planning_block("po", [estimate, other])), [])

        self.assertNotEqual(block_layout_errors(['{"rec":"block","kind":"cycle","cycle":1}', estimate]), [])

    def test_votes_and_story_points_belong_to_the_planning_block_only(self) -> None:
        vote = '{"rec":"points","role":"dev","points":3}'
        story = '{"rec":"story_points","points":3,"basis":"median"}'
        self.assertEqual(block_layout_errors(planning_block("dev", [json.dumps(self.ESTIMATE), vote, story])), [])

        for line in (vote, story):
            with self.subTest(line=line):
                self.assertNotEqual(block_layout_errors(['{"rec":"block","kind":"cycle","cycle":1}', line]), [])


class EstimationReportTest(unittest.TestCase):
    """AC11 and AC13: an estimation report ends with exactly one line of the started role."""

    ESTIMATE = '{"rec":"estimate","role":"reviewer","estimate_min":10,"estimate_usd_eq":0.3,"estimate_tokens":20000}'
    BLOCKED = '{"rec":"estimate_blocked","role":"reviewer","blocked_reason":"ambiguous_criteria"}'
    POINTS = '{"rec":"points","role":"reviewer","points":5}'

    def test_one_estimate_or_one_blocked_line_of_the_started_role_passes(self) -> None:
        self.assertEqual(estimation_report_errors([self.ESTIMATE, self.POINTS], "reviewer"), [])
        self.assertEqual(estimation_report_errors([self.POINTS, self.ESTIMATE], "reviewer"), [])
        self.assertEqual(estimation_report_errors([self.BLOCKED], "reviewer"), [])

    def test_the_architect_votes_only_and_breaks_a_tie_with_story_points(self) -> None:
        # #112 (F6): the architect gives only its points or only a blocked estimate; in a tie only story points.
        vote = self.POINTS.replace('"reviewer"', '"architect"')
        blocked = '{"rec":"estimate_blocked","role":"architect","blocked_reason":"too_large"}'
        story = '{"rec":"story_points","points":5,"basis":"architect"}'
        self.assertEqual(estimation_report_errors([vote], "architect", "architect"), [])
        self.assertEqual(estimation_report_errors([blocked], "architect", "architect"), [])
        self.assertEqual(estimation_report_errors([story], "architect", "tie"), [])
        estimate = self.ESTIMATE.replace('"reviewer"', '"architect"')

        for lines, asked in (([estimate, vote], "architect"), ([vote, blocked], "architect"), ([story], "architect"),
                             ([vote], "tie"), ([story, story], "tie")):
            with self.subTest(lines=lines, asked=asked):
                self.assertNotEqual(estimation_report_errors(lines, "architect", asked), [])

    def test_a_vote_taken_again_holds_only_the_points(self) -> None:
        self.assertEqual(estimation_report_errors([self.POINTS], "reviewer", "revote"), [])
        self.assertNotEqual(estimation_report_errors([self.ESTIMATE, self.POINTS], "reviewer", "revote"), [])
        self.assertNotEqual(estimation_report_errors([self.ESTIMATE], "reviewer", "revote"), [])

    def test_the_main_agent_rejects_other_reports(self) -> None:
        invocation = (
            '{"rec":"invocation","role":"reviewer","cycle":1,"verdict":"no_findings","checks_run":0,'
            '"checks_blocked":0,"dev_by_main":false}'
        )
        cases = {
            "no line": [],
            "an estimate without points": [self.ESTIMATE],
            "points without an estimate": [self.POINTS],
            "two estimates": [self.ESTIMATE, self.ESTIMATE, self.POINTS],
            "two votes": [self.ESTIMATE, self.POINTS, self.POINTS],
            "estimate and blocked": [self.ESTIMATE, self.BLOCKED],
            "points and blocked": [self.POINTS, self.BLOCKED],
            "a vote above the scale": [self.ESTIMATE, self.POINTS.replace("5", "21")],
            "another role's vote": [self.ESTIMATE, self.POINTS.replace('"reviewer"', '"qa"')],
            "story points from an estimator": [self.ESTIMATE, '{"rec":"story_points","points":5,"basis":"median"}'],
            "invocation": [invocation],
            "finding": [json.dumps({**FindingRulesTest.REVIEW})],
            "header": ['{"rec":"block","kind":"planning","requested_by":"dev"}'],
            "another role's estimate": [self.ESTIMATE.replace('"reviewer"', '"qa"'), self.POINTS],
            "analyst estimate": [self.ESTIMATE.replace('"reviewer"', '"analyst"'), self.POINTS],
            "out of bounds": [self.ESTIMATE.replace('"estimate_min":10', '"estimate_min":0'), self.POINTS],
        }

        for name, lines in cases.items():
            with self.subTest(case=name):
                self.assertNotEqual(estimation_report_errors(lines, "reviewer"), [])


class PlanningReaderTest(unittest.TestCase):
    """AC4 to AC8: one planning block, first estimate wins, derived planning status and late estimates."""

    def estimate(self, role: str, minutes: int = 20) -> str:
        return json.dumps(
            {"rec": "estimate", "role": role, "estimate_min": minutes, "estimate_usd_eq": 1, "estimate_tokens": 9000}
        )

    def invocation(self, role: str, verdict: str, dev_by_main: bool = False) -> str:
        fields = {
            "rec": "invocation",
            "role": role,
            "cycle": 1,
            "verdict": verdict,
            "checks_run": 1,
            "checks_blocked": 0,
            "dev_by_main": dev_by_main,
        }

        if dev_by_main:
            fields |= {"source": "declared", "duration_min": 30}

        return json.dumps(fields)

    def test_a_second_planning_block_is_a_duplicate_and_the_first_estimate_wins(self) -> None:
        first = planning_block("po", [self.estimate("dev", 20), self.estimate("dev", 99)])
        second = planning_block("dev", [self.estimate("qa")])

        kept, counts = reconstruct([first, second])

        self.assertEqual(counts["duplicates"], 1)
        self.assertEqual({role: record["estimate_min"] for role, record in planned_estimates(kept).items()}, {"dev": 20})

    def test_misplaced_records_are_rejected_and_the_rest_of_the_block_is_kept(self) -> None:
        planning = planning_block("dev", [self.estimate("dev"), EstimationReportTest.BLOCKED])
        cycle = ['{"rec":"block","kind":"cycle","cycle":1}', self.estimate("qa"), self.invocation("dev", "complete")]

        kept, counts = reconstruct([planning, cycle])

        self.assertEqual(counts["rejected"], 2)
        self.assertEqual(set(planned_estimates(kept)), {"dev"})
        self.assertEqual([record["rec"] for record in kept[("cycle", 1)]], ["invocation"])

    def test_unplanned_planned_not_run_and_the_main_agent_dev_run(self) -> None:
        planning = planning_block("dev", [self.estimate(role) for role in ("dev", "reviewer", "security-reviewer")])
        cycle = [
            '{"rec":"block","kind":"cycle","cycle":1}',
            self.invocation("dev", "complete", dev_by_main=True),
            self.invocation("reviewer", "no_findings"),
            self.invocation("db-reviewer", "no_findings"),
            self.invocation("architect", "none"),
        ]

        kept, _ = reconstruct([planning, cycle])

        self.assertEqual(planning_status(kept), {"db-reviewer": "unplanned", "security-reviewer": "planned_not_run"})

    def test_a_devops_estimate_stands_for_the_dev_role(self) -> None:
        planning = planning_block("dev", [self.estimate("devops")])
        cycle = ['{"rec":"block","kind":"cycle","cycle":1}', self.invocation("devops", "complete")]

        kept, _ = reconstruct([planning, cycle])

        self.assertEqual(planning_status(kept), {})

    def test_an_issue_without_planning_is_no_planning_not_all_unplanned(self) -> None:
        cycle = ['{"rec":"block","kind":"cycle","cycle":1}', self.invocation("dev", "complete")]

        kept, _ = reconstruct([cycle])

        self.assertEqual(planning_status(kept), "no_planning")

    def test_dev_and_devops_are_one_unit_unless_both_estimated(self) -> None:
        header = '{"rec":"block","kind":"cycle","cycle":1}'
        cases = {
            "devops estimate, dev invocation": (["devops"], [self.invocation("dev", "complete")], {}),
            "devops estimate, main agent as dev": (
                ["devops"], [self.invocation("dev", "complete", dev_by_main=True)], {},
            ),
            "dev estimate, devops invocation": (["dev"], [self.invocation("devops", "complete")], {}),
            "both estimated, only dev ran": (
                ["dev", "devops"], [self.invocation("dev", "complete")], {"devops": "planned_not_run"},
            ),
        }

        for name, (roles, invocations, expected) in cases.items():
            with self.subTest(case=name):
                kept, _ = reconstruct([planning_block("dev", [self.estimate(role) for role in roles]),
                                       [header, *invocations]])
                self.assertEqual(planning_status(kept), expected)

    def test_estimated_late_uses_the_earliest_doing_transition(self) -> None:
        def doing(cycle: int, at: str) -> list[str]:
            return [
                json.dumps({"rec": "block", "kind": "cycle", "cycle": cycle}),
                json.dumps({"rec": "transition", "status": "doing", "at": at}),
            ]

        kept, _ = reconstruct([doing(2, "2026-01-05T12:00:00Z"), doing(1, "2026-01-05T15:00:00Z")])
        self.assertEqual(earliest_doing(kept), "2026-01-05T15:00:00Z")
        self.assertTrue(estimated_late("2026-01-05T15:30:00Z", earliest_doing(kept)))

        same_cycle = doing(1, "2026-01-05T15:00:00Z") + ['{"rec":"transition","status":"doing","at":"2026-01-05T09:00:00Z"}']
        kept, _ = reconstruct([same_cycle])
        self.assertEqual(earliest_doing(kept), "2026-01-05T09:00:00Z")

        kept, _ = reconstruct([['{"rec":"block","kind":"cycle","cycle":1}', self.invocation("dev", "complete")]])
        self.assertIsNone(earliest_doing(kept))
        self.assertIsNone(estimated_late("2026-01-05T15:30:00Z", earliest_doing(kept)))

    def test_the_first_move_to_doing_is_the_board_event_and_the_transition_only_without_one(self) -> None:
        kept, _ = reconstruct([[
            '{"rec":"block","kind":"cycle","cycle":1}',
            '{"rec":"transition","status":"doing","at":"2026-01-05T15:00:00Z"}',
        ]])
        # A return to Doing is a later event.
        board = ["2026-01-06T09:00:00Z", "2026-01-05T15:02:00Z"]

        self.assertEqual(first_doing(board, kept), "2026-01-05T15:02:00Z")
        self.assertEqual(first_doing([], kept), "2026-01-05T15:00:00Z")
        self.assertIsNone(first_doing([], {}))
        # The skewed transition alone would mark this issue as late.
        self.assertFalse(estimated_late("2026-01-05T15:01:00Z", first_doing(board, kept)))
        self.assertTrue(estimated_late("2026-01-05T15:01:00Z", first_doing([], kept)))
        self.assertFalse(estimated_late("2026-01-05T15:02:00Z", first_doing(board, kept)))

    def test_a_blocked_estimate_in_any_published_block_is_rejected(self) -> None:
        for header in ('{"rec":"block","kind":"cycle","cycle":1}', '{"rec":"block","kind":"planning","requested_by":"po"}'):
            with self.subTest(header=header):
                _, counts = reconstruct([[header, EstimationReportTest.BLOCKED]])
                self.assertEqual(counts["rejected"], 1)
                self.assertNotEqual(block_layout_errors([header, EstimationReportTest.BLOCKED]), [])

    def test_a_second_planning_block_is_a_duplicate_whatever_its_requested_by(self) -> None:
        kept, counts = reconstruct([planning_block("po", [self.estimate("dev")]),
                                    planning_block("dev", [self.estimate("qa")])])
        self.assertEqual(counts["duplicates"], 1)
        self.assertEqual(set(planned_estimates(kept)), {"dev"})

    def test_estimated_late_compares_the_comment_with_the_doing_transition(self) -> None:
        self.assertTrue(estimated_late("2026-01-05T15:01:00Z", "2026-01-05T15:00:00Z"))
        self.assertFalse(estimated_late("2026-01-05T14:59:00Z", "2026-01-05T15:00:00Z"))
        # A local block has no trustworthy creation time.
        self.assertIsNone(estimated_late(None, "2026-01-05T15:00:00Z"))


class ReaderSequenceTest(unittest.TestCase):
    """A synthetic issue history: planning, cycles 1 and 2, then a duplicate cycle 1 block."""

    BLOCKS = [
        [
            '{"rec":"block","kind":"planning","requested_by":"dev"}',
            '{"rec":"estimate","role":"dev","estimate_min":30,"estimate_usd_eq":1,"estimate_tokens":50000}',
        ],
        [
            '{"rec":"block","kind":"cycle","cycle":1}',
            '{"rec":"invocation","role":"reviewer","cycle":1,"verdict":"findings","checks_run":2,"checks_blocked":0,"dev_by_main":false}',
            '{"rec":"finding","role":"reviewer","cycle":1,"id":"F1","kind":"defect","severity":"high","test_bug":false}',
            '{"rec":"resolution","id":"F1","resolution":"applied"}',
            '{"rec":"transition","status":"doing","at":"2026-01-05T15:00:00Z"}',
        ],
        [
            '{"rec":"block","kind":"cycle","cycle":2}',
            '{"rec":"invocation","role":"qa","cycle":2,"verdict":"ready","checks_run":5,"checks_blocked":0,"dev_by_main":false}',
            '{"rec":"finding","role":"qa","cycle":2,"id":"F1","kind":"improvement","severity":"low","test_bug":false}',
            '{"rec":"resolution","id":"F1","resolution":"applied"}',
            '{"rec":"transition","status":"to_homologation","at":"2026-01-05T17:00:00Z"}',
        ],
        [
            '{"rec":"block","kind":"cycle","cycle":1}',
            '{"rec":"invocation","role":"dev","cycle":1,"verdict":"complete","checks_run":3,"checks_blocked":0,"dev_by_main":false}',
        ],
    ]

    def test_every_block_is_valid(self) -> None:
        for lines in self.BLOCKS:
            self.assertEqual(block_layout_errors(lines), [])
            for line in lines:
                self.assertEqual(parse_line(line)[1], [], line)

    def test_cycles_come_from_headers_and_the_first_duplicate_wins(self) -> None:
        kept, counts = reconstruct(self.BLOCKS)

        self.assertEqual(list(kept), [("planning", None), ("cycle", 1), ("cycle", 2)])
        self.assertEqual(counts, {"duplicates": 1, "rejected": 0, "invalid_findings": 1, "invalid_resolutions": 1})
        self.assertEqual([r["role"] for r in kept[("cycle", 1)] if r["rec"] == "invocation"], ["reviewer"])
        self.assertEqual([r for r in kept[("cycle", 2)] if r["rec"] in {"finding", "resolution"}], [])
        self.assertEqual(final_resolutions(kept), {"F1": "applied"})

    def test_a_resolution_next_to_only_a_malformed_finding_line_is_invalid(self) -> None:
        cycle_1 = self.BLOCKS[1]
        malformed_f1 = '{"rec":"finding","role":"qa","cycle":2,"id":"F1","kind":"defect","severity":"low","test_bug":"no"}'
        cycle_2 = [
            '{"rec":"block","kind":"cycle","cycle":2}',
            malformed_f1,
            '{"rec":"resolution","id":"F1","resolution":"rejected","reason":"wrong"}',
        ]
        kept, counts = reconstruct([cycle_1, cycle_2])

        self.assertEqual((counts["rejected"], counts["invalid_resolutions"]), (1, 1))
        self.assertEqual(final_resolutions(kept), {"F1": "applied"})

    def test_rejected_lines_are_counted_and_dropped(self) -> None:
        bad = '{"rec":"transition","status":"doing","at":"2026-01-05T15:00:00Z","note":"x"}'
        kept, counts = reconstruct([self.BLOCKS[1] + [bad, "not json"]])

        self.assertEqual(counts["rejected"], 2)
        self.assertEqual(len(kept[("cycle", 1)]), len(self.BLOCKS[1]) - 1)

    def test_a_comment_block_wins_over_a_local_block_and_ties_break_by_comment_id(self) -> None:
        local_cycle_1 = ['{"rec":"block","kind":"cycle","cycle":1}', self.BLOCKS[3][1]]
        sources = [
            ("local", "", 0, local_cycle_1),
            ("comment", "2026-01-05T15:01:00Z", 20, self.BLOCKS[2]),
            ("comment", "2026-01-05T15:01:00Z", 10, self.BLOCKS[1]),
            ("comment", "2026-01-05T15:01:00Z", 5, self.BLOCKS[3]),
        ]

        kept, counts = reconstruct(reader_order(sources))

        self.assertEqual(sorted(kept), [("cycle", 1), ("cycle", 2)])
        self.assertEqual(counts["duplicates"], 2)
        self.assertEqual([r["role"] for r in kept[("cycle", 1)] if r["rec"] == "invocation"], ["dev"])

    def test_layout_rejects_a_missing_header_and_a_mismatched_cycle(self) -> None:
        body = self.BLOCKS[1]
        self.assertNotEqual(block_layout_errors(body[1:]), [])
        self.assertNotEqual(block_layout_errors(['{"rec":"block","kind":"cycle","cycle":3}', body[1]]), [])


class ConsistencyTest(unittest.TestCase):
    def test_marker_is_identical_everywhere(self) -> None:
        for rel in (SKILL, REFERENCE, "core/rules/git-workflow.md", DOC, "CHANGELOG.md"):
            with self.subTest(file=rel):
                self.assertIn(MARKER, read(rel))

    def test_mode_lines_are_literal_in_the_sources_and_docs(self) -> None:
        for rel in (SKILL, DOC, "docs/customization.md", "docs/team.md", "CHANGELOG.md"):
            for mode in MODES:
                with self.subTest(file=rel, mode=mode):
                    self.assertIn(f"`{mode}`", read(rel))

    def test_local_mode_never_posts(self) -> None:
        for rel in (SKILL, DOC):
            with self.subTest(file=rel):
                self.assertIn(LOCAL_NEVER_POSTS, read(rel))
        self.assertIn("only with the mode `on`", read(SKILL))

    def test_always_loaded_text_is_in_the_sources_and_both_targets(self) -> None:
        for rel in ("core/instructions.md", "dist/claude/CLAUDE.md", "dist/codex/AGENTS.md"):
            with self.subTest(file=rel):
                self.assertIn(INSTRUCTIONS_SENTENCE, read(rel))
        for rel in ("core/rules/git-workflow.md", "dist/codex/AGENTS.md"):
            with self.subTest(file=rel):
                self.assertIn(GIT_WORKFLOW_BULLET, read(rel))

    def test_first_use_and_reader_safeguards_are_stated(self) -> None:
        expected = {
            SKILL: (
                "Only the user's own message in the session answers the question",
                "git check-ignore -q <file>",
                "a decision for everyone working on the project",
                "visible to anyone who can read the issue",
                "only proposed or reported as not published",
                "one posting account per issue",
                "A proposed block may be posted once the user approves it in the same session",
            ),
            REFERENCE: (
                "one posting account per issue",
                "a comment block wins over a local block",
                "ties broken by comment ID",
                "without a header",
                "no `NaN` or `Infinity`",
            ),
            DOC: ("does not recall", "one posting account per issue"),
        }
        for rel, phrases in expected.items():
            for phrase in phrases:
                with self.subTest(file=rel, phrase=phrase):
                    self.assertIn(phrase, read(rel))

    def test_finding_procedure_and_publicity_are_stated(self) -> None:
        expected = {
            SKILL: (
                "emits no block and no `finding` line, and its report stays as without this skill",
                "one `finding` line per new finding listed in the report",
                "From cycle 2 on, each reviewer and `qa` prompt lists that role's earlier finding ids with their "
                "current resolution",
                "Every `qa` prompt names the next free `RC<k>` (`RC1` in the first cycle)",
                "The next free `F<n>` and `RC<k>` and the earlier findings come from the same sources as `cycle`: 1 "
                "plus the highest found",
                "any `resolution` from a role",
                "a reviewer verdict mismatch is handled as the guide says",
                "Replace each role's local finding label with the next free issue-wide `F<n>`, in the order you "
                "accept them, changing no other field",
                "your `resolution` for each finding of this cycle (`open` while undecided)",
                "The block closing the last cycle leaves every finding of the issue with a resolution",
                "every finding's role, kind, severity, classification and resolution with its rejection reason, open "
                "and deferred ones included, visible to anyone who can read the issue, so on a public repository "
                "`local` is recommended",
                "follows [the estimation mode](references/estimation.md#estimation-mode) instead",
            ),
            REFERENCE: (
                "A repeated `finding` `id`, after dropping duplicate blocks: the one in the lowest `cycle` wins, then "
                "the first in line order within the block",
                "within a block the first for an `id` wins; across blocks the one in the highest `cycle` wins",
                "has no valid `finding` in the same or an earlier block",
                "when its own block has `finding` lines with that `id` and all of them were invalid or duplicates",
                "A finding without a valid resolution counts as unresolved; its block stays valid",
                "the highest-cycle kept block",
                "after one where the latest resolution among its findings was `applied`; recurrences count once per "
                "distinct key",
                "`applied`: decided to change in this issue",
                "`out_of_scope`: valid but outside this issue, with no follow-up",
                "count once per distinct `root_cause_key`",
                "a decision taken after the last published block is not recorded",
                "every type is emitted now, so none remains",
            ),
            DOC: (
                "prefer `local` there",
                "finding descriptions and file locations",
                "## Findings",
                "classification (the test bug details) and its `resolution` with the rejection reason, including open "
                "and deferred findings",
                "they are not meant for evaluating people",
            ),
            "CHANGELOG.md": ("its resolution with the rejection reason, open and\n  deferred ones included",),
        }

        for rel, phrases in expected.items():
            for phrase in phrases:
                with self.subTest(file=rel, phrase=phrase):
                    self.assertIn(phrase, read(rel))

        self.assertNotIn("Not emitted yet (classification step)", read(REFERENCE))
        self.assertNotIn("findings are defined for later steps", read(SKILL) + read("docs/team.md"))

    def test_no_text_says_estimates_are_not_emitted_yet(self) -> None:
        """AC10: the estimation step emits estimates; no source or doc keeps the old wording."""
        stale = ("not emitted", "reserved for the estimation step", "not used yet", "defined for a later step")

        for rel in (SKILL, REFERENCE, DOC, "docs/team.md", "docs/benchmark/measurement-plan.md"):
            for phrase in stale:
                with self.subTest(file=rel, phrase=phrase):
                    self.assertNotIn(phrase, " ".join(read(rel).split()))

    def test_changelog_and_decision_record_describe_finding_classification(self) -> None:
        unreleased = read("CHANGELOG.md").split("## Unreleased", 1)[1].split("\n## ", 1)[0]
        self.assertIn("`references/findings.md`", unreleased)
        self.assertNotIn("finding records are defined but not emitted", " ".join(unreleased.split()))
        decision = read("docs/decisions/0006-process-metrics-instrument.md")
        self.assertIn("## Amendment: finding classification (#81)", decision)

    def test_skill_is_listed_with_the_global_skills(self) -> None:
        self.assertRegex(read("core/instructions.md"), r"- Global skills: [^\n]*`process-metrics`")

    def test_skill_is_model_invocable_on_both_targets(self) -> None:
        self.assertNotIn("disable-model-invocation", read(SKILL))
        self.assertFalse((REPO_ROOT / "core/skills/process-metrics/agents/openai.yaml").exists())

    def test_no_template_or_installed_file_chooses_a_mode(self) -> None:
        """Only a project's own instructions choose the mode; no global file or template carries a bare mode line."""
        files = [
            REPO_ROOT / "docs/templates/project/AGENTS.md",
            *(REPO_ROOT / "core").rglob("*.md"),
            *(REPO_ROOT / "dist").rglob("*.md"),
        ]
        offenders = [
            path.relative_to(REPO_ROOT).as_posix()
            for path in files
            if any(line.strip().lstrip("-* ").strip("`").strip() in MODES for line in path.read_text().splitlines())
        ]
        self.assertEqual(offenders, [])
        self.assertIn("process-metrics", read("docs/templates/project/AGENTS.md"))


if __name__ == "__main__":
    unittest.main()
