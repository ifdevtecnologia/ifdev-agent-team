"""The project of a second validation (decision records 0008 and 0009): its identity (the path of the main working
tree and the normalized origin), the project's own opt-out line and the consent of the settings file."""

from __future__ import annotations

import os
import re
import stat
from typing import NamedTuple
from urllib.parse import urlsplit

import sa_git
from ts_parse import is_origin, parse
from ts_schema import NO_ORIGIN, PROJECTS, TITLE, Project, Settings, SettingsError

OPT_OUT = "second-ai: off"
INSTRUCTION_FILES = ("AGENTS.md", "CLAUDE.md")
MAX_INSTRUCTIONS = 1024 * 1024
# The scopes of the Git configuration that the repository cannot write.
USER_SCOPES = ("global", "system")
SCP_LIKE = re.compile(r"[^@/]+@([^:/]+):(.+)")

# What the user is told before adding a project line by hand (decision record 0008, decision 7), by read scope. The
# same line allows the second validations of Architecture, Review and Testing (amendments of 2026-12-05) and the roles
# of a Review or Architecture phase that another AI runs (decision record 0010), which the text always describes.
CONSENT = (
    "May {ai} review this project? At each review the toolkit sends {ai} the objective and the acceptance criteria, "
    "the list of the changed files and their diff, every new file that Git does not ignore, whole, whatever its name "
    "(check `git status` before a review), from the second review cycle on the findings of {ai}'s earlier answer, and "
    "the absolute path of the project, which may identify you or a client. At each review of an architecture "
    "proposal it sends {ai} the objective, the acceptance criteria, the decision to make and its scope, the proposal, "
    "whole, the commit the project is at (HEAD) and the same path, and from the second cycle on {ai}'s earlier "
    "findings; {ai} is told not to open the files outside this folder that the proposal names, but whether it can is "
    "said below. At each Testing cycle it sends {ai} the objective, the acceptance criteria and the same list, diff "
    "and new files as at a review, and {ai} may run the project's commands and tests in its sandbox, without network, "
    "writing at most to a private temporary folder; what they print goes to its provider too. The project's code then "
    "runs with the same read access as {ai}, so do not allow Testing on code you do not trust. When the line `Testing "
    "may write new tests` is ticked, tests that {ai} proposes may be added to the project once the team's reviewer, "
    "an AI agent, approves them, and the team's QA then runs them with your full privileges, outside any sandbox: you "
    "see them in the pull request, after they ran. Those files are written by {ai}, may repeat what it read, and are "
    "committed and pushed with the change; the toolkit refuses in them only content that looks like a credential and "
    "e-mail addresses outside the domains reserved for examples, not all personal data. When a Review or Architecture "
    "phase line of your settings names {ai}, {ai} runs the roles of that phase (the reviewers, the architect and its "
    "reviewer) in place of the main AI's: at each such run the toolkit sends {ai} the role's definition and the rules "
    "and skills it cites, the run's review skill included, the main agent's hand-off (the objective, the acceptance "
    "criteria, the scope, the test evidence, the architecture decision, the path of the confirmed design and, from the "
    "second cycle on, the role's earlier findings, raised by {ai} or by the main AI, with the main agent's decision on each; "
    "on a revision of the architect's proposal, its reviewer's accepted findings and the earlier "
    "proposal), and the same list, diff and new files as at a review, or the proposal and the same path; "
    "its answer takes the place of that role's in that cycle, and the main AI's role still runs before the work "
    "goes on. The architect's proposal is then written by {ai}, may repeat what it read, and may be recorded in "
    "the project's decision records. {ai} can also read by itself every file in this folder, including the files Git ignores (such as .env files, local databases, logs and dumps) and "
    "the Git history, and it may use its own internal subagents. What it reads goes to its provider, {provider}, under "
    "the terms of the account logged in to {ai}: the toolkit can neither see nor prevent what the provider keeps or "
    "how it uses it, and what was sent stays with {provider}. {ai} is told not to open secrets or personal data, but "
    "that is an instruction, not a technical barrier. A change it makes to the project is detected and discards its "
    "answer, but it is not reverted, and changes to ignored files are only counted. {scope} {local}The line allows the "
    "AIs that the second validation lines (Architecture, Review, Testing) of your settings name, and those that the "
    "Review and Architecture phase lines name, each whichever it is at the time of a review or of a Testing cycle (or "
    "of a role run), not {ai} in particular. To stop, untick the line (- [ ]) or write "
    "second-ai: off in the project's AGENTS.md or CLAUDE.md. If you agree, add this "
    "line yourself to ## Projects of ~/.config/ifdev-agent-team/config.md: {line}"
)
SCOPES = {
    "project_only": "It cannot read the other files of your user on this computer ({verified}).",
    "user_files": "It can also read the other files of your user on this computer, such as SSH keys, other projects "
                  "and its own login file: no way to block those reads was found ({verified}).",
}

ALLOWED = "allowed"
FORBIDDEN = "forbidden"
NOT_LISTED = "not_listed"


class Identity(NamedTuple):
    # The realpath of the main working tree: every linked worktree shares it.
    path: str
    # The realpath of the working tree that is validated.
    toplevel: str
    # "host/owner/repository", NO_ORIGIN without any remote, or None when the origin cannot be written that way.
    origin: str | None


