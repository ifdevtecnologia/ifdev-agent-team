"""Tests of the phase lines (issue #112, decision record 0009, amendment of 2026-12-06): the settings grammar and check,
the phase states of `plan` with its --story-points and estimate, the phase map, and the texts that make the main agent
apply them. The settings and the engine run in this process with temporary homes and synthetic files; no AI is ever
started."""

from __future__ import annotations

import json
import re
import sys
import unittest
from typing import Any

from second_ai_support import REPO_ROOT, EngineTestCase
from test_toolkit_settings import HEAD, NOT_USED, CommandTestCase, found

sys.path.insert(0, str(REPO_ROOT / "process-metrics"))
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import pm_records  # noqa: E402
import sa_phases  # noqa: E402
import ts_schema  # noqa: E402
import validate  # noqa: E402
from ts_schema import AIReference, Message  # noqa: E402

# A full model id, as a user may write it: valid in the file, never converted.
FULL_ID = "synthetic-model-9b"
ALIASES = ("sonnet", "opus", "haiku", "fable")
# AC8, as the owner approved it.
# Issue #144 (AC42): the `architect-reviewer` and the `dev-reviewer` join their phases; issue #157 retires the reviewer
# family they replace.
PHASE_MAP = {
    "Analysis": ("po", "metrics-analyst", "analyst"),
    "Architecture": ("architect", "architect-reviewer"),
    "Design": ("ux", "designer"),
    "Implementation": ("debugger", "dev", "devops", "tech-writer"),
    "Review": ("dev-reviewer", "ux-reviewer"),
    "Testing": ("qa",),
}
AUTO_EFFORTS = {1: "medium", 2: "medium", 3: "medium", 5: "high", 8: "high", 13: "xhigh"}
APPLIED = "applied when Claude conducts; with another AI conducting, the main agent asks first"
APPLIED_AUTO = ("applied when Claude conducts; the effort follows the task's estimate; with another AI conducting, the main "
                "agent asks first")
NOT_ALIAS = "model not supported by Claude Code, which accepts sonnet, opus, haiku or fable; the main agent asks first"
# Issue #136.
CODEX_APPLIED = "applied when Codex conducts; with another AI conducting, the main agent asks first"
CODEX_APPLIED_AUTO = ("applied when Codex conducts; the effort follows the task's estimate; with another AI conducting, the "
                      "main agent asks first")
# Model slugs of an account's catalog, as a user may write them: none is ever checked or converted.
CODEX_SLUGS = ("codex-model-name", "Opus", "sonnet", FULL_ID, "vendor/model:1.5-preview", "x")
STORY_POINTS_USAGE = "error: the story points must be 1, 2, 3, 5, 8 or 13\n"


def read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


class PhaseLineGrammarTests(unittest.TestCase):
    """AC1 to AC4, on the file text."""

    def test_a_claude_phase_takes_an_alias_a_full_id_an_effort_or_auto(self) -> None:
        for line in ("- Architecture: Claude, model `opus`, effort `high`", "- Review: Claude, effort `auto`",
                     f"- Testing: Claude, model `{FULL_ID}`, effort `auto`", "- Design: Claude, model `haiku`",
                     "- Analysis: Codex, effort `auto`"):
            with self.subTest(line=line):
                self.assertEqual(found(f"{HEAD}## Phases\n{line}\n"), [])

    def test_auto_is_refused_on_every_second_validation_line(self) -> None:
        # AC3
        for name in ts_schema.SECOND_VALIDATIONS:
            for box in ("x", " "):
                with self.subTest(name=name, box=box):
                    self.assertEqual(found(f"{HEAD}## Second validation\n- [{box}] {name}: Codex, effort `auto`\n"),
                                     [(6, Message.AUTO_EFFORT)])

        self.assertEqual(found(f"{HEAD}## Second validation\n- [x] Design: Codex, effort `auto`\n"),
                         [(6, Message.UNKNOWN_SECOND), (6, Message.AUTO_EFFORT)])

    def test_other_efforts_are_still_checked_exactly(self) -> None:
        for effort in ("Auto", "AUTO", "ultra", "auto "):
            with self.subTest(effort=effort):
                problems = found(f"{HEAD}## Phases\n- Review: Claude, effort `{effort}`\n")
                self.assertEqual(problems, [(6, Message.EFFORT)])


