"""Acceptance tests of issue #110 written by QA from the acceptance criteria, for the scenarios the Dev's tests in
test_second_ai_codex.py do not prove end to end: plan with the real Codex adapter, the Testing kind (supported
since #111), an interpreter reached through a link, what a review leaves behind, and the opt-out in CLAUDE.md. The
real adapter of second-ai/ runs against the fake `codex` of test_second_ai_codex.py; no network and no real AI CLI
are used, and every value is synthetic."""

from __future__ import annotations

import os
import subprocess
import unittest
from pathlib import Path

from second_ai_support import BRIEF, GIT, MODEL, RUNTIME, SECRETS, answer, git
from test_second_ai_codex import INTERPRETER, CodexTestCase


class PlanWithTheCodexAdapterTests(CodexTestCase):
    """AC12: check and plan treat Review: Codex as supported; since #111, Testing too, without writing tests."""

    def test_ac12_plan_marks_the_review_and_the_testing_by_codex_ready(self) -> None:
        self.write_settings(self.settings_text(review=f"- [x] Review: Codex, model `{MODEL}`, effort `high`\n"
                                                      "- [x] Testing: Codex\n- [x] Testing may write new tests"))
        plan = self.plan()

        self.assertEqual(plan["settings"], "valid")
        self.assertEqual(plan["second_validation"]["review"], {"state": "ready", "reason": None, "ai": "codex", "model": MODEL,
                                                               "effort": "high", "read_scope": "user_files",
                                                               "sandbox": "read_only"})
        # #111 F7: no test is written in this release, whatever the new-tests line says.
        self.assertEqual(plan["second_validation"]["testing"], {"state": "ready", "reason": None, "ai": "codex", "model": None,
                                                                "effort": None, "read_scope": "user_files",
                                                                "sandbox": "scratch_write", "writing": False})
        self.assertIsNone(plan["project"]["consent_text"])
        # plan starts no AI, not even the login check.
        self.assert_nothing_started()

    def test_ac12_plan_reports_a_missing_codex_without_starting_anything(self) -> None:
        (self.bin / "codex").unlink()
        review = self.plan()["second_validation"]["review"]

        self.assertEqual((review["state"], review["reason"]), ("not_run", "not_installed"))
        self.assert_nothing_started()

    def test_ac12_a_run_of_the_testing_kind_needs_its_criteria(self) -> None:
        self.write_settings(self.settings_text(review="- [x] Review: Codex\n- [x] Testing: Codex"))
        status, output, errors = self.call("run", "--kind", "testing", "--conductor", "claude", "--repo", str(self.repo),
                                           "--base", self.base, "--brief", str(self.brief), adapters=RUNTIME)

        self.assertEqual((status, output), (2, ""))
        self.assertTrue(errors.startswith("error: missing or unknown arguments\n"), errors[:200])
        self.assert_nothing_started()


class InterpreterThroughALinkTests(CodexTestCase):
    """AC10: the real executable decides, not the path the interpreter was started by."""

    def test_ac10_an_interpreter_linked_from_outside_into_the_repository_is_refused(self) -> None:
        outside = self.tmp / "outside bin"
        outside.mkdir()
        inside = self.repo / ".venv" / "bin" / "python3"
        inside.parent.mkdir(parents=True)
        inside.write_text("")
        link = outside / "python3"
        link.symlink_to(inside)

        for command in ("plan", "run"):
            with self.subTest(command=command):
                arguments = ["--conductor", "claude", "--repo", str(self.repo)]

                if command == "run":
                    arguments = ["--kind", "review", *arguments, "--base", self.base, "--brief", str(self.brief)]

                result = self.call(command, *arguments, adapters=RUNTIME, patches=(("sys", "executable", str(link)),))

                self.assertEqual(result, (2, "", INTERPRETER))

        self.assert_nothing_started()

    def test_ac10_an_interpreter_linked_from_the_repository_to_the_system_is_accepted(self) -> None:
        # The opposite case: a link inside the repository whose real executable is outside it is not refused.
        target = self.tmp / "system bin" / "python3"
        target.parent.mkdir()
        target.write_text("")
        link = self.repo / "python3-link"
        link.symlink_to(target)

        result = self.run_review(patches=(("sys", "executable", str(link)),))

        self.assertEqual(result["status"], "done", result)


class WhatAReviewLeavesTests(CodexTestCase):
    """AC1, AC6, AC16: a review by Codex changes nothing in the project, keeps no copy of the brief or the change in
    the dedicated home or the scratch area, and sends no secret of the caller's environment in the prompt."""

    def status(self) -> str:
        return subprocess.run([GIT, "-C", str(self.repo), "status", "--porcelain", "--ignored"], capture_output=True,
                              text=True, check=True, timeout=60, env={"PATH": "/usr/bin:/bin", "HOME": str(self.tmp),
                                                                      "GIT_CONFIG_NOSYSTEM": "1"}).stdout

    def test_ac1_a_done_review_leaves_the_project_the_home_and_the_scratch_area_clean(self) -> None:
        (self.repo / "app.txt").write_text("line one\nsynthetic change 9d41\n")
        before = self.status()
        head = git(self.repo, "rev-parse", "HEAD")

        result = self.run_review(env={**self.env, **SECRETS})

        self.assertEqual(result["status"], "done", result)
        self.assertEqual((self.status(), git(self.repo, "rev-parse", "HEAD")), (before, head))
        self.assert_scratch_removed()
        prompt = self.records()[0]["prompt"]
        self.assertIn("synthetic change 9d41", prompt)

        for value in SECRETS.values():
            self.assertNotIn(value, prompt)

        for directory, _, files in os.walk(self.tool_home):
            for name in files:
                content = Path(directory, name).read_bytes()

                self.assertNotIn(BRIEF.encode(), content, name)
                self.assertNotIn(b"synthetic change 9d41", content, name)

    def test_ac1_a_failed_review_also_removes_its_scratch_area(self) -> None:
        self.set_mode(fail="unexpected status 401 Unauthorized", answer=answer())

        self.assert_not_run(self.run_review(), "exit_error")
        self.assert_scratch_removed()


class OptOutTests(CodexTestCase):
    """AC14, AC23: `second-ai: off` in the project's CLAUDE.md, like in its AGENTS.md, means no question and no run."""

    def test_ac14_an_opt_out_in_claude_md_prints_no_consent_text_and_starts_nothing(self) -> None:
        self.write_settings(self.settings_text(projects="- [x] `/srv/other` origin `github.com/example/other`"))
        (self.repo / "CLAUDE.md").write_text("# Synthetic project\n\nsecond-ai: off\n")
        plan = self.plan()

        self.assertIsNone(plan["project"]["consent_text"])
        self.assertEqual(plan["second_validation"]["review"]["reason"], "project_off")
        self.assert_not_run(self.run_review(), "project_off")
        self.assert_nothing_started()

    def test_ac14_an_opt_out_overrides_a_ticked_project_line(self) -> None:
        (self.repo / "CLAUDE.md").write_text("second-ai: off\n")

        self.assert_not_run(self.run_review(), "project_off")
        self.assert_nothing_started()


if __name__ == "__main__":
    unittest.main()
