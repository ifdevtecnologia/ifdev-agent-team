"""Command line of the toolkit settings (decision record 0009): `check` validates the file and prints the
settings in effect, `get` prints one operational setting. It starts no process and uses no network."""

import sys

# Before any other import, __future__ included: without -I and -S, the project's environment can choose what is
# imported. It protects against an accident only, because the interpreter's startup code has already run.
if not (sys.flags.isolated and sys.flags.no_site):
    print("error: run this command as python3 -I -S -B", file=sys.stderr)
    sys.exit(2)

import os  # noqa: E402
import shutil  # noqa: E402
from collections.abc import Callable  # noqa: E402
from importlib.machinery import ModuleSpec, SourceFileLoader  # noqa: E402
from importlib.util import spec_from_file_location  # noqa: E402

# Resolved, because it is installed as a link.
RUNTIME = os.path.dirname(os.path.realpath(__file__))
MODULES = ("ts_schema", "ts_read", "ts_parse")


class _SourceFinder:
    """Finds the modules of the runtime in their source files only. Its directory is never in sys.path, where an
    ignored package or extension module would win over the source, or take the place of a standard module."""

    @staticmethod
    def find_spec(name: str, path: object = None, target: object = None) -> "ModuleSpec | None":
        if name not in MODULES:
            return None

        source = os.path.join(RUNTIME, f"{name}.py")

        return spec_from_file_location(name, source, loader=SourceFileLoader(name, source))


sys.meta_path.insert(0, _SourceFinder)
# An ignored __pycache__ of the checkout may hold code that differs from the source (an unchecked .pyc),
# and -B only avoids writing it: no cache is found below this path.
sys.pycache_prefix = os.devnull

from ts_parse import is_clean, is_normalized_path, parse, retired_sections  # noqa: E402
from ts_read import check_home_variable, own_home, read_file  # noqa: E402
from ts_schema import (  # noqa: E402
    AUTO_EFFORT,
    BY_KEY,
    DEFAULTS,
    GET_NAMES,
    KNOWN_AIS,
    MAY_WRITE_TESTS,
    PATH,
    PHASES,
    RUN_PHASE,
    SECOND_VALIDATIONS,
    SHOWN_PATH,
    VALUE_SETTINGS,
    AIReference,
    Problem,
    Settings,
    SettingsError,
    Value,
    ValueSetting,
)

VALID, PROBLEMS, USAGE_ERROR, NOT_SET = 0, 1, 2, 3
# The exit status when the output cannot be written: never one that says something about the file.
OUTPUT_ERROR = USAGE_ERROR
USAGE = f"""\
Usage: toolkit_settings.py check
       toolkit_settings.py get <name>

  check       validate {SHOWN_PATH} and print the settings in effect
  get         print the value in effect of one setting: {", ".join(GET_NAMES)}
  -h, --help  show this help

Run it with python3 -I -S -B. Exit status of check: 0 valid or no file, 1 problems, 2 usage or output error.
Exit status of get: 0 value printed, 1 unusable variable, file or HOME, 2 usage or output error, 3 path not set.
"""
NOT_SUPPORTED = "not supported yet"
# The second validations that the second-ai engine of the same checkout runs.
RUN_SECOND = ("Architecture", "Review", "Testing")
RUNS_SECOND = "runs when another AI conducts, in an allowed project"
PRINCIPAL = "the principal AI"
ASKS_FIRST = "the main agent asks first"
NOT_USED = f"{SHOWN_PATH}: not usable, so nothing in it is used"
READABLE_NOTICE = f"notice: others can read {SHOWN_PATH}; run chmod 600 on it to keep its paths private"
SWITCH_VARIABLE = {"0": False, "1": True}
OPERATIONAL_SECTIONS = ("Process metrics", "Benchmark")


def _described(reference: AIReference) -> str:
    model = f", model {reference.model}" if reference.model else ""
    effort = f", effort {reference.effort}" if reference.effort else ""

    return f"{reference.name}{model}{effort}"


def _ai_line(name: str, ticked: bool) -> str:
    if not ticked:
        return f"- {name}: off"

    # Absolute entries only, so the directory the command runs in does not count.
    path = os.pathsep.join(entry for entry in os.environ.get("PATH", "").split(os.pathsep) if entry.startswith("/"))
    found = "found" if shutil.which(KNOWN_AIS[name].executable, path=path) else "not found"

    return f"- {name}: on (executable {found})"


