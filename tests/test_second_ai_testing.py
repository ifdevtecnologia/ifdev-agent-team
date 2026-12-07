"""Tests of the second validation of Testing without writing (issue #111, slice S1; decision records 0008 and 0009 and
their amendments of issue #111): `run --kind testing` with `--criteria`, the sandbox chosen per kind and per platform,
the scratch layout shared by every kind, the refusal of a repository a writing sandbox could reach, the instruction
files written during a run, the closed schema of a verification, `plan`, the consent text, the role summary kept
equal to the qa role's file, and the documents. They use the synthetic adapter and the fake CLI of
tests/second_ai_support.py, or the real Codex adapter against the fake `codex` of test_second_ai_codex.py, with
temporary homes and Git repositories and an injected platform: no network and no real AI CLI. Each test names the
acceptance criteria it covers."""

from __future__ import annotations

import contextlib
import json
import os
import re
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest import mock

from second_ai_support import (
    MODEL,
    REPO_ROOT,
    RUNTIME,
    EngineTestCase,
    answer,
    engine,
    finding,
    module,
)
from test_second_ai_codex import ANSWER_FILE, INTERPRETER, CodexTestCase

TESTING_LINE = "- [x] Testing: Codex"
REVIEW_LINE = f"- [x] Review: Codex, model `{MODEL}`, effort `medium`"
OBJECTIVE = "Objective: synthetic objective 7d41."
CRITERIA = [{"id": "AC1", "text": "The synthetic thing works."}, {"id": "AC2", "text": "The synthetic thing fails\tcleanly."}]
VALUE = "synthetic-value-7f3a"
WORKSPACE_WRITE = ["-s", "workspace-write", "-c", "sandbox_workspace_write.exclude_slash_tmp=true", "-c",
                   "sandbox_workspace_write.exclude_tmpdir_env_var=true"]


# The `staged` of a verification without the new-tests line (slice S2).
STAGED_OFF = {"state": "off", "reason": None, "entry": None, "directory": None, "manifest": None, "files": []}


def state(identifier: str, **fields: Any) -> dict[str, Any]:
    value = {"id": identifier, "state": "met", "basis": "executed", "evidence": "python3 -m unittest: OK"}
    value.update(fields)

    return value


def suggested(**fields: Any) -> dict[str, Any]:
    value = {"criteria": ["AC2"], "file": "tests/test_app.py", "title": "Synthetic missing test",
             "description": "Check the synthetic failure path."}
    value.update(fields)

    return value


def testing_answer(**fields: Any) -> str:
    """A valid answer of a verification, with <fields> replaced."""
    value = {"completed": True, "summary": "Verified the synthetic change.", "criteria": [state("AC1"), state("AC2")],
             "findings": [finding()], "suggested_tests": [suggested()]}
    value.update(fields)

    return json.dumps(value)


class TestingCase:
    """Testing ticked for Codex, a brief with only the objective and a criteria file."""

    def setUp(self) -> None:
        super().setUp()
        self.lines(TESTING_LINE)
        self.brief.write_text(OBJECTIVE)
        self.criteria = self.write_criteria(CRITERIA)
        self.set_mode(answer=testing_answer(), model=MODEL)

    def lines(self, *lines: str, projects: str | None = None) -> None:
        self.write_settings(self.settings_text(review="\n".join(lines), projects=projects))

    def write_criteria(self, value: object, name: str = "criteria.json") -> Path:
        path = self.tmp / name
        path.write_bytes(value if isinstance(value, bytes) else json.dumps(value).encode())

        return path

    def run_arguments(self, criteria: Path | None = None) -> list[str]:
        return ["run", "--kind", "testing", "--conductor", "claude", "--repo", str(self.repo), "--base", self.base,
                "--brief", str(self.brief), "--criteria", str(criteria or self.criteria)]

    def run_testing(self, **options: Any) -> dict[str, Any]:
        """`run --kind testing`, which must print exactly one JSON object and exit 0."""
        status, output, errors = self.call(*self.run_arguments(), **options)

        self.assertEqual((status, errors), (0, ""), output)
        self.assertEqual(output.count("\n"), 1, output)

        return json.loads(output)


class SyntheticTestingCase(TestingCase, EngineTestCase):
    pass


class CodexTestingCase(TestingCase, CodexTestCase):
    def run_testing(self, **options: Any) -> dict[str, Any]:
        return super().run_testing(adapters=options.pop("adapters", RUNTIME), **options)


