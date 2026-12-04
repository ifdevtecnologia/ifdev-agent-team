"""QA acceptance tests of the second validation's engine (issue #109): scenarios of the acceptance criteria that the
implementation's tests do not prove end to end. They use only the synthetic adapter and fake CLI of
tests/second_ai_support.py, temporary homes and repositories, and no network. Each test names the criterion it proves."""

from __future__ import annotations

import os
import sys
from pathlib import Path
from unittest import mock

from second_ai_support import GIT, MODEL, ORIGIN, EngineTestCase, answer, git


class GateStatesAcceptanceTests(EngineTestCase):
    """AC2, AC5, AC6, AC9: plan reports the same refusal as run, for every gate, and neither starts anything."""

    def test_ac9_plan_reports_the_reason_run_gives_for_each_gate(self) -> None:
        cases = {
            "off": lambda: self.write_settings(self.settings_text(review=f"- [ ] Review: Codex, model `{MODEL}`")),
            "no_consent": lambda: self.write_settings(self.settings_text(projects="- [x] `/srv/other` origin `github.com/example/other`")),
            "project_forbidden": lambda: self.write_settings(self.settings_text(projects=f"- [ ] `{self.repo}`")),
            "project_off": lambda: (self.repo / "AGENTS.md").write_text("second-ai: off\n"),
            "no_adapter": lambda: (self.adapters / "sa_adapter_codex.py").unlink(),
        }

        for reason, prepare in cases.items():
            with self.subTest(reason=reason):
                self.write_settings()
                self.write_adapter()
                (self.repo / "AGENTS.md").unlink(missing_ok=True)
                prepare()

                self.assert_not_run(self.run_review(), reason)
                review = self.plan()["second_validation"]["review"]
                # A Review that is not ticked is reported as the state off; every other refusal as not_run.
                self.assertEqual((review["state"], review["reason"]), ("off" if reason == "off" else "not_run", reason), review)

        self.assert_nothing_started()


class HomeOwnerAcceptanceTests(EngineTestCase):
    """AC8: a home or ~/.config owned by another user is refused by plan and run, through the real command flow."""

    def test_ac8_a_home_or_config_of_another_user_is_refused_by_plan_and_run(self) -> None:
        real_stat = os.stat
        other_user = os.geteuid() + 1

        for directory in (self.home, self.home / ".config"):
            def stat_of(path: object, *arguments: object, directory: Path = directory, **options: object) -> object:
                status = real_stat(path, *arguments, **options)

                if os.fspath(path) == str(directory):
                    return os.stat_result((*status[:4], other_user, *status[5:]))

                return status

            with self.subTest(directory=directory.name), mock.patch("os.stat", stat_of):
                self.assert_not_run(self.run_review(), "settings_invalid")
                self.assertEqual(self.plan()["settings"], "settings_invalid")

        self.assert_nothing_started()
        self.assertEqual(self.run_review()["status"], "done")


class ProcessAcceptanceTests(EngineTestCase):
    """AC10, AC11, AC12, AC25: environment, scratch location and the closed reasons of the start."""

    def test_ac10_variables_that_change_how_programs_load_never_reach_the_child(self) -> None:
        loaders = {"LD_PRELOAD": "/nonexistent/synthetic.so", "LD_LIBRARY_PATH": "/nonexistent", "BASH_ENV": "/nonexistent/env",
                   "PYTHONSTARTUP": "/nonexistent/start.py", "GIT_DIR": "/nonexistent/git", "NODE_OPTIONS": "--require=/nonexistent",
                   "XDG_CONFIG_HOME": str(self.home / ".config"), "SSH_ASKPASS": "/nonexistent/askpass"}
        result = self.run_review(env={**self.env, **loaders})

        self.assertEqual(result["status"], "done")
        received = self.records()[0]["env"]

        for name in loaders:
            self.assertNotIn(name, received)

        self.assertEqual(set(self.records("probe")[0]["env"]) & set(loaders), set())

    def test_ac12_shell_characters_in_the_repository_path_and_the_brief_are_never_interpreted(self) -> None:
        # A shell would replace $(...) in the path, so the argument would not be the path as written.
        marker_brief = self.tmp / "created-by-brief"
        marker_chain = self.tmp / "created-by-chain"
        repo = self.tmp / "repo $(echo expanded); echo x | cat & y"
        os.rename(self.repo, repo)
        self.repo = repo
        self.write_settings(self.settings_text(projects=f"- [x] `{repo}` origin `{ORIGIN}`"))
        self.brief.write_text(f"Objective: $(touch {marker_brief}); touch {marker_chain} | cat\n")
        result = self.run_review()
        record = self.records()[0]

        self.assertEqual(result["status"], "done", result)
        self.assertEqual(record["argv"][-1], str(repo))
        self.assertIn(f"$(touch {marker_brief})", record["prompt"])
        self.assertFalse(marker_brief.exists())
        self.assertFalse(marker_chain.exists())

    def test_ac25_a_preflight_that_finds_an_unsafe_tool_home_is_its_own_reason(self) -> None:
        source = (self.adapters / "sa_adapter_codex.py").read_text()
        (self.adapters / "sa_adapter_codex.py").write_text(source.replace(
            'return None if probe(["auth-status"]).returncode == 0 else "not_authenticated"',
            'probe(["auth-status"])\n    return "unsafe_tool_home"'))
        result = self.run_review()

        self.assert_not_run(result, "unsafe_tool_home")
        self.assertEqual(len(self.records("probe")), 1)
        self.assertEqual(self.records(), [])
        self.assert_scratch_removed()

    def test_ac11_without_a_scratch_location_outside_the_repository_nothing_starts(self) -> None:
        def refuse(*_: object) -> str:
            raise sys.modules["sa_process"].UnsafeLocation()

        result = self.run_review(patches=(("sa_process", "scratch_base", refuse),))

        self.assert_not_run(result, "unsafe_location")
        self.assert_nothing_started()
        self.assert_scratch_removed()


class DetectionAcceptanceTests(EngineTestCase):
    """AC17: removed files and deleted references by the AI also discard the result, and nothing is reverted."""

    def test_ac17_removed_files_and_a_deleted_branch_are_tree_changed(self) -> None:
        git(self.repo, "branch", "side")
        (self.repo / "untracked.txt").write_text("untracked\n")
        git_command = [GIT, "-C", str(self.repo)]
        cases = (
            ("untracked file removed", ["remove", str(self.repo / "untracked.txt")], self.repo / "untracked.txt"),
            ("tracked file removed", ["remove", str(self.repo / "app.txt")], self.repo / "app.txt"),
            ("branch deleted", ["run", [*git_command, "update-ref", "-d", "refs/heads/side"]], None),
        )

        for name, action, removed in cases:
            with self.subTest(change=name):
                self.set_mode(actions=[action], answer=answer(), model=MODEL)

                self.assert_not_run(self.run_review(), "tree_changed")
                self.assert_scratch_removed()

                if removed is not None:
                    self.assertFalse(removed.exists(), "nothing is reverted")

        self.assertNotIn("side", git(self.repo, "branch", "--list", "side"))
