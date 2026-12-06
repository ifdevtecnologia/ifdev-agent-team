"""The tests a verification proposes (decision record 0008, decisions 3 and 10 and their amendments of issue #111): the
mechanical location rule, the staging of an accepted set outside the repository, and `apply`, which writes into the
project only the staged files the team's reviewer approved. The rule refuses the whole set at its first violation, in
a fixed order, with one reason of a closed list and the position of the entry, never its path or its content. The
second AI never writes in the project: its tests are answer data, and only `apply` writes them, as new files, without
creating a directory."""

from __future__ import annotations

import contextlib
import errno
import fnmatch
import hashlib
import json
import os
import re
import shutil
import stat
import tempfile
from typing import Any, NamedTuple

import sa_git
from sa_answer import CREDENTIALS, LABELLED
from sa_process import STAGED_PREFIX
from ts_parse import INVISIBLE

MAX_FILES = 10
MAX_SIZE = 64 * 1024
MAX_PATH = 500
MAX_MANIFEST = 64 * 1024
MANIFEST = "manifest.json"
FILES = "files"
COMPONENT = re.compile(r"[A-Za-z0-9._-]+")
DIGEST = re.compile(r"sha256:[0-9a-f]{64}")
COMMIT = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
# Names and directories that hold shared test code or configuration: described as suggested tests, never written.
FORBIDDEN_STEMS = ("conftest", "__init__", "setup")
FORBIDDEN_DIRECTORIES = ("fixtures", "helpers", "__mocks__", "testdata", "snapshots")
# A tracked file of the base commit counts as a test only when it is a regular file.
REGULAR_MODES = ("100644", "100755")


class Family(NamedTuple):
    name: str
    # Patterns of fnmatch on the file name, matched with its case.
    patterns: tuple[str, ...]


# The naming families of test files, also listed in the prompt. A language without a naming pattern for its test
# files (Rust) has no family, so its tests are only suggested in text.
FAMILIES = (
    Family("Python", ("test_*.py", "*_test.py")),
    Family("JavaScript and TypeScript", tuple(f"*.{kind}.{extension}" for kind in ("test", "spec")
                                              for extension in ("js", "jsx", "ts", "tsx", "mjs", "cjs"))),
    Family("Go", ("*_test.go",)),
    Family("Dart", ("*_test.dart",)),
    Family("Java and Kotlin", ("*Test.java", "*Tests.java", "*IT.java", "*Test.kt")),
    Family("Ruby", ("*_spec.rb", "*_test.rb")),
    Family("Bats", ("*.bats",)),
)
# Every reason the rule refuses a set for, in the order it checks them: the count first, then each entry in its order,
# each check in this order.
REFUSALS = (
    "too_many", "invalid_path", "dot_component", "duplicate_path", "invalid_name", "no_family_nearby", "parent_unsafe",
    "target_exists", "not_utf8", "hidden_characters", "shebang", "too_large", "empty_content", "credential_pattern",
    "personal_data",
)
# A set that passed the rule but could not be staged (a full disk): the result keeps its states.
STAGE_FAILED = "stage_failed"
# A secret assigned to a name whose last word says so (api_key, SECRET_KEY, clientSecret, AUTH_TOKEN, export
# API_TOKEN=), as a literal of 16 characters or more without blanks, quoted or not; a name where the word is not the
# last one (auth_url, token_type, MAX_TOKENS, author) does not count, and neither does a call or an attribute
# (get_token()).
LABELLED_SECRET = re.compile(
    r"(?<![A-Za-z0-9_])(?:[A-Za-z0-9]+_|[a-z0-9]+(?=[A-Z]))*"
    r"(?i:secret|token|auth|passphrase|(?:api|access|private|secret|signing|encryption|master|session|hmac)_?key"
    r"|client_?secret)(?![A-Za-z0-9_])"
    r"[\"']?\s*[:=]\s*(?:[\"'][^\"'\s]{16,}[\"']|[^\s\"',;()\[\]{}.]{16,}(?=[\s,;]|$))"
)
# An e-mail address, and the domains reserved for examples and tests that one may use (RFC 2606 and RFC 6761). An
# scp-style SSH remote (git@github.com:owner/repo, git@ssh.dev.azure.com:v3/org/project) is not one, since a path
# with a slash follows its colon; other text shaped like local@host.domain is, an address followed by a colon and a
# password or a port (with or without a path after it) included. The domain never stops short of its last label.
EMAIL = re.compile(
    r"[A-Za-z0-9._%+-]+@((?:[A-Za-z0-9-]+\.)+[A-Za-z]{2,})(?![A-Za-z0-9-]|\.[A-Za-z0-9-]|:(?![0-9]+/)[A-Za-z0-9~._-]+/)"
)
RESERVED_DOMAINS = ("example.com", "example.org", "example.net")
RESERVED_SUFFIXES = ("test", "invalid", "example")
# A segment of a path or of a snake or kebab name that reads as a word: an opaque run made only of them is not encoded.
WORD = re.compile(r"[A-Z]?[a-z]+[0-9]*|[A-Z]+[0-9]*|[0-9]+")
# Opaque runs that look encoded: hexadecimal of 40 characters or more with digits and letters, and base64 or base64url
# of 40 or more that mixes digits, upper and lower case and changes class often, unlike a long identifier.
HEX_RUN = re.compile(r"(?<![0-9A-Za-z])[0-9a-fA-F]{40,}(?![0-9A-Za-z])")
OPAQUE_RUN = re.compile(r"[A-Za-z0-9+/_-]{40,}")
OPEN_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
OPEN_FILE = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
CREATE = os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW


class Refusal(NamedTuple):
    reason: str
    # The 1-based position of the first entry that breaks the rule; None when the whole set does (too_many).
    entry: int | None


class Accepted(NamedTuple):
    """The files the team's reviewer approved, from the --accept file of `apply`."""

    manifest: str
    paths: tuple[str, ...]


class BadAccept(Exception):
    """The --accept file is not valid. The message holds nothing of it."""


def family(name: str) -> Family | None:
    return next((item for item in FAMILIES if any(fnmatch.fnmatchcase(name, pattern) for pattern in item.patterns)),
                None)


def check(tests: list[dict[str, Any]], toplevel: str, base: str) -> Refusal | None:
    """The first violation of the rule by <tests>, each {"path", "criteria", "content"}, against the working tree at
    <toplevel> and the commit <base>, or None when the whole set passes. Raises sa_git.GitError when Git fails."""
    if len(tests) > MAX_FILES:
        return Refusal("too_many", None)

    seen: set[str] = set()
    nearby: dict[str, set[str]] = {}
    top = os.open(toplevel, os.O_RDONLY | os.O_DIRECTORY)

    try:
        for index, test in enumerate(tests, 1):
            reason = _reason(test["path"], test["content"], seen, (top, toplevel, base, nearby))

            if reason:
                return Refusal(reason, index)
    finally:
        os.close(top)

    return None


def _reason(path: str, content: str, seen: set[str], tree: tuple[int, str, str, dict[str, set[str]]]) -> str | None:
    components = path.split("/")

    if not valid_path(path):
        return "invalid_path"

    if any(component.startswith(".") for component in components):
        return "dot_component"

    if path.casefold() in seen:
        return "duplicate_path"

    seen.add(path.casefold())

    if not _valid_name(components):
        return "invalid_name"

    top, toplevel, base, nearby = tree

    if family(components[-1]).name not in _families_at(toplevel, base, "/".join(components[:-1]), nearby):
        return "no_family_nearby"

    return _target_reason(top, components) or content_reason(content)


def valid_path(path: str) -> bool:
    """Whether <path> is relative, of at most MAX_PATH characters, and each of its components is made only of
    letters, digits, `.`, `_` and `-`, and is not `..`. An absolute path, an empty component and a backslash fail."""
    return 0 < len(path) <= MAX_PATH and all(COMPONENT.fullmatch(part) and part != ".." for part in path.split("/"))


def _valid_name(components: list[str]) -> bool:
    name = components[-1]

    if family(name) is None or name.split(".", 1)[0].casefold() in FORBIDDEN_STEMS or ".config." in name.casefold():
        return False

    return not any(component.casefold() in FORBIDDEN_DIRECTORIES for component in components[:-1])


def _families_at(toplevel: str, base: str, directory: str, nearby: dict[str, set[str]]) -> set[str]:
    """The families of the regular files tracked in <directory> itself at <base>, read once per directory. A directory
    the base does not have has none."""
    if directory not in nearby:
        output = sa_git.run(toplevel, "ls-tree", "-z", f"{base}:{directory}")
        found = set()

        for entry in output.stdout.split(b"\0") if output.returncode == 0 else ():
            meta, _, name = entry.partition(b"\t")
            mode, kind = (meta.split(b" ") + [b"", b""])[:2]
            matched = family(os.fsdecode(name)) if kind == b"blob" and mode.decode() in REGULAR_MODES else None

            if matched:
                found.add(matched.name)

        nearby[directory] = found

    return nearby[directory]


