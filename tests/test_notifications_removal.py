"""Tests for the removal of the toolkit's notifications (issue #155) by scripts/install.sh and scripts/uninstall.sh: a
machine that installed an earlier version keeps three hook entries in ~/.claude/settings.json and the notification
links, and the next run of either script removes them. Each test runs the real scripts in subprocesses with a temporary
HOME and synthetic files; the developer's HOME is never used."""

from __future__ import annotations

import json
import os
import shutil
import stat
import subprocess
import unittest
from pathlib import Path

from test_install import (
    MANAGED,
    RETIRED_NOTIFY_LEGACY,
    SETTINGS_JSON,
    TARGETS_STATE,
    InstallerTestCase,
    legacy_hook_settings,
    snapshot,
)

HOOK_EVENTS = ("Stop", "StopFailure", "Notification")
# The notification links of an install made after decision record 0004, by destination: the claude target's three and
# the codex target's copy of the notifier.
CLAUDE_LINKS = {
    ".claude/hooks/agent-notify.sh": "scripts/agent-notify.sh",
    ".claude/hooks/agent-notify-hook.sh": "targets/claude/hooks/agent-notify-hook.sh",
    ".codex/notify/agent-notify-codex.sh": "targets/codex/notify/agent-notify-codex.sh",
}
CODEX_LINKS = {
    ".codex/notify/agent-notify-codex.sh": "targets/codex/notify/agent-notify-codex.sh",
    ".codex/notify/agent-notify.sh": "scripts/agent-notify.sh",
}
ALL_LINKS = {**CLAUDE_LINKS, **CODEX_LINKS}
THIRD_PARTY = {"type": "command", "command": "echo mine"}
CODEX_CONFIG = ".codex/config.toml"
# A config.toml with the `notify` line the removed guide told users to add: the toolkit never reads or edits it.
CODEX_CONFIG_CONTENT = 'model = "synthetic"\nnotify = ["bash", "/synthetic/home/.codex/notify/agent-notify-codex.sh"]\n'


def removal_lines(stdout: str, prefix: str = "") -> list[str]:
    return [line for line in stdout.splitlines() if line.startswith(f"{prefix}remove: ~/{SETTINGS_JSON} ")]


class NotificationRemovalTestCase(InstallerTestCase):
    def leave_old_notifications(self, targets: str = "claude", links: dict[str, str] | None = None, **settings: object) -> dict:
        """Simulates a machine that installed <targets> with an earlier version: the targets recorded, the notification
        links to this checkout's old sources and settings.json with the hook entries next to <settings>."""
        self.write_home(TARGETS_STATE, "".join(f"{name}\n" for name in targets.split()))
        chosen = links if links is not None else (ALL_LINKS if "codex" in targets.split() else CLAUDE_LINKS)

        for destination, source in chosen.items():
            path = self.home / destination
            path.parent.mkdir(parents=True, exist_ok=True)
            os.symlink(self.repo_real / source, path)

        data = legacy_hook_settings(**settings)
        self.write_home(SETTINGS_JSON, json.dumps(data, indent=4) + "\n")
        return data

    def settings(self) -> dict:
        return json.loads((self.home / SETTINGS_JSON).read_text())

    def assert_links_gone(self, links: dict[str, str] = ALL_LINKS) -> None:
        for destination in links:
            self.assert_absent(self.home / destination)

    def assert_links_kept(self, links: dict[str, str]) -> None:
        for destination, source in links.items():
            self.assertEqual(os.readlink(self.home / destination), str(self.repo_real / source), destination)

    def hooks_backups(self) -> list[Path]:
        return [path for path in self.backup_dirs() if path.name.endswith("-hooks")]

    def run_with_python3_wrapper(self, script: str, body: str, *args: str) -> subprocess.CompletedProcess:
        """Runs <script> with a python3 that first runs the Bash <body>, which sees the call's arguments and REAL_PYTHON3,
        then hands the call to the real python3."""
        real_python3 = shutil.which("python3")
        self.assertIsNotNone(real_python3)
        fake_bin = self.tmp / "fake-bin"
        fake_bin.mkdir(exist_ok=True)
        fake = fake_bin / "python3"
        fake.write_text(f'#!/usr/bin/env bash\nREAL_PYTHON3="{real_python3}"\n{body}exec "$REAL_PYTHON3" "$@"\n')
        fake.chmod(0o700)
        env = {"PATH": f"{fake_bin}:{os.environ.get('PATH', '/usr/bin:/bin')}", "HOME": str(self.home), **self.coverage_env}
        return subprocess.run(["bash", str(self.repo / "scripts" / script), *args], env=env, cwd=self.tmp, capture_output=True,
                              text=True, timeout=60)

    def run_with_failing_removal(self, script: str, *args: str) -> subprocess.CompletedProcess:
        """Runs <script> with a python3 that fails the real (not dry-run) removal of the hook entries."""
        return self.run_with_python3_wrapper(
            script,
            'if [[ "${1:-}" == *claude_hooks.py && "${2:-}" == "uninstall" && " $* " != *" --dry-run "* ]]; then\n'
            '  echo "error: synthetic removal failure" >&2\n'
            "  exit 1\n"
            "fi\n",
            *args,
        )


