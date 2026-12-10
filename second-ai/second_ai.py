"""Command line of the second validation (decision records 0008, 0009 and 0010). Its `check` is the check of the toolkit
settings, loaded from the settings/ directory of the same checkout. `plan`, `run` and `apply` are the engine (sa_*.py next
to it); only `run` starts the second AI, or another AI for a role of a phase, only `apply` writes in the project, and
none of them uses the network itself."""

import sys

# Before any other import, __future__ included: without -I and -S, the project's environment can choose what is
# imported. It protects against an accident only, because the interpreter's startup code has already run.
if not (sys.flags.isolated and sys.flags.no_site):
    print("error: run this command as python3 -I -S -B", file=sys.stderr)
    sys.exit(2)

import errno  # noqa: E402
import grp  # noqa: E402
import importlib  # noqa: E402
import os  # noqa: E402
import pwd  # noqa: E402
import stat  # noqa: E402
from collections.abc import Callable  # noqa: E402
from importlib.machinery import ModuleSpec, SourceFileLoader  # noqa: E402
from importlib.util import spec_from_file_location  # noqa: E402

# Resolved, because it is installed as a link: the engine and the settings code are the ones of the same checkout.
RUNTIME = os.path.dirname(os.path.realpath(__file__))
CHECKOUT = os.path.dirname(RUNTIME)
SETTINGS = os.path.join(CHECKOUT, "settings")
# The modules of the settings before their command, whose own finder would otherwise load them.
SETTINGS_MODULES = ("ts_schema", "ts_read", "ts_parse", "toolkit_settings")
ENGINE_MODULES = ("sa_adapters", "sa_answer", "sa_change", "sa_gate", "sa_git", "sa_guard", "sa_phases", "sa_process",
                  "sa_project", "sa_prompt", "sa_roles", "sa_run", "sa_tests")
MODULES = SETTINGS_MODULES + ENGINE_MODULES
# Exit statuses, the same as the settings command's, which plan, run and apply import only after checking the installation.
VALID, USAGE_ERROR = 0, 2
# Fixed messages of the two refusals of plan, run and apply, without any value.
INTERPRETER = ("run this command with the system's python3, outside a virtual environment and outside the "
               "repository and the working trees around it")
INSTALLATION = ("the files of the toolkit's second-ai and settings directories must belong to you, and only you may "
                "write in them (your own private group may)")
# The role definitions of a role run (decision records 0010 and 0011): core/agents, core/rules, core/reviewers (the
# review part of a generated reviewer) and the SKILL.md of core/skills/<name> of the same checkout, read only by a role
# run and by the `plan` of a phase run by another AI.
CORE = os.path.join(CHECKOUT, "core")
SKILLS, SKILL_FILE = "skills", "SKILL.md"
DEFINITION_DIRECTORIES = ("agents", "rules", "reviewers", SKILLS)
# A skill with this directory needs files a role run does not send, so it cannot be sent (decision record 0011).
SKILL_REFERENCES = "references"
OPEN_DIRECTORY = os.O_RDONLY | os.O_DIRECTORY | os.O_NOFOLLOW
# The extended attribute of a POSIX access control list, which can let other users write despite the group bits.
ACL = "system.posix_acl_access"


class _Refused(Exception):
    """The interpreter or the installation cannot be trusted with a second validation. A fixed message."""


class _SourceFinder:
    """Finds the modules of the engine and of the settings in their source files only. Their directories are never in
    sys.path, where an ignored package or extension module would win over the source, or take the place of a standard
    module. No cache is ever read: the code is compiled from the source."""

    # Set once plan or run checked the installation: from then on, a source is read only through a descriptor
    # opened without following a link, whose file passes the same check.
    verify = False

    @staticmethod
    def find_spec(name: str, path: object = None, target: object = None) -> "ModuleSpec | None":
        if name not in MODULES:
            return None

        source = os.path.join(SETTINGS if name in SETTINGS_MODULES else RUNTIME, f"{name}.py")

        return spec_from_file_location(name, source, loader=_SourceLoader(name, source))


class _SourceLoader(SourceFileLoader):
    def get_code(self, fullname: str) -> object:
        return compile(read_source(self.path), self.path, "exec", dont_inherit=True)


