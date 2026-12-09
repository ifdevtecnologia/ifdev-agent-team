"""`plan` and `run` of the second validation (decision record 0008 and its amendments of 2026-12-05). `plan` reports
what would happen and starts no AI. `run` starts the second AI once, when every gate passes, and returns one result
of its kind, the review of a change or of an architecture proposal, or the verification of a change against its
acceptance criteria: `done` with the validated answer, or `not_run` with one reason of a closed list. A `not_run`
never counts as an approval, and no result has an approval in it: the verdict of an architecture review and the
state of a criterion are the second AI's opinion, as data. With `Testing may write new tests`, a verification also
stages the tests it proposes outside the repository, and `apply` writes the ones the team's reviewer approved. A phase
line of Review or Architecture that names another AI makes that AI run the phase's roles in place of the conducting
AI's (decision record 0010): `plan` says whether they would run, and `run --kind role` runs one of them, behind the same
gates, and returns its answer as a result of the same form."""

from __future__ import annotations

import hashlib
import os
import sys
import tempfile
from collections.abc import Callable
from typing import Any, NamedTuple

import sa_adapters
import sa_answer
import sa_change
import sa_gate
import sa_git
import sa_guard
import sa_phases
import sa_process
import sa_project
import sa_prompt
import sa_roles
import sa_tests
from sa_adapters import Answer, Completed, Job
from ts_schema import KNOWN_AIS, PHASES, AIReference, Settings

VERSION = 1
# The kinds of `run`, and the line of `## Second validation` that switches each on. Each line decides only for its own
# kind.
KINDS = {sa_answer.ARCHITECTURE: sa_gate.ARCHITECTURE, sa_answer.REVIEW: sa_gate.REVIEW,
         sa_answer.TESTING: sa_gate.TESTING}
# The sandbox each kind asks for: a verification may run the project's checks, which write temporary files. Where the
# adapter has not verified it, it runs read-only (sa_adapters.sandbox).
# A role run by another AI, of any family, is read-only (decision record 0010).
ROLE = "role"
SANDBOX = {sa_answer.ARCHITECTURE: sa_adapters.READ_ONLY, sa_answer.REVIEW: sa_adapters.READ_ONLY,
           sa_answer.TESTING: sa_adapters.SCRATCH_WRITE, ROLE: sa_adapters.READ_ONLY}
# The answer of each family of roles.
ROLE_SCHEMAS = {sa_roles.REVIEWERS: sa_answer.REVIEW_ROLE, sa_roles.ARCHITECT: sa_answer.PROPOSAL,
                sa_roles.ARCHITECTURE_REVIEWER: sa_answer.ARCHITECTURE}
# Every reason of a `not_run`, in the order the gates and the run can give them (docs/second-ai.md lists them).
REASONS = (
    "nested", "no_file", "settings_invalid", "off", "same_ai", "phase_ai", "phase_not_assigned", "not_installed",
    "repository_unreadable", "no_consent", "project_off", "project_forbidden", "no_adapter", "role_definition_unusable",
    "unsafe_git_config", "unsafe_filters", "change_too_large", "unsafe_location", "not_authenticated",
    "unsafe_tool_home", "tree_changed", "instructions_written", "bad_output", "timeout", "model_unavailable",
    "exit_error", "model_mismatch",
)
# Every reason `apply` refuses for, in the order of its gates and steps (docs/second-ai.md lists them); no_consent
# also comes first, for a directory that is not a project.
APPLY_REASONS = (
    "nested", "no_file", "settings_invalid", "off", "same_ai", "not_installed", "repository_unreadable", "project_off",
    "project_forbidden", "no_consent", "unsafe_location", "staged_changed", *sa_tests.REFUSALS, "write_failed",
)
# Reading the repository failed: Git failed or took too long, or a file could not be read.
UNREADABLE = (sa_git.GitError, OSError)


