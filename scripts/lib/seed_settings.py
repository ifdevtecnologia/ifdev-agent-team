"""Creates the toolkit settings file from config.example.md when it is absent (decision record 0009, decision 7,
as amended by the owner after review).

Run by install.sh as `python3 -I -S -B seed_settings.py [--dry-run] <home>`; the example is the checkout's own
config.example.md, found from this script's location.

- A file that already exists, in any state, is left untouched and reported as present, whatever the state of the
  home directory or of ~/.config.
- A home directory or ~/.config that is a symbolic link, belongs to another user or can be written by its group or
  by others is skipped: the file is not created, a warning names the reason, and the installation goes on.
- The settings directory keeps the strict rule: a symbolic link, another owner or a group- or other-writable mode is
  refused, and the installer stops before any change.

The creation works on open descriptors, never follows a link and links the file into place, which never overwrites
anything. Exit status: 0 created, present, skipped or (dry run) would create; 1 refused or not created because of an
error, before the file existed; 2 usage.
"""

import sys

if not (sys.flags.isolated and sys.flags.no_site):
    print("error: run this command as python3 -I -S -B", file=sys.stderr)
    sys.exit(2)

import errno  # noqa: E402
import os  # noqa: E402
import stat  # noqa: E402

CONFIG = ".config"
DIRECTORY = "ifdev-agent-team"
FILE_NAME = "config.md"
SHOWN_DIRECTORY = f"~/{CONFIG}/{DIRECTORY}"
SHOWN_FILE = f"{SHOWN_DIRECTORY}/{FILE_NAME}"
MAX_BYTES = 64 * 1024
WRITABLE_BY_OTHERS = stat.S_IWGRP | stat.S_IWOTH
DIRECTORY_FLAGS = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
# The checkout's example, two levels above scripts/lib/; never taken from the arguments.
EXAMPLE = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.realpath(__file__)))), "config.example.md")
USAGE = "Usage: seed_settings.py [--dry-run] <home>\n"


class Refused(Exception):
    """The settings directory is not safe: the installer stops. The message names no value."""


class Skipped(Exception):
    """The home directory or ~/.config is not safe: the file is not created and the installation goes on."""


def _warn(message: str) -> None:
    print(f"warning: {message}", file=sys.stderr)


def _problem(status: os.stat_result, shown: str) -> "str | None":
    """Why a directory is not safe to create the file below it, or None."""
    if stat.S_ISLNK(status.st_mode):
        return f"{shown} is a symbolic link"

    if not stat.S_ISDIR(status.st_mode):
        return f"{shown} is not a directory"

    if status.st_uid != os.geteuid():
        return f"{shown} belongs to another user"

    if status.st_mode & WRITABLE_BY_OTHERS:
        return f"{shown} can be written by its group or by others"

    return None


def _lstat(path: str) -> "os.stat_result | None":
    try:
        return os.lstat(path)
    except (FileNotFoundError, NotADirectoryError):
        return None


def _check_parents(home: str) -> None:
    """Raises Skipped when the home directory or ~/.config is not safe. A missing ~/.config is safe: it is created."""
    for path, shown in ((home, "the home directory"), (os.path.join(home, CONFIG), f"~/{CONFIG}")):
        status = _lstat(path)
        problem = None if status is None else _problem(status, shown)

        if problem:
            raise Skipped(problem)


def _open_directory(parent: int, name: str, shown: str, create: bool) -> int:
    """The descriptor of <name> below <parent>, never through a link, created with mode 0700 when missing and
    <create>. Raises FileNotFoundError when it is missing and not <create>, or vanishes after its creation."""
    try:
        return os.open(name, DIRECTORY_FLAGS, dir_fd=parent)
    except FileNotFoundError:
        if not create:
            raise
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.ENOTDIR):
            raise Refused(f"{shown} is a symbolic link or not a directory") from None

        raise Refused(f"{shown} cannot be opened") from None

    try:
        os.mkdir(name, 0o700, dir_fd=parent)
    except FileExistsError:
        # Created meanwhile: it is opened and checked like any other.
        pass

    return _open_directory(parent, name, shown, create=False)


def _strict_check(descriptor: int) -> None:
    problem = _problem(os.fstat(descriptor), SHOWN_DIRECTORY)

    if problem:
        os.close(descriptor)
        raise Refused(problem)


