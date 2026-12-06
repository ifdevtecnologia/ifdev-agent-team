"""The story points of the estimation step (issue #112, decision record 0006, amendment of 2026-12-06): the rules that
decide them from the final votes, the reader that keeps a `story_points` only when the votes allow it, and the same
result from the three sources the main agent reads (the session, the local file and the issue comment), after a vote
taken again and in a tie. Only synthetic records are used."""

from __future__ import annotations

import sys
import unittest

from process_metrics_support import EXTRACTOR_DIR, LOGIN, REPO_ROOT, at, body, estimate, header, invocation, line

sys.path.insert(0, str(EXTRACTOR_DIR))

import pm_reader  # noqa: E402
import pm_records  # noqa: E402


def vote(role: str, points: int) -> str:
    return line(rec="points", role=role, points=points)


def story(points: int, basis: str) -> str:
    return line(rec="story_points", points=points, basis=basis)


def planning_block(estimators: dict[str, int], story_line: str | None, voters: dict[str, int] | None = None) -> list[str]:
    """The planning block the main agent records: the header, one estimate per estimator, the final vote of each voter
    (the estimators' unless given) and the story points."""
    votes = estimators if voters is None else voters

    return [line(rec="block", kind="planning", requested_by="po"), *(estimate(role) for role in estimators),
            *(vote(role, points) for role, points in votes.items()), *([story_line] if story_line else [])]


def read_lines(lines: list[str]) -> pm_reader.IssueRecords:
    return pm_reader.read_blocks([pm_reader.Block(tuple(lines), pm_reader.LOCAL, 0)])


def from_session(lines: list[str]) -> int | None:
    """The block as the main agent holds it in the session, before publishing it."""
    return pm_reader.story_points(read_lines(lines))


def from_local_file(lines: list[str]) -> int | None:
    """The block appended to the local file, with a later cycle block after it."""
    text = "\n".join([*lines, header(1), invocation("dev", 1, "complete")]) + "\n"

    return pm_reader.story_points(pm_reader.read_blocks(pm_reader.local_blocks(text)))


def from_comment(lines: list[str]) -> int | None:
    """The block posted as the earliest planning marker comment of the posting login."""
    parsed = pm_reader.comment_lines(body(lines))
    block = pm_reader.Block(tuple(parsed), pm_reader.COMMENT, 1, at("12:00"), LOGIN)

    return pm_reader.story_points(pm_reader.read_blocks([block]))


class StoryPointRulesTests(unittest.TestCase):
    """The rules of the estimation guide, as the reader checks a `story_points` against the votes."""

    def test_odd_and_equal_middle_counts_give_the_median(self) -> None:
        for votes, median in (([5], 5), ([3, 5, 5], 5), ([2, 3, 5], 3), ([3, 5, 5, 8], 5), ([13, 8, 8], 8)):
            with self.subTest(votes=votes):
                self.assertEqual(pm_reader.allowed_story_points(votes, False), {(median, "median")})

    def test_a_vote_more_than_two_positions_wide_gives_the_highest(self) -> None:
        # 2 and 5 are two positions apart (not wide); 2 and 8, or 1 and 5, are three.
        self.assertEqual(pm_reader.allowed_story_points([2, 5], False), {(5, "upper_middle")})
        self.assertEqual(pm_reader.allowed_story_points([3, 13], True), {(13, "highest")})

        for votes, highest in (([2, 8], 8), ([1, 5], 5), ([1, 2, 3, 5], 5), ([3, 3, 3, 3, 13], 13)):
            with self.subTest(votes=votes):
                self.assertEqual(pm_reader.allowed_story_points(votes, False), {(highest, "highest")})

    def test_a_tie_is_either_middle_by_the_architect_or_the_higher_without_it(self) -> None:
        # F3/F6: the architect's basis only when it voted, the higher middle only when it did not.
        self.assertEqual(pm_reader.allowed_story_points([3, 3, 5, 5], True), {(3, "architect"), (5, "architect")})
        self.assertEqual(pm_reader.allowed_story_points([3, 3, 5, 5], False), {(5, "upper_middle")})
        self.assertEqual(pm_reader.allowed_story_points([3, 8], True), {(3, "architect"), (8, "architect")})

    def test_no_vote_allows_nothing(self) -> None:
        self.assertEqual(pm_reader.allowed_story_points([], True), set())


