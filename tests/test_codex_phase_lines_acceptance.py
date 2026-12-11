"""QA acceptance tests of the phase lines with Codex conducting (issue #136, decision record 0009, amendment of
2026-12-10), written from the acceptance criteria for the scenarios the implementation's tests leave open. They run the
real `second_ai.py check` and `plan` in their own process (a copy of the checkout, a temporary home made the user's home
for that process only, synthetic settings files), install the codex target into a temporary home, and, when the Codex
CLI is installed, render its model-visible input without login or a model call. No AI is started and nothing is
fetched; the user's real home and settings file are never read."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest
from typing import Any

from second_ai_support import ORIGIN, REPO_ROOT, git
from test_codex_target import ADAPTER_SENTENCE, CODEX, REPORT_LINE, CodexTestCase
from test_second_ai_phases_acceptance import AUTO_EFFORTS, ROLES, RealCommandTestCase, settings_text

sys.path.insert(0, str(REPO_ROOT / "settings"))

import ts_schema  # noqa: E402

# Model slugs as a user may copy them from an account's catalog: Codex has no closed list, so none is checked offline,
# compared with Claude's aliases or converted. The last one is the longest model the file accepts (100 characters).
SLUGS = ("gpt-6.2-sol", "Opus", "sonnet", "vendor/model:1.5-preview", "x", "M" + "9" * 99)
CODEX_APPLIED = "applied when Codex conducts; with another AI conducting, the main agent asks first"
CODEX_APPLIED_AUTO = ("applied when Codex conducts; the effort follows the task's estimate; with another AI conducting, the "
                      "main agent asks first")
# The keys only a phase run by another AI has (decision record 0010).
READINESS_KEYS = {"readiness", "reason", "read_scope", "sandbox", "parallel"}


def applied(model: str | None, effort: str | None, phase: str, applied_effort: str | None = "same",
            basis: str | None = "fixed") -> dict[str, Any]:
    return {"state": "applied", "ai": "codex", "model": model, "effort": effort,
            "applied_effort": effort if applied_effort == "same" else applied_effort,
            "effort_basis": basis if effort else None, "roles": ROLES[phase]}


class CodexConductingPlanAcceptanceTests(RealCommandTestCase):
    """AC1 to AC6, AC12 and AC13 through the real `plan`, each run in its own process."""

    def test_ac1_ac4_ac6_every_phase_applies_a_catalog_slug_byte_exact_with_a_fixed_effort(self) -> None:
        for model in SLUGS:
            with self.subTest(model=model[:24]):
                self.write_settings(settings_text(*(f"- {phase}: Codex, model `{model}`, effort `xhigh`"
                                                    for phase in ts_schema.PHASES)))
                result = self.command("plan", "--conductor", "codex", "--repo", str(self.repo))
                plan = json.loads(result.stdout)

                self.assertEqual((result.returncode, result.stderr, plan["settings"]), (0, "", "valid"))
                self.assertEqual(plan["phases"], {phase: applied(model, "xhigh", phase) for phase in ts_schema.PHASES})
                # Byte-exact on the wire too: the model is written as the line wrote it, six times, never another form.
                self.assertEqual(result.stdout.count(json.dumps(model)), len(ts_schema.PHASES))
                self.assertNotIn("not_supported", result.stdout)
                self.assertNotIn("model_not_alias", result.stdout)
                self.assertNotIn("another_ai", result.stdout)

    def test_ac1_the_roles_follow_the_phase_map_in_its_order(self) -> None:
        self.write_settings(settings_text(*(f"- {phase}: Codex, model `gpt-6.2-sol`, effort `low`"
                                            for phase in ts_schema.PHASES)))
        phases = self.plan(conductor="codex")["phases"]

        self.assertEqual(list(phases), list(ts_schema.PHASES))

        for phase, roles in ROLES.items():
            with self.subTest(phase=phase):
                self.assertEqual(phases[phase]["roles"], roles)

    def test_ac2_ac12_only_an_effort_or_only_a_model_and_every_registry_effort(self) -> None:
        for effort in ts_schema.KNOWN_AIS["Codex"].efforts:
            with self.subTest(effort=effort):
                self.write_settings(settings_text(f"- Implementation: Codex, effort `{effort}`",
                                                  "- Testing: Codex, model `gpt-6.2-sol`"))
                phases = self.plan(conductor="codex")["phases"]

                # AC12: `minimal` too; only the call knows whether a model takes it.
                self.assertEqual(phases["Implementation"], applied(None, effort, "Implementation"))
                self.assertEqual(phases["Testing"], applied("gpt-6.2-sol", None, "Testing", applied_effort=None))

    def test_ac3_auto_waits_for_the_estimate_then_follows_the_band_and_stays_literal(self) -> None:
        self.write_settings(settings_text("- Design: Codex, model `gpt-6.2-sol`, effort `auto`", "- Testing: Codex, effort `auto`"))

        for phase in ("Design", "Testing"):
            with self.subTest(phase=phase, story_points=None):
                entry = self.plan(conductor="codex")["phases"][phase]

                self.assertEqual((entry["state"], entry["effort"], entry["applied_effort"], entry["effort_basis"]),
                                 ("applied", "auto", None, "no_estimate"))

        for points, effort in AUTO_EFFORTS.items():
            codex = self.plan("--story-points", str(points), conductor="codex")
            claude = self.plan("--story-points", str(points))

            # The same band as Claude's, from the same estimate.
            self.assertEqual(codex["estimate"], claude["estimate"])
            self.assertEqual(codex["estimate"], {"story_points": points, "auto_effort": effort})

            for phase in ("Design", "Testing"):
                with self.subTest(phase=phase, story_points=points):
                    entry = codex["phases"][phase]

                    self.assertEqual((entry["state"], entry["effort"], entry["applied_effort"], entry["effort_basis"]),
                                     ("applied", "auto", effort, "estimate"))

    def test_ac3_story_points_outside_the_scale_are_refused_with_codex_conducting(self) -> None:
        self.write_settings(settings_text("- Testing: Codex, effort `auto`"))

        for value in ("0", "4", "21"):
            with self.subTest(value=value):
                result = self.command("plan", "--conductor", "codex", "--repo", str(self.repo), "--story-points", value)

                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertTrue(result.stderr.startswith("error: the story points must be 1, 2, 3, 5, 8 or 13\n"),
                                result.stderr)

    def test_ac5_a_claude_line_stays_not_supported_yet_in_every_phase(self) -> None:
        self.write_settings(settings_text(*(f"- {phase}: Claude, model `opus`, effort `auto`" for phase in ts_schema.PHASES)))

        for extra in ((), ("--story-points", "8")):
            with self.subTest(extra=extra):
                phases = self.plan(*extra, conductor="codex")["phases"]

                for phase in ts_schema.PHASES:
                    self.assertEqual(phases[phase], {"state": "not_supported_yet", "ai": "claude", "model": "opus",
                                                     "effort": "auto"}, phase)

    def test_ac5_ac6_a_mixed_file_applies_only_the_codex_lines(self) -> None:
        self.write_settings(settings_text(
            "- Architecture: Codex, model `gpt-6.2-astra`, effort `high`",
            "- Design: Claude, model `haiku`",
            "- Implementation: Codex",
            "- Review: Codex, effort `auto`",
            "- Testing: Claude, effort `low`",
        ))
        phases = self.plan("--story-points", "13", conductor="codex")["phases"]

        self.assertEqual(phases, {
            "Analysis": {"state": "principal", "ai": None},
            "Architecture": applied("gpt-6.2-astra", "high", "Architecture"),
            "Design": {"state": "not_supported_yet", "ai": "claude", "model": "haiku", "effort": None},
            "Implementation": {"state": "principal", "ai": "codex"},
            "Review": applied(None, "auto", "Review", applied_effort="xhigh", basis="estimate"),
            "Testing": {"state": "not_supported_yet", "ai": "claude", "model": None, "effort": "low"},
        })


class ReviewAndArchitectureByConductorAcceptanceTests(RealCommandTestCase):
    """AC6 and AC13 in an allowed project, with a `codex` executable first in PATH that records any start: Codex
    conducting applies its own Review and Architecture lines and never makes them another AI's; Claude conducting still
    makes them another AI's (#113). `plan` starts nothing either way."""

    def setUp(self) -> None:
        super().setUp()
        git(self.repo, "remote", "add", "origin", f"https://{ORIGIN}.git")
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.started = self.tmp / "started"
        codex = self.bin / "codex"
        codex.write_text(f"#!/bin/sh\necho \"$@\" >> '{self.started}'\nexit 0\n")
        codex.chmod(0o755)
        lines = ("- Architecture: Codex, model `gpt-6.2-astra`, effort `max`", "- Review: Codex, model `gpt-6.2-sol`, effort `auto`")
        projects = f"\n## Second validation\n- [ ] Review: Codex\n\n## Projects\n- [x] `{self.repo}` origin `{ORIGIN}`\n"
        self.write_settings(settings_text(*lines, second=projects))

    def plan_by(self, conductor: str) -> dict[str, Any]:
        return self.plan("--story-points", "5", conductor=conductor, PATH=f"{self.bin}:/usr/bin:/bin")["phases"]

    def test_ac6_codex_conducting_applies_them_and_never_delegates(self) -> None:
        phases = self.plan_by("codex")

        self.assertEqual(phases["Architecture"], applied("gpt-6.2-astra", "max", "Architecture"))
        self.assertEqual(phases["Review"], applied("gpt-6.2-sol", "auto", "Review", applied_effort="high", basis="estimate"))

        for phase in ("Architecture", "Review"):
            with self.subTest(phase=phase):
                self.assertEqual(set(phases[phase]) & READINESS_KEYS, set())

        self.assertFalse(self.started.exists())

    def test_ac13_claude_conducting_keeps_them_another_ai(self) -> None:
        phases = self.plan_by("claude")

        for phase, model, effort in (("Architecture", "gpt-6.2-astra", "max"), ("Review", "gpt-6.2-sol", "high")):
            with self.subTest(phase=phase):
                entry = phases[phase]

                self.assertEqual((entry["state"], entry["ai"], entry["model"], entry["applied_effort"], entry["roles"]),
                                 ("another_ai", "codex", model, effort, ROLES[phase]))
                self.assertIn("readiness", entry)

        self.assertFalse(self.started.exists())

    def test_cursor_and_antigravity_conducting_apply_no_codex_line(self) -> None:
        for conductor in ("cursor", "antigravity"):
            phases = self.plan_by(conductor)

            for phase in ("Architecture", "Review"):
                with self.subTest(conductor=conductor, phase=phase):
                    self.assertEqual(phases[phase]["state"], "not_supported_yet")
                    self.assertNotIn("roles", phases[phase])
                    self.assertNotIn("applied_effort", phases[phase])