def open_parent(top: int, directories: list[str]) -> int:
    """A new descriptor of the directory <directories> below the one open at <top>, each component opened without
    following a link. Raises OSError when one is missing, not a directory or a link."""
    current = os.dup(top)

    try:
        for name in directories:
            following = os.open(name, OPEN_DIRECTORY, dir_fd=current)
            os.close(current)
            current = following
    except OSError:
        os.close(current)
        raise

    return current


def _target_reason(top: int, components: list[str]) -> str | None:
    """parent_unsafe when the parent directory cannot be reached without a link, target_exists when it already holds
    the name, in any case."""
    try:
        parent = open_parent(top, components[:-1])
    except OSError:
        return "parent_unsafe"

    try:
        names = os.listdir(parent)
    except OSError:
        return "parent_unsafe"
    finally:
        os.close(parent)

    name = components[-1].casefold()

    return "target_exists" if any(other.casefold() == name for other in names) else None


def content_reason(content: str) -> str | None:
    """The first violation of the content of a test file, or None."""
    try:
        data = content.encode("utf-8")
    except UnicodeEncodeError:
        return "not_utf8"

    # As in Trojan Source: a control, bidirectional or invisible character can make a reviewer read other code.
    if INVISIBLE.search(content) or not all(character.isprintable() or character in "\t\n\r" for character in content):
        return "hidden_characters"

    if content.startswith("#!"):
        return "shebang"

    if len(data) > MAX_SIZE:
        return "too_large"

    if not content.strip():
        return "empty_content"

    if any(pattern.search(content) for pattern in (*CREDENTIALS, *LABELLED, LABELLED_SECRET)) or _opaque(content):
        return "credential_pattern"

    if any(not _reserved(domain) for domain in EMAIL.findall(content)):
        return "personal_data"

    return None


def _reserved(domain: str) -> bool:
    """Whether <domain> is example.com, .org or .net, ends in .test, .invalid or .example, or is below one of them."""
    domain = domain.lower()

    return domain.rsplit(".", 1)[-1] in RESERVED_SUFFIXES or any(
        domain == reserved or domain.endswith("." + reserved) for reserved in RESERVED_DOMAINS)


def _opaque(content: str) -> bool:
    """Whether <content> holds a run that looks like an encoded secret (HEX_RUN, OPAQUE_RUN)."""
    if any(re.search(r"[0-9]", run) and re.search(r"[A-Fa-f]", run) for run in HEX_RUN.findall(content)):
        return True

    return any(_random_looking(run) for run in OPAQUE_RUN.findall(content))


def _random_looking(run: str) -> bool:
    """Digits, upper and lower case, and, among the letters and digits, a change of class at two characters in five at
    least: random base64 changes at about two in three, a camelCase or snake_case identifier at about one in four or
    less. A path or a name whose segments are all words (/api/v1/Users/42/Orders) is not encoded."""
    segments = re.split(r"[/+_-]", run)

    if len(segments) > 2 and all(WORD.fullmatch(segment) for segment in segments if segment):
        return False

    classes = ["d" if character.isdigit() else "u" if character.isupper() else "l" for character in run
               if character.isalnum()]
    changes = sum(1 for before, after in zip(classes, classes[1:]) if before != after)

    return {"d", "u", "l"} <= set(classes) and changes * 5 >= len(classes) * 2


def staged(state: str, reason: str | None = None, entry: int | None = None) -> dict[str, Any]:
    """The `staged` of a result without a staging directory: off, none or refused."""
    return {"state": state, "reason": reason, "entry": entry, "directory": None, "manifest": None, "files": []}


def stage(tests: list[dict[str, Any]], base_directory: str, base: str, repository: str) -> dict[str, Any]:
    """Writes <tests>, which passed the rule, into a new private directory of <base_directory>: `files/<path>` (mode
    0600, its directories 0700) and `manifest.json`, which names the commit <base>, the <repository> and each file
    with its criteria, size and SHA-256. Returns the `staged` of the result, which holds no content: refused with
    STAGE_FAILED, and nothing left, when the directory cannot be written."""
    directory = None

    try:
        directory = tempfile.mkdtemp(prefix=STAGED_PREFIX, dir=base_directory)
        os.mkdir(os.path.join(directory, FILES), 0o700)
        listed = [_stage_file(os.path.join(directory, FILES), test) for test in tests]
        manifest = json.dumps({"v": 1, "base": base, "repository": repository, "files": listed},
                              ensure_ascii=True).encode("ascii")
        _create(os.path.join(directory, MANIFEST), manifest)
    except OSError:
        _remove_staging(directory)

        return staged("refused", STAGE_FAILED)
    except BaseException:
        _remove_staging(directory)
        raise

    return {"state": "staged", "reason": None, "entry": None, "directory": directory,
            "manifest": f"sha256:{hashlib.sha256(manifest).hexdigest()}", "files": listed}


