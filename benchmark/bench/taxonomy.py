"""Role taxonomy of the per-role costs (plan §4.7): `main`, the 19 agents of the team and `other`.

Shared measurement code (decision record 0007): standard library only, importing no other harness
module. The order is the one of the `process-metrics` records-v1 role vocabulary, and a test fails
when the agent definitions in core/agents/ diverge from it.
"""

from __future__ import annotations

MAIN = "main"
OTHER = "other"
AGENT_ROLES = (
    "po",
    "metrics-analyst",
    "analyst",
    "architect",
    "architecture-reviewer",
    "ux",
    "designer",
    "debugger",
    "dev",
    "devops",
    "tech-writer",
    "reviewer",
    "ux-reviewer",
    "security-reviewer",
    "api-reviewer",
    "privacy-reviewer",
    "db-reviewer",
    "performance-reviewer",
    "qa",
)
ROLES = (MAIN, *AGENT_ROLES, OTHER)


def role_of(agent_type: object) -> str:
    """The role of a subagent type: one of the 19 agent names, or `other` for anything else
    (`general-purpose`, a namespaced plugin agent, a non-string value)."""
    return agent_type if isinstance(agent_type, str) and agent_type in AGENT_ROLES else OTHER
