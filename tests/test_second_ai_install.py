"""Installer tests of the second-ai runtime and of the owner's settings file (issue #108, criterion 6).
They run the real scripts on a copy of the toolkit with a temporary HOME passed only to subprocesses."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
import unittest
from collections.abc import Iterator

from test_install import InstallerTestCase, snapshot
from test_validate import ValidatorTestCase

RUNTIME = ".local/share/ifdev-agent-team/second-ai"
OWNER_DIRECTORY = ".config/ifdev-agent-team"
SETTINGS = f"{OWNER_DIRECTORY}/ai.md"
CONTENT = "# AI settings v1\n\n## AIs\n- [x] Claude\n"
# Never valid settings: the installer must not even look at the file.
OTHER_CONTENT = "anything, \u00e7 and no final newline"


class RuntimeItemTests(InstallerTestCase):
    """That the runtime stays while one of its two targets is installed is in tests/test_codex_target.py, for
    every shared item."""

    def test_symlinked_parents_are_refused_without_changes(self) -> None:
        scripts = (("install.sh", "--target", "claude"), ("install.sh", "--target", "all", "--dry-run"), ("uninstall.sh", "--target", "codex"))

        for parent, command in zip((".local", ".local/share", ".local/share/ifdev-agent-team"), scripts):
            with self.subTest(parent=parent, command=command):
                shutil.rmtree(self.home)
                link = self.home / parent
                link.parent.mkdir(parents=True)
                os.symlink(self.outside, link)
                before = snapshot(self.home)

                result = self.run_script(*command)

                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"refusing symlinked parent directory: {link}", result.stderr)
                self.assertEqual(snapshot(self.home), before)
                self.assertEqual(list(self.outside.iterdir()), [])

    def test_a_directory_of_the_user_at_the_destination_is_backed_up_and_siblings_stay(self) -> None:
        self.write_home(f"{RUNTIME}/mine.txt", "mine\n")
        self.write_home(".local/share/other/data", "data\n")

        result = self.install()

        self.assertIn("1 backed up", result.stdout)
        self.assertEqual((self.backup_dirs()[0] / RUNTIME / "mine.txt").read_text(), "mine\n")
        self.assert_ok(self.run_script("uninstall.sh"))
        self.assertEqual((self.home / ".local/share/other/data").read_text(), "data\n")


class OwnerFileTests(InstallerTestCase):
    """The file stays byte-identical, with its mode and time, and is never created."""

    def state(self) -> tuple:
        path = self.home / SETTINGS
        status = path.lstat()

        return path.read_bytes(), status.st_mode, status.st_mtime_ns, status.st_ino, snapshot(self.home / OWNER_DIRECTORY)

    def runs(self, args: tuple[str, ...]) -> Iterator[tuple[str, subprocess.CompletedProcess]]:
        """Every run of a machine's life: dry runs, install, upgrade, status and uninstall."""
        for script, extra in (("install.sh", ("--dry-run",)), ("install.sh", ()), ("install.sh", ()), ("status.sh", ()),
                              ("uninstall.sh", ("--dry-run",)), ("uninstall.sh", ())):
            yield script, self.run_script(script, *args, *extra)

    def run_installed(self, *arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, "-I", "-S", "-B", str(self.home / RUNTIME / "second_ai.py"), *arguments],
            env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"}, cwd=self.outside, capture_output=True, text=True, timeout=30, check=False,
        )

    def assert_runtime_works(self, status: int) -> None:
        self.assertEqual(os.readlink(self.home / RUNTIME), str(self.repo_real / "second-ai"))
        check = self.run_installed("check")
        self.assertEqual((check.returncode, check.stderr), (status, ""), check.stdout)
        self.assertIn(f"~/{SETTINGS}: {'invalid' if status else 'valid'}", check.stdout)
        self.assertFalse((self.repo / "second-ai/__pycache__").exists())

    def test_each_target_links_the_runtime_and_leaves_the_file_byte_identical(self) -> None:
        for target, content, mode, status in (("claude", CONTENT, 0o600, 0), ("codex", OTHER_CONTENT, 0o666, 1)):
            self.write_home(SETTINGS, content).chmod(mode)
            (self.home / OWNER_DIRECTORY).chmod(0o755)
            before = self.state()

            for number, (script, result) in enumerate(self.runs(("--target", target))):
                with self.subTest(target=target, script=script, number=number):
                    self.assert_ok(result)
                    self.assertEqual(self.state(), before)

                    if script == "install.sh" and number:
                        self.assert_runtime_works(status)

            self.assertFalse(os.path.lexists(self.home / RUNTIME))

    def test_the_file_is_never_created(self) -> None:
        for script, result in self.runs(("--target", "all")):
            with self.subTest(script=script):
                self.assert_ok(result)
                self.assertFalse(os.path.lexists(self.home / ".config"))

    def test_an_older_install_is_upgraded_without_touching_the_file(self) -> None:
        """A machine whose recorded install predates the runtime."""
        self.write_home(SETTINGS, CONTENT)
        self.install()
        (self.home / RUNTIME).unlink()
        before = self.state()

        result = self.run_script("install.sh")

        self.assert_ok(result)
        self.assertIn("1 linked, 0 copied, 0 backed up", result.stdout)
        self.assertEqual(self.state(), before)

    def test_no_item_table_names_the_owners_directory(self) -> None:
        tables = re.findall(r"^(?:MANAGED|MOVED|RETIRED)_ITEMS=\((.*?)^\)", (self.repo / "scripts/lib/common.sh").read_text(),
                            re.MULTILINE | re.DOTALL)
        self.assertEqual(len(tables), 3)
        destinations = re.findall(r'^ *"[^"|]+\|([^"|]+)', "".join(tables), re.MULTILINE)
        self.assertIn(RUNTIME, destinations)
        self.assertEqual([item for item in destinations if item.startswith(".config")], [])


class ValidatorTests(ValidatorTestCase):
    def test_a_missing_runtime_file_is_reported(self) -> None:
        for name in ("second_ai.py", "sa_config.py", "sa_registry.py"):
            (self.root / "second-ai" / name).unlink()

        status, output = self.validate()

        self.assertEqual(status, 1, output)

        for name in ("second_ai.py", "sa_config.py", "sa_registry.py"):
            self.assertRegex(output, rf"ERROR second-ai/{name}: .*missing")


if __name__ == "__main__":
    unittest.main()