class CodexLineCheckAcceptanceTests(RealCommandTestCase):
    """AC11 and AC12 through the real `check`."""

    def phase_lines(self, text: str) -> list[str]:
        self.write_settings(text)
        output = self.check(0)

        return output.split("Phases (the principal AI is the one that conducts the session):\n", 1)[1] \
            .split("\n\n", 1)[0].splitlines()

    def test_ac11_ac12_no_codex_line_with_a_model_or_an_effort_is_reported_not_supported_yet(self) -> None:
        lines = self.phase_lines(settings_text(
            "- Analysis: Codex, model `M" + "9" * 99 + "`, effort `ultra`",
            "- Design: Codex, effort `minimal`",
            "- Implementation: Codex, model `sonnet`",
            "- Testing: Codex, model `gpt-6.2-sol`, effort `auto`",
        ))

        self.assertEqual(lines, [
            f"- Analysis: Codex, model M{'9' * 99}, effort ultra ({CODEX_APPLIED})",
            "- Architecture: the principal AI",
            f"- Design: Codex, effort minimal ({CODEX_APPLIED})",
            f"- Implementation: Codex, model sonnet ({CODEX_APPLIED})",
            "- Review: the principal AI",
            f"- Testing: Codex, model gpt-6.2-sol, effort auto ({CODEX_APPLIED_AUTO})",
        ])

    def test_ac11_the_ai_only_line_and_the_claude_lines_keep_their_messages(self) -> None:
        lines = self.phase_lines(settings_text("- Design: Codex", "- Implementation: Claude, model `opus`, effort `high`",
                                               "- Testing: Claude, model `gpt-6.2-sol`"))

        self.assertIn("- Design: Codex (runs only when this AI conducts; with another AI conducting, not supported yet)", lines)
        self.assertIn("- Implementation: Claude, model opus, effort high (applied when Claude conducts; with another AI "
                      "conducting, the main agent asks first)", lines)
        # A Codex slug on a Claude line is still refused by Claude's closed list of aliases.
        self.assertIn("- Testing: Claude, model gpt-6.2-sol (model not supported by Claude Code, which accepts sonnet, opus, "
                      "haiku or fable; the main agent asks first)", lines)

    def test_ac12_an_effort_outside_the_registry_or_a_longer_model_still_makes_the_file_invalid(self) -> None:
        for line in ("- Testing: Codex, effort `turbo`", "- Testing: Codex, model `M" + "9" * 100 + "`",
                     "- Testing: Codex, model `modèle`"):
            with self.subTest(line=line[:40]):
                self.write_settings(settings_text(line))
                result = self.command("check")

                self.assertNotEqual(result.returncode, 0, result.stdout)
                self.assertEqual(self.plan(conductor="codex")["settings"], "settings_invalid")


