"""What the toolkit settings file may hold (decision record 0009): its sections, the settings with a
value, the AIs it may name and every problem the check can report. Adding a setting or an AI is one
entry here."""

from __future__ import annotations

from enum import Enum
from typing import NamedTuple, Union

DIRECTORY = ".config/ifdev-agent-team"
FILE_NAME = "config.md"
SHOWN_PATH = f"~/{DIRECTORY}/{FILE_NAME}"
MAX_BYTES = 64 * 1024
TITLE = "# Toolkit settings v1"

AIS = "AIs"
PHASES_SECTION = "Phases"
SECOND = "Second validation"
PROJECTS = "Projects"
LIMITS = "Limits"
METRICS = "Process metrics"
NOTIFICATIONS = "Notifications"
BENCHMARK = "Benchmark"

PHASES = ("Analysis", "Architecture", "Design", "Implementation", "Review", "Testing")
MAY_WRITE_TESTS = "Testing may write new tests"
NO_ORIGIN = "none"

RUN_PHASE = "run_phase"
SECOND_ARCHITECTURE = "second_architecture"
SECOND_REVIEW = "second_review"
SECOND_TESTING = "second_testing"
# In the order of the phases.
SECOND_VALIDATIONS = {"Architecture": SECOND_ARCHITECTURE, "Review": SECOND_REVIEW, "Testing": SECOND_TESTING}
# The effort of a phase line that follows the task's estimate (decision record 0009, amendment of issue #112).
AUTO_EFFORT = "auto"


class KnownAI(NamedTuple):
    # Without any capability, the AI is known but has no adapter yet.
    capabilities: frozenset[str] = frozenset()
    efforts: tuple[str, ...] = ()
    executable: str = ""
    # The models its tool accepts for a role it starts while it conducts; empty when it cannot apply a phase's
    # model and effort to its roles yet, or when it takes any model (`any_phase_model`).
    phase_models: tuple[str, ...] = ()
    tool: str = ""
    # The phases whose roles another AI may run in place of this AI's own while it conducts (decision record 0010):
    # the phase line names that AI, and the engine's `run --kind role` starts it.
    delegates_phases: tuple[str, ...] = ()
    # Whether its tool takes any model for a role it starts while it conducts: a slug of the account's catalog, which
    # only the call accepts or refuses, so it is never checked offline and `phase_models` stays empty (issue #136).
    any_phase_model: bool = False

    def applies_phases(self) -> bool:
        """Whether it applies a phase's model and effort to the roles it starts while it conducts."""
        return self.any_phase_model or bool(self.phase_models)

    def refuses_phase_model(self, model: str | None) -> bool:
        """Whether a phase's <model> is known, offline, not to be one its tool accepts."""
        return model is not None and not self.any_phase_model and model not in self.phase_models


# Keyed by display name, as written in the file. Claude's efforts come from its help output. Codex's were verified
# on 2026-12-04 with codex-cli 0.167.2: its models list low to max, most also ultra, and the API also lists minimal;
# a model that does not accept the effort ends the run with an error (exit_error). Claude Code's Agent tool accepted only
# these model aliases on 2026-12-06 and refused a full model id before starting the subagent. Codex's spawn_agent took a
# `model` and a `reasoning_effort` per call with codex-cli 0.175.0, refusing an unknown model or an effort the model does
# not support at that call.
KNOWN_AIS = {
    "Claude": KnownAI(
        capabilities=frozenset({RUN_PHASE}),
        efforts=("low", "medium", "high", "xhigh", "max"),
        executable="claude",
        phase_models=("sonnet", "opus", "haiku", "fable"),
        tool="Claude Code",
        delegates_phases=("Architecture", "Review"),
    ),
    "Codex": KnownAI(
        capabilities=frozenset({RUN_PHASE, SECOND_ARCHITECTURE, SECOND_REVIEW, SECOND_TESTING}),
        efforts=("minimal", "low", "medium", "high", "xhigh", "max", "ultra"),
        executable="codex",
        any_phase_model=True,
    ),
    "Cursor": KnownAI(),
    "Antigravity": KnownAI(),
}

