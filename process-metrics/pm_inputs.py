"""The inputs of the extractor: the owner's config, the GitHub exports and the local record files.

Everything is checked before anything is written. Comments by logins outside the trusted list are
never interpreted: only their shape is checked, as for the rest of the export.
"""

from __future__ import annotations

import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from pathlib import Path

from pm_files import InputError, list_directory, read_bytes, read_json, read_json_lines
from pm_reader import COMMENT, MARKER, Block, BoardEvent, LabelEvent, comment_lines, local_blocks
from pm_records import is_timestamp

CONFIG = "config"
LOCAL_DIR = "local-dir"
KINDS = ("own", "client")
ALIAS = re.compile(r"[a-z0-9][a-z0-9-]{0,31}")
LOGIN = re.compile(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}")
REPOSITORY = re.compile(r"[A-Za-z0-9_.-]{1,100}/[A-Za-z0-9_.-]{1,100}")
PROJECT = re.compile(r"PVT_[A-Za-z0-9_-]{1,100}")
LOCAL_FILE = re.compile(r"([1-9][0-9]{0,9})\.jsonl")
NOT_SANITIZED = re.compile(r"[^a-z0-9-]")
SANITIZED_LENGTH = 32
SCOPE_CHANGE = "scope-change"
ESCAPED_DEFECT = "escaped-defect"
USER = "User"
# Why a closed issue was closed; REOPENED belongs to an open one.
CLOSED_REASONS = {"COMPLETED": "completed", "NOT_PLANNED": "not_planned", "DUPLICATE": "duplicate", "REOPENED": None}
BOARD_EVENT = "ProjectV2ItemStatusChangedEvent"
REFERENCE_EVENT = "CrossReferencedEvent"
ISSUE_SOURCE = "Issue"
LABEL_EVENTS = {"LabeledEvent": True, "UnlabeledEvent": False}
NULLABLE_TEXT = (str, type(None))
NULLABLE_OBJECT = (dict, type(None))


@dataclass(frozen=True)
class Repo:
    """<escaped_tracking_since> is the first second of the configured day."""

    alias: str
    kind: str
    project: str | None = None
    skip_issues: frozenset = frozenset()
    escaped_tracking_since: str | None = None


@dataclass(frozen=True)
class Config:
    """<repos> is keyed by the lowercase owner/name and <trusted> holds lowercase logins."""

    trusted: frozenset
    repos: Mapping[str, Repo]


@dataclass
class Issue:
    """<exported> is False for an issue known only from a local file: its board, labels and references are
    unknown. A <skipped> issue was not read and emits no row. <labels> and <escaped> are the events of the
    `scope-change` and `escaped-defect` labels by trusted logins, <escaped_untrusted> those of the latter by
    anyone else, and <references> the numbers of the issues of its repository that a trusted login made
    mention it."""

    repo: Repo
    number: int
    exported: bool = False
    skipped: bool = False
    created_at: str | None = None
    closed_at: str | None = None
    closed_reason: str | None = None
    blocks: list[Block] = field(default_factory=list)
    malformed: int = 0
    edited: int = 0
    board: list[BoardEvent] = field(default_factory=list)
    labels: list[LabelEvent] = field(default_factory=list)
    escaped: list[LabelEvent] = field(default_factory=list)
    escaped_untrusted: list[LabelEvent] = field(default_factory=list)
    references: set[int] = field(default_factory=set)


def sanitize(name: str) -> str:
    """The contract's form of an owner or repository name in prompts and in the local file path."""
    return NOT_SANITIZED.sub("-", name.lower())[:SANITIZED_LENGTH]


def _get(node: object, key: str, kinds, place: str):
    if not isinstance(node, dict) or key not in node:
        raise InputError(place, "missing_field")

    if not isinstance(node[key], kinds) or (isinstance(node[key], bool) and kinds is not bool):
        raise InputError(place, "invalid_field")

    return node[key]