class StoryPointReaderTests(unittest.TestCase):
    """The reader rules of the planning block for `points` and `story_points`."""

    def test_an_allowed_story_points_is_kept(self) -> None:
        issue = read_lines(planning_block({"dev": 3, "reviewer": 5, "qa": 5}, story(5, "median")))

        self.assertEqual(pm_reader.story_points(issue), 5)
        self.assertEqual(issue.rejected, 0)
        self.assertEqual(pm_reader.votes(issue.planning.records), {"dev": 3, "reviewer": 5, "qa": 5})

    def test_a_story_points_that_the_votes_do_not_allow_is_rejected(self) -> None:
        cases = {
            "the median of a tie": planning_block({"dev": 3, "qa": 5}, story(5, "median")),
            "the lower middle as upper_middle": planning_block({"dev": 3, "qa": 5}, story(3, "upper_middle")),
            "an architect choice outside the middles": planning_block(
                {"dev": 2, "reviewer": 3, "qa": 5}, story(2, "architect"), voters={"dev": 2, "reviewer": 3, "qa": 5, "architect": 5}),
            # F3/F6: the architect's basis without its vote, and the higher middle with it.
            "an architect choice without an architect vote": planning_block({"dev": 3, "qa": 5}, story(3, "architect")),
            "upper_middle although the architect voted": planning_block(
                {"dev": 3, "qa": 5}, story(5, "upper_middle"), voters={"dev": 3, "qa": 5, "architect": 3, "reviewer": 5}),
            "the median of a wide vote": planning_block({"dev": 2, "reviewer": 3, "qa": 8}, story(3, "median")),
            "a highest that is not wide": planning_block({"dev": 3, "qa": 5, "reviewer": 5}, story(5, "highest")),
            "no vote": planning_block({"dev": 3}, story(3, "median"), voters={}),
        }

        for name, lines in cases.items():
            with self.subTest(case=name):
                issue = read_lines(lines)

                self.assertIsNone(pm_reader.story_points(issue))
                self.assertEqual(issue.rejected, 1)

    def test_only_the_first_story_points_and_the_first_vote_per_role_count(self) -> None:
        lines = [*planning_block({"dev": 3, "qa": 3}, story(3, "median")), vote("qa", 13), story(3, "median")]
        issue = read_lines(lines)

        self.assertEqual(pm_reader.story_points(issue), 3)
        self.assertEqual(pm_reader.votes(issue.planning.records), {"dev": 3, "qa": 3})
        self.assertEqual(issue.rejected, 1)

    def test_a_rejected_first_story_points_is_not_replaced_by_a_later_one(self) -> None:
        issue = read_lines([*planning_block({"dev": 3, "qa": 3}, story(5, "median")), story(3, "median")])

        self.assertIsNone(pm_reader.story_points(issue))
        self.assertEqual(issue.rejected, 2)

    def test_a_planning_block_before_story_points_is_valid_without_them(self) -> None:
        issue = read_lines([line(rec="block", kind="planning", requested_by="dev"), estimate("dev"), estimate("reviewer")])

        self.assertIsNone(pm_reader.story_points(issue))
        self.assertEqual((issue.rejected, len(pm_reader.estimates(issue))), (0, 2))

    def test_votes_and_story_points_outside_a_planning_block_are_rejected(self) -> None:
        issue = pm_reader.read_blocks([
            pm_reader.Block((header(1), vote("dev", 3), story(3, "median"), invocation("dev", 1, "complete")), pm_reader.LOCAL, 0),
        ])

        self.assertEqual(issue.rejected, 2)
        self.assertEqual([record["rec"] for record in issue.cycles[0].records], ["invocation"])

    def test_the_architect_votes_without_becoming_an_estimable_role(self) -> None:
        lines = planning_block({"dev": 3, "qa": 5}, story(5, "median"), voters={"dev": 3, "qa": 5, "architect": 5})
        issue = read_lines([*lines, line(rec="estimate_blocked", role="architect", blocked_reason="too_large")])

        self.assertEqual(pm_reader.story_points(issue), 5)
        self.assertEqual(set(pm_reader.estimates(issue)), {"dev", "qa"})
        self.assertIsNone(pm_reader.planned_value("architect", pm_reader.estimates(issue)))
        # A blocked estimate is never published, the architect's included.
        self.assertEqual(issue.rejected, 1)
        self.assertTrue(pm_records.is_valid({"rec": "estimate_blocked", "role": "architect", "blocked_reason": "too_large"}))
        self.assertFalse(pm_records.is_valid({"rec": "estimate", "role": "architect", "estimate_min": 5,
                                              "estimate_usd_eq": 1, "estimate_tokens": 900}))


class ThreeSourcesTests(unittest.TestCase):
    """F1: the session, the local file and the comment give the same story points for the same planning block."""

    SOURCES = (from_session, from_local_file, from_comment)

    def assert_every_source(self, lines: list[str], expected: int | None) -> None:
        for source in self.SOURCES:
            with self.subTest(source=source.__name__):
                self.assertEqual(source(lines), expected)

    def test_after_a_vote_taken_again_every_source_gives_the_final_story_points(self) -> None:
        estimators = {"dev": 2, "reviewer": 8, "qa": 3}
        self.assertEqual(pm_reader.allowed_story_points(list(estimators.values()), False), {(8, "highest")})
        final = {"dev": 5, "reviewer": 8, "qa": 5}
        lines = planning_block(estimators, story(5, "median"), voters=final)

        self.assert_every_source(lines, 5)
        # Recording the first round instead would not match the story points.
        self.assert_every_source(planning_block(estimators, story(5, "median")), None)

    def test_in_a_tie_every_source_gives_the_architect_choice_or_the_higher_middle(self) -> None:
        estimators = {"dev": 3, "qa": 5}
        with_architect = {"dev": 3, "qa": 5, "architect": 3, "reviewer": 5}

        self.assert_every_source(planning_block(estimators, story(3, "architect"), voters=with_architect), 3)
        self.assert_every_source(planning_block(estimators, story(5, "upper_middle")), 5)
        self.assert_every_source(planning_block(estimators, story(3, "upper_middle")), None)
        self.assert_every_source(planning_block(estimators, story(3, "architect")), None)


if __name__ == "__main__":
    unittest.main()


class StoryPointsReferenceTest(unittest.TestCase):
    """F9, F11: the record reference allows a planning block without story points after a failed tie."""

    def test_the_reference_allows_at_most_one_story_points(self) -> None:
        reference = (REPO_ROOT / "core/skills/process-metrics/references/records-v1.md").read_text(encoding="utf-8")

        self.assertIn("At most one in a planning block, and only with `points` lines; none when a tie could not be broken",
                      reference)
        self.assertNotIn("Exactly one in a planning block that has `points` lines", reference)