class RunTests(SyntheticTestingCase):
    """AC4, AC5: one start of the AI with the role, the objective, the criteria, the change and the schema without
    writing, and a result of its kind."""

    def test_a_ticked_testing_line_runs_the_ai_once_and_gives_one_state_per_criterion(self) -> None:
        # AC4, AC5
        result = self.run_testing()

        self.assertEqual((result["v"], result["kind"], result["status"], result["reason"], result["ai"]),
                         (1, "testing", "done", None, "codex"), result)
        self.assertEqual((result["sandbox"], result["base"], result["changed_files"], result["diff"]),
                         ("scratch_write", self.base, 0, "embedded"))
        self.assertEqual(result["result"], {"completed": True, "summary": "Verified the synthetic change.",
                                            "criteria": [state("AC1"), state("AC2")], "findings": [finding()],
                                            "suggested_tests": [suggested()], "staged": STAGED_OFF})
        self.assertNotIn("verdict", result["result"])
        self.assertEqual(len(self.records()), 1)
        self.assert_scratch_removed()

    def test_the_states_come_in_the_order_of_the_criteria(self) -> None:
        # AC5
        self.set_mode(answer=testing_answer(criteria=[state("AC2", state="blocked", basis="read", evidence="no network"),
                                                      state("AC1", state="not_verifiable", basis="read")]))

        self.assertEqual([(item["id"], item["state"]) for item in self.run_testing()["result"]["criteria"]],
                         [("AC1", "not_verifiable"), ("AC2", "blocked")])

    def test_the_prompt_has_the_role_the_objective_the_criteria_the_change_and_the_schema(self) -> None:
        # AC4
        (self.repo / "app.txt").write_text("line two\n")
        self.run_testing()
        prompt = self.records()[0]["prompt"]
        nonce = re.search(r"<<<CRITERIA-([0-9a-f]{16})\n", prompt)[1]

        with engine():
            prompts = module("sa_prompt")
            intro, rule = prompts.TESTING_INTRO, prompts.SCRATCH_WRITE_RULE

        self.assertTrue(prompt.startswith(intro), prompt[:200])
        self.assertIn(rule, prompt)
        self.assertNotIn(prompts.READ_ONLY_RULE, prompt)
        self.assertIn(f"<<<BRIEF-{nonce}\n{OBJECTIVE}\nBRIEF-{nonce}>>>", prompt)
        listed = "\n".join(json.dumps(item) for item in CRITERIA)
        self.assertIn(f"<<<CRITERIA-{nonce}\n{listed}\nCRITERIA-{nonce}>>>", prompt)
        self.assertIn(f"<<<DIFF-{nonce}\n", prompt)
        self.assertIn('M\t"app.txt"', prompt)
        self.assertIn('"suggested_tests": [{"criteria"', prompt)
        self.assertIn('Exactly one entry in "criteria" for each criterion listed above', prompt)
        self.assertNotIn('"tests"', prompt)
        self.assertNotIn("confirmations", prompt)

    def test_the_tree_changed_during_the_run_discards_the_result(self) -> None:
        # AC10
        self.set_mode(answer=testing_answer(), actions=[["write", str(self.repo / "app.txt"), "x"]])

        self.assert_not_run(self.run_testing(), "tree_changed")
        self.assert_scratch_removed()

    def test_the_other_outcomes_are_those_of_a_review(self) -> None:
        # AC10
        self.set_mode(answer=testing_answer(), exit=3)
        self.assert_not_run(self.run_testing(), "exit_error")
        self.set_mode(answer=testing_answer(), actions=[["sleep", 5]])
        self.assert_not_run(self.run_testing(timeout=0.5), "timeout")
        self.lines(TESTING_LINE, projects="- [x] `/srv/other` origin `github.com/example/other`")
        self.assert_not_run(self.run_testing(), "no_consent")
        self.lines("- [ ] Testing: Codex")
        self.assert_not_run(self.run_testing(), "off")


class AnswerTests(SyntheticTestingCase):
    """AC6, AC7: an answer that breaks the closed schema without writing is discarded whole."""

    def test_an_answer_that_breaks_the_schema_is_bad_output(self) -> None:
        # AC6, AC7
        value = json.loads(testing_answer())
        cases = {
            "missing id": testing_answer(criteria=[state("AC1")]),
            "duplicate id": testing_answer(criteria=[state("AC1"), state("AC1"), state("AC2")]),
            "unknown id": testing_answer(criteria=[state("AC1"), state("AC2"), state("AC3")]),
            "id of another case": testing_answer(criteria=[state("ac1"), state("AC2")]),
            "unknown state": testing_answer(criteria=[state("AC1", state="passed"), state("AC2")]),
            "unknown basis": testing_answer(criteria=[state("AC1", basis="guessed"), state("AC2")]),
            "extra key in a state": testing_answer(criteria=[{**state("AC1"), "note": "x"}, state("AC2")]),
            "evidence too long": testing_answer(criteria=[state("AC1", evidence="x" * 2001), state("AC2")]),
            "extra top key": json.dumps({**value, "verdict": "approved"}),
            "tests with writing off": json.dumps({**value, "tests": []}),
            "missing suggestions": json.dumps({key: item for key, item in value.items() if key != "suggested_tests"}),
            "suggestion of an unknown criterion": testing_answer(suggested_tests=[suggested(criteria=["AC9"])]),
            "suggestion without criteria": testing_answer(suggested_tests=[suggested(criteria=[])]),
            "suggestion naming a criterion twice": testing_answer(suggested_tests=[suggested(criteria=["AC1", "AC1"])]),
            "too many suggestions": testing_answer(suggested_tests=[suggested()] * 31),
            "marker": testing_answer(summary="process-metrics v1"),
            "empty and not completed": testing_answer(completed=False, findings=[], suggested_tests=[]),
            "empty without a summary": testing_answer(summary=" ", findings=[], suggested_tests=[]),
            "not JSON": "the synthetic thing works",
        }

        for name, text in cases.items():
            with self.subTest(case=name):
                self.set_mode(answer=text)
                self.assert_not_run(self.run_testing(), "bad_output")

    def test_an_answer_without_findings_is_kept_when_completed_or_with_suggestions(self) -> None:
        # AC6
        for fields in ({"findings": [], "suggested_tests": []}, {"completed": False, "findings": []}):
            with self.subTest(fields=fields):
                self.set_mode(answer=testing_answer(**fields))
                self.assertEqual(self.run_testing()["status"], "done")

    def test_texts_are_cleaned_and_paths_outside_the_repository_dropped(self) -> None:
        # AC5
        self.set_mode(answer=testing_answer(criteria=[state("AC1", evidence="ok\u202e sk-" + "a" * 40), state("AC2")],
                                            suggested_tests=[suggested(file="../outside.py")]))
        result = self.run_testing()["result"]

        self.assertEqual(result["criteria"][0]["evidence"], "ok [redacted]")
        self.assertIsNone(result["suggested_tests"][0]["file"])

    def test_the_bound_of_an_answer_depends_on_its_kind(self) -> None:
        # AC6, F6: 3 MiB is a practical bound for a verification; a review keeps 1 MiB.
        with engine():
            answers = module("sa_answer")
            identifiers = tuple(f"AC{index}" for index in range(1, 51))
            # The documented realistic case: 50 criteria with long evidence, 30 findings and 30 suggestions at their
            # bounds, in characters of four bytes of UTF-8.
            wide = "\U0001d538"
            text = json.dumps({
                "completed": True, "summary": wide * 2000,
                "criteria": [state(identifier, evidence=wide * 2000) for identifier in identifiers],
                "findings": [finding(title=wide * 200, explanation=wide * 2000, suggestion=wide * 2000, file=wide * 500)] * 30,
                "suggested_tests": [suggested(criteria=list(identifiers), title=wide * 200, description=wide * 2000,
                                              file=wide * 500)] * 30,
            }, ensure_ascii=False)
            size = len(text.encode())

            self.assertGreater(size, answers.MAX_ANSWER)
            self.assertLess(size, answers.MAX_TESTING_ANSWER)
            self.assertEqual(len(answers.validate(text, "testing", None, identifiers)["criteria"]), 50)
            large = testing_answer(summary="x" * 10, findings=[finding(explanation="y" * 1000)] * 30).replace(
                '"completed"', ' ' * answers.MAX_TESTING_ANSWER + '"completed"', 1)

            with self.assertRaises(answers.BadAnswer):
                answers.validate(large, "testing", None, ("AC1", "AC2"))

            review = answer().replace('"completed"', ' ' * answers.MAX_ANSWER + '"completed"', 1)

            with self.assertRaises(answers.BadAnswer):
                answers.validate(review, "review")