def _remove_staging(directory: str | None) -> None:
    if directory is not None:
        shutil.rmtree(directory, ignore_errors=True)


def _stage_file(files: str, test: dict[str, Any]) -> dict[str, Any]:
    data = test["content"].encode("utf-8")
    *directories, name = test["path"].split("/")
    directory = files

    # Each directory with mode 0700: os.makedirs gives the mode to the last one only.
    for part in directories:
        directory = os.path.join(directory, part)

        if not os.path.isdir(directory):
            os.mkdir(directory, 0o700)

    _create(os.path.join(directory, name), data)

    return {"path": test["path"], "criteria": list(test["criteria"]), "size": len(data),
            "sha256": hashlib.sha256(data).hexdigest()}


def _create(path: str, data: bytes) -> None:
    handle = os.open(path, CREATE, 0o600)

    with os.fdopen(handle, "wb") as stream:
        stream.write(data)


def accepted(data: bytes) -> Accepted:
    """The --accept file: {"manifest": "sha256:<digest>", "paths": [...]}, with 1 to MAX_FILES distinct paths. Raises
    BadAccept."""
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        raise BadAccept() from None

    if not isinstance(value, dict) or value.keys() != {"manifest", "paths"} or not isinstance(value["manifest"], str) \
            or not DIGEST.fullmatch(value["manifest"]) or not isinstance(value["paths"], list):
        raise BadAccept()

    paths = value["paths"]

    if not 1 <= len(paths) <= MAX_FILES or not all(isinstance(path, str) for path in paths) or len(set(paths)) != len(paths):
        raise BadAccept()

    return Accepted(value["manifest"], tuple(paths))


def _unique(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError("duplicate key")

    return dict(pairs)


def open_staged(path: str, base_directory: str) -> int | None:
    """A descriptor of the staging directory <path>, or None unless it is a real directory directly in
    <base_directory>, named by STAGED_PREFIX, of this user, of mode 0700, and the same directory once open."""
    path = os.path.abspath(path)

    if os.path.dirname(path) != base_directory or not os.path.basename(path).startswith(STAGED_PREFIX):
        return None

    try:
        status = os.lstat(path)
        handle = os.open(path, OPEN_DIRECTORY)
    except OSError:
        return None

    opened = os.fstat(handle)

    if not stat.S_ISDIR(status.st_mode) or status.st_uid != os.geteuid() or stat.S_IMODE(status.st_mode) != 0o700 \
            or (opened.st_dev, opened.st_ino) != (status.st_dev, status.st_ino):
        os.close(handle)

        return None

    return handle


def discard(path: str, base_directory: str) -> None:
    """Removes the staging directory <path> when open_staged() accepts it; anything else is left as it is."""
    handle = open_staged(path, base_directory)

    if handle is not None:
        os.close(handle)
        shutil.rmtree(os.path.abspath(path), ignore_errors=True)


def apply(path: str, base_directory: str, toplevel: str, chosen: Accepted) -> tuple[str | None, list[str]]:
    """(reason, written): writes into <toplevel> the files of the staging directory <path> that <chosen> names, after
    checking that the manifest and those files are the ones staged, and the rule again against the current tree and
    the manifest's base, all from the bytes read once. Each file is new; no directory is created. One failure writes
    nothing, and a failure midway removes the files this call created. Raises sa_git.GitError when Git fails."""
    handle = open_staged(path, base_directory)

    if handle is None:
        return "staged_changed", []

    try:
        files = _staged_files(handle, toplevel, chosen)
    finally:
        os.close(handle)

    if isinstance(files, str):
        return files, []

    base, tests, blobs = files
    refusal = check(tests, toplevel, base)

    if refusal:
        return refusal.reason, []

    return _write(toplevel, tests, blobs)


def _staged_files(handle: int, toplevel: str, chosen: Accepted) -> str | tuple[str, list[dict[str, Any]], list[bytes]]:
    """(base, tests, contents) of the chosen files, in the order of the manifest, or the reason they cannot be used."""
    data = _read(handle, [MANIFEST], MAX_MANIFEST)

    if data is None or f"sha256:{hashlib.sha256(data).hexdigest()}" != chosen.manifest:
        return "staged_changed"

    manifest = _manifest(data, toplevel)

    if manifest is None or not set(chosen.paths) <= {item["path"] for item in manifest["files"]}:
        return "staged_changed"

    tests, blobs = [], []

    for item in manifest["files"]:
        if item["path"] not in chosen.paths:
            continue

        content = _read(handle, [FILES, *item["path"].split("/")], MAX_SIZE)

        if content is None or len(content) != item["size"] or hashlib.sha256(content).hexdigest() != item["sha256"]:
            return "staged_changed"

        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            return "not_utf8"

        tests.append({"path": item["path"], "criteria": item["criteria"], "content": text})
        blobs.append(content)

    return manifest["base"], tests, blobs


def _manifest(data: bytes, toplevel: str) -> dict[str, Any] | None:
    """The manifest in <data>, when it has the shape stage() writes, for <toplevel>, with paths that the rule could
    accept; None otherwise."""
    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=_unique)
    except (ValueError, RecursionError):
        return None

    if not isinstance(value, dict) or value.keys() != {"v", "base", "repository", "files"} or value["v"] != 1 \
            or not isinstance(value["base"], str) or not COMMIT.fullmatch(value["base"]) \
            or value["repository"] != toplevel or not isinstance(value["files"], list) \
            or not 1 <= len(value["files"]) <= MAX_FILES:
        return None

    for item in value["files"]:
        if not isinstance(item, dict) or item.keys() != {"path", "criteria", "size", "sha256"} \
                or not isinstance(item["path"], str) or not valid_path(item["path"]) \
                or any(part.startswith(".") for part in item["path"].split("/")) \
                or not isinstance(item["criteria"], list) or type(item["size"]) is not int \
                or not isinstance(item["sha256"], str):
            return None

    return value


