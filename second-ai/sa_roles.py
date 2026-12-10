"""The roles another AI may run in place of the conducting AI's (decision record 0010): which roles they are, the
family each belongs to, and the definition sent in the prompt of a role run. A definition is the toolkit's own file of
the role, of the rules it cites and of the skills it cites directly (decision record 0011, decision 9), read at run time
from the checkout that runs the engine, through the command's reader, which checks each file it opens. A reviewer
generated from a role's source has no file of its own: it is composed from that source and core/reviewers/review.md, as
the generator composes it. A definition is sent neutralized: without its front matter and without the paragraphs that
only the conducting tool and the toolkit's records follow, which the AI that runs the role cannot use. Nothing here
starts a process."""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import NamedTuple

from sa_phases import PHASE_ROLES
from ts_schema import KNOWN_AIS

# The families of the roles another AI may run: each has its own options of `run` and its own answer. The
# `architect` and the `architect-reviewer` each have a family named after them; every other role is a reviewer of a diff.
REVIEWERS = "review"
ARCHITECT = "architect"
ARCHITECT_REVIEWER = "architect-reviewer"
FAMILIES = (REVIEWERS, ARCHITECT, ARCHITECT_REVIEWER)
# The reviewers generated from a role's source (decision record 0011, decision 4), whose definition a role run composes
# (compose_reviewer); a test keeps them equal to the generated ones.
DEV_REVIEWER = "dev-reviewer"
PAIRED_REVIEWERS = (ARCHITECT_REVIEWER, DEV_REVIEWER)
ARCHITECTURE_FAMILY = {ARCHITECT: ARCHITECT, ARCHITECT_REVIEWER: ARCHITECT_REVIEWER}
# The review skills of a diff that a `dev-reviewer` run may take in place of its own `review_skill`, which comes first;
# `ux-review` stays with the `ux-reviewer` until the `ux` pair (decision record 0011, decision 9).
DIFF_REVIEW_SKILLS = ("change-review", "secure-code-review", "privacy-review", "db-review", "api-review",
                      "performance-review")
# The roles of the reviewer family retired by issue #157 (decision record 0011, decision 9), each with the run that
# replaces it. A role run with one of them is a usage error whose fixed message names that run.
RETIRED_ROLES = {
    "reviewer": f"--role {DEV_REVIEWER} --skill change-review",
    "security-reviewer": f"--role {DEV_REVIEWER} --skill secure-code-review",
    "privacy-reviewer": f"--role {DEV_REVIEWER} --skill privacy-review",
    "db-reviewer": f"--role {DEV_REVIEWER} --skill db-review",
    "performance-reviewer": f"--role {DEV_REVIEWER} --skill performance-review",
    "api-reviewer": f"--role {DEV_REVIEWER} --skill api-review",
    "architecture-reviewer": f"--role {ARCHITECT_REVIEWER}",
}
RETIRED_ROLE_ERRORS = {role: f"--role {role} was retired: use {run}" for role, run in RETIRED_ROLES.items()}
# The phases some conducting AI lets another AI run, in the order of the phases, and their roles.
DELEGATED_PHASES = tuple(phase for phase in PHASE_ROLES
                         if any(phase in known.delegates_phases for known in KNOWN_AIS.values()))
