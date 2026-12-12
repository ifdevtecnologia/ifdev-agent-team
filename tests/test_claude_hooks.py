"""Tests for scripts/lib/claude_hooks.py: the removal of the notification hooks that earlier toolkit versions merged
into ~/.claude/settings.json (issue #155). Only synthetic files in a temporary home."""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import shutil
import stat
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent


def load(name: str, rel: str):
    spec = importlib.util.spec_from_file_location(name, REPO_ROOT / rel)
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules[name] = module
    spec.loader.exec_module(module)
    return module


hooks = load("claude_hooks", "scripts/lib/claude_hooks.py")

OUR_EVENTS = ("Stop", "StopFailure", "Notification")
# Written out instead of taken from the module: these are the exact entries earlier versions installed, which
# machines still carry, so a change to HOOK_COMMANDS or HOOK_MATCHERS would stop removing them.
LEGACY_COMMANDS = {
    "Stop": "bash ~/.claude/hooks/agent-notify-hook.sh stop-success",
    "StopFailure": "bash ~/.claude/hooks/agent-notify-hook.sh stop-failure",
    "Notification": "bash ~/.claude/hooks/agent-notify-hook.sh notification",
}
LEGACY_MATCHER = "permission_prompt|idle_prompt|elicitation_dialog|elicitation_url_dialog|agent_needs_input"
THIRD_PARTY = {"type": "command", "command": "echo mine"}


def legacy_group(event: str, matcher: bool = True) -> dict:
    """The group an earlier version installed for <event>; without <matcher>, as installed before matchers existed."""
    group = {"matcher": LEGACY_MATCHER} if event == "Notification" and matcher else {}
    group["hooks"] = [{"type": "command", "command": LEGACY_COMMANDS[event]}]
    return group


def legacy_settings(matcher: bool = True) -> dict:
    return {"hooks": {event: [legacy_group(event, matcher)] for event in OUR_EVENTS}}


class ClaudeHooksTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="ifdev-ai-tools-hooks-test-"))
        self.addCleanup(shutil.rmtree, self.tmp, ignore_errors=True)
        self.home = self.tmp / "home"
        self.home.mkdir()
        self.settings = self.home / ".claude" / "settings.json"
        self.backups = self.home / ".ifdev-ai-tools" / "backups"

    def write_settings(self, data) -> None:
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.write_text(data if isinstance(data, str) else json.dumps(data), encoding="utf-8")

    def read_settings(self) -> dict:
        return json.loads(self.settings.read_text(encoding="utf-8"))

    def assert_refused_unchanged(self, dry_run: bool = False) -> Exception:
        before = self.settings.read_bytes() if self.settings.is_file() and not self.settings.is_symlink() else None

        with self.assertRaises(hooks.HookRemovalError) as raised:
            hooks.run(self.home, dry_run=dry_run)

        if before is not None:
            self.assertEqual(self.settings.read_bytes(), before)

        self.assertFalse((self.home / ".ifdev-ai-tools").exists())

        return raised.exception


