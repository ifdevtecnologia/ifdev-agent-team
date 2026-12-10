"""Content tests for the estimation step of the process-metrics instrument (issues #78, #79 and #80).

The estimation package, the estimation mode and the step are defined once in the skill's estimation guide; the
agent definitions only point to it, and the always-loaded text grows by one clause and one bullet extension. The
record checker of test_process_metrics is the oracle for every example line. Only repository files are read.
"""

from __future__ import annotations

import json
import re
import sys
import unittest

from test_process_metrics import (
    ESTIMATION,
    ESTIMATORS,
    FENCE,
    GUIDE,
    KINDS,
    PAIRED_REVIEWERS,
    REFERENCE,
    REPO_ROOT,
    RETIRED_ROLES,
    ROLES,
    SCHEMA,
    SKILL,
    STATUSES,
    VOCABULARIES,
    VOTERS,
    block_layout_errors,
    estimation_report_errors,
    fenced,
    parse_line,
    read,
    verdicts,
)

sys.path.insert(0, str(REPO_ROOT / "benchmark"))

from bench import isolate  # noqa: E402

DOC = "docs/process-metrics.md"
ESTIMATOR_POINTER = (
    "When the prompt starts with `issue <repo>#<n> phase=estimate`, follow the estimation mode of the "
    "`process-metrics` skill in place of your procedure and Output sections; your Limits still apply: read only, and "
    "return only your own estimate."
)
DEV_POINTER = (
    " When no product owner ran, also list the roles you ask to estimate, for the main agent to start them; "
    "implement only from a later `phase=execute` prompt."
)
PACKAGE_POINTER = (
    "When the prompt starts with `issue <repo>#<n> phase=execute`, give each story selected for implementation the "
    "estimation package of the `process-metrics` skill, never minutes, cost or tokens."
)
DEV_ROLES = {"dev", "devops"}
# Roles that vote the story points without estimating a part (issue #112).
VOTE_ONLY = VOTERS - ESTIMATORS
PACKAGE_ROLES = {"po", "analyst"}
AGENTS = {path.stem for path in (REPO_ROOT / "core/agents").glob("*.md")}
CRITERION_LINE = re.compile(r"^(?P<criterion>AC[1-9][0-9]{0,2})(?P<marks>(?: \[[A-Z]\])*): ", re.MULTILINE)
MARKS = {"[P]": "main", "[A]": "alternative", "[E]": "exception"}


def section(text: str, heading: str) -> str:
    return " ".join(text.split(f"\n{heading}\n", 1)[1].split("\n## ", 1)[0].split())


def package_marks(package: str) -> dict[str, str | None]:
    """{criterion: criterion_type} from a package's `AC<n> [P|A|E]: ...` lines; a criterion with no mark or with
    more than one counts as unmarked (None)."""
    marks: dict[str, str | None] = {}

    for match in CRITERION_LINE.finditer(package):
        found = re.findall(r"\[[A-Z]\]", match["marks"])
        marks[match["criterion"]] = MARKS.get(found[0]) if len(found) == 1 else None

    return marks


def criterion_type_errors(lines: list[str], marks: dict[str, str | None]) -> list[str]:
    """The main agent's mark check of a qa block: a test bug's criterion_type equals its criterion's mark and is
    absent for an unmarked criterion."""
    errors = []

    for record in (parse_line(line)[0] or {} for line in lines):
        if record.get("rec") != "finding" or "criterion_type" not in record:
            continue

        expected = marks.get(record.get("criterion"))

        if record["criterion_type"] != expected:
            errors.append(f"{record.get('criterion')} is marked {expected!r}, not {record['criterion_type']!r}")

    return errors


