"""Acceptance tests of the second validation of Testing without writing (issue #111, slice S1), written by QA from the
acceptance criteria: the same gates and outcomes as a review (AC2, AC10), writing that stays off without the new-tests
line whatever the command line says (AC4, AC7), the boundaries of the criteria and of a state (AC5, AC13), a test file the AI
writes into the project (AC10) and the skill's reporting of states that did not verify (AC21). They use the synthetic
adapter and the fake CLI of tests/second_ai_support.py with temporary homes and Git repositories and an injected
platform: no network and no real AI CLI. Each test names the acceptance criteria it covers."""

from __future__ import annotations

import json
import unittest
from typing import Any

from second_ai_support import MODEL, REPO_ROOT, answer, git
from test_second_ai_testing import REVIEW_LINE, TESTING_LINE, SyntheticTestingCase, state, testing_answer


class GateParityTests(SyntheticTestingCase):
    """AC2, AC10: Testing passes through the same gates as a review and ends with the same reasons."""

    def setUp(self) -> None:
        super().setUp()
        self.lines(REVIEW_LINE, TESTING_LINE)

    def both(self, mode: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
        """The review and the testing result when the AI behaves as <mode> says."""
        self.set_mode(answer=testing_answer(), model=MODEL, **mode)
        testing = self.run_testing()
        self.set_mode(answer=answer(), model=MODEL, **mode)
        review = self.run_review()

        return review, testing

    def test_ac2_each_gate_stops_testing_with_the_reason_it_gives_a_review(self) -> None:
        # AC2: same gates, same reasons, in plan and in run; nothing starts.
        cases = {
            "same_ai": ({"conductor": "codex"}, None),
            "nested": ({"env": {**self.env, "IFDEV_SECOND_AI": "1"}}, None),
            "project_forbidden": ({}, lambda: self.lines(REVIEW_LINE, TESTING_LINE, projects=f"- [ ] `{self.repo}`")),
            "project_off": ({}, lambda: (self.repo / "AGENTS.md").write_text("# Instructions\n\nsecond-ai: off\n")),
            "not_installed": ({}, lambda: (self.bin / "codex").unlink()),
            "no_adapter": ({}, lambda: (self.adapters / "sa_adapter_codex.py").unlink()),
        }

        for reason, (options, prepare) in cases.items():
            with self.subTest(reason=reason):
                self.setUp_again()

                if prepare:
                    prepare()

                options = dict(options)
                conductor = options.pop("conductor", "claude")
                second = self.plan(conductor=conductor, **options)["second_validation"]

                self.assertEqual((second["testing"]["state"], second["testing"]["reason"]), ("not_run", reason), second)
                self.assertEqual(second["testing"]["reason"], second["review"]["reason"])
                arguments = self.run_arguments()
                arguments[arguments.index("--conductor") + 1] = conductor
                status, output, errors = self.call(*arguments, **options)

                self.assertEqual((status, errors), (0, ""), output)
                self.assert_not_run(json.loads(output), reason)
                self.assert_nothing_started()

    def setUp_again(self) -> None:
        """Puts back the settings, the adapter, the CLI and the project that a case changed."""
        self.lines(REVIEW_LINE, TESTING_LINE)
        self.write_adapter()
        self.write_cli()
        (self.repo / "AGENTS.md").unlink(missing_ok=True)

    def test_ac10_a_failure_of_the_ai_is_the_reason_a_review_gets(self) -> None:
        # AC10: other outcomes as Review.
        cases = {"not_authenticated": {"auth": 1}, "exit_error": {"exit": 3}, "bad_output": {"raw": "garbage"}}

        for reason, mode in cases.items():
            with self.subTest(reason=reason):
                review, testing = self.both(mode=mode)

                self.assert_not_run(testing, reason)
                self.assert_not_run(review, reason)
                self.assert_scratch_removed()


class WritingStaysOffTests(SyntheticTestingCase):
    """AC4, AC7: without the new-tests line nothing makes a verification write a test (since slice S2, the ticked line
    switches writing on: test_second_ai_writing.py)."""

    def test_ac4_ac7_without_the_new_tests_line_the_schema_has_no_tests(self) -> None:
        # AC4, AC7: the prompt asks for no tests, a tests key is bad_output, nothing is staged.
        result = self.run_testing()

        self.assertEqual(result["status"], "done", result)
        self.assertNotIn("tests", result["result"])
        self.assertEqual(result["result"]["staged"]["state"], "off")
        self.assertNotIn('"tests"', self.records()[-1]["prompt"])
        self.assert_scratch_removed()

        content = "def test_synthetic():\n    assert True\n"
        value = json.loads(testing_answer())
        value["tests"] = [{"path": "tests/test_synthetic.py", "criteria": ["AC1"], "content": content}]
        self.set_mode(answer=json.dumps(value), model=MODEL)

        self.assert_not_run(self.run_testing(), "bad_output")
        self.assert_scratch_removed()
        self.assertFalse((self.repo / "tests").exists())
        self.assertEqual(git(self.repo, "status", "--porcelain", "--untracked-files=all"), "")

    def test_ac4_no_option_of_the_command_line_enables_writing(self) -> None:
        # AC4: no CLI option enables writing; apply without a valid accept file is a usage error.
        cases = {
            "--write": [*self.run_arguments(), "--write"],
            "--tests": [*self.run_arguments(), "--tests", str(self.brief)],
            "--writing": [*self.run_arguments(), "--writing", "on"],
            "--staged": [*self.run_arguments(), "--staged", str(self.tmp)],
            "apply": ["apply", "--conductor", "claude", "--repo", str(self.repo), "--staged", str(self.tmp), "--accept",
                      str(self.brief)],
        }

        for name, arguments in cases.items():
            with self.subTest(case=name):
                status, output, errors = self.call(*arguments)

                self.assertEqual((status, output), (2, ""))
                self.assertTrue(errors.startswith("error: "), errors[:200])

        self.assert_nothing_started()
        self.assert_scratch_removed()

    def test_ac10_a_test_file_the_ai_writes_into_the_project_discards_the_result(self) -> None:
        # AC10: the AI writes no test into the project; a new file there is a tree change, and it stays the user's.
        target = self.repo / "test_synthetic.py"
        self.set_mode(answer=testing_answer(), model=MODEL, actions=[["write", str(target), "def test_x(): pass\n"]])

        self.assert_not_run(self.run_testing(), "tree_changed")
        self.assert_scratch_removed()
        self.assertTrue(target.exists())


class BoundaryTests(SyntheticTestingCase):
    """AC5, AC13: the most criteria and the longest evidence that are still accepted."""

    def test_ac13_fifty_criteria_at_their_bounds_are_accepted_and_each_gets_one_state(self) -> None:
        # AC13, AC5: 50 criteria, identifiers of 16 characters, texts of 2000 characters.
        identifiers = [f"A{index:015d}" for index in range(50)]
        self.criteria = self.write_criteria([{"id": identifier, "text": "x" * 2000} for identifier in identifiers],
                                            "bounds.json")
        self.set_mode(answer=testing_answer(criteria=[state(identifier) for identifier in reversed(identifiers)],
                                            suggested_tests=[]), model=MODEL)

        result = self.run_testing()

        self.assertEqual(result["status"], "done", result)
        self.assertEqual([item["id"] for item in result["result"]["criteria"]], identifiers)

    def test_ac5_evidence_of_2000_characters_is_kept(self) -> None:
        # AC5: bounded evidence, the bound included.
        self.set_mode(answer=testing_answer(criteria=[state("AC1", evidence="e" * 2000), state("AC2")]), model=MODEL)

        self.assertEqual(self.run_testing()["result"]["criteria"][0]["evidence"], "e" * 2000)


class SkillReportingTests(unittest.TestCase):
    """AC21: what did not verify is reported as such and does not prevent COMPLETE."""

    def test_ac21_blocked_not_verifiable_and_not_run_are_no_failed_check(self) -> None:
        skill = (REPO_ROOT / "core/skills/second-ai/SKILL.md").read_text(encoding="utf-8")
        section = skill.split("\n## Each Testing cycle\n", 1)[1].split("\n## ", 1)[0]

        self.assertIn("`blocked` and `not_verifiable` are reported as such, with the evidence", section)
        self.assertIn("None of them, nor a `not_run`, is a failed check, and they do not prevent COMPLETE.", section)
        self.assertIn("A second validation that did not run is a notice and does not prevent COMPLETE.", skill)
