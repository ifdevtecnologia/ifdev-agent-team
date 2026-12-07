"""Whether a second validation may start (decision records 0008 and 0009): the nesting mark, the settings file, the
switch of the second validation, the conducting AI, the project's opt-out and the consent. Every refusal is one
reason of a closed list, and nothing here starts the second AI."""

from __future__ import annotations

import os
import stat
import sys
from typing import NamedTuple

import sa_git
import sa_phases
import sa_project
from sa_process import NESTED_VARIABLE
from ts_parse import parse
from ts_read import check_home_variable, own_home, read_file
from ts_schema import Settings, SettingsError

# The lines of `## Second validation` that the engine runs.
ARCHITECTURE = "Architecture"
REVIEW = "Review"
TESTING = "Testing"


class Loaded(NamedTuple):
    # None when the settings can be used.
    reason: str | None
    settings: Settings | None
    # The home directory the settings were read from, when they can be used.
    home: str | None = None


def nested() -> bool:
    """Whether this runs inside a second validation, whose process gets the mark."""
    return bool(os.environ.get(NESTED_VARIABLE))


def load_settings(home: str | None) -> Loaded:
    """The settings, or the reason they cannot be used: no_file or settings_invalid. <home> is for tests only."""
    try:
        selected = own_home() if home is None else home
        check_home_variable(selected, os.environ.get("HOME"))

        if not _safe_directories(selected):
            return Loaded("settings_invalid", None)

        data = read_file(selected)
    except SettingsError:
        return Loaded("settings_invalid", None)

    if data is None:
        return Loaded("no_file", None)

    try:
        return Loaded(None, parse(data), selected)
    except SettingsError:
        return Loaded("settings_invalid", None)


def _safe_directories(home: str) -> bool:
    """The home directory and ~/.config, followed through links, belong to the user and only the user can write in
    them: otherwise someone else could replace the settings directory."""
    for path in (home, os.path.join(home, ".config")):
        try:
            status = os.stat(path)
        except FileNotFoundError:
            # Without ~/.config there is no file.
            if path != home:
                continue

            return False
        except OSError:
            return False

        if status.st_uid != os.geteuid() or status.st_mode & (stat.S_IWGRP | stat.S_IWOTH):
            return False

    return True


def foreign_interpreter(repository: str) -> bool:
    """F2: whether Python comes from a virtual environment, whose startup the options do not control, or from the
    repository or the working trees around it, which the AI's own process never uses either. It reads the `.git`
    entries only: no Git command is run."""
    own, outer = sa_git.enclosing(repository)
    executable = os.path.realpath(sys.executable) if sys.executable else ""

    return sys.prefix != sys.base_prefix or not executable or any(
        sa_git.within(executable, os.path.realpath(tree)) for tree in (repository, *own, *outer))


def second_reason(settings: Settings, conductor: str, name: str) -> str | None:
    """off when the second validation <name> (ARCHITECTURE, REVIEW or TESTING) is not ticked, same_ai when its AI
    conducts the session, phase_ai when the same AI already runs the roles of that phase in place of the conducting
    AI's (decision record 0010), from the settings and the registry only. Each line decides only for itself."""
    second = settings.second.get(name)

    if second is None or not second.ticked:
        return "off"

    if second.reference.name == conductor:
        return "same_ai"

    phase = settings.phases.get(name)

    if sa_phases.delegated(name, phase, conductor) and phase.name == second.reference.name:
        return "phase_ai"

    return None


def project_reason(project: sa_project.Identity | None, settings: Settings) -> str | None:
    """project_off, project_forbidden or no_consent, in that order; None when the project is allowed."""
    if project is None:
        return "no_consent"

    if sa_project.opted_out(project.path):
        return "project_off"

    consent = sa_project.consent(project, settings)

    if consent == sa_project.FORBIDDEN:
        return "project_forbidden"

    return None if consent == sa_project.ALLOWED else "no_consent"