class AgentPointerTest(unittest.TestCase):
    """AC15, AC16 and AC17: one pointer sentence per role, the mode text only in the skill."""

    def test_each_estimator_points_to_the_estimation_mode(self) -> None:
        self.assertEqual(VOTE_ONLY, {"architect"})

        # Issue #157: the retired reviewers keep their records but have no agent left to point.
        for role in sorted(VOTERS - PAIRED_REVIEWERS - RETIRED_ROLES):
            expected = ESTIMATOR_POINTER + (DEV_POINTER if role in DEV_ROLES else "")

            if role in VOTE_ONLY:
                # F7: the same sentence start, so the benchmark harness still finds it.
                expected = expected.replace("`process-metrics` skill", "`process-metrics` skill (the architect: only its vote)")

            for rel in (f"core/agents/{role}.md", f"dist/claude/agents/{role}.md"):
                with self.subTest(file=rel):
                    self.assertIn(f"\n\n{expected}\n\n## ", read(rel))

            with self.subTest(file=f"dist/codex/agents/{role}.toml"):
                self.assertIn(expected, read(f"dist/codex/agents/{role}.toml"))

    def test_po_and_analyst_point_to_the_package(self) -> None:
        for role in sorted(PACKAGE_ROLES):
            with self.subTest(role=role):
                self.assertIn(f"\n\n{PACKAGE_POINTER}\n\n## ", read(f"core/agents/{role}.md"))
                self.assertIn(PACKAGE_POINTER, read(f"dist/codex/agents/{role}.toml"))

    def test_other_agents_carry_no_pointer_and_none_repeats_the_mode(self) -> None:
        for role in sorted(AGENTS):
            text = read(f"core/agents/{role}.md")
            with self.subTest(role=role):
                self.assertEqual(text.count("process-metrics"), 1 if role in VOTERS | PACKAGE_ROLES else 0)
                self.assertNotIn("estimate_blocked", text)
                self.assertNotIn("git status --porcelain", text)

        self.assertEqual(VOTERS & PACKAGE_ROLES, set())
        # A paired reviewer has no source of its own: its pointer comes from the review part (decision record 0011); the
        # retired reviewers (issue #157) have none at all.
        self.assertEqual(RETIRED_ROLES & AGENTS, set())
        self.assertEqual((VOTERS | PACKAGE_ROLES) - AGENTS - RETIRED_ROLES, {"dev-reviewer"})

    def test_mode_package_and_step_are_defined_once_in_the_guide(self) -> None:
        listed = sorted(path.relative_to(REPO_ROOT).as_posix() for path in (REPO_ROOT / "core").rglob("*.md"))

        for heading in ("## Estimation package", "## Estimation mode", "## The step (main agent)"):
            with self.subTest(heading=heading):
                self.assertEqual([rel for rel in listed if f"\n{heading}\n" in read(rel)], [ESTIMATION])

    def test_the_benchmark_removes_every_agent_pointer(self) -> None:
        """AC33: every agent that mentions the instrument has a matching removal rule in the harness, and every
        generated agent with a rule has a pointer; the rules of the agents the toolkit does not generate count only
        when an older or later toolkit installs them."""
        generated = {path.stem for path in (REPO_ROOT / "dist/claude/agents").glob("*.md")}
        mentioning = {role for role in generated if "process-metrics" in read(f"dist/claude/agents/{role}.md")}
        self.assertEqual(set(isolate.POINTER_AGENTS) & generated, mentioning)

        for role in sorted(mentioning):
            text = read(f"dist/claude/agents/{role}.md")
            with self.subTest(role=role):
                matches = isolate.POINTER.findall(text)
                self.assertEqual(len(matches), 1)
                self.assertNotRegex(isolate.POINTER.sub("", text), isolate.INSTRUMENT_TOKEN)


