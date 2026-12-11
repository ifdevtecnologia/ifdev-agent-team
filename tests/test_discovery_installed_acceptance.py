"""QA acceptance tests of discovery from meeting transcripts and notes (issue #127, decision record 0013).

The installed view: after the real installer runs once for both targets with a temporary HOME passed only to its
subprocess, the hidden `discovery` skill is reachable on both skill paths with its Codex policy, only the installed
`analyst` and `po` (Claude Markdown and the `developer_instructions` Codex actually loads) cite it and carry their
discovery step (AC1, AC3, AC6), the installed `analyst` stays read-only in both targets (decision 2), and the installer
and `status.sh` account for the new item (forty-nine and forty-five items, three shared). The template of the questions
file is checked in the fast tier, by `test_discovery_template_acceptance`. Expected phrases are literal on purpose.
"""

from __future__ import annotations

import re
import unittest

import yaml

from test_codex_target import CodexTestCase
from test_discovery_acceptance import STEPS
from test_question_filter_acceptance import flat
from test_role_knowledge_skills import frontmatter

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None

CITATION = "the `discovery` skill"
DISCOVERY_AGENTS = {"analyst", "po"}
SKILL_LINKS = (".claude/skills/discovery", ".agents/skills/discovery")
READ_ONLY_NOTICE = "This role is read-only, and Codex does not enforce it"
# 49 claude links + 31 codex links - 3 shared, and the 14 Codex agent copies.
INSTALL_SUMMARY = "done: 77 linked, 14 copied, 0 backed up, 0 unchanged, 0 retired removed"


class InstalledDiscoveryTests(CodexTestCase):
    """One real install of both targets; every installed agent is read once."""

    def test_ac1_ac3_ac6_installed_skill_is_hidden_and_cited_only_by_a_read_only_analyst_and_the_po(self) -> None:
        if tomllib is None:
            self.skipTest("tomllib needs Python 3.11+")

        result = self.install("--target", "all")

        self.assertIn(INSTALL_SUMMARY, result.stdout)

        for rel in SKILL_LINKS:
            with self.subTest(skill=rel):
                skill = self.home / rel
                self.assertTrue(skill.is_symlink())
                self.assertIs(frontmatter((skill / "SKILL.md").read_text(encoding="utf-8"))["disable-model-invocation"],
                              True)
                self.assertEqual(yaml.safe_load((skill / "agents/openai.yaml").read_text(encoding="utf-8")),
                                 {"policy": {"allow_implicit_invocation": False}})

        claude_files = {path.stem: path.read_text(encoding="utf-8")
                        for path in sorted((self.home / ".claude/agents").glob("*.md"))}
        codex_files = {path.stem: tomllib.loads(path.read_text(encoding="utf-8"))
                       for path in sorted((self.home / ".codex/agents").glob("*.toml"))}
        installed = {"claude": {name: flat(text) for name, text in claude_files.items()},
                     "codex": {name: flat(agent["developer_instructions"]) for name, agent in codex_files.items()}}

        for target, agents in installed.items():
            with self.subTest(target=target):
                self.assertEqual({name for name, text in agents.items() if CITATION in text}, DISCOVERY_AGENTS)

                for name in sorted(DISCOVERY_AGENTS):
                    with self.subTest(agent=name):
                        self.assertIn(STEPS[name], agents[name])

        claude_head = claude_files["analyst"].split("\n---\n", 1)[0]
        self.assertIn("\ndisallowedTools: Write, Edit", claude_head)
        self.assertIn(READ_ONLY_NOTICE, installed["codex"]["analyst"])

        status = self.run_script("status.sh")

        self.assertEqual(status.returncode, 0, status.stdout + status.stderr)
        for rel in SKILL_LINKS:
            with self.subTest(status=rel):
                self.assertRegex(status.stdout, rf"(?m)^ok\s+~/{re.escape(rel)}$")
        self.assertIn("summary: everything is ok", status.stdout)


if __name__ == "__main__":
    unittest.main()
