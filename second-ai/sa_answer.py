"""Validates the second AI's answer (decision record 0008, decision 9): one bounded JSON object of a closed schema,
or nothing at all. Text comes out without control, bidirectional or invisible characters, and credential patterns
are redacted, because the answer may be copied into a pull request."""

from __future__ import annotations

import json
import re
from typing import Any

from ts_parse import INVISIBLE

MAX_ANSWER = 1024 * 1024
MAX_FINDINGS = 30
MAX_TITLE = 200
MAX_TEXT = 2000
MAX_PATH = 500
MAX_LINE = 10_000_000
# The marker of a record block of the toolkit's process instrument: an answer must never carry one.
RECORD_MARKER = re.compile(r"process-metrics\s+v\d", re.IGNORECASE)
SPACES = re.compile(r"[\t\n\r]")
CREDENTIALS = (
    re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})"),
    re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}"),
    re.compile(r"\bAIza[0-9A-Za-z_-]{35}"),
    re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
    re.compile(r"(?i)\bbearer\s+[A-Za-z0-9._~+/-]{20,}=*"),
    re.compile(r"\bglpat-[A-Za-z0-9_-]{20,}"),
    re.compile(r"\bnpm_[A-Za-z0-9]{36,}"),
    re.compile(r"\bxapp-[A-Za-z0-9-]{10,}"),
    re.compile(r"\b[rs]k_live_[A-Za-z0-9]{16,}"),
    # A JSON Web Token: a header and a payload in base64url, each starting with '{"', and its signature.
    re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]*"),
)
# The value only, so that the finding still says what is wrong: a password assigned in the text, also as a suffix
# of a name (DB_PASSWORD) or a quoted JSON key, and the user and password of a URL, up to the last @ before the host.
# A name is matched only from its start, so a long run of name characters is scanned once per name.
LABELLED = (
    re.compile(r"(?i)((?<![A-Za-z0-9_])[A-Za-z0-9_]*(?:password|passwd|pwd)[\"']?\s*[:=]\s*)"
               r"(?:\"[^\"]*\"|'[^']*'|[^\s\"',;]+)"),
    re.compile(r"(?i)(\b[a-z][a-z0-9+.-]*://)[^\s/@:]+:[^\s/]+(?=@)"),
)
REDACTED = "[redacted]"

TOP = {"completed": bool, "summary": str, "findings": list}
FINDING = {"kind": str, "severity": str, "file": (str, type(None)), "line": (int, type(None)), "title": str,
           "explanation": str, "suggestion": str}
CHOICES = {"kind": ("defect", "improvement"), "severity": ("high", "medium", "low")}
BOUNDS = {"summary": MAX_TEXT, "title": MAX_TITLE, "explanation": MAX_TEXT, "suggestion": MAX_TEXT, "file": MAX_PATH}


class BadAnswer(Exception):
    """The answer is not valid; it is discarded whole. The message holds nothing of the answer."""


def clean(text: str) -> str:
    """<text> as one line, without hidden characters and with credential patterns redacted. Hidden are the characters
    that str.isprintable() refuses (C0 and C1 controls, bidirectional and zero-width format characters, separators
    other than the space) and those that show nothing although it accepts them (ts_parse.INVISIBLE)."""
    text = "".join(character for character in SPACES.sub(" ", text) if character.isprintable())
    text = INVISIBLE.sub("", text)

    for pattern in CREDENTIALS:
        text = pattern.sub(REDACTED, text)

    for pattern in LABELLED:
        text = pattern.sub(lambda match: match[1] + REDACTED, text)

    return text


def validate(text: str) -> dict[str, Any]:
    """The answer in <text>, validated and cleaned. Raises BadAnswer."""
    if len(text.encode("utf-8", "surrogatepass")) > MAX_ANSWER or RECORD_MARKER.search(text):
        raise BadAnswer()

    try:
        answer = json.loads(text, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise BadAnswer() from None

    _check_object(answer, TOP)

    if len(answer["findings"]) > MAX_FINDINGS:
        raise BadAnswer()

    findings = [_finding(item) for item in answer["findings"]]
    summary = _text(answer, "summary")

    # An empty list is a review only when the AI says it completed one, and says what it found.
    if not findings and (answer["completed"] is not True or not summary.strip()):
        raise BadAnswer()

    return {"completed": answer["completed"], "summary": summary, "findings": findings}


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]

    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")

    return dict(pairs)


def _check_object(value: Any, schema: dict[str, Any]) -> None:
    if not isinstance(value, dict) or value.keys() != schema.keys():
        raise BadAnswer()

    for key, kind in schema.items():
        # bool is an int in Python, and must not pass as a line number.
        if not isinstance(value[key], kind) or (isinstance(value[key], bool) and kind is not bool):
            raise BadAnswer()

        if key in CHOICES and value[key] not in CHOICES[key]:
            raise BadAnswer()


def _text(value: dict[str, Any], key: str) -> str:
    if len(value[key]) > BOUNDS[key]:
        raise BadAnswer()

    text = clean(value[key])

    # Also once decoded, when JSON escapes (\u002d) or hidden characters kept the raw answer from showing the marker.
    if RECORD_MARKER.search(value[key]) or RECORD_MARKER.search(text):
        raise BadAnswer()

    return text


def _finding(item: Any) -> dict[str, Any]:
    _check_object(item, FINDING)

    if item["line"] is not None and not 1 <= item["line"] <= MAX_LINE:
        raise BadAnswer()

    finding = {key: item[key] for key in ("kind", "severity", "line")}
    finding.update({key: _text(item, key) for key in ("title", "explanation", "suggestion")})
    finding["file"] = None if item["file"] is None else _relative(_text(item, "file"))

    return finding


def _relative(path: str) -> str | None:
    """<path> when it is relative to the repository and stays inside it; None for an absolute path or one with a
    `..` component, which could point the reader at another file."""
    if path.startswith(("/", "\\", "~/")) or ".." in re.split(r"[/\\]", path):
        return None

    return path