class InstalledCodexTextAcceptanceTests(CodexTestCase):
    """AC8, AC9 and AC15 on what the codex target installs, and, when the Codex CLI is installed, on what it renders:
    the sentence reaches the model-visible input and `spawn_agent` takes the parameters the sentence names."""

    def test_ac8_ac9_ac15_the_installed_instructions_and_skill_hold_the_rule_and_the_report_line(self) -> None:
        self.install(*CODEX)
        agents_md = (self.home / ".codex/AGENTS.md").read_text(encoding="utf-8")
        skill = (self.home / ".agents/skills/second-ai/SKILL.md").read_text(encoding="utf-8")

        self.assertIn(ADAPTER_SENTENCE, agents_md)
        # Every role starts with `fork_turns: "none"`, which the overrides need, before the sentence that passes them.
        self.assertLess(agents_md.index('using that custom agent and `fork_turns: "none"`'), agents_md.index(ADAPTER_SENTENCE))
        self.assertIn(REPORT_LINE, skill)
        self.assertIn("A model or an effort the tool refuses when a role starts: that role does not start. Report it, and "
                      "never retry with another value or without one", skill)
        # The plan the sentence names is the installed skill's.
        self.assertIn("run `plan` once: `python3 -I -S -B <engine> plan --conductor <ai> --repo <working tree>`", skill)
        self.assertNotIn("another_ai", agents_md)

    def test_ac8_codex_renders_the_sentence_and_spawn_agent_takes_its_parameters(self) -> None:
        codex = shutil.which("codex")

        if codex is None:
            self.skipTest("the codex CLI is not installed")

        self.install(*CODEX)
        project = self.tmp / "project"
        project.mkdir()
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(self.home), "CODEX_HOME": str(self.home / ".codex")}

        try:
            result = subprocess.run([codex, "debug", "prompt-input"], env=env, cwd=project, capture_output=True, text=True,
                                    timeout=120, check=False)
        except subprocess.TimeoutExpired:
            self.skipTest("codex debug prompt-input did not finish in time")

        if result.returncode != 0:
            self.skipTest(f"codex debug prompt-input is unavailable here (exit {result.returncode})")

        rendered = json.loads(result.stdout)
        self.assertIn(json.dumps(ADAPTER_SENTENCE)[1:-1], json.dumps(rendered))
        spawn = find_tool(rendered, "spawn_agent")

        if spawn is None:
            self.skipTest("this Codex CLI renders no spawn_agent tool")

        properties = spawn["parameters"]["properties"]

        for name in ("model", "reasoning_effort", "fork_turns"):
            with self.subTest(parameter=name):
                self.assertIn(name, properties)
                self.assertNotIn(name, spawn["parameters"].get("required", []))

        self.assertIn("none", properties["fork_turns"].get("description", ""))


def find_tool(node: Any, name: str) -> dict[str, Any] | None:
    """The function tool <name> with its parameters, anywhere in Codex's rendered input."""
    if isinstance(node, dict):
        if node.get("name") == name and isinstance(node.get("parameters"), dict):
            return node

        children = node.values()
    elif isinstance(node, list):
        children = node
    else:
        return None

    for child in children:
        found = find_tool(child, name)

        if found is not None:
            return found

    return None


if __name__ == "__main__":
    unittest.main()
