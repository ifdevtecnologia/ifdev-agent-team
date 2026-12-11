"""QA acceptance tests of the phase lines (issue #112, decision record 0009, amendment of 2026-12-06), written from the
acceptance criteria. They complement tests/test_second_ai_phases.py, which runs the settings and the engine in this
process, with the real command in its own process: a copy of the checkout with safe modes, a temporary home made the
user's home for that process only, synthetic settings files for every phase state, `check`, `plan` and
`plan --story-points`. They also prove every recommended phase-line form is accepted (AC27), the validator refusing
synthetic agent files (AC13) and the path from a recorded planning block to the effort of `auto`. No AI is started and
nothing is fetched; the user's real home and settings file are never read."""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any

from second_ai_support import OPTIONS, PYTHON, REPO_ROOT, git, safe_modes
from test_toolkit_settings import HEAD, CommandTestCase
from test_validate import ValidatorTestCase

sys.path.insert(0, str(REPO_ROOT / "process-metrics"))

import pm_reader  # noqa: E402
import ts_schema  # noqa: E402

SETTINGS = ".config/ifdev-agent-team/config.md"
ALIASES = ("sonnet", "opus", "haiku", "fable")
FULL_ID = "synthetic-full-model-id-4c"
# The real command, loaded from the copy of the checkout as `python3 -I -S -B second_ai.py` would load it, with the
# temporary home (argv[1]) as the home of the user database: the settings refuse any home that is not the user's.
HARNESS = (
    "import pwd, sys; real = pwd.getpwuid; home = sys.argv[1]; "
    "pwd.getpwuid = lambda uid: pwd.struct_passwd((*real(uid)[:5], home, real(uid)[6])); "
    "script = sys.argv[2]; sys.argv = ['second_ai.py', *sys.argv[3:]]; import importlib.util as u; "
    "s = u.spec_from_file_location('second_ai', script); m = u.module_from_spec(s); sys.modules['second_ai'] = m; "
    "s.loader.exec_module(m); sys.exit(m.process())"
)
# One synthetic file with every phase state: Analysis without a line, Architecture an alias and a fixed effort, Design an
# alias only, Implementation the effort auto only, Review a full model id, Testing another AI.
EVERY_STATE = (
    "- Architecture: Claude, model `opus`, effort `high`",
    "- Design: Claude, model `haiku`",
    "- Implementation: Claude, effort `auto`",
    f"- Review: Claude, model `{FULL_ID}`, effort `medium`",
    "- Testing: Codex, effort `low`",
)
APPLIED = "applied when Claude conducts; with another AI conducting, the main agent asks first"
APPLIED_AUTO = ("applied when Claude conducts; the effort follows the task's estimate; with another AI conducting, the main "
                "agent asks first")
NOT_ALIAS = "model not supported by Claude Code, which accepts sonnet, opus, haiku or fable; the main agent asks first"
# Issue #144: the `architect-reviewer` and the `dev-reviewer` join their phases; issue #157 retires the roles they replace.
ROLES = {
    "Analysis": ["po", "metrics-analyst", "analyst"],
    "Architecture": ["architect", "architect-reviewer"],
    "Design": ["ux", "designer"],
    "Implementation": ["debugger", "dev", "devops", "tech-writer"],
    "Review": ["dev-reviewer", "ux-reviewer"],
    "Testing": ["qa"],
}
AUTO_EFFORTS = {1: "medium", 2: "medium", 3: "medium", 5: "high", 8: "high", 13: "xhigh"}


def settings_text(*phase_lines: str, second: str = "") -> str:
    phases = "".join(f"{line}\n" for line in phase_lines)

    return f"# Toolkit settings v1\n\n## AIs\n- [x] Claude\n- [x] Codex\n\n## Phases\n{phases}{second}"