class PackageTest(unittest.TestCase):
    """AC17 to AC20: the package's content, its marks and how qa uses them."""

    def setUp(self) -> None:
        self.guide = read(ESTIMATION)
        self.package = next(
            block["body"] for block in FENCE.finditer(self.guide) if block["body"].startswith("Story:")
        )

    def test_package_lists_every_part_and_no_estimate(self) -> None:
        text = section(self.guide, "## Estimation package")

        # Issue #144 (AC45): the review skills take the place of the specialized reviewers.
        for part in ("**Story:**", "**Acceptance criteria:**", "**Review skills:**", "**QA:**",
                     "**Dependencies.**", "**Out of scope.**", "`AC<n> [P|A|E]: <criterion>`", "exactly one mark"):
            with self.subTest(part=part):
                self.assertIn(part, text)

        self.assertIn("never carries minutes, cost, tokens or estimates", text)
        self.assertIn("an `estimate` from the `po` or the `analyst` is rejected", text)
        self.assertIn("their output stays as without this skill: no marks and no package", text)

    def test_example_package_marks_each_criterion_once_and_holds_no_number(self) -> None:
        self.assertEqual(package_marks(self.package), {"AC1": "main", "AC2": "alternative", "AC3": "exception"})
        self.assertRegex(self.package, r"(?m)^Review skills: secure-code-review \(.+\)\.$")
        self.assertRegex(self.package, r"(?m)^QA: applies\.$")
        self.assertNotRegex(self.package, r"\d+ ?(?:min|minutes|USD|tokens)|estimate")

    def test_no_mark_or_several_marks_count_as_unmarked(self) -> None:
        marks = package_marks("AC1 [P]: a.\nAC2: b.\nAC3 [A] [E]: c.\nAC4 [X]: d.\n")
        self.assertEqual(marks, {"AC1": "main", "AC2": None, "AC3": None, "AC4": None})

    def test_the_main_agent_rejects_a_criterion_type_that_differs_from_the_mark(self) -> None:
        marks = package_marks(self.package)
        test_bug = {
            "rec": "finding", "role": "qa", "cycle": 1, "id": "F1", "kind": "defect", "severity": "medium",
            "test_bug": True, "criterion": "AC3", "criterion_type": "exception", "class": "exception",
            "evidence": "failing_test", "root_cause_key": "RC1",
        }
        unmarked = {key: value for key, value in test_bug.items() if key != "criterion_type"} | {"classified_by": "qa"}

        self.assertEqual(criterion_type_errors([json.dumps(test_bug)], marks), [])
        self.assertEqual(criterion_type_errors([json.dumps(unmarked)], marks), [])
        self.assertNotEqual(criterion_type_errors([json.dumps(test_bug | {"criterion_type": "main"})], marks), [])
        self.assertNotEqual(criterion_type_errors([json.dumps(test_bug)], {"AC3": None}), [])

    def test_findings_guide_maps_the_marks(self) -> None:
        guide = " ".join(read(GUIDE).split())
        self.assertIn("map as `[P]` to `main`, `[A]` to `alternative` and `[E]` to `exception`", guide)
        self.assertIn("A criterion with no mark or with more than one counts as unmarked", guide)
        self.assertIn("a `criterion_type` that differs from its criterion's mark or is given for an unmarked criterion",
                      guide)