class PhaseLineCheckTests(CommandTestCase):
    """AC1, AC2, AC4, AC5 and AC6, on the check's output."""

    def phases_output(self, *lines: str) -> str:
        self.write(f"{HEAD}## Phases\n" + "".join(f"{line}\n" for line in lines))

        return self.check(0)

    def test_a_claude_phase_with_an_alias_is_applied_when_claude_conducts(self) -> None:
        # AC1
        output = self.phases_output("- Architecture: Claude, model `opus`, effort `high`")

        self.assertIn(f"\n- Architecture: Claude, model opus, effort high ({APPLIED})\n", output)
        line = next(line for line in output.splitlines() if line.startswith("- Architecture:"))
        self.assertNotIn("not supported yet", line)

        for alias in ALIASES:
            with self.subTest(alias=alias):
                self.assertIn(f"\n- Design: Claude, model {alias} ({APPLIED})\n",
                              self.phases_output(f"- Design: Claude, model `{alias}`"))

        self.assertIn(f"\n- Testing: Claude, effort low ({APPLIED})\n", self.phases_output("- Testing: Claude, effort `low`"))

    def test_the_effort_auto_follows_the_task_estimate(self) -> None:
        # AC2
        output = self.phases_output("- Review: Claude, model `sonnet`, effort `auto`", "- Testing: Codex, effort `auto`")

        self.assertIn(f"\n- Review: Claude, model sonnet, effort auto ({APPLIED_AUTO})\n", output)
        # Issue #136: a Codex line applies when Codex conducts.
        self.assertIn(f"\n- Testing: Codex, effort auto ({CODEX_APPLIED_AUTO})\n", output)

    def test_auto_on_a_second_validation_line_refuses_the_file(self) -> None:
        # AC3
        self.write(f"{HEAD}## Second validation\n- [x] Review: Codex, effort `auto`\n")

        self.assertEqual(self.check(1), f"{NOT_USED}\nline 6: the effort auto is only for a phase\n")

    def test_a_full_model_id_is_reported_and_never_converted(self) -> None:
        # AC4
        output = self.phases_output(f"- Architecture: Claude, model `{FULL_ID}`, effort `high`",
                                    "- Implementation: Claude, model `Opus`")

        self.assertIn(f"\n- Architecture: Claude, model {FULL_ID}, effort high ({NOT_ALIAS})\n", output)
        # The aliases are compared byte-exact.
        self.assertIn(f"\n- Implementation: Claude, model Opus ({NOT_ALIAS})\n", output)

    def test_a_phase_without_a_line_or_with_only_the_ai_is_unchanged(self) -> None:
        # AC5
        output = self.phases_output("- Implementation: Claude", "- Testing: Codex")

        self.assertIn("\n- Analysis: the principal AI\n", output)
        self.assertIn("\n- Implementation: Claude (runs only when this AI conducts; with another AI conducting, not supported "
                      "yet)\n", output)
        # A Review or Architecture line that names Codex is #113's (PhaseInAnotherAICheckTests).
        self.assertIn("\n- Testing: Codex (runs only when this AI conducts; with another AI conducting, not supported yet)\n",
                      output)

    def test_the_header_no_longer_says_a_claude_phase_is_unsupported(self) -> None:
        # AC6
        output = flat(self.phases_output())

        self.assertNotIn("a model or an effort for a phase is not supported yet", output)
        # #113 AC6: another AI for Review and Architecture runs with Claude conducting.
        # Issue #136: a phase's model and effort also apply with Codex conducting.
        self.assertIn("The second validations of Architecture, Review and Testing, another AI for the Review and "
                      "Architecture phases when Claude conducts, and a phase's model and effort when Claude or Codex "
                      "conducts, change a session; another AI for the other phases, or for any phase with Codex conducting, "
                      "is not supported yet", output)
        self.assertNotIn("a phase with Codex conducting, is not supported yet", output)