ROLES = {role: phase for phase in DELEGATED_PHASES for role in PHASE_ROLES[phase]}
# The rules of the toolkit (core/rules), the only ones a definition may cite; a test keeps them equal to that directory.
KNOWN_RULES = ("engineering-principles", "git-workflow", "testing")
AGENTS, RULES, SKILLS = "agents", "rules", "skills"
# The review part of the reviewers generated from a role's source: core/reviewers/review.md.
REVIEW_DIRECTORY, REVIEW_PART = "reviewers", "review"
# A definition larger than this cannot be the toolkit's own.
MAX_DEFINITION = 256 * 1024
# The most toolkit text one role run sends: the role's definition, its rules and its skills, neutralized, in UTF-8.
MAX_TOOLKIT_TEXT = 1024 * 1024
# The heading of the answer a role definition describes: the prompt maps it to the JSON of the run.
OUTPUT = "\n## Output\n"
# A citation of a rule, also at the start of a sentence, as the `dev`'s Knowledge, which its reviewer inherits, starts one.
CITED_RULE = re.compile(r"[Tt]he `([a-z-]+)` rule")
# A direct citation of a skill, also at the start of a sentence. A skill a sent skill cites is not sent: the AI that
# runs the role reads only the definition and what it cites itself.
CITED_SKILL = re.compile(r"\b[Tt]he `([a-z-]+)` skill\b")
FRONT_MATTER = re.compile(r"\A---\n.*?\n---\n", re.S)
# The same patterns as the benchmark's removal of the toolkit's records instrument (benchmark/bench/isolate.py, kept
# equal by a test; the engine cannot import the harness): the paragraph of a role that points to its estimation mode,
# and the bullet of a rule about publishing the records.
POINTER = re.compile(
    r"^When the prompt starts with `issue <repo>#<n> phase=[a-z]+`, (?:[^\n`]|`(?!process-metrics`))*`process-metrics` skill"
    r"[^\n]*\n\n",
    re.M,
)
BULLET = re.compile(r"^- (?:[^\n`]|`(?!process-metrics`))*`process-metrics`[^\n]*\n", re.M)
INSTRUMENT_TOKEN = re.compile(r"process[- ]metrics", re.IGNORECASE)
# What a neutralized definition must no longer hold: the records instrument, a phase line of its prompts, or a path of
# a conducting tool.
LEFTOVERS = (INSTRUMENT_TOKEN, re.compile(r"phase="), re.compile(r"~/\.claude|\.codex\b", re.IGNORECASE))
# How scripts/build_targets.py composes a reviewer from its role's source (decision record 0011, decision 4), copied
# because the engine cannot import the generator; a test keeps the two compositions equal. The validator checks the
# rest of the layout.
REVIEWER_SUFFIX = "-reviewer"
REVIEW_SKILL_PLACEHOLDER = "{review_skill}"
PAIRED_SECTIONS = ("Knowledge", "How to work", "Limits", "Output")
REVIEW_PART_SECTIONS = PAIRED_SECTIONS[1:]
# The role's `review_skill`, a skill name, plain or quoted, on its own line of the front matter.
REVIEW_SKILL = re.compile(r"^review_skill:[ \t]*(['\"]?)([a-z0-9][a-z0-9-]*)\1[ \t]*$", re.M)
REVIEW_DESCRIPTION = "review_description"
# The keys the generator requires in the front matter of a paired source, besides its `review_*` keys.
SOURCE_KEYS = ("name", "description", "read_only")
SKILL_NAME = re.compile(r"[a-z0-9][a-z0-9-]*")
# Values the generator's reader of a front matter refuses: flow collections, anchors, aliases and tags.
UNSUPPORTED_VALUE = ("[", "{", "&", "*", "!")
FENCE = re.compile(r"^(?:```|~~~)")
# The identity of a paired source is one paragraph, without a mode or the estimation pointer.
BLANK_LINE = re.compile(r"\n[ \t]*\n")
IDENTITY_MODE = re.compile(r"process[- ]metrics|phase=", re.IGNORECASE)

Reader = Callable[[str, str], bytes]


class Unusable(Exception):
    """A role definition, or a rule or skill it cites, cannot be read, trusted or neutralized, or they are too large
    together. The message holds no value."""


class Definition(NamedTuple):
    role: str
    # The neutralized definition of the role.
    text: str
    # (name, neutralized text) of each rule the definition cites, in the order of their first citation.
    rules: tuple[tuple[str, str], ...]
    # (name, neutralized SKILL.md) of each skill the neutralized definition cites directly, in the same order.
    skills: tuple[tuple[str, str], ...]


def family(role: str) -> str | None:
    """The family of <role>, or None when it is not a role another AI may run."""
    if role not in ROLES:
        return None

    return ARCHITECTURE_FAMILY.get(role, REVIEWERS)


def review_skills(role: str) -> tuple[str | None, ...]:
    """The review skills a run of <role> may take in place of its own (None: the definition's own): every review skill
    of a diff for the `dev-reviewer`, none for the other roles."""
    return DIFF_REVIEW_SKILLS if role == DEV_REVIEWER else (None,)


