"""QA acceptance tests of the second validation of Architecture (issue #124): scenarios of the acceptance criteria
that the implementation's tests do not prove end to end. They use only the synthetic adapter and fake CLI of
tests/second_ai_support.py, temporary homes and Git repositories, synthetic data and no network. Each test names the
criterion it proves."""

from __future__ import annotations

from typing import Any

from second_ai_support import GIT, MODEL, answer, finding, git
from test_second_ai_architecture import (
    ARCHITECTURE_LINE,
    REVIEW_LINE,
    ArchitectureTestCase,
    architecture_answer,
    architecture_finding,
)

UNLISTED = "- [x] `/srv/other` origin `github.com/example/other`"
REVIEWERS = ("security-reviewer", "privacy-reviewer", "db-reviewer", "api-reviewer", "performance-reviewer", "ux-reviewer")


class GateParityAcceptanceTests(ArchitectureTestCase):
    """AC4, AC10: at each gate on its own, plan and run give the same reason for the Architecture line as for the
    Review line."""

    def reset(self) -> None:
        self.lines(ARCHITECTURE_LINE, REVIEW_LINE)
        self.write_adapter()
        self.write_cli()

        for name in ("AGENTS.md", "CLAUDE.md"):
            (self.repo / name).unlink(missing_ok=True)

        if "filter.synthetic.clean" in git(self.repo, "config", "--list"):
            git(self.repo, "config", "--unset-all", "filter.synthetic.clean")

    def test_ac4_plan_reports_the_reason_run_gives_for_each_gate_of_both_lines(self) -> None:
        cases = {
            "no_consent": lambda: self.lines(ARCHITECTURE_LINE, REVIEW_LINE, projects=UNLISTED),
            "project_forbidden": lambda: self.lines(ARCHITECTURE_LINE, REVIEW_LINE, projects=f"- [ ] `{self.repo}`"),
            "project_off": lambda: (self.repo / "AGENTS.md").write_text("second-ai: off\n"),
            "no_adapter": lambda: (self.adapters / "sa_adapter_codex.py").unlink(),
            "not_installed": lambda: (self.bin / "codex").unlink(),
            "unsafe_filters": lambda: git(self.repo, "config", "filter.synthetic.clean", "cat"),
            "settings_invalid": lambda: self.write_settings("# Toolkit settings v1\nprose\n"),
        }

        for reason, prepare in cases.items():
            with self.subTest(reason=reason):
                self.reset()
                prepare()
                second = self.plan()["second_validation"]

                self.assertEqual((second["architecture"]["state"], second["architecture"]["reason"]), ("not_run", reason))
                self.assertEqual(second["review"]["reason"], reason, "the same gates for both lines")
                self.assert_not_run(self.run_architecture(), reason)
                self.assert_not_run(self.run_review(), reason)

        self.assert_nothing_started()

    def test_ac4_ac10_a_ready_line_runs_while_the_other_is_off(self) -> None:
        self.lines(ARCHITECTURE_LINE, "- [ ] Review: Codex")
        second = self.plan()["second_validation"]

        self.assertEqual((second["architecture"]["state"], second["review"]["state"]), ("ready", "off"))
        self.assertEqual(self.run_architecture()["status"], "done")
        self.assert_not_run(self.run_review(), "off")
        self.assertEqual(len(self.records()), 1)


