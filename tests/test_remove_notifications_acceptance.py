"""Acceptance tests for issue #155 (remove the toolkit's notifications), written from its acceptance criteria and
complementing tests/test_notifications_removal.py: the owner's settings file with the retired "## Notifications" section
across every script that runs on an upgraded machine, the refusals of the uninstaller's dry run and the status of a
migrated machine. Each test runs the real scripts in subprocesses with a temporary HOME and synthetic files; the
developer's HOME and settings file are never used."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import unittest
from pathlib import Path

import test_notifications_removal
from test_install import REPO_ROOT, SETTINGS_JSON, legacy_hook_settings, snapshot
from test_notifications_removal import ALL_LINKS, NotificationRemovalTestCase

OWNER_DIRECTORY = ".config/ifdev-agent-team"
OWNER_SETTINGS = f"{OWNER_DIRECTORY}/config.md"
# The settings file an earlier version seeded: the example of this checkout with the section the notifications read,
# in the place the earlier example had it.
RETIRED_SECTION = "## Notifications\n- Desktop: off\n- Sound: on\n\n"
OLD_SETTINGS = (REPO_ROOT / "config.example.md").read_text(encoding="utf-8").replace("## Benchmark", f"{RETIRED_SECTION}## Benchmark", 1)
# A fixed modification time in the past, so any rewrite shows up whatever the file system's timestamp resolution.
OLD_MTIME_NS = 1_600_000_000_000_000_000


class RemoveNotificationsAcceptanceTestCase(NotificationRemovalTestCase):
    def setUp(self) -> None:
        super().setUp()
        shutil.copy2(REPO_ROOT / "CHANGELOG.md", self.repo / "CHANGELOG.md")

    def leave_owner_settings(self, mode: int) -> Path:
        directory = self.home / OWNER_DIRECTORY
        directory.mkdir(parents=True)
        directory.chmod(0o700)
        path = directory / "config.md"
        # The section is inserted before a title of the current example: fail loudly if that title changed.
        self.assertIn(RETIRED_SECTION, OLD_SETTINGS)
        path.write_text(OLD_SETTINGS, encoding="utf-8")
        path.chmod(mode)
        os.utime(path, ns=(OLD_MTIME_NS, OLD_MTIME_NS))
        return path

    @staticmethod
    def file_state(path: Path) -> tuple:
        """Bytes, mode, modification and change times and inode: a write, a chmod or a replacement changes one."""
        info = path.lstat()
        return path.read_bytes(), info.st_mode, info.st_mtime_ns, info.st_ctime_ns, info.st_ino

    def run_checked(self, script: str, *args: str) -> subprocess.CompletedProcess:
        result = self.run_script(script, *args)
        self.assert_ok(result)
        return result


class OwnerSettingsFileTests(RemoveNotificationsAcceptanceTestCase):
    def test_ac18_the_installer_status_and_uninstaller_never_edit_a_settings_file_with_the_old_section(self) -> None:
        # A machine upgraded from an earlier version: both targets recorded, the notification links, the hook entries in
        # settings.json and the seeded settings file with the retired section. Every run, including the migration
        # itself, leaves the file and its directory exactly as they were.
        runs = (
            ("install.sh", "--dry-run"),
            ("install.sh",),
            ("install.sh",),
            ("install.sh", "--target", "codex"),
            ("status.sh",),
            ("uninstall.sh", "--dry-run"),
            ("uninstall.sh", "--target", "codex"),
            ("uninstall.sh",),
        )

        for mode in (0o600, 0o644):
            with self.subTest(mode=oct(mode)):
                shutil.rmtree(self.home)
                self.make_home()
                self.leave_old_notifications("claude codex", synthetic=True)
                path = self.leave_owner_settings(mode)
                before = self.file_state(path)
                directory = snapshot(path.parent)

                for script, *args in runs:
                    result = self.run_script(script, *args)

                    self.assertEqual(result.returncode, 0, (script, *args, result.stdout + result.stderr))
                    self.assertEqual(self.file_state(path), before, (script, *args))
                    self.assertEqual(snapshot(path.parent), directory, (script, *args))

                # The migration did happen around the untouched file.
                self.assertEqual(json.loads((self.home / SETTINGS_JSON).read_text()), {"synthetic": True})
                self.assert_links_gone(ALL_LINKS)


class UninstallDryRunRefusalTests(RemoveNotificationsAcceptanceTestCase):
    DRY_RUNS = (("--dry-run",), ("--dry-run", "--target", "codex"))
    # The developer's malformed contents plus one more shape, and the symlink (None): each with the reason the
    # uninstaller's hooks preflight gives for it.
    CASES = {**test_notifications_removal.RefusalTests.CASES, "managed group not an object": json.dumps({"hooks": {"StopFailure": ["x"]}}), "symlink": None}
    REASONS = {
        "invalid JSON": "is not valid JSON",
        "not an object": "must contain a JSON object at the top level",
        "hooks not an object": '"hooks" must be a JSON object',
        "managed event not an array": '"hooks.Stop" must be a JSON array',
        "managed group without hooks": '"hooks.Notification[0].hooks" must be a JSON array',
        "managed group not an object": '"hooks.StopFailure[0]" must be a JSON object',
        "symlink": "refusing symlinked path",
    }

    def setUp(self) -> None:
        super().setUp()
        # A valid settings file an earlier version left: read through the link, it would have entries to remove.
        self.link_target = self.outside / "settings.json"
        self.link_target.write_text(json.dumps(legacy_hook_settings()))

    def leave_machine(self, content: str | None) -> None:
        """An earlier install of both targets (the notification links and settings.json with the hook entries), with
        settings.json replaced by <content>, or by a link to a valid one when None."""
        shutil.rmtree(self.home)
        self.make_home()
        self.leave_old_notifications("claude codex")
        settings = self.home / SETTINGS_JSON

        if content is None:
            settings.unlink()
            os.symlink(self.link_target, settings)
        else:
            settings.write_text(content)

    def test_ac10_control_the_same_machine_with_a_valid_settings_file_lists_removals(self) -> None:
        # Without this, a refusal below could only mean the dry run had nothing to list.
        for args in self.DRY_RUNS:
            with self.subTest(args=args):
                shutil.rmtree(self.home)
                self.make_home()
                self.leave_old_notifications("claude codex")

                result = self.run_checked("uninstall.sh", *args)

                self.assertIn(f"would remove: ~/{SETTINGS_JSON} Stop hook", result.stdout)
                self.assertIn("would remove retired link: ~/", result.stdout)

    def test_ac10_the_uninstallers_dry_run_refuses_a_malformed_or_symlinked_settings_file_without_any_change(self) -> None:
        self.assertEqual(self.CASES.keys(), self.REASONS.keys())

        for label, content in self.CASES.items():
            for args in self.DRY_RUNS:
                with self.subTest(label=label, args=args):
                    self.leave_machine(content)
                    before, outside = snapshot(self.home), snapshot(self.outside)

                    result = self.run_script("uninstall.sh", *args)

                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn("hooks preflight failed", result.stderr)
                    self.assertIn(self.REASONS[label], result.stderr)
                    self.assertNotIn("would remove", result.stdout)
                    self.assertEqual(snapshot(self.home), before)
                    self.assertEqual(snapshot(self.outside), outside)


class MigratedStatusTests(RemoveNotificationsAcceptanceTestCase):
    def test_ac20_a_migrated_machine_reports_everything_ok_without_hooks_or_notifications(self) -> None:
        # An earlier install of both targets: every managed link of today plus the old notification links and entries.
        self.install("--target", "all")
        self.leave_old_notifications("claude codex", synthetic=True)

        self.run_checked("install.sh")
        result = self.run_checked("status.sh")

        self.assertIn("summary: everything is ok", result.stdout)
        self.assertNotRegex(result.stdout + result.stderr, r"(?i)hook|notif")


if __name__ == "__main__":
    unittest.main()
