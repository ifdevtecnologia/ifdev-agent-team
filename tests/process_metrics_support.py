"""Synthetic inputs of the process-metrics extractor tests: records, comments, exports and the run itself.
Everything is generated in temporary directories; nothing is fetched."""

from __future__ import annotations

import contextlib
import csv
import io
import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
EXTRACTOR_DIR = REPO_ROOT / "process-metrics"
sys.path.insert(0, str(EXTRACTOR_DIR))

import pm_extract  # noqa: E402

MARKER = "<!-- process-metrics v1 -->"
LOGIN = "octo-user"
REPO = "example-owner/example-repo"
CONFIG = {"trusted_logins": [LOGIN], "repos": {REPO: {"alias": "p1", "kind": "own", "project": "PVT_board1"}}}
T = "2026-01-05T{}:00Z"


def at(clock: str) -> str:
    return T.format(clock)


def line(**fields: object) -> str:
    return json.dumps(fields, separators=(",", ":"))


def header(cycle: int) -> str:
    return line(rec="block", kind="cycle", cycle=cycle)


def estimate(role: str, minutes: float = 30, usd: float = 1.5, tokens: int = 50000) -> str:
    return line(rec="estimate", role=role, estimate_min=minutes, estimate_usd_eq=usd, estimate_tokens=tokens)


def planning(*roles: str, requested_by: str = "po") -> list[str]:
    return [line(rec="block", kind="planning", requested_by=requested_by), *(estimate(role) for role in roles)]


def invocation(role: str, cycle: int, verdict: str, minutes: float | None = None) -> str:
    declared = {} if minutes is None else {"source": "declared", "duration_min": minutes}

    return line(rec="invocation", role=role, cycle=cycle, verdict=verdict, checks_run=1, checks_blocked=0,
                dev_by_main=minutes is not None, **declared)


def transition(status: str, moment: str) -> str:
    return line(rec="transition", status=status, at=moment)


def finding(finding_id: str, cycle: int, role: str = "reviewer", kind: str = "defect", **fields: object) -> str:
    return line(**{"rec": "finding", "role": role, "cycle": cycle, "id": finding_id, "kind": kind,
                   "severity": "low", "test_bug": False, **fields})


def bug(finding_id: str, cycle: int, key: str) -> str:
    return finding(finding_id, cycle, "qa", test_bug=True, criterion="AC1", criterion_type="main",
                   **{"class": "main"}, evidence="failing_test", root_cause_key=key)


def resolution(finding_id: str, value: str, **fields: object) -> str:
    return line(rec="resolution", id=finding_id, resolution=value, **fields)


def body(lines: list[str]) -> str:
    return "\n".join([MARKER, "```jsonl", *lines, "```"])


def comment(lines: list[str] | str, created: str, order: int = 1, login: str | None = LOGIN, edited: str | None = None,
            typename: str = "User") -> dict:
    author = None if login is None else {"login": login, "__typename": typename}

    return {"databaseId": order, "createdAt": created, "lastEditedAt": edited, "author": author,
            "body": lines if isinstance(lines, str) else body(lines)}


def board(status: str, moment: str, project: str | None = "PVT_board1") -> dict:
    return {"__typename": "ProjectV2ItemStatusChangedEvent", "createdAt": moment, "status": status,
            "project": None if project is None else {"id": project}}


def label(moment: str, added: bool = True, login: str | None = LOGIN, name: str = "scope-change") -> dict:
    return {"__typename": "LabeledEvent" if added else "UnlabeledEvent", "createdAt": moment, "label": {"name": name},
            "actor": None if login is None else {"__typename": "User", "login": login}}


def connection(nodes: list, more: bool = False) -> dict:
    return {"pageInfo": {"hasNextPage": more}, "nodes": nodes}


def issue(number: int, comments: list[dict] = (), events: list[dict] = (), closed: str | None = None,
          reason: str | None = None) -> dict:
    return {"number": number, "closedAt": closed, "stateReason": reason, "comments": connection(list(comments)),
            "timelineItems": connection(list(events))}


def page(issues: list[dict], more: bool = False, repo: str = REPO) -> dict:
    return {"data": {"repository": {"nameWithOwner": repo, "issues": {
        "pageInfo": {"hasNextPage": more, "endCursor": "c"}, "nodes": issues}}}}


def json_lines(content: object) -> str:
    """One compact page per line, as `gh api --jq` prints them; text as it is."""
    return content if isinstance(content, str) else "".join(f"{json.dumps(item)}\n" for item in content)


class ExtractorTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="process-metrics-test-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.out = self.tmp / "out"
        self.stdout = self.stderr = ""

    def write(self, name: str, content: object) -> Path:
        path = self.tmp / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content if isinstance(content, str) else json.dumps(content), encoding="utf-8")

        return path

    def local(self, number: int, *blocks: list[str], repo: str = REPO) -> Path:
        self.write(f"local/{repo}/{number}.jsonl", "".join(f"{text}\n" for lines in blocks for text in lines))

        return self.tmp / "local"

    def run_main(self, *argv: object) -> int:
        out, err = io.StringIO(), io.StringIO()

        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            status = pm_extract.main([str(arg) for arg in argv])

        self.stdout, self.stderr = out.getvalue(), err.getvalue()

        return status

    def run_pages(self, *exports: object, config: object = CONFIG, local_dir: Path | None = None) -> int:
        """Runs the extractor on export contents (each a list of pages, or the file's text)."""
        argv: list[object] = ["--config", self.write("config.json", config), "--out", self.out]

        for ordinal, content in enumerate(exports, start=1):
            argv += ["--export", self.write(f"export-{ordinal}.jsonl", json_lines(content))]

        return self.run_main(*argv, *(["--local-dir", local_dir] if local_dir else []))

    def extract(self, *issues: dict, config: object = CONFIG, local_dir: Path | None = None) -> None:
        self.assertEqual(self.run_pages([page(list(issues))], config=config, local_dir=local_dir), 0, self.stderr)

    def rows(self, name: str) -> list[dict[str, str]]:
        with (self.out / f"{name}.csv").open(encoding="utf-8", newline="") as stream:
            return list(csv.DictReader(stream))

    def issue_row(self, *comments: dict, events: list[dict] = (), **kwargs: object) -> dict[str, str]:
        """The issues.csv row of one issue with these comments and events."""
        self.extract(issue(1, list(comments), list(events)), **kwargs)

        return self.rows("issues")[0]

    def assert_refused(self, status: int, category: str) -> None:
        self.assertEqual(status, 2, self.stdout + self.stderr)
        self.assertIn(category, self.stderr)
        self.assertEqual(self.stdout, "")
        self.assertFalse(self.out.exists() and any(self.out.iterdir()))
