"""Validates the second AI's answer (decision record 0008, decision 9 and its amendments of 2026-12-05): one bounded
JSON object of the closed schema of its kind, a review of a change or of an architecture proposal, or the verification
of a change against its acceptance criteria, or nothing at all. It also reads the criteria given to a verification.
Text comes out without control, bidirectional or invisible characters, and credential patterns are redacted, because
the answer may be copied into a pull request. No field approves anything: the verdict of an architecture review is
the second AI's opinion, as data."""

from __future__ import annotations

import json
import re
from typing import Any, NamedTuple

from ts_parse import INVISIBLE

REVIEW = "review"
ARCHITECTURE = "architecture"
TESTING = "testing"
MAX_ANSWER = 1024 * 1024
# A practical bound for a verification, which has a state for each criterion besides the findings (decision 9 of the
# amendment of issue #111).
MAX_TESTING_ANSWER = 3 * 1024 * 1024
MAX_CRITERIA = 50
MAX_CRITERIA_FILE = 256 * 1024
MAX_SUGGESTED = 30
# The identifier of an acceptance criterion, unique also when the case is ignored.
CRITERION_ID = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,15}")
MAX_FINDINGS = 30
MAX_REVIEWERS = 6
MAX_QUESTIONS = 10
MAX_TITLE = 200
MAX_TEXT = 2000
MAX_PATH = 500
MAX_LINE = 10_000_000
# The identifier the main agent gives each finding of the earlier answer.
PREVIOUS_ID = re.compile(r"S[1-9][0-9]{0,2}")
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

OPTIONAL_TEXT = (str, type(None))
TOP = {"completed": bool, "summary": str, "findings": list}
FINDING = {"kind": str, "severity": str, "file": OPTIONAL_TEXT, "line": (int, type(None)), "title": str,
           "explanation": str, "suggestion": str}
# The verdicts and severities of the architecture-reviewer role, and the specialized reviewers it may point to.
VERDICTS = ("approved", "approved_with_reservations", "redo")
SPECIALIZED = ("security-reviewer", "privacy-reviewer", "db-reviewer", "api-reviewer", "performance-reviewer",
               "ux-reviewer")
ARCHITECTURE_TOP = {"completed": bool, "summary": str, "verdict": str, "findings": list,
                    "specialized_reviewers": list, "open_questions": list}
ARCHITECTURE_FINDING = {"severity": str, "excerpt": OPTIONAL_TEXT, "file": OPTIONAL_TEXT, "title": str,
                        "explanation": str, "suggestion": str}
REVIEWER = {"name": str, "reason": str}
QUESTION = {"question": str, "reason": str}
CONFIRMATION = {"id": str, "status": str, "note": str}
CONFIRMATION_CHOICES = {"status": ("fixed", "not_fixed", "unclear")}
# A verification: one state for each criterion, the findings of a review and tests suggested in text only.
TESTING_TOP = {"completed": bool, "summary": str, "criteria": list, "findings": list, "suggested_tests": list}
CRITERION = {"id": str, "state": str, "basis": str, "evidence": str}
STATES = ("met", "not_met", "blocked", "not_verifiable")
BASES = ("executed", "read")
SUGGESTED_TEST = {"criteria": list, "file": OPTIONAL_TEXT, "title": str, "description": str}
# A proposed test file, only with `Testing may write new tests`: its path and content are checked by the location rule
# (sa_tests), which refuses the whole set, and never come out in a result.
TEST = {"path": str, "criteria": list, "content": str}
BOUNDS = {"summary": MAX_TEXT, "title": MAX_TITLE, "explanation": MAX_TEXT, "suggestion": MAX_TEXT, "file": MAX_PATH,
          "note": MAX_TEXT, "excerpt": MAX_TEXT, "reason": MAX_TEXT, "question": MAX_TEXT, "evidence": MAX_TEXT,
          "description": MAX_TEXT}
REVIEW_CHOICES = {"kind": ("defect", "improvement"), "severity": ("high", "medium", "low")}