def read_source(path: str) -> bytes:
    """The source file at <path>; once the installation was checked, only a regular file, not a link, that passes the
    same check on the descriptor it is read from, so that a file replaced after the check is not run."""
    if not _SourceFinder.verify:
        with open(path, "rb") as stream:
            return stream.read()

    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise _Refused(INSTALLATION) from None

    with os.fdopen(handle, "rb") as stream:
        status = os.fstat(handle)

        if not stat.S_ISREG(status.st_mode) or not _trusted(status, handle):
            raise _Refused(INSTALLATION)

        return stream.read()


def read_definition(directory: str, name: str) -> bytes:
    """core/agents/<name>.md, core/rules/<name>.md, core/reviewers/<name>.md or core/skills/<name>/SKILL.md of the
    checkout, for a role definition. Each directory from core/ down and the file are opened without following a link,
    and the file must be a regular file; once the installation was checked, each passes the same check as the engine's
    files. A skill with an entry named references, of any type, is refused. Raises OSError, which makes the definition
    unusable."""
    if directory not in DEFINITION_DIRECTORIES or not (name.isascii() and name.replace("-", "").isalpha() and name.islower()):
        raise OSError("not a role definition")

    skill = directory == SKILLS
    descriptors = [_definition_directory(CORE)]

    try:
        for part in (directory, name) if skill else (directory,):
            descriptors.append(_definition_directory(part, descriptors[-1]))

        if skill and _exists(SKILL_REFERENCES, descriptors[-1]):
            raise PermissionError("a skill with references")

        handle = os.open(SKILL_FILE if skill else f"{name}.md", os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK,
                         dir_fd=descriptors[-1])
    finally:
        for descriptor in descriptors:
            os.close(descriptor)

    with os.fdopen(handle, "rb") as stream:
        status = os.fstat(handle)

        if not stat.S_ISREG(status.st_mode) or (_SourceFinder.verify and not _trusted(status, handle)):
            raise PermissionError("untrusted file")

        import sa_roles

        # One byte past the largest definition, so that a larger file is told apart.
        return stream.read(sa_roles.MAX_DEFINITION + 1)


def _definition_directory(name: str, parent: "int | None" = None) -> int:
    """A descriptor of the directory <name> (in the directory of <parent>), opened without following a link; once the
    installation was checked, it passes the same check as the engine's files. Raises OSError."""
    descriptor = os.open(name, OPEN_DIRECTORY, dir_fd=parent)

    if _SourceFinder.verify and not _trusted(os.fstat(descriptor), descriptor):
        os.close(descriptor)

        raise PermissionError("untrusted directory")

    return descriptor


def _exists(name: str, parent: int) -> bool:
    """Whether the directory of <parent> holds an entry <name>, of any type. Raises OSError when that cannot be told."""
    try:
        os.stat(name, dir_fd=parent, follow_symlinks=False)
    except FileNotFoundError:
        return False

    return True


sys.meta_path.insert(0, _SourceFinder)

import json  # noqa: E402
import signal  # noqa: E402

