"""Validates the second AI's answer (decision record 0008, decision 9 and its amendments of 2026-12-05): one bounded
JSON object of the closed schema of its kind, a review of a change or of an architecture proposal, or the verification
of a change against its acceptance criteria, or nothing at all. A role run by another AI (decision record 0010) answers
with the review of a reviewer role, the proposal of the architect or the review of the architecture-reviewer. It also
reads the criteria given to a verification and the earlier findings given to a run.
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
# The answers of the roles run by another AI: a reviewer role, and the architect; the architecture-reviewer answers
# like the review of an architecture proposal.
REVIEW_ROLE = "review_role"
PROPOSAL = "proposal"
MAX_ANSWER = 1024 * 1024
# A practical bound for a verification, which has a state for each criterion besides the findings (decision 9 of the
# amendment of issue #111).
MAX_TESTING_ANSWER = 3 * 1024 * 1024
# The architect's answer, and the proposal in it once cleaned: the bound of the --proposal of `run`, so that the
# proposal can be given unchanged to the architecture-reviewer.
MAX_PROPOSAL_ANSWER = 2 * 1024 * 1024
MAX_PROPOSAL = 256 * 1024
# The escaped proposal may grow up to four times ("<" becomes "&lt;"): the bound of the result, and of the --proposal
# of a role run, so that the architect's result is usable unchanged by the architecture-reviewer.
MAX_ESCAPED_PROPOSAL = 4 * MAX_PROPOSAL
# The earlier findings of a role run, each with the main agent's resolution and reason besides the finding: 30 findings
# of about 8,700 characters, each up to 12 bytes once escaped in ASCII, are about 3.1 MB. Up to 60 are accepted (the
# phase's AI and the main AI's role in one cycle), but the byte bound wins: 60 findings fit only when they are shorter.
MAX_ROLE_PREVIOUS = 4 * 1024 * 1024
MAX_CRITERIA = 50
MAX_CRITERIA_FILE = 256 * 1024
MAX_SUGGESTED = 30
# The identifier of an acceptance criterion, unique also when the case is ignored.
CRITERION_ID = re.compile(r"[A-Za-z][A-Za-z0-9._-]{0,15}")
MAX_FINDINGS = 30
MAX_ROLE_PREVIOUS_FINDINGS = 2 * MAX_FINDINGS
MAX_REVIEWERS = 6
MAX_QUESTIONS = 10
MAX_TITLE = 200
MAX_TEXT = 2000
MAX_PATH = 500
MAX_LINE = 10_000_000
# The identifier the main agent gives each finding of the earlier answer: S<n> for a second validation, and for a role
# run the issue-wide identifier F<n> the main agent publishes for the role's finding.
PREVIOUS_ID = re.compile(r"S[1-9][0-9]{0,2}")
ROLE_PREVIOUS_ID = re.compile(r"F[1-9][0-9]{0,2}")
# The main agent's decision on each earlier finding of a role run, with the values of the toolkit's records; a reason
# goes with `rejected` only.
RESOLUTIONS = ("applied", "deferred", "rejected", "open")
REJECTED = "rejected"
# The marker of a record block of the toolkit's process instrument: an answer must never carry one.
RECORD_MARKER = re.compile(r"process-metrics\s+v\d", re.IGNORECASE)
# In the architect's proposal, which may discuss that instrument, only a line that opens a fenced record block, the
# only form its readers parse, discards the answer.
FENCED_MARKER = re.compile(r"^[ \t]*(?:`{3,}|~{3,})[ \t]*process-metrics[ \t]+v\d", re.IGNORECASE | re.MULTILINE)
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
# The verdicts and severities of the architecture-reviewer role, and what it may point to in "specialized_reviewers":
# the review skills of the diff, and the specialized reviewers they replace (decision record 0011, decision 9), kept in
# `v: 1`.
VERDICTS = ("approved", "approved_with_reservations", "redo")
REVIEW_SKILLS = ("secure-code-review", "privacy-review", "db-review", "api-review", "performance-review", "ux-review")
FORMER_REVIEWERS = ("security-reviewer", "privacy-reviewer", "db-reviewer", "api-reviewer", "performance-reviewer",
                    "ux-reviewer")
SPECIALIZED = (*FORMER_REVIEWERS, *REVIEW_SKILLS)
# A former reviewer and its review skill are one name: an answer that lists both repeats it.
SAME_REVIEW = dict(zip(FORMER_REVIEWERS, REVIEW_SKILLS))
ARCHITECTURE_TOP = {"completed": bool, "summary": str, "verdict": str, "findings": list,
                    "specialized_reviewers": list, "open_questions": list}
ARCHITECTURE_FINDING = {"severity": str, "excerpt": OPTIONAL_TEXT, "file": OPTIONAL_TEXT, "title": str,
                        "explanation": str, "suggestion": str}
# The finding of a reviewer role, after the Output section of its definition: the scenario, the impact and the
# suggested fix.
ROLE_FINDING = {"kind": str, "severity": str, "file": OPTIONAL_TEXT, "line": (int, type(None)), "title": str,
                "scenario": str, "impact": str, "suggestion": str}
PROPOSAL_TOP = {"completed": bool, "summary": str, "proposal": str}
# The ten sections of the Output of the architect's definition, in order; a test keeps them equal to that file.
ARCHITECT_SECTIONS = ("Decision and context", "Drivers and constraints", "Current architecture", "Options considered",
                      "Recommendation", "Design", "Risks and revisit triggers", "Implementation slicing",
                      "Open questions", "Decision record draft")
# What in the proposal could hide text from its rendered view or fetch something when it is rendered, outside fenced
# code: raw HTML (comments, tags, autolinks), images of every form and link reference definitions, which give hidden
# targets. Nothing is deleted: each is escaped, so it shows as text (escape_rendered).
# A fence opener kept as code: at column 0 only, so that it is always at the top level, never inside a list item or a
# quote that would end it earlier; 3 or more backticks (an info string without a backtick) or tildes, then the info.
FENCE = re.compile(r"^(`{3,}(?=[^`]*$)|~{3,})(.*)", re.DOTALL)
# A fence line indented by spaces or tabs: in a list item or at the top level, a renderer may open a fence there whose
# end only a full parser could find, and a column-0 fence line after it could close it. From such a line on, the
# rest of the text is escaped as prose: that only ever escapes too much, never too little.
INDENTED_FENCE = re.compile(r"^[ \t]+(?:`{3,}|~{3,})")
# The languages GitHub renders instead of showing them as code (diagrams, maps, 3D models): such a fence gets the info
# string "text-<language>...", which it shows as plain code.
RENDERED_LANGUAGES = re.compile(r"[ \t]*(?:mermaid|geojson|topojson|stl|math)(?=\s|$)", re.IGNORECASE)
# An image's "!" and a definition's "]:", unless a backslash already escapes them (an odd run of backslashes before).
IMAGE_MARK = re.compile(r"(?<!\\)((?:\\\\)*)!\[")
# A "$" that opens or closes math, which GitHub renders and can hide text with (\phantom, \color).
DOLLAR = re.compile(r"(?<!\\)((?:\\\\)*)\$")
DEFINITION_END = re.compile(r"(?<!\\)((?:\\\\)*)\]:")
# A section's title at the start of a line, the heading marks, the numbering and the bold (before or after the
# numbering) all optional, in any case.
SECTION = r"^[ \t]*(?:#+[ \t]*)?(?:\*\*)?(?:\d+[.)][ \t]*)?(?:\*\*)?{title}(?![A-Za-z])"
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
          "description": MAX_TEXT, "scenario": MAX_TEXT, "impact": MAX_TEXT}
REVIEW_CHOICES = {"kind": ("defect", "improvement"), "severity": ("high", "medium", "low")}
SEVERITIES = ("critical", "high", "medium", "low")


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
                         {"severity": SEVERITIES, "verdict": VERDICTS, "name": SPECIALIZED}, 3 * MAX_ANSWER),
    TESTING: Schema(TESTING_TOP, FINDING, {**REVIEW_CHOICES, "state": STATES, "basis": BASES}, 0, MAX_TESTING_ANSWER),
    REVIEW_ROLE: Schema(TOP, ROLE_FINDING, {"kind": REVIEW_CHOICES["kind"], "severity": SEVERITIES}, MAX_ROLE_PREVIOUS),
    PROPOSAL: Schema(PROPOSAL_TOP, {}, {}, 0, MAX_PROPOSAL_ANSWER),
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
    return _redacted("".join(character for character in SPACES.sub(" ", text) if character.isprintable()))


def clean_lines(text: str) -> str:
    """<text> like clean(), but keeping its line breaks and tabs: for the architect's proposal, which is Markdown."""
    return _redacted("".join(character for character in text if character in "\n\t" or character.isprintable()))