class CriteriaUsageTests(SyntheticTestingCase):
    """AC13: the criteria and the options of each kind; usage errors exit 2 without repeating a value."""

    def test_criteria_that_cannot_be_used_are_a_usage_error_without_values(self) -> None:
        # AC13
        many = [{"id": f"AC{index}", "text": VALUE} for index in range(51)]
        cases = {
            "unreadable": self.tmp / VALUE,
            "a directory": self.tmp,
            "too large": self.write_criteria(b" " * (256 * 1024) + json.dumps(CRITERIA).encode(), "large.json"),
            "not UTF-8": self.write_criteria(b"\xff\xfe" + VALUE.encode(), "binary.json"),
            "not JSON": self.write_criteria(VALUE.encode(), "text.json"),
            "empty list": self.write_criteria([], "empty.json"),
            "not a list": self.write_criteria({"id": "AC1", "text": VALUE}, "object.json"),
            "more than 50": self.write_criteria(many, "many.json"),
            "duplicate ids": self.write_criteria([{"id": "AC1", "text": VALUE}] * 2, "duplicate.json"),
            "ids that differ in case": self.write_criteria([{"id": "AC1", "text": VALUE}, {"id": "ac1", "text": VALUE}],
                                                           "case.json"),
            "invalid id": self.write_criteria([{"id": f"1-{VALUE}", "text": VALUE}], "id.json"),
            "id too long": self.write_criteria([{"id": "A" * 17, "text": VALUE}], "long-id.json"),
            "extra key": self.write_criteria([{"id": "AC1", "text": VALUE, "note": VALUE}], "extra.json"),
            "missing text": self.write_criteria([{"id": "AC1"}], "missing.json"),
            "blank text": self.write_criteria([{"id": "AC1", "text": " \n\t"}], "blank.json"),
            "text too long": self.write_criteria([{"id": "AC1", "text": "x" * 2001}], "long-text.json"),
            "control character": self.write_criteria([{"id": "AC1", "text": f"{VALUE}\u0007"}], "control.json"),
            "bidirectional character": self.write_criteria([{"id": "AC1", "text": f"{VALUE}\u202e"}], "bidi.json"),
            "invisible character": self.write_criteria([{"id": "AC1", "text": f"{VALUE}⠀"}], "invisible.json"),
            "duplicate key": self.write_criteria(f'[{{"id": "AC1", "id": "AC2", "text": "{VALUE}"}}]'.encode(), "key.json"),
        }

        for name, path in cases.items():
            with self.subTest(case=name):
                status, output, errors = self.call(*self.run_arguments(path))
                message = "the criteria file cannot be read" if name in ("unreadable", "a directory") else (
                    "the criteria file is too large" if name == "too large" else "the criteria are not valid")

                self.assertEqual((status, output), (2, ""))
                self.assertTrue(errors.startswith(f"error: {message}\nUsage: second_ai.py check"), errors[:200])
                self.assertNotIn(VALUE, errors)

        self.assert_nothing_started()

    def test_the_options_of_each_kind_are_refused_to_the_others(self) -> None:
        # AC13
        common = ["--conductor", "claude", "--repo", str(self.repo), "--brief", str(self.brief)]
        testing = ["run", "--kind", "testing", *common, "--base", self.base, "--criteria", str(self.criteria)]
        cases = {
            "missing criteria": (["run", "--kind", "testing", *common, "--base", self.base], "missing or unknown arguments"),
            "missing base": (["run", "--kind", "testing", *common, "--criteria", str(self.criteria)],
                             "missing or unknown arguments"),
            "criteria with review": (["run", "--kind", "review", *common, "--base", self.base, "--criteria", str(self.criteria)],
                                     "--criteria is only for --kind testing"),
            "proposal with testing": ([*testing, "--proposal", str(self.brief)], "--proposal is only for --kind architecture"),
            "previous with testing": ([*testing, "--previous", str(self.brief)],
                                      "--previous is only for --kind review or architecture"),
            "unknown kind": (["run", "--kind", "design", *common], "only --kind review, architecture, testing or role is supported"),
        }

        for name, (arguments, message) in cases.items():
            with self.subTest(case=name):
                status, output, errors = self.call(*arguments)

                self.assertEqual((status, output), (2, ""))
                self.assertTrue(errors.startswith(f"error: {message}\nUsage: second_ai.py check"), errors[:200])

        self.assert_nothing_started()


