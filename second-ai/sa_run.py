"""`plan` and `run` of the second validation (decision record 0008). `plan` reports what would happen and starts no
AI. `run` starts the second AI once, when every gate passes, and returns one result: `done` with the validated
answer, or `not_run` with one reason of a closed list. A `not_run` never counts as an approval, and no result has
an approval in it."""

from __future__ import annotations

from typing import Any, NamedTuple

import sa_adapters
import sa_answer
import sa_change
import sa_gate
import sa_guard
import sa_process
import sa_project
import sa_prompt
from sa_adapters import Answer, Completed, Job
from ts_schema import KNOWN_AIS, PHASES, AIReference, Settings

VERSION = 1
KIND = "review"
# Every reason of a `not_run`, in the order the gates and the run can give them (docs/second-ai.md lists them).
REASONS = (
    "nested", "no_file", "settings_invalid", "off", "same_ai", "no_consent", "project_off", "project_forbidden", "no_adapter",
    "not_installed", "change_too_large", "unsafe_location", "not_authenticated", "unsafe_tool_home", "tree_changed",
    "bad_output", "timeout", "exit_error", "model_mismatch",
)


class Request(NamedTuple):
    conductor: str
    repository: str
    base: str
    brief: str


class Options(NamedTuple):
    """Replaced by tests only, through the module API."""

    home: str | None
    adapter_directory: str
    timeout_seconds: float | None


class UsageProblem(Exception):
    """A problem of the arguments: exit status 2. The message holds no value."""


def _result(reason: str | None, **fields: Any) -> dict[str, Any]:
    if reason is not None and reason not in REASONS:
        raise ValueError("unknown reason")

    result = {
        "v": VERSION, "kind": KIND, "status": "not_run" if reason else "done", "reason": reason, "ai": None,
        "requested_model": None, "requested_effort": None, "model_confirmation": None, "read_scope": None,
        "duration_s": None, "base": None, "change": None, "changed_files": None, "diff": None, "ignored_changes": None,
        "ignored_check": None, "leftover_scratch": [], "result": None,
    }
    result.update(fields)

    return result


def run(request: Request, options: Options) -> dict[str, Any]:
    if sa_gate.nested():
        return _result("nested")

    loaded = sa_gate.load_settings(options.home)

    if loaded.reason:
        return _result(loaded.reason)

    settings = loaded.settings
    reason = sa_gate.review_reason(settings, request.conductor)

    if reason == "off":
        return _result(reason)

    reference = settings.second[sa_gate.REVIEW].reference
    described = {"ai": reference.name.lower(), "requested_model": reference.model, "requested_effort": reference.effort}
    project = None if reason else sa_project.identity(request.repository)
    reason = reason or sa_gate.project_reason(project, settings)

    if reason:
        return _result(reason, **described)

    adapter = sa_adapters.load(reference.name, options.adapter_directory)

    if adapter is None:
        return _result("no_adapter", **described)

    described["read_scope"] = adapter.READ_SCOPE
    repositories = (project.path, project.toplevel)
    executable = sa_process.executable(KNOWN_AIS[reference.name].executable, repositories)

    if executable is None:
        return _result("not_installed", **described)

    try:
        change = sa_change.build(project.toplevel, request.base)
    except sa_change.BaseError:
        raise UsageProblem("the base is not a commit with a merge base with HEAD") from None
    except sa_change.TooLarge:
        return _result("change_too_large", **described)

    described.update(base=change.base, change=change.digest, changed_files=len(change.files),
                     diff="list_only" if change.diff is None else "embedded")
    seconds = options.timeout_seconds or settings.value("limits.timeout") * 60

    try:
        base = sa_process.scratch_base(repositories)
    except sa_process.UnsafeLocation:
        return _result("unsafe_location", **described)

    described["leftover_scratch"] = sa_process.leftovers(base)
    scratch = sa_process.make_scratch(base)

    try:
        prompt = sa_prompt.compose(project.toplevel, change, request.brief, sa_project.INSTRUCTION_FILES)
        job = Job(KIND, project.toplevel, reference.model, reference.effort, scratch.work)

        return _validate(adapter, executable, job, prompt, scratch, repositories, seconds, reference, described)
    finally:
        sa_process.remove_scratch(scratch)


def _validate(adapter: Any, executable: str, job: Job, prompt: bytes, scratch: sa_process.Scratch,
              repositories: tuple[str, ...], seconds: float, reference: AIReference, described: dict[str, Any]) -> dict[str, Any]:
    """Starts the AI between two fingerprints of the repository and judges what came out."""
    before = sa_guard.fingerprint(job.repository)
    reason, answer, duration = _start(adapter, executable, job, prompt, scratch, repositories, seconds)
    comparison = sa_guard.compare(before, sa_guard.fingerprint(job.repository))
    described.update(duration_s=duration, ignored_changes=comparison.ignored_changes, ignored_check=comparison.ignored_check)

    if comparison.changed:
        return _result("tree_changed", **described)

    if reason:
        return _result(reason, **described)

    try:
        result = sa_answer.validate(answer.text) if isinstance(answer.text, str) else None
    except sa_answer.BadAnswer:
        result = None

    if result is None:
        return _result("bad_output", **described)

    confirmation = _confirmation(reference.model, answer.model)
    described["model_confirmation"] = confirmation

    if confirmation == "mismatch":
        return _result("model_mismatch", **described)

    return _result(None, **described, result=result)