# Not 0, 1 or 2, so that it never reads as a result, a problem of the file or of the arguments.
INTERNAL_ERROR = 70
# Each ends the command through an exception, so that the second AI's process group is stopped and its scratch
# directory removed; the exit status is then 128 plus the signal's number, as a shell gives it.
STOP_SIGNALS = (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)
MAX_BRIEF = 64 * 1024
MAX_ACCEPT = 64 * 1024
ENGINE_COMMANDS = ("plan", "run", "apply")
USAGE = """\
Usage: second_ai.py check
       second_ai.py plan --conductor <ai> --repo <directory> [--story-points <n>]
       second_ai.py run --kind review --conductor <ai> --repo <directory> --base <commit> --brief <file>
                        [--previous <findings>]
       second_ai.py run --kind architecture --conductor <ai> --repo <directory> --brief <file>
                        --proposal <file> [--previous <findings>]
       second_ai.py run --kind testing --conductor <ai> --repo <directory> --base <commit> --brief <file>
                        --criteria <file>
       second_ai.py run --kind role --role <reviewer role> --conductor <ai> --repo <directory> --base <commit>
                        --brief <file> [--skill <review skill>] [--previous <findings>] [--story-points <n>]
       second_ai.py run --kind role --role architect --conductor <ai> --repo <directory> --brief <file>
                        [--proposal <file>] [--story-points <n>]
       second_ai.py run --kind role --role architect-reviewer --conductor <ai> --repo <directory>
                        --brief <file> --proposal <file> [--previous <findings>] [--story-points <n>]
       second_ai.py apply --conductor <ai> --repo <directory> --staged <directory> --accept <file>

  check       validate ~/.config/ifdev-agent-team/config.md and print the settings in effect
  plan        print, as JSON, the phases, the second validation and the consent of the project; starts no AI
              (--story-points: the task's accepted estimate, 1, 2, 3, 5, 8 or 13, for the effort auto)
  run         run the second validation and print one JSON result, "done" or "not_run" with its reason; with
              --kind role, run one role of a Review or Architecture phase that another AI runs, the same way
  apply       write the staged tests of a verification that the team's reviewer approved; print one JSON result
  -h, --help  show this help

<ai> is the AI that conducts the session (claude, codex, cursor or antigravity). The --brief <file> holds the
objective and the acceptance criteria (for architecture, also the decision to make and the scope; for testing, only
the objective; for a role, the role's hand-off), in UTF-8, at most 64 KiB; the --proposal <file> holds the
architecture proposal (for a role, the architect's proposal, at most 1 MiB), in UTF-8, at most 256 KiB; the --criteria <file>
holds the acceptance criteria of testing, a JSON list of 1 to 50 objects with exactly an "id" and a "text", at most
256 KiB. <findings> is a JSON file, at most 2 MiB (3 MiB for architecture, 4 MiB for a role), with the findings of the
second AI's earlier answer of the same kind, each with an "id" S1, S2..., or for a role the role's findings of the
earlier cycle, each with its "id" F1, F2..., a "resolution" (applied, deferred, rejected or open) and, only with
rejected, a "reason": the answer then confirms each one. A <reviewer role> is dev-reviewer or ux-reviewer, and any
other --role than these, architect and architect-reviewer is a usage error, whose message names the replacing run
for a retired reviewer role; --skill, only for dev-reviewer, is the <review skill> of the run: change-review (the
default), secure-code-review, privacy-review, db-review, api-review or performance-review; --story-points gives the
effort auto of the phase line, as for plan.
The --staged <directory> is the one a testing result printed, and the --accept <file> is a JSON object, at most
64 KiB, {"manifest": "sha256:...", "paths": [...]}, with the manifest it printed and 1 to 10 of its paths.
Run it with the system's python3 -I -S -B, outside a virtual environment. Exit status: 0 for a check without
problems, any plan, any run result (also "not_run") and any apply result (also "refused"), 1 problems of the file
(check), 2 usage or output error, or a refused interpreter or installation (plan, run and apply), 70 unexpected
internal error (nothing else is printed), 130, 143 or 129 interrupted by SIGINT, SIGTERM or SIGHUP.
"""
PLAN_OPTIONS = ("--conductor", "--repo")
STORY_POINTS = "--story-points"
APPLY_OPTIONS = ("--conductor", "--repo", "--staged", "--accept")
# The options each kind of run requires; the options of the other kinds are refused (OWNERS).
RUN_OPTIONS = {
    "review": ("--kind", "--conductor", "--repo", "--base", "--brief"),
    "architecture": ("--kind", "--conductor", "--repo", "--brief", "--proposal"),
    "testing": ("--kind", "--conductor", "--repo", "--base", "--brief", "--criteria"),
}
# The kinds each option that not every kind requires belongs to.
OWNERS = {"--base": ("review", "testing"), "--proposal": ("architecture",), "--criteria": ("testing",),
          "--previous": ("review", "architecture")}
ROLE_KIND = "role"
ROLE_COMMON = ("--kind", "--role", "--conductor", "--repo", "--brief")
# The review skill of a `dev-reviewer` run, its only option beyond its family's (sa_roles.review_skills).
SKILL = "--skill"
# The options of a role run, required and optional, by the family of its role (sa_roles.FAMILIES).
ROLE_OPTIONS = {
    "review": (("--base",), ("--previous", STORY_POINTS)),
    "architect": ((), ("--proposal", STORY_POINTS)),
    "architect-reviewer": (("--proposal",), ("--previous", STORY_POINTS)),
}
_PRIVATE: "dict[int, bool]" = {}