class PhaseEngineTests(unittest.TestCase):
    """AC8, AC22 and the states of sa_phases, without the engine's command."""

    def test_the_phase_map_is_the_approved_one_and_covers_every_agent_once(self) -> None:
        # AC8: a new agent without a phase, or in two, fails here.
        self.assertEqual(sa_phases.PHASE_ROLES, PHASE_MAP)
        self.assertEqual(tuple(sa_phases.PHASE_ROLES), ts_schema.PHASES)
        roles = [role for phase in sa_phases.PHASE_ROLES.values() for role in phase]
        # Issue #144: the generated agents, since a paired reviewer has no source in core/agents.
        agents = sorted(path.stem for path in (REPO_ROOT / "dist/claude/agents").glob("*.md"))

        self.assertEqual(sorted(roles), agents)
        self.assertEqual(sorted(roles), sorted(validate.GENERATED_ROLES))
        self.assertEqual(len(roles), len(set(roles)))

    def test_auto_effort_at_every_value_and_boundary(self) -> None:
        # AC22: below, at and above each boundary (3/5 and 8/13) of the owner's table (issue #140).
        self.assertEqual(sa_phases.STORY_POINTS, tuple(AUTO_EFFORTS))
        self.assertEqual({points: sa_phases.auto_effort(points) for points in sa_phases.STORY_POINTS}, AUTO_EFFORTS)
        self.assertEqual(sa_phases.estimate(8), {"story_points": 8, "auto_effort": "high"})
        self.assertIsNone(sa_phases.estimate(None))

    def test_the_scale_is_the_one_of_the_records(self) -> None:
        self.assertEqual(sa_phases.STORY_POINTS, pm_records.STORY_POINTS)

    def test_each_state_of_a_phase(self) -> None:
        cases = (
            (None, "Claude", {"state": "principal", "ai": None}),
            (AIReference("Claude", None, None), "Claude", {"state": "principal", "ai": "claude"}),
            (AIReference("Codex", None, "low"), "Claude",
             {"state": "not_supported_yet", "ai": "codex", "model": None, "effort": "low"}),
            (AIReference("Claude", "opus", "auto"), "Codex",
             {"state": "not_supported_yet", "ai": "claude", "model": "opus", "effort": "auto"}),
            # Issue #136: Codex applies its own line, with any model.
            (AIReference("Codex", "codex-model-name", "high"), "Codex",
             {"state": "applied", "ai": "codex", "model": "codex-model-name", "effort": "high", "applied_effort": "high",
              "effort_basis": "fixed", "roles": ["qa"]}),
            (AIReference("Codex", None, None), "Codex", {"state": "principal", "ai": "codex"}),
            (AIReference("Codex", "m", None), "Cursor",
             {"state": "not_supported_yet", "ai": "codex", "model": "m", "effort": None}),
            (AIReference("Claude", "Opus", "high"), "Claude",
             {"state": "not_supported", "reason": "model_not_alias", "ai": "claude", "model": "Opus", "effort": "high",
              "roles": ["qa"]}),
            (AIReference("Claude", "haiku", None), "Claude",
             {"state": "applied", "ai": "claude", "model": "haiku", "effort": None, "applied_effort": None,
              "effort_basis": None, "roles": ["qa"]}),
        )

        for reference, conductor, expected in cases:
            with self.subTest(reference=reference, conductor=conductor):
                self.assertEqual(sa_phases.entry("Testing", reference, conductor, 5), expected)

        self.assertEqual(sa_phases.PHASE_REASONS, ("model_not_alias",))


class PhasePlanTestCase(EngineTestCase):
    def write_phases(self, *lines: str) -> None:
        phases = "".join(f"{line}\n" for line in lines)
        self.write_settings(self.settings_text().replace("## Second validation", f"## Phases\n{phases}\n## Second validation"))

    def phases(self, *extra: str, conductor: str = "claude", **options: Any) -> dict[str, Any]:
        status, output, errors = self.call("plan", "--conductor", conductor, "--repo", str(self.repo), *extra, **options)
        self.assertEqual((status, errors), (0, ""), output)

        return json.loads(output)


