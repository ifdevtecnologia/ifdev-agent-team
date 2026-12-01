"""What the commands share: usage errors without argument values and the exit statuses."""

from __future__ import annotations

import argparse
import re
import sys
from collections.abc import Callable
from typing import NoReturn

from pm_files import InputError

INPUT_ERROR = 2
INTERNAL_ERROR = 3


class Parser(argparse.ArgumentParser):
    """Reports a usage error without the arguments, which may hold a path: argparse repeats them."""

    def error(self, message: str) -> NoReturn:
        words = set(re.findall(r"[\w-]+", message))
        named = [option for option in re.findall(r"--[a-z-]+", self.format_help()) if option in words]
        options = f" ({', '.join(dict.fromkeys(named))})" if named else ""
        self.print_usage(sys.stderr)
        self.exit(INPUT_ERROR, f"error: arguments: missing_or_invalid{options}\n")


def run(action: Callable[[], list[str]]) -> int:
    """The exit status of <action>, after printing the lines it returns or its error."""
    try:
        lines = action()
    except InputError as error:
        print(f"error: {error}", file=sys.stderr)

        return INPUT_ERROR
    except Exception as error:
        # A traceback could show the content of an input, so only the type is reported.
        print(f"error: internal: {type(error).__name__}", file=sys.stderr)

        return INTERNAL_ERROR

    print("\n".join(lines))

    return 0