class FreshInstallTests(NotificationRemovalTestCase):
    def test_a_fresh_install_creates_no_settings_hook_or_notifier(self) -> None:
        # AC1, AC2, AC13
        self.write_home(CODEX_CONFIG, CODEX_CONFIG_CONTENT)

        for target in ("claude", "codex", "all"):
            with self.subTest(target=target):
                for args in (("--target", target, "--dry-run"), ("--target", target)):
                    result = self.install(*args)
                    self.assertNotRegex(result.stdout + result.stderr, r"(?i)hook|notif")

                for path in (SETTINGS_JSON, ".claude/hooks", ".codex/notify"):
                    self.assert_absent(self.home / path)
                self.assertEqual((self.home / CODEX_CONFIG).read_text(), CODEX_CONFIG_CONTENT)

    def test_an_absent_or_empty_settings_file_is_left_as_it_is(self) -> None:
        # AC11
        self.install()
        self.assert_absent(self.home / SETTINGS_JSON)

        for content in ("", "  \n", "{}\n"):
            with self.subTest(content=content):
                path = self.write_home(SETTINGS_JSON, content)
                before = snapshot(self.home)

                result = self.install()

                self.assertEqual(path.read_text(), content)
                self.assertEqual(snapshot(self.home), before)
                self.assertNotRegex(result.stdout, r"(?i)hook|notif")