class PhasePlanTests(PhasePlanTestCase):
    """AC7, AC9 to AC12, AC21, AC22 and AC25: the phases and the estimate of `plan`."""

    def test_an_alias_and_an_effort_are_applied_to_the_roles_of_the_phase(self) -> None:
        # AC7
        self.write_phases("- Architecture: Claude, model `opus`, effort `high`", "- Testing: Claude, effort `low`")
        plan = self.phases()

        self.assertEqual(plan["phases"]["Architecture"], {
            "state": "applied", "ai": "claude", "model": "opus", "effort": "high", "applied_effort": "high",
            "effort_basis": "fixed", "roles": ["architect", "architect-reviewer"]})
        self.assertEqual(plan["phases"]["Testing"], {
            "state": "applied", "ai": "claude", "model": None, "effort": "low", "applied_effort": "low",
            "effort_basis": "fixed", "roles": ["qa"]})
        self.assertEqual(plan["phases"]["Design"], {"state": "principal", "ai": None})
        self.assertIsNone(plan["estimate"])

    def test_every_phase_lists_its_roles_in_map_order(self) -> None:
        # AC8
        self.write_phases(*(f"- {phase}: Claude, model `sonnet`" for phase in ts_schema.PHASES))
        phases = self.phases()["phases"]

        self.assertEqual({phase: tuple(entry["roles"]) for phase, entry in phases.items()}, PHASE_MAP)

    def test_a_full_id_is_not_supported_even_with_a_valid_effort(self) -> None:
        # AC9
        self.write_phases(f"- Review: Claude, model `{FULL_ID}`, effort `medium`")

        self.assertEqual(self.phases("--story-points", "8")["phases"]["Review"], {
            "state": "not_supported", "reason": "model_not_alias", "ai": "claude", "model": FULL_ID, "effort": "medium",
            "roles": list(PHASE_MAP["Review"])})

    def test_another_ai_or_another_conductor_stays_not_supported_yet(self) -> None:
        # AC10
        self.write_phases("- Design: Codex, model `codex-model-name`", "- Testing: Claude, model `opus`, effort `high`")

        self.assertEqual(self.phases()["phases"]["Design"],
                         {"state": "not_supported_yet", "ai": "codex", "model": "codex-model-name", "effort": None})
        self.assertEqual(self.phases(conductor="codex")["phases"]["Testing"],
                         {"state": "not_supported_yet", "ai": "claude", "model": "opus", "effort": "high"})

    def test_auto_without_story_points_passes_no_effort(self) -> None:
        # AC11, AC23
        self.write_phases("- Implementation: Claude, model `opus`, effort `auto`")
        entry = self.phases()["phases"]["Implementation"]

        self.assertEqual((entry["effort"], entry["applied_effort"], entry["effort_basis"]), ("auto", None, "no_estimate"))

    def test_auto_follows_the_story_points_and_a_fixed_effort_never_does(self) -> None:
        # AC21, AC22, AC25
        self.write_phases("- Implementation: Claude, effort `auto`", "- Review: Claude, effort `low`")

        for points, effort in AUTO_EFFORTS.items():
            with self.subTest(points=points):
                plan = self.phases("--story-points", str(points))

                self.assertEqual(plan["estimate"], {"story_points": points, "auto_effort": effort})
                implementation = plan["phases"]["Implementation"]
                self.assertEqual((implementation["applied_effort"], implementation["effort_basis"]), (effort, "estimate"))
                review = plan["phases"]["Review"]
                self.assertEqual((review["applied_effort"], review["effort_basis"]), ("low", "fixed"))

    def test_an_unusable_file_applies_no_phase_and_the_estimate_still_follows_the_argument(self) -> None:
        # AC12, F2a
        self.write_phases("- Testing: Claude, model `opus`, effort `auto`")
        nested = {**self.env, "IFDEV_SECOND_AI": "1"}
        cases = {"nested": {"env": nested}, "settings_invalid": {}, "no_file": {}}

        for state, options in cases.items():
            with self.subTest(state=state):
                if state == "settings_invalid":
                    self.write_settings("invalid\n")
                elif state == "no_file":
                    (self.home / ".config/ifdev-agent-team/config.md").unlink()

                plan = self.phases("--story-points", "3", **options)

                self.assertEqual((plan["settings"], plan["phases"]), (state, None))
                self.assertEqual(plan["estimate"], {"story_points": 3, "auto_effort": "medium"})
                self.assertIsNone(self.phases(**options)["estimate"])

    def test_story_points_outside_the_scale_are_a_usage_error_that_repeats_nothing(self) -> None:
        for value in ("0", "4", "21", "05", "5.0", "-3", "", " 5", "73914"):
            with self.subTest(value=value):
                status, output, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo),
                                                   "--story-points", value)

                self.assertEqual((status, output), (2, ""))
                self.assertTrue(errors.startswith(STORY_POINTS_USAGE), errors)

        status, _, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo), "--story-points", "73914")
        self.assertNotIn("73914", errors)
        status, _, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo), "--story-points", "3",
                                      "--story-points", "5")
        self.assertEqual(status, 2)
        self.assertTrue(errors.startswith("error: missing or unknown arguments\n"), errors)

    def test_only_plan_takes_story_points(self) -> None:
        status, _, errors = self.call("run", "--kind", "review", "--conductor", "claude", "--repo", str(self.repo),
                                      "--base", self.base, "--brief", str(self.brief), "--story-points", "3")

        self.assertEqual(status, 2)
        self.assertTrue(errors.startswith("error: missing or unknown arguments\n"), errors)
        self.assert_nothing_started()


