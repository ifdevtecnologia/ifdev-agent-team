"""Command line of the second validation (decision records 0008 and 0009). Its `check` is the check of the toolkit
settings, loaded from the settings/ directory of the same checkout. It starts no process and uses no network."""

import sys

# Before any other import, __future__ included: without -I and -S, the project's environment can choose what is
# imported. It protects against an accident only, because the interpreter's startup code has already run.
if not (sys.flags.isolated and sys.flags.no_site):
    print("error: run this command as python3 -I -S -B", file=sys.stderr)
    sys.exit(2)

import os  # noqa: E402
from importlib.machinery import ModuleSpec, SourceFileLoader  # noqa: E402
from importlib.util import spec_from_file_location  # noqa: E402

# Resolved, because it is installed as a link: the settings code is the one of the same checkout.
SETTINGS = os.path.join(os.path.dirname(os.path.dirname(os.path.realpath(__file__))), "settings")
MODULES = ("toolkit_settings", "ts_schema", "ts_read", "ts_parse")


class _SourceFinder:
    """Finds the settings modules in their source files only. Their directory is never in sys.path, where an
    ignored package or extension module would win over the source, or take the place of a standard module."""

    @staticmethod
    def find_spec(name: str, path: object = None, target: object = None) -> "ModuleSpec | None":
        if name not in MODULES:
            return None

        source = os.path.join(SETTINGS, f"{name}.py")

        return spec_from_file_location(name, source, loader=SourceFileLoader(name, source))


sys.meta_path.insert(0, _SourceFinder)
# An ignored __pycache__ of the checkout may hold code that differs from the source (an unchecked .pyc),
# and -B only avoids writing it: no cache is found below this path.
sys.pycache_prefix = os.devnull

import toolkit_settings  # noqa: E402

USAGE = """\
Usage: second_ai.py check

  check       validate ~/.config/ifdev-agent-team/config.md and print the settings in effect
  -h, --help  show this help

Run it with python3 -I -S -B. It is the check of settings/toolkit_settings.py and starts no AI. Exit status:
0 valid or no file, 1 problems, 2 usage or output error.
"""


def main(arguments: list[str], home: "str | None" = None) -> int:
    """<home> replaces the user's own home directory, for tests only."""
    if arguments in (["-h"], ["--help"], ["check", "-h"], ["check", "--help"]):
        print(USAGE, end="")

        return toolkit_settings.VALID

    if arguments != ["check"]:
        # The arguments are not repeated: they may hold a value.
        print(f"error: missing or unknown arguments\n{USAGE}", end="", file=sys.stderr)

        return toolkit_settings.USAGE_ERROR

    return toolkit_settings.main(["check"], home)


if __name__ == "__main__":
    sys.exit(toolkit_settings.run(main))