def _timestamp(node: object, key: str, place: str, nullable: bool = False) -> str | None:
    value = _get(node, key, NULLABLE_TEXT if nullable else str, place)

    if value is not None and not is_timestamp(value):
        raise InputError(place, "invalid_field")

    return value


def _number(node: object, place: str) -> int:
    number = _get(node, "number", int, place)

    if number < 1:
        raise InputError(place, "invalid_field")

    return number


# Config


def _only_keys(node: dict, allowed: Iterable[str], place: str) -> None:
    if set(node) - set(allowed):
        raise InputError(place, "unknown_field")


def _load_repo(entry: object, names: list[str], place: str) -> Repo:
    alias = _get(entry, "alias", str, place)
    kind = _get(entry, "kind", str, place)
    _only_keys(entry, ("alias", "kind", "project", "skip_issues", "escaped_tracking_since"), place)
    project = _get(entry, "project", str, place) if "project" in entry else None

    if not ALIAS.fullmatch(alias):
        raise InputError(place, "invalid_alias")

    if alias in names:
        raise InputError(place, "alias_reveals_a_name")

    if kind not in KINDS or (project is not None and not PROJECT.fullmatch(project)):
        raise InputError(place, "invalid_field")

    return Repo(alias, kind, project, _load_skipped(entry, place), _load_tracking_start(entry, place))


def _load_skipped(entry: dict, place: str) -> frozenset:
    numbers = _get(entry, "skip_issues", list, place) if "skip_issues" in entry else []

    if not all(isinstance(number, int) and not isinstance(number, bool) and number > 0 for number in numbers):
        raise InputError(place, "invalid_field")

    if len(set(numbers)) != len(numbers):
        raise InputError(place, "repeated_skip_issue")

    return frozenset(numbers)


def _load_tracking_start(entry: dict, place: str) -> str | None:
    if "escaped_tracking_since" not in entry:
        return None

    start = f"{_get(entry, 'escaped_tracking_since', str, place)}T00:00:00Z"

    if not is_timestamp(start):
        raise InputError(place, "invalid_field")

    return start


def _load_trusted(config: object) -> frozenset:
    logins = _get(config, "trusted_logins", list, CONFIG)

    if not logins:
        raise InputError(CONFIG, "empty_trust_list")

    if not all(isinstance(login, str) and LOGIN.fullmatch(login) for login in logins):
        raise InputError(CONFIG, "invalid_trusted_login")

    return frozenset(login.lower() for login in logins)


def load_config(path: Path) -> Config:
    config = read_json(path, CONFIG)
    trusted = _load_trusted(config)
    entries = _get(config, "repos", dict, CONFIG)
    _only_keys(config, ("trusted_logins", "repos"), CONFIG)

    if not entries:
        raise InputError(CONFIG, "no_repository")

    if not all(REPOSITORY.fullmatch(name) for name in entries):
        raise InputError(CONFIG, "invalid_repository")

    # No alias may equal the sanitized owner or name of any configured repository, or a trusted login.
    names = [sanitize(part) for name in entries for part in name.split("/")] + [sanitize(login) for login in trusted]
    repos: dict[str, Repo] = {}

    for ordinal, (name, entry) in enumerate(entries.items(), start=1):
        place = f"{CONFIG}: repository {ordinal}"

        if name.lower() in repos:
            raise InputError(place, "duplicate_repository")

        repo = _load_repo(entry, names, place)

        if any(repo.alias == other.alias for other in repos.values()):
            raise InputError(place, "duplicate_alias")

        repos[name.lower()] = repo

    return Config(trusted, repos)


# Exports


def _nodes(connection: object, place: str) -> list:
    """The nodes of a nested connection, which must be complete."""
    if _get(_get(connection, "pageInfo", dict, place), "hasNextPage", bool, place):
        raise InputError(place, "nested_page_incomplete")

    return _get(connection, "nodes", list, place)