class CodexPhaseRegistryTests(unittest.TestCase):
    """Issue #136: the registry says, explicitly, that Codex applies a phase with any model, never checked offline."""

    def test_each_ai_says_whether_and_with_which_models_it_applies_a_phase(self) -> None:
        claude, codex = ts_schema.KNOWN_AIS["Claude"], ts_schema.KNOWN_AIS["Codex"]

        self.assertTrue(claude.applies_phases())
        self.assertFalse(claude.any_phase_model)
        self.assertTrue(codex.applies_phases())
        self.assertTrue(codex.any_phase_model)
        # Any model is not an empty list read as "cannot apply yet".
        self.assertEqual(codex.phase_models, ())

        for name in ("Cursor", "Antigravity"):
            with self.subTest(name=name):
                self.assertFalse(ts_schema.KNOWN_AIS[name].applies_phases())

    def test_only_a_closed_list_refuses_a_model(self) -> None:
        claude, codex = ts_schema.KNOWN_AIS["Claude"], ts_schema.KNOWN_AIS["Codex"]

        for model in CODEX_SLUGS:
            with self.subTest(model=model):
                self.assertFalse(codex.refuses_phase_model(model))
                self.assertEqual(claude.refuses_phase_model(model), model not in ALIASES)

        for ai in (claude, codex):
            self.assertFalse(ai.refuses_phase_model(None))


class CodexPhaseCheckTests(CommandTestCase):
    """Issue #136, AC11 and AC12: what the check says of a Codex phase line."""

    def phase_lines(self, *lines: str) -> list[str]:
        self.write(f"{HEAD}## Phases\n" + "".join(f"{line}\n" for line in lines))

        return self.check(0).split("Phases (the principal AI is the one that conducts the session):\n", 1)[1] \
            .split("\n\n", 1)[0].splitlines()

    def test_a_codex_line_with_a_model_or_an_effort_is_applied_when_codex_conducts(self) -> None:
        lines = self.phase_lines("- Analysis: Codex, model `vendor/model:1.5-preview`, effort `high`",
                                 "- Design: Codex, model `Opus`", "- Implementation: Codex, effort `minimal`",
                                 "- Testing: Codex, effort `auto`")

        self.assertEqual(lines, [
            f"- Analysis: Codex, model vendor/model:1.5-preview, effort high ({CODEX_APPLIED})",
            "- Architecture: the principal AI",
            # Never compared with Claude's aliases.
            f"- Design: Codex, model Opus ({CODEX_APPLIED})",
            # AC12: every effort of the registry stays valid; only the call knows the model's.
            f"- Implementation: Codex, effort minimal ({CODEX_APPLIED})",
            "- Review: the principal AI",
            f"- Testing: Codex, effort auto ({CODEX_APPLIED_AUTO})",
        ])
        self.assertNotIn("not supported", "\n".join(lines))

    def test_review_and_architecture_lines_say_both_conductors(self) -> None:
        lines = self.phase_lines("- Architecture: Codex, effort `high`", "- Review: Codex, model `codex-model-name`")

        self.assertIn("- Architecture: Codex, effort high (runs the roles in place of the main AI's when Claude conducts, in "
                      "an allowed project, and applied when this AI conducts; otherwise the main agent asks first)", lines)
        self.assertIn("- Review: Codex, model codex-model-name (runs the roles in place of the main AI's when Claude "
                      "conducts, in an allowed project, and applied when this AI conducts; otherwise the main agent asks "
                      "first)", lines)

    def test_an_ai_only_line_and_the_claude_messages_are_unchanged(self) -> None:
        lines = self.phase_lines("- Design: Codex", "- Implementation: Claude, model `opus`",
                                 f"- Testing: Claude, model `{FULL_ID}`")

        self.assertIn("- Design: Codex (runs only when this AI conducts; with another AI conducting, not supported yet)", lines)
        self.assertIn(f"- Implementation: Claude, model opus ({APPLIED})", lines)
        self.assertIn(f"- Testing: Claude, model {FULL_ID} ({NOT_ALIAS})", lines)