class SettingsAcceptanceTests(ArchitectureTestCase):
    """AC2, AC10: a refused Architecture line makes the whole file unusable, so neither kind starts the AI."""

    def test_ac2_an_architecture_line_for_claude_stops_both_kinds_without_starting_the_ai(self) -> None:
        self.lines("- [x] Architecture: Claude", REVIEW_LINE)

        self.assert_not_run(self.run_architecture(), "settings_invalid")
        self.assert_not_run(self.run_review(), "settings_invalid")
        self.assertEqual(self.plan()["settings"], "settings_invalid")
        self.assert_nothing_started()

    def test_155_ac16_ac19_the_old_notifications_change_nothing_for_the_engine(self) -> None:
        # Issue #155: the section of an earlier version and its variables are ignored, so the file stays usable.
        self.lines(ARCHITECTURE_LINE, REVIEW_LINE)
        expected = self.plan()
        text = (self.home / ".config/ifdev-agent-team/config.md").read_text()
        notify = {**self.env, "IFDEV_AGENT_NOTIFY": "synthetic", "IFDEV_AGENT_SOUND": "2"}

        for settings in (text + "\n## Notifications\n- Desktop: off\n- Sound: on\n",
                         text.replace("## AIs", "## Notifications\n- Desktop: maybe\n\n## AIs")):
            with self.subTest(settings=settings[-40:]):
                self.write_settings(settings)

                self.assertEqual(self.plan(), expected)
                self.assertEqual(self.plan(env=notify), expected)
                self.set_mode(answer=architecture_answer(), model=MODEL)
                self.assertEqual(self.run_architecture()["status"], "done")
                self.set_mode(answer=answer(), model=MODEL)
                self.assertEqual(self.run_review()["status"], "done")

    def test_ac2_a_repeated_architecture_line_stops_both_kinds(self) -> None:
        self.lines(ARCHITECTURE_LINE, "- [ ] Architecture: Codex", REVIEW_LINE)

        self.assert_not_run(self.run_architecture(), "settings_invalid")
        self.assert_not_run(self.run_review(), "settings_invalid")
        self.assert_nothing_started()


class ConsentAcceptanceTests(ArchitectureTestCase):
    """AC5: the consent text is only for a project that no line lists."""

    def test_ac5_a_listed_project_gets_no_consent_text(self) -> None:
        self.lines(ARCHITECTURE_LINE)

        self.assertIsNone(self.plan()["project"]["consent_text"])
        self.assertEqual(self.plan()["second_validation"]["architecture"]["state"], "ready")

    def test_ac5_a_forbidden_project_gets_no_consent_text(self) -> None:
        self.lines(ARCHITECTURE_LINE, projects=f"- [ ] `{self.repo}`")

        self.assertIsNone(self.plan()["project"]["consent_text"])


class AnswerAcceptanceTests(ArchitectureTestCase):
    """AC8: the bounds of the closed schema are accepted end to end, and file names are kept only when relative."""

    def test_ac8_every_list_at_its_bound_comes_back_through_run(self) -> None:
        findings = [architecture_finding(title=f"Finding {index}", severity=severity)
                    for index, severity in zip(range(30), ("critical", "high", "medium", "low") * 8)]
        self.set_mode(answer=architecture_answer(
            findings=findings, specialized_reviewers=[{"name": name, "reason": "r"} for name in REVIEWERS],
            open_questions=[{"question": f"q{index}", "reason": "r"} for index in range(10)]), model=MODEL)
        result = self.run_architecture()["result"]

        self.assertEqual(len(result["findings"]), 30)
        self.assertEqual({item["severity"] for item in result["findings"]}, {"critical", "high", "medium", "low"})
        self.assertEqual([item["name"] for item in result["specialized_reviewers"]], list(REVIEWERS))
        self.assertEqual(len(result["open_questions"]), 10)

    def test_ac8_a_file_is_kept_only_when_it_is_relative_to_the_repository(self) -> None:
        cases = {"docs/decisions/0001.md": "docs/decisions/0001.md", "../outside.md": None, "docs/../../outside.md": None,
                 "~/notes.md": None, "/abs/path.md": None, "\\windows\\path.md": None}
        self.set_mode(answer=architecture_answer(findings=[architecture_finding(file=path) for path in cases]), model=MODEL)
        result = self.run_architecture()["result"]

        self.assertEqual([item["file"] for item in result["findings"]], list(cases.values()))

    def test_ac8_ac21_a_redo_verdict_is_data_and_starts_nothing_else(self) -> None:
        self.set_mode(answer=architecture_answer(verdict="redo"), model=MODEL)
        result = self.run_architecture()

        self.assertEqual((result["status"], result["result"]["verdict"]), ("done", "redo"))
        self.assertEqual(len(self.records()), 1)


