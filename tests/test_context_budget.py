"""Tests for scripts/context_budget.py with synthetic files in a temporary directory."""

from __future__ import annotations

import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import context_budget  # noqa: E402


class ContextBudgetTest(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="ifdev-ai-tools-budget-"))
        self.addCleanup(shutil.rmtree, self.root)
        (self.root / "core/rules").mkdir(parents=True)
        (self.root / "dist/claude").mkdir(parents=True)

    def write(self, rel: str, text: str) -> None:
        (self.root / rel).write_text(text, encoding="utf-8")

    def test_estimate_rounds_up_bytes_per_token(self) -> None:
        self.assertEqual(context_budget.estimate_tokens(0), 0)
        self.assertEqual(context_budget.estimate_tokens(1), 1)
        self.assertEqual(context_budget.estimate_tokens(4), 1)
        self.assertEqual(context_budget.estimate_tokens(5), 2)

    def test_counts_entry_point_and_rules_without_paths(self) -> None:
        self.write("dist/claude/CLAUDE.md", "a" * 10)
        self.write("core/rules/plain.md", "# Plain\n")
        self.write("core/rules/other-key.md", "---\ndescription: x\n---\nbody\n")
        self.write("core/rules/scoped.md", '---\npaths:\n  - "src/**/*.ts"\n---\nbody\n')

        always, on_demand = context_budget.classify(self.root)

        self.assertEqual(
            always,
            [("dist/claude/CLAUDE.md", 10), ("core/rules/other-key.md", 28), ("core/rules/plain.md", 8)],
        )
        self.assertEqual(on_demand, [("core/rules/scoped.md", 38)])

    def test_counts_nested_rules_and_skips_non_markdown_files(self) -> None:
        self.write("dist/claude/CLAUDE.md", "a" * 4)
        (self.root / "core/rules/area").mkdir()
        self.write("core/rules/area/nested.md", "# Nested\n")
        self.write("core/rules/area/scoped.md", "---\npaths: ['*.py']\n---\n")
        self.write("core/rules/notes.txt", "not a rule\n")

        always, on_demand = context_budget.classify(self.root)

        self.assertEqual(always, [("dist/claude/CLAUDE.md", 4), ("core/rules/area/nested.md", 9)])
        self.assertEqual(on_demand, [("core/rules/area/scoped.md", 24)])

    def test_size_is_measured_in_bytes_not_characters(self) -> None:
        self.write("dist/claude/CLAUDE.md", "é")  # two bytes in UTF-8

        always, _ = context_budget.classify(self.root)

        self.assertEqual(always, [("dist/claude/CLAUDE.md", 2)])

    def test_paths_detection(self) -> None:
        self.assertTrue(context_budget.has_paths("---\npaths:\n  - '*.py'\n---\nbody\n"))
        self.assertFalse(context_budget.has_paths("# No frontmatter\npaths: in body\n"))
        self.assertFalse(context_budget.has_paths("---\nname: x\n---\npaths: in body\n"))
        # Unparsable frontmatter is counted as always loaded (conservative).
        self.assertFalse(context_budget.has_paths("---\npaths: [unclosed\n---\n"))
        self.assertFalse(context_budget.has_paths("---\npaths: '*.py'\n"))
        self.assertFalse(context_budget.has_paths("---\npaths: []\n---\nbody\n"))
        self.assertFalse(context_budget.has_paths("---\npaths:\n---\nbody\n"))

    def test_render_reports_total_and_method(self) -> None:
        output = context_budget.render([("a.md", 10), ("b.md", 7)], [])

        self.assertIn("ceil(bytes / 4)", output)
        self.assertIn("not a tokenizer count", output)
        self.assertRegex(output, r"\n\s+17\s+5\s+total\n")
        self.assertIn("(none)", output)

    def test_codex_counts_its_global_file_whole_and_nothing_on_demand(self) -> None:
        (self.root / "dist/codex").mkdir(parents=True)
        self.write("dist/codex/AGENTS.md", "c" * 9)
        self.write("core/rules/scoped.md", "---\npaths: ['*.py']\n---\n")

        self.assertEqual(context_budget.classify_codex(self.root), ([("dist/codex/AGENTS.md", 9)], []))

    def test_report_lists_each_generated_target_and_skips_missing_ones(self) -> None:
        self.write("dist/claude/CLAUDE.md", "x" * 8)

        claude_only = context_budget.report(self.root)

        self.assertTrue(claude_only.startswith("Target: claude\n"))
        self.assertNotIn("Target: codex", claude_only)

        (self.root / "dist/codex").mkdir(parents=True)
        self.write("dist/codex/AGENTS.md", "c" * 12)
        both = context_budget.report(self.root)

        claude, codex = both.split("\n\nTarget: codex\n")
        self.assertRegex(claude, r"\n\s+8\s+2\s+total\n")
        self.assertRegex(codex, r"\n\s+12\s+3\s+dist/codex/AGENTS.md\n\s+12\s+3\s+total\n")

    def write_skill(self, name: str, frontmatter: str) -> None:
        (self.root / "core/skills" / name).mkdir(parents=True)
        self.write(f"core/skills/{name}/SKILL.md", f"---\n{frontmatter}\n---\n\n# Body not counted\n")

    def test_skills_count_name_and_description_bytes_and_split_hidden_ones(self) -> None:
        # Issue #143, AC35: the name + description of each skill, hidden ones apart.
        self.write_skill("listed", "name: listed\ndescription: Synthetic é.")
        self.write_skill("hidden", "name: hidden\ndescription: Read by a role.\ndisable-model-invocation: true")
        self.write_skill("broken", "name: [unclosed")
        self.write_skill("no-description", "name: no-description")

        skills = context_budget.skill_descriptions(self.root)

        self.assertEqual(
            skills,
            [("broken", 0, False), ("hidden", 6 + 15, True), ("listed", 6 + 13, False), ("no-description", 14, False)],
        )
        output = context_budget.render_skills(skills)
        self.assertRegex(output, r"\n\s+33\s+9\s+listed \(3\)\n\s+21\s+6\s+hidden \(1\)\n\s+54\s+14\s+total \(4\)$")

    def test_report_adds_the_skills_only_when_the_skills_directory_exists(self) -> None:
        self.write("dist/claude/CLAUDE.md", "x" * 8)

        self.assertNotIn("Skills:", context_budget.report(self.root))

        self.write_skill("one", "name: one\ndescription: Abc.")
        report = context_budget.report(self.root)

        self.assertTrue(report.startswith("Target: claude\n"))
        self.assertRegex(report, r"\n\nSkills: [^\n]+\n[^\n]+\n\s+7\s+2\s+listed \(1\)\n\s+0\s+0\s+hidden \(0\)\n\s+7\s+2\s+total \(1\)$")

    def test_report_without_any_generated_target_says_so(self) -> None:
        self.assertIn("No generated entry point found", context_budget.report(self.root))

    def test_cli_prints_report_for_root(self) -> None:
        self.write("dist/claude/CLAUDE.md", "x" * 8)
        self.write("core/rules/scoped.md", "---\npaths: ['*.md']\n---\n")

        result = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts/context_budget.py"), "--root", str(self.root)],
            capture_output=True,
            text=True,
            check=True,
        )

        self.assertRegex(result.stdout, r"\n\s+8\s+2\s+dist/claude/CLAUDE.md\n\s+8\s+2\s+total\n")
        self.assertRegex(result.stdout, r"\n\s+\d+\s+\d+\s+core/rules/scoped.md$")


if __name__ == "__main__":
    unittest.main()