class Request(NamedTuple):
    kind: str
    conductor: str
    repository: str
    brief: str
    # The base commit of a review or a verification, None for an architecture review.
    base: str | None = None
    # The architecture proposal, None for a review.
    proposal: str | None = None
    # The findings of the second AI's earlier answer (sa_answer.previous), or None.
    previous: list[dict[str, Any]] | None = None
    # The acceptance criteria of a verification (sa_answer.criteria), None for the other kinds.
    criteria: list[dict[str, str]] | None = None
    # The role of a role run (one of sa_roles.ROLES), None for the other kinds.
    role: str | None = None
    # The task's story points, for the effort `auto` of a role run.
    story_points: int | None = None
    # The review skill of a `dev-reviewer` run (one of sa_roles.review_skills), None for its own.
    skill: str | None = None


class ApplyRequest(NamedTuple):
    conductor: str
    repository: str
    # The staging directory a verification printed, as given.
    staged: str
    accepted: sa_tests.Accepted


class Options(NamedTuple):
    """The home, the adapter directory, the time limit, the roots refused to a writing sandbox and the platform are
    replaced by tests only, through the module API."""

    home: str | None
    adapter_directory: str
    timeout_seconds: float | None
    # Reads the source file of an adapter (sa_adapters.load).
    read_source: Callable[[str], bytes]
    # None for /tmp and the session's $TMPDIR (sa_process.check_writable_location).
    writable_refused: tuple[str, ...] | None = None
    # None for sys.platform.
    platform: str | None = None
    # Reads a file of core/agents, core/rules, core/reviewers or core/skills of the checkout for a role definition
    # (sa_roles.load), raising OSError; None makes every role definition unusable.
    read_definition: sa_roles.Reader | None = None


class UsageProblem(Exception):
    """A problem of the arguments: exit status 2. The message holds no value."""


class ForeignInterpreter(Exception):
    """`plan` refuses the interpreter (sa_gate.foreign_interpreter) once a second validation of Architecture, Review or
    Testing would run, or a Review or Architecture phase whose roles another AI runs (decision record 0010)."""


def _result(kind: str, reason: str | None, **fields: Any) -> dict[str, Any]:
    if reason is not None and reason not in REASONS:
        raise ValueError("unknown reason")

    result = {
        "v": VERSION, "kind": kind, "status": "not_run" if reason else "done", "reason": reason, "ai": None,
        "requested_model": None, "requested_effort": None, "model_confirmation": None, "read_scope": None,
        "sandbox": None, "duration_s": None, "base": None, "change": None, "changed_files": None, "diff": None,
        "ignored_changes": None, "ignored_check": None, "leftover_scratch": [], "leftover_staged": [],
        "result": None,
    }
    result.update(fields)

    return result


def run(request: Request, options: Options) -> dict[str, Any]:
    kind = request.kind
    # A role run names its role and phase in every result.
    named = _named(request)

    if sa_gate.nested():
        return _result(kind, "nested", **named)

    loaded = sa_gate.load_settings(options.home)

    if loaded.reason:
        return _result(kind, loaded.reason, **named)

    if kind == ROLE:
        return _run_role(request, loaded, options, named)

    settings = loaded.settings
    reason = sa_gate.second_reason(settings, request.conductor, KINDS[kind])

    if reason == "off":
        return _result(kind, reason)

    reference = settings.second[KINDS[kind]].reference
    described = {"ai": reference.name.lower(), "requested_model": reference.model, "requested_effort": reference.effort}

    if reason:
        return _result(kind, reason, **described)

    return _execute(request, loaded, reference, described, options)


def _named(request: Request) -> dict[str, Any]:
    """What names a role run in every result: its role and phase and, for a `dev-reviewer` run, the review skill it
    takes (its own, `change-review`, by default)."""
    if request.kind != ROLE:
        return {}

    named = {"role": request.role, "phase": sa_roles.ROLES[request.role], "effort_basis": None}

    if request.role == sa_roles.DEV_REVIEWER:
        named["skill"] = request.skill or sa_roles.DIFF_REVIEW_SKILLS[0]

    return named