def escape_rendered(text: str) -> str:
    """<text> with its fenced code blocks unchanged, but for the info string of a language GitHub renders, and
    everywhere else every "<" written "&lt;", and every image's "!", every "$" and every "]" before ":" escaped with a
    backslash,
    so that no link reference definition can end: rendered, all of it shows as text, nothing is hidden and nothing is
    fetched. Inline code spans, indented code and indented fences are escaped like the rest (they then show "&lt;" or a
    backslash). Nothing is removed, so escaping cannot assemble new syntax, and escaping twice changes nothing more than
    once."""
    return "".join(_code(part) if fenced else _escape(part) for fenced, part in _fenced_parts(text))


def _escape(text: str) -> str:
    text = DOLLAR.sub(r"\1\\$", IMAGE_MARK.sub(r"\1\\![", text.replace("<", "&lt;")))

    return DEFINITION_END.sub(r"\1\\]:", text)


def _code(text: str) -> str:
    """A fenced code block, with "text-" before the info string of a language that GitHub renders."""
    first, newline, rest = text.partition("\n")
    opening = FENCE.match(first)

    if opening is None or not RENDERED_LANGUAGES.match(opening[2]):
        return text

    info = opening[2].lstrip(" \t")

    return f"{opening[1]}text-{info}{newline}{rest}"


