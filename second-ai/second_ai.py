"""Command line of the second validation (decision records 0008 and 0009). Its `check` is the check of the toolkit
settings, loaded from the settings/ directory of the same checkout. `plan` and `run` are the engine (sa_*.py next to it); only `run` starts the second AI, and none of them uses the network itself."""

import sys

# Before any other import, __future__ included: without -I and -S, the project's environment can choose what is
# imported. It protects against an accident only, because the interpreter's startup code has already run.
if not (sys.flags.isolated and sys.flags.no_site):
    print("error: run this command as python3 -I -S -B", file=sys.stderr)
    sys.exit(2)

import os  # noqa: E402
from importlib.machinery import ModuleSpec, SourceFileLoader  # noqa: E402
from importlib.util import spec_from_file_location  # noqa: E402

# Resolved, because it is installed as a link: the engine and the settings code are the ones of the same checkout.
RUNTIME = os.path.dirname(os.path.realpath(__file__))
SETTINGS = os.path.join(os.path.dirname(RUNTIME), "settings")
SETTINGS_MODULES = ("toolkit_settings", "ts_schema", "ts_read", "ts_parse")
ENGINE_MODULES = ("sa_adapters", "sa_answer", "sa_change", "sa_gate", "sa_git", "sa_guard", "sa_process", "sa_project",
                  "sa_prompt", "sa_run")
MODULES = SETTINGS_MODULES + ENGINE_MODULES


class _SourceFinder:
    """Finds the modules of the engine and of the settings in their source files only. Their directories are never in
    sys.path, where an ignored package or extension module would win over the source, or take the place of a standard
    module."""

    @staticmethod
    def find_spec(name: str, path: object = None, target: object = None) -> "ModuleSpec | None":
        if name not in MODULES:
            return None

        source = os.path.join(SETTINGS if name in SETTINGS_MODULES else RUNTIME, f"{name}.py")

        return spec_from_file_location(name, source, loader=SourceFileLoader(name, source))


sys.meta_path.insert(0, _SourceFinder)
# An ignored __pycache__ of the checkout may hold code that differs from the source (an unchecked .pyc),
# and -B only avoids writing it: no cache is found below this path.
sys.pycache_prefix = os.devnull

import json  # noqa: E402
import signal  # noqa: E402

import toolkit_settings  # noqa: E402
from ts_schema import KNOWN_AIS  # noqa: E402

# Not 0, 1 or 2, so that it never reads as a result, a problem of the file or of the arguments.
INTERNAL_ERROR = 70
# Each ends the command through an exception, so that the second AI's process group is stopped and its scratch
# directory removed; the exit status is then 128 plus the signal's number, as a shell gives it.
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
MAX_BRIEF = 64 * 1024
CONDUCTORS = {name.lower(): name for name in KNOWN_AIS}
USAGE = """\
Usage: second_ai.py check
       second_ai.py plan --conductor <ai> --repo <directory>
       second_ai.py run --kind review --conductor <ai> --repo <directory> --base <commit> --brief <file>

  check       validate ~/.config/ifdev-agent-team/config.md and print the settings in effect
  plan        print, as JSON, the phases, the second validation and the consent of the project; starts no AI
  run         run the second validation and print one JSON result, "done" or "not_run" with its reason
  -h, --help  show this help

<ai> is the AI that conducts the session (claude, codex, cursor or antigravity). <file> holds the objective and the
acceptance criteria, in UTF-8, at most 64 KiB. Run it with python3 -I -S -B. Exit status: 0 for a check without
problems, any plan and any run result (also "not_run"), 1 problems of the file (check), 2 usage or output error,
70 unexpected internal error (nothing else is printed), 130, 143 or 129 interrupted by SIGINT, SIGTERM or SIGHUP.
"""
PLAN_OPTIONS = ("--conductor", "--repo")
RUN_OPTIONS = ("--kind", "--conductor", "--repo", "--base", "--brief")


class _Usage(Exception):
    """The arguments cannot be used. The message never repeats them: they may hold a value."""