def _run_role(request: Request, loaded: sa_gate.Loaded, options: Options, named: dict[str, Any]) -> dict[str, Any]:
    """The gate of the phase line, read again now: the role's phase must still be run by another AI, whose model and
    effort come from that line only; the effort `auto` follows the story points given to `run`, if any."""
    reference = loaded.settings.phases.get(named["phase"])

    if not sa_phases.delegated(named["phase"], reference, request.conductor):
        return _result(ROLE, "phase_not_assigned", **named)

    effort, basis = sa_phases.effort(reference.effort, request.story_points)
    described = {"ai": reference.name.lower(), "requested_model": reference.model, "requested_effort": effort,
                 **named, "effort_basis": basis}

    return _execute(request, loaded, reference, described, options)


def _execute(request: Request, loaded: sa_gate.Loaded, reference: AIReference, described: dict[str, Any],
             options: Options) -> dict[str, Any]:
    """The gates of the project, the adapter, the role definition (a role run only) and the tools, then the run of the
    AI, for a second validation or a role run."""
    kind, settings = request.kind, loaded.settings
    project, around, reason = _identity(request.repository)
    reason = reason or sa_gate.project_reason(project, settings)

    if reason:
        return _result(kind, reason, **described)

    adapter = sa_adapters.load(reference.name, options.adapter_directory, options.read_source)

    if adapter is None:
        return _result(kind, "no_adapter", **described)

    sandbox = sa_adapters.sandbox(adapter, SANDBOX[kind], options.platform or sys.platform)

    if sandbox is None:
        return _result(kind, "no_adapter", **described)

    described.update(read_scope=adapter.READ_SCOPE, sandbox=sandbox)

    try:
        definition = sa_roles.load(request.role, _definitions(options), request.skill) if kind == ROLE else None
    except sa_roles.Unusable:
        return _result(kind, "role_definition_unusable", **described)

    reason, executable = _tools(reference, project, around)

    if reason:
        return _result(kind, reason, **described)

    # Only the settings switch writing on: no option of the command line does.
    writing = kind == sa_answer.TESTING and settings.may_write_tests

    try:
        prompt = _prompt(request, project.toplevel, described, sandbox, writing, definition)
    except sa_change.BaseError:
        raise UsageProblem("the base is not a commit with a merge base with HEAD") from None
    except sa_change.TooLarge:
        return _result(kind, "change_too_large", **described)
    except UNREADABLE:
        return _result(kind, "repository_unreadable", **described)

    seconds = options.timeout_seconds or settings.value("limits.timeout") * 60
    repositories = (project.path, project.toplevel)

    try:
        base = sa_process.scratch_base(repositories)

        if sandbox == sa_adapters.SCRATCH_WRITE:
            sa_process.check_writable_location(repositories, base, options.writable_refused)
    except sa_process.UnsafeLocation:
        return _result(kind, "unsafe_location", **described)

    described["leftover_scratch"] = sa_process.leftovers(base)
    described["leftover_staged"] = sa_process.staged_leftovers(base)
    scratch = sa_process.make_scratch(base)

    try:
        # The effort of a role run is the one the phase line gives for the task (requested_effort), never `auto`.
        job = Job(kind, project.toplevel, reference.model, described["requested_effort"], scratch.work, loaded.home,
                  sandbox, scratch.out)

        return _validate(adapter, executable, job, (prompt, *_expected(request), writing, _schema(request)), scratch,
                         (*repositories, *around), seconds, reference, described)
    finally:
        sa_process.remove_scratch(scratch)


def _definitions(options: Options) -> sa_roles.Reader:
    """The reader of the role definitions, or one that refuses every file when there is none."""
    return options.read_definition or _unreadable


def _unreadable(directory: str, name: str) -> bytes:
    raise OSError("no reader of role definitions")


def _schema(request: Request) -> str:
    """The schema of the answer: the kind's, or for a role run its family's."""
    return ROLE_SCHEMAS[sa_roles.family(request.role)] if request.kind == ROLE else request.kind