# The kinds of value of a "- Label: value" line.
MINUTES = "minutes"
SWITCH = "switch"
PATH = "path"

Value = Union[int, bool, str, None]


class ValueSetting(NamedTuple):
    """A "- Label: value" line of a section. Only a setting with a variable can be read with `get`, by its key."""

    key: str
    section: str
    label: str
    kind: str
    default: Value
    variable: str = ""


MAX_TIMEOUT_MINUTES = 60
VALUE_SETTINGS = (
    ValueSetting("limits.timeout", LIMITS, "Timeout", MINUTES, 20),
    ValueSetting("metrics.dir", METRICS, "Local directory", PATH, None, "PROCESS_METRICS_DIR"),
    ValueSetting("bench.runs-dir", BENCHMARK, "Runs directory", PATH, None, "BENCH_RUNS_DIR"),
    ValueSetting("bench.tasks-dir", BENCHMARK, "Tasks directory", PATH, None, "BENCH_TASKS_DIR"),
)
BY_KEY = {setting.key: setting for setting in VALUE_SETTINGS}
GET_NAMES = tuple(setting.key for setting in VALUE_SETTINGS if setting.variable)
SECTIONS = (AIS, PHASES_SECTION, SECOND, LIMITS, PROJECTS, METRICS, BENCHMARK)
# Sections of an earlier toolkit that a file may still hold (the notifications were removed in issue #155), with the
# labels of their "- Label: value" lines. A line with another label, or of another form, is a problem as in any
# section; the values are not checked and nothing in them is used.
RETIRED_SECTIONS = {NOTIFICATIONS: ("Desktop", "Sound")}


class Message(Enum):
    """Every problem the check can report (docs/second-ai.md lists them)."""

    HOME = "the home directory of this user is unknown or not an absolute path"
    HOME_VARIABLE = "HOME is not this user's home directory"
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
    TITLE = 'the first line must be exactly "# Toolkit settings v1"'
    VERSION = "this version of the settings is not known; the rest of the file was not read"
    CHARACTERS = "the line has a tab, a carriage return or another control or invisible character"
    COMMENT = 'write a comment as a whole line "<!-- text -->", without "--" or ">" in the text'
    SECTION = "unknown heading"
    DUPLICATE_SECTION = "this section is repeated"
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
    AUTO_EFFORT = "the effort auto is only for a phase"
    PHASE_FORMAT = 'write the phase as "- Phase: AI", without a checkbox'
    UNKNOWN_PHASE = "unknown phase"
    DUPLICATE_PHASE = "this phase is repeated"
    SECOND_FORMAT = 'write the second validation as "- [x] Architecture: AI", "- [x] Review: AI" or "- [x] Testing: AI"'
    UNKNOWN_SECOND = "only Architecture, Review and Testing have a second validation"
    DUPLICATE_SECOND = "this second validation is repeated"
    WRITES_WITHOUT_TESTING = "new tests are ticked without a ticked second validation of Testing"
    UNKNOWN_SETTING = "unknown setting in this section"
    DUPLICATE_SETTING = "this setting is repeated"
    TIMEOUT = "the timeout must be from 1 to 60 whole minutes"
    SWITCH = 'write "on" or "off"'
    SETTING_PATH = "write the path between backquotes, absolute and normalized"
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


def refuse(message: Message) -> SettingsError:
    """The error of a problem of the whole file."""
    return SettingsError([Problem(None, message)])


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
    projects: list[Project]
    # Only the value settings that the file sets, by key.
    values: dict[str, Value]

    def value(self, key: str) -> Value:
        return self.values.get(key, BY_KEY[key].default)


DEFAULTS = Settings({}, {}, {}, False, [], {})