class InstallRemovalTests(NotificationRemovalTestCase):
    def test_reinstalling_removes_the_hook_entries_and_the_links(self) -> None:
        # AC3, AC4, AC7
        old = self.leave_old_notifications(permissions={"allow": ["Bash(ls)"]}, model="synthetic")
        old["hooks"]["Stop"].append({"hooks": [THIRD_PARTY]})
        mixed = {"matcher": "custom", "hooks": [{"type": "command", "command": old["hooks"]["Notification"][0]["hooks"][0]["command"]},
                                                THIRD_PARTY]}
        old["hooks"]["Notification"].append(mixed)
        old["hooks"]["PreToolUse"] = [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo guard"}]}]
        old["hooks"]["SubagentStop"] = [{"hooks": [THIRD_PARTY]}]
        settings = self.write_home(SETTINGS_JSON, json.dumps(old, indent=4) + "\n")
        settings.chmod(0o640)
        before = settings.read_bytes()

        result = self.install()

        self.assertEqual(removal_lines(result.stdout), [f"remove: ~/{SETTINGS_JSON} {event} hook" for event in HOOK_EVENTS])
        self.assertEqual(self.settings(), {
            "permissions": {"allow": ["Bash(ls)"]},
            "model": "synthetic",
            "hooks": {
                "Stop": [{"hooks": [THIRD_PARTY]}],
                "Notification": [{"matcher": "custom", "hooks": [THIRD_PARTY]}],
                "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo guard"}]}],
                "SubagentStop": [{"hooks": [THIRD_PARTY]}],
            },
        })
        self.assertEqual(stat.S_IMODE(settings.stat().st_mode), 0o640)
        self.assertEqual(sorted(path.name for path in settings.parent.iterdir() if path.name.startswith(".")), [])
        [backup] = self.hooks_backups()
        self.assertEqual((backup / SETTINGS_JSON).read_bytes(), before)
        self.assertEqual((backup / "MANIFEST").read_text(), f"{SETTINGS_JSON}\n")
        # The links are removed without a backup of their own, after the entries that run the hook.
        self.assertEqual(self.backup_dirs(), [backup])
        self.assert_links_gone(CLAUDE_LINKS)

        for destination in CLAUDE_LINKS:
            self.assertEqual(result.stdout.count(f"removed retired link: ~/{destination}"), 1, result.stdout)

        self.assertLess(result.stdout.index(f"remove: ~/{SETTINGS_JSON} Stop hook"),
                        result.stdout.index("removed retired link: ~/.claude/hooks/agent-notify-hook.sh"))
        self.assert_all_links()
        # S9: the emptied directories stay.
        self.assertEqual(list((self.home / ".claude/hooks").iterdir()), [])

        after = snapshot(self.home)
        rerun = self.install()

        self.assertEqual(snapshot(self.home), after)
        self.assertNotRegex(rerun.stdout, r"(?i)hook|notif")
        self.assertIn("0 retired removed", rerun.stdout)

    def test_the_pre_0004_sources_are_removed_too(self) -> None:
        # AC4
        self.leave_old_notifications(links=RETIRED_NOTIFY_LEGACY)

        result = self.run_script("install.sh")

        self.assert_ok(result)
        self.assert_links_gone(RETIRED_NOTIFY_LEGACY)
        self.assertEqual(len(removal_lines(result.stdout)), 3)
        self.assertIn(f"{len(RETIRED_NOTIFY_LEGACY)} retired removed", result.stdout)

    def test_installing_only_codex_also_removes_the_entries_while_claude_is_recorded(self) -> None:
        # AC5
        self.leave_old_notifications("claude codex", synthetic=True)

        result = self.install("--target", "codex")

        self.assertEqual(len(removal_lines(result.stdout)), 3)
        self.assertEqual(self.settings(), {"synthetic": True})
        self.assert_links_gone()
        self.assertEqual((self.home / TARGETS_STATE).read_text(), "claude\ncodex\n")

    def test_a_hook_link_removed_from_a_codex_only_machine_takes_its_entries_along(self) -> None:
        # AC5: no run removes the hook script while settings.json still runs it, whatever is recorded.
        self.leave_old_notifications("codex", links=ALL_LINKS, synthetic=True)

        self.install("--target", "codex")

        self.assertEqual(self.settings(), {"synthetic": True})
        self.assert_links_gone()

    def test_a_codex_only_machine_without_the_hook_link_never_reads_settings_json(self) -> None:
        self.write_home(TARGETS_STATE, "codex\n")
        (self.home / ".claude").mkdir()
        target = self.outside / "settings.json"
        target.write_text(json.dumps(legacy_hook_settings()))
        os.symlink(target, self.home / SETTINGS_JSON)

        result = self.install("--target", "codex")

        self.assertNotRegex(result.stdout + result.stderr, r"(?i)hook|notif")
        self.assertTrue((self.home / SETTINGS_JSON).is_symlink())

    def test_dry_run_lists_every_entry_and_link_and_changes_nothing(self) -> None:
        # AC6
        self.leave_old_notifications("claude codex")
        before = snapshot(self.home)

        result = self.run_script("install.sh", "--dry-run")

        self.assert_ok(result)
        self.assertEqual(removal_lines(result.stdout, "would "), [f"would remove: ~/{SETTINGS_JSON} {event} hook" for event in HOOK_EVENTS])

        for destination in ALL_LINKS:
            self.assertEqual(result.stdout.count(f"would remove retired link: ~/{destination}"), 1, result.stdout)

        self.assertEqual(snapshot(self.home), before)

    def test_paths_that_are_not_links_to_this_checkout_are_kept(self) -> None:
        # AC8
        self.leave_old_notifications(links={})
        self.write_home(".claude/hooks/agent-notify.sh", "#!/bin/sh\necho my own notifier\n")
        elsewhere = self.outside / "agent-notify-hook.sh"
        elsewhere.write_text("#!/bin/sh\n")
        os.symlink(elsewhere, self.home / ".claude/hooks/agent-notify-hook.sh")
        (self.home / ".codex/notify").mkdir(parents=True)
        os.symlink(self.outside / "other checkout/targets/codex/notify/agent-notify-codex.sh", self.home / ".codex/notify/agent-notify-codex.sh")

        result = self.install()

        for destination in CLAUDE_LINKS:
            self.assertEqual(result.stdout.count(f"kept retired path (not a link to this repository): ~/{destination}"), 1, result.stdout)

        self.assertEqual((self.home / ".claude/hooks/agent-notify.sh").read_text(), "#!/bin/sh\necho my own notifier\n")
        self.assertEqual(os.readlink(self.home / ".claude/hooks/agent-notify-hook.sh"), str(elsewhere))
        self.assertTrue((self.home / ".codex/notify/agent-notify-codex.sh").is_symlink())

    def test_a_failed_removal_of_the_entries_changes_no_link(self) -> None:
        # AC5: the entries go first, so a failure there leaves the hook script they run in place.
        self.leave_old_notifications()
        settings = (self.home / SETTINGS_JSON).read_bytes()

        result = self.run_with_failing_removal("install.sh")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("synthetic removal failure", result.stderr)
        self.assertEqual((self.home / SETTINGS_JSON).read_bytes(), settings)
        self.assert_links_kept(CLAUDE_LINKS)

        for destination in MANAGED:
            self.assert_absent(self.home / destination)