def _expected(request: Request) -> tuple[frozenset[str] | None, tuple[str, ...]]:
    """The identifiers the answer refers to: those of the earlier findings, if any, and those of the criteria of a
    verification, in their order."""
    previous = None if request.previous is None else frozenset(finding["id"] for finding in request.previous)

    return previous, tuple(criterion["id"] for criterion in request.criteria or ())


def _prompt(request: Request, toplevel: str, described: dict[str, Any], sandbox: str, writing: bool,
            definition: sa_roles.Definition | None = None) -> bytes:
    """The prompt of <request>, with what identifies what the AI reviews added to <described>. A review and a
    verification read the change since its base; an architecture review reads only HEAD, which is None before the
    first commit, and its `change` is the digest of HEAD and the proposal. A role run reads like the review of its
    family, with its <definition>. Raises sa_change.BaseError, sa_change.TooLarge, sa_git.GitError or OSError."""
    if definition is not None:
        return _role_prompt(request, toplevel, described, definition)

    if request.kind == sa_answer.ARCHITECTURE:
        head = _head(toplevel)
        digest = hashlib.sha256(f"{head or ''}\0{request.proposal}".encode("utf-8", "surrogateescape"))
        described["change"] = f"sha256:{digest.hexdigest()}"

        return sa_prompt.compose_architecture(toplevel, head, request.brief, request.proposal,
                                              sa_project.INSTRUCTION_FILES, request.previous)

    change = sa_change.build(toplevel, request.base)
    described.update(base=change.base, change=change.digest, changed_files=len(change.files),
                     diff="list_only" if change.diff is None else "embedded")

    if request.kind == sa_answer.TESTING:
        return sa_prompt.compose_testing(toplevel, change, request.brief, request.criteria,
                                         sa_project.INSTRUCTION_FILES, sandbox, writing)

    return sa_prompt.compose(toplevel, change, request.brief, sa_project.INSTRUCTION_FILES, request.previous)


def _role_prompt(request: Request, toplevel: str, described: dict[str, Any], definition: sa_roles.Definition) -> bytes:
    """The prompt of a role run. A reviewer role reads the change since its base; the architect and the
    architecture-reviewer read HEAD, and their `change` is the digest of HEAD and the proposal given, if any."""
    family = sa_roles.family(request.role)

    if family == sa_roles.REVIEWERS:
        change = sa_change.build(toplevel, request.base)
        described.update(base=change.base, change=change.digest, changed_files=len(change.files),
                         diff="list_only" if change.diff is None else "embedded")

        return sa_prompt.compose_role(definition, family, toplevel, request.brief, sa_project.INSTRUCTION_FILES,
                                      change=change, previous=request.previous)

    head = _head(toplevel)
    digest = hashlib.sha256(f"{head or ''}\0{request.proposal or ''}".encode("utf-8", "surrogateescape"))
    described["change"] = f"sha256:{digest.hexdigest()}"

    return sa_prompt.compose_role(definition, family, toplevel, request.brief, sa_project.INSTRUCTION_FILES, head=head,
                                  proposal=request.proposal, previous=request.previous)