class RealCommandTestCase(unittest.TestCase):
    """A copy of the checkout the installation check accepts, a home with a private settings directory, and a
    repository with one commit; each command runs in its own process."""

    checkout: Path
    base: Path

    @classmethod
    def setUpClass(cls) -> None:
        cls.base = Path(tempfile.mkdtemp(prefix="second-ai-phases-qa-")).resolve()
        cls.checkout = cls.base / "checkout"

        for name in ("second-ai", "settings"):
            shutil.copytree(REPO_ROOT / name, cls.checkout / name, ignore=shutil.ignore_patterns("__pycache__"))

        safe_modes(cls.checkout)

    @classmethod
    def tearDownClass(cls) -> None:
        shutil.rmtree(cls.base, ignore_errors=True)

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="case-", dir=self.base)).resolve()
        self.home = self.tmp / "home"
        self.home.mkdir(mode=0o700)
        self.repo = self.tmp / "repo"
        self.repo.mkdir()
        git(self.repo, "init", "--quiet")
        (self.repo / "app.txt").write_text("synthetic\n")
        git(self.repo, "add", "app.txt")
        git(self.repo, "commit", "--quiet", "-m", "base")

    def write_settings(self, text: str) -> None:
        path = self.home / SETTINGS

        for directory in (path.parent.parent, path.parent):
            directory.mkdir(exist_ok=True)
            directory.chmod(0o700)

        path.write_text(text, encoding="utf-8")
        path.chmod(0o600)

    def command(self, *arguments: str, **environment: str) -> subprocess.CompletedProcess:
        env = {"HOME": str(self.home), "PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8", **environment}

        return subprocess.run([PYTHON, *OPTIONS, "-c", HARNESS, str(self.home), str(self.checkout / "second-ai/second_ai.py"),
                               *arguments], capture_output=True, encoding="utf-8", timeout=60, check=False, cwd=self.tmp,
                              env=env)

    def check(self, status: int) -> str:
        result = self.command("check")
        self.assertEqual((result.returncode, result.stderr), (status, ""), result.stdout)

        return result.stdout

    def plan(self, *extra: str, conductor: str = "claude", **environment: str) -> dict[str, Any]:
        result = self.command("plan", "--conductor", conductor, "--repo", str(self.repo), *extra, **environment)
        self.assertEqual((result.returncode, result.stderr), (0, ""), result.stdout)
        self.assertEqual(result.stdout.count("\n"), 1, result.stdout)

        return json.loads(result.stdout)


class CheckInItsOwnProcessAcceptanceTests(RealCommandTestCase):
    """AC1 to AC6 through the real `check`."""

    def test_ac1_ac2_ac4_ac5_ac6_check_reports_every_phase_state_of_one_file(self) -> None:
        self.write_settings(settings_text(*EVERY_STATE))
        output = self.check(0)
        phases = output.split("Phases (the principal AI is the one that conducts the session):\n", 1)[1].split("\n\n", 1)[0]

        self.assertEqual(phases.splitlines(), [
            "- Analysis: the principal AI",
            f"- Architecture: Claude, model opus, effort high ({APPLIED})",
            f"- Design: Claude, model haiku ({APPLIED})",
            f"- Implementation: Claude, effort auto ({APPLIED_AUTO})",
            f"- Review: Claude, model {FULL_ID}, effort medium ({NOT_ALIAS})",
            # Issue #136: a Codex line applies when Codex conducts.
            "- Testing: Codex, effort low (applied when Codex conducts; with another AI conducting, the main agent asks "
            "first)",
        ])
        flat = " ".join(output.split())
        # AC6: the header no longer says a phase's model or effort is unsupported with Claude conducting.
        self.assertIn("a phase's model and effort when Claude or Codex conducts, change a session", flat)
        self.assertNotIn("a model or an effort for a phase is not supported yet", flat)

    def test_ac5_a_phase_with_only_its_ai_keeps_the_previous_output(self) -> None:
        self.write_settings(settings_text("- Implementation: Claude", "- Design: Codex"))
        output = self.check(0)

        self.assertIn("\n- Implementation: Claude (runs only when this AI conducts; with another AI conducting, not supported "
                      "yet)\n", output)
        # A Review or Architecture line naming Codex runs it in place of Claude's roles (#113).
        self.assertIn("\n- Design: Codex (runs only when this AI conducts; with another AI conducting, not supported yet)\n",
                      output)

    def test_ac3_auto_on_a_second_validation_line_makes_the_file_unusable(self) -> None:
        self.write_settings(settings_text("- Review: Claude, effort `auto`",
                                          second="\n## Second validation\n- [ ] Testing: Codex, effort `auto`\n"))
        output = self.check(1)

        self.assertIn(": not usable, so nothing in it is used\n", output)
        self.assertTrue(output.endswith(": the effort auto is only for a phase\n"), output)