class EstimationModeTest(unittest.TestCase):
    """AC11 to AC16: read only, own part, one line, no number without a basis."""

    def setUp(self) -> None:
        self.mode = section(read(ESTIMATION), "## Estimation mode")

    def test_mode_is_read_only_for_every_role(self) -> None:
        for phrase in ("also for `dev`, `devops` and `qa`", "editing files, running tests, builds, migrations or "
                       "installers, committing and any remote access are not", "the role's Limits still apply",
                       "Never open secret-like paths"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.mode)

    def test_own_part_cycle_one_and_categories_only(self) -> None:
        for phrase in ("assuming cycle 1 with no rework", "without cache reads", "Never estimate for another role",
                       "at most one `assumption` category, never free text", "returns `estimate_blocked` with its "
                       "`blocked_reason` (for example `missing_criteria` when there are no numbered acceptance "
                       "criteria)", "with `role` set to the role itself, and no `invocation` or `finding`: an estimator "
                       "gives exactly two lines, its `estimate` and its `points`, or only one `estimate_blocked`"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.mode)

    def test_example_report_is_a_valid_estimate_and_vote_of_its_role(self) -> None:
        lines = fenced(read(ESTIMATION), "process-metrics v1")
        self.assertEqual([json.loads(line)["rec"] for line in lines], ["estimate", "points"])
        self.assertEqual(estimation_report_errors(lines, json.loads(lines[0])["role"]), [])

    def test_points_measure_the_whole_story_and_stop_at_thirteen(self) -> None:
        # #112 (owner decisions, F3, F6): the vote is of the whole story, blind, and a larger story is split.
        for phrase in ("one vote (`points`) from 1, 2, 3, 5, 8 or 13 for the complexity of the whole story, not of the "
                       "role's own part (the minutes stay per part)", "given blind, without seeing another role's vote",
                       "one paragraph in the report text explaining the size",
                       # F1: the explanation is never published.
                       "The paragraph stays in the report text: the main agent passes it only to the voters' prompts of a "
                       "vote taken again or a tie, and it never enters a record, a published block or the local file",
                       "A story the role would size above 13 must be split: it returns `estimate_blocked` with `too_large`",
                       "**The architect votes, never estimates.**", "gives only its `points`, or only an `estimate_blocked`, "
                       "never an `estimate`", "gives only one `points` line: its first-round `estimate` stands"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.mode)

    def test_dev_without_a_product_owner_lists_the_roles_to_estimate(self) -> None:
        for phrase in ("`dev-reviewer` always, with one estimate for all its runs", "one per review skill the planned "
                       "change meets, with the reason, or the analyst package's list", "the `ux-reviewer` when the "
                       "planned change meets the `ux-review` trigger", "`qa` unless the change is "
                       "documentation-only or trivial", "implements only from a later prompt starting with `issue <repo>#<n> phase=execute`"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.mode)


