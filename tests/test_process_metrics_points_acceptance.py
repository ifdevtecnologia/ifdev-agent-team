"""QA acceptance tests of the story points of the estimation step (issue #112, decision record 0006, amendment of
2026-12-06), written from the acceptance criteria and the review-cycle decisions. They complement
tests/test_process_metrics_points.py with whole local files and published comments read by the extractor, a vote taken
again, a tie with and without the architect, a tie the architect could not break, and the bounds of the scale. Every
record is synthetic and every file temporary; nothing is fetched."""

from __future__ import annotations

import sys
import unittest

from process_metrics_support import (
    EXTRACTOR_DIR,
    ExtractorTestCase,
    at,
    board,
    comment,
    estimate,
    header,
    invocation,
    issue,
    line,
    transition,
)

sys.path.insert(0, str(EXTRACTOR_DIR))

import pm_reader  # noqa: E402
import pm_records  # noqa: E402

DOING = board("Doing", at("10:00"))


def vote(role: str, points: int) -> str:
    return line(rec="points", role=role, points=points)


def story(points: int, basis: str) -> str:
    return line(rec="story_points", points=points, basis=basis)


def planning(estimators: tuple[str, ...], votes: dict[str, int], story_line: str | None) -> list[str]:
    """A planning block as step 6 of the estimation guide records it: the header, one estimate per estimator, the final
    vote of each voter and at most one story points."""
    return [line(rec="block", kind="planning", requested_by="po"), *(estimate(role) for role in estimators),
            *(vote(role, points) for role, points in votes.items()), *([story_line] if story_line else [])]


def cycle_one() -> list[str]:
    return [header(1), transition("doing", at("10:00")), invocation("dev", 1, "complete", 40),
            invocation("reviewer", 1, "no_findings"), invocation("qa", 1, "ready")]


def read_local(*blocks: list[str]) -> pm_reader.IssueRecords:
    text = "".join(f"{text}\n" for lines in blocks for text in lines)

    return pm_reader.read_blocks(pm_reader.local_blocks(text))


class LocalFileAcceptanceTests(unittest.TestCase):
    """The story points of a whole local file, as the main agent reads them for the effort auto (AC21, AC24)."""

    ESTIMATORS = ("dev", "reviewer", "qa")

    def test_after_a_vote_taken_again_the_final_votes_give_the_story_points(self) -> None:
        # Round 1 was 2, 8 and 3 (wide); only round 2 is recorded, still wide, so the highest.
        issue = read_local(planning(self.ESTIMATORS, {"dev": 2, "reviewer": 8, "qa": 5, "architect": 5},
                                    story(8, "highest")), cycle_one())

        self.assertEqual((pm_reader.story_points(issue), issue.rejected), (8, 0))
        self.assertEqual(set(pm_reader.estimates(issue)), set(self.ESTIMATORS))

    def test_a_tie_with_the_architect_keeps_its_choice_of_either_middle(self) -> None:
        votes = {"dev": 3, "reviewer": 3, "qa": 5, "architect": 5}

        for chosen in (3, 5):
            with self.subTest(chosen=chosen):
                issue = read_local(planning(self.ESTIMATORS, votes, story(chosen, "architect")), cycle_one())
                self.assertEqual((pm_reader.story_points(issue), issue.rejected), (chosen, 0))

        issue = read_local(planning(self.ESTIMATORS, votes, story(5, "upper_middle")), cycle_one())
        self.assertEqual((pm_reader.story_points(issue), issue.rejected), (None, 1))

    def test_a_tie_without_the_architect_takes_the_higher_middle(self) -> None:
        votes = {"dev": 2, "reviewer": 3, "qa": 3, "security-reviewer": 5}
        estimators = (*self.ESTIMATORS, "security-reviewer")

        self.assertEqual(pm_reader.story_points(read_local(planning(estimators, votes, story(3, "median")))), 3)
        tie = {"dev": 2, "reviewer": 2, "qa": 5, "security-reviewer": 5}
        self.assertEqual(pm_reader.story_points(read_local(planning(estimators, tie, story(5, "upper_middle")))), 5)
        issue = read_local(planning(estimators, tie, story(2, "upper_middle")))
        self.assertEqual((pm_reader.story_points(issue), issue.rejected), (None, 1))

    def test_a_tie_the_architect_could_not_break_is_a_valid_block_without_story_points(self) -> None:
        # Cycle 1 decision: the block is recorded without story_points and the item moves on.
        issue = read_local(planning(self.ESTIMATORS, {"dev": 3, "reviewer": 3, "qa": 5, "architect": 5}, None), cycle_one())

        self.assertEqual((pm_reader.story_points(issue), issue.rejected), (None, 0))
        self.assertEqual(pm_reader.votes(issue.planning.records), {"dev": 3, "reviewer": 3, "qa": 5, "architect": 5})
        self.assertEqual(set(pm_reader.estimates(issue)), set(self.ESTIMATORS))

    def test_a_second_planning_block_never_replaces_the_first(self) -> None:
        first = planning(self.ESTIMATORS, {"dev": 3, "reviewer": 3, "qa": 3}, story(3, "median"))
        second = planning(self.ESTIMATORS, {"dev": 13, "reviewer": 13, "qa": 13}, story(13, "median"))

        self.assertEqual(pm_reader.story_points(read_local(first, cycle_one(), second)), 3)

    def test_votes_in_a_cycle_block_are_rejected_and_never_give_story_points(self) -> None:
        issue = read_local(planning(self.ESTIMATORS, {}, None), [*cycle_one(), vote("dev", 5), story(5, "median")])

        self.assertEqual((pm_reader.story_points(issue), issue.rejected), (None, 2))