class PlanInItsOwnProcessAcceptanceTests(RealCommandTestCase):
    """AC7 to AC12, AC21, AC22 and AC25 through the real `plan`."""

    def test_ac7_ac9_ac10_ac11_plan_gives_every_phase_state_of_one_file(self) -> None:
        self.write_settings(settings_text(*EVERY_STATE))
        plan = self.plan()

        self.assertEqual((plan["v"], plan["settings"], plan["estimate"]), (1, "valid", None))
        self.assertEqual(plan["phases"], {
            "Analysis": {"state": "principal", "ai": None},
            "Architecture": {"state": "applied", "ai": "claude", "model": "opus", "effort": "high", "applied_effort": "high",
                             "effort_basis": "fixed", "roles": ROLES["Architecture"]},
            "Design": {"state": "applied", "ai": "claude", "model": "haiku", "effort": None, "applied_effort": None,
                       "effort_basis": None, "roles": ROLES["Design"]},
            # AC11 and AC23: auto stays literal, and nothing is passed before the estimate.
            "Implementation": {"state": "applied", "ai": "claude", "model": None, "effort": "auto", "applied_effort": None,
                               "effort_basis": "no_estimate", "roles": ROLES["Implementation"]},
            # AC9: byte-exact, never converted, even with a valid effort.
            "Review": {"state": "not_supported", "reason": "model_not_alias", "ai": "claude", "model": FULL_ID,
                       "effort": "medium", "roles": ROLES["Review"]},
            # AC10: another AI for a phase.
            "Testing": {"state": "not_supported_yet", "ai": "codex", "model": None, "effort": "low"},
        })

    def test_ac10_with_codex_conducting_no_claude_phase_is_applied(self) -> None:
        self.write_settings(settings_text(*EVERY_STATE))
        phases = self.plan(conductor="codex")["phases"]

        self.assertEqual(phases["Analysis"], {"state": "principal", "ai": None})

        for phase in ("Architecture", "Design", "Implementation", "Review"):
            with self.subTest(phase=phase):
                self.assertEqual(phases[phase]["state"], "not_supported_yet")
                self.assertNotIn("roles", phases[phase])
                self.assertNotIn("applied_effort", phases[phase])

        # Issue #136: the Codex line is Codex's own when it conducts.
        self.assertEqual(phases["Testing"], {"state": "applied", "ai": "codex", "model": None, "effort": "low",
                                             "applied_effort": "low", "effort_basis": "fixed", "roles": ROLES["Testing"]})

    def test_ac8_every_phase_lists_the_approved_roles_in_order(self) -> None:
        self.write_settings(settings_text(*(f"- {phase}: Claude, model `fable`, effort `auto`" for phase in ts_schema.PHASES)))
        phases = self.plan("--story-points", "2")["phases"]

        self.assertEqual({phase: entry["roles"] for phase, entry in phases.items()}, ROLES)
        self.assertEqual({entry["applied_effort"] for entry in phases.values()}, {"medium"})

    def test_ac21_ac22_ac25_story_points_set_the_effort_of_auto_only(self) -> None:
        self.write_settings(settings_text(*EVERY_STATE))

        for points, effort in AUTO_EFFORTS.items():
            with self.subTest(points=points):
                plan = self.plan("--story-points", str(points))

                self.assertEqual(plan["estimate"], {"story_points": points, "auto_effort": effort})
                implementation = plan["phases"]["Implementation"]
                self.assertEqual((implementation["effort"], implementation["applied_effort"], implementation["effort_basis"]),
                                 ("auto", effort, "estimate"))
                # AC25: a fixed effort never follows the estimate; the other states never gain an effort.
                architecture = plan["phases"]["Architecture"]
                self.assertEqual((architecture["applied_effort"], architecture["effort_basis"]), ("high", "fixed"))
                self.assertNotIn("applied_effort", plan["phases"]["Review"])
                self.assertIsNone(plan["phases"]["Design"]["applied_effort"])

    def test_ac12_an_unusable_or_missing_file_or_a_nested_run_applies_no_phase(self) -> None:
        cases = {
            "settings_invalid": (lambda: self.write_settings("not a settings file\n"), {}),
            "nested": (lambda: self.write_settings(settings_text(*EVERY_STATE)), {"IFDEV_SECOND_AI": "1"}),
            "no_file": (lambda: (self.home / SETTINGS).unlink(missing_ok=True), {}),
        }

        for state, (prepare, environment) in cases.items():
            with self.subTest(state=state):
                prepare()
                plan = self.plan("--story-points", "13", **environment)

                self.assertEqual((plan["settings"], plan["phases"]), (state, None))
                # F2a: the estimate is a function of the argument only.
                self.assertEqual(plan["estimate"], {"story_points": 13, "auto_effort": "xhigh"})
                self.assertNotIn("applied", json.dumps(plan))
                self.assertIsNone(self.plan(**environment)["estimate"])

    def test_story_points_outside_the_scale_are_refused_by_the_process(self) -> None:
        self.write_settings(settings_text(*EVERY_STATE))

        for value in ("0", "4", "21", "+5", "5 ", "\u0665", "\uff15", "8\u200b", "fable"):
            with self.subTest(value=value.encode("unicode_escape").decode()):
                result = self.command("plan", "--conductor", "claude", "--repo", str(self.repo), "--story-points", value)

                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertTrue(result.stderr.startswith("error: the story points must be 1, 2, 3, 5, 8 or 13\n"),
                                result.stderr)

                if not value.strip().isascii() or value.isalpha():
                    self.assertNotIn(value.strip(), result.stderr)

        result = self.command("plan", "--conductor", "claude", "--repo", str(self.repo), "--story-points")
        self.assertEqual((result.returncode, result.stdout), (2, ""))