class ContractAcceptanceTests(ArchitectureTestCase):
    """AC7, AC14: the architecture result has the same envelope as a review result; only the inner answer differs, and
    the review prompt and answer are unchanged."""

    def test_ac7_the_result_envelope_is_the_one_of_a_review(self) -> None:
        architecture = self.run_architecture()
        self.set_mode(answer=answer(), model=MODEL)
        review = self.run_review()

        self.assertEqual(list(architecture), list(review))
        self.assertEqual((architecture["kind"], review["kind"]), ("architecture", "review"))

    def test_ac7_a_not_run_result_has_the_same_envelope_as_a_done_one(self) -> None:
        done = self.run_architecture()
        self.lines("- [ ] Architecture: Codex")
        refused = self.run_architecture()

        self.assertEqual(list(refused), list(done))
        self.assertEqual((refused["kind"], refused["status"], refused["result"]), ("architecture", "not_run", None))

    def test_ac14_the_review_prompt_has_no_proposal_and_asks_for_no_verdict(self) -> None:
        self.set_mode(answer=answer(), model=MODEL)
        self.run_review()
        prompt = self.records()[0]["prompt"]

        self.assertNotIn("<<<PROPOSAL-", prompt)
        self.assertNotIn('"verdict"', prompt)
        self.assertNotIn("approved_with_reservations", prompt)

    def test_ac14_an_architecture_answer_is_bad_output_for_a_review(self) -> None:
        self.set_mode(answer=architecture_answer(), model=MODEL)

        self.assert_not_run(self.run_review(), "bad_output")


class TreeChangeAcceptanceTests(ArchitectureTestCase):
    """AC12, AC18: any change of the working tree or of HEAD during an architecture run discards its result, as for a
    review, and nothing is reverted."""

    def test_ac12_changes_during_the_run_are_tree_changed(self) -> None:
        git_command = [GIT, "-C", str(self.repo)]
        cases = {
            "new untracked file": [["write", str(self.repo / "decision.md"), "synthetic ADR\n"]],
            "tracked file removed": [["remove", str(self.repo / "app.txt")]],
            "new branch": [["run", [*git_command, "branch", "synthetic-feature"]]],
            "new commit": [["run", [*git_command, "-c", "user.name=Synthetic", "-c", "user.email=synthetic@example.invalid",
                                    "commit", "--quiet", "--allow-empty", "-m", "synthetic"]]],
        }

        for name, actions in cases.items():
            with self.subTest(change=name):
                self.set_mode(actions=actions, answer=architecture_answer(), model=MODEL)
                result = self.run_architecture()

                self.assert_not_run(result, "tree_changed")
                self.assertEqual(result["kind"], "architecture")
                self.assert_scratch_removed()

        self.assertTrue((self.repo / "decision.md").exists(), "nothing is reverted")
        self.assertIn("synthetic-feature", git(self.repo, "branch", "--list", "synthetic-feature"))

    def test_ac12_ac18_a_changed_proposal_file_outside_the_repository_does_not_change_the_result(self) -> None:
        # The proposal is read once before the run; the file lives in the private directory, not in the working tree.
        self.set_mode(actions=[["write", str(self.proposal), "appended later\n"]], answer=architecture_answer(), model=MODEL)

        self.assertEqual(self.run_architecture()["status"], "done")


