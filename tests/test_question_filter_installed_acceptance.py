"""QA acceptance tests of the question filter (issue #125) in the installed view: after the real installer runs with a
temporary HOME passed only to its subprocess, the Claude and Codex `analyst` and `po` agents carry the filter, the
fallback and the rule on technical decisions (AC1 to AC4), no other installed agent gained them (the owner's decision
that only `analyst.md` and `po.md` change), and the `architect` agent they hand technical decisions to is installed
next to them. The Codex agents are read through their parsed `developer_instructions`, the text Codex actually loads.
"""

from __future__ import annotations

import unittest

from test_codex_target import CodexTestCase
from test_question_filter_acceptance import FAILS, FILTER, TECHNICAL, flat

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None

FILTERING_AGENTS = {"analyst", "po"}
TECHNICAL_OPENING = "about technical decisions (stack, architecture, infrastructure, code standards)"


class InstalledQuestionFilterTests(CodexTestCase):
    """One real install of both targets; every installed agent is read once."""

    def installed_agents(self) -> dict[str, dict[str, str]]:
        """The flattened instructions of each installed agent, by target and agent name."""
        claude = {path.stem: flat(path.read_text(encoding="utf-8"))
                  for path in sorted((self.home / ".claude/agents").glob("*.md"))}
        codex = {path.stem: flat(tomllib.loads(path.read_text(encoding="utf-8"))["developer_instructions"])
                 for path in sorted((self.home / ".codex/agents").glob("*.toml"))}

        return {"claude": claude, "codex": codex}

    def test_ac1_to_ac4_only_the_installed_analyst_and_po_filter_questions_and_the_architect_is_there(self) -> None:
        if tomllib is None:
            self.skipTest("tomllib needs Python 3.11+")

        self.install("--target", "all")

        for target, agents in self.installed_agents().items():
            with self.subTest(target=target):
                self.assertLessEqual(FILTERING_AGENTS | {"architect", "ux"}, set(agents))
                self.assertEqual({name for name, text in agents.items() if FILTER in text}, FILTERING_AGENTS)
                self.assertEqual({name for name, text in agents.items() if TECHNICAL_OPENING in text},
                                 FILTERING_AGENTS)

                for name in sorted(FILTERING_AGENTS):
                    with self.subTest(agent=name):
                        self.assertIn(FAILS, agents[name])
                        self.assertIn(TECHNICAL, agents[name])


if __name__ == "__main__":
    unittest.main()