class CodexPhasePlanTests(PhasePlanTestCase):
    """Issue #136, AC1 to AC6, AC12 and AC13: the phases of `plan` with Codex conducting."""

    def test_a_model_and_a_fixed_effort_are_applied_byte_exact_in_every_phase(self) -> None:
        # AC1, AC4, AC6
        for model in CODEX_SLUGS:
            with self.subTest(model=model):
                self.write_phases(*(f"- {phase}: Codex, model `{model}`, effort `high`" for phase in ts_schema.PHASES))
                phases = self.phases(conductor="codex")["phases"]

                self.assertEqual(phases, {phase: {
                    "state": "applied", "ai": "codex", "model": model, "effort": "high", "applied_effort": "high",
                    "effort_basis": "fixed", "roles": list(roles)} for phase, roles in PHASE_MAP.items()})

    def test_only_an_effort_or_only_a_model(self) -> None:
        # AC2, AC12
        self.write_phases("- Implementation: Codex, effort `minimal`", "- Testing: Codex, model `codex-model-name`")
        phases = self.phases(conductor="codex")["phases"]

        self.assertEqual(phases["Implementation"], {
            "state": "applied", "ai": "codex", "model": None, "effort": "minimal", "applied_effort": "minimal",
            "effort_basis": "fixed", "roles": list(PHASE_MAP["Implementation"])})
        self.assertEqual(phases["Testing"], {
            "state": "applied", "ai": "codex", "model": "codex-model-name", "effort": None, "applied_effort": None,
            "effort_basis": None, "roles": ["qa"]})

    def test_auto_follows_the_same_band_as_claude(self) -> None:
        # AC3
        self.write_phases("- Review: Codex, model `codex-model-name`, effort `auto`")
        entry = self.phases(conductor="codex")["phases"]["Review"]

        self.assertEqual((entry["state"], entry["effort"], entry["applied_effort"], entry["effort_basis"]),
                         ("applied", "auto", None, "no_estimate"))

        for points, effort in AUTO_EFFORTS.items():
            with self.subTest(points=points):
                entry = self.phases("--story-points", str(points), conductor="codex")["phases"]["Review"]

                self.assertEqual((entry["effort"], entry["applied_effort"], entry["effort_basis"]), ("auto", effort, "estimate"))

    def test_a_claude_line_stays_not_supported_yet(self) -> None:
        # AC5
        self.write_phases("- Design: Claude, model `opus`, effort `high`", "- Testing: Claude, effort `auto`")
        phases = self.phases("--story-points", "5", conductor="codex")["phases"]

        self.assertEqual(phases["Design"], {"state": "not_supported_yet", "ai": "claude", "model": "opus", "effort": "high"})
        self.assertEqual(phases["Testing"], {"state": "not_supported_yet", "ai": "claude", "model": None, "effort": "auto"})

    def test_review_and_architecture_naming_codex_stay_another_ai_with_claude_conducting(self) -> None:
        # AC13 (#113), AC6
        self.write_phases("- Architecture: Codex, effort `high`", "- Review: Codex, model `codex-model-name`")

        claude = self.phases()["phases"]
        codex = self.phases(conductor="codex")["phases"]

        for phase in ("Architecture", "Review"):
            with self.subTest(phase=phase):
                self.assertEqual(claude[phase]["state"], sa_phases.ANOTHER_AI)
                self.assertEqual(codex[phase]["state"], "applied")
                self.assertNotIn("readiness", codex[phase])


