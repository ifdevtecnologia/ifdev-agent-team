"""Safe access to the owner's files: regular files and directories outside every Git repository, never
through a link. Errors carry a place and a category only, never a path or content."""

from __future__ import annotations

import os
import stat
from pathlib import Path

from pm_records import strict_json

INVALID_JSON = "invalid_json"


class InputError(Exception):
    """A problem that stops the run; its text holds only a place (file role, ordinals) and a category."""

    def __init__(self, place: str, category: str) -> None:
        super().__init__(f"{place}: {category}")


def check_outside_git(path: Path, place: str) -> None:
    for start in {Path(os.path.abspath(path)), Path(os.path.realpath(path))}:
        if any(os.path.lexists(ancestor / ".git") for ancestor in (start, *start.parents)):
            raise InputError(place, "inside_git_repository")


def _mode(path: Path) -> int | None:
    try:
        return os.lstat(path).st_mode
    except (OSError, ValueError):
        return None


def require_directory(path: Path, place: str) -> None:
    mode = _mode(path)

    if mode is None or not stat.S_ISDIR(mode):
        raise InputError(place, "missing_or_not_a_directory")


def check_directory(path: Path, place: str) -> None:
    require_directory(path, place)
    check_outside_git(path, place)


def check_output_directory(path: Path, names: tuple[str, ...], place: str) -> None:
    """An existing directory where each file is absent or regular, or a missing one with an existing parent."""
    if _mode(path) is None:
        parent = Path(os.path.abspath(path)).parent
        check_outside_git(parent, place)
        # The parent may be a link (for example to another disk); what it points to must be a directory.
        check_directory(Path(os.path.realpath(parent)), place)

        return

    check_directory(path, place)

    for name in names:
        mode = _mode(path / name)

        if mode is not None and not stat.S_ISREG(mode):
            raise InputError(place, "existing_output_not_a_regular_file")


def read_bytes(path: Path, place: str) -> bytes:
    try:
        handle = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
    except (OSError, ValueError):
        raise InputError(place, "missing_unreadable_or_link") from None

    if not stat.S_ISREG(os.fstat(handle).st_mode):
        os.close(handle)

        raise InputError(place, "not_a_regular_file")

    with os.fdopen(handle, "rb") as stream:
        return stream.read()


def read_text(path: Path, place: str, category: str) -> str:
    """The UTF-8 text of a file outside every Git repository; <category> is the error of any other bytes."""
    check_outside_git(path, place)

    try:
        return read_bytes(path, place).decode("utf-8")
    except ValueError:
        raise InputError(place, category) from None


def read_json(path: Path, place: str) -> object:
    return _parse_all([read_text(path, place, INVALID_JSON)], place)[0]


def read_json_lines(path: Path, place: str) -> list[object]:
    """One JSON value per line; blank lines are ignored."""
    return _parse_all([line for line in read_text(path, place, INVALID_JSON).split("\n") if line.strip()], place)


def _parse_all(texts: list[str], place: str) -> list[object]:
    try:
        return [strict_json(text) for text in texts]
    except ValueError:
        raise InputError(place, INVALID_JSON) from None


def list_directory(path: Path, place: str) -> list[os.DirEntry]:
    """The entries of a directory by name, without the dot files of the file manager or a sync tool."""
    try:
        with os.scandir(path) as entries:
            return sorted((entry for entry in entries if not entry.name.startswith(".")), key=lambda entry: entry.name)
    except OSError:
        raise InputError(place, "unreadable_directory") from None
