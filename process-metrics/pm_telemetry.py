"""From the invocations of local transcripts to runs (issue #83): each one's issue, phase and cost, and the
runs of an earlier extraction whose transcript is gone."""

from __future__ import annotations

import re
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path

from pm_files import InputError
from pm_inputs import Config, Repo, sanitize
from pm_runs import (
    AMBIGUOUS,
    ESTIMATION,
    EXECUTION,
    LINKED,
    LINKS,
    NO_LINE,
    PREVIOUS,
    UNCONFIGURED,
    Run,
    load_previous,
    second_of,
)
from pm_shared import (
    DEFAULT_IDLE_CAP_MS,
    FLOAT_DECIMALS,
    MAIN,
    OTHER,
    MessageUsage,
    PriceRow,
    PriceTableError,
    TokenCounts,
    cost_of,
    load_prices,
    prices_for,
    resolve_version,
)
from pm_transcripts import COUNTERS, Invocation, read_invocations

PHASES = {"estimate": ESTIMATION, "execute": EXECUTION}
DEFAULT_IDLE_CAP_SECONDS = str(DEFAULT_IDLE_CAP_MS // 1000)
IDLE_CAP_SECONDS = re.compile(r"[1-9][0-9]{0,8}")
MS_PER_MINUTE = 60_000
REPEATED = "invocations_repeated_across_transcripts"
SKIPPED_ISSUE = "invocations_skipped_issue"
PREVIOUS_KEPT = "previous_rows_kept"
PREVIOUS_SKIPPED_ISSUE = "previous_rows_skipped_issue"

Row = Mapping[str, object]


@dataclass(frozen=True)
class Options:
    """What the owner passed, unchecked."""

    directories: Sequence[Path] = ()
    previous: Path | None = None
    idle_cap_seconds: str = DEFAULT_IDLE_CAP_SECONDS
    price_table_version: str | None = None


@dataclass(frozen=True)
class Telemetry:
    runs: list[Run]
    counts: Counter


@dataclass(frozen=True)
class _Prices:
    version: str
    versions: frozenset
    models: frozenset
    table: Mapping[str, PriceRow]


def _load_prices(version: str | None) -> _Prices:
    try:
        rows = load_prices()
    except PriceTableError:
        raise InputError("price-table", "invalid") from None

    try:
        resolved = resolve_version(rows, version)
    except PriceTableError:
        raise InputError("price-table-version", "unknown_or_ambiguous") from None

    return _Prices(
        resolved,
        frozenset(row.version for row in rows),
        frozenset(row.model_id for row in rows),
        prices_for(rows, resolved),
    )


def _idle_cap(text: str) -> int:
    if not IDLE_CAP_SECONDS.fullmatch(text):
        raise InputError("idle-cap-seconds", "not_a_positive_integer")

    return int(text)


def _repos_by_name(config: Config) -> dict[str, list[Repo]]:
    """The configured repositories by the sanitized name that prompts use, which does not hold the owner."""
    found: dict[str, list[Repo]] = {}

    for name, repo in config.repos.items():
        found.setdefault(sanitize(name.split("/")[1]), []).append(repo)

    return found


def _link(line: Sequence[str] | None, repos: Mapping[str, list[Repo]]) -> tuple[str, Repo | None]:
    if line is None:
        return NO_LINE, None

    named = repos.get(line[0], [])

    if len(named) == 1:
        return LINKED, named[0]

    return (AMBIGUOUS if named else UNCONFIGURED), None


def _minutes(milliseconds: int) -> float:
    return round(milliseconds / MS_PER_MINUTE, FLOAT_DECIMALS)


def _model_cells(messages: Iterable[MessageUsage], prices: _Prices) -> dict[str, object]:
    """Only a model of the price table is named; with several models, none is."""
    models = {message.model for message in messages if message.tokens != TokenCounts()}

    if len(models) == 1:
        model = models.pop()

        return {"model_id": model if model in prices.table else OTHER, "models": 1}

    return {"model_id": None, "models": len(models)}


def _run(invocation: Invocation, link: str, repo: Repo | None, idle_cap_s: int, prices: _Prices) -> Run:
    """Numbers are rounded as they are written, so a run read back from the file is the same run."""
    cost = cost_of(invocation.messages, prices.table)
    issue_cells = {} if repo is None else {
        "repo_alias": repo.alias,
        "issue_number": int(invocation.line[1]),
        "phase": PHASES[invocation.line[2]],
        "started_at": invocation.started_at,
        "ended_at": None if invocation.ended_at is None else second_of(invocation.ended_at),
    }

    return Run(
        link=link,
        role=invocation.role,
        active_min=_minutes(invocation.time.active),
        human_wait_min=_minutes(invocation.time.human_wait),
        idle_min=_minutes(invocation.time.idle),
        idle_cap_s=idle_cap_s,
        tokens=sum((message.tokens for message in invocation.messages), TokenCounts()),
        cost_usd_eq=None if cost is None else round(cost, FLOAT_DECIMALS),
        price_table_version=prices.version,
        incomplete=invocation.incomplete,
        **_model_cells(invocation.messages, prices),
        **issue_cells,
    )


def _is_skipped(run: Run, repos: Mapping[str, Repo]) -> bool:
    return run.repo_alias is not None and run.issue_number in repos[run.repo_alias].skip_issues


def _checked_previous(path: Path, repos: Mapping[str, Repo], prices: _Prices) -> list[Run]:
    runs = load_previous(path)

    if any(run.repo_alias not in repos for run in runs):
        raise InputError(PREVIOUS, "unconfigured_alias")

    if any(run.model_id not in (None, OTHER, *prices.models) for run in runs):
        raise InputError(PREVIOUS, "unknown_model")

    if any(run.price_table_version not in prices.versions for run in runs):
        raise InputError(PREVIOUS, "unknown_price_table_version")

    return runs


def _identity(run: Run) -> tuple:
    return run.repo_alias, run.issue_number, run.role, run.phase, run.started_at


def load_telemetry(options: Options, config: Config) -> Telemetry | None:
    """The runs of the transcripts and of the previous file; None when neither was given."""
    idle_cap_s = _idle_cap(options.idle_cap_seconds)
    is_active = bool(options.directories) or options.previous is not None

    if not is_active and options.price_table_version is None:
        return None

    prices = _load_prices(options.price_table_version)

    if not is_active:
        return None

    counts: Counter = Counter()
    aliases = {repo.alias: repo for repo in config.repos.values()}
    previous = _checked_previous(options.previous, aliases, prices) if options.previous is not None else []
    names = _repos_by_name(config)
    fresh = []
    # A copy has no row, but its transcript exists, so an earlier row of it is not kept.
    identities = set()

    for invocation in read_invocations(options.directories, idle_cap_s * 1000, counts):
        run = _run(invocation, *_link(invocation.line, names), idle_cap_s, prices)
        identities.add(_identity(run))
        counts[REPEATED] += invocation.repeated

        if not invocation.repeated:
            fresh.append(run)

    gone = [run for run in previous if _identity(run) not in identities]
    kept = [run for run in gone if not _is_skipped(run, aliases)]
    runs = [run for run in fresh if not _is_skipped(run, aliases)]
    counts[SKIPPED_ISSUE] = len(fresh) - len(runs)
    counts[PREVIOUS_KEPT] = len(kept)
    counts[PREVIOUS_SKIPPED_ISSUE] = len(gone) - len(kept)

    return Telemetry(runs + kept, counts)


# Summary


def _missing(role_rows: Iterable[Row]) -> int:
    """How many recorded invocations of subagents have no transcript, per issue and role."""
    shortfall: Counter = Counter()

    for row in role_rows:
        if row["phase"] == EXECUTION and row["role"] != MAIN:
            key = (row["repo_alias"], row["issue_number"], row["role"])
            shortfall[key] += row["invocations"] - row["invocations_by_main"] - row["invocations_transcript"]

    return sum(max(0, count) for count in shortfall.values())


def summary_lines(counts: Counter, run_rows: Sequence[Row], role_rows: Iterable[Row]) -> list[str]:
    links = Counter(row["link"] for row in run_rows)
    unassigned = sum(
        row["link"] == LINKED and row["phase"] == EXECUTION and row["cycle"] is None for row in run_rows
    )
    values = {
        **{name: counts[name] for name in COUNTERS},
        **{f"invocations_{link}": links[link] for link in LINKS},
        REPEATED: counts[REPEATED],
        SKIPPED_ISSUE: counts[SKIPPED_ISSUE],
        "invocations_without_cycle": unassigned,
        "invocations_incomplete": sum(row["incomplete"] for row in run_rows),
        "invocations_unpriced": sum(row["cost_usd_eq"] is None for row in run_rows),
        "invocations_missing": _missing(role_rows),
        PREVIOUS_KEPT: counts[PREVIOUS_KEPT],
        PREVIOUS_SKIPPED_ISSUE: counts[PREVIOUS_SKIPPED_ISSUE],
    }

    return [f"{name}: {value}" for name, value in values.items()] + ["cost_unit: API-equivalent USD"]
