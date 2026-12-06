"""The phases of `plan` (decision record 0009, amendment of issue #112): for each phase line, whether the conducting AI
applies its model and effort to the roles of that phase, and the effort that `auto` takes from the task's story points.
Only the conducting AI's own tool can apply them, and only with a model it accepts: nothing is converted, and nothing
here starts a process or reads a file."""

from __future__ import annotations

from typing import Any

from ts_schema import AUTO_EFFORT, KNOWN_AIS, AIReference

# The roles each phase starts, in the order of the team (every agent of the toolkit in exactly one phase).
PHASE_ROLES = {
    "Analysis": ("po", "metrics-analyst", "analyst"),
    "Architecture": ("architect", "architecture-reviewer"),
    "Design": ("ux", "designer"),
    "Implementation": ("debugger", "dev", "devops", "tech-writer"),
    "Review": ("reviewer", "ux-reviewer", "security-reviewer", "api-reviewer", "privacy-reviewer", "db-reviewer",
               "performance-reviewer"),
    "Testing": ("qa",),
}
# Every reason of a phase that is `not_supported` (docs/second-ai.md lists them).
PHASE_REASONS = ("model_not_alias",)
# The scale of the story points of a task; the estimation step decides them, `plan` only maps them to an effort.
STORY_POINTS = (1, 2, 3, 5, 8, 13)
# The lowest story points of each effort of `auto`, from the highest.
AUTO_EFFORTS = ((8, "xhigh"), (3, "high"), (1, "medium"))


def auto_effort(story_points: int) -> str:
    """The effort of `auto` for a task of <story_points>, a value of the scale."""
    return next(effort for lowest, effort in AUTO_EFFORTS if story_points >= lowest)


def estimate(story_points: int | None) -> dict[str, Any] | None:
    """The task's estimate as `plan` reports it, from its argument only: None without story points."""
    if story_points is None:
        return None

    return {"story_points": story_points, "auto_effort": auto_effort(story_points)}


def entry(phase: str, reference: AIReference | None, conductor: str, story_points: int | None) -> dict[str, Any]:
    """The state of one phase for the AI that conducts the session."""
    if reference is None or (reference.name == conductor and not reference.model and not reference.effort):
        return {"state": "principal", "ai": None if reference is None else reference.name.lower()}

    models = KNOWN_AIS[conductor].phase_models

    if reference.name != conductor or not models:
        return {"state": "not_supported_yet", "ai": reference.name.lower(), "model": reference.model,
                "effort": reference.effort}

    roles = list(PHASE_ROLES[phase])

    if reference.model is not None and reference.model not in models:
        return {"state": "not_supported", "reason": "model_not_alias", "ai": reference.name.lower(),
                "model": reference.model, "effort": reference.effort, "roles": roles}

    applied_effort, basis = _effort(reference.effort, story_points)

    return {"state": "applied", "ai": reference.name.lower(), "model": reference.model, "effort": reference.effort,
            "applied_effort": applied_effort, "effort_basis": basis, "roles": roles}


def _effort(effort: str | None, story_points: int | None) -> tuple[str | None, str | None]:
    """The effort to pass to each role and where it comes from: the line, the estimate, or none yet."""
    if effort is None:
        return None, None

    if effort != AUTO_EFFORT:
        return effort, "fixed"

    if story_points is None:
        return None, "no_estimate"

    return auto_effort(story_points), "estimate"