class SandboxTests(SyntheticTestingCase):
    """AC12, F1, F2, F5: the sandbox per kind and platform, the refused locations and the instruction files."""

    def test_testing_asks_for_the_writing_sandbox_only_where_it_was_verified(self) -> None:
        # F1 (owner Q5): elsewhere it runs read-only, with the rule that says so.
        self.assertEqual(self.run_testing()["sandbox"], "scratch_write")
        result = self.run_testing(platform="darwin")
        prompt = self.records()[-1]["prompt"]

        with engine():
            prompts = module("sa_prompt")

        self.assertEqual((result["status"], result["sandbox"]), ("done", "read_only"))
        self.assertIn(prompts.TESTING_READ_ONLY_RULE, prompt)
        self.assertNotIn(prompts.SCRATCH_WRITE_RULE, prompt)

    def test_an_adapter_without_a_sandbox_for_the_kind_has_no_adapter(self) -> None:
        # F1
        self.write_adapter(sandboxes='{"scratch_write": ("linux",)}')
        self.lines(TESTING_LINE, REVIEW_LINE)

        self.assertEqual(self.run_testing()["sandbox"], "scratch_write")
        self.assert_not_run(self.run_testing(platform="darwin"), "no_adapter")
        self.assert_not_run(self.run_review(), "no_adapter")
        self.assertEqual(self.plan(platform="darwin")["second_validation"]["testing"]["reason"], "no_adapter")
        self.assertEqual(len(self.records()), 1)

    def test_a_repository_a_writing_sandbox_could_reach_is_refused_for_testing_only(self) -> None:
        # AC12, AC14
        self.lines(TESTING_LINE, REVIEW_LINE)

        self.assert_not_run(self.run_testing(refused=(str(self.tmp),)), "unsafe_location")
        self.assert_nothing_started()
        self.assertEqual(self.run_testing(refused=(str(self.tmp),), platform="darwin")["status"], "done")
        self.set_mode(answer=answer())
        self.assertEqual(self.run_review(refused=(str(self.tmp),))["status"], "done")

    def test_the_refused_roots_are_the_scratch_base_tmp_and_the_session_tmpdir(self) -> None:
        # AC12, F5
        with engine():
            process = module("sa_process")
            base, tmp, session = "/srv/synthetic/base", os.path.realpath("/tmp"), "/srv/synthetic/session"

            for repository in (f"{base}/repo", base, f"{tmp}/repo", f"{session}/repo"):
                with self.subTest(repository=repository), mock.patch.dict(os.environ, {"TMPDIR": session}):
                    with self.assertRaises(process.UnsafeLocation):
                        process.check_writable_location((repository,), base)

            with mock.patch.dict(os.environ, {"TMPDIR": session}):
                process.check_writable_location(("/srv/synthetic/repo", f"{base}-other/repo"), base)

            with mock.patch.dict(os.environ, {}, clear=True):
                process.check_writable_location((f"{session}/repo",), base)

            process.check_writable_location((f"{tmp}/repo",), base, ())

    def test_the_layout_puts_home_and_tmpdir_in_the_working_directory_and_the_answer_beside_it(self) -> None:
        # AC12, F2
        self.run_testing()
        record = self.records()[0]
        work = Path(record["cwd"])

        self.assertEqual((record["env"]["HOME"], record["env"]["TMPDIR"]), (str(work / "home"), str(work / "tmp")))
        self.assertEqual(sorted(record["cwd_entries"]), ["home", "tmp"])
        self.assertEqual(record["home_entries"], [])

    def test_instruction_files_written_during_a_run_discard_the_result(self) -> None:
        # F2, H10
        for name, action in (("AGENTS.md", ["write", "AGENTS.md", "x"]), ("case", ["write", "agents.OVERRIDE.md", "x"]),
                             (".agents in home", ["makedirs", "home/.agents/skills"]), (".codex", ["makedirs", ".codex"])):
            with self.subTest(case=name):
                self.set_mode(answer=testing_answer(), actions=[action])

                self.assert_not_run(self.run_testing(), "instructions_written")
                self.assert_scratch_removed()

        self.set_mode(answer=testing_answer(), actions=[["write", "notes.txt", "x"], ["makedirs", "home/.cache"]])
        self.assertEqual(self.run_testing()["status"], "done")

    def test_a_home_or_tmpdir_that_is_no_longer_a_real_directory_discards_the_result(self) -> None:
        # F18: a link there would let the AI load, or its commands write, what lies elsewhere.
        elsewhere = self.tmp / "elsewhere"
        elsewhere.mkdir()

        for name in ("home", "tmp"):
            with self.subTest(directory=name):
                swap = f"import os; os.rmdir({name!r}); os.symlink({str(elsewhere)!r}, {name!r})"
                self.set_mode(answer=testing_answer(), actions=[["run", [sys.executable, "-IS", "-c", swap]]])

                self.assert_not_run(self.run_testing(), "instructions_written")
                self.assert_scratch_removed()
                self.assertTrue(elsewhere.is_dir())

    def test_a_home_that_cannot_be_listed_discards_the_result(self) -> None:
        # F23
        self.set_mode(answer=testing_answer(), actions=[["chmod", "home", 0]])

        self.assert_not_run(self.run_testing(), "instructions_written")
        self.assert_scratch_removed()

    def test_the_order_of_the_reasons_after_the_run(self) -> None:
        # F23: tree_changed first, then instructions_written, then the run's own outcome (docs/second-ai.md).
        written = ["write", "AGENTS.md", "x"]
        cases = {
            "tree_changed": ({"actions": [written, ["write", str(self.repo / "app.txt"), "x"]]}, {}),
            "instructions_written before timeout": ({"actions": [written, ["sleep", 5]]}, {"timeout": 0.5}),
            "instructions_written before exit_error": ({"actions": [written], "exit": 3}, {}),
            "instructions_written before bad_output": ({"actions": [written], "raw": "not json"}, {}),
        }

        for name, (mode, options) in cases.items():
            with self.subTest(case=name):
                self.set_mode(answer=testing_answer(), **mode)

                self.assert_not_run(self.run_testing(**options), name.split(" ")[0])
                self.assert_scratch_removed()

    def test_a_review_is_not_judged_by_what_its_working_directory_holds(self) -> None:
        # AC14: a read-only sandbox lets no command write there.
        self.lines(REVIEW_LINE)
        self.set_mode(answer=answer(), actions=[["write", "AGENTS.md", "x"]])

        self.assertEqual(self.run_review()["status"], "done")