class ScaleAcceptanceTests(unittest.TestCase):
    """The scale stops at 13: a larger story is split (owner decision), and no other value is a vote."""

    def test_only_the_values_of_the_scale_are_votes_or_story_points(self) -> None:
        for value in (1, 2, 3, 5, 8, 13):
            with self.subTest(value=value):
                self.assertTrue(pm_records.is_valid({"rec": "points", "role": "qa", "points": value}))
                self.assertTrue(pm_records.is_valid({"rec": "story_points", "points": value, "basis": "median"}))

        for value in (0, 4, 21, -1, 5.0, True, "5", None):
            with self.subTest(value=value):
                self.assertFalse(pm_records.is_valid({"rec": "points", "role": "qa", "points": value}))
                self.assertFalse(pm_records.is_valid({"rec": "story_points", "points": value, "basis": "median"}))

    def test_a_story_above_thirteen_is_a_blocked_estimate_of_any_voter(self) -> None:
        for role in (*pm_records.ESTIMATORS, "architect"):
            with self.subTest(role=role):
                self.assertTrue(pm_records.is_valid({"rec": "estimate_blocked", "role": role, "blocked_reason": "too_large"}))
                self.assertTrue(pm_records.is_valid({"rec": "points", "role": role, "points": 13}))

        for role in ("po", "analyst", "architecture-reviewer", "ux", "debugger", "tech-writer"):
            with self.subTest(role=role):
                self.assertFalse(pm_records.is_valid({"rec": "points", "role": role, "points": 3}))

    def test_a_basis_outside_the_vocabulary_or_an_extra_field_is_refused(self) -> None:
        for record in ({"rec": "story_points", "points": 5, "basis": "mean"},
                       {"rec": "story_points", "points": 5},
                       {"rec": "story_points", "points": 5, "basis": "median", "role": "dev"},
                       {"rec": "points", "role": "dev", "points": 5, "cycle": 1}):
            with self.subTest(record=record):
                self.assertFalse(pm_records.is_valid(record))


class ExtractorAcceptanceTests(ExtractorTestCase):
    """The extractor, a v1 reader of this toolkit, keeps every vote and the story points of a planning block as valid
    records, counts a story points the votes do not allow as rejected, and plans no estimate for the architect."""

    def issue_row(self, number: int) -> dict[str, str]:
        (row,) = [row for row in self.rows("issues") if row["issue_number"] == str(number)]

        return row

    def test_a_local_planning_block_with_votes_and_story_points_is_valid(self) -> None:
        block = planning(("dev", "reviewer", "qa"), {"dev": 3, "reviewer": 5, "qa": 5, "architect": 5}, story(5, "median"))
        local = self.local(1, block, cycle_one())
        self.extract(issue(1, [], [DOING]), local_dir=local)
        row = self.issue_row(1)

        self.assertEqual((row["records_rejected"], row["planning_status"], row["requested_by"]), ("0", "planned", "po"))
        # Every record but the two headers.
        self.assertEqual(row["records_valid"], str(len(block) + len(cycle_one()) - 2))
        self.assertNotIn("architect", {role["role"] for role in self.rows("role_effort")})

    def test_a_story_points_the_votes_do_not_allow_is_one_rejected_line_and_the_plan_stays(self) -> None:
        block = planning(("dev", "qa"), {"dev": 3, "qa": 5}, story(5, "median"))
        local = self.local(2, block, cycle_one())
        self.extract(issue(2, [], [DOING]), local_dir=local)
        row = self.issue_row(2)

        self.assertEqual((row["records_rejected"], row["planning_status"]), ("1", "planned"))
        self.assertEqual(row["records_valid"], str(len(block) - 1 + len(cycle_one()) - 2))

    def test_a_published_planning_comment_with_a_vote_taken_again_is_valid(self) -> None:
        block = planning(("dev", "reviewer", "qa"), {"dev": 5, "reviewer": 8, "qa": 5}, story(5, "median"))
        self.extract(issue(3, [comment(block, at("09:30"), 1), comment(cycle_one(), at("11:00"), 2)], [DOING]))
        row = self.issue_row(3)

        self.assertEqual((row["records_rejected"], row["planning_status"], row["estimate_before_doing"]),
                         ("0", "planned", "true"))

    def test_a_planning_block_from_before_story_points_is_unchanged(self) -> None:
        block = planning(("dev", "qa"), {}, None)
        self.extract(issue(4, [], [DOING]), local_dir=self.local(4, block, cycle_one()))
        row = self.issue_row(4)

        self.assertEqual((row["records_rejected"], row["planning_status"]), ("0", "planned"))


if __name__ == "__main__":
    unittest.main()
