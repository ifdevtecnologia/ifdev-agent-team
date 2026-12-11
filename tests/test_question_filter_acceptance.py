"""Acceptance tests of the question filter of the `analyst` and `po` agents (issue #125), from its acceptance criteria.

Before recording a question for the user, both agents check three conditions (AC1); a question that fails them becomes a
recorded assumption or is dropped (AC2); technical decisions are never asked to the client (AC3). The text lives in the
tool-neutral sources and in every generated target (AC4), and the changelog announces it (AC5). The `ux` agent gets the
same filter in issue #159, not here. Expected phrases are literal on purpose.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
AGENTS = ("analyst", "po")

FILTER = "Filter every question before recording it for the user"
ALL_THREE = "Record it as blocking only when all three hold:"
CONDITIONS = (
    "only the business owner (the user or the client) knows or decides the answer;",
    "without the answer a slice is blocked or a rule would have to be invented;",
    "and the answer is not already, even in part, in the sources (the request, the documentation, the decisions or the"
    " conversation); when part of it is, ask only the part that is not.",
)
FAILS = "A question that fails the filter becomes a recorded assumption, with its reason and how to reverse it, or is dropped."
TECHNICAL = ("technical decisions (stack, architecture, infrastructure, code standards): the team takes them, or the"
             " `architect` agent takes them to the owner when they need a decision, and each is recorded as an assumption"
             " or a decision.")
TECHNICAL_OPENING = "Do not ask the client"
# Sentences other tests pin verbatim (tests/test_role_knowledge_skills.py) and the filter builds on.
KEPT = {
    "analyst": ("Do not invent business rules. Anything the sources do not define becomes an open question or a recorded"
                " assumption, never a silent decision.",
                "split into *blocking, need the user*"),
    "po": ("open questions split into blocking (need the user) and recorded assumptions (each with its reason and how to reverse it)",),
}
CHANGELOG_OPENING = "The `analyst` and `po` agents now filter every question before recording it for you"


def read(relative: str) -> str:
    return (REPO_ROOT / relative).read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


def section(text: str, heading: str) -> str:
    """The body of the level-2 <heading> of <text>, up to the next level-1 or level-2 heading."""
    match = re.search(rf"^## {re.escape(heading)}\n(.*?)(?=^#{{1,2}} |\Z)", text, re.MULTILINE | re.DOTALL)

    return match.group(1) if match else ""


def targets(agent: str) -> dict[str, str]:
    """The source of <agent> and its generated files, by path."""
    paths = (f"core/agents/{agent}.md", f"dist/claude/agents/{agent}.md", f"dist/codex/agents/{agent}.toml")

    return {path: read(path) for path in paths}


def changelog_entries(changelog: str, opening: str) -> list[tuple[str, str]]:
    """Each entry of <changelog> that starts with <opening>, flattened, with the level-2 and level-3 headings above it."""
    found = []
    release = heading = ""

    for block in re.split(r"\n(?=- |#)", changelog):
        if block.startswith("## "):
            release = block.split("\n", 1)[0]
            continue

        if block.startswith("#"):
            heading = block.split("\n", 1)[0]
            continue

        if flat(block[2:]).startswith(opening):
            found.append((f"{release} > {heading}", flat(block)))

    return found


class QuestionFilterTests(unittest.TestCase):
    """AC1 to AC3, checked in the How to work section of each source and in every generated target (AC4)."""

    def test_each_agent_filters_a_question_with_the_three_conditions(self) -> None:
        for agent in AGENTS:
            for path, text in targets(agent).items():
                work = flat(section(text, "How to work"))

                with self.subTest(file=path):
                    self.assertIn(FILTER, work)
                    self.assertIn(ALL_THREE, work)

                    for condition in CONDITIONS:
                        self.assertIn(condition, work)

    def test_a_question_that_fails_the_filter_is_an_assumption_or_dropped(self) -> None:
        for agent in AGENTS:
            for path, text in targets(agent).items():
                with self.subTest(file=path):
                    self.assertIn(FAILS, flat(section(text, "How to work")))

    def test_technical_decisions_are_not_asked_to_the_client(self) -> None:
        for agent in AGENTS:
            for path, text in targets(agent).items():
                work = flat(section(text, "How to work"))

                with self.subTest(file=path):
                    self.assertIn(TECHNICAL, work)
                    self.assertIn(TECHNICAL_OPENING, work.split(TECHNICAL, 1)[0][-80:])

    def test_the_filter_comes_after_the_rule_against_inventing_and_keeps_the_split(self) -> None:
        for agent, sentences in KEPT.items():
            text = flat(read(f"core/agents/{agent}.md"))

            with self.subTest(agent=agent):
                for sentence in sentences:
                    self.assertIn(sentence, text)

                self.assertLess(text.index("Do not invent business rules"), text.index(FILTER))

    def test_the_ux_agent_does_not_have_the_filter_yet(self) -> None:
        # Issue #159 gives the `ux` agent the filter and flips or removes this test.
        self.assertNotIn(FILTER, flat(read("core/agents/ux.md")))


class ChangelogTests(unittest.TestCase):
    """AC5: one entry under Unreleased > Changed, found by its own text."""

    def test_the_changelog_announces_the_filter(self) -> None:
        entries = changelog_entries(read("CHANGELOG.md"), CHANGELOG_OPENING)

        self.assertEqual([heading for heading, _ in entries], ["## Unreleased > ### Changed"])
        entry = entries[0][1]

        for phrase in ("only the business owner", "recorded assumption", "dropped", "Technical decisions",
                       "the `architect` agent", "The `ux` agent gets the same filter"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, entry)


if __name__ == "__main__":
    unittest.main()
