"""The adapter of Codex (issues #110 and #111, decision record 0008), for the contract of sa_adapters.py. It mirrors
what the isolation checks of 2026-12-04 and 2026-12-05 verified with codex-cli 0.167.2: `codex exec` with the
read-only sandbox, or for Testing on Linux the workspace-write sandbox bounded to its working directory, without the
user's configuration, the prompt by standard input, JSON events on standard output and the final answer in a file;
`codex login status` as the check that starts no model. Codex runs with its own dedicated home, which the owner
created and logged in to; it is never created here."""

from __future__ import annotations

import json
import os
import re
import stat

from sa_adapters import READ_ONLY, SCRATCH_WRITE, Answer, Command, Completed, Job, Probe

# No verified way to keep the commands of Codex from reading the other files of the user (check H5).
READ_SCOPE = "user_files"
VERIFIED = "verified on 2026-12-04, codex-cli 0.167.2"
PROVIDER = "OpenAI"
LOCAL_DATA = ("Codex keeps its own files in its dedicated home on this computer (its login, a login log, caches and "
              "state databases); with --ephemeral the checks found no content of a review kept there, but the toolkit "
              "deletes nothing in it.")
# The read-only sandbox everywhere; the writing one only where checks H9 and H10 verified that it writes nowhere but
# its working directory (2026-12-05, codex-cli 0.167.2, Linux). A new verified platform is added here.
SANDBOXES = {READ_ONLY: None, SCRATCH_WRITE: ("linux",)}
# Two and three runs at the same time with the same dedicated home all ended well, and so did a run after them (owner's
# check of 2026-12-07, codex-cli 0.167.2, Linux, read-only sandbox): the roles of a phase may run in parallel. Revisit
# with each new version of the CLI.
PARALLEL_RUNS = True
# Without them, workspace-write also lets the commands write in /tmp and in $TMPDIR (check H9).
WORKSPACE_WRITE = ("-s", "workspace-write", "-c", "sandbox_workspace_write.exclude_slash_tmp=true", "-c",
                   "sandbox_workspace_write.exclude_tmpdir_env_var=true")
# The answer comes from its file: the JSON events, which may be long, are needed only for a failure, at their end.
STDOUT_TAIL = 256 * 1024
# Below the user's home directory; a fixed path, without any setting.
TOOL_HOME = (".local", "state", "ifdev-agent-team", "codex-home")
# What the owner could put in the home to change what Codex loads: instructions, configuration (`.env` included,
# whose variables reach the commands Codex runs), hooks, rules and agents. Codex itself creates other directories
# there (skills, plugins, cache, log, tmp and others) and one hidden file.
FORBIDDEN_NAMES = ("agents.md", "agents.override.md", "config.toml", "rules", "agents", ".env")
FORBIDDEN_PREFIX = "hooks"
CODEX_DOT_FILES = (".sandbox_migration",)
# Codex loads every skill below skills/ into its prompt, and plugins from plugins/: only what it creates there.
OWN_ENTRIES = {"skills": (".system",), "plugins": (".remote-plugin-install-staging", "cache")}
# In the job's output directory, outside the working directory: only Codex's own process writes it, never the commands
# it runs (check H10).
ANSWER_FILE = "codex-answer.txt"
# The largest answer of any kind (sa_answer checks the bound of each), and one byte to tell when it is past it.
MAX_ANSWER = 3 * 1024 * 1024 + 1
LOGGED_IN = b"Logged in"
# The message of `turn.failed` when the account cannot use the requested model.
MODEL_UNAVAILABLE = re.compile(r"\bmodel is not supported\b", re.IGNORECASE)


def tool_home(job: Job) -> str:
    return os.path.join(job.home, *TOOL_HOME)