class PreviousAcceptanceTests(ArchitectureTestCase):
    """AC13: the earlier findings file of an architecture review follows the rules of a review's."""

    def previous(self, findings: list[dict[str, Any]]) -> str:
        return str(self.write_previous({"findings": findings}))

    def test_ac13_an_invalid_findings_file_is_a_usage_error_without_starting_the_ai(self) -> None:
        cases = {
            "id not S<n>": [{"id": "F1", **architecture_finding()}],
            "missing id": [architecture_finding()],
            "repeated id": [{"id": "S1", **architecture_finding()}, {"id": "S1", **architecture_finding()}],
            "too many": [{"id": f"S{index}", **architecture_finding()} for index in range(1, 32)],
            "invalid severity": [{"id": "S1", **architecture_finding(severity="blocker")}],
        }

        for name, findings in cases.items():
            with self.subTest(case=name):
                status, output, errors = self.call(*self.architecture_arguments(), "--previous", self.previous(findings))

                self.assertEqual((status, output), (2, ""))
                self.assertIn("error: the previous findings are not valid", errors)

        self.assert_nothing_started()

    def test_ac13_a_confirmation_outside_the_vocabulary_discards_the_answer(self) -> None:
        previous = self.previous([{"id": "S1", **architecture_finding()}])

        for name, confirmation in (("unknown status", {"id": "S1", "status": "done", "note": ""}),
                                   ("extra key", {"id": "S1", "status": "fixed", "note": "", "severity": "low"})):
            with self.subTest(case=name):
                self.set_mode(answer=architecture_answer(confirmations=[confirmation]), model=MODEL)

                self.assert_not_run(self.run_architecture("--previous", previous), "bad_output")

    def test_ac13_confirmations_without_previous_findings_discard_the_answer(self) -> None:
        self.set_mode(answer=architecture_answer(confirmations=[{"id": "S1", "status": "fixed", "note": ""}]), model=MODEL)

        self.assert_not_run(self.run_architecture(), "bad_output")


class UsageAcceptanceTests(ArchitectureTestCase):
    """AC11: more proposals that cannot be used, refused before anything starts."""

    def test_ac11_an_empty_proposal_file_is_a_usage_error(self) -> None:
        self.proposal.write_text("")
        status, output, errors = self.call(*self.architecture_arguments())

        self.assertEqual((status, output), (2, ""))
        self.assertTrue(errors.startswith("error: the proposal is empty\n"), errors[:200])
        self.assert_nothing_started()

    def test_ac11_review_options_never_reach_an_architecture_run(self) -> None:
        for name, extra in (("--base", ["--base", self.base]), ("a second --kind", ["--kind", "review"])):
            with self.subTest(option=name):
                status, output, _ = self.call(*self.architecture_arguments(), *extra)

                self.assertEqual((status, output), (2, ""))

        self.assert_nothing_started()

    def test_ac11_ac14_review_findings_are_never_a_valid_architecture_answer(self) -> None:
        self.set_mode(answer=architecture_answer(findings=[finding()]), model=MODEL)

        self.assert_not_run(self.run_architecture(), "bad_output")

    def test_ac11_a_review_without_base_is_still_a_usage_error(self) -> None:
        status, output, errors = self.call("run", "--kind", "review", "--conductor", "claude", "--repo", str(self.repo),
                                           "--brief", str(self.brief))

        self.assertEqual((status, output), (2, ""))
        self.assertIn("missing or unknown arguments", errors)
        self.assert_nothing_started()


class PromptBoundaryAcceptanceTests(ArchitectureTestCase):
    """AC7, AC17: only the brief, the proposal, the repository path and HEAD are sent; no other file of the
    repository's working tree is put in the prompt."""

    def test_ac7_ac17_the_contents_of_the_working_tree_are_not_in_the_prompt(self) -> None:
        (self.repo / "app.txt").write_text("synthetic tracked content 9d2e\n")
        git(self.repo, "-c", "user.name=Synthetic", "-c", "user.email=synthetic@example.invalid", "commit", "--quiet", "-am", "c")
        (self.repo / "secret.env").write_text("synthetic ignored value 4a1b\n")
        self.run_architecture()
        prompt = self.records()[0]["prompt"]

        for absent in ("synthetic tracked content 9d2e", "synthetic ignored value 4a1b"):
            self.assertNotIn(absent, prompt)

        self.assertEqual(prompt.count("<<<PROPOSAL-"), 1)
