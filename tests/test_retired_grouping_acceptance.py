"""Acceptance tests for issue #147 (decision record 0011, decisions 4, 5 and 11), written from its acceptance
criteria: retired destinations listed under several old sources are planned as one path by install.sh and
uninstall.sh (AC1), and the review-pair generator stays inactive in the repository (AC6).

The installer tests run the real scripts in subprocesses with a temporary HOME on a copy of the toolkit whose
RETIRED_ITEMS gain synthetic entries. The developer's HOME is never used.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import unittest
from pathlib import Path

from test_install import RETIRED, RETIRED_SOURCE, InstallerTestCase, snapshot

REPO_ROOT = Path(__file__).resolve().parent.parent

KEPT = "kept retired path (not a link to this repository): ~/{}"
REMOVED = "removed retired link: ~/{}"
WOULD_REMOVE = "would remove retired link: ~/{}"


class RetiredGroupingAcceptanceTests(InstallerTestCase):
    """AC1: one destination, one outcome, whatever the number of old sources listing it; other destinations keep
    their own outcome in the same run."""

    # Three old sources for one destination, so the tie-break is exercised beyond a pair.
    GROUPED = ".claude/agents/old-role.md"
    SOURCES = ("claude/agents/old-role.md", "dist/claude/agents/old-role.md", "core/agents/old-role.md")
    # A second grouped destination, to show grouping never crosses destinations.
    OTHER = ".claude/agents/other-old-role.md"
    OTHER_SOURCES = ("claude/agents/other-old-role.md", "dist/claude/agents/other-old-role.md")

    def setUp(self) -> None:
        super().setUp()
        common = self.repo / "scripts/lib/common.sh"
        content = common.read_text()
        start = content.index("RETIRED_ITEMS=(") + len("RETIRED_ITEMS=(")
        entries = [f"{source}|{self.GROUPED}" for source in self.SOURCES]
        entries += [f"{source}|{self.OTHER}" for source in self.OTHER_SOURCES]
        common.write_text(content[:start] + "".join(f'\n  "{entry}"' for entry in entries) + content[start:])

    def fresh_home(self) -> None:
        shutil.rmtree(self.home)
        self.make_home()

    def link(self, destination: str, source: str) -> Path:
        path = self.home / destination
        path.parent.mkdir(parents=True, exist_ok=True)
        os.symlink(self.repo_real / source, path)
        return path

    def run_both(self, script: str, *args: str) -> subprocess.CompletedProcess:
        return self.run_script(script, *self.target_args(script), *args)

    def test_ac1_a_link_to_any_of_three_old_sources_is_removed_once_and_never_reported_kept(self) -> None:
        for source in self.SOURCES:
            for script in ("install.sh", "uninstall.sh"):
                with self.subTest(source=source, script=script):
                    self.fresh_home()
                    link = self.link(self.GROUPED, source)

                    result = self.run_both(script)

                    self.assert_ok(result)
                    self.assert_absent(link)
                    self.assertEqual(result.stdout.count(self.GROUPED), 1, result.stdout)
                    self.assertIn(REMOVED.format(self.GROUPED), result.stdout)
                    self.assertIn("1 retired removed", result.stdout)

    def test_ac1_a_foreign_path_with_three_old_sources_is_kept_and_reported_once(self) -> None:
        for script in ("install.sh", "uninstall.sh"):
            with self.subTest(script=script):
                self.fresh_home()
                path = self.home / self.GROUPED
                path.parent.mkdir(parents=True)
                path.write_text("my own role\n")

                result = self.run_both(script)

                self.assert_ok(result)
                self.assertEqual(path.read_text(), "my own role\n")
                self.assertEqual(result.stdout.count(self.GROUPED), 1, result.stdout)
                self.assertIn(KEPT.format(self.GROUPED), result.stdout)
                self.assertIn("0 retired removed", result.stdout)

    def test_ac1_mixed_destinations_in_one_run_keep_their_own_outcome(self) -> None:
        # A managed link at one grouped destination, a user file at the other grouped destination and a user file
        # at the single-source senior-reviewer destination: one removal, two kept paths, each reported once.
        for script in ("install.sh", "uninstall.sh"):
            with self.subTest(script=script):
                self.fresh_home()
                link = self.link(self.GROUPED, self.SOURCES[1])
                other = self.write_home(self.OTHER, "my other role\n")
                single = self.write_home(RETIRED, "my senior reviewer\n")

                dry = self.run_both(script, "--dry-run")

                self.assert_ok(dry)
                self.assertEqual(dry.stdout.count(WOULD_REMOVE.format(self.GROUPED)), 1, dry.stdout)
                self.assertEqual(dry.stdout.count(KEPT.format(self.OTHER)), 1, dry.stdout)
                self.assertEqual(dry.stdout.count(KEPT.format(RETIRED)), 1, dry.stdout)
                self.assertNotIn(KEPT.format(self.GROUPED), dry.stdout)
                self.assertTrue(link.is_symlink())

                result = self.run_both(script)

                self.assert_ok(result)
                self.assert_absent(link)
                self.assertEqual(other.read_text(), "my other role\n")
                self.assertEqual(single.read_text(), "my senior reviewer\n")
                self.assertEqual(result.stdout.count(self.GROUPED), 1, result.stdout)
                self.assertEqual(result.stdout.count(self.OTHER), 1, result.stdout)
                self.assertEqual(result.stdout.count(RETIRED), 1, result.stdout)
                self.assertIn(REMOVED.format(self.GROUPED), result.stdout)
                self.assertIn("1 retired removed", result.stdout)

    def test_ac1_two_grouped_links_and_the_single_retired_link_are_all_removed(self) -> None:
        for script in ("install.sh", "uninstall.sh"):
            with self.subTest(script=script):
                self.fresh_home()
                links = [self.link(self.GROUPED, self.SOURCES[2]), self.link(self.OTHER, self.OTHER_SOURCES[0]),
                         self.link(RETIRED, RETIRED_SOURCE)]

                result = self.run_both(script)

                self.assert_ok(result)
                for link in links:
                    self.assert_absent(link)
                for destination in (self.GROUPED, self.OTHER, RETIRED):
                    self.assertEqual(result.stdout.count(REMOVED.format(destination)), 1, result.stdout)
                self.assertIn("3 retired removed", result.stdout)

    def test_ac1_uninstall_dry_run_reports_a_kept_grouped_path_once_and_changes_nothing(self) -> None:
        self.write_home(self.GROUPED, "my own role\n")
        before = snapshot(self.home)

        result = self.run_script("uninstall.sh", "--dry-run")

        self.assert_ok(result)
        self.assertEqual(result.stdout.count(KEPT.format(self.GROUPED)), 1, result.stdout)
        self.assertEqual(snapshot(self.home), before)

    def test_ac1_the_run_after_a_grouped_removal_is_silent(self) -> None:
        self.link(self.GROUPED, self.SOURCES[0])
        self.install()

        again = self.install()

        self.assertNotIn(self.GROUPED, again.stdout)
        self.assertIn("0 retired removed", again.stdout)


class ActivePairAcceptanceTests(unittest.TestCase):
    """AC6, after the switch of issue #144: only the `dev` and `architect` pairs are active, so every generated agent
    comes from its own source except their two reviewers, the only ones composed with the review part. Which sources
    set a pair is checked by ReviewPairTests.test_the_repository_pairs_the_dev_and_the_architect."""

    PAIRED = {"dev-reviewer": "dev", "architect-reviewer": "architect"}

    def test_ac6_only_the_generated_reviewers_come_from_the_review_part(self) -> None:
        sources = {path.stem for path in (REPO_ROOT / "core/agents").glob("*.md")}
        for directory, suffix in (("dist/claude/agents", "*.md"), ("dist/codex/agents", "*.toml")):
            generated = sorted((REPO_ROOT / directory).glob(suffix))
            with self.subTest(directory=directory):
                self.assertEqual({path.stem for path in generated}, sources | set(self.PAIRED))
            for path in generated:
                text = path.read_text(encoding="utf-8")
                with self.subTest(file=f"{directory}/{path.name}"):
                    if path.stem in self.PAIRED and suffix == "*.toml":
                        self.assertTrue(text.startswith(f"# Generated by scripts/build_targets.py from core/agents/"
                                                        f"{self.PAIRED[path.stem]}.md and core/reviewers/review.md"))
                    else:
                        self.assertNotIn("core/reviewers/review.md", text)


if __name__ == "__main__":
    unittest.main()
