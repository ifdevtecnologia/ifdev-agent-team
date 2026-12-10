"""Parses the toolkit settings file (decision record 0009). The file is applied whole or not at all,
every problem is reported by line and no message repeats a value of the file."""

from __future__ import annotations

import posixpath
import re
from collections.abc import Callable

from ts_schema import (
    AIS,
    AUTO_EFFORT,
    KNOWN_AIS,
    MAX_TIMEOUT_MINUTES,
    MAY_WRITE_TESTS,
    MINUTES,
    NO_ORIGIN,
    PATH,
    PHASES,
    PHASES_SECTION,
    PROJECTS,
    RETIRED_SECTIONS,
    RUN_PHASE,
    SECOND,
    SECOND_VALIDATIONS,
    SECTIONS,
    SWITCH,
    TITLE,
    VALUE_SETTINGS,
    AIReference,
    Message,
    Problem,
    Project,
    SecondValidation,
    Settings,
    SettingsError,
    Value,
    ValueSetting,
    refuse,
)

# The code points that show nothing (Unicode's Default_Ignorable_Code_Point, and the blank Braille pattern)
# and that str.isprintable() accepts.
INVISIBLE = re.compile(
    r"[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]"
)
ANY_TITLE = re.compile(r"# Toolkit settings v[0-9]+")
COMMENT_START = "<!--"
CHECKBOX = re.compile(r"- \[([ x])\] (.+)")
AI_REFERENCE = re.compile(r"([^,]+)(?:, model `([^`]*)`)?(?:, effort `([^`]*)`)?")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}")
TIMEOUT = re.compile(r"([1-9][0-9]?) minutes")
QUOTED_PATH = re.compile(r"`([^`]+)`")
PROJECT = re.compile(r"`([^`]+)`(?: origin `([^`]*)`)?")
ORIGIN_HOST = re.compile(r"[a-z0-9][a-z0-9.-]{0,252}")
ORIGIN_SEGMENT = re.compile(r"[A-Za-z0-9._~][A-Za-z0-9._~-]{0,99}")
SWITCHES = {"on": True, "off": False}


def is_clean(text: str) -> bool:
    """Without control, format or invisible characters, which could hide what the text says."""
    return text.isprintable() and not INVISIBLE.search(text)


def is_normalized_path(path: str) -> bool:
    """Absolute, without "~", ".", "..", a doubled or a final slash. normpath() keeps a leading "//"."""
    return path.startswith("/") and not path.startswith("//") and path != "/" and posixpath.normpath(path) == path


def is_comment(line: str) -> bool:
    text = line[len("<!-- "):-len(" -->")]

    return line.startswith("<!-- ") and line.endswith(" -->") and len(line) >= 9 and "--" not in text and ">" not in text