class ScratchTests(unittest.TestCase):
    """F18, F20: the checks of the scratch directory after a run and its removal, in a temporary directory."""

    def setUp(self) -> None:
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.tmp = Path(temporary.name)
        context = engine()
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        self.process = module("sa_process")
        self.scratch = self.process.make_scratch(str(self.tmp))
        # Outside the scratch directory, without write permission: its mode must never change.
        self.outside = self.tmp / "outside"
        self.outside.mkdir()
        (self.outside / "kept.txt").write_text("synthetic")
        self.outside.chmod(0o500)
        self.addCleanup(self.outside.chmod, 0o700)

    def outside_mode(self) -> int:
        return stat.S_IMODE(self.outside.stat().st_mode)

    def test_a_home_or_tmpdir_of_another_owner_counts_as_written(self) -> None:
        # F18
        self.assertFalse(self.process.instructions_written(self.scratch))

        with mock.patch.object(os, "geteuid", return_value=os.geteuid() + 1):
            self.assertTrue(self.process.instructions_written(self.scratch))

    def test_a_missing_tmpdir_counts_as_written(self) -> None:
        # F18
        os.rmdir(self.scratch.tmp)

        self.assertTrue(self.process.instructions_written(self.scratch))

    def test_the_removal_never_changes_what_a_link_points_to(self) -> None:
        # F20: a link present from the start, and one swapped in for a directory after it was listed or checked.
        swapped = Path(self.scratch.work) / "swapped"
        real_scandir, real_islink = os.scandir, os.path.islink

        def swap() -> None:
            if os.path.isdir(swapped) and not real_islink(swapped):
                swapped.rmdir()
                swapped.symlink_to(self.outside)

        class Listing:
            """os.scandir that swaps the link in once the directory holding it was listed."""

            def __init__(self, path: Any = ".") -> None:
                with real_scandir(path) as entries:
                    self.entries = list(entries)

                if any(entry.name == swapped.name for entry in self.entries):
                    swap()

            def __enter__(self) -> Listing:
                return self

            def __exit__(self, *_: object) -> None:
                pass

            def __iter__(self) -> Any:
                return iter(self.entries)

            def close(self) -> None:
                pass

        def islink(path: Any) -> bool:
            # The check saw a directory; the link arrives right after it.
            seen = real_islink(path)

            if os.fspath(path) == str(swapped):
                swap()

            return seen

        cases = {
            "present from the start": (),
            "swapped after the listing": ((os, "scandir", Listing),),
            "swapped after the check": ((os.path, "islink", islink),),
        }

        for name, patches in cases.items():
            with self.subTest(case=name):
                scratch = self.process.make_scratch(str(self.tmp))
                swapped = Path(scratch.work) / "swapped"

                if patches:
                    swapped.mkdir()
                else:
                    swapped.symlink_to(self.outside)

                with contextlib.ExitStack() as stack:
                    for target, attribute, value in patches:
                        stack.enter_context(mock.patch.object(target, attribute, value))

                    self.process.remove_scratch(scratch)

                self.assertFalse(os.path.lexists(scratch.root))
                self.assertEqual(self.outside_mode(), 0o500)
                self.assertEqual((self.outside / "kept.txt").read_text(), "synthetic")

    def test_the_removal_unlocks_what_the_process_left_without_permissions(self) -> None:
        # F20: the directories are still reached, also one without read permission.
        locked = Path(self.scratch.work) / "a"
        (locked / "b").mkdir(parents=True)
        (locked / "b" / "file").write_text("x")
        (locked / "b").chmod(0)
        locked.chmod(0o500)
        Path(self.scratch.home).chmod(0)

        self.process.remove_scratch(self.scratch)

        self.assertFalse(os.path.lexists(self.scratch.root))


class AdapterContractTests(unittest.TestCase):
    """F1: the adapter contract gains SANDBOXES, and the engine resolves the sandbox of each kind."""

    def test_the_sandboxes_of_an_adapter_are_checked_and_resolved(self) -> None:
        with engine():
            adapters = module("sa_adapters")

            def adapter(value: object) -> Any:
                return type("Adapter", (), {"SANDBOXES": value})

            for value in (None, [], {"other": None}, {"read_only": ()}, {"read_only": ("",)}, {"read_only": "linux"}):
                with self.subTest(value=value):
                    self.assertFalse(adapters._valid_sandboxes(value))

            codex = adapter({"read_only": None, "scratch_write": ("linux",)})
            self.assertEqual(adapters.sandbox(codex, "scratch_write", "linux"), "scratch_write")
            self.assertEqual(adapters.sandbox(codex, "scratch_write", "darwin"), "read_only")
            self.assertEqual(adapters.sandbox(codex, "read_only", "linux"), "read_only")
            self.assertIsNone(adapters.sandbox(adapter({"read_only": ("linux",)}), "read_only", "win32"))
            self.assertIsNone(adapters.sandbox(adapter({}), "scratch_write", "linux"))