def _read(top: int, components: list[str], limit: int) -> bytes | None:
    """The regular file <components> below the directory open at <top>, read once without following a link, or None
    when it is not one or is larger than <limit>."""
    try:
        parent = open_parent(top, components[:-1])
    except OSError:
        return None

    try:
        handle = os.open(components[-1], OPEN_FILE, dir_fd=parent)
    except OSError:
        return None
    finally:
        os.close(parent)

    with os.fdopen(handle, "rb") as stream:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return None

        try:
            data = stream.read(limit + 1)
        except OSError:
            return None

    return data if len(data) <= limit else None


def _write(toplevel: str, tests: list[dict[str, Any]], blobs: list[bytes]) -> tuple[str | None, list[str]]:
    """Creates each file of <tests> with its bytes, all or nothing."""
    top = os.open(toplevel, os.O_RDONLY | os.O_DIRECTORY)
    created: list[tuple[int, str, tuple[int, int]]] = []
    parents: list[int] = []

    try:
        for test, data in zip(tests, blobs):
            reason = _write_one(top, test["path"].split("/"), data, parents, created)

            if reason:
                _remove_created(created)

                return reason, []
    except BaseException:
        # Also when the command is interrupted between two files: nothing of this call stays.
        _remove_created(created)
        raise
    finally:
        for parent in parents:
            os.close(parent)

        os.close(top)

    return None, [test["path"] for test in tests]


def _write_one(top: int, components: list[str], data: bytes, parents: list[int],
               created: list[tuple[int, str, tuple[int, int]]]) -> str | None:
    try:
        parent = open_parent(top, components[:-1])
    except OSError:
        return "parent_unsafe"

    parents.append(parent)

    try:
        handle = os.open(components[-1], CREATE, 0o644, dir_fd=parent)
    except FileExistsError:
        return "target_exists"
    except OSError as error:
        return "parent_unsafe" if error.errno in (errno.ELOOP, errno.ENOTDIR, errno.ENOENT) else "write_failed"

    try:
        status = os.fstat(handle)
    except BaseException as error:
        os.close(handle)

        with contextlib.suppress(OSError):
            os.unlink(components[-1], dir_fd=parent)

        if isinstance(error, OSError):
            return "write_failed"

        raise

    created.append((parent, components[-1], (status.st_dev, status.st_ino)))

    try:
        view = memoryview(data)

        while view:
            view = view[os.write(handle, view):]
    except OSError:
        return "write_failed"
    finally:
        os.close(handle)

    return None


def _remove_created(created: list[tuple[int, str, tuple[int, int]]]) -> None:
    """Removes the files this call created, each only while its name still holds the same file."""
    for parent, name, identity in created:
        with contextlib.suppress(OSError):
            status = os.lstat(name, dir_fd=parent)

            if (status.st_dev, status.st_ino) == identity:
                os.unlink(name, dir_fd=parent)