def identity(directory: str) -> Identity | None:
    """The identity of the Git working tree at <directory>, or None when it is not one that is supported (a bare
    repository, a separate Git directory, or a working tree that its repository does not list). Raises
    sa_git.GitError when Git is missing or hangs."""
    toplevel = sa_git.text(directory, "rev-parse", "--show-toplevel")

    if not toplevel or sa_git.text(directory, "rev-parse", "--is-bare-repository") != "false":
        return None

    listing = sa_git.run(toplevel, "worktree", "list", "--porcelain")

    if listing.returncode != 0:
        return None

    lines = os.fsdecode(listing.stdout).split("\n")
    worktrees = [os.path.realpath(line[len("worktree "):]) for line in lines if line.startswith("worktree ")]
    toplevel = os.path.realpath(toplevel)

    # The main working tree comes first; a planted .git file does not make its directory one of the worktrees.
    if not worktrees or "bare" in lines or toplevel not in worktrees:
        return None

    main = worktrees[0]
    common = sa_git.text(toplevel, "rev-parse", "--git-common-dir")

    if common is None or os.path.realpath(os.path.join(toplevel, common)) != os.path.realpath(os.path.join(main, ".git")):
        return None

    return Identity(main, toplevel, _origin(main))


def _origin(directory: str) -> str | None:
    remotes = sa_git.run(directory, "remote")

    if remotes.returncode != 0:
        return None

    if not remotes.stdout.strip():
        return NO_ORIGIN

    url = sa_git.text(directory, "config", "--get", "remote.origin.url")

    return None if url is None else normalized_origin(url)


def normalized_origin(url: str) -> str | None:
    """`host/owner/repository` of a remote URL: lowercase host, without scheme, user and ".git". A port, a local path
    or any other form cannot be written in a project line, so it gives None."""
    scp = SCP_LIKE.fullmatch(url)

    if scp and "://" not in url:
        host, path = scp[1], scp[2]
    else:
        try:
            parts = urlsplit(url)
            port = parts.port
        except ValueError:
            return None

        if parts.scheme not in ("https", "http", "ssh", "git") or port is not None or not parts.hostname:
            return None

        host, path = parts.hostname, parts.path

    path = path.strip("/")
    origin = f"{host.lower()}/{path[:-len('.git')] if path.endswith('.git') else path}"

    return origin if is_origin(origin) and origin != NO_ORIGIN else None


def has_filters(toplevel: str) -> bool:
    """Whether the repository's own Git configuration (its local, worktree or command scope) defines a clean or process
    filter: `git diff` would start that command on the working tree's files. The ones of the user's and the system's
    configuration (`git lfs install`) are the user's own choice, and run with Git's minimal environment. Raises
    sa_git.GitError."""
    output = sa_git.run(toplevel, "config", "-z", "--name-only", "--show-scope", "--get-regexp",
                        r"^filter\..*\.(clean|process)$")

    # 1: no such variable.
    if output.returncode not in (0, 1):
        raise sa_git.GitError("git failed")

    # Pairs of a scope and a name; any scope but these two, known or not, counts.
    scopes = sa_git.entries(output.stdout)[0::2]

    return output.returncode == 0 and any(scope not in USER_SCOPES for scope in scopes)


def opted_out(main: str) -> bool:
    """Whether the root AGENTS.md or CLAUDE.md of the main working tree has the exact line `second-ai: off`."""
    return any(OPT_OUT in _lines(os.path.join(main, name)) for name in INSTRUCTION_FILES)


def _lines(path: str) -> list[str]:
    try:
        # O_NONBLOCK: opening a FIFO must not wait for a writer.
        handle = os.open(path, os.O_RDONLY | os.O_NONBLOCK)
    except OSError:
        return []

    with os.fdopen(handle, "rb") as stream:
        if not stat.S_ISREG(os.fstat(handle).st_mode):
            return []

        data = stream.read(MAX_INSTRUCTIONS)

    return [line[:-1] if line.endswith("\r") else line for line in data.decode("utf-8", "replace").split("\n")]


def _within(path: str, parent: str) -> bool:
    return path == parent or path.startswith(parent.rstrip("/") + "/")


def consent(project: Identity, settings: Settings) -> str:
    """ALLOWED, FORBIDDEN or NOT_LISTED. A forbidden line also covers the directories below it and its aliases through
    links; an allowed line matches the main working tree's realpath and the origin exactly."""
    places = (project.path, project.toplevel)

    for line in settings.projects:
        if line.origin is None and any(_within(place, forbidden) for place in places
                                       for forbidden in (line.path, os.path.realpath(line.path))):
            return FORBIDDEN

    allowed = Project(project.path, project.origin)

    return ALLOWED if project.origin is not None and allowed in settings.projects else NOT_LISTED


def proposed_line(project: Identity) -> str | None:
    """The line that would allow the project, only when the settings reader reads it back as exactly this path and
    origin; None when the project cannot be allowed by a line."""
    if project.origin is None:
        return None

    line = f"- [x] `{project.path}` origin `{project.origin}`"

    try:
        settings = parse(f"{TITLE}\n## {PROJECTS}\n{line}\n".encode())
    except SettingsError:
        return None

    return line if settings.projects == [Project(project.path, project.origin)] else None


def consent_text(ai: str, line: str, *, provider: str, read_scope: str, verified: str, local_data: str) -> str:
    """What the user is asked before allowing a project for <ai>, of <provider>, whose commands read <read_scope> and
    whose CLI keeps <local_data> on this computer (a sentence, or "")."""
    return CONSENT.format(ai=ai, provider=provider, scope=SCOPES[read_scope].format(verified=verified),
                          local=f"{local_data} " if local_data else "", line=line)
