"""Reads and validates the owner's personal AI settings (decision record 0008). The file is applied
whole or not at all, every problem is reported by line and no message repeats a value of the file."""

from __future__ import annotations

import errno
import os
import posixpath
import re
import stat
from collections.abc import Callable
from enum import Enum
from typing import NamedTuple

from sa_registry import KNOWN_AIS, RUN_PHASE, SECOND_REVIEW, SECOND_TESTING

DIRECTORY = ".config/ifdev-agent-team"
FILE_NAME = "ai.md"
MAX_BYTES = 64 * 1024
WRITABLE_BY_OTHERS = stat.S_IWGRP | stat.S_IWOTH

TITLE = "# AI settings v1"
AIS_SECTION = "## AIs"
SECOND_SECTION = "## Second validation"
PHASES = ("Analysis", "Architecture", "Design", "Implementation", "Review", "Testing")
SECOND_VALIDATIONS = {"Review": SECOND_REVIEW, "Testing": SECOND_TESTING}
MAY_WRITE_TESTS = "Testing may write new tests"
TIMEOUT_PREFIX = "- Timeout: "
MAX_TIMEOUT_MINUTES = 60
DEFAULT_TIMEOUT_MINUTES = 20
NO_ORIGIN = "none"

# The code points that show nothing (Unicode's Default_Ignorable_Code_Point, and the blank Braille pattern)
# and that str.isprintable() accepts.
INVISIBLE = re.compile(
    r"[\u034f\u115f\u1160\u17b4\u17b5\u180b-\u180f\u2800\u3164\ufe00-\ufe0f\uffa0\U000e0100-\U000e01ef]"
)
ANY_TITLE = re.compile(r"# AI settings v[0-9]+")
CHECKBOX = re.compile(r"- \[([ x])\] (.+)")
AI_REFERENCE = re.compile(r"([^,]+)(?:, model `([^`]*)`)?(?:, effort `([^`]*)`)?")
MODEL = re.compile(r"[A-Za-z0-9][A-Za-z0-9._:/-]{0,99}")
TIMEOUT = re.compile(r"- Timeout: ([1-9][0-9]?) minutes")
PROJECT = re.compile(r"`([^`]+)`(?: origin `([^`]*)`)?")
ORIGIN_HOST = re.compile(r"[a-z0-9][a-z0-9.-]{0,252}")
ORIGIN_SEGMENT = re.compile(r"[A-Za-z0-9._~][A-Za-z0-9._~-]{0,99}")


class Message(Enum):
    """Every problem the check can report (docs/second-ai.md lists them)."""

    HOME = "HOME is not set to an absolute path"
    DIRECTORY = "the directory of the file is a symbolic link or not a directory"
    DIRECTORY_OWNER = "the directory of the file belongs to another user"
    DIRECTORY_WRITABLE = "the directory of the file can be written by its group or by others"
    SYMLINK = "the file is a symbolic link"
    NOT_REGULAR = "the file is not a regular file"
    UNREADABLE = "the file or its directory cannot be read"
    OWNER = "the file belongs to another user"
    WRITABLE = "the file can be written by its group or by others"
    TOO_LARGE = "the file is larger than 64 KiB"
    NOT_UTF8 = "the file is not UTF-8 text"
    TITLE = 'the first line must be exactly "# AI settings v1"'
    VERSION = "this version of the settings is not known; the rest of the file was not read"
    CHARACTERS = "the line has a tab, a carriage return or another control or invisible character"
    SECTION = "unknown heading"
    DUPLICATE_SECTION = "this section is repeated"
    MISSING_AIS = 'the section "## AIs" is missing'
    OUTSIDE = "this line is not inside a known section"
    AI_FORMAT = 'write the AI as "- [x] Name" or "- [ ] Name"'
    UNKNOWN_AI = "unknown AI"
    DUPLICATE_AI = "this AI is repeated"
    NO_ADAPTER = "this AI has no adapter yet and cannot be ticked"
    UNTICKED_AI = 'this AI is not ticked in "## AIs"'
    CAPABILITY = "this AI cannot be used in this line"
    REFERENCE = "after the AI, only a model and then an effort are accepted, once each, in the documented form"
    MODEL = "invalid model"
    EFFORT = "this AI does not accept this effort"
    PHASE_FORMAT = 'write the phase as "- Phase: AI", without a checkbox'
    UNKNOWN_PHASE = "unknown phase"
    DUPLICATE_PHASE = "this phase is repeated"
    SECOND_FORMAT = 'write the second validation as "- [x] Review: AI" or "- [x] Testing: AI"'
    UNKNOWN_SECOND = "only Review and Testing have a second validation"
    DUPLICATE_SECOND = "this second validation is repeated"
    WRITES_WITHOUT_TESTING = "new tests are ticked without a ticked second validation of Testing"
    UNKNOWN_LIMIT = "unknown limit"
    TIMEOUT = "the timeout must be from 1 to 60 whole minutes"
    DUPLICATE_LIMIT = "this limit is repeated"
    PROJECT_FORMAT = 'write the project as "- [x] `path` origin `origin`" (allowed) or "- [ ] `path`" (forbidden)'
    PROJECT_PATH = "the project path must be absolute and normalized"
    PROJECT_ORIGIN = 'the origin must be "host/owner/repository" or "none"'
    DUPLICATE_PROJECT = "this project is repeated"