def _phase_line(phase: str, reference: "AIReference | None") -> str:
    if reference is None:
        return f"- {phase}: {PRINCIPAL}"

    conductors = _delegating(phase, reference)

    if conductors:
        return f"- {phase}: {_described(reference)} ({_runs_in_place(reference, conductors)})"

    if reference.model or reference.effort:
        return f"- {phase}: {_described(reference)} ({_applied_when(reference)})"

    # Without a model or an effort, the conducting AI runs the phase as if the line were omitted.
    return f"- {phase}: {reference.name} (runs only when this AI conducts; with another AI conducting, {NOT_SUPPORTED})"


def _delegating(phase: str, reference: AIReference) -> "list[str]":
    """The conducting AIs for which the line makes its AI run the phase's roles in place of theirs (decision record
    0010), as the engine's plan decides it."""
    if RUN_PHASE not in KNOWN_AIS[reference.name].capabilities:
        return []

    return [name for name, ai in KNOWN_AIS.items() if name != reference.name and phase in ai.delegates_phases]


def _runs_in_place(reference: AIReference, conductors: "list[str]") -> str:
    """When the line's AI runs the phase's roles: in place of the conducting AI's, in an allowed project, and, for a
    line without a model or an effort, as the principal AI when it conducts itself, and, for one with them, applied when
    it conducts itself and can apply them."""
    if not (reference.model or reference.effort):
        itself = ", and when this AI conducts"
    elif KNOWN_AIS[reference.name].applies_phases():
        itself = ", and applied when this AI conducts"
    else:
        itself = ""

    return (f"runs the roles in place of the main AI's when {' or '.join(conductors)} conducts, in an allowed "
            f"project{itself}; otherwise {ASKS_FIRST}")


def _applied_when(reference: AIReference) -> str:
    """When a phase's model and effort apply: only while their AI conducts, through a tool that takes the model."""
    ai = KNOWN_AIS[reference.name]

    if not ai.applies_phases():
        return NOT_SUPPORTED

    if ai.refuses_phase_model(reference.model):
        models = ai.phase_models
        accepted = ", ".join(models[:-1]) + f" or {models[-1]}"

        return f"model not supported by {ai.tool}, which accepts {accepted}; {ASKS_FIRST}"

    estimate = "; the effort follows the task's estimate" if reference.effort == AUTO_EFFORT else ""

    return f"applied when {reference.name} conducts{estimate}; with another AI conducting, {ASKS_FIRST}"


def _second_lines(settings: Settings) -> list[str]:
    lines = []

    for name in SECOND_VALIDATIONS:
        second = settings.second.get(name)
        if not second or not second.ticked:
            lines.append(f"- {name}: off")

            continue

        lines.append(f"- {name}: {_described(second.reference)} ({RUNS_SECOND if name in RUN_SECOND else NOT_SUPPORTED})")

    return [*lines, f"- {MAY_WRITE_TESTS}: {'yes' if settings.may_write_tests else 'no'}"]


def _project_lines(settings: Settings) -> list[str]:
    if not settings.projects:
        return ["- none"]

    return [
        f"- forbidden: `{project.path}`" if project.origin is None else f"- allowed: `{project.path}` origin `{project.origin}`"
        for project in settings.projects
    ]


def _shown(setting: ValueSetting, value: Value) -> str:
    if value is None:
        return "not set"

    if setting.kind == PATH:
        return f"`{value}`"

    if isinstance(value, bool):
        return "on" if value else "off"

    return f"{value} minutes"


def _value_line(settings: Settings, setting: ValueSetting) -> str:
    default = "" if setting.key in settings.values or setting.default is None else " (default)"

    return f"- {setting.label}: {_shown(setting, settings.value(setting.key))}{default}"


def _operational_lines(settings: Settings) -> list[str]:
    lines = []

    for section in OPERATIONAL_SECTIONS:
        lines += ["", f"{section}:", *(_value_line(settings, setting) for setting in VALUE_SETTINGS if setting.section == section)]

    return lines


def _settings_lines(settings: Settings) -> list[str]:
    return [
        "The second validations of Architecture, Review and Testing, another AI for the Review and Architecture phases",
        "when Claude conducts, and a phase's model and effort when Claude or Codex conducts, change a session; another",
        f"AI for the other phases, or for any phase with Codex conducting, is {NOT_SUPPORTED},",
        "the process metrics take their local directory from it, and the benchmark does not read it yet.",
        "",
        "AIs:",
        *(_ai_line(name, settings.ais.get(name, False)) for name in KNOWN_AIS),
        "",
        "Phases (the principal AI is the one that conducts the session):",
        *(_phase_line(phase, settings.phases.get(phase)) for phase in PHASES),
        "",
        "Second validation:",
        *_second_lines(settings),
        "",
        "Limits of the second validation:",
        _value_line(settings, BY_KEY["limits.timeout"]),
        "",
        "Projects of the second validation (a project that is not listed is not allowed):",
        *_project_lines(settings),
        *_operational_lines(settings),
        "",
        "For the last two sections, an environment variable that is set and not empty wins over the file (see get).",
    ]