class _Usage(Exception):
    """The arguments cannot be used. The message never repeats them: they may hold a value."""


def _options(arguments: "list[str]", names: "tuple[str, ...]", optional: "tuple[str, ...]" = ()) -> "dict[str, str]":
    from ts_schema import KNOWN_AIS

    pairs = dict(zip(arguments[::2], arguments[1::2]))

    if len(arguments) % 2 or len(arguments) != 2 * len(pairs) or not set(names) <= set(pairs) <= {*names, *optional}:
        raise _Usage("missing or unknown arguments")

    conductor = {name.lower(): name for name in KNOWN_AIS}.get(pairs["--conductor"].lower())

    if conductor is None:
        raise _Usage("unknown conducting AI")

    if not os.path.isdir(pairs["--repo"]):
        raise _Usage("the repository is not a directory")

    return {**pairs, "--conductor": conductor, "--repo": os.path.realpath(pairs["--repo"])}


def _story_points(text: "str | None") -> "int | None":
    """The story points of `plan`, exactly as one value of the scale is written."""
    if text is None:
        return None

    import sa_phases

    points = {str(value): value for value in sa_phases.STORY_POINTS}.get(text)

    if points is None:
        raise _Usage("the story points must be 1, 2, 3, 5, 8 or 13")

    return points


def _read(path: str, name: str, limit: int) -> bytes:
    try:
        with open(path, "rb") as stream:
            data = stream.read(limit + 1)
    except OSError:
        raise _Usage(f"the {name} cannot be read") from None

    if len(data) > limit:
        raise _Usage(f"the {name} is too large")

    return data


def _text(path: str, name: str, limit: int) -> str:
    data = _read(path, name, limit)

    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        raise _Usage(f"the {name} is not UTF-8 text") from None


def _proposal(path: "str | None", role_run: bool = False) -> "str | None":
    """The proposal, at most 256 KiB, or for a role run 1 MiB: the architect's escaped result, given unchanged."""
    if path is None:
        return None

    import sa_answer

    proposal = _text(path, "proposal", sa_answer.MAX_ESCAPED_PROPOSAL if role_run else sa_answer.MAX_PROPOSAL)

    if not proposal.strip():
        raise _Usage("the proposal is empty")

    return proposal


def _previous(path: "str | None", kind: str, role_run: bool = False) -> "list | None":
    """The previous findings for an answer of <kind> (a schema of sa_answer), of a role run or a second validation."""
    if path is None:
        return None

    import sa_answer

    try:
        return sa_answer.previous(_read(path, "previous findings file", sa_answer.max_previous(kind, role_run)), kind,
                                  role_run)
    except sa_answer.BadPrevious:
        raise _Usage("the previous findings are not valid") from None


def _criteria(path: "str | None") -> "list | None":
    if path is None:
        return None

    import sa_answer

    try:
        return sa_answer.criteria(_read(path, "criteria file", sa_answer.MAX_CRITERIA_FILE))
    except sa_answer.BadCriteria:
        raise _Usage("the criteria are not valid") from None


def _accepted(path: str) -> object:
    import sa_tests

    try:
        return sa_tests.accepted(_read(path, "accept file", MAX_ACCEPT))
    except sa_tests.BadAccept:
        raise _Usage("the accept file is not valid") from None


def _run_options(arguments: "list[str]") -> "dict[str, str]":
    """The options of `run`, checked for its kind."""
    pairs = dict(zip(arguments[::2], arguments[1::2]))
    kind = pairs.get("--kind")

    if kind is None:
        raise _Usage("missing or unknown arguments")

    if kind == ROLE_KIND:
        return _role_options(arguments, pairs)

    if kind not in RUN_OPTIONS:
        raise _Usage("only --kind review, architecture, testing or role is supported")

    for other, owners in OWNERS.items():
        if other in pairs and kind not in owners:
            raise _Usage(f"{other} is only for --kind {' or '.join(owners)}")

    optional = tuple(name for name, owners in OWNERS.items() if kind in owners and name not in RUN_OPTIONS[kind])

    return _options(arguments, RUN_OPTIONS[kind], optional)