class RecordedStoryPointsToEffortAcceptanceTests(RealCommandTestCase):
    """AC21, AC23 and AC24 end to end: the story points the reader accepts from a local planning block are the ones
    the main agent passes to `plan`, and a block without accepted story points leaves `auto` without an estimate."""

    @staticmethod
    def recorded(*lines: dict[str, Any]) -> int | None:
        text = "".join(json.dumps(line, separators=(",", ":")) + "\n" for line in lines)

        return pm_reader.story_points(pm_reader.read_blocks(pm_reader.local_blocks(text)))

    def effort_of(self, story_points: int | None) -> tuple[str | None, str]:
        extra = () if story_points is None else ("--story-points", str(story_points))
        entry = self.plan(*extra)["phases"]["Implementation"]

        return entry["applied_effort"], entry["effort_basis"]

    def test_ac21_ac24_the_planning_block_decides_the_effort_or_leaves_none(self) -> None:
        self.write_settings(settings_text("- Implementation: Claude, model `sonnet`, effort `auto`"))
        head = {"rec": "block", "kind": "planning", "requested_by": "po"}
        estimates = [{"rec": "estimate", "role": role, "estimate_min": 20, "estimate_usd_eq": 1, "estimate_tokens": 40000}
                     for role in ("dev", "dev-reviewer", "qa")]
        votes = [{"rec": "points", "role": role, "points": points} for role, points in (("dev", 8), ("dev-reviewer", 8), ("qa", 5))]
        cases = {
            "the median of the votes": ([*votes, {"rec": "story_points", "points": 8, "basis": "median"}], ("high", "estimate")),
            # AC24: story points the votes do not allow are ignored.
            "story points the votes do not allow": ([*votes, {"rec": "story_points", "points": 3, "basis": "median"}],
                                                    (None, "no_estimate")),
            # A tie the architect could not break: no story points, so the tool's default.
            "a tie that could not be broken": ([{"rec": "points", "role": "dev", "points": 3},
                                                {"rec": "points", "role": "qa", "points": 5},
                                                {"rec": "points", "role": "architect", "points": 3}, *votes[1:2]],
                                               (None, "no_estimate")),
            # A planning block written before story points existed.
            "a block without votes": ([], (None, "no_estimate")),
        }

        for name, (records, expected) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(self.effort_of(self.recorded(head, *estimates, *records)), expected)