class PhaseInstructionTests(unittest.TestCase):
    """AC14 to AC20, AC23 to AC26 and F4, F5, F8: what makes the main agent apply the phase lines."""

    def setUp(self) -> None:
        self.skill = read("core/skills/second-ai/SKILL.md")
        self.section = flat(self.skill.split("## Phase lines (every task that starts a role)\n", 1)[1].split("\n## ", 1)[0])

    def test_the_skill_says_how_to_start_each_role(self) -> None:
        for phrase in (
            # AC14, AC20
            "Before the first role of each task, whether or not it changes executable behavior, run `plan` once",
            "at every start of one of its roles in this task, the estimators of an estimation step included, start it with `model` "
            "as its model and `applied_effort` as its effort, leaving out a null one (how the conducting tool takes them is in "
            "its adapter). Never convert or replace either",
            # AC15
            "`principal`, or a phase without an entry: pass neither",
            # AC16
            "ask the user once, before that phase, whether the conducting AI may run it as usual. A yes runs its roles with "
            "neither parameter; without an answer, that phase is not run",
            # AC17
            "A model or an effort the tool refuses when a role starts: that role does not start. Report it, and never retry "
            "with another value or without one",
            # AC18
            "its work is delegated, as always, to the `debugger`, the `dev` (or the `devops` holding the Dev role) and the `tech-writer`",
            # AC21, AC23, F5
            "every role started before it (a `debugger`, the estimators, the phases before the estimate) uses the tool's "
            "default: report \"auto: no estimate (started before the accepted estimate)\"",
            "run `plan` again with `--story-points <n>`",
            "the same for the rest of the task",
            # AC24
            "the ones accepted in this session, otherwise the first planning block of the task's local records, otherwise "
            "the earliest planning marker comment on its issue authored by the login of `gh api user --jq .login`",
            "records of another account, or story points that do not match their votes",
            # AC25
            "A fixed effort (`effort_basis` `fixed`) never changes with the estimate",
            # F8
            "report \"phase lines not applied: <reason>\". `no_file`: pass nothing and report nothing",
            # AC19
            "the phase, the requested model, its confirmation (`not confirmed` while the tool does not report the model a "
            "subagent ran), the effort and, for `auto`, the level applied and its basis",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.section)

    def test_the_skill_keeps_separate_triggers(self) -> None:
        # F4: the phase lines for every task that starts a role, the second validations as before.
        description = self.skill.split("description: ", 1)[1].split("\n", 1)[0]

        self.assertIn("Use before the first role of each task (phase lines), at the start of a task that changes executable "
                      "behavior,", description)
        self.assertIn("The second validations apply only to a task that changes executable behavior", self.skill)
        self.assertEqual(read("core/instructions.md").count("**Second validation.** At the start of a task that changes "
                                                            "executable behavior"), 1)

    def test_the_claude_adapter_triggers_the_plan_and_stays_small(self) -> None:
        adapter = read("targets/claude/adapter.md")
        sentence = ("Before the first role of each task, run the `plan` of the `second-ai` skill; at every start of a role of "
                    "a phase it reports as `applied`, pass that phase's `model` and `applied_effort` as the Agent tool's "
                    "`model` and `effort`, leaving out a null one.")

        self.assertIn(sentence, adapter)
        self.assertLess(len(adapter.encode("utf-8")), 1024)
        self.assertIn(sentence, read("dist/claude/CLAUDE.md"))
        # Issue #136: Codex's own wording stays out of the Claude text (tests/test_codex_target.py covers the Codex one).
        self.assertNotIn("reasoning_effort", read("dist/claude/CLAUDE.md"))
        self.assertNotIn("spawn_agent", read("dist/claude/CLAUDE.md"))

    def test_the_guide_documents_the_map_the_states_and_the_option(self) -> None:
        guide = read("docs/second-ai.md")
        table = guide.split("## Phase lines\n", 1)[1].split("\n## ", 1)[0]
        rows = dict(re.findall(r"(?m)^\| (\w+) \| (`.+`) \|$", table))

        self.assertEqual({phase: tuple(re.findall(r"`([a-z-]+)`", roles)) for phase, roles in rows.items()}, PHASE_MAP)

        for part in ("`model_not_alias`", "--story-points 5", "`applied_effort`", "`effort_basis`", "`no_estimate`",
                     "1, 2 or 3 `medium`, 5 or 8 `high`, 13 `xhigh`", "the effort auto is only for a phase",
                     # F5: only applied_effort reaches a tool.
                     "`effort`, the literal value of the line (it may be `auto`) or null, `applied_effort`, the only effort "
                     "ever passed to a tool"):
            with self.subTest(part=part):
                self.assertIn(part, guide)

    def test_the_decisions_and_the_changelog_record_the_change(self) -> None:
        # AC26
        decision = read("docs/decisions/0009-toolkit-settings.md")
        amendment = decision.split("**Amendment (2026-12-06, issue #112).**", 1)[1].split("### ", 1)[0]

        self.assertIn("accepted by the owner on 2026-12-06", decision)
        self.assertIn("The status of this record stays Accepted.", amendment)
        self.assertIn("`model_not_alias`", amendment)
        self.assertIn("`applied_effort`, the only effort ever passed to a tool", flat(amendment))
        metrics = read("docs/decisions/0006-process-metrics-instrument.md").split("## Amendment: story points (#112)\n", 1)[1]
        self.assertIn("- Status: Accepted (owner decisions of 2026-12-06)", metrics)
        self.assertIn("External `v1` readers must accept `points` and `story_points`", metrics)
        self.assertIn("issue #112", read("docs/decisions/0008-second-ai.md").split("## Context", 1)[0])
        unreleased = read("CHANGELOG.md").split("\n## ", 2)[1]

        for part in ("Phase lines with Claude Code conducting", "Story points in `process-metrics`"):
            with self.subTest(part=part):
                self.assertIn(part, unreleased)

    def test_the_documents_record_codex_conducting(self) -> None:
        # Issue #136, AC11 and AC14.
        guide = flat(read("docs/second-ai.md"))

        for part in (f"**A Codex phase with a model or an effort:** `{CODEX_APPLIED}`",
                     "`, and applied when this AI conducts` with one",
                     "Codex as the `model` and `reasoning_effort` of `spawn_agent`, which applies them only to a role started "
                     "with `fork_turns: \"none\"` (verified with codex-cli 0.175.0)",
                     "it is a slug of your account's catalog, Codex has no closed list of aliases, and nothing checks it "
                     "before the call",
                     "A model or an effort the tool refuses at the call means that role does not start"):
            with self.subTest(part=part):
                self.assertIn(part, guide)

        self.assertNotIn("**A Codex phase with a model or an effort:** `not supported yet`", guide)
        decision = read("docs/decisions/0009-toolkit-settings.md")
        amendment = flat(decision.split("**Amendment (2026-12-10, issue #136).**", 1)[1].split("### ", 1)[0])

        self.assertIn("**Amended by:** the amendment of 2026-12-10 (issue #136", decision.split("## Context", 1)[0])

        for part in ("a slug of the account's catalog", "codex-cli 0.175.0", "`any_phase_model`", "`reasoning_effort`",
                     "`fork_turns: \"none\"`", "never retried with another value or none", "`not confirmed`",
                     "The status of this record stays Accepted."):
            with self.subTest(part=part):
                self.assertIn(part, amendment)

        self.assertIn("(Note, issue #136:", read("docs/decisions/0010-phase-in-another-ai.md"))
        targets = read("docs/decisions/0004-tool-agnostic-targets.md")
        self.assertIn("issue #136", targets.split("## Context", 1)[0])
        self.assertIn("under 1 KB each, the Codex one under 1400 bytes since 0009's amendment of 2026-12-10", targets)
        unreleased = read("CHANGELOG.md").split("\n## ", 2)[1]
        entry = flat(unreleased.split("- Phase lines with Codex conducting:", 1)[1].split("\n- ", 1)[0])

        for part in ("`reasoning_effort` of `spawn_agent`", "codex-cli 0.175.0", "any slug of your account's catalog"):
            with self.subTest(part=part):
                self.assertIn(part, entry)

        self.assertNotIn("Codex phase lines stay `not supported yet`", flat(unreleased))
        # No managed item is added or moved, but a Codex line written earlier changes behavior: one Upgrade note, in the
        # form of note 10 for Claude.
        upgrade = flat(unreleased.split("### Upgrade", 1)[1])
        self.assertEqual(upgrade.count("#136"), 1)
        self.assertIn("A Codex phase line with a model or an effort, written before this release when it was reported as "
                      "not supported yet, now applies to every role of that phase when Codex conducts, without a new "
                      "question; remove it or change it to keep the defaults (issue #136).", upgrade)

    def test_the_example_file_shows_an_alias_and_auto(self) -> None:
        example = read("config.example.md")

        self.assertIn("<!-- - Architecture: Claude, model `opus`, effort `high` -->", example)
        self.assertIn("<!-- - Review: Claude, model `sonnet`, effort `auto` -->", example)
        # Issue #136.
        self.assertIn("With Codex conducting, a Codex phase passes any model of your account's catalog, checked only when a "
                      "role starts.", example)


if __name__ == "__main__":
    unittest.main()