class StepTest(unittest.TestCase):
    """AC21 to AC33: the step, the gate and what happens after Doing."""

    def setUp(self) -> None:
        guide = read(ESTIMATION)
        self.applies = section(guide, "## When it applies")
        self.step = section(guide, "## The step (main agent)")

    def test_step_order_paths_and_fresh_contexts(self) -> None:
        for phrase in (
            "after the `po`, `analyst`, `architect`, `architect-reviewer`, `ux` and `debugger` (those that run) and before any "
            "implementation.",
            "each in a fresh context, with the first line `issue <repo>#<n> phase=estimate`, the package and whether a "
            "product owner ran, never another role's estimate",
            "`requested_by` is `po` whenever the product owner's package fed the step, and `dev` otherwise",
            "A role list returned on this path is ignored",
            "**with a product owner** (`requested_by` `po`): in parallel, the holder of the Dev role, `dev-reviewer`, the "
            "`ux-reviewer` when the package lists `ux-review`, and `qa` when it applies",
            "**without one** (`requested_by` `dev`, including when only the `analyst` ran)",
            "send it back when `dev-reviewer` is missing or a name is not `dev-reviewer`, `qa` or, when the package "
            "lists `ux-review` or the list gives the `ux-review` trigger as its reason, `ux-reviewer`",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.step)

    def test_checks_and_gate(self) -> None:
        for phrase in (
            "record `git rev-parse HEAD`, the current branch, `git stash list`, a hash of `git diff HEAD --binary`, "
            "a hash of `git diff --cached --binary` and the untracked files (`git ls-files -z --others --exclude-standard`) with a hash of each one's content",
            "Ignored files and files outside the repository are not covered: there the role's read-only instruction and "
            "Limits are the control",
            "discard nothing yourself",
            "Never fill in, round or adjust a number",
            "the item stays in To Do, nobody implements and nothing is published",
            "every requested role estimates again on the revised package",
            "report PARTIAL, or BLOCKED when nothing can proceed",
            "then one re-serialized `estimate` per estimating role, the final `points` of each voter, one per role, and one "
            "`story_points` (none when a tie could not be broken), and nothing else",
            "**Move the item from To Do to Doing** only after that, record the `doing` transition in the cycle 1 "
            "block",
            "a planning block the user approves is posted before any later block",
            "`estimated_late` cannot be proven",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.step)

    def test_the_story_points_rules_are_stated_once(self) -> None:
        # #112 (owner decisions, F1, F2b, A7): the rules live only in this guide.
        for phrase in (
            "the highest and the lowest vote are more than two positions apart on the scale (for example 2 and 8; 2 and "
            "5 are not)",
            "each in a new fresh context with the first line",
            "the first-round vote of each role and the explanations of the roles with the highest and the lowest vote, "
            "never minutes, USD or tokens; each returns only one `points` line. There is never a third round",
            "final votes that are still wide give the highest vote, with `basis` `highest`",
            "Otherwise the median, with `basis` `median`",
            "it returns one `story_points` line with one of the two middle values and `basis` `architect`. Reject any "
            "other value and ask it once more",
            "Without the `architect`, take the higher of the two, with `basis` `upper_middle`",
            "The planning block records only the final votes and the resulting `story_points`",
            "an estimator gives exactly its `estimate` and its `points`, or only an `estimate_blocked`; the `architect` "
            "gives only its `points` or only an `estimate_blocked`, and, when asked to break a tie, only one "
            "`story_points`",
            "**the `architect`**, when it ran for the story, is started too",
            # F4: a second invalid tie answer leaves no story points.
            "when its second answer is not valid either, record the planning block without `story_points`, so the effort "
            "auto of a phase line has no estimate and uses the tool's default, tell the user, never fall back to "
            "`upper_middle`, and let the item move on",
            # F9, F11: the record reference and step 6 allow a planning block without story points after a failed tie.
            "one `story_points` (none when a tie could not be broken)",
            # #141: the main agent never holds the Dev role, so every voter votes again in a fresh context.
            "every voter votes once more, each in a new fresh context",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.step)

        listed = sorted(path.relative_to(REPO_ROOT).as_posix() for path in (REPO_ROOT / "core").rglob("*.md"))
        self.assertEqual([rel for rel in listed if "\n### Story points\n" in read(rel)], [ESTIMATION])

    def test_planning_header_in_the_step_is_valid(self) -> None:
        header = re.search(r'`(\{"rec":"block","kind":"planning"[^`]*\})`', self.step).group(1)
        estimate = '{"rec":"estimate","role":"dev","estimate_min":5,"estimate_usd_eq":0.2,"estimate_tokens":4000}'
        self.assertEqual(block_layout_errors([header, estimate]), [])

    def test_after_doing_no_new_estimate_and_scope_change_needs_the_user(self) -> None:
        for phrase in (
            "runs normally in one more `dev-reviewer` run, covered by its estimate",
            "a role that was not estimated runs without a retroactive estimate (readers see it as `unplanned`)",
            "Never add an estimate after the planning block is recorded",
            "Cycles 2 and later get no new estimate or planning block",
            "an acceptance criterion added, removed or rewritten with another meaning after the item entered Doing",
            "apply it only after the user's explicit agreement in the session",
            "The estimates are never rewritten",
            "Rewording with the same meaning, or a change in the list of review skills, is not a scope change",
            "The label is visible on the issue in any mode; with `local`, say so when proposing it",
            "create it only with the user's explicit agreement for that operation",
            "Readers honour the label only when a trusted posting login applied it",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.step)

    def test_when_it_applies_skips_and_off(self) -> None:
        for phrase in (
            "Only on a task with an issue and with the mode `on` or `local`",
            "without an answer, nobody estimates and the main agent's report says so",
            "no `phase=estimate` prompt, no package, no gate, and an issue the main agent creates for the task starts "
            "in Doing",
            "the user restricts it in the session",
            "no retroactive estimate (readers see `no_planning`)",
            "never estimate again or publish a second one",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, self.applies)

    def test_guide_names_only_fields_and_values_of_the_reference(self) -> None:
        names = set(SCHEMA) | {"rec"} | {key for required, optional in SCHEMA.values() for key in required | optional}
        values = set().union(*KINDS.values(), *VOCABULARIES.values(), *(verdicts(role) for role in ROLES), ROLES)
        derived = {"unplanned", "planned_not_run", "no_planning", "estimated_late"}
        # The `git-workflow` rule and the modes are named too.
        known = names | values | STATUSES | derived | {"on", "local", "off", "git-workflow"}
        tokens = set(re.findall(r"`([a-z_]+)`", read(ESTIMATION)))

        self.assertEqual(tokens - known, set())

        for value in sorted(derived):
            with self.subTest(value=value):
                self.assertIn(f"`{value}`", read(REFERENCE))