class UninstallRemovalTests(NotificationRemovalTestCase):
    def test_uninstall_removes_the_entries_and_the_links(self) -> None:
        # AC9
        self.install()
        self.leave_old_notifications(synthetic=True)

        dry = self.run_script("uninstall.sh", "--dry-run")
        self.assert_ok(dry)
        self.assertEqual(len(removal_lines(dry.stdout, "would ")), 3)

        result = self.run_script("uninstall.sh")

        self.assert_ok(result)
        self.assertEqual(removal_lines(result.stdout), [f"remove: ~/{SETTINGS_JSON} {event} hook" for event in HOOK_EVENTS])
        self.assertEqual(self.settings(), {"synthetic": True})
        self.assertEqual(len(self.hooks_backups()), 1)
        self.assert_links_gone(CLAUDE_LINKS)
        self.assertIn(f"{len(CLAUDE_LINKS)} retired removed", result.stdout)

    def test_uninstall_without_entries_leaves_settings_json_alone(self) -> None:
        # AC9
        self.install()
        path = self.write_home(SETTINGS_JSON, '{"synthetic": true}\n')
        stamp = path.stat().st_mtime_ns

        result = self.run_script("uninstall.sh")

        self.assert_ok(result)
        self.assertNotRegex(result.stdout, r"(?i)hook|notif")
        self.assertEqual((path.read_text(), path.stat().st_mtime_ns), ('{"synthetic": true}\n', stamp))
        self.assertEqual(self.hooks_backups(), [])

    def test_entries_written_after_a_no_op_preflight_are_never_rewritten_without_the_lock(self) -> None:
        # AC9: with nothing to change the run takes no lock, so it must not rewrite settings.json either. Another run
        # writing the entries right after the preflight is simulated deterministically: the preflight's own python3 call
        # writes them once it has finished.
        path = self.write_home(SETTINGS_JSON, '{"synthetic": true}\n')
        written = json.dumps(legacy_hook_settings(synthetic=True), indent=4) + "\n"
        injected = self.tmp / "injected-settings.json"
        injected.write_text(written)
        marker = self.tmp / "injected.done"

        result = self.run_with_python3_wrapper(
            "uninstall.sh",
            f'if [[ "${{1:-}}" == *claude_hooks.py && " $* " == *" --dry-run "* && ! -e "{marker}" ]]; then\n'
            '  status=0\n'
            '  "$REAL_PYTHON3" "$@" || status=$?\n'
            f'  cp -- "{injected}" "{path}"\n'
            f'  : > "{marker}"\n'
            '  exit "$status"\n'
            "fi\n",
        )

        self.assert_ok(result)
        self.assertTrue(marker.exists())
        self.assertNotRegex(result.stdout, r"(?i)hook|notif")
        self.assertEqual(path.read_text(), written)
        self.assert_absent(self.home / ".ifdev-ai-tools")

    def test_uninstalling_codex_removes_the_entries_while_claude_is_recorded(self) -> None:
        # AC5, AC9
        self.install("--target", "all")
        self.leave_old_notifications("claude codex", synthetic=True)

        result = self.run_script("uninstall.sh", "--target", "codex")

        self.assert_ok(result)
        self.assertEqual(self.settings(), {"synthetic": True})
        self.assert_links_gone()
        self.assertEqual((self.home / TARGETS_STATE).read_text(), "claude\n")

    def test_a_failed_removal_of_the_entries_removes_no_link(self) -> None:
        # AC5
        self.install()
        self.leave_old_notifications()
        settings = (self.home / SETTINGS_JSON).read_bytes()

        result = self.run_with_failing_removal("uninstall.sh")

        self.assertNotEqual(result.returncode, 0)
        self.assertEqual((self.home / SETTINGS_JSON).read_bytes(), settings)
        self.assert_links_kept(CLAUDE_LINKS)
        self.assert_all_links()