class RecommendedPhaseLineFormsAcceptanceTests(CommandTestCase):
    """AC27: every form a recommended phase line can take is accepted by `check` and reported as applied."""

    def test_ac27_every_alias_and_effort_form_is_accepted_on_every_phase(self) -> None:
        efforts = (*ts_schema.KNOWN_AIS["Claude"].efforts, "auto")
        forms = [f"model `{alias}`" for alias in ALIASES]
        forms += [f"model `{alias}`, effort `{effort}`" for alias in ALIASES for effort in efforts]
        forms += [f"effort `{effort}`" for effort in efforts]

        for phase in ts_schema.PHASES:
            for form in forms:
                with self.subTest(phase=phase, form=form):
                    self.write(f"{HEAD}## Phases\n- {phase}: Claude, {form}\n")
                    status, output, errors = self.main("check")

                    self.assertEqual((status, errors), (0, ""), output)
                    line = next(text for text in output.splitlines() if text.startswith(f"- {phase}: Claude"))
                    self.assertIn("(applied when Claude conducts", line)

    def test_ac27_a_full_set_of_six_recommended_lines_is_one_valid_file(self) -> None:
        self.write(f"{HEAD}## Phases\n" + "".join(f"- {phase}: Claude, model `{ALIASES[index % 4]}`, effort `auto`\n"
                                                for index, phase in enumerate(ts_schema.PHASES)))
        status, output, errors = self.main("check")

        self.assertEqual((status, errors), (0, ""), output)
        self.assertEqual(output.count(f"({APPLIED_AUTO})"), len(ts_schema.PHASES))


class AgentFilesAcceptanceTests(ValidatorTestCase):
    """AC13: the validator refuses a model or an effort in a synthetic agent file of every kind."""

    def test_ac13_a_codex_agent_with_a_model_is_refused(self) -> None:
        if sys.version_info < (3, 11):
            self.skipTest("tomllib needs Python 3.11+")

        self.append("dist/codex/agents/qa.toml", 'model = "synthetic-model"\n')
        output = self.assert_fails_with()

        self.assert_reported(output, "dist/codex/agents/qa.toml",
                             "Codex agent keys must be exactly description, developer_instructions, name")

    def test_ac13_a_new_agent_with_a_model_and_an_effort_is_refused_in_core_and_in_its_generated_file(self) -> None:
        self.write("core/agents/extra-agent.md", "---\nname: extra-agent\ndescription: >\n  Synthetic agent of the tests.\n"
                   "read_only: true\nmodel: inherit\neffort: auto\n---\n\n# Extra agent\n\nSynthetic text.\n")
        self.build()
        output = self.assert_fails_with()

        for rel in ("core/agents/extra-agent.md", "dist/claude/agents/extra-agent.md"):
            for key in ("model", "effort"):
                with self.subTest(rel=rel, key=key):
                    self.assert_reported(output, rel,
                                         f"agent key '{key}' does not belong in an agent file (the toolkit settings choose it)")

    def test_ac13_the_same_keys_elsewhere_in_an_agent_body_are_not_refused(self) -> None:
        # Only the frontmatter keys are refused: an agent may mention a model or an effort in its text.
        self.write("core/agents/extra-agent.md", "---\nname: extra-agent\ndescription: >\n  Synthetic agent of the tests.\n"
                   "read_only: true\n---\n\n# Extra agent\n\nmodel: the text may say this.\neffort: and this.\n")
        self.build()
        self.assert_passes()


if __name__ == "__main__":
    unittest.main()