def load(role: str, read: Reader, skill: str | None = None) -> Definition:
    """The neutralized definition of <role> and of the rules and skills it cites, through <read>(directory, name),
    which returns the bytes of core/agents/<name>.md, core/rules/<name>.md, core/reviewers/<name>.md or
    core/skills/<name>/SKILL.md, or raises OSError (also for a skill it cannot send whole). A generated reviewer is
    composed (compose_reviewer), with <skill>, one of its review_skills, in place of its own review skill. The
    composition goes through the same checks as a role's own file. Raises Unusable."""
    if skill is not None and skill not in review_skills(role):
        raise Unusable("not a review skill of the role")

    source = compose_reviewer(role, read, skill) if role in PAIRED_REVIEWERS else _read(read, AGENTS, role)

    if len(source.encode("utf-8")) > MAX_DEFINITION:
        raise Unusable("the definition is too large")

    text = neutral(source)

    if OUTPUT not in text:
        raise Unusable("the role definition has no Output section")

    rules = tuple((name, neutral(_read(read, RULES, name))) for name in cited(text))
    skills = tuple((name, neutral(_read(read, SKILLS, name))) for name in cited_skills(text))
    sent = sum(len(part.encode("utf-8")) for part in (text, *(body for _, body in rules + skills)))

    if sent > MAX_TOOLKIT_TEXT:
        raise Unusable("the definitions are too large together")

    return Definition(role, text, rules, skills)


def cited(text: str) -> tuple[str, ...]:
    """The rules of the toolkit that <text> cites, each once, in the order of their first citation."""
    return tuple(dict.fromkeys(name for name in CITED_RULE.findall(text) if name in KNOWN_RULES))


def cited_skills(text: str) -> tuple[str, ...]:
    """The skills that <text>, a neutralized definition, cites directly, each once, in the order of their first
    citation. Any name counts: one that is not a skill of the toolkit makes the definition unusable."""
    return tuple(dict.fromkeys(CITED_SKILL.findall(text)))


def compose_reviewer(reviewer: str, read: Reader, skill: str | None = None) -> str:
    """The definition of the reviewer generated from a role's source, as scripts/build_targets.py composes it, without
    its front matter: the role's H1 with " reviewer", its identity paragraph and `## Knowledge` unchanged, then the
    review part with the role's `review_skill`, or <skill> when given, in place of `{review_skill}`. Reads
    core/agents/<role>.md, the review skills' SKILL.md and core/reviewers/review.md through <read>. Raises Unusable when
    one of them cannot be read, the reviewer has a source of its own, or the role or the review part does not have the
    layout of a pair, with the checks the generator makes."""
    role = reviewer[: -len(REVIEWER_SUFFIX)] if reviewer.endswith(REVIEWER_SUFFIX) else ""

    if not role:
        raise Unusable("not a generated reviewer")

    if skill is not None and not SKILL_NAME.fullmatch(skill):
        raise Unusable("not a skill name")

    _no_source_of_its_own(reviewer, read)
    source = _read(read, AGENTS, role)
    front_matter = FRONT_MATTER.match(source)

    if front_matter is None:
        raise Unusable("the role has no generated reviewer")

    fields = _front_matter_fields(front_matter.group(0)[len("---\n"):-len("\n---\n")])
    own = REVIEW_SKILL.findall(front_matter.group(0))

    if len(own) != 1 or not fields.get(REVIEW_DESCRIPTION, "").strip() or any(key not in fields for key in SOURCE_KEYS):
        raise Unusable("the role has no generated reviewer")

    title, knowledge = _paired_knowledge(source[front_matter.end():])

    # The review skills must exist, as the generator requires for the role's own; the trusted reader also refuses one
    # with references/, which a role run could not send.
    for name in dict.fromkeys((own[0][1], skill or own[0][1])):
        _read(read, SKILLS, name)

    part = _review_part(_read(read, REVIEW_DIRECTORY, REVIEW_PART))

    return f"{title} reviewer\n\n{knowledge}\n\n{part.replace(REVIEW_SKILL_PLACEHOLDER, skill or own[0][1])}\n"


def _no_source_of_its_own(reviewer: str, read: Reader) -> None:
    """Raises Unusable unless core/agents/<reviewer>.md is missing: the generator refuses a paired reviewer with a source
    of its own, and a file that cannot be told missing counts as one."""
    try:
        read(AGENTS, reviewer)
    except FileNotFoundError:
        return
    except OSError:
        raise Unusable("the definition cannot be read") from None

    raise Unusable("a generated reviewer has no source of its own")