class Schema(NamedTuple):
    top: dict[str, Any]
    finding: dict[str, Any]
    # The closed values of the keys that have them.
    choices: dict[str, tuple[str, ...]]
    # Room for the largest result `run` prints, sent back whole as earlier findings, each character of text up to 12
    # bytes once escaped in ASCII (a surrogate pair): 30 findings of 4,700 characters are about 1.7 MB for a review,
    # and of 6,700 characters about 2.4 MB for an architecture review. 0 for a kind without earlier findings.
    max_previous: int
    # The largest answer, in bytes of UTF-8.
    max_answer: int = MAX_ANSWER


SCHEMAS = {
    REVIEW: Schema(TOP, FINDING, REVIEW_CHOICES, 2 * MAX_ANSWER),
    ARCHITECTURE: Schema(ARCHITECTURE_TOP, ARCHITECTURE_FINDING,
                         {"severity": ("critical", "high", "medium", "low"), "verdict": VERDICTS, "name": SPECIALIZED},
                         3 * MAX_ANSWER),
    TESTING: Schema(TESTING_TOP, FINDING, {**REVIEW_CHOICES, "state": STATES, "basis": BASES}, 0, MAX_TESTING_ANSWER),
}


class BadAnswer(Exception):
    """The answer is not valid; it is discarded whole. The message holds nothing of the answer."""


class BadPrevious(Exception):
    """The earlier findings given to `run` are not valid. The message holds nothing of them."""


class BadCriteria(Exception):
    """The acceptance criteria given to `run` are not valid. The message holds nothing of them."""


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


def previous(data: bytes, kind: str) -> list[dict[str, Any]]:
    """The earlier findings of the second AI in <data>, for an answer of <kind>: {"findings": [...]}, at most 30, each a
    finding of that kind's answer with its own identifier "S<n>", at most the schema's max_previous bytes in UTF-8.
    They come out validated and cleaned like an answer. Raises BadPrevious."""
    schema = SCHEMAS[kind]

    try:
        if len(data) > schema.max_previous:
            raise BadAnswer()

        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)

        if not isinstance(value, dict) or value.keys() != {"findings"} or not isinstance(value["findings"], list) \
                or len(value["findings"]) > MAX_FINDINGS:
            raise BadAnswer()

        return _identified(value["findings"], schema)
    except (BadAnswer, ValueError, RecursionError):
        raise BadPrevious() from None


def criteria(data: bytes) -> list[dict[str, str]]:
    """The acceptance criteria in <data>, at most MAX_CRITERIA_FILE bytes of UTF-8: a JSON list of 1 to 50 objects with
    exactly an "id" (CRITERION_ID, unique also when the case is ignored) and a "text" that is not blank, of at most
    2000 characters, without hidden characters other than line breaks and tabs. Raises BadCriteria."""
    try:
        if len(data) > MAX_CRITERIA_FILE:
            raise BadCriteria()

        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise BadCriteria() from None

    if not isinstance(value, list) or not 1 <= len(value) <= MAX_CRITERIA:
        raise BadCriteria()

    for item in value:
        if not isinstance(item, dict) or item.keys() != {"id", "text"} or not isinstance(item["id"], str) \
                or not CRITERION_ID.fullmatch(item["id"]) or not _criterion_text(item["text"]):
            raise BadCriteria()

    if len({item["id"].casefold() for item in value}) != len(value):
        raise BadCriteria()

    return value


def _criterion_text(text: Any) -> bool:
    return isinstance(text, str) and bool(text.strip()) and len(text) <= MAX_TEXT and not INVISIBLE.search(text) \
        and all(character.isprintable() or character in "\n\t" for character in text)


def _identified(items: list[Any], schema: Schema) -> list[dict[str, Any]]:
    findings = []

    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not PREVIOUS_ID.fullmatch(item["id"]) \
                or any(item["id"] == found["id"] for found in findings):
            raise BadAnswer()

        findings.append({"id": item["id"], **_finding({key: value for key, value in item.items() if key != "id"}, schema)})

    return findings


