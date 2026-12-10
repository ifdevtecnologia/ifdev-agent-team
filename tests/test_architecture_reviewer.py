"""The reviewer of the `architect`'s proposal (issue #118): its definition, its place in the team and its
process-metrics records.

It reviews the `architect`'s proposal right after the Architect. Issue #144 generated the `architect-reviewer` from the
`architect` for this step and issue #157 retired the `architecture-reviewer` it replaced, so these tests follow the
`architect-reviewer`. Like the `architect`, it is known to the process-metrics role vocabulary with the verdict `none`,
and it neither estimates nor records findings: those belong to the roles that review a diff. The former name stays
valid in the records written before.
"""

from __future__ import annotations

import json
import re
import sys
import unittest

from process_metrics_support import EXTRACTOR_DIR, REPO_ROOT

sys.path.insert(0, str(EXTRACTOR_DIR))
sys.path.insert(0, str(REPO_ROOT / "benchmark"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_targets  # noqa: E402
import pm_records  # noqa: E402
from bench import isolate  # noqa: E402

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None

# Issue #144 (AC29): the `architect-reviewer`, generated from the `architect`, takes this step with the skill; issue
# #157 retired the `architecture-reviewer`.
ROLE = "architect-reviewer"
FORMER = "architecture-reviewer"
# Issue #143: the checks, findings and verdicts moved to the review skill the agent follows.
SKILL = REPO_ROOT / "core/skills/architecture-review/SKILL.md"
CLAUDE = REPO_ROOT / f"dist/claude/agents/{ROLE}.md"
CODEX = REPO_ROOT / f"dist/codex/agents/{ROLE}.toml"
INSTRUCTIONS = REPO_ROOT / "core/instructions.md"
GENERATED_INSTRUCTIONS = (REPO_ROOT / "dist/claude/CLAUDE.md", REPO_ROOT / "dist/codex/AGENTS.md")
PLACEMENT = (
    "Whenever it runs, the `architect-reviewer` agent then reviews the proposal, read-only, with the `architecture-review`"
    " skill, given the proposal and its context but not the requester's opinion, and returns numbered findings with a"
    " verdict (approved, approved with reservations or redo); material findings go back to the `architect` before the"
    " decision goes to the owner."
)


def read(path) -> str:
    return path.read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


def section(text: str, heading: str) -> str:
    start = text.index(heading)
    following = text.find("\n## ", start + len(heading))

    return text[start : following if following != -1 else len(text)]


def team_steps(instructions: str) -> dict[str, str]:
    """The numbered steps of the team, by their bold name."""
    return dict(re.findall(r"^\d+\. \*\*([^*]+)\*\*: (.*)$", instructions, re.MULTILINE))


def record(**fields: object) -> str:
    return json.dumps(fields, separators=(",", ":"))


def invocation(verdict: str, role: str = ROLE) -> str:
    return record(rec="invocation", role=role, cycle=1, verdict=verdict, checks_run=0, checks_blocked=0,
                  dev_by_main=False)


def definition() -> str:
    """The neutral definition of the `architect-reviewer`, as scripts/build_targets.py composes it."""
    agents = {path.name: read(path) for path in sorted((REPO_ROOT / "core/agents").glob("*.md"))}

    return build_targets.paired_reviewers(REPO_ROOT, agents)[f"{ROLE}.md"][1]


class DefinitionTests(unittest.TestCase):
    """AC1 and AC2: a read-only reviewer of the proposal, with its checks, findings and verdicts."""

    def setUp(self) -> None:
        self.text = definition()
        self.skill = read(SKILL)

    def test_ac1_is_a_read_only_agent_named_after_its_file(self) -> None:
        frontmatter = self.text.split("---\n")[1]

        self.assertIn(f"name: {ROLE}\n", frontmatter)
        self.assertIn("read_only: true\n", frontmatter)
        self.assertIn("Read-only review.", section(self.text, "## Limits"))
        self.assertFalse((REPO_ROOT / f"core/agents/{ROLE}.md").exists())
        self.assertFalse((REPO_ROOT / f"core/agents/{FORMER}.md").exists())

    def test_ac1_reviews_the_proposal_without_the_requesters_opinion(self) -> None:
        how = flat(section(self.text, "## How to work"))

        self.assertIn("review of an architecture proposal from the `architect`", flat(self.text.split("---\n")[1]))
        self.assertIn("for a proposal, the proposal, the objective, the acceptance criteria, the decision to be made and its "
                      "scope", how)
        self.assertIn("the prompt should not carry the requester's or the owner's preference", how)
        self.assertIn("set it aside, say so in the report and judge only the work, the sources and the code", how)
        self.assertIn("using the `architecture-review` skill", how)

    def test_ac1_checks_every_area_of_the_criterion(self) -> None:
        checks = flat(section(self.skill, "## What to evaluate"))

        for phrase in (
            "the options compared are viable",
            "a simpler or better option is not missing",
            "agrees with the accepted decision records",
            "the architecture the code actually has",
            "contracts and data shapes at the boundaries",
            "Risks, reversibility and migration",
            "Cost and performance",
            "Slicing: each step is small, independently verifiable",
            "Review skills:",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, checks)

        # Issue #144: the review skills of the diff take the place of the specialized reviewers.
        for skill in ("secure-code-review", "privacy-review", "db-review", "api-review", "performance-review", "ux-review"):
            with self.subTest(skill=skill):
                self.assertIn(f"`{skill}`", checks)

    def test_ac2_findings_are_numbered_with_severity_excerpt_and_fix(self) -> None:
        output = flat(section(self.skill, "## Output"))

        self.assertIn("numbered (F1, F2, ...) and ordered by severity (critical, high, medium, low)", output)
        self.assertIn("the excerpt of the proposal it concerns, quoted", output)
        self.assertIn("the suggested fix", output)

    def test_ac2_verdict_is_one_of_three(self) -> None:
        verdict = flat(section(self.skill, "## Output").split("**Verdict:**")[1])

        self.assertIn("one of *approved*", verdict)
        self.assertIn("*approved with reservations*", verdict)
        self.assertIn("*redo*", verdict)
        self.assertIn("Material findings go back to the `architect` before the decision goes to the owner.", verdict)


class GeneratedAgentTests(unittest.TestCase):
    """AC4: generated for Claude Code and Codex like every other role, read-only on both."""

    def test_ac4_claude_agent_blocks_writes(self) -> None:
        frontmatter = read(CLAUDE).split("---\n")[1]

        self.assertIn(f"name: {ROLE}\n", frontmatter)
        self.assertIn("disallowedTools: Write, Edit\n", frontmatter)
        self.assertNotIn("read_only", frontmatter)

    def test_ac4_codex_agent_is_read_only_by_instruction(self) -> None:
        if tomllib is None:
            self.skipTest("tomllib needs Python 3.11+")

        agent = tomllib.loads(read(CODEX))

        self.assertEqual(agent["name"], ROLE)
        self.assertIn("This role is read-only, and Codex does not enforce it", agent["developer_instructions"])
        self.assertIn("# Architect reviewer", agent["developer_instructions"])

    def test_ac5_both_agents_are_managed_items(self) -> None:
        common = read(REPO_ROOT / "scripts/lib/common.sh")

        self.assertIn(f'"dist/claude/agents/{ROLE}.md|.claude/agents/{ROLE}.md|claude"', common)
        self.assertIn(f'"dist/codex/agents/{ROLE}.toml|.codex/agents/{ROLE}.toml|codex"', common)
        # Issue #157: the agents of the former name are retired items of both targets, with no generated file left.
        self.assertIn(f'"dist/claude/agents/{FORMER}.md|.claude/agents/{FORMER}.md"', common)
        self.assertIn(f'"dist/codex/agents/{FORMER}.toml|.codex/agents/{FORMER}.toml"', common)
        self.assertNotIn(f"|.claude/agents/{FORMER}.md|claude", common)
        self.assertNotIn(f"|.codex/agents/{FORMER}.toml|codex", common)
        self.assertFalse((REPO_ROOT / f"dist/claude/agents/{FORMER}.md").exists())
        self.assertFalse((REPO_ROOT / f"dist/codex/agents/{FORMER}.toml").exists())


class PlacementTests(unittest.TestCase):
    """AC3: right after the Architect, whenever it runs, before the decision goes to the owner."""

    def test_ac3_runs_inside_the_architect_step_before_its_questions_go_to_the_user(self) -> None:
        steps = team_steps(read(INSTRUCTIONS))
        architect = steps["Architect"]

        self.assertEqual(list(steps)[1:3], ["Architect", "UX designer"])
        self.assertIn(PLACEMENT, architect)
        self.assertLess(architect.index(PLACEMENT), architect.index("The blocking questions of both are handled as for the Analyst"))
        self.assertLess(architect.index("skip it for changes that follow the existing architecture"),
                        architect.index(PLACEMENT))

        for name, step in steps.items():
            with self.subTest(step=name):
                self.assertNotIn(FORMER, step)

                if name != "Architect":
                    self.assertNotIn(ROLE, step)

    def test_ac3_runs_in_a_fresh_context_and_is_a_global_agent(self) -> None:
        instructions = read(INSTRUCTIONS)

        # Issue #141: every role runs in a fresh context, and the agent list keeps the names only.
        self.assertIn("Every role runs in its own fresh context.", instructions)
        self.assertRegex(instructions, rf"- Global skills: [^\n]*Global agents: [^\n]*`architect`, `{ROLE}`, ")
        self.assertNotIn(f"`{FORMER}`", instructions)

    def test_ac3_ac4_generated_instructions_carry_the_placement(self) -> None:
        for path in GENERATED_INSTRUCTIONS:
            with self.subTest(path=path.name):
                self.assertIn(PLACEMENT, read(path))


class ProcessMetricsTests(unittest.TestCase):
    """AC6: known to the role vocabulary with the verdict `none`, outside the estimators and the finding roles."""

    def test_ac6_invocation_is_accepted_only_with_the_verdict_none(self) -> None:
        # The former name keeps its records valid on reading (issue #157).
        for role in (ROLE, FORMER):
            with self.subTest(role=role):
                self.assertTrue(pm_records.parse_line(invocation("none", role)).valid)

                for verdict in ("findings", "no_findings", "complete", "ready"):
                    self.assertFalse(pm_records.parse_line(invocation(verdict, role)).valid)

    def test_ac6_finding_and_estimate_lines_are_rejected(self) -> None:
        lines = {
            "finding": record(rec="finding", role=ROLE, cycle=1, id="F1", kind="improvement", severity="low",
                              test_bug=False),
            "estimate": record(rec="estimate", role=ROLE, estimate_min=10, estimate_usd_eq=1, estimate_tokens=1000),
            "estimate_blocked": record(rec="estimate_blocked", role=ROLE, blocked_reason="missing_context"),
        }

        for name, line in lines.items():
            with self.subTest(record=name):
                self.assertFalse(pm_records.parse_line(line).valid)

    def test_ac6_kept_outside_every_role_list_like_the_architect(self) -> None:
        for name in ("REVIEWER_ROLES", "FINDING_ROLES", "ESTIMATORS"):
            with self.subTest(role_list=name):
                self.assertNotIn(ROLE, getattr(pm_records, name))
                self.assertNotIn("architect", getattr(pm_records, name))

        self.assertNotIn(ROLE, pm_records.VERDICTS)
        self.assertIn(ROLE, pm_records.VOCABULARIES["role"])
        self.assertIn(FORMER, pm_records.VOCABULARIES["role"])

    def test_ac6_the_skill_limits_finding_lines_to_the_roles_the_reference_allows(self) -> None:
        skill = flat(read(REPO_ROOT / "core/skills/process-metrics/SKILL.md"))

        self.assertIn("for `qa` or a reviewer role that the reference allows in `finding` records, one `finding` line",
                      skill)

    def test_ac6_the_agent_names_the_instrument_only_in_the_pointer_the_benchmark_removes(self) -> None:
        # The benchmark removes the instrument from the agents in POINTER_AGENTS and fails closed on any other mention;
        # the generated reviewer takes the estimation pointer of the review part (issue #144).
        text = read(CLAUDE)

        self.assertIn(ROLE, isolate.POINTER_AGENTS)
        self.assertEqual(len(isolate.POINTER.findall(text)), 1)
        self.assertIsNone(isolate.INSTRUMENT_TOKEN.search(isolate.POINTER.sub("", text)))


if __name__ == "__main__":
    unittest.main()
