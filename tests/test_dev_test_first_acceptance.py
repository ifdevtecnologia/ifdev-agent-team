"""Acceptance tests of test-first development for the Dev role (issue #153), from its acceptance criteria.

The red → green → refactor cycle is defined once, in the `testing` rule (AC1 to AC4 and AC6), and the `dev` agent, the
`devops` skill and the `verify-changes` skill cite it without copying it (AC5). The generated targets carry the new
instructions and the changelog announces them (AC7). Expected phrases are literal on purpose.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

CYCLE = "red → green → refactor"
RED = "**Red:** write or adjust the test first, run it and see it fail for the expected reason"
GREEN = "**Green:** implement the minimum change that makes it pass."
REFACTOR = "**Refactor:** simplify only with the tests green, and rerun them."
REGRESSION = "For a bug fix, the red test is the regression test above, the one the `debugger` agent proposed when it ran"
EXCEPTIONS = ("a refactoring without behavior change, which follows the `safe-refactor` skill", "documentation",
              "static declarative configuration", "generated code", "a boundary that cannot be exercised locally")
EXCEPTION_RECORD = "record the reason in the report, as for any exception above"
EVIDENCE = ("for each behavior, the test written first and the failure observed before the implementation (command and"
            " summarized result), or its exception")
REVIEW = ("The independent reviewer and QA check that record and the test coverage, without reconstructing the commit"
          " order.")
# Sentences of the rule that other tests and roles rely on, kept verbatim.
KEPT = (
    "| Bug fixes | A regression test that fails before the fix and passes afterward whenever technically feasible. |",
    "When deciding not to add tests for changed executable code, explicitly state the affected behavior",
    "**Dev role (the implementer), each cycle:** the tests for the changed behavior and the impacted regression and"
    " local checks.",
)

DEV_STEP = ("Work test first, red → green → refactor, as the `testing` rule describes: for every new or changed behavior,"
            " including negative and edge cases and a bug's regression test, write or adjust the test and see it fail"
            " before writing the code that makes it pass, or record the exception that rule allows.")
DEV_IMPLEMENT = "Implement the smallest coherent change that meets the objective"
DEV_OUTPUT = "tests added or updated, the test-first record the `testing` rule asks for (or its exception), every check you ran"
VERIFY = ("When verifying the Dev role's work, check its test-first record (the test written first and its observed"
          " failure, or the exception) as defined in `testing.md`, from its report rather than the commit order; when"
          " you run this skill on your own work as the Dev role, make sure your report carries it.")
CHANGELOG_OPENING = "The `dev`, and the main agent when it holds the Dev role, now develops test first"
DEVOPS = "Add or update automated checks for every new or changed behavior, test first where the `testing` rule asks for it"


def read(relative: str) -> str:
    return (REPO_ROOT / relative).read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


def changelog_entries(changelog: str, opening: str) -> list[tuple[str, str]]:
    """Each entry of <changelog> that starts with <opening>, flattened, with the level-3 heading it sits under."""
    found = []
    heading = ""

    for block in re.split(r"\n(?=- |#)", changelog):
        if block.startswith("#"):
            heading = block.split("\n", 1)[0]
            continue

        if flat(block[2:]).startswith(opening):
            found.append((heading, flat(block)))

    return found


def section(text: str, heading: str) -> str:
    """The body of the level-2 <heading> of <text>, up to the next level-1 or level-2 heading."""
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^#{{1,2}} |\Z)", text, re.MULTILINE | re.DOTALL)

    return match.group(1) if match else ""


class TestingRuleTests(unittest.TestCase):
    """AC1 to AC4 and AC6: the cycle, the regression test, the exceptions, the evidence and how it is checked."""

    def setUp(self) -> None:
        self.rule = read("core/rules/testing.md")
        self.test_first = section(self.rule, "Test first")

    def test_the_rule_has_a_test_first_section_before_validation_and_reporting(self) -> None:
        self.assertNotEqual(self.test_first, "")
        self.assertLess(self.rule.index("\n## Test first\n"), self.rule.index("\n## Validation and reporting\n"))

    def test_the_section_defines_the_red_green_refactor_cycle_in_order(self) -> None:
        self.assertIn(CYCLE, self.test_first)
        positions = [self.test_first.index(step) for step in (RED, GREEN, REFACTOR)]

        self.assertEqual(positions, sorted(positions))

    def test_a_bug_fix_starts_from_its_failing_regression_test(self) -> None:
        self.assertIn(REGRESSION, self.test_first)

    def test_the_exceptions_are_named_and_recorded(self) -> None:
        for exception in EXCEPTIONS:
            with self.subTest(exception=exception):
                self.assertIn(exception, self.test_first)

        self.assertIn(EXCEPTION_RECORD, self.test_first)

    def test_the_report_carries_the_evidence_and_reviewers_check_it(self) -> None:
        self.assertIn(EVIDENCE, self.test_first)
        self.assertIn(REVIEW, self.test_first)

    def test_the_sentences_other_texts_rely_on_are_kept(self) -> None:
        for sentence in KEPT:
            with self.subTest(sentence=sentence[:40]):
                self.assertIn(sentence, self.rule)


class CitingTextTests(unittest.TestCase):
    """AC1, AC4 and AC5: the `dev`, the `devops` skill and the `verify-changes` skill cite the rule, never copy it."""

    def setUp(self) -> None:
        self.dev = read("core/agents/dev.md")

    def test_the_dev_works_test_first_before_implementing(self) -> None:
        steps = section(self.dev, "How to work")

        self.assertIn(DEV_STEP, steps)
        self.assertLess(steps.index(DEV_STEP), steps.index(DEV_IMPLEMENT))

    def test_the_dev_reports_the_test_written_first_or_the_exception(self) -> None:
        self.assertIn(DEV_OUTPUT, section(self.dev, "Output"))

    def test_verify_changes_checks_the_record_from_the_report(self) -> None:
        self.assertIn(VERIFY, read("core/skills/verify-changes/SKILL.md"))

    def test_the_devops_skill_refers_to_the_rule_and_its_agent_is_unchanged(self) -> None:
        self.assertIn(DEVOPS, read("core/skills/devops/SKILL.md"))
        self.assertNotIn("test first", read("core/agents/devops.md").lower())

    def test_no_citing_text_copies_a_line_of_the_rule_section(self) -> None:
        rule_lines = {line.strip() for line in section(read("core/rules/testing.md"), "Test first").splitlines()
                      if len(line.strip()) >= 60}

        self.assertNotEqual(rule_lines, set())

        for path in ("core/agents/dev.md", "core/agents/devops.md", "core/skills/devops/SKILL.md",
                     "core/skills/verify-changes/SKILL.md"):
            with self.subTest(path=path):
                text = read(path)

                self.assertEqual({line for line in rule_lines if line in text}, set())
                self.assertNotIn("see it fail for the expected reason", text)


class GeneratedTargetTests(unittest.TestCase):
    """AC5 and AC7: the generated targets carry the rule and the `dev`'s new instructions."""

    def test_the_codex_instructions_embed_the_rule_section(self) -> None:
        test_first = section(read("dist/codex/AGENTS.md"), "Test first")

        for phrase in (CYCLE, RED, GREEN, REFACTOR, REGRESSION, EVIDENCE, REVIEW):
            with self.subTest(phrase=phrase[:40]):
                self.assertIn(phrase, test_first)

    def test_the_generated_dev_agents_carry_the_step_and_the_output(self) -> None:
        for path in ("dist/claude/agents/dev.md", "dist/codex/agents/dev.toml"):
            text = read(path)

            for phrase in (DEV_STEP, DEV_OUTPUT):
                with self.subTest(path=path, phrase=phrase[:40]):
                    self.assertIn(phrase, text)

    def test_the_generated_dev_reviewer_does_not_take_the_dev_steps(self) -> None:
        for path in ("dist/claude/agents/dev-reviewer.md", "dist/codex/agents/dev-reviewer.toml"):
            with self.subTest(path=path):
                self.assertNotIn(DEV_STEP, read(path))

    # Added by the independent QA (issue #153): the order of the generated steps and the reviewer and QA citing the rule.
    def test_the_generated_dev_agents_implement_right_after_the_test_first_step(self) -> None:
        for path in ("dist/claude/agents/dev.md", "dist/codex/agents/dev.toml"):
            with self.subTest(path=path):
                lines = read(path).splitlines()
                step = next((i for i, line in enumerate(lines) if line == f"3. {DEV_STEP}"), None)

                self.assertIsNotNone(step)
                self.assertTrue(lines[step + 1].startswith(f"4. {DEV_IMPLEMENT}"), lines[step + 1])

    def test_the_generated_reviewer_and_qa_cite_the_rule_without_the_dev_step(self) -> None:
        # AC6: they check the Dev's record through the `testing` rule; they do not take the Dev's step.
        for path in ("dist/claude/agents/dev-reviewer.md", "dist/codex/agents/dev-reviewer.toml",
                     "dist/claude/agents/qa.md", "dist/codex/agents/qa.toml"):
            with self.subTest(path=path):
                text = read(path)

                self.assertNotIn(DEV_STEP, text)
                self.assertIn("the `testing` rule", text)


class ChangelogTests(unittest.TestCase):
    """AC7: one Changed entry announces test first for the Dev, found by its own text rather than its position, so a
    later entry or a release that empties Unreleased does not break it."""

    def test_one_changed_entry_announces_test_first_for_the_dev(self) -> None:
        entries = changelog_entries(read("CHANGELOG.md"), CHANGELOG_OPENING)

        self.assertEqual(len(entries), 1, entries)

        heading, entry = entries[0]

        self.assertEqual(heading, "### Changed")

        for phrase in ("red → green → refactor", "the `testing` rule", "the test written first",
                       "the `verify-changes` skill", "the `devops` skill"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, entry.lower())


if __name__ == "__main__":
    unittest.main()