class CodexTestingTests(CodexTestingCase):
    """AC12, AC14: the real Codex adapter, its command for each sandbox and the answer file beside the working
    directory."""

    def test_testing_on_linux_runs_workspace_write_bounded_to_the_working_directory(self) -> None:
        # AC12
        result = self.run_testing()
        record = self.records()[0]
        work = record["cwd"]

        self.assertEqual((result["status"], result["sandbox"], result["read_scope"]), ("done", "scratch_write", "user_files"))
        self.assertEqual(record["argv"], ["exec", *WORKSPACE_WRITE, "--ephemeral", "--ignore-user-config",
                                          "--skip-git-repo-check", "--json", "-o",
                                          os.path.join(os.path.dirname(work), "out", ANSWER_FILE), "-"])
        self.assertEqual((record["env"]["HOME"], record["env"]["TMPDIR"]), (f"{work}/home", f"{work}/tmp"))
        self.assertNotIn("--dangerously-bypass-approvals-and-sandbox", record["argv"])
        self.assertNotIn("danger-full-access", record["argv"])
        self.assert_scratch_removed()

    def test_testing_elsewhere_and_a_review_run_read_only(self) -> None:
        # AC12, AC14, F1
        result = self.run_testing(platform="darwin")
        record = self.records()[-1]

        self.assertEqual((result["status"], result["sandbox"]), ("done", "read_only"))
        self.assertEqual(record["argv"], self.expected_arguments(record["cwd"]))
        self.lines(REVIEW_LINE)
        self.set_mode(answer=answer())
        review = self.run_review()
        record = self.records()[-1]

        self.assertEqual((review["status"], review["sandbox"]), ("done", "read_only"))
        self.assertEqual(record["argv"], self.expected_arguments(record["cwd"], "-m", MODEL, "-c",
                                                                 'model_reasoning_effort="medium"'))

    def test_a_review_result_keeps_its_keys(self) -> None:
        # AC14, F13: the keys, values and meaning a review result had are unchanged; only the new sandbox key and, with
        # slice S2, leftover_staged, always empty for a review, are added.
        self.lines(REVIEW_LINE)
        self.set_mode(answer=answer())
        result = self.run_review()

        self.assertEqual(list(result), ["v", "kind", "status", "reason", "ai", "requested_model", "requested_effort",
                                        "model_confirmation", "read_scope", "sandbox", "duration_s", "base", "change",
                                        "changed_files", "diff", "ignored_changes", "ignored_check", "leftover_scratch",
                                        "leftover_staged", "result"])
        self.assertEqual(result["leftover_staged"], [])
        self.assertEqual(result["result"], {"completed": True, "summary": "Checked the synthetic change.",
                                            "findings": [finding()]})

    def test_an_answer_past_a_mebibyte_is_read_for_testing_and_refused_for_a_review(self) -> None:
        # AC6, AC14: the adapter reads up to the largest bound; each kind checks its own.
        padding = " " * (1024 * 1024)
        self.set_mode(answer=padding + testing_answer())
        self.assertEqual(self.run_testing()["status"], "done")
        self.lines(REVIEW_LINE)
        self.set_mode(answer=padding + answer())
        self.assert_not_run(self.run_review(), "bad_output")


class PlanTests(SyntheticTestingCase):
    """AC2, AC3: plan reports Testing like the other lines, without writing, and the consent text says what a
    Testing cycle sends and may run."""

    def test_plan_reports_testing_on_its_own_and_whether_it_writes(self) -> None:
        # AC2; slice S2 flips F7: writing follows the new-tests line.
        self.lines(TESTING_LINE, "- [x] Testing may write new tests")
        second = self.plan()["second_validation"]

        self.assertEqual(list(second), ["architecture", "review", "testing"])
        self.assertEqual(second["testing"], {"state": "ready", "reason": None, "ai": "codex", "model": None, "effort": None,
                                             "read_scope": "project_only", "sandbox": "scratch_write", "writing": True})
        self.assertEqual(second["review"], {"state": "off", "reason": "off"})
        self.lines(TESTING_LINE)
        self.assertFalse(self.plan()["second_validation"]["testing"]["writing"])
        self.lines(TESTING_LINE, "- [x] Testing may write new tests")
        self.assertEqual(self.plan(platform="darwin")["second_validation"]["testing"]["sandbox"], "read_only")
        self.lines(REVIEW_LINE, "- [ ] Testing: Codex")
        second = self.plan()["second_validation"]
        self.assertEqual((second["review"]["state"], second["testing"]), ("ready", {"state": "off", "reason": "off",
                                                                                    "writing": False}))
        self.lines(TESTING_LINE)
        self.assertEqual(self.plan(conductor="codex")["second_validation"]["testing"]["reason"], "same_ai")
        self.lines(TESTING_LINE, projects="- [x] `/srv/other` origin `github.com/example/other`")
        self.assertEqual(self.plan()["second_validation"]["testing"]["reason"], "no_consent")
        self.assert_not_run(self.run_testing(), "no_consent")
        self.assert_nothing_started()

    def test_every_testing_entry_of_a_plan_says_it_does_not_write(self) -> None:
        # F14, F21: also when a gate before the settings stopped it.
        self.write_settings("invalid\n")
        cases = {"settings_invalid": {}, "nested": {"env": {**self.env, "IFDEV_SECOND_AI": "1"}}}

        for reason, options in cases.items():
            with self.subTest(reason=reason):
                second = self.plan(**options)["second_validation"]

                self.assertEqual(second["testing"], {"state": "not_run", "reason": reason, "writing": False})
                self.assertEqual(second["review"], {"state": "not_run", "reason": reason})

        (self.home / ".config/ifdev-agent-team/config.md").unlink()
        self.assertEqual(self.plan()["second_validation"]["testing"], {"state": "not_run", "reason": "no_file",
                                                                       "writing": False})
        self.assert_nothing_started()

    def test_plan_refuses_the_interpreter_when_only_testing_would_run(self) -> None:
        # AC2
        venv = (("sys", "prefix", str(self.tmp / "venv")),)
        status, output, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo), patches=venv)

        self.assertEqual((status, output, errors), (2, "", INTERPRETER))
        status, output, errors = self.call("plan", "--conductor", "codex", "--repo", str(self.repo), patches=venv)
        self.assertEqual((status, errors), (0, ""))
        self.assertEqual(json.loads(output)["second_validation"]["testing"]["reason"], "same_ai")
        status, output, errors = self.call(*self.run_arguments(), patches=venv)
        self.assertEqual((status, output, errors), (2, "", INTERPRETER))
        self.assert_nothing_started()

    def test_the_consent_text_for_testing_alone_says_what_a_cycle_sends_and_runs(self) -> None:
        # AC3
        self.lines(TESTING_LINE, projects="- [x] `/srv/other` origin `github.com/example/other`")
        text = self.plan()["project"]["consent_text"]

        for part in ("At each Testing cycle it sends Codex the objective, the acceptance criteria and the same list, diff "
                     "and new files as at a review", "may run the project's commands and tests in its sandbox, without "
                     "network", "what they print goes to its provider too", "The project's code then runs with the same read access as "
                     "Codex, so do not allow Testing on code you do not trust", "tests that Codex proposes may be added to "
                     "the project once the team's reviewer, an AI agent, approves them",
                     # #111 F28
                     "the team's QA then runs them with your full privileges, outside any sandbox",
                     # #111 F44
                     "Those files are written by Codex, may repeat what it read, and are committed and pushed with the "
                     "change", "not all personal data",
                     "(Architecture, Review, Testing)", "at the time of a review or of a Testing cycle"):
            self.assertIn(part, text)

        self.assertEqual(text.count("May Codex review this project?"), 1)


