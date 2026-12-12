"""Acceptance tests for upgrading a real pre-0004 install with `git pull` (decision record 0004, slice A).

A temporary clone of this repository is checked out at the last commit before the neutral layout,
installed with that commit's own install.sh into a temporary HOME, then moved to the current commit
the way `git pull` would. The developer's HOME is never used. The tests exercise the committed
HEAD, so uncommitted changes are not part of the upgrade; they skip when the pre-0004 commit is
not available (shallow clones).
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_install import (
    ADDED_COUNT,
    ADDED_SINCE_0004,
    LEGACY_SOURCES,
    MANAGED,
    MANAGED_COUNT,
    MOVED_COUNT,
    PRE_0004_COMMIT,
    RETIRED_PRE_0004,
    SETTINGS_JSON,
    TARGETS_STATE,
    snapshot,
)

REPO_ROOT = Path(__file__).resolve().parent.parent
BACKUPS = ".ifdev-ai-tools/backups"
HOOK_COMMAND = "bash ~/.claude/hooks/agent-notify-hook.sh"
HOOK_EVENTS = ("Stop", "StopFailure", "Notification")
# What the pre-0004 install leaves that a fresh install does not create (issue #155): its settings.json with the hook
# entries, rewritten once they are removed, and the directories of the notification links, which stay empty.
NOTIFICATION_LEFTOVERS = (SETTINGS_JSON, ".claude/hooks", ".codex", ".codex/notify")


def git(cwd: Path, *args: str) -> str:
    result = subprocess.run(["git", "-C", str(cwd), *args], capture_output=True, text=True, timeout=120)
    if result.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {result.stderr}")
    return result.stdout.strip()


def read_through(path: Path) -> dict:
    """Content seen through an installed link: file bytes, or every file below a directory."""
    if path.is_dir():
        return {p.relative_to(path).as_posix(): p.read_bytes() for p in sorted(path.rglob("*")) if p.is_file()}
    return {"": path.read_bytes()}


def read_only_agents(core_agents: Path) -> list[str]:
    return sorted(
        p.name for p in core_agents.glob("*.md") if re.search(r"^read_only:\s*true\s*$", p.read_text(), re.MULTILINE)
    )


class GitPullUpgradeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        if subprocess.run(["git", "-C", str(REPO_ROOT), "cat-file", "-e", f"{PRE_0004_COMMIT}^{{commit}}"]).returncode:
            raise unittest.SkipTest(f"commit {PRE_0004_COMMIT} is not available in this clone")
        cls.head = git(REPO_ROOT, "rev-parse", "HEAD")

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ifdev-ai-tools-upgrade-"))
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = self.tmp / "checkout with spaces"
        git(self.tmp, "clone", "--quiet", "--no-checkout", str(REPO_ROOT), str(self.repo))
        git(self.repo, "checkout", "--quiet", "--detach", PRE_0004_COMMIT)
        self.repo_real = self.repo.resolve()
        self.home = self.make_home("home dir")

    def make_home(self, name: str) -> Path:
        home = self.tmp / name
        home.mkdir()
        # Not writable by the group whatever the umask: the installer refuses such a home for the settings file.
        home.chmod(0o755)
        (home / ".claude").mkdir()
        (home / SETTINGS_JSON).write_text('{"synthetic": true}\n')
        return home

    def run_script(self, name: str, *args: str, home: Path | None = None) -> subprocess.CompletedProcess:
        env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home or self.home)}
        return subprocess.run(
            ["bash", str(self.repo / "scripts" / name), *args],
            env=env,
            cwd=self.tmp,
            capture_output=True,
            text=True,
            timeout=60,
        )

    def assert_ok(self, result: subprocess.CompletedProcess) -> None:
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def install_pre_0004_and_pull(self) -> None:
        self.assert_ok(self.run_script("install.sh"))
        git(self.repo, "checkout", "--quiet", "--detach", self.head)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")

    @staticmethod
    def without_backups(home: Path) -> dict:
        """The HOME snapshot without the backups and what the old notifications left."""
        return {rel: value for rel, value in snapshot(home).items() if not rel.startswith(BACKUPS) and rel not in NOTIFICATION_LEFTOVERS}

    @staticmethod
    def backups(home: Path) -> dict:
        return {rel: value for rel, value in snapshot(home).items() if rel.startswith(BACKUPS)}

    def test_after_git_pull_every_installed_link_resolves_to_the_current_content(self) -> None:
        self.install_pre_0004_and_pull()

        for destination in LEGACY_SOURCES:
            with self.subTest(destination=destination):
                installed = self.home / destination
                self.assertTrue(installed.is_symlink())
                self.assertTrue(installed.exists(), f"dangling after pull: {os.readlink(installed)}")
                self.assertEqual(read_through(installed), read_through(self.repo / MANAGED[destination]))
        # Issue #155: the hook entries stay in settings.json until the installer runs again, and their script is gone.
        self.assertIn(HOOK_COMMAND, (self.home / SETTINGS_JSON).read_text())

        # Issues #157 and #155: the reviewers and notification items retired since then dangle until the installer runs.
        for destination in RETIRED_PRE_0004:
            with self.subTest(retired=destination):
                self.assertTrue((self.home / destination).is_symlink())
                self.assertFalse((self.home / destination).exists())

    def test_after_git_pull_read_only_agents_still_block_write_and_edit(self) -> None:
        self.install_pre_0004_and_pull()

        names = read_only_agents(self.repo / "core/agents")
        self.assertIn("analyst.md", names)
        for name in names:
            with self.subTest(agent=name):
                destination = f".claude/agents/{name}"

                if destination in ADDED_SINCE_0004:
                    # An agent added since then is linked only when the installer runs again.
                    self.assertFalse(os.path.lexists(self.home / destination), destination)
                    continue

                text = (self.home / destination).read_text()
                frontmatter = text.split("---", 2)[1]
                disallowed = re.search(r"^disallowedTools:\s*(.+)$", frontmatter, re.MULTILINE)
                self.assertIsNotNone(disallowed, frontmatter)
                self.assertTrue({"Write", "Edit"} <= {t.strip() for t in disallowed.group(1).split(",")})

    def test_dry_run_after_git_pull_changes_nothing(self) -> None:
        self.install_pre_0004_and_pull()
        before = snapshot(self.home)

        result = self.run_script("install.sh", "--dry-run")

        self.assert_ok(result)
        self.assertEqual(result.stdout.count("would relink: "), MOVED_COUNT)
        self.assertEqual(result.stdout.count("would remove retired link: "), len(RETIRED_PRE_0004))
        for event in HOOK_EVENTS:
            self.assertIn(f"would remove: ~/.claude/settings.json {event} hook", result.stdout)
        self.assertIn("would record targets: claude", result.stdout)
        self.assertEqual(snapshot(self.home), before)

    def test_bare_install_after_git_pull_relinks_without_backups_like_a_fresh_claude_install(self) -> None:
        self.install_pre_0004_and_pull()
        backups_before = self.backups(self.home)

        result = self.run_script("install.sh")

        self.assert_ok(result)
        linked = MOVED_COUNT + ADDED_COUNT
        self.assertIn(f"{linked} linked, 0 copied, 0 backed up, {MANAGED_COUNT - linked} unchanged, "
                      f"{len(RETIRED_PRE_0004)} retired removed", result.stdout)
        # Issue #155: the only new backup is the settings.json that still had the hook entries.
        backups_after = self.backups(self.home)
        self.assertLessEqual(backups_before.items(), backups_after.items())
        new = {rel for rel in backups_after if rel not in backups_before and rel.count("/") == 2}
        self.assertEqual(len(new), 1, new)
        [backup] = new
        self.assertTrue(backup.endswith("-hooks"), backup)
        self.assertIn(HOOK_COMMAND, (self.home / backup / SETTINGS_JSON).read_text())
        self.assertEqual(json.loads((self.home / SETTINGS_JSON).read_text()), {"synthetic": True})
        fresh_home = self.make_home("fresh home")
        self.assert_ok(self.run_script("install.sh", "--target", "claude", home=fresh_home))
        self.assertEqual((fresh_home / SETTINGS_JSON).read_text(), '{"synthetic": true}\n')
        self.assertEqual(self.without_backups(self.home), self.without_backups(fresh_home))
        for destination, source in MANAGED.items():
            self.assertEqual(os.readlink(self.home / destination), str(self.repo_real / source), destination)

        rerun = self.run_script("install.sh")
        self.assert_ok(rerun)
        self.assertIn(f"0 linked, 0 copied, 0 backed up, {MANAGED_COUNT} unchanged, 0 retired removed", rerun.stdout)

    def test_uninstall_after_upgrade_leaves_nothing_managed(self) -> None:
        self.install_pre_0004_and_pull()
        self.assert_ok(self.run_script("install.sh"))

        result = self.run_script("uninstall.sh")

        self.assert_ok(result)
        self.assertIn(f"done: {MANAGED_COUNT} removed", result.stdout)
        self.assert_nothing_managed()

    def test_uninstall_right_after_git_pull_leaves_nothing_managed(self) -> None:
        self.install_pre_0004_and_pull()

        result = self.run_script("uninstall.sh")

        self.assert_ok(result)
        # Destinations added since 0004 were never linked by the old install; the retired ones are removed as such.
        self.assertIn(f"done: {MANAGED_COUNT - ADDED_COUNT} removed, {len(RETIRED_PRE_0004)} retired removed", result.stdout)
        self.assert_nothing_managed()

    def assert_nothing_managed(self) -> None:
        for destination in MANAGED:
            path = self.home / destination
            self.assertFalse(path.exists() or path.is_symlink(), destination)
        self.assertFalse((self.home / TARGETS_STATE).exists())
        self.assertNotIn(HOOK_COMMAND, (self.home / SETTINGS_JSON).read_text())
        links_to_checkout = [
            rel for rel, value in snapshot(self.home).items() if value[0] == "link" and str(self.repo_real) in value[1]
        ]
        self.assertEqual(links_to_checkout, [])


if __name__ == "__main__":
    unittest.main()