class RemovalTests(ClaudeHooksTestCase):
    def test_the_legacy_commands_and_matcher_are_the_ones_removed(self) -> None:
        self.assertEqual(hooks.HOOK_COMMANDS, LEGACY_COMMANDS)
        self.assertEqual(hooks.HOOK_MATCHERS, {"Notification": LEGACY_MATCHER})

    def test_nothing_to_remove_prints_nothing_and_never_creates_the_file(self) -> None:
        # #155 AC11: absent, empty or without the entries; no backup either.
        for dry_run in (False, True):
            self.assertEqual(hooks.run(self.home, dry_run=dry_run), [])
            self.assertFalse(self.settings.parent.exists())

        for content in ("", "  \n", "{}", json.dumps({"hooks": {"Stop": [{"hooks": [THIRD_PARTY]}]}})):
            with self.subTest(content=content):
                self.write_settings(content)
                self.assertEqual(hooks.run(self.home, dry_run=False), [])
                self.assertEqual(self.settings.read_text(encoding="utf-8"), content)

        self.assertFalse((self.home / ".ifdev-ai-tools").exists())

    def test_removes_exactly_the_three_entries_and_keeps_the_file(self) -> None:
        # #155 AC3
        for matcher in (True, False):
            with self.subTest(matcher=matcher):
                self.write_settings(legacy_settings(matcher))

                lines = hooks.run(self.home, dry_run=False)

                self.assertEqual(lines[:3], [f"remove: ~/.claude/settings.json {event} hook" for event in OUR_EVENTS])
                self.assertEqual(len(lines), 4)
                self.assertTrue(lines[3].startswith("backed up: ~/.claude/settings.json -> "), lines[3])
                self.assertEqual(self.read_settings(), {})

    def test_dry_run_lists_each_entry_and_changes_nothing(self) -> None:
        # #155 AC6
        self.write_settings(legacy_settings())
        before = self.settings.read_bytes()

        self.assertEqual(hooks.run(self.home, dry_run=True), [f"would remove: ~/.claude/settings.json {event} hook" for event in OUR_EVENTS])
        self.assertEqual(self.settings.read_bytes(), before)
        self.assertFalse((self.home / ".ifdev-ai-tools").exists())

    def test_removes_only_the_events_that_carry_an_entry(self) -> None:
        settings = legacy_settings()
        del settings["hooks"]["StopFailure"]
        self.write_settings(settings)

        self.assertEqual(hooks.run(self.home, dry_run=True), ["would remove: ~/.claude/settings.json Stop hook",
                                                              "would remove: ~/.claude/settings.json Notification hook"])

    def test_preserves_every_other_key_event_group_and_command(self) -> None:
        # #155 AC3, AC7
        settings = legacy_settings()
        settings["permissions"] = {"allow": ["Bash(ls)"]}
        settings["model"] = "synthetic"
        settings["hooks"]["Stop"].append({"hooks": [THIRD_PARTY]})
        mixed = {"matcher": "custom", "hooks": [{"type": "command", "command": LEGACY_COMMANDS["Notification"]}, THIRD_PARTY]}
        settings["hooks"]["Notification"] = [mixed]
        settings["hooks"]["PreToolUse"] = [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo guard"}]}]
        self.write_settings(settings)

        hooks.run(self.home, dry_run=False)

        self.assertEqual(self.read_settings(), {
            "hooks": {
                "Stop": [{"hooks": [THIRD_PARTY]}],
                "Notification": [{"matcher": "custom", "hooks": [THIRD_PARTY]}],
                "PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "echo guard"}]}],
            },
            "permissions": {"allow": ["Bash(ls)"]},
            "model": "synthetic",
        })
        self.assertEqual(list(self.read_settings()), ["hooks", "permissions", "model"])

    def test_a_hand_edited_entry_with_another_path_is_kept(self) -> None:
        edited = {"hooks": {"Stop": [{"hooks": [{"type": "command", "command": "bash /elsewhere/agent-notify-hook.sh stop-success"}]}]}}
        self.write_settings(edited)

        self.assertEqual(hooks.run(self.home, dry_run=False), [])
        self.assertEqual(self.read_settings(), edited)

    def test_a_foreign_group_with_the_command_and_another_matcher_keeps_its_matcher(self) -> None:
        self.write_settings({"hooks": {"Notification": [{"matcher": "something_else", "hooks": [{"type": "command",
                                                                                                  "command": LEGACY_COMMANDS["Notification"]}]}]}})

        hooks.run(self.home, dry_run=False)

        self.assertEqual(self.read_settings(), {"hooks": {"Notification": [{"matcher": "something_else", "hooks": []}]}})

    def test_backs_up_the_previous_file_with_a_manifest(self) -> None:
        # #155 AC3
        self.write_settings(legacy_settings())
        before = self.settings.read_bytes()

        hooks.run(self.home, dry_run=False)

        backups = list(self.backups.iterdir())
        self.assertEqual(len(backups), 1)
        self.assertTrue(backups[0].name.endswith("-hooks"), backups[0].name)
        self.assertEqual((backups[0] / ".claude/settings.json").read_bytes(), before)
        self.assertEqual((backups[0] / "MANIFEST").read_text(encoding="utf-8"), ".claude/settings.json\n")

    def test_a_second_run_changes_nothing_and_makes_no_backup(self) -> None:
        # #155 AC4
        self.write_settings(legacy_settings())
        hooks.run(self.home, dry_run=False)
        after = self.settings.read_bytes()

        self.assertEqual(hooks.run(self.home, dry_run=False), [])
        self.assertEqual(self.settings.read_bytes(), after)
        self.assertEqual(len(list(self.backups.iterdir())), 1)


class RefusalTests(ClaudeHooksTestCase):
    """#155 AC10: refused before any change, dry run included."""

    def test_refuses_invalid_json_and_a_non_object(self) -> None:
        for content in ("{ not json", "[1, 2, 3]", '"text"', "null"):
            for dry_run in (False, True):
                with self.subTest(content=content, dry_run=dry_run):
                    self.write_settings(content)
                    self.assertIn("nothing was changed", str(self.assert_refused_unchanged(dry_run)))

    def test_refuses_a_malformed_hooks_member_or_managed_event(self) -> None:
        for data in ({"hooks": ["not", "an", "object"]}, {"hooks": {"Stop": "not-a-list"}}, {"hooks": {"Stop": ["not-an-object"]}},
                     {"hooks": {"Notification": [{"hooks": "not-a-list"}]}},
                     {"hooks": {**legacy_settings()["hooks"], "StopFailure": [legacy_group("StopFailure"), {"matcher": "x"}]}}):
            for dry_run in (False, True):
                with self.subTest(data=data, dry_run=dry_run):
                    self.write_settings(data)
                    self.assertIn("nothing was changed", str(self.assert_refused_unchanged(dry_run)))

    def test_ignores_a_malformed_unmanaged_event(self) -> None:
        settings = legacy_settings()
        settings["hooks"]["PreToolUse"] = "anything at all"
        self.write_settings(settings)

        hooks.run(self.home, dry_run=False)

        self.assertEqual(self.read_settings(), {"hooks": {"PreToolUse": "anything at all"}})

    def test_refuses_a_symlinked_settings_file_or_claude_directory(self) -> None:
        outside = self.tmp / "outside.json"
        outside.write_text(json.dumps(legacy_settings()), encoding="utf-8")
        self.settings.parent.mkdir()
        os.symlink(outside, self.settings)

        for dry_run in (False, True):
            self.assertIn("symlinked", str(self.assert_refused_unchanged(dry_run)))

        self.assertTrue(self.settings.is_symlink())
        self.assertEqual(json.loads(outside.read_text(encoding="utf-8")), legacy_settings())
        self.settings.unlink()
        self.settings.parent.rmdir()
        outside_dir = self.tmp / "outside-claude"
        outside_dir.mkdir()
        os.symlink(outside_dir, self.home / ".claude")
        self.assertIn("symlinked parent directory", str(self.assert_refused_unchanged()))

    def test_refuses_a_settings_path_that_is_not_a_file(self) -> None:
        self.settings.mkdir(parents=True)

        self.assertIn("not a regular file", str(self.assert_refused_unchanged()))

    def test_refuses_an_unsafe_backup_directory_before_writing(self) -> None:
        self.write_settings(legacy_settings())
        before = self.settings.read_bytes()
        outside = self.tmp / "outside-state"
        outside.mkdir()
        os.symlink(outside, self.home / ".ifdev-ai-tools")

        with self.assertRaises(hooks.HookRemovalError):
            hooks.run(self.home, dry_run=False)

        self.assertEqual(self.settings.read_bytes(), before)
        self.assertEqual(list(outside.iterdir()), [])


class AtomicWriteTests(ClaudeHooksTestCase):
    def test_leaves_no_temporary_file_behind_and_keeps_the_permissions(self) -> None:
        for mode in (0o600, 0o644):
            with self.subTest(mode=oct(mode)):
                self.write_settings(legacy_settings())
                self.settings.chmod(mode)

                hooks.run(self.home, dry_run=False)

                self.assertEqual(stat.S_IMODE(self.settings.stat().st_mode), mode)
                self.assertEqual([path.name for path in self.settings.parent.iterdir()], ["settings.json"])

    def test_cleans_up_the_temporary_file_when_the_replace_step_fails(self) -> None:
        self.write_settings(legacy_settings())
        before = self.settings.read_bytes()

        with mock.patch("os.replace", side_effect=OSError("boom")), self.assertRaises(OSError):
            hooks.run(self.home, dry_run=False)

        self.assertEqual([path.name for path in self.settings.parent.iterdir()], ["settings.json"])
        self.assertEqual(self.settings.read_bytes(), before)


class CommandLineTests(ClaudeHooksTestCase):
    def main(self, *arguments: str) -> tuple[int, str, str]:
        output, errors = io.StringIO(), io.StringIO()

        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            try:
                status = hooks.main(list(arguments))
            except SystemExit as exit_:
                status = exit_.code

        return status, output.getvalue(), errors.getvalue()

    def test_only_the_removal_is_accepted(self) -> None:
        # #155 AC12: install and status are gone, and calling them is a usage error.
        for action in ("install", "status", "merge", ""):
            with self.subTest(action=action):
                status, output, errors = self.main(action, "--home", str(self.home))

                self.assertEqual((status, output), (2, ""))
                self.assertIn("invalid choice", errors)

        self.assertFalse(self.settings.parent.exists())

        for name in ("plan_install", "_apply_install", "_group_payload", "status"):
            self.assertFalse(hasattr(hooks, name), name)

    def test_uninstall_prints_one_line_per_change_and_nothing_otherwise(self) -> None:
        self.assertEqual(self.main("uninstall", "--home", str(self.home)), (0, "", ""))
        self.write_settings(legacy_settings())
        self.assertEqual(self.main("uninstall", "--home", str(self.home), "--dry-run"),
                         (0, "".join(f"would remove: ~/.claude/settings.json {event} hook\n" for event in OUR_EVENTS), ""))

        status, output, errors = self.main("uninstall", "--home", str(self.home))

        self.assertEqual((status, errors, output.count("\n")), (0, "", 4))
        self.assertEqual(self.read_settings(), {})

    def test_errors_exit_one_on_stderr(self) -> None:
        self.write_settings("[]")
        status, output, errors = self.main("uninstall", "--home", str(self.home))

        self.assertEqual((status, output), (1, ""))
        self.assertTrue(errors.startswith("error: "), errors)

        for home in ("relative", str(self.tmp / "missing")):
            self.assertEqual(self.main("uninstall", "--home", home)[0], 1)


if __name__ == "__main__":
    unittest.main()