class RoleDriftTests(unittest.TestCase):
    """The role summary of a verification keeps the scenario categories of the qa role's own file."""

    def test_the_scenario_categories_are_those_of_the_qa_role(self) -> None:
        agent = (REPO_ROOT / "core/agents/qa.md").read_text(encoding="utf-8")
        item = re.search(r"(?m)^2\. Turn the objective into a short list of scenarios: (.*?)\.", agent)[1]
        categories = [part.strip() for part in re.split(r", (?![^(]*\))| and (?![^(]*\))", item)]

        self.assertEqual(categories, ["happy paths", "validation failures", "error paths", "boundaries",
                                      "authorization (allowed and denied access)", "state transitions",
                                      "regressions of nearby behavior"])

        with engine():
            role = " ".join(module("sa_prompt").TESTING_INTRO.split())

        for category in categories:
            self.assertIn(category, role)


class DocumentationTests(unittest.TestCase):
    """AC16, AC18 to AC24: the skill, the always-loaded sentence, the guide, the decision records, the example and the
    changelog."""

    def read(self, rel: str) -> str:
        return (REPO_ROOT / rel).read_text(encoding="utf-8")

    def test_the_skill_runs_one_verification_per_qa_cycle_beside_qa(self) -> None:
        # AC16, AC18 to AC22
        skill = self.read("core/skills/second-ai/SKILL.md")
        section = skill.split("\n## Each Testing cycle\n", 1)[1].split("\n## ", 1)[0]

        for part in ("only when the `qa` agent runs", "after the `reviewer` and the specialized reviewers have no material "
                     "findings left", "before the `qa` agent starts", "only the objective", "--criteria <file>",
                     "run --kind testing", "--base <default branch>", "without `--previous`",
                     "Do not change the working tree until it returns", "(mode 0700)", "writes no test",
                     "never replaces a result or a check of the `qa` agent", "per criterion",
                     "your decision on each divergence, with its reason", "`blocked` and `not_verifiable`",
                     "a finding for the Dev", "never weakened", "the ask-before-run rule",
                     "Remove the brief, the criteria file and their directory once the run returns"):
            self.assertIn(part, section)

        self.assertIn("4. Testing `ready`", skill)
        self.assertNotIn("Testing is `not_supported_yet`", skill)
        # F19: the main agent waits for the run, which never blocks when interrupted.
        self.assertIn("wait for it to return before the `qa` agent starts", section)
        self.assertIn("run it in the background and wait for it to return", section)
        self.assertIn("An interrupted run (exit status 130, 143 or 129, with `error: interrupted`) is reported as not run",
                      section)
        self.assertNotIn("foreground", skill)
        # F22: merging with a reviewer's findings is for a review or an architecture review.
        using = skill.split("\n## Using the result\n", 1)[1].split("\n## ", 1)[0]
        self.assertIn("For a review or an architecture review, merge them with the `reviewer`'s or the "
                      "`architecture-reviewer`'s", using)
        self.assertIn("a Testing cycle follows its own section", using)
        self.assertNotRegex(skill, r"(?i)process[- ]metrics")

    def test_the_always_loaded_sentence_covers_testing(self) -> None:
        # AC23
        sentence = ("another AI also reviews the change and each architecture proposal and checks the change against the "
                    "acceptance criteria in each Testing cycle, which never replaces a role, approves or blocks the delivery.")

        for rel in ("core/instructions.md", "dist/claude/CLAUDE.md", "dist/codex/AGENTS.md"):
            line = [item for item in self.read(rel).split("\n") if item.startswith("**Second validation.**")]

            self.assertEqual(len(line), 1, rel)
            self.assertIn(sentence, line[0], rel)
            self.assertNotRegex(line[0], r"(?i)process[- ]metrics")

    def test_the_guide_describes_the_verification(self) -> None:
        # AC24
        guide = self.read("docs/second-ai.md")

        for part in ("run --kind testing --conductor claude --repo . --base main --brief /path/to/brief.md --criteria "
                     "/path/to/criteria.json", "### The verification of a change against its criteria", "`--criteria` (testing only, required)",
                     "`scratch_write`", "sandbox_workspace_write.exclude_slash_tmp=true", "| `instructions_written` |",
                     "`not_verifiable`", "at most 3 MiB for a verification", "It never writes into the project",
                     "the same line covers every kind", "Testing may write new tests: yes`",
                     # F10 to F13, F17 to F19, F22, F23
                     "the project's code then runs with the same read access as the AI, so Testing is not to be allowed "
                     "on code you do not trust", "### Proposed tests",
                     "A verification also sends the acceptance criteria of its `--criteria` file, and in a Testing cycle "
                     "what the project's commands and tests print", "in `work/home` and `work/tmp`, what its commands and "
                     "the project's tests wrote (caches, outputs, copies of the data they read)",
                     "a consumer ignores the keys it does not know", "`v` changes only when a key or a value is removed, "
                     "renamed or changes meaning", "present in its working directory or `HOME` at the end of the run",
                     "a `HOME` or `TMPDIR` that is no longer a real directory of yours",
                     "After the run, `tree_changed` comes first, then `instructions_written`, then the run's own outcome",
                     "whether Codex's own process reads or writes the `HOME`, the `TMPDIR` or the working directory, or "
                     "runs `git` there, after the first command", "waits for it to return before the `qa` agent starts",
                     "An interrupted run (exit status 130, 143 or 129, `error: interrupted`) is reported as not run",
                     "for a review or an architecture review, it merges duplicate findings"):
            self.assertIn(part, guide)

        self.assertNotIn("in the foreground", guide)
        self.assertNotIn("(in a later release)", guide)
        self.assertNotIn("writes no test yet", guide)
        self.assertNotIn("new tests: yes (not supported yet)", guide)
        self.assertNotIn("written in its working directory or `HOME` during the run", guide)

    def test_the_decision_records_hold_the_accepted_amendment(self) -> None:
        # AC24
        decision = self.read("docs/decisions/0008-second-ai.md")
        marker = "**Amendment (2026-12-05, issue #111).**"

        self.assertIn("- **Amended by:** 0009 (settings file, code location and consent).\n", decision)
        self.assertRegex(decision, r"(?m)^- \*\*Status:\*\* Accepted")
        self.assertGreaterEqual(decision.count(marker), 1)
        # Slice S2: the amendment describes apply and the proposed tests as they are, not for a later release.
        self.assertIn("`apply --conductor <ai> --repo <dir> --staged <dir>", decision.split(marker, 1)[1])
        self.assertNotIn("later release", decision)

        record = self.read("docs/decisions/0009-toolkit-settings.md")
        self.assertIn(marker, record)
        self.assertRegex(record, r"(?m)^- \*\*Status:\*\* Accepted")
        self.assertNotIn("\n---\n", record)

    def test_the_example_and_the_changelog(self) -> None:
        # AC24: no managed item.
        example = self.read("config.example.md")
        self.assertIn("<!-- Testing checks the change against the acceptance criteria in each Testing cycle; with the new-tests "
                      "line it may also propose new test files, written only once the team's reviewer approves them. -->\n",
                      example)
        self.assertIn("<!-- A new-tests line ticked before this release now lets it propose new test files in each qa cycle",
                      example)
        self.assertIn("<!-- - [x] Testing: Codex -->\n", example)
        # F9: a line ticked before this release runs now.
        self.assertIn("<!-- A Testing line ticked before this release now runs in each qa cycle of an allowed project and "
                      "runs the project's tests, whose output goes to the provider; untick it to keep it off. -->\n", example)
        unreleased = self.read("CHANGELOG.md").split("\n## ")[1]
        added, upgrade = unreleased.split("### Upgrade")
        added, changed = added.split("### Changed")

        self.assertIn("- Second validation of Testing by Codex:", added)
        self.assertIn("run --kind testing", added)
        self.assertNotIn("Testing by Codex", upgrade)
        self.assertIn("If you ticked `- [x] Testing: Codex` before this release", upgrade)
        self.assertIn("Untick the line to keep it off.", upgrade)
        # Slice S2: a new-tests line ticked earlier now proposes tests.
        self.assertIn("If you ticked `- [x] Testing may write new tests` before this release", upgrade)
        self.assertIn("- Proposed tests from the second validation of Testing:", added)
        self.assertIn("second_ai.py apply", added)
        self.assertNotIn("stays\n  not supported yet", added)
        # F15, F16: the changes to existing contracts are under Changed, the adapter's among them.
        for part in ("has a new `sandbox` key", "`v` changes\n  only when a key or a value is removed", "`work/home`",
                     "`out/codex-answer.txt`", "requires `SANDBOXES`", 'Add `SANDBOXES = {"read_only": None}`',
                     "also when `nested`, `no_file` or `settings_invalid` stopped it"):
            self.assertIn(part, changed)

        for part in ("`sandbox` key", "SANDBOXES"):
            self.assertNotIn(part, added.split("- Second validation of Testing by Codex:")[1].split("\n- ")[0])
        self.assertEqual(sorted(path.name for path in RUNTIME.glob("*.py")), sorted(
            f"{name}.py" for name in ("second_ai", "sa_adapter_codex", "sa_adapters", "sa_answer", "sa_change", "sa_gate", "sa_git",
                                      "sa_guard", "sa_phases", "sa_process", "sa_project", "sa_prompt", "sa_roles", "sa_run",
                                      "sa_tests")))


if __name__ == "__main__":
    unittest.main()