def _role_options(arguments: "list[str]", pairs: "dict[str, str]") -> "dict[str, str]":
    """The options of a role run, checked for the family of its role, which must be one of a phase that another AI
    may run."""
    import sa_roles

    role = pairs.get("--role", "")
    family = sa_roles.family(role)

    if family is None:
        # A fixed message from the table, so the value given is never repeated.
        raise _Usage(sa_roles.RETIRED_ROLE_ERRORS.get(
            role, "--role must be a role of a Review or Architecture phase that another AI may run"))

    required, optional = ROLE_OPTIONS[family]
    skills = tuple(skill for skill in sa_roles.review_skills(role) if skill is not None)
    optional = (*optional, SKILL) if skills else optional

    for name in ("--base", "--proposal", "--previous", "--criteria", SKILL):
        if name in pairs and name not in (*required, *optional):
            raise _Usage(f"{name} is not an option of this role")

    if SKILL in pairs and pairs[SKILL] not in skills:
        raise _Usage(f"--skill must be {', '.join(skills[:-1])} or {skills[-1]}")

    return _options(arguments, (*ROLE_COMMON, *required), optional)


def _check_installation(adapter_directory: str) -> None:
    """F3, before any module of the checkout is imported: the checkout, the directories of the engine and of the
    settings, and every source file they may load, adapters included, are not links, belong to the user, and only
    the user can write in them, or also the user's own private group (a umask of 002 with one group per user, common
    on Linux). Then every module is loaded at once, each from a file checked again when it is opened."""
    adapters = sorted(os.path.join(adapter_directory, name) for name in os.listdir(adapter_directory)
                      if name.startswith("sa_adapter_") and name.endswith(".py"))
    sources = [os.path.join(SETTINGS if name in SETTINGS_MODULES else RUNTIME, f"{name}.py") for name in MODULES]

    for path in (CHECKOUT, RUNTIME, SETTINGS, adapter_directory, os.path.join(RUNTIME, "second_ai.py"), *sources,
                 *adapters):
        status = os.lstat(path)

        if stat.S_ISLNK(status.st_mode) or not _trusted(status, path):
            raise _Refused(INSTALLATION)

    _SourceFinder.verify = True

    for name in MODULES:
        importlib.import_module(name)


def _trusted(status: os.stat_result, target: "str | int") -> bool:
    """Whether the file of <status>, at the path or descriptor <target>, belongs to the user and no one else can write
    in it: its group only when it is the user's private group and no access control list grants more."""
    if status.st_uid != os.geteuid() or status.st_mode & stat.S_IWOTH:
        return False

    if not status.st_mode & stat.S_IWGRP:
        return True

    if status.st_gid not in _PRIVATE:
        _PRIVATE[status.st_gid] = _private_group(status.st_gid)

    return _PRIVATE[status.st_gid] and not _has_acl(target)


def _private_group(gid: int) -> bool:
    """Whether <gid> is the effective group and no other user is in it, as a supplementary member or by their
    primary group, from the system's group and user databases. When that cannot be read, it is not."""
    if gid != os.getegid():
        return False

    try:
        user = pwd.getpwuid(os.geteuid()).pw_name
        members = grp.getgrgid(gid).gr_mem
        others = [entry.pw_name for entry in pwd.getpwall() if entry.pw_gid == gid and entry.pw_name != user]
    except (KeyError, OSError):
        return False

    return not others and all(member == user for member in members)


def _has_acl(target: "str | int") -> bool:
    """Whether <target> has a POSIX access control list. A file system without them (or a system without extended
    attributes) has none; any other error counts as one."""
    if not hasattr(os, "getxattr"):
        return False

    try:
        if isinstance(target, int):
            os.getxattr(target, ACL)
        else:
            os.getxattr(target, ACL, follow_symlinks=False)
    except OSError as error:
        return error.errno not in (errno.ENODATA, errno.ENOTSUP, errno.EOPNOTSUPP)

    return True


def _print(value: object) -> None:
    # ASCII only: a path with other characters is printed escaped.
    print(json.dumps(value, ensure_ascii=True))


def _help(arguments: "list[str]") -> bool:
    return arguments in (["-h"], ["--help"]) or (len(arguments) == 2 and arguments[1] in ("-h", "--help"))


