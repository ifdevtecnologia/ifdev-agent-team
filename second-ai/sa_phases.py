"""The phases of `plan` (decision record 0009, amendment of issue #112, and decision record 0010): for each phase line,
whether the conducting AI applies its model and effort to the roles of that phase, whether another AI runs those roles
in its place, and the effort that `auto` takes from the task's story points. Only the conducting AI's own tool can
apply them, and only with a model it accepts; another AI gets the model exactly as written. Nothing is converted, and
nothing here starts a process or reads a file: `plan` adds the readiness of a phase run by another AI (sa_run)."""

from __future__ import annotations

from typing import Any

from ts_schema import AUTO_EFFORT, KNOWN_AIS, RUN_PHASE, AIReference

# The roles each phase starts, in the order of the team (every agent of the toolkit in exactly one phase).
PHASE_ROLES = {
    "Analysis": ("po", "metrics-analyst", "analyst"),
    "Architecture": ("architect", "architect-reviewer", "architecture-reviewer"),
    "Design": ("ux", "designer"),
    "Implementation": ("debugger", "dev", "devops", "tech-writer"),
    "Review": ("dev-reviewer", "reviewer", "ux-reviewer", "security-reviewer", "api-reviewer", "privacy-reviewer",
               "db-reviewer", "performance-reviewer"),
    "Testing": ("qa",),
}
# Every reason of a phase that is `not_supported` (docs/second-ai.md lists them).
PHASE_REASONS = ("model_not_alias",)
# The state of a phase whose roles another AI runs in place of the conducting AI's (decision record 0010).
ANOTHER_AI = "another_ai"
# The scale of the story points of a task; the estimation step decides them, `plan` only maps them to an effort.
STORY_POINTS = (1, 2, 3, 5, 8, 13)
# The lowest story points of each effort of `auto`, from the highest.
AUTO_EFFORTS = ((13, "xhigh"), (5, "high"), (1, "medium"))


def auto_effort(story_points: int) -> str:
    """The effort of `auto` for a task of <story_points>, a value of the scale."""
    return next(effort for lowest, effort in AUTO_EFFORTS if story_points >= lowest)


def estimate(story_points: int | None) -> dict[str, Any] | None:
    """The task's estimate as `plan` reports it, from its argument only: None without story points."""
    if story_points is None:
        return None

    return {"story_points": story_points, "auto_effort": auto_effort(story_points)}


def delegated(phase: str, reference: AIReference | None, conductor: str) -> bool:
    """Whether the line <reference> of <phase> makes another AI run the phase's roles while <conductor> conducts: the
    conducting AI delegates that phase, and the line names another AI that can run a phase."""
    return reference is not None and reference.name != conductor and phase in KNOWN_AIS[conductor].delegates_phases \
        and RUN_PHASE in KNOWN_AIS[reference.name].capabilities


def entry(phase: str, reference: AIReference | None, conductor: str, story_points: int | None) -> dict[str, Any]:
    """The state of one phase for the AI that conducts the session. A phase run by another AI comes out without its
    readiness, which needs the gates of `run`."""
    if reference is None or (reference.name == conductor and not reference.model and not reference.effort):
        return {"state": "principal", "ai": None if reference is None else reference.name.lower()}

    if delegated(phase, reference, conductor):
        applied_effort, basis = effort(reference.effort, story_points)

        return {"state": ANOTHER_AI, "ai": reference.name.lower(), "model": reference.model, "effort": reference.effort,
                "applied_effort": applied_effort, "effort_basis": basis, "roles": list(PHASE_ROLES[phase])}

    models = KNOWN_AIS[conductor].phase_models

    if reference.name != conductor or not models:
        return {"state": "not_supported_yet", "ai": reference.name.lower(), "model": reference.model,
                "effort": reference.effort}

    roles = list(PHASE_ROLES[phase])

    if reference.model is not None and reference.model not in models:
        return {"state": "not_supported", "reason": "model_not_alias", "ai": reference.name.lower(),
                "model": reference.model, "effort": reference.effort, "roles": roles}

    applied_effort, basis = effort(reference.effort, story_points)

    return {"state": "applied", "ai": reference.name.lower(), "model": reference.model, "effort": reference.effort,
            "applied_effort": applied_effort, "effort_basis": basis, "roles": roles}


def effort(literal: str | None, story_points: int | None) -> tuple[str | None, str | None]:
    """The effort to pass to each role and where it comes from: the line, the estimate, or none yet."""
    if literal is None:
        return None, None

    if literal != AUTO_EFFORT:
        return literal, "fixed"

    if story_points is None:
        return None, "no_estimate"

    return auto_effort(story_points), "estimate"