def _front_matter_fields(front_matter: str) -> dict[str, str]:
    """The top-level values of <front_matter>, its lines between the fences, as the generator reads them
    (build_targets.frontmatter_fields): plain, simply quoted, or a `>` or `|` block whose indented lines are joined.
    Raises Unusable on what the generator refuses: a line that is not a key and its value, a flow collection, an anchor,
    an alias, a tag, an escape in double quotes or a repeated key."""
    lines = front_matter.split("\n")
    fields: dict[str, str] = {}
    index = 0

    while index < len(lines):
        line = lines[index]
        index += 1

        if not line.strip() or line.startswith("#"):
            continue

        key, separator, value = line.partition(":")
        value = value.strip()

        if not separator or not key or key != key.strip() or line[0].isspace() or value[:1] in UNSUPPORTED_VALUE:
            raise Unusable("the role's front matter cannot be read")

        if value[:1] in (">", "|"):
            block = []

            while index < len(lines) and (lines[index][:1] in (" ", "\t") or not lines[index].strip()):
                block.append(lines[index].strip())
                index += 1

            value = (" " if value[0] == ">" else "\n").join(block).strip()
        elif value[:1] in ("'", '"'):
            value = _quoted(value)

        if key in fields:
            raise Unusable("the role's front matter cannot be read")

        fields[key] = value

    return fields


def _quoted(value: str) -> str:
    """A simply quoted value of a front matter, as the generator reads it. Raises Unusable."""
    quote = value[0]

    if len(value) < 2 or value[-1] != quote or (quote == '"' and "\\" in value):
        raise Unusable("the role's front matter cannot be read")

    return value[1:-1].replace("''", "'") if quote == "'" else value[1:-1]


def _paired_knowledge(body: str) -> tuple[str, str]:
    """(H1, identity paragraph and `## Knowledge`) of the body of a paired source, which has exactly PAIRED_SECTIONS and
    an identity of one paragraph without a mode or the estimation pointer."""
    title, _, rest = body.lstrip("\n").partition("\n")
    headings = _sections(rest)

    if not title.startswith("# ") or [name for _, name in headings] != list(PAIRED_SECTIONS):
        raise Unusable("the role does not have the layout of a pair")

    identity = rest[:headings[0][0]].strip()

    if not identity or BLANK_LINE.search(identity) or IDENTITY_MODE.search(identity):
        raise Unusable("the role does not have the identity of a pair")

    return title, rest[:headings[1][0]].strip("\n")


def _review_part(text: str) -> str:
    """The review part, without front matter, with exactly REVIEW_PART_SECTIONS and its placeholder once."""
    headings = _sections(text)

    if (text.startswith("---") or [name for _, name in headings] != list(REVIEW_PART_SECTIONS)
            or text[:headings[0][0]].strip() or text.count(REVIEW_SKILL_PLACEHOLDER) != 1):
        raise Unusable("the review part does not have its layout")

    return text.strip("\n")


def _sections(text: str) -> list[tuple[int, str]]:
    """(offset, title) of every `## ` heading of <text> outside fenced code blocks."""
    headings = []
    offset = 0
    fenced = False

    for line in text.split("\n"):
        if FENCE.match(line):
            fenced = not fenced
        elif not fenced and line.startswith("## "):
            headings.append((offset, line[3:].strip()))

        offset += len(line) + 1

    return headings


def neutral(text: str) -> str:
    """<text> without its front matter, the estimation pointer and the records bullet. Raises Unusable when anything of
    the records instrument, of a phase line or of a conducting tool's paths is left."""
    text = BULLET.sub("", POINTER.sub("", FRONT_MATTER.sub("", text, count=1)))

    if any(pattern.search(text) for pattern in LEFTOVERS):
        raise Unusable("the definition cannot be neutralized")

    return text.strip() + "\n"


def _read(read: Reader, directory: str, name: str) -> str:
    try:
        data = read(directory, name)
    except OSError:
        raise Unusable("the definition cannot be read") from None

    if len(data) > MAX_DEFINITION:
        raise Unusable("the definition is too large")

    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise Unusable("the definition is not UTF-8 text") from None