def validate(text: str, kind: str, previous: frozenset[str] | None = None,
             identifiers: tuple[str, ...] = (), writing: bool = False) -> dict[str, Any]:
    """The answer of <kind> in <text>, validated and cleaned. With the identifiers of the earlier findings in
    <previous>, the answer also has `confirmations`, and without them it must not. A verification has one state for
    each criterion of <identifiers>, in that order, and, when it is <writing>, the proposed tests under `tests`, whose
    paths and contents are left as they are for the location rule. Raises BadAnswer."""
    schema = SCHEMAS[kind]
    top = schema.top if previous is None else {**schema.top, "confirmations": list}

    if len(text.encode("utf-8", "surrogatepass")) > schema.max_answer or RECORD_MARKER.search(text):
        raise BadAnswer()

    try:
        answer = json.loads(text, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise BadAnswer() from None

    _check_object(answer, {**top, "tests": list} if writing else top, schema.choices)

    if len(answer["findings"]) > MAX_FINDINGS:
        raise BadAnswer()

    findings = [_finding(item, schema) for item in answer["findings"]]
    summary = _text(answer, "summary")
    suggested = _suggested(answer["suggested_tests"], identifiers) if kind == TESTING else []
    tests = _tests(answer["tests"], identifiers) if writing else []

    # An empty list is a review only when the AI says it completed one, and says what it found.
    if not findings and not suggested and not tests and (answer["completed"] is not True or not summary.strip()):
        raise BadAnswer()

    result = {"completed": answer["completed"], "summary": summary}

    if kind == TESTING:
        result.update(criteria=_states(answer["criteria"], identifiers, schema), findings=findings,
                      suggested_tests=suggested)

        if writing:
            result["tests"] = tests
    elif kind == ARCHITECTURE:
        # The verdict is data: nothing here or in the engine branches on it.
        result.update(verdict=answer["verdict"], findings=findings,
                      specialized_reviewers=_reviewers(answer["specialized_reviewers"], schema),
                      open_questions=_listed(answer["open_questions"], QUESTION, MAX_QUESTIONS, schema))
    else:
        result["findings"] = findings

    if previous is not None:
        result["confirmations"] = _confirmations(answer["confirmations"], previous)

    return result


def _reviewers(items: list[Any], schema: Schema) -> list[dict[str, Any]]:
    """The specialized reviewers, each named once."""
    reviewers = _listed(items, REVIEWER, MAX_REVIEWERS, schema)

    if len({reviewer["name"] for reviewer in reviewers}) != len(reviewers):
        raise BadAnswer()

    return reviewers


def _listed(items: list[Any], shape: dict[str, Any], limit: int, schema: Schema) -> list[dict[str, Any]]:
    """At most <limit> objects of <shape>, whose keys are text or a closed value of <schema>."""
    if len(items) > limit:
        raise BadAnswer()

    listed = []

    for item in items:
        _check_object(item, shape, schema.choices)
        listed.append({key: item[key] if key in schema.choices else _text(item, key) for key in shape})

    return listed


def _states(items: list[Any], identifiers: tuple[str, ...], schema: Schema) -> list[dict[str, Any]]:
    """Exactly one state for each criterion of <identifiers>, given in that order."""
    states: dict[str, dict[str, Any]] = {}

    for item in items:
        _check_object(item, CRITERION, schema.choices)

        if item["id"] not in identifiers or item["id"] in states:
            raise BadAnswer()

        states[item["id"]] = {"id": item["id"], "state": item["state"], "basis": item["basis"],
                              "evidence": _text(item, "evidence")}

    if len(states) != len(identifiers):
        raise BadAnswer()

    return [states[identifier] for identifier in identifiers]


def _suggested(items: list[Any], identifiers: tuple[str, ...]) -> list[dict[str, Any]]:
    """At most MAX_SUGGESTED tests described in text, each for 1 to 50 distinct criteria of <identifiers>."""
    if len(items) > MAX_SUGGESTED:
        raise BadAnswer()

    suggested = []

    for item in items:
        _check_object(item, SUGGESTED_TEST, {})
        _criteria_of(item["criteria"], identifiers)
        suggested.append({"criteria": list(item["criteria"]),
                          "file": None if item["file"] is None else _relative(_text(item, "file")),
                          "title": _text(item, "title"), "description": _text(item, "description")})

    return suggested


def _tests(items: list[Any], identifiers: tuple[str, ...]) -> list[dict[str, Any]]:
    """The proposed tests, each for 1 to 50 distinct criteria of <identifiers>. Their number, paths and contents are
    the location rule's (sa_tests): a violation there refuses the set, it does not discard the answer."""
    tests = []

    for item in items:
        _check_object(item, TEST, {})
        _criteria_of(item["criteria"], identifiers)
        tests.append({"path": item["path"], "criteria": list(item["criteria"]), "content": item["content"]})

    return tests


def _criteria_of(named: list[Any], identifiers: tuple[str, ...]) -> None:
    """1 to 50 distinct identifiers of <identifiers>, or BadAnswer."""
    if not 1 <= len(named) <= MAX_CRITERIA or not all(isinstance(name, str) and name in identifiers for name in named) \
            or len(set(named)) != len(named):
        raise BadAnswer()


def _confirmations(items: list[Any], previous: frozenset[str]) -> list[dict[str, Any]]:
    """One confirmation at most for each earlier finding, of an identifier that <previous> holds."""
    confirmations = []

    for item in items:
        _check_object(item, CONFIRMATION, CONFIRMATION_CHOICES)

        if item["id"] not in previous or any(item["id"] == found["id"] for found in confirmations):
            raise BadAnswer()

        confirmations.append({"id": item["id"], "status": item["status"], "note": _text(item, "note")})

    return confirmations


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    keys = [key for key, _ in pairs]

    if len(keys) != len(set(keys)):
        raise ValueError("duplicate key")

    return dict(pairs)


def _check_object(value: Any, shape: dict[str, Any], choices: dict[str, tuple[str, ...]]) -> None:
    if not isinstance(value, dict) or value.keys() != shape.keys():
        raise BadAnswer()

    for key, kind in shape.items():
        # bool is an int in Python, and must not pass as a line number.
        if not isinstance(value[key], kind) or (isinstance(value[key], bool) and kind is not bool):
            raise BadAnswer()

        if key in choices and value[key] not in choices[key]:
            raise BadAnswer()


def _text(value: dict[str, Any], key: str) -> str:
    if len(value[key]) > BOUNDS[key]:
        raise BadAnswer()

    # Cut to the bound once cleaned, because a redaction can be longer than what it replaces: a result stays valid as
    # earlier findings, which are cleaned and cut again.
    text = clean(value[key])[:BOUNDS[key]]

    # Also once decoded, when JSON escapes (\u002d) or hidden characters kept the raw answer from showing the marker.
    if RECORD_MARKER.search(value[key]) or RECORD_MARKER.search(text):
        raise BadAnswer()

    return text


def _finding(item: Any, schema: Schema) -> dict[str, Any]:
    _check_object(item, schema.finding, schema.choices)

    if item.get("line") is not None and not 1 <= item["line"] <= MAX_LINE:
        raise BadAnswer()

    finding = {key: item[key] for key in schema.finding if key in schema.choices or key == "line"}
    finding.update({key: _text(item, key) for key in ("title", "explanation", "suggestion")})

    if "excerpt" in schema.finding:
        finding["excerpt"] = None if item["excerpt"] is None else _text(item, "excerpt")

    finding["file"] = None if item["file"] is None else _relative(_text(item, "file"))

    return finding


def _relative(path: str) -> str | None:
    """<path> when it is relative to the repository and stays inside it; None for an absolute path or one with a
    `..` component, which could point the reader at another file."""
    if path.startswith(("/", "\\", "~/")) or ".." in re.split(r"[/\\]", path):
        return None

    return path