def parse(data: bytes) -> Settings:
    """The settings in the bytes of a file. Raises SettingsError with every problem."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise refuse(Message.NOT_UTF8) from None

    parser = _Parser()
    parser.read(text)

    if parser.problems:
        raise SettingsError(sorted(parser.problems, key=lambda problem: problem.line or 0))

    return parser.settings()


def retired_sections(data: bytes) -> list[str]:
    """The retired sections (RETIRED_SECTIONS) that the bytes of a file accepted by parse() hold."""
    lines = data.decode("utf-8").split("\n")

    return [name for name in RETIRED_SECTIONS if f"## {name}" in lines]


class _Parser:
    def __init__(self) -> None:
        self.problems: list[Problem] = []
        self._ais: dict[str, bool] = {}
        self._phases: dict[str, AIReference] = {}
        self._second: dict[str, SecondValidation] = {}
        self._values: dict[str, Value] = {}
        self._projects: list[Project] = []
        self._seen: set[tuple[Message, str]] = set()
        # (line, AI, needed capability) of every reference, checked when all the AIs are known.
        self._uses: list[tuple[int, str, str | None]] = []
        self._ticked_second: set[str] = set()
        self._writes_line: int | None = None
        handlers: dict[str, Callable[[int, str], None]] = {
            AIS: self._ai_line,
            PHASES_SECTION: self._phase_line,
            SECOND: self._second_line,
            PROJECTS: self._project_line,
        }
        self._sections = {f"## {name}": handlers.get(name, self._value_handler(name)) for name in SECTIONS}
        self._sections.update({f"## {name}": self._retired_handler(labels) for name, labels in RETIRED_SECTIONS.items()})
        # The heading of the lines being read, when it is a known section.
        self._section: str | None = None
        self._heading_refused = False
        # The sections with a line that was not understood, which would give other lines problems they do not have.
        self._refused_sections: set[str] = set()

    def settings(self) -> Settings:
        return Settings(self._ais, self._phases, self._second, self._writes_line is not None, self._projects, self._values)

    def read(self, text: str) -> None:
        # Only "\n" ends a line: splitlines() would also split on characters that the check refuses.
        lines = [(number, line) for number, line in enumerate(text.split("\n"), 1) if line.strip(" ")]
        # Comments may come before the title.
        first_number, first = next(((number, line) for number, line in lines if not line.startswith(COMMENT_START)), (1, ""))

        if first != TITLE:
            known_form = ANY_TITLE.fullmatch(first)
            self._add(first_number, Message.VERSION if known_form else Message.TITLE)

            if known_form:
                return

        for number, line in lines:
            if number != first_number or not first.startswith("# "):
                self._read_line(number, line)

        self._check_whole_file()

    def _add(self, line: int, message: Message) -> None:
        self.problems.append(Problem(line, message))

    def _add_if_seen(self, line: int, message: Message, key: str) -> None:
        if (message, key) in self._seen:
            self._add(line, message)

        self._seen.add((message, key))

    def _read_line(self, number: int, line: str) -> None:
        if not is_clean(line):
            self._add(number, Message.CHARACTERS)
            self._note_heading(line)

            if self._section is not None and not line.startswith(("#", COMMENT_START)):
                self._refused_sections.add(self._section)
        elif line.startswith(COMMENT_START):
            if not is_comment(line):
                self._add(number, Message.COMMENT)
        elif line.startswith("#"):
            self._note_heading(line)
            self._heading_line(number, line)
        elif self._section is None:
            self._add(number, Message.OUTSIDE)
        else:
            self._section_line(number, line)

    def _note_heading(self, line: str) -> None:
        if not line.startswith("#"):
            return

        # A heading that is refused leaves no section for the lines below it.
        self._section = line if line in self._sections and is_clean(line) else None
        self._heading_refused |= self._section is None

    def _heading_line(self, number: int, line: str) -> None:
        if self._section is None:
            self._add(number, Message.SECTION)

            return

        if (Message.DUPLICATE_SECTION, line) in self._seen:
            self._refused_sections.add(line)

        self._add_if_seen(number, Message.DUPLICATE_SECTION, line)

    def _section_line(self, number: int, line: str) -> None:
        section = self._section
        problems = len(self.problems)
        self._sections[section](number, line)

        # A ticked AI without an adapter is understood, so it hides nothing.
        if any(problem.message is not Message.NO_ADAPTER for problem in self.problems[problems:]):
            self._refused_sections.add(section)

    def _ai_line(self, number: int, line: str) -> None:
        checkbox = CHECKBOX.fullmatch(line)

        if checkbox is None:
            self._add(number, Message.AI_FORMAT)

            return

        ticked, name = checkbox[1] == "x", checkbox[2]

        if name not in KNOWN_AIS:
            self._add(number, Message.UNKNOWN_AI)

            return

        self._add_if_seen(number, Message.DUPLICATE_AI, name)

        if ticked and not KNOWN_AIS[name].capabilities:
            self._add(number, Message.NO_ADAPTER)

        self._ais[name] = ticked

    def _phase_line(self, number: int, line: str) -> None:
        name, separator, reference = line[2:].partition(": ")

        if not line.startswith("- ") or not separator:
            self._add(number, Message.PHASE_FORMAT)

            return

        if name not in PHASES:
            self._add(number, Message.UNKNOWN_PHASE)

        self._add_if_seen(number, Message.DUPLICATE_PHASE, name)
        ai = self._reference(number, reference, RUN_PHASE)

        if ai is not None:
            self._phases[name] = ai

    def _second_line(self, number: int, line: str) -> None:
        checkbox = CHECKBOX.fullmatch(line)
        name, separator, reference = checkbox[2].partition(": ") if checkbox else ("", "", "")

        if checkbox is None or (not separator and name != MAY_WRITE_TESTS):
            self._add(number, Message.SECOND_FORMAT)

            return

        ticked = checkbox[1] == "x"
        self._add_if_seen(number, Message.DUPLICATE_SECOND, name)

        if not separator:
            self._writes_line = number if ticked else None

            return

        if name not in SECOND_VALIDATIONS:
            self._add(number, Message.UNKNOWN_SECOND)

        if ticked:
            self._ticked_second.add(name)

        # An unticked line is validated like a ticked one.
        ai = self._reference(number, reference, SECOND_VALIDATIONS.get(name))

        if ai is not None:
            self._second[name] = SecondValidation(ticked, ai)

    def _reference(self, number: int, text: str, capability: str | None) -> AIReference | None:
        match = AI_REFERENCE.fullmatch(text)

        if match is None:
            self._add(number, Message.REFERENCE)

            return None

        reference = AIReference(*match.groups())
        ai = KNOWN_AIS.get(reference.name)

        if reference.model is not None and not MODEL.fullmatch(reference.model):
            self._add(number, Message.MODEL)

        if ai is None:
            self._add(number, Message.UNKNOWN_AI)

            return reference

        if reference.effort == AUTO_EFFORT and capability != RUN_PHASE:
            self._add(number, Message.AUTO_EFFORT)
        elif reference.effort not in (None, AUTO_EFFORT) and reference.effort not in ai.efforts:
            self._add(number, Message.EFFORT)

        self._uses.append((number, reference.name, capability))

        return reference

    def _value_handler(self, section: str) -> Callable[[int, str], None]:
        settings = {setting.label: setting for setting in VALUE_SETTINGS if setting.section == section}

        return lambda number, line: self._value_line(number, line, settings)

    def _value_line(self, number: int, line: str, settings: dict[str, ValueSetting]) -> None:
        label, separator, text = line[2:].partition(": ")
        setting = settings.get(label) if line.startswith("- ") and separator else None

        if setting is None:
            self._add(number, Message.UNKNOWN_SETTING)

            return

        self._add_if_seen(number, Message.DUPLICATE_SETTING, setting.key)
        value = _value(setting.kind, text)

        if isinstance(value, Message):
            self._add(number, value)

            return

        self._values[setting.key] = value

    def _retired_handler(self, labels: tuple[str, ...]) -> Callable[[int, str], None]:
        """Checks only the label of a line of a retired section: its value is never read."""

        def retired_line(number: int, line: str) -> None:
            label, separator, _ = line[2:].partition(": ")

            if not line.startswith("- ") or not separator or label not in labels:
                self._add(number, Message.UNKNOWN_SETTING)

        return retired_line

    def _project_line(self, number: int, line: str) -> None:
        checkbox = CHECKBOX.fullmatch(line)
        match = PROJECT.fullmatch(checkbox[2]) if checkbox else None

        # An allowed project needs its origin; a forbidden one is forbidden whatever the origin.
        if checkbox is None or match is None or (checkbox[1] == "x") != (match[2] is not None):
            self._add(number, Message.PROJECT_FORMAT)

            return

        project = Project(match[1], match[2])

        if not is_normalized_path(project.path):
            self._add(number, Message.PROJECT_PATH)

        if project.origin is not None and not is_origin(project.origin):
            self._add(number, Message.PROJECT_ORIGIN)

        self._add_if_seen(number, Message.DUPLICATE_PROJECT, project.path)
        self._projects.append(project)

    def _check_whole_file(self) -> None:
        ais_found = (Message.DUPLICATE_SECTION, f"## {AIS}") in self._seen
        # A refused line of the AIs, or a refused heading that may be theirs, would make every use look unticked.
        ais_known = f"## {AIS}" not in self._refused_sections and (ais_found or not self._heading_refused)

        for number, name, capability in self._uses:
            if ais_known and not self._ais.get(name):
                self._add(number, Message.UNTICKED_AI)

            if capability is not None and capability not in KNOWN_AIS[name].capabilities:
                self._add(number, Message.CAPABILITY)

        if self._writes_line is None or f"## {SECOND}" in self._refused_sections:
            return

        if "Testing" not in self._ticked_second:
            self._add(self._writes_line, Message.WRITES_WITHOUT_TESTING)


def _value(kind: str, text: str) -> Value | Message:
    """The value of a "- Label: value" line, or the problem of its text."""
    if kind == MINUTES:
        match = TIMEOUT.fullmatch(text)

        return int(match[1]) if match and int(match[1]) <= MAX_TIMEOUT_MINUTES else Message.TIMEOUT

    if kind == SWITCH:
        return SWITCHES.get(text, Message.SWITCH)

    match = QUOTED_PATH.fullmatch(text) if kind == PATH else None

    return match[1] if match and is_normalized_path(match[1]) else Message.SETTING_PATH


def is_origin(origin: str) -> bool:
    """`none`, or the origin without scheme, user, port and ".git": none of them can be written."""
    if origin == NO_ORIGIN:
        return True

    host, *segments = origin.split("/")

    return (
        ORIGIN_HOST.fullmatch(host) is not None
        and len(segments) >= 2
        and all(ORIGIN_SEGMENT.fullmatch(segment) and segment not in (".", "..") for segment in segments)
        and not segments[-1].endswith(".git")
    )