def _options(arguments: "list[str]", names: "tuple[str, ...]") -> "dict[str, str]":
    pairs = dict(zip(arguments[::2], arguments[1::2]))

    if len(arguments) != 2 * len(names) or sorted(pairs) != sorted(names):
        raise _Usage("missing or unknown arguments")

    conductor = CONDUCTORS.get(pairs["--conductor"].lower())

    if conductor is None:
        raise _Usage("unknown conducting AI")

    if not os.path.isdir(pairs["--repo"]):
        raise _Usage("the repository is not a directory")

    return {**pairs, "--conductor": conductor, "--repo": os.path.realpath(pairs["--repo"])}


def _brief(path: str) -> str:
    try:
        with open(path, "rb") as stream:
            data = stream.read(MAX_BRIEF + 1)
    except OSError:
        raise _Usage("the brief cannot be read") from None

    if len(data) > MAX_BRIEF:
        raise _Usage("the brief is larger than 64 KiB")

    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise _Usage("the brief is not UTF-8 text") from None


def _print(value: object) -> None:
    # ASCII only: a path with other characters is printed escaped.
    print(json.dumps(value, ensure_ascii=True))


def main(arguments: "list[str]", home: "str | None" = None, *, adapter_directory: "str | None" = None,
         timeout_seconds: "float | None" = None) -> int:
    """<home>, <adapter_directory> and <timeout_seconds> are for tests only: nothing in argv or the environment can
    set them."""
    if arguments in (["-h"], ["--help"]) or (len(arguments) == 2 and arguments[1] in ("-h", "--help")):
        print(USAGE, end="")

        return toolkit_settings.VALID

    if arguments == ["check"]:
        return toolkit_settings.main(["check"], home)

    command, rest = (arguments[0], arguments[1:]) if arguments else ("", [])

    if command not in ("plan", "run"):
        print(f"error: missing or unknown arguments\n{USAGE}", end="", file=sys.stderr)

        return toolkit_settings.USAGE_ERROR

    # The engine is loaded, by the source finder, only for the commands that use it: check reads the settings only.
    import sa_run

    options = sa_run.Options(home, adapter_directory or RUNTIME, timeout_seconds)

    try:
        if command == "plan":
            values = _options(rest, PLAN_OPTIONS)
            _print(sa_run.plan(values["--conductor"], values["--repo"], options))
        else:
            values = _options(rest, RUN_OPTIONS)

            # The second validation of Testing comes in a later release.
            if values["--kind"] != sa_run.KIND:
                raise _Usage("only --kind review is supported")

            request = sa_run.Request(values["--conductor"], values["--repo"], values["--base"], _brief(values["--brief"]))
            _print(sa_run.run(request, options))
    except (_Usage, sa_run.UsageProblem) as error:
        print(f"error: {error}\n{USAGE}", end="", file=sys.stderr)

        return toolkit_settings.USAGE_ERROR

    return toolkit_settings.VALID


class _Stopped(BaseException):
    """A stop signal, raised where the command is, so that every cleanup on the way out runs."""


def _stop(signum: int, frame: object) -> None:
    raise _Stopped(signum)


def guarded(arguments: "list[str]") -> int:
    """main(), with an unexpected error turned into its own exit status and a fixed message, without any value, and a
    stop signal into a clean stop."""
    # A signal that the caller ignores (nohup, a background job) stays ignored, and so does one whose handler was not
    # set from Python (None), which could not be put back.
    previous = {signum: handler for signum in STOP_SIGNALS
                if (handler := signal.getsignal(signum)) not in (signal.SIG_IGN, None)}

    for signum in previous:
        signal.signal(signum, _stop)

    try:
        return main(arguments)
    except _Stopped as stopped:
        print("error: interrupted", file=sys.stderr)

        return 128 + stopped.args[0]
    except Exception:
        print("error: unexpected internal error", file=sys.stderr)

        return INTERNAL_ERROR
    finally:
        for signum, handler in previous.items():
            signal.signal(signum, handler)


if __name__ == "__main__":
    sys.exit(toolkit_settings.run(guarded))