def command(job: Job) -> Command:
    sandbox = WORKSPACE_WRITE if job.sandbox == SCRATCH_WRITE else ("-s", "read-only")
    arguments = ["exec", *sandbox, "--ephemeral", "--ignore-user-config", "--skip-git-repo-check", "--json", "-o",
                 os.path.join(job.output, ANSWER_FILE)]

    if job.model:
        arguments += ["-m", job.model]

    if job.effort:
        arguments += ["-c", f'model_reasoning_effort="{job.effort}"']

    return Command((*arguments, "-"), {"CODEX_HOME": tool_home(job)})


def preflight(job: Job, probe: Probe) -> str | None:
    """unsafe_tool_home before anything is started, then the login, which `codex login status` checks in the local
    login file only. A check that passed its time limit or was stopped by a signal says nothing about the login."""
    if not _safe_path(job.home) or not _safe_home(tool_home(job)):
        return "unsafe_tool_home"

    completed = probe(["login", "status"])

    if completed.returncode < 0:
        return "exit_error"

    if completed.returncode != 0 or not completed.stdout.strip().startswith(LOGGED_IN):
        return "not_authenticated"

    return None


def _safe_path(home: str) -> bool:
    """The user's home directory and each directory below it on the way to the dedicated home are the user's own, and
    only the user can write in them. Otherwise someone else could replace the dedicated home."""
    for depth in range(len(TOOL_HOME)):
        path = os.path.join(home, *TOOL_HOME[:depth])

        try:
            # The home directory is followed through a link, as the settings are read; below it, no link is.
            status = os.lstat(path) if depth else os.stat(path)
        except OSError:
            return False

        if not stat.S_ISDIR(status.st_mode) or status.st_uid != os.geteuid() or status.st_mode & 0o022:
            return False

    return True


def _safe_home(path: str) -> bool:
    """The home exists as a real directory of the user, with mode 0700, and holds only what Codex creates there
    itself, besides the login. Only metadata and lists of names are read; no file in it is opened."""
    try:
        status = os.lstat(path)
        names = os.listdir(path) if stat.S_ISDIR(status.st_mode) else []
    except OSError:
        return False

    if not stat.S_ISDIR(status.st_mode) or status.st_uid != os.geteuid() or status.st_mode & 0o077:
        return False

    return not any(_forbidden(name) for name in names) and all(
        _only_own(os.path.join(path, name), own) for name, own in OWN_ENTRIES.items() if name in names)


def _forbidden(name: str) -> bool:
    lowered = name.lower()

    return lowered in FORBIDDEN_NAMES or lowered.startswith(FORBIDDEN_PREFIX) or (
        name.startswith(".") and name not in CODEX_DOT_FILES)


def _only_own(path: str, own: tuple[str, ...]) -> bool:
    """<path> is a real directory that holds only the entries named in <own>."""
    try:
        return stat.S_ISDIR(os.lstat(path).st_mode) and set(os.listdir(path)) <= set(own)
    except OSError:
        return False


def parse(job: Job, completed: Completed) -> Answer:
    """The final answer from its file. The events never name the model used, so it is not reported."""
    path = os.path.join(job.output, ANSWER_FILE)

    try:
        handle = os.open(path, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
    except OSError:
        raise ValueError("no answer file") from None

    with os.fdopen(handle, "rb") as stream:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            raise ValueError("the answer is not a file")

        data = stream.read(MAX_ANSWER)

    if len(data) >= MAX_ANSWER:
        raise ValueError("the answer is too large")

    try:
        return Answer(data.decode("utf-8"), None)
    except UnicodeDecodeError:
        raise ValueError("the answer is not UTF-8") from None


def failure(completed: Completed) -> str | None:
    """model_unavailable when a `turn.failed` event says the model is not supported; any other failure is None."""
    for line in completed.stdout.decode("utf-8", "replace").splitlines():
        try:
            event = json.loads(line)
        except ValueError:
            continue

        if not isinstance(event, dict) or event.get("type") != "turn.failed" or not isinstance(event.get("error"), dict):
            continue

        message = event["error"].get("message")

        if isinstance(message, str) and MODEL_UNAVAILABLE.search(message):
            return "model_unavailable"

    return None