def _login(node: object, key: str, trusted: frozenset, place: str) -> str | None:
    """The lowercase login of a trusted author or actor; None for anyone else, a deleted account or a bot."""
    account = _get(node, key, NULLABLE_OBJECT, place)

    if account is None:
        return None

    login = _get(account, "login", str, place).lower()

    is_user = _get(account, "__typename", str, place) == USER

    return login if is_user and login in trusted else None


def _read_comment(issue: Issue, node: object, trusted: frozenset, place: str) -> None:
    body = _get(node, "body", str, place)
    order = _get(node, "databaseId", int, place)
    created_at = _timestamp(node, "createdAt", place)
    edited = _timestamp(node, "lastEditedAt", place, nullable=True) is not None
    login = _login(node, "author", trusted, place)

    if login is None or not body.startswith(MARKER):
        return

    issue.edited += edited
    lines = comment_lines(body)

    if lines is None:
        issue.malformed += 1

        return

    issue.blocks.append(Block(tuple(lines), COMMENT, order, created_at, login, edited))


def _read_event(issue: Issue, node: object, trusted: frozenset, place: str) -> None:
    kind = _get(node, "__typename", str, place)

    if kind == BOARD_EVENT:
        project = _get(node, "project", NULLABLE_OBJECT, place)
        board_id = None if project is None else _get(project, "id", str, place)
        at = _timestamp(node, "createdAt", place)
        issue.board.append(BoardEvent(at, _get(node, "status", str, place), board_id))
    elif kind in LABEL_EVENTS:
        at = _timestamp(node, "createdAt", place)
        label = _get(_get(node, "label", dict, place), "name", str, place).lower()
        is_trusted = _login(node, "actor", trusted, place) is not None
        event = LabelEvent(at, LABEL_EVENTS[kind])

        if label == SCOPE_CHANGE and is_trusted:
            issue.labels.append(event)
        elif label == ESCAPED_DEFECT:
            (issue.escaped if is_trusted else issue.escaped_untrusted).append(event)


def _read_reference(issue: Issue, node: object, trusted: frozenset, place: str) -> None:
    if _get(node, "__typename", str, place) != REFERENCE_EVENT:
        return

    _timestamp(node, "createdAt", place)
    is_cross_repository = _get(node, "isCrossRepository", bool, place)
    login = _login(node, "actor", trusted, place)
    source = _get(node, "source", dict, place)

    if _get(source, "__typename", str, place) != ISSUE_SOURCE:
        return

    number = _number(source, place)

    if login is not None and not is_cross_repository and number != issue.number:
        issue.references.add(number)


def _read_issue(node: object, repo: Repo, trusted: frozenset, place: str) -> Issue:
    number = _number(node, place)

    if number in repo.skip_issues:
        return Issue(repo, number, exported=True, skipped=True)

    issue = Issue(repo, number, exported=True, created_at=_timestamp(node, "createdAt", place),
                  closed_at=_timestamp(node, "closedAt", place, nullable=True))
    issue.closed_reason = _closed_reason(node, issue.closed_at, place)

    for comment in _nodes(_get(node, "comments", dict, place), place):
        _read_comment(issue, comment, trusted, place)

    for event in _nodes(_get(node, "timelineItems", dict, place), place):
        _read_event(issue, event, trusted, place)

    for reference in _nodes(_get(node, "references", dict, place), place):
        _read_reference(issue, reference, trusted, place)

    return issue


def _closed_reason(node: object, closed_at: str | None, place: str) -> str | None:
    reason = _get(node, "stateReason", NULLABLE_TEXT, place)

    if reason is not None and reason not in CLOSED_REASONS:
        raise InputError(place, "invalid_field")

    return CLOSED_REASONS[reason] if reason is not None and closed_at is not None else None