class Problem(NamedTuple):
    # None for a problem of the whole file.
    line: int | None
    message: Message


class SettingsError(Exception):
    def __init__(self, problems: list[Problem]) -> None:
        super().__init__("invalid settings")
        self.problems = problems


class AIReference(NamedTuple):
    name: str
    model: str | None
    effort: str | None


class SecondValidation(NamedTuple):
    ticked: bool
    reference: AIReference


class Project(NamedTuple):
    path: str
    # None when the project is forbidden.
    origin: str | None


class Settings(NamedTuple):
    """The settings of a valid file; what the file omits is absent or has its default."""

    ais: dict[str, bool]
    phases: dict[str, AIReference]
    second: dict[str, SecondValidation]
    may_write_tests: bool
    timeout_minutes: int | None
    projects: list[Project]


def load(home: str) -> Settings | None:
    """The settings of the file below <home>, or None without a file. Raises SettingsError."""
    data = read_file(home)

    return None if data is None else parse(data)


def _refuse(message: Message) -> SettingsError:
    return SettingsError([Problem(None, message)])


def read_file(home: str) -> bytes | None:
    """The bytes of the file, or None without a file. Everything is checked on the open descriptors, so
    what was checked is what is read."""
    if not home.startswith("/"):
        raise _refuse(Message.HOME)

    try:
        directory = os.open(os.path.join(home, DIRECTORY), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError as error:
        not_a_directory = error.errno in (errno.ENOTDIR, errno.ELOOP)

        raise _refuse(Message.DIRECTORY if not_a_directory else Message.UNREADABLE) from None

    try:
        _check_owner(os.fstat(directory), Message.DIRECTORY_OWNER, Message.DIRECTORY_WRITABLE)

        return _read_in(directory)
    except OSError:
        raise _refuse(Message.UNREADABLE) from None
    finally:
        os.close(directory)


def _read_in(directory: int) -> bytes | None:
    try:
        # O_NONBLOCK: opening a FIFO must not wait for a writer.
        handle = os.open(FILE_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except FileNotFoundError:
        return None
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise _refuse(Message.SYMLINK) from None

        # A socket cannot be opened.
        if error.errno in (errno.ENXIO, errno.EOPNOTSUPP):
            raise _refuse(Message.NOT_REGULAR) from None

        raise

    try:
        status = os.fstat(handle)

        if not stat.S_ISREG(status.st_mode):
            raise _refuse(Message.NOT_REGULAR)

        _check_owner(status, Message.OWNER, Message.WRITABLE)

        # The bound is on what is read: the size may change after the checks.
        with os.fdopen(handle, "rb", closefd=False) as stream:
            data = stream.read(MAX_BYTES + 1)
    finally:
        os.close(handle)

    if len(data) > MAX_BYTES:
        raise _refuse(Message.TOO_LARGE)

    return data


def _check_owner(status: os.stat_result, owner: Message, writable: Message) -> None:
    if status.st_uid != os.geteuid():
        raise _refuse(owner)

    if status.st_mode & WRITABLE_BY_OTHERS:
        raise _refuse(writable)


def parse(data: bytes) -> Settings:
    """The settings in the bytes of a file. Raises SettingsError with every problem."""
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        raise _refuse(Message.NOT_UTF8) from None

    parser = _Parser()
    parser.read(text)

    if parser.problems:
        raise SettingsError(sorted(parser.problems, key=lambda problem: problem.line or 0))

    return parser.settings()


class _Parser:
    def __init__(self) -> None:
        self.problems: list[Problem] = []
        self._ais: dict[str, bool] = {}
        self._phases: dict[str, AIReference] = {}
        self._second: dict[str, SecondValidation] = {}
        self._timeout: int | None = None
        self._projects: list[Project] = []
        self._seen: set[tuple[Message, str]] = set()
        # (line, AI, needed capability) of every reference, checked when all the AIs are known.
        self._uses: list[tuple[int, str, str | None]] = []
        self._ticked_second: set[str] = set()
        self._writes_line: int | None = None
        self._sections: dict[str, Callable[[int, str], None]] = {
            AIS_SECTION: self._ai_line,
            "## Phases": self._phase_line,
            SECOND_SECTION: self._second_line,
            "## Limits": self._limit_line,
            "## Projects": self._project_line,
        }
        # The heading of the lines being read, when it is a known section.
        self._section: str | None = None
        self._heading_refused = False
        # The sections with a line that was not understood, which would give other lines problems they do not have.
        self._refused_sections: set[str] = set()

    def settings(self) -> Settings:
        return Settings(
            self._ais, self._phases, self._second, self._writes_line is not None, self._timeout, self._projects
        )

    def read(self, text: str) -> None:
        # Only "\n" ends a line: splitlines() would also split on characters that the check refuses.
        lines = [(number, line) for number, line in enumerate(text.split("\n"), 1) if line.strip(" ")]
        first_number, first = lines[0] if lines else (1, "")

        if first != TITLE:
            known_form = ANY_TITLE.fullmatch(first)
            self._add(first_number, Message.VERSION if known_form else Message.TITLE)

            if known_form:
                return

        for number, line in lines[1:] if first.startswith("# ") else lines:
            self._read_line(number, line)

        self._check_whole_file()

    def _add(self, line: int, message: Message) -> None:
        self.problems.append(Problem(line, message))

    def _add_if_seen(self, line: int, message: Message, key: str) -> None:
        if (message, key) in self._seen:
            self._add(line, message)

        self._seen.add((message, key))

    def _read_line(self, number: int, line: str) -> None:
        heading = line.startswith("#")
        problems = len(self.problems)

        if heading:
            self._section = line if line in self._sections else None
            self._heading_refused |= self._section is None

        if not line.isprintable() or INVISIBLE.search(line):
            self._add(number, Message.CHARACTERS)
        elif heading and self._section is None:
            self._add(number, Message.SECTION)
        elif heading:
            self._add_if_seen(number, Message.DUPLICATE_SECTION, line)
        elif self._section is None:
            self._add(number, Message.OUTSIDE)
        else:
            self._sections[self._section](number, line)

        # A ticked AI without an adapter is understood, so it hides nothing.
        not_understood = any(problem.message is not Message.NO_ADAPTER for problem in self.problems[problems:])

        if self._section is not None and not_understood:
            self._refused_sections.add(self._section)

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

        if reference.effort is not None and reference.effort not in ai.efforts:
            self._add(number, Message.EFFORT)

        self._uses.append((number, reference.name, capability))

        return reference

    def _limit_line(self, number: int, line: str) -> None:
        if not line.startswith(TIMEOUT_PREFIX):
            self._add(number, Message.UNKNOWN_LIMIT)

            return

        self._add_if_seen(number, Message.DUPLICATE_LIMIT, TIMEOUT_PREFIX)
        match = TIMEOUT.fullmatch(line)

        if match is None or int(match[1]) > MAX_TIMEOUT_MINUTES:
            self._add(number, Message.TIMEOUT)

            return

        self._timeout = int(match[1])

    def _project_line(self, number: int, line: str) -> None:
        checkbox = CHECKBOX.fullmatch(line)
        match = PROJECT.fullmatch(checkbox[2]) if checkbox else None

        # An allowed project needs its origin; a forbidden one is forbidden whatever the origin.
        if checkbox is None or match is None or (checkbox[1] == "x") != (match[2] is not None):
            self._add(number, Message.PROJECT_FORMAT)

            return

        project = Project(match[1], match[2])

        if not _is_project_path(project.path):
            self._add(number, Message.PROJECT_PATH)

        if project.origin is not None and not _is_origin(project.origin):
            self._add(number, Message.PROJECT_ORIGIN)

        self._add_if_seen(number, Message.DUPLICATE_PROJECT, project.path)
        self._projects.append(project)

    def _check_whole_file(self) -> None:
        ais_found = (Message.DUPLICATE_SECTION, AIS_SECTION) in self._seen
        ais_known = ais_found and AIS_SECTION not in self._refused_sections

        # A refused heading may be the missing one.
        if not ais_found and not self._heading_refused:
            self._add(1, Message.MISSING_AIS)

        for number, name, capability in self._uses:
            if ais_known and not self._ais.get(name):
                self._add(number, Message.UNTICKED_AI)

            if capability is not None and capability not in KNOWN_AIS[name].capabilities:
                self._add(number, Message.CAPABILITY)

        if self._writes_line is None or SECOND_SECTION in self._refused_sections:
            return

        if "Testing" not in self._ticked_second:
            self._add(self._writes_line, Message.WRITES_WITHOUT_TESTING)


def _is_project_path(path: str) -> bool:
    # normpath() keeps a leading "//".
    return path.startswith("/") and not path.startswith("//") and path != "/" and posixpath.normpath(path) == path


def _is_origin(origin: str) -> bool:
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
