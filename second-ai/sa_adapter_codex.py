"""The adapter of Codex (issue #110, decision record 0008), for the contract of sa_adapters.py. It mirrors what the
isolation checks of 2026-12-04 verified with codex-cli 0.167.2: `codex exec` with the read-only sandbox, without the
user's configuration, the prompt by standard input, JSON events on standard output and the final answer in a file;
`codex login status` as the check that starts no model. Codex runs with its own dedicated home, which the owner
created and logged in to; it is never created here."""

from __future__ import annotations

import json
import os
import re
import stat

from sa_adapters import Answer, Command, Completed, Job, Probe

# No verified way to keep the commands of Codex from reading the other files of the user (check H5).
READ_SCOPE = "user_files"
VERIFIED = "verified on 2026-12-04, codex-cli 0.167.2"
# Below the user's home directory; a fixed path, without any setting.
TOOL_HOME = os.path.join(".local", "state", "ifdev-agent-team", "codex-home")
# What the owner could put in the home to change what Codex loads: instructions, configuration, hooks, rules and
# agents. The directories that Codex creates there itself (skills, plugins, cache, log, tmp and others) are not.
FORBIDDEN_NAMES = ("agents.md", "agents.override.md", "config.toml", "rules", "agents")
FORBIDDEN_PREFIX = "hooks"
# In the working directory, which only Codex itself can write: its sandbox is read-only for the commands it runs.
ANSWER_FILE = "codex-answer.txt"
MAX_ANSWER = 1024 * 1024 + 1
LOGGED_IN = b"Logged in"
# The message of `turn.failed` when the account cannot use the requested model.
MODEL_UNAVAILABLE = re.compile(r"\bmodel is not supported\b", re.IGNORECASE)


def tool_home(job: Job) -> str:
    return os.path.join(job.home, TOOL_HOME)


def command(job: Job) -> Command:
    arguments = ["exec", "-s", "read-only", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check", "--json",
                 "-o", os.path.join(job.scratch, ANSWER_FILE)]

    if job.model:
        arguments += ["-m", job.model]

    if job.effort:
        arguments += ["-c", f'model_reasoning_effort="{job.effort}"']

    return Command((*arguments, "-"), {"CODEX_HOME": tool_home(job)})


def preflight(job: Job, probe: Probe) -> str | None:
    """unsafe_tool_home before anything is started, then the login, which `codex login status` checks in the local
    login file only."""
    if not _safe_home(tool_home(job)):
        return "unsafe_tool_home"

    completed = probe(["login", "status"])

    if completed.returncode != 0 or not completed.stdout.strip().startswith(LOGGED_IN):
        return "not_authenticated"

    return None


def _safe_home(path: str) -> bool:
    """The home exists as a real directory of the user, with mode 0700, and holds none of the forbidden names. Only
    its own metadata and its list of names are read; no file in it is opened."""
    try:
        status = os.lstat(path)
        names = os.listdir(path) if stat.S_ISDIR(status.st_mode) else []
    except OSError:
        return False

    if not stat.S_ISDIR(status.st_mode) or status.st_uid != os.geteuid() or status.st_mode & 0o077:
        return False

    return not any(name.lower() in FORBIDDEN_NAMES or name.lower().startswith(FORBIDDEN_PREFIX) for name in names)


def parse(job: Job, completed: Completed) -> Answer:
    """The final answer from its file. The events never name the model used, so it is not reported."""
    path = os.path.join(job.scratch, ANSWER_FILE)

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
