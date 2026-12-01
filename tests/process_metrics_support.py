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


def invocation(role: str, cycle: int, verdict: str, minutes: float | None = None, run: int = 1, blocked: int = 0) -> str:
    declared = {} if minutes is None else {"source": "declared", "duration_min": minutes}

    return line(rec="invocation", role=role, cycle=cycle, verdict=verdict, checks_run=run, checks_blocked=blocked,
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


def reference(source: int | None, login: str | None = LOGIN, typename: str = "User", cross: bool = False) -> dict:
    """A mention made in issue <source>, or in a pull request when it is None."""
    origin = {"__typename": "PullRequest"} if source is None else {"__typename": "Issue", "number": source}

    return {"__typename": "CrossReferencedEvent", "createdAt": at("08:30"), "isCrossRepository": cross, "source": origin,
            "actor": None if login is None else {"__typename": typename, "login": login}}


def connection(nodes: list, more: bool = False) -> dict:
    return {"pageInfo": {"hasNextPage": more}, "nodes": nodes}


def issue(number: int, comments: list[dict] = (), events: list[dict] = (), closed: str | None = None,
          reason: str | None = None, created: str = at("08:00"), references: list[dict] = ()) -> dict:
    return {"number": number, "createdAt": created, "closedAt": closed, "stateReason": reason, "comments": connection(list(comments)),
            "timelineItems": connection(list(events)), "references": connection(list(references))}


def escaped(moment: str = at("09:00"), **fields: object) -> dict:
    return label(moment, **{"name": "escaped-defect", **fields})


def defect(number: int, *events: dict, created: str = at("12:00"), **fields: object) -> dict:
    return issue(number, events=list(events or (escaped(),)), created=created, **fields)


def delivered(number: int, moment: str | None, *references: dict) -> dict:
    """An issue that entered To Homologation at <moment>, mentioned by <references>."""
    return issue(number, events=[board("To Homologation", moment)] if moment else [], references=list(references))


def page(issues: list[dict], more: bool = False, repo: str = REPO) -> dict:
    return {"data": {"repository": {"nameWithOwner": repo, "issues": {
        "pageInfo": {"hasNextPage": more, "endCursor": "c"}, "nodes": issues}}}}


def json_lines(content: object) -> str:
    """One compact page per line, as `gh api --jq` prints them; text as it is."""
    return content if isinstance(content, str) else "".join(f"{json.dumps(item)}\n" for item in content)


# Local transcripts


SESSION = "11111111-2222-3333-4444-555555555555"
MODEL = "claude-opus-5-5"
WRAPPER = "SYNTHETIC wrapper line of the harness:"


def issue_line(number: int = 1, phase: str = "execute", repo: str = "example-repo") -> str:
    return f"issue {repo}#{number} phase={phase}"


def said(moment: str | None, content: object, **fields: object) -> dict:
    """A user line of a transcript; a tool result has a list as its content."""
    timed = {} if moment is None else {"timestamp": moment}

    return {"type": "user", **timed, "message": {"role": "user", "content": content}, **fields}


def follow_up(moment: str | None, content: object, **fields: object) -> dict:
    """The message that resumes a subagent."""
    return said(moment, content, **{"isMeta": True, "origin": {"kind": "coordinator"}, **fields})


def reply(message_id: str, moment: str | None, tokens: tuple = (10, 20, 30, 40), model: object = MODEL) -> dict:
    """An assistant line; <tokens> are input, output, cache creation and cache read."""
    names = ("input_tokens", "output_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
    timed = {} if moment is None else {"timestamp": moment}

    return {"type": "assistant", **timed, "message": {"id": message_id, "model": model, "role": "assistant",
                                                      "content": [], "usage": dict(zip(names, tokens))}}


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

    def transcript(self, name: str, *events: object, role: object = "dev", session: str = SESSION,
                   project: str = "-work") -> Path:
        """Writes a transcript and its meta file (none when <role> is None); returns the transcript's path."""
        directory = f"projects/{project}/{session}/subagents"

        if role is not None:
            self.write(f"{directory}/agent-{name}.meta.json", {"agentType": role})

        lines = (event if isinstance(event, str) else json.dumps(event) for event in events)

        return self.write(f"{directory}/agent-{name}.jsonl", "".join(f"{text}\n" for text in lines))

    def telemetry_argv(self, *issues: dict, projects: tuple = ("-work",), config: object = CONFIG,
                       previous: Path | None = None, repo: str = REPO) -> list[object]:
        argv: list[object] = ["--config", self.write("config.json", config), "--out", self.out,
                              "--export", self.write("export-1.jsonl", json_lines([page(list(issues), repo=repo)]))]

        for project in projects:
            argv += ["--transcripts", self.tmp / "projects" / project]

        return argv + (["--previous", previous] if previous else [])

    def measure(self, *issues: dict, extra: tuple = (), **kwargs: object) -> None:
        self.assertEqual(self.run_main(*self.telemetry_argv(*issues, **kwargs), *extra), 0, self.stderr)

    def counted(self, name: str) -> int:
        """The value of one line of the summary."""
        (value,) = [text.split(": ")[1] for text in self.stdout.splitlines() if text.startswith(f"{name}: ")]

        return int(value)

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