def _problem_lines(problems: list[Problem]) -> list[str]:
    return [f"{'file' if problem.line is None else f'line {problem.line}'}: {problem.message.value}" for problem in problems]


def _home(home: "str | None") -> str:
    """The home whose file is read: the user's own, unless a test gives another. Raises SettingsError."""
    selected = own_home() if home is None else home
    check_home_variable(selected, os.environ.get("HOME"))

    return selected


def _load(home: str) -> "Settings | None":
    data = read_file(home)

    return None if data is None else parse(data)


def _notice(readable: "list[bool]") -> "list[str]":
    return [READABLE_NOTICE] if any(readable) else []


def _retired_notices(data: "bytes | None") -> "list[str]":
    sections = retired_sections(data) if data is not None else []

    return [f'notice: the section "## {name}" of {SHOWN_PATH} is no longer used and can be removed' for name in sections]


def check(home: "str | None") -> int:
    readable: list[bool] = []

    try:
        data = read_file(_home(home), readable)
        settings = None if data is None else parse(data)
    except SettingsError as error:
        print("\n".join([*_notice(readable), NOT_USED, *_problem_lines(error.problems)]))

        return PROBLEMS

    notices = [*_notice(readable), *_retired_notices(data)]

    if notices:
        print("\n".join(notices))

    if settings is None:
        print(f"{SHOWN_PATH}: no file, so every setting has its default; rerun the installer to create it.")
        print("The principal AI, the one that conducts the session, runs every phase, and there is no second validation.")

        return VALID

    print("\n".join([f"{SHOWN_PATH}: valid", *_settings_lines(settings)]))

    return VALID


def _variable_value(setting: ValueSetting, text: str) -> Value:
    """The value of a variable that is set and not empty. Raises ValueError, without the value."""
    if setting.kind == PATH:
        if not (is_clean(text) and is_normalized_path(text)):
            raise ValueError(f"error: {setting.variable} must be an absolute and normalized path")

        return text

    if text not in SWITCH_VARIABLE:
        raise ValueError(f"error: {setting.variable} must be 0 or 1")

    return SWITCH_VARIABLE[text]


def get(name: str, home: "str | None") -> int:
    setting = BY_KEY[name]

    try:
        selected = _home(home)
        variable = os.environ.get(setting.variable, "")
        # The file is not read when the variable decides.
        value = _variable_value(setting, variable) if variable else (_load(selected) or DEFAULTS).value(name)
    except SettingsError as error:
        print("\n".join([NOT_USED, *_problem_lines(error.problems)]), file=sys.stderr)

        return PROBLEMS
    except ValueError as error:
        print(error, file=sys.stderr)

        return PROBLEMS

    if value is None:
        return NOT_SET

    # Bytes: a path is printed as it is, whatever the encoding of the terminal.
    shown = value if isinstance(value, str) else ("on" if value else "off")
    sys.stdout.flush()
    sys.stdout.buffer.write(f"{shown}\n".encode())

    return VALID


def main(arguments: list[str], home: "str | None" = None) -> int:
    """<home> replaces the user's own home directory, for tests only: nothing in argv or the environment can."""
    if arguments in (["-h"], ["--help"]):
        print(USAGE, end="")

        return VALID

    if arguments == ["check"]:
        return check(home)

    if len(arguments) == 2 and arguments[0] == "get" and arguments[1] in GET_NAMES:
        return get(arguments[1], home)

    # The arguments are not repeated: they may hold a value.
    print(f"error: missing or unknown arguments\n{USAGE}", end="", file=sys.stderr)

    return USAGE_ERROR


def run(command: "Callable[[list[str]], int]" = main) -> int:
    """Runs <command> with the arguments of the process, and turns an output that cannot be written into exit 2."""
    # None when the output is closed.
    if sys.stdout is None:
        return _output_error()

    try:
        # A project path may hold characters that the terminal's encoding lacks.
        sys.stdout.reconfigure(errors="backslashreplace")
        status = command(sys.argv[1:])
        sys.stdout.flush()
    except OSError:
        # The interpreter flushes again when it ends, and would fail again.
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())

        return _output_error()

    return status


def _output_error() -> int:
    print("error: the output cannot be written", file=sys.stderr)

    return OUTPUT_ERROR


if __name__ == "__main__":
    sys.exit(run())