class SkillAndAlwaysLoadedTest(unittest.TestCase):
    """AC34 and AC35: short pointers in the skill, what `on` exposes, and the always-loaded growth."""

    def test_skill_points_to_the_guide_and_lists_what_on_exposes(self) -> None:
        skill = " ".join(read(SKILL).split())

        for phrase in (
            "(references/estimation.md)",
            "run [the estimation step](references/estimation.md#the-step-main-agent)",
            "each role's estimate in minutes, USD equivalent and tokens with who requested the estimation and its "
            "assumption (blocked estimates are never published)",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, skill)

    def test_doc_lists_what_on_exposes(self) -> None:
        doc = " ".join(read(DOC).split())
        self.assertIn("## Estimates", doc)
        self.assertIn("each role's estimate in minutes, USD equivalent and tokens, who requested the estimation "
                      "(`requested_by`) and its assumption", doc)
        self.assertIn("blocked estimates are never published", doc)
        self.assertIn("**nothing is posted on the issue**, except a `scope-change` label you approve", doc)
        self.assertIn("- a `scope-change` label, when you approve it (in any mode, `local` included)", doc)

    def test_reference_reader_rules_for_estimates(self) -> None:
        readers = section(read(REFERENCE), "## Readers")
        for phrase in (
            "an `estimate`, `points` or `story_points` outside a planning block or an `estimate_blocked` in any block is "
            "invalid",
            "a repeated `points` for a role: the first wins",
            "A `story_points` that the votes do not allow, or a later one, is a rejected line, and the task then has no "
            "story points",
            "`architect` with either of them when the block has a `points` of the `architect`, or `upper_middle` with the "
            "higher when it has none",
            "a second one is a duplicate whatever its `requested_by`",
            "when only one of them has an estimate, an invocation of either matches it; when both have estimates, "
            "each matches only its own role",
            "earliest `doing` transition (lowest `cycle`, then earliest `at`)",
            "the surviving (earliest) comment counts",
            "Without a `Doing` event or a `doing` transition the result is undetermined",
            "earliest `Doing` event of the board in the issue timeline",
            "Only when there is no such event, it is the `at`",
            "one whose planning comment was edited",
            "clock skew can mis-flag an issue",
            "only when a trusted posting login applied the label",
        ):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, readers)

        # Issue #141: the main agent never holds the Dev role, so no estimate or record depends on it.
        reference = " ".join(read(REFERENCE).split())
        self.assertNotIn("holds the Dev role", reference)
        self.assertIn("`dev_by_main` is always written `false`, since the main agent never does the Dev work", reference)
        self.assertNotIn("hold the Dev role", " ".join(read(ESTIMATION).split()))
        self.assertIn("the Dev's part includes the delivery and its active work on the pull request's checks",
                      " ".join(read(ESTIMATION).split()))

    def test_estimates_are_predictions_in_never_collected(self) -> None:
        sentence = "Estimates (`estimate`) are predictions, not actual values; actual values come only from local telemetry."
        self.assertIn(sentence, section(read(DOC), "## Never collected"))
        self.assertIn(sentence, section(read(REFERENCE), "## Never collected"))

    def test_always_loaded_text_has_one_clause_and_no_new_line(self) -> None:
        instructions = read("core/instructions.md")
        workflow = read("core/rules/git-workflow.md")
        self.assertEqual(instructions.count("estimation step"), 1)
        self.assertEqual(workflow.count("planning block"), 1)
        self.assertEqual(workflow.count("process-metrics"), 2)
        self.assertNotIn("Estimating", workflow)


if __name__ == "__main__":
    unittest.main()
