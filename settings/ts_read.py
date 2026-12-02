"""Finds the home directory and reads the settings file (decision record 0009). Everything is checked
on the open descriptors, so what was checked is what is read."""

from __future__ import annotations

import errno
import os
import pwd
import stat

from ts_schema import DIRECTORY, FILE_NAME, MAX_BYTES, Message, refuse

WRITABLE_BY_OTHERS = stat.S_IWGRP | stat.S_IWOTH
READABLE_BY_OTHERS = stat.S_IRGRP | stat.S_IROTH


def own_home() -> str:
    """The home directory of the effective user, from the user database and never from HOME. Raises SettingsError."""
    try:
        home = pwd.getpwuid(os.geteuid()).pw_dir
    except KeyError:
        raise refuse(Message.HOME) from None

    if not home.startswith("/"):
        raise refuse(Message.HOME)

    return home


def check_home_variable(home: str, variable: str | None) -> None:
    """Refuses a HOME variable that is set and is not <home>: something changed it, and its file may not be the user's."""
    if variable is None:
        return

    if not variable.startswith("/") or os.path.realpath(variable) != os.path.realpath(home):
        raise refuse(Message.HOME_VARIABLE)


def read_file(home: str, readable: list[bool] | None = None) -> bytes | None:
    """The bytes of the file below <home>, or None without a file. Raises SettingsError. When given, <readable> gets
    whether the group or others can read the file: not a problem, but its paths are personal."""
    if not home.startswith("/"):
        raise refuse(Message.HOME)

    try:
        directory = os.open(os.path.join(home, DIRECTORY), os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)
    except FileNotFoundError:
        return None
    except OSError as error:
        not_a_directory = error.errno in (errno.ENOTDIR, errno.ELOOP)

        raise refuse(Message.DIRECTORY if not_a_directory else Message.UNREADABLE) from None

    try:
        _check_owner(os.fstat(directory), Message.DIRECTORY_OWNER, Message.DIRECTORY_WRITABLE)

        return _read_in(directory, readable)
    except OSError:
        raise refuse(Message.UNREADABLE) from None
    finally:
        os.close(directory)


def _read_in(directory: int, readable: list[bool] | None) -> bytes | None:
    try:
        # O_NONBLOCK: opening a FIFO must not wait for a writer.
        handle = os.open(FILE_NAME, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=directory)
    except FileNotFoundError:
        return None
    except OSError as error:
        if error.errno == errno.ELOOP:
            raise refuse(Message.SYMLINK) from None

        # A socket cannot be opened.
        if error.errno in (errno.ENXIO, errno.EOPNOTSUPP):
            raise refuse(Message.NOT_REGULAR) from None

        raise

    try:
        status = os.fstat(handle)

        if not stat.S_ISREG(status.st_mode):
            raise refuse(Message.NOT_REGULAR)

        _check_owner(status, Message.OWNER, Message.WRITABLE)

        if readable is not None:
            readable.append(bool(status.st_mode & READABLE_BY_OTHERS))

        # The bound is on what is read: the size may change after the checks.
        with os.fdopen(handle, "rb", closefd=False) as stream:
            data = stream.read(MAX_BYTES + 1)
    finally:
        os.close(handle)

    if len(data) > MAX_BYTES:
        raise refuse(Message.TOO_LARGE)

    return data


def _check_owner(status: os.stat_result, owner: Message, writable: Message) -> None:
    if status.st_uid != os.geteuid():
        raise refuse(owner)

    if status.st_mode & WRITABLE_BY_OTHERS:
        raise refuse(writable)