def _fenced_parts(text: str) -> list[tuple[bool, str]]:
    """(fenced, text) parts of <text>, in order: a fence runs from an opening line at column 0 (FENCE) to a closing
    line of the same character, at least as long, indented by at most 3 spaces, with only spaces after it, or to the
    end; each fenced block is its own part, and the lines between blocks make one part. From an indented fence line
    outside a block (INDENTED_FENCE) on, everything is one part of prose."""
    parts: list[tuple[bool, str]] = []
    fence: str | None = None
    lines = text.splitlines(keepends=True)

    for number, line in enumerate(lines):
        if fence is None and INDENTED_FENCE.match(line):
            rest = "".join(lines[number:])

            if parts and not parts[-1][0]:
                parts[-1] = (False, parts[-1][1] + rest)
            else:
                parts.append((False, rest))

            break

        if fence is not None:
            parts[-1] = (True, parts[-1][1] + line)

            if re.fullmatch(rf" {{0,3}}{re.escape(fence[0])}{{{len(fence)},}}[ \t]*\n?", line):
                fence = None

            continue

        opening = FENCE.match(line)

        if opening:
            fence = opening[1]
            parts.append((True, line))
        elif parts and not parts[-1][0]:
            parts[-1] = (False, parts[-1][1] + line)
        else:
            parts.append((False, line))

    return parts


def _redacted(text: str) -> str:
    text = INVISIBLE.sub("", text)

    for pattern in CREDENTIALS:
        text = pattern.sub(REDACTED, text)

    for pattern in LABELLED:
        text = pattern.sub(lambda match: match[1] + REDACTED, text)

    return text


def max_previous(kind: str, role_run: bool = False) -> int:
    """The largest file of earlier findings for an answer of <kind>, of a role run or of a second validation."""
    return MAX_ROLE_PREVIOUS if role_run else SCHEMAS[kind].max_previous


def previous(data: bytes, kind: str, role_run: bool = False) -> list[dict[str, Any]]:
    """The earlier findings in <data>, for an answer of <kind>: {"findings": [...]}, at most 30 (60 for a role run),
    each a finding of that kind's answer with its own identifier, at most max_previous() bytes in UTF-8, which bound
    wins. For a second validation, the second AI's own findings, each with an identifier "S<n>"; for a role run, the
    role's findings of the earlier cycle, each with the identifier "F<n>" the main agent published and its
    `resolution`, with a `reason` for `rejected` only.
    They come out validated and cleaned like an answer. Raises BadPrevious."""
    schema = SCHEMAS[kind]

    try:
        if len(data) > max_previous(kind, role_run):
            raise BadAnswer()

        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)

        # A role's earlier findings may come from two answers of the cycle: the phase's AI and the main AI's role.
        if not isinstance(value, dict) or value.keys() != {"findings"} or not isinstance(value["findings"], list) \
                or len(value["findings"]) > (MAX_ROLE_PREVIOUS_FINDINGS if role_run else MAX_FINDINGS):
            raise BadAnswer()

        return _identified(value["findings"], schema, role_run)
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