class RefusalTests(NotificationRemovalTestCase):
    """AC10: an unsafe or malformed settings.json stops both scripts before any change."""

    CASES = {
        "invalid JSON": "{ not json",
        "not an object": "[1, 2, 3]",
        "hooks not an object": json.dumps({"hooks": ["x"]}),
        "managed event not an array": json.dumps({"hooks": {"Stop": "x"}}),
        "managed group without hooks": json.dumps({"hooks": {"Notification": [{"matcher": "x"}]}}),
    }

    def assert_refused(self, script: str, *args: str) -> None:
        before = snapshot(self.home)
        outside = snapshot(self.outside)

        result = self.run_script(script, *args)

        self.assertEqual(result.returncode, 1, result.stdout + result.stderr)

        if script == "install.sh" and "--dry-run" not in args:
            self.assertIn("no changes were made", result.stderr)

        self.assertEqual(snapshot(self.home), before)
        self.assertEqual(snapshot(self.outside), outside)

    def test_both_scripts_refuse_before_any_change(self) -> None:
        for label, content in self.CASES.items():
            for script, args in (("install.sh", ()), ("install.sh", ("--dry-run",)), ("uninstall.sh", ()), ("uninstall.sh", ("--target", "codex"))):
                with self.subTest(label=label, script=script, args=args):
                    shutil.rmtree(self.home)
                    self.make_home()
                    self.leave_old_notifications("claude codex")
                    self.write_home(SETTINGS_JSON, content)
                    self.assert_refused(script, *args)

    def test_a_symlinked_settings_file_is_refused_before_any_change(self) -> None:
        target = self.outside / "settings.json"
        target.write_text(json.dumps(legacy_hook_settings()))

        for script in ("install.sh", "uninstall.sh"):
            with self.subTest(script=script):
                shutil.rmtree(self.home)
                self.make_home()
                self.leave_old_notifications()
                (self.home / SETTINGS_JSON).unlink()
                os.symlink(target, self.home / SETTINGS_JSON)
                self.assert_refused(script)


class CodexConfigTests(NotificationRemovalTestCase):
    def test_the_notify_line_of_codex_config_is_never_read_or_edited(self) -> None:
        # AC13
        self.leave_old_notifications("claude codex")
        config = self.write_home(CODEX_CONFIG, CODEX_CONFIG_CONTENT)
        stamp = config.stat().st_mtime_ns

        for script, args in (("install.sh", ()), ("install.sh", ()), ("uninstall.sh", ())):
            with self.subTest(script=script):
                self.assert_ok(self.run_script(script, *args))
                self.assertEqual((config.read_text(), config.stat().st_mtime_ns), (CODEX_CONFIG_CONTENT, stamp))


if __name__ == "__main__":
    unittest.main()