def main(arguments: "list[str]", home: "str | None" = None, *, adapter_directory: "str | None" = None,
         timeout_seconds: "float | None" = None, writable_refused: "tuple[str, ...] | None" = None,
         platform: "str | None" = None) -> int:
    """<home>, <adapter_directory>, <timeout_seconds>, <writable_refused> and <platform> are for tests only (see
    sa_run.Options): nothing in argv or the environment can set them."""
    if _help(arguments):
        print(USAGE, end="")

        return VALID

    if arguments == ["check"]:
        import toolkit_settings

        return toolkit_settings.main(["check"], home)

    command, rest = (arguments[0], arguments[1:]) if arguments else ("", [])

    if command not in ENGINE_COMMANDS:
        print(f"error: missing or unknown arguments\n{USAGE}", end="", file=sys.stderr)

        return USAGE_ERROR

    try:
        return _engine(command, rest, home, adapter_directory or RUNTIME, (timeout_seconds, writable_refused, platform))
    except _Refused as error:
        print(f"error: {error}", file=sys.stderr)

        return USAGE_ERROR


def _engine(command: str, rest: "list[str]", home: "str | None", adapter_directory: str, overrides: tuple) -> int:
    """plan, run or apply. The installation is checked before the engine is loaded, unless the process already did."""
    if not _SourceFinder.verify:
        _check(adapter_directory)

    import sa_gate
    import sa_roles
    import sa_run

    timeout_seconds, writable_refused, platform = overrides
    options = sa_run.Options(home, adapter_directory, timeout_seconds, read_source, writable_refused, platform,
                             read_definition)

    try:
        if command == "plan":
            values = _options(rest, PLAN_OPTIONS, (STORY_POINTS,))
            story_points = _story_points(values.get(STORY_POINTS))

            try:
                _print(sa_run.plan(values["--conductor"], values["--repo"], options, story_points))
            except sa_run.ForeignInterpreter:
                raise _Refused(INTERPRETER) from None
        elif command == "apply":
            values = _options(rest, APPLY_OPTIONS)

            # Before any Git command of apply.
            if sa_gate.foreign_interpreter(values["--repo"]):
                raise _Refused(INTERPRETER)

            request = sa_run.ApplyRequest(values["--conductor"], values["--repo"], values["--staged"],
                                          _accepted(values["--accept"]))
            _print(sa_run.apply(request, options))
        else:
            values = _run_options(rest)
            kind = values["--kind"]
            role = values.get("--role")
            story_points = _story_points(values.get(STORY_POINTS))

            # Before any Git command or process of run.
            if sa_gate.foreign_interpreter(values["--repo"]):
                raise _Refused(INTERPRETER)

            schema = sa_run.ROLE_SCHEMAS[sa_roles.family(role)] if role else kind
            request = sa_run.Request(kind, values["--conductor"], values["--repo"], _text(values["--brief"], "brief", MAX_BRIEF),
                                     base=values.get("--base"), proposal=_proposal(values.get("--proposal"), role is not None),
                                     previous=_previous(values.get("--previous"), schema, role is not None),
                                     criteria=_criteria(values.get("--criteria")), role=role, story_points=story_points,
                                     skill=values.get(SKILL))
            _print(sa_run.run(request, options))
    except (_Usage, sa_run.UsageProblem) as error:
        print(f"error: {error}\n{USAGE}", end="", file=sys.stderr)

        return USAGE_ERROR

    return VALID


def _check(adapter_directory: str) -> None:
    """The installation check, where a file that cannot be checked refuses too."""
    try:
        _check_installation(adapter_directory)
    except OSError:
        raise _Refused(INSTALLATION) from None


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


def process(command: "Callable[[list[str]], int] | None" = None) -> int:
    """The whole process: plan, run and apply check the installation before the first module of the checkout is imported,
    the settings command that writes the output included. <command> is for tests only."""
    arguments = sys.argv[1:]

    if arguments[:1] and arguments[0] in ENGINE_COMMANDS and not _help(arguments):
        try:
            _check(RUNTIME)
        except _Refused as error:
            print(f"error: {error}", file=sys.stderr)

            return USAGE_ERROR

    import toolkit_settings

    return toolkit_settings.run(command or guarded)


if __name__ == "__main__":
    sys.exit(process())