def _read_page(page: object, repos: Mapping[str, Repo], place: str) -> tuple[Repo, bool, list]:
    """The repository, whether another page follows, and the issue nodes of one page."""
    if isinstance(page, dict) and "errors" in page:
        raise InputError(place, "graphql_errors")

    repository = _get(_get(page, "data", dict, place), "repository", dict, place)
    repo = repos.get(_get(repository, "nameWithOwner", str, place).lower())

    if repo is None:
        raise InputError(place, "unmapped_repository")

    issues = _get(repository, "issues", dict, place)
    more = _get(_get(issues, "pageInfo", dict, place), "hasNextPage", bool, place)

    return repo, more, _get(issues, "nodes", list, place)


def load_export(path: Path, config: Config, place: str) -> tuple[Repo, list[Issue]]:
    """The repository and issues of one `gh api graphql --paginate --jq` file: one repository, one page per line, with
    every page."""
    content = read_json_lines(path, place)

    if not content:
        raise InputError(place, "empty_export")

    pages = [_read_page(page, config.repos, place) for page in content]

    if len({repo for repo, _, _ in pages}) != 1:
        raise InputError(place, "several_repositories")

    # A complete run has exactly one last page.
    if [more for _, more, _ in pages].count(False) != 1:
        raise InputError(place, "incomplete_pages")

    repo = pages[0][0]
    nodes = [node for _, _, page_nodes in pages for node in page_nodes]
    issues = [
        _read_issue(node, repo, config.trusted, f"{place}: issue {ordinal}")
        for ordinal, node in enumerate(nodes, start=1)
    ]

    return repo, issues


# Local record files


def _local_repos(config: Config) -> dict[tuple[str, ...], Repo]:
    repos: dict[tuple[str, ...], Repo] = {}

    for name, repo in config.repos.items():
        key = tuple(sanitize(part) for part in name.split("/"))

        if key in repos:
            raise InputError(LOCAL_DIR, "ambiguous_sanitized_repository")

        repos[key] = repo

    return repos


def _subdirectories(path: Path) -> list[Path]:
    entries = list_directory(path, LOCAL_DIR)

    if not all(entry.is_dir(follow_symlinks=False) for entry in entries):
        raise InputError(LOCAL_DIR, "unexpected_entry")

    return [Path(entry.path) for entry in entries]


def load_local(root: Path, config: Config) -> list[Issue]:
    """One issue per `<owner>/<repo>/<n>.jsonl` file, holding only its local blocks."""
    repos = _local_repos(config)
    issues: list[Issue] = []

    for directory in (repo for owner in _subdirectories(root) for repo in _subdirectories(owner)):
        repo = repos.get((directory.parent.name, directory.name))

        for entry in list_directory(directory, LOCAL_DIR):
            match = LOCAL_FILE.fullmatch(entry.name)
            place = f"{LOCAL_DIR}: file {len(issues) + 1}"

            if match is None or not entry.is_file(follow_symlinks=False):
                raise InputError(place, "unexpected_entry")

            if repo is None:
                raise InputError(place, "unconfigured_repository")

            issues.append(_read_local(Path(entry.path), repo, int(match.group(1)), place))

    return issues


def _read_local(path: Path, repo: Repo, number: int, place: str) -> Issue:
    if number in repo.skip_issues:
        return Issue(repo, number, skipped=True)

    # A byte that is not UTF-8 can only make its own line invalid.
    text = read_bytes(path, place).decode("utf-8", errors="replace")

    return Issue(repo, number, blocks=local_blocks(text))


def merge_issues(exports: Iterable[tuple[str, list[Issue]]], local: Iterable[Issue]) -> list[Issue]:
    """Every exported issue, with the blocks of its local file, and every issue that has only a local file."""
    found: dict[tuple[str, int], Issue] = {}

    for place, issues in exports:
        for ordinal, issue in enumerate(issues, start=1):
            key = (issue.repo.alias, issue.number)

            if key in found:
                raise InputError(f"{place}: issue {ordinal}", "repeated_issue")

            found[key] = issue

    for issue in local:
        exported = found.setdefault((issue.repo.alias, issue.number), issue)

        if exported is not issue:
            exported.blocks += issue.blocks

    return [found[key] for key in sorted(found)]