def _start(adapter: Any, executable: str, job: Job, prompt: bytes, scratch: sa_process.Scratch,
           repositories: tuple[str, ...], seconds: float) -> tuple[str | None, Answer | None, float | None]:
    """(reason, answer, seconds) of the preflight and the run of the AI."""

    def probe(arguments: list) -> Completed:
        env = sa_process.environment(scratch, repositories, {})
        outcome = sa_process.start([executable, *arguments], b"", scratch, env, sa_process.PROBE_SECONDS)

        return Completed(-1 if outcome.returncode is None else outcome.returncode, outcome.stdout, outcome.stderr)

    try:
        reason = adapter.preflight(probe)

        if reason is not None and reason not in sa_adapters.PREFLIGHT_REASONS:
            raise sa_adapters.AdapterError("the adapter returned an unknown reason")

        if reason:
            return reason, None, None

        command = adapter.command(job)
        env = sa_process.environment(scratch, repositories, dict(command.env))
        outcome = sa_process.start([executable, *command.arguments], prompt, scratch, env, seconds)
    except OSError:
        return "not_installed", None, None

    if outcome.overflow:
        return "bad_output", None, outcome.seconds

    if outcome.timed_out:
        return "timeout", None, outcome.seconds

    if outcome.returncode != 0:
        return "exit_error", None, outcome.seconds

    try:
        answer = adapter.parse(Completed(outcome.returncode, outcome.stdout, outcome.stderr))
    except ValueError:
        return "bad_output", None, outcome.seconds

    return None, answer, outcome.seconds


def _confirmation(requested: str | None, reported: str | None) -> str:
    if requested is None:
        return "not_requested"

    if reported is None:
        return "not_reported"

    return "confirmed" if reported == requested else "mismatch"


def plan(conductor: str, repository: str, options: Options) -> dict[str, Any]:
    """What `run` would do, the phases and the consent of the project, without starting any AI."""
    output: dict[str, Any] = {"v": VERSION, "settings": "valid", "phases": None, "second_validation": None, "project": None}

    if sa_gate.nested():
        return {**output, "settings": "nested", "second_validation": _not_run("nested")}

    loaded = sa_gate.load_settings(options.home)

    if loaded.reason:
        return {**output, "settings": loaded.reason, "second_validation": _not_run(loaded.reason)}

    settings = loaded.settings
    project = sa_project.identity(repository)
    output["phases"] = {phase: _phase(settings.phases.get(phase), conductor) for phase in PHASES}
    output["project"] = _project(project, settings)
    output["second_validation"] = {"review": _review(settings, conductor, project, options),
                                   "testing": _testing(settings)}

    return output


def _not_run(reason: str) -> dict[str, Any]:
    return {"review": {"state": "not_run", "reason": reason}, "testing": {"state": "not_run", "reason": reason}}


def _phase(reference: AIReference | None, conductor: str) -> dict[str, Any]:
    if reference is None or (reference.name == conductor and not reference.model and not reference.effort):
        return {"state": "principal", "ai": None if reference is None else reference.name.lower()}

    return {"state": "not_supported_yet", "ai": reference.name.lower(), "model": reference.model, "effort": reference.effort}


def _project(project: sa_project.Identity | None, settings: Settings) -> dict[str, Any]:
    if project is None:
        return {"consent": "unsupported", "path": None, "origin": None, "opt_out": None, "proposed_line": None}

    consent = sa_project.consent(project, settings)

    return {
        "consent": consent, "path": project.path, "origin": project.origin, "opt_out": sa_project.opted_out(project.path),
        "proposed_line": sa_project.proposed_line(project) if consent == sa_project.NOT_LISTED else None,
    }


def _review(settings: Settings, conductor: str, project: sa_project.Identity | None, options: Options) -> dict[str, Any]:
    reason = sa_gate.review_reason(settings, conductor)

    if reason == "off":
        return {"state": "off", "reason": reason}

    reference = settings.second[sa_gate.REVIEW].reference
    adapter = None if reason else sa_adapters.load(reference.name, options.adapter_directory)
    reason = reason or sa_gate.project_reason(project, settings) or (None if adapter else "no_adapter")

    return {"state": "not_run" if reason else "ready", "reason": reason, "ai": reference.name.lower(),
            "model": reference.model, "effort": reference.effort, "read_scope": adapter.READ_SCOPE if adapter else None}


def _testing(settings: Settings) -> dict[str, Any]:
    testing = settings.second.get("Testing")

    return {"state": "not_supported_yet" if testing and testing.ticked else "off"}
