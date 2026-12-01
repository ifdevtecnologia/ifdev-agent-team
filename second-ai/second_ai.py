"""Command line of the personal AI settings (decision record 0008). It starts no process and uses no network."""

import sys

# Before any other import, __future__ included: without -I and -S, the project's environment can choose what is
# imported. It protects against an accident only, because the interpreter's startup code has already run.
if not (sys.flags.isolated and sys.flags.no_site):
    print("error: run this command as python3 -I -S -B", file=sys.stderr)
    sys.exit(2)

import os  # noqa: E402
import pwd  # noqa: E402
import shutil  # noqa: E402
from importlib.machinery import ModuleSpec, SourceFileLoader  # noqa: E402
from importlib.util import spec_from_file_location  # noqa: E402

# Resolved, because it is installed as a link.
RUNTIME = os.path.dirname(os.path.realpath(__file__))
MODULES = ("sa_config", "sa_registry")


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

from sa_config import (  # noqa: E402
    DEFAULT_TIMEOUT_MINUTES,
    DIRECTORY,
    FILE_NAME,
    MAY_WRITE_TESTS,
    PHASES,
    SECOND_VALIDATIONS,
    AIReference,
    Problem,
    Settings,
    SettingsError,
    load,
)
from sa_registry import KNOWN_AIS  # noqa: E402

VALID, PROBLEMS, USAGE_ERROR = 0, 1, 2
# The exit status when the output cannot be written: never one that says something about the file.
OUTPUT_ERROR = USAGE_ERROR
SHOWN_PATH = f"~/{DIRECTORY}/{FILE_NAME}"
USAGE = f"""\
Usage: second_ai.py check

  check       validate {SHOWN_PATH} and print the settings in effect
  -h, --help  show this help

Run it with python3 -I -S -B. The check starts no AI. Exit status: 0 valid or no file, 1 problems, 2 usage
or output error.
"""
NOT_SUPPORTED = "not supported yet"
PRINCIPAL = "the principal AI"
OTHER_HOME = "notice: HOME is not this user's home directory, so this may not be the personal file"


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

    if reference.model or reference.effort:
        return f"- {phase}: {_described(reference)} ({NOT_SUPPORTED})"

    # Without a model or an effort, the conducting AI runs the phase as if the line were omitted.
    return f"- {phase}: {reference.name} (runs only when this AI conducts; with another AI conducting, {NOT_SUPPORTED})"


def _second_lines(settings: Settings) -> list[str]:
    lines = []

    for name in SECOND_VALIDATIONS:
        second = settings.second.get(name)
        state = f"{_described(second.reference)} ({NOT_SUPPORTED})" if second and second.ticked else "off"
        lines.append(f"- {name}: {state}")

    may_write = f"yes ({NOT_SUPPORTED})" if settings.may_write_tests else "no"

    return [*lines, f"- {MAY_WRITE_TESTS}: {may_write}"]


def _project_lines(settings: Settings) -> list[str]:
    if not settings.projects:
        return ["- none"]

    return [
        f"- forbidden: `{project.path}`" if project.origin is None else f"- allowed: `{project.path}` origin `{project.origin}`"
        for project in settings.projects
    ]


def _settings_lines(settings: Settings) -> list[str]:
    timeout = settings.timeout_minutes
    minutes = f"{DEFAULT_TIMEOUT_MINUTES} minutes (default)" if timeout is None else f"{timeout} minutes"

    return [
        f"{SHOWN_PATH}: valid",
        "Nothing in this file changes a session yet: another AI, a model or an effort for a phase and the second",
        f"validation are {NOT_SUPPORTED}.",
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
        f"- Timeout: {minutes}",
        "",
        "Projects of the second validation (a project that is not listed is not allowed):",
        *_project_lines(settings),
    ]


def _problem_line(problem: Problem) -> str:
    place = "file" if problem.line is None else f"line {problem.line}"

    return f"{place}: {problem.message.value}"


def _is_own_home(home: str) -> bool:
    try:
        own = pwd.getpwuid(os.geteuid()).pw_dir
    except KeyError:
        return False

    return home.startswith("/") and own.startswith("/") and os.path.realpath(home) == os.path.realpath(own)


def check(home: str) -> int:
    if not _is_own_home(home):
        print(OTHER_HOME)

    try:
        settings = load(home)
    except SettingsError as error:
        print(f"{SHOWN_PATH}: invalid, so nothing in it is used")
        print("\n".join(_problem_line(problem) for problem in error.problems))

        return PROBLEMS

    if settings is None:
        print(f"{SHOWN_PATH}: no file, so {PRINCIPAL}, the one that conducts the session, runs every phase")
        print("and there is no second validation.")

        return VALID

    print("\n".join(_settings_lines(settings)))

    return VALID


def main(arguments: list[str], home: str) -> int:
    if arguments in (["-h"], ["--help"], ["check", "-h"], ["check", "--help"]):
        print(USAGE, end="")

        return VALID

    if arguments != ["check"]:
        # The arguments are not repeated: they may hold a value.
        print(f"error: missing or unknown arguments\n{USAGE}", end="", file=sys.stderr)

        return USAGE_ERROR

    return check(home)


def run() -> int:
    # None when the output is closed.
    if sys.stdout is None:
        return _output_error()

    try:
        # A project path may hold characters that the terminal's encoding lacks.
        sys.stdout.reconfigure(errors="backslashreplace")
        status = main(sys.argv[1:], os.environ.get("HOME", ""))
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