def _identified(items: list[Any], schema: Schema, role_run: bool) -> list[dict[str, Any]]:
    findings = []
    pattern = ROLE_PREVIOUS_ID if role_run else PREVIOUS_ID
    extra = ("id", "resolution", "reason") if role_run else ("id",)

    for item in items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str) or not pattern.fullmatch(item["id"]) \
                or any(item["id"] == found["id"] for found in findings):
            raise BadAnswer()

        finding = {"id": item["id"], **_finding({key: value for key, value in item.items() if key not in extra}, schema)}
        findings.append({**finding, **_resolution(item)} if role_run else finding)

    return findings


def _resolution(item: dict[str, Any]) -> dict[str, str]:
    """The main agent's `resolution` of an earlier finding of a role run, and its `reason`, required with `rejected`
    and refused otherwise."""
    resolution = item.get("resolution")

    if resolution not in RESOLUTIONS or ("reason" in item) != (resolution == REJECTED):
        raise BadAnswer()

    if resolution != REJECTED:
        return {"resolution": resolution}

    if not isinstance(item["reason"], str) or not item["reason"].strip():
        raise BadAnswer()

    return {"resolution": resolution, "reason": _text(item, "reason")}


def validate(text: str, kind: str, previous: frozenset[str] | None = None,
             identifiers: tuple[str, ...] = (), writing: bool = False) -> dict[str, Any]:
    """The answer of <kind> in <text>, validated and cleaned. With the identifiers of the earlier findings in
    <previous>, the answer also has `confirmations`, and without them it must not. A verification has one state for
    each criterion of <identifiers>, in that order, and, when it is <writing>, the proposed tests under `tests`, whose
    paths and contents are left as they are for the location rule. Raises BadAnswer."""
    schema = SCHEMAS[kind]
    top = schema.top if previous is None else {**schema.top, "confirmations": list}

    # The proposal checks its own field for a record block; every other field still refuses the marker (_text).
    if len(text.encode("utf-8", "surrogatepass")) > schema.max_answer or (kind != PROPOSAL and RECORD_MARKER.search(text)):
        raise BadAnswer()

    try:
        answer = json.loads(text, object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise BadAnswer() from None

    if kind == PROPOSAL:
        return _proposal(answer)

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


def _proposal(answer: Any) -> dict[str, Any]:
    """The architect's answer: its proposal, cleaned but for its line breaks and tabs, at most MAX_PROPOSAL bytes of
    UTF-8 before it is escaped (escape_rendered) and MAX_ESCAPED_PROPOSAL after, and without a line that opens a
    record block. A completed one is not blank and has the ten sections of the architect's Output in order; one that
    is not completed says in its summary what is missing."""
    _check_object(answer, PROPOSAL_TOP, {})
    summary = _text(answer, "summary")
    cleaned = clean_lines(answer["proposal"])
    proposal = escape_rendered(cleaned)

    # The bound is the one of the proposal as written; escaping it may make it grow up to MAX_ESCAPED_PROPOSAL.
    if FENCED_MARKER.search(answer["proposal"]) or FENCED_MARKER.search(proposal) \
            or len(cleaned.encode("utf-8", "surrogatepass")) > MAX_PROPOSAL \
            or len(proposal.encode("utf-8", "surrogatepass")) > MAX_ESCAPED_PROPOSAL:
        raise BadAnswer()

    if answer["completed"] is True and (not proposal.strip() or not sections_in_order(proposal)):
        raise BadAnswer()

    if answer["completed"] is not True and not summary.strip():
        raise BadAnswer()

    # Whether the engine changed anything in it (hidden characters, redaction, escaping), for the owner to be told.
    return {"completed": answer["completed"], "summary": summary, "proposal": proposal,
            "proposal_altered": proposal != answer["proposal"]}


def sections_in_order(proposal: str) -> bool:
    """Whether <proposal> has a line for each section of ARCHITECT_SECTIONS, in that order (SECTION)."""
    position = 0

    for title in ARCHITECT_SECTIONS:
        match = re.compile(SECTION.format(title=re.escape(title)), re.IGNORECASE | re.MULTILINE).search(proposal, position)

        if match is None:
            return False

        position = match.end()

    return True


def _reviewers(items: list[Any], schema: Schema) -> list[dict[str, Any]]:
    """The review skills or specialized reviewers, each named once, a former reviewer counting as its review skill."""
    reviewers = _listed(items, REVIEWER, MAX_REVIEWERS, schema)

    if len({SAME_REVIEW.get(reviewer["name"], reviewer["name"]) for reviewer in reviewers}) != len(reviewers):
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
    finding.update({key: _text(item, key) for key, shape in schema.finding.items()
                    if shape is str and key not in schema.choices})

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