def _head(toplevel: str) -> str | None:
    """The commit of HEAD, or None when HEAD is unborn: it names a branch that does not exist yet. Raises
    sa_git.GitError when HEAD's commit is missing, whether detached or on a branch, or HEAD cannot be read."""
    head = sa_git.text(toplevel, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")

    if head:
        return head

    # Without ^{commit}, rev-parse succeeds for a branch that exists even when its commit is missing.
    if sa_git.text(toplevel, "symbolic-ref", "-q", "HEAD") and sa_git.text(toplevel, "rev-parse", "--verify",
                                                                              "--quiet", "HEAD") is None:
        return None

    raise sa_git.GitError("HEAD cannot be read")


def _identity(repository: str) -> tuple[sa_project.Identity | None, tuple[str, ...], str | None]:
    """(project, around, reason): the project's identity, with Git chosen outside it and the working trees <around>
    it, or not_installed without Git and repository_unreadable when Git hangs."""
    # Found before Git is first asked where they are; the user's own configuration kept in a superproject applies
    # from the first call.
    own, outer = sa_git.enclosing(repository)
    around = (*own, *outer)

    try:
        sa_git.select((repository, *own), outer)
        project = sa_project.identity(repository)

        if project is not None:
            sa_git.select((repository, project.path, project.toplevel), around)
    except sa_git.GitMissing:
        return None, around, "not_installed"
    except sa_git.GitError:
        return None, around, "repository_unreadable"

    return project, around, None


def _tools(reference: AIReference, project: sa_project.Identity, around: tuple[str, ...]) -> tuple[str | None, str | None]:
    """(reason, executable): the AI's executable outside the repository and the working trees <around> it, the user's
    own Git configuration read from outside the repository, and a Git configuration without filters, which `git diff`
    would start. An architecture review, which runs no `git diff`, keeps the same gates: one sequence for every kind
    (decision record 0008, amendments of 2026-12-05)."""
    repositories = (project.path, project.toplevel)
    executable = sa_git.find(KNOWN_AIS[reference.name].executable, (*repositories, *around))

    if executable is None:
        return "not_installed", None

    if sa_git.user_config_inside(repositories):
        return "unsafe_git_config", None

    try:
        if sa_project.has_filters(project.toplevel):
            return "unsafe_filters", None
    except sa_git.GitError:
        return "repository_unreadable", None

    return None, executable


def _validate(adapter: Any, executable: str, job: Job,
              question: tuple[bytes, frozenset[str] | None, tuple[str, ...], bool, str], scratch: sa_process.Scratch,
              repositories: tuple[str, ...], seconds: float, reference: AIReference,
              described: dict[str, Any]) -> dict[str, Any]:
    """Starts the AI between two fingerprints of the repository and judges what came out. <question> is the prompt,
    the identifiers of the earlier findings it lists, if any, those of its criteria, whether it may propose tests,
    which are staged only once everything else passed, and the schema of the answer."""
    prompt, previous, identifiers, writing, schema = question

    try:
        before = sa_guard.fingerprint(job.repository)
    except UNREADABLE:
        return _result(job.kind, "repository_unreadable", **described)

    reason, answer, duration = _start(adapter, executable, job, prompt, scratch, repositories, seconds)
    described["duration_s"] = duration

    try:
        comparison = sa_guard.compare(before, sa_guard.fingerprint(job.repository))
    except UNREADABLE:
        # What the AI did made the repository unreadable: that is a change too.
        return _result(job.kind, "tree_changed", **described)

    described.update(ignored_changes=comparison.ignored_changes, ignored_check=comparison.ignored_check)

    if comparison.changed:
        return _result(job.kind, "tree_changed", **described)

    # Only a writing sandbox lets the AI's commands write in its working directory.
    if job.sandbox == sa_adapters.SCRATCH_WRITE and sa_process.instructions_written(scratch):
        return _result(job.kind, "instructions_written", **described)

    if reason:
        return _result(job.kind, reason, **described)

    try:
        result = sa_answer.validate(answer.text, schema, previous, identifiers, writing) \
            if isinstance(answer.text, str) else None
    except sa_answer.BadAnswer:
        result = None

    if result is None:
        return _result(job.kind, "bad_output", **described)

    confirmation = _confirmation(reference.model, answer.model)
    described["model_confirmation"] = confirmation

    if confirmation == "mismatch":
        return _result(job.kind, "model_mismatch", **described)

    if job.kind == sa_answer.TESTING:
        tests = result.pop("tests", None)

        try:
            refusal = sa_tests.check(tests, job.repository, described["base"]) if tests else None
        except UNREADABLE:
            return _result(job.kind, "repository_unreadable", **described)

        result["staged"] = _staged(tests, refusal, job.repository, described["base"], os.path.dirname(scratch.root))

    return _result(job.kind, None, **described, result=result)


def _staged(tests: list[dict[str, Any]] | None, refusal: sa_tests.Refusal | None, toplevel: str, base: str,
            directory: str) -> dict[str, Any]:
    """The `staged` of a verification: off without writing, none without tests, refused with the first violation of
    the rule, or staged in a new directory of <directory>, the scratch base."""
    if tests is None:
        return sa_tests.staged("off")

    if not tests:
        return sa_tests.staged("none")

    if refusal:
        return sa_tests.staged("refused", refusal.reason, refusal.entry)

    return sa_tests.stage(tests, directory, base, toplevel)


def apply(request: ApplyRequest, options: Options) -> dict[str, Any]:
    """Writes the staged tests that the team's reviewer approved, behind the gates of a verification and the new-tests
    line, and removes the staging directory afterwards, whatever happened, when it is a staging directory of this
    user in the scratch base."""
    try:
        reason, files = _apply(request, options)
    finally:
        if not sa_gate.nested():
            sa_tests.discard(request.staged, os.path.realpath(tempfile.gettempdir()))

    if reason is not None and reason not in APPLY_REASONS:
        raise ValueError("unknown reason")

    return {"v": VERSION, "kind": "apply", "status": "refused" if reason else "applied", "reason": reason,
            "files": files}


def _apply(request: ApplyRequest, options: Options) -> tuple[str | None, list[str]]:
    if sa_gate.nested():
        return "nested", []

    loaded = sa_gate.load_settings(options.home)

    if loaded.reason:
        return loaded.reason, []

    settings = loaded.settings
    reason = sa_gate.second_reason(settings, request.conductor, sa_gate.TESTING)

    if reason:
        return reason, []

    if not settings.may_write_tests:
        return "off", []

    project, _, reason = _identity(request.repository)
    reason = reason or sa_gate.project_reason(project, settings)

    if reason:
        return reason, []

    try:
        base = sa_process.scratch_base((project.path, project.toplevel))

        return sa_tests.apply(request.staged, base, project.toplevel, request.accepted)
    except sa_process.UnsafeLocation:
        return "unsafe_location", []
    except UNREADABLE:
        return "repository_unreadable", []


def _start(adapter: Any, executable: str, job: Job, prompt: bytes, scratch: sa_process.Scratch,
           repositories: tuple[str, ...], seconds: float) -> tuple[str | None, Answer | None, float | None]:
    """(reason, answer, seconds) of the preflight and the run of the AI. The preflight runs in the same environment
    as the run, the adapter's additions included, so it checks the login the run will use."""
    try:
        command = adapter.command(job)
        env = sa_process.environment(scratch, repositories, dict(command.env))

        def probe(arguments: list) -> Completed:
            outcome = sa_process.start([executable, *arguments], b"", scratch, env, sa_process.PROBE_SECONDS)

            return Completed(-1 if outcome.returncode is None else outcome.returncode, outcome.stdout, outcome.stderr)

        reason = adapter.preflight(job, probe)

        if reason is not None and reason not in sa_adapters.PREFLIGHT_REASONS:
            raise sa_adapters.AdapterError("the adapter returned an unknown reason")

        if reason:
            return reason, None, None

        outcome = sa_process.start([executable, *command.arguments], prompt, scratch, env, seconds,
                                   adapter.STDOUT_TAIL)
    except OSError:
        return "not_installed", None, None

    if outcome.overflow:
        return "bad_output", None, outcome.seconds

    if outcome.timed_out:
        return "timeout", None, outcome.seconds

    completed = Completed(outcome.returncode, outcome.stdout, outcome.stderr)

    if outcome.returncode != 0:
        return _failure(adapter, completed), None, outcome.seconds

    try:
        answer = adapter.parse(job, completed)
    except ValueError:
        return "bad_output", None, outcome.seconds

    return None, answer, outcome.seconds


def _failure(adapter: Any, completed: Completed) -> str:
    """The adapter's reason for a known failure, or exit_error."""
    reason = adapter.failure(completed)

    if reason is not None and reason not in sa_adapters.FAILURE_REASONS:
        raise sa_adapters.AdapterError("the adapter returned an unknown reason")

    return reason or "exit_error"


def _confirmation(requested: str | None, reported: str | None) -> str:
    if requested is None:
        return "not_requested"

    if reported is None:
        return "not_reported"

    return "confirmed" if reported == requested else "mismatch"


def plan(conductor: str, repository: str, options: Options, story_points: int | None = None) -> dict[str, Any]:
    """What `run` would do, the phases and the consent of the project, without starting any AI. <story_points> are the
    task's, from the estimation step: the effort of an `auto` phase follows them, and so does `estimate`, whatever the
    state of the settings."""
    output: dict[str, Any] = {"v": VERSION, "settings": "valid", "phases": None, "second_validation": None, "project": None,
                              "estimate": sa_phases.estimate(story_points)}

    if sa_gate.nested():
        return {**output, "settings": "nested", "second_validation": _not_run("nested")}

    loaded = sa_gate.load_settings(options.home)

    if loaded.reason:
        return {**output, "settings": loaded.reason, "second_validation": _not_run(loaded.reason)}

    settings = loaded.settings

    # When no second validation would run (each line off, or its AI conducts the session), the plan is the usual one
    # in any interpreter.
    if _running(settings, conductor) and sa_gate.foreign_interpreter(repository):
        raise ForeignInterpreter()

    project, around, git_reason = _identity(repository)
    output["phases"] = {phase: _phase(settings, phase, conductor, story_points, (project, around, git_reason), options)
                        for phase in PHASES}
    output["project"] = {**_project(project, settings), "consent_text": _consent_text(settings, conductor, project, options)}
    output["second_validation"] = {
        kind: _second(settings, kind, conductor, project, around, git_reason, options) for kind in KINDS
    }

    return output


def _phase(settings: Settings, phase: str, conductor: str, story_points: int | None,
           identity: tuple[sa_project.Identity | None, tuple[str, ...], str | None], options: Options) -> dict[str, Any]:
    """The state of a phase (sa_phases.entry); for a phase run by another AI, also whether its roles would run: the
    gates of `run --kind role` up to the executable and the Git filters, in the same order, every role definition of
    the phase included. Nothing is started."""
    reference = settings.phases.get(phase)
    entry = sa_phases.entry(phase, reference, conductor, story_points)

    if entry["state"] != sa_phases.ANOTHER_AI:
        return entry

    reason, adapter, sandbox = _readiness(settings, reference, SANDBOX[ROLE], identity, options, entry["roles"])

    return {**entry, "readiness": "not_run" if reason else "ready", "reason": reason,
            "read_scope": adapter.READ_SCOPE if adapter else None, "sandbox": sandbox,
            "parallel": sa_adapters.parallel(adapter)}


def _readiness(settings: Settings, reference: AIReference, wanted: str,
               identity: tuple[sa_project.Identity | None, tuple[str, ...], str | None], options: Options,
               roles: list[str] | tuple[str, ...] = ()) -> tuple[str | None, Any, str | None]:
    """(reason, adapter, sandbox) of the gates of `run` after the line's own: the identity and the project, the
    adapter and its sandbox for <wanted>, the definitions of <roles>, the executable and the Git filters."""
    project, around, git_reason = identity
    reason = git_reason or sa_gate.project_reason(project, settings)
    adapter = None if reason else sa_adapters.load(reference.name, options.adapter_directory, options.read_source)
    sandbox = sa_adapters.sandbox(adapter, wanted, options.platform or sys.platform) if adapter else None
    reason = reason or (None if sandbox else "no_adapter") or _unusable(roles, options) \
        or _tools(reference, project, around)[0]

    return reason, adapter, sandbox


def _unusable(roles: list[str] | tuple[str, ...], options: Options) -> str | None:
    """role_definition_unusable when the definition of one of <roles>, or a rule or skill it cites, cannot be used: the
    `dev-reviewer` composed with each review skill a run may take."""
    try:
        for role in roles:
            for skill in sa_roles.review_skills(role):
                sa_roles.load(role, _definitions(options), skill)
    except sa_roles.Unusable:
        return "role_definition_unusable"

    return None


def _running(settings: Settings, conductor: str) -> list[AIReference]:
    """The AIs that the settings would run with this conductor, each once: those of the second validations, then
    those that run the roles of a phase, in the order of the phases."""
    seconds = [settings.second[line].reference for line in KINDS.values()
               if sa_gate.second_reason(settings, conductor, line) is None]
    phases = [settings.phases[phase] for phase in PHASES
              if sa_phases.delegated(phase, settings.phases.get(phase), conductor)]
    references: list[AIReference] = []

    for reference in (*seconds, *phases):
        if all(reference.name != other.name for other in references):
            references.append(reference)

    return references


def _not_run(reason: str) -> dict[str, Any]:
    return {kind: {"state": "not_run", "reason": reason, **_writing(kind, None)} for kind in KINDS}


def _writing(kind: str, settings: Settings | None) -> dict[str, bool]:
    """Whether a verification would propose tests: the new-tests line is ticked, which matters only when the entry is
    ready. Every entry of `testing` in a plan has it, false when the settings could not be read."""
    if kind != sa_answer.TESTING:
        return {}

    return {"writing": bool(settings and settings.may_write_tests)}


def _project(project: sa_project.Identity | None, settings: Settings) -> dict[str, Any]:
    if project is None:
        return {"consent": "unsupported", "path": None, "origin": None, "opt_out": None, "proposed_line": None}

    consent = sa_project.consent(project, settings)

    return {
        "consent": consent, "path": project.path, "origin": project.origin, "opt_out": sa_project.opted_out(project.path),
        "proposed_line": sa_project.proposed_line(project) if consent == sa_project.NOT_LISTED else None,
    }


def _consent_text(settings: Settings, conductor: str, project: sa_project.Identity | None, options: Options) -> str | None:
    """The question for a project that is not listed, only when a line could allow it and a second validation of
    Architecture, Review or Testing, or a Review or Architecture phase run by another AI, would otherwise run there:
    one paragraph for each AI of those lines that has an adapter, by its read scope, which also describes what a role
    run sends. The same project line allows every kind and the role runs."""
    if project is None or sa_project.opted_out(project.path) or sa_project.consent(project, settings) != sa_project.NOT_LISTED:
        return None

    line = sa_project.proposed_line(project)
    texts = []

    for reference in _running(settings, conductor) if line else ():
        adapter = sa_adapters.load(reference.name, options.adapter_directory, options.read_source)

        if adapter is not None:
            texts.append(sa_project.consent_text(reference.name, line, provider=adapter.PROVIDER,
                                                 read_scope=adapter.READ_SCOPE, verified=adapter.VERIFIED,
                                                 local_data=adapter.LOCAL_DATA))

    return "\n\n".join(texts) or None


def _second(settings: Settings, kind: str, conductor: str, project: sa_project.Identity | None, around: tuple[str, ...],
            git_reason: str | None, options: Options) -> dict[str, Any]:
    """The gates of `run` of the second validation of <kind> up to its executable and the Git filters, in the same
    order; nothing is started. A verification also says its sandbox, like the other kinds, and whether it would
    propose tests (_writing)."""
    extra = _writing(kind, settings)
    line = KINDS[kind]
    reason = sa_gate.second_reason(settings, conductor, line)

    if reason == "off":
        return {"state": "off", "reason": reason, **extra}

    reference = settings.second[line].reference
    reason, adapter, sandbox = (reason, None, None) if reason else \
        _readiness(settings, reference, SANDBOX[kind], (project, around, git_reason), options)

    return {"state": "not_run" if reason else "ready", "reason": reason, "ai": reference.name.lower(),
            "model": reference.model, "effort": reference.effort, "read_scope": adapter.READ_SCOPE if adapter else None,
            "sandbox": sandbox, **extra}