def _existing_directory(home: str) -> "int | None":
    """The checked descriptor of the settings directory when it exists, reached without checking its parents.
    Raises Refused when it is not safe."""
    try:
        descriptor = os.open(os.path.join(home, CONFIG, DIRECTORY), DIRECTORY_FLAGS)
    except FileNotFoundError:
        return None
    except OSError as error:
        if error.errno in (errno.ELOOP, errno.ENOTDIR) and _lstat(os.path.join(home, CONFIG, DIRECTORY)) is not None:
            raise Refused(f"{SHOWN_DIRECTORY} is a symbolic link or not a directory") from None

        # ~/.config itself is not a directory: the settings directory does not exist.
        if error.errno == errno.ENOTDIR:
            return None

        raise Refused(f"{SHOWN_DIRECTORY} cannot be opened") from None

    _strict_check(descriptor)

    return descriptor


def _exists(directory: int) -> bool:
    try:
        os.stat(FILE_NAME, dir_fd=directory, follow_symlinks=False)
    except FileNotFoundError:
        return False

    return True


def _create_directories(home: str) -> int:
    """The checked descriptor of the settings directory, created through descriptors below the home directory."""
    home_descriptor = os.open(home, os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW)

    try:
        config = _open_directory(home_descriptor, CONFIG, f"~/{CONFIG}", create=True)
    finally:
        os.close(home_descriptor)

    try:
        directory = _open_directory(config, DIRECTORY, SHOWN_DIRECTORY, create=True)
    finally:
        os.close(config)

    _strict_check(directory)

    return directory


def _write_all(descriptor: int, data: bytes) -> None:
    view = memoryview(data)

    while view:
        view = view[os.write(descriptor, view):]


def _link_new_file(directory: int, data: bytes) -> bool:
    """Writes <data> to a new file, mode 0600, and links it as the settings file. False when one already exists. Once
    the file is linked, a failure to tidy up is only a warning: the file exists."""
    temporary = f".{FILE_NAME}.{os.getpid()}.{os.urandom(8).hex()}"
    descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600, dir_fd=directory)

    try:
        try:
            os.fchmod(descriptor, 0o600)
            _write_all(descriptor, data)
            os.fsync(descriptor)
        finally:
            os.close(descriptor)

        # link() never replaces an existing name, unlike rename().
        os.link(temporary, FILE_NAME, src_dir_fd=directory, dst_dir_fd=directory, follow_symlinks=False)
    except FileExistsError:
        os.unlink(temporary, dir_fd=directory)

        return False
    except BaseException:
        os.unlink(temporary, dir_fd=directory)
        raise

    try:
        os.unlink(temporary, dir_fd=directory)
        os.fsync(directory)
    except OSError:
        _warn(f"{SHOWN_FILE} was created, but its temporary file could not be removed or its directory synced")

    return True


def seed(home: str, data: bytes, dry_run: bool) -> str:
    """What was done, or would be: "created", "would create" or "present". Raises Refused or Skipped."""
    directory = _existing_directory(home)

    if directory is not None:
        try:
            if _exists(directory):
                return "present"
        finally:
            os.close(directory)

    _check_parents(home)

    if dry_run:
        return "would create"

    try:
        directory = _create_directories(home)
    except FileNotFoundError:
        # A directory that vanished right after its creation: nothing was created.
        raise OSError(errno.ENOENT, "a directory disappeared while it was created") from None

    try:
        return "created" if _link_new_file(directory, data) else "present"
    finally:
        os.close(directory)


def _read_example(path: str) -> bytes:
    with open(path, "rb") as stream:
        data = stream.read(MAX_BYTES + 1)

    if len(data) > MAX_BYTES:
        raise ValueError("the example is larger than 64 KiB")

    return data


def main(arguments: list[str]) -> int:
    dry_run = arguments[:1] == ["--dry-run"]
    positional = arguments[1:] if dry_run else arguments

    if len(positional) != 1 or not positional[0].startswith("/"):
        print(f"error: missing or unknown arguments\n{USAGE}", end="", file=sys.stderr)

        return 2

    home = positional[0]

    try:
        result = seed(home, _read_example(EXAMPLE), dry_run)
    except Refused as refused:
        print(f"refused: {refused}; {SHOWN_FILE} was not created", file=sys.stderr)

        return 1
    except Skipped as skipped:
        state = "skipped" if dry_run else "not created"
        print(f"{state}: {SHOWN_FILE}, because {skipped}; the installation goes on without it", file=sys.stderr)

        return 0
    except (OSError, ValueError) as error:
        reason = error if isinstance(error, ValueError) else error.strerror
        print(f"refused: {SHOWN_FILE} could not be created: {reason}", file=sys.stderr)

        return 1

    messages = {
        "created": f"created: {SHOWN_FILE} from config.example.md (mode 0600)",
        "would create": f"would create: {SHOWN_FILE} from config.example.md (mode 0600)",
        "present": f"present: {SHOWN_FILE} (left untouched)",
    }
    print(messages[result])

    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
