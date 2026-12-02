"""Tests of the settings file's creation and of the installed reader (issue #119, criteria 8 to 10). The seeder runs
in this process on temporary homes; the installer tests run the real scripts on a copy of the toolkit with a
temporary HOME passed only to subprocesses. The user's real settings file is never read or written."""

from __future__ import annotations

import ast
import contextlib
import importlib.util
import io
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from test_install import InstallerTestCase, snapshot
from test_validate import ValidatorTestCase

REPO_ROOT = Path(__file__).resolve().parent.parent
SEEDER = REPO_ROOT / "scripts/lib/seed_settings.py"
EXAMPLE = (REPO_ROOT / "config.example.md").read_bytes()
OWNER_DIRECTORY = ".config/ifdev-agent-team"
SETTINGS = f"{OWNER_DIRECTORY}/config.md"
SETTINGS_RUNTIME = ".local/share/ifdev-agent-team/settings"
SECOND_AI_RUNTIME = ".local/share/ifdev-agent-team/second-ai"
# Never valid settings: what is there is the user's, whatever it holds.
OTHER_CONTENT = b"anything, \xc3\xa7 and no final newline"
# Runs an installed command through its module API with another home, as the tests may, and prints on stderr every
# file it opened, process it started or connection it made.
HARNESS = """\
import importlib.util, sys
events = []
PREFIXES = ("open", "os.", "subprocess.", "socket.", "pty.", "shutil.", "ctypes.", "urllib.", "fcntl.")
sys.addaudithook(lambda name, args: events.append((name, tuple(map(str, args)))) if name.startswith(PREFIXES) else None)
script, home, *arguments = sys.argv[1:]
# As the real command does for its own modules: no cache of the entry script is looked for in the checkout.
sys.pycache_prefix = "/dev/null"
spec = importlib.util.spec_from_file_location("installed_command", script)
module = importlib.util.module_from_spec(spec)
try:
    spec.loader.exec_module(module)
    status = module.main(arguments, home)
finally:
    print(repr(events), file=sys.stderr)
sys.exit(status)
"""


def load_seeder() -> object:
    """The seeder's module in this process: it refuses to load without -I and -S."""
    current = {flag: getattr(sys.flags, flag) for flag in dir(sys.flags) if isinstance(getattr(sys.flags, flag), int)}
    spec = importlib.util.spec_from_file_location("seed_settings", SEEDER)
    module = importlib.util.module_from_spec(spec)

    with mock.patch.object(sys, "flags", SimpleNamespace(**{**current, "isolated": 1, "no_site": 1})):
        spec.loader.exec_module(module)

    return module


class SeedTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="seed-settings-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home = self.tmp / "home"
        self.home.mkdir(mode=0o755)
        self.home.chmod(0o755)
        self.outside = self.tmp / "outside"
        self.outside.mkdir()
        self.settings = self.home / SETTINGS
        self.seeder = load_seeder()

    def seed(self, dry_run: bool = False) -> str:
        return self.seeder.seed(str(self.home), EXAMPLE, dry_run)

    def make_directory(self, mode: int = 0o700) -> Path:
        directory = self.settings.parent
        directory.mkdir(parents=True, exist_ok=True)
        directory.parent.chmod(0o700)
        directory.chmod(mode)

        return directory

    def remove_config(self) -> None:
        config = self.home / ".config"

        if config.is_symlink() or config.is_file():
            config.unlink()
        else:
            shutil.rmtree(config, ignore_errors=True)

    def assert_skipped(self, reason: str) -> None:
        before = snapshot(self.tmp)

        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run), self.assertRaises(self.seeder.Skipped) as skipped:
                self.seed(dry_run)

            self.assertEqual(str(skipped.exception), reason)

        self.assertEqual(snapshot(self.tmp), before)

    def assert_refused(self, reason: str) -> None:
        before = snapshot(self.tmp)

        for dry_run in (True, False):
            with self.subTest(dry_run=dry_run), self.assertRaises(self.seeder.Refused) as refused:
                self.seed(dry_run)

            self.assertEqual(str(refused.exception), reason)

        self.assertEqual(snapshot(self.tmp), before)


class SeedTests(SeedTestCase):
    """Criteria 8 and 9, on the seeder."""

    def test_an_absent_file_is_created_with_the_example_mode_0600_in_directories_0700(self) -> None:
        for umask in (0o022, 0o002, 0o077, 0o000):
            with self.subTest(umask=oct(umask)):
                shutil.rmtree(self.home / ".config", ignore_errors=True)
                previous = os.umask(umask)

                try:
                    self.assertEqual(self.seed(), "created")
                finally:
                    os.umask(previous)

                self.assertEqual(self.settings.read_bytes(), EXAMPLE)
                self.assertEqual(stat.S_IMODE(self.settings.stat().st_mode), 0o600)

                for directory in (self.home / ".config", self.settings.parent):
                    self.assertEqual(stat.S_IMODE(directory.stat().st_mode), 0o700)

                self.assertEqual(sorted(path.name for path in self.settings.parent.iterdir()), ["config.md"])

    def test_existing_directories_are_kept_as_they_are(self) -> None:
        self.make_directory(0o755)
        (self.home / ".config").chmod(0o755)

        self.assertEqual(self.seed(), "created")
        self.assertEqual(stat.S_IMODE(self.settings.parent.stat().st_mode), 0o755)

    def test_an_existing_file_in_any_state_is_present_and_untouched(self) -> None:
        def regular(mode: int) -> None:
            self.settings.write_bytes(OTHER_CONTENT)
            self.settings.chmod(mode)

        makers = {
            "regular": lambda: regular(0o600), "writable by others": lambda: regular(0o666), "unreadable": lambda: regular(0),
            "link": lambda: os.symlink(self.outside / "target", self.settings), "dangling link": lambda: os.symlink("missing", self.settings),
            "directory": self.settings.mkdir, "fifo": lambda: os.mkfifo(self.settings, 0o600),
        }

        for name, make in makers.items():
            with self.subTest(name=name):
                shutil.rmtree(self.home / ".config", ignore_errors=True)
                self.make_directory()
                make()
                # A snapshot reads the files: it would wait on the pipe and fail on the unreadable file.
                before = snapshot(self.tmp) if name not in ("unreadable", "fifo") else None

                for dry_run in (True, False):
                    self.assertEqual(self.seed(dry_run), "present")

                if before is not None:
                    self.assertEqual(snapshot(self.tmp), before)

                self.assertEqual(list(self.outside.iterdir()), [])

    def test_an_existing_file_is_present_whatever_the_home_directory_or_config(self) -> None:
        self.make_directory()
        self.settings.write_bytes(OTHER_CONTENT)
        linked_config = self.tmp / "linked config"

        for unsafe in ("home writable", "config writable", "config linked"):
            with self.subTest(unsafe=unsafe):
                if unsafe == "home writable":
                    self.home.chmod(0o777)
                elif unsafe == "config writable":
                    self.home.chmod(0o755)
                    (self.home / ".config").chmod(0o777)
                else:
                    (self.home / ".config").chmod(0o700)
                    (self.home / ".config").rename(linked_config)
                    os.symlink(linked_config, self.home / ".config")

                for dry_run in (True, False):
                    self.assertEqual(self.seed(dry_run), "present")

                self.assertEqual((linked_config if unsafe == "config linked" else self.home / ".config")
                                 .joinpath("ifdev-agent-team/config.md").read_bytes(), OTHER_CONTENT)

    def test_the_dry_run_reports_and_writes_nothing(self) -> None:
        for make in (lambda: None, lambda: (self.home / ".config").mkdir(mode=0o700), self.make_directory):
            make()
            before = snapshot(self.tmp)

            self.assertEqual(self.seed(dry_run=True), "would create")
            self.assertEqual(snapshot(self.tmp), before)

    def test_an_unsafe_home_directory_or_config_skips_the_file(self) -> None:
        cases = (
            ("", 0o775, "the home directory can be written by its group or by others"),
            ("", 0o757, "the home directory can be written by its group or by others"),
            (".config", 0o770, "~/.config can be written by its group or by others"),
            (".config", 0o1777, "~/.config can be written by its group or by others"),
            (".config", "link", "~/.config is a symbolic link"),
            (".config", "file", "~/.config is not a directory"),
        )

        for name, change, reason in cases:
            with self.subTest(name=name, change=change):
                self.remove_config()
                self.home.chmod(0o755)
                path = self.home / name

                if change == "link":
                    os.symlink(self.outside, path)
                elif change == "file":
                    path.write_text("")
                else:
                    path.mkdir(mode=0o700, exist_ok=True)
                    path.chmod(change)

                self.assert_skipped(reason)
                self.assertEqual(list(self.outside.iterdir()), [])

        self.remove_config()
        self.home.chmod(0o755)
        home_link = self.tmp / "home link"
        os.symlink(self.home, home_link)

        with self.assertRaises(self.seeder.Skipped) as skipped:
            self.seeder.seed(str(home_link), EXAMPLE, False)

        self.assertEqual(str(skipped.exception), "the home directory is a symbolic link")
        self.assertFalse(os.path.lexists(self.home / ".config"))

    def test_an_unsafe_settings_directory_is_refused(self) -> None:
        directory = self.settings.parent

        for change, reason in ((0o770, "can be written by its group or by others"), (0o707, "can be written by its group or by others"),
                               ("link", "is a symbolic link or not a directory"), ("file", "is a symbolic link or not a directory")):
            with self.subTest(change=change):
                self.remove_config()
                (self.home / ".config").mkdir(mode=0o700)

                if change == "link":
                    os.symlink(self.outside, directory)
                elif change == "file":
                    directory.write_text("")
                else:
                    directory.mkdir()
                    directory.chmod(change)

                self.assert_refused(f"~/.config/ifdev-agent-team {reason}")
                self.assertEqual(list(self.outside.iterdir()), [])

    @unittest.skipIf(os.geteuid() == 0, "root opens a directory without permission")
    def test_a_settings_directory_that_cannot_be_opened_is_refused_as_such(self) -> None:
        directory = self.make_directory(0o000)
        self.addCleanup(directory.chmod, 0o700)

        self.assert_refused("~/.config/ifdev-agent-team cannot be opened")

    def test_a_directory_of_another_user(self) -> None:
        """The settings directory of another user is refused; the home directory or ~/.config of another user skips."""
        self.make_directory()
        mine = os.geteuid()

        # The owner checks, in order: the existing settings directory, the home directory, ~/.config.
        for foreign, error, shown in ((0, self.seeder.Refused, "~/.config/ifdev-agent-team"), (1, self.seeder.Skipped, "the home directory"),
                                      (2, self.seeder.Skipped, "~/.config")):
            owners = [mine] * foreign + [mine + 1] + [mine] * 10
            owner = mock.patch.object(self.seeder.os, "geteuid", side_effect=owners)

            with self.subTest(shown=shown), owner, self.assertRaises(error) as raised:
                self.seed()

            self.assertEqual(str(raised.exception), f"{shown} belongs to another user")
            self.assertFalse(self.settings.exists())

    def test_a_directory_replaced_by_a_link_after_the_check_cannot_redirect_the_write(self) -> None:
        """Between the opening and the creation, the directory is moved away and a link to another directory takes its
        place: the file is written in the directory that was checked, and nothing outside it."""
        directory = self.make_directory()
        moved = self.tmp / "moved"
        real_open = os.open

        def open_then_swap(path: str, *arguments: int, **options: int) -> int:
            descriptor = real_open(path, *arguments, **options)

            if path == "ifdev-agent-team":
                directory.rename(moved)
                os.symlink(self.outside, directory)

            return descriptor

        with mock.patch.object(self.seeder.os, "open", side_effect=open_then_swap):
            self.assertEqual(self.seed(), "created")

        self.assertEqual(list(self.outside.iterdir()), [])
        self.assertEqual((moved / "config.md").read_bytes(), EXAMPLE)
        self.assertTrue(directory.is_symlink())

    def test_a_directory_replaced_by_a_link_before_the_check_is_refused(self) -> None:
        directory = self.make_directory()
        self.assertEqual(self.seed(dry_run=True), "would create")
        moved = directory.rename(self.tmp / "moved")
        os.symlink(moved, directory)

        self.assert_refused("~/.config/ifdev-agent-team is a symbolic link or not a directory")
        self.assertEqual(list(moved.iterdir()), [])

    def test_config_replaced_by_a_link_after_its_check_is_never_written_through(self) -> None:
        moved = self.tmp / "moved config"
        real_check = self.seeder._check_parents

        def check_then_swap(home: str) -> None:
            real_check(home)
            (self.home / ".config").rename(moved)
            os.symlink(self.outside, self.home / ".config")

        (self.home / ".config").mkdir(mode=0o700)

        with mock.patch.object(self.seeder, "_check_parents", side_effect=check_then_swap), self.assertRaises(self.seeder.Refused) as refused:
            self.seed()

        self.assertEqual(str(refused.exception), "~/.config is a symbolic link or not a directory")
        self.assertEqual(list(self.outside.iterdir()), [])
        self.assertEqual(list(moved.iterdir()), [])

    def test_a_file_created_meanwhile_is_never_overwritten(self) -> None:
        self.make_directory()
        real_link = os.link

        def create_then_link(*arguments: object, **options: object) -> None:
            self.settings.write_bytes(OTHER_CONTENT)
            real_link(*arguments, **options)

        with mock.patch.object(self.seeder.os, "link", side_effect=create_then_link):
            self.assertEqual(self.seed(), "present")

        self.assertEqual(self.settings.read_bytes(), OTHER_CONTENT)
        self.assertEqual(sorted(path.name for path in self.settings.parent.iterdir()), ["config.md"])

    def test_a_failed_write_leaves_no_temporary_file(self) -> None:
        self.make_directory()

        with mock.patch.object(self.seeder.os, "fsync", side_effect=OSError(5, "synthetic failure")), self.assertRaises(OSError):
            self.seed()

        self.assertEqual(list(self.settings.parent.iterdir()), [])

    def test_a_directory_that_vanishes_after_its_creation_is_a_failure(self) -> None:
        real_mkdir = os.mkdir

        def create_then_remove(name: str, *arguments: object, **options: object) -> None:
            real_mkdir(name, *arguments, **options)

            if name == "ifdev-agent-team":
                os.rmdir(name, dir_fd=options["dir_fd"])

        with mock.patch.object(self.seeder.os, "mkdir", side_effect=create_then_remove), self.assertRaises(OSError):
            self.seed()

        self.assertFalse(self.settings.exists())

    def test_a_failure_after_the_file_is_linked_is_only_a_warning(self) -> None:
        self.make_directory()
        real_unlink = os.unlink
        errors = io.StringIO()

        def fail_after_link(name: str, *arguments: object, **options: object) -> None:
            real_unlink(name, *arguments, **options)
            raise OSError(5, "synthetic failure")

        with mock.patch.object(self.seeder.os, "unlink", side_effect=fail_after_link), contextlib.redirect_stderr(errors):
            self.assertEqual(self.seed(), "created")

        self.assertEqual(self.settings.read_bytes(), EXAMPLE)
        self.assertEqual(errors.getvalue(), "warning: ~/.config/ifdev-agent-team/config.md was created, but its temporary file could not be "
                                            "removed or its directory synced\n")

    def test_the_writes_use_descriptors_without_following_links(self) -> None:
        tree = ast.parse(SEEDER.read_text(encoding="utf-8"))
        calls = [node for node in ast.walk(tree) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
                 and isinstance(node.func.value, ast.Name) and node.func.value.id == "os"]
        names = {node.func.attr for node in calls}

        self.assertLessEqual({"mkdir", "link", "unlink", "stat"}, names)
        self.assertNotIn("rename", names)
        self.assertNotIn("replace", names)

        for node in calls:
            if node.func.attr in ("mkdir", "unlink", "stat"):
                self.assertIn("dir_fd", {keyword.arg for keyword in node.keywords}, node.func.attr)

            if node.func.attr in ("link", "stat"):
                self.assertIn("follow_symlinks", {keyword.arg for keyword in node.keywords}, node.func.attr)

        source = SEEDER.read_text(encoding="utf-8")
        self.assertIn("O_NOFOLLOW", source)
        self.assertIn("O_EXCL", source)


class SeedCommandTests(SeedTestCase):
    def main(self, *arguments: str) -> tuple[int, str, str]:
        output, errors = io.StringIO(), io.StringIO()

        with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            status = self.seeder.main(list(arguments))

        return status, output.getvalue(), errors.getvalue()

    def test_what_it_did_or_would_do(self) -> None:
        example = str(REPO_ROOT / "config.example.md")
        shown = "~/.config/ifdev-agent-team/config.md"

        self.assertEqual(self.main("--dry-run", str(self.home), example), (0, f"would create: {shown} from config.example.md (mode 0600)\n", ""))
        self.assertEqual(self.main(str(self.home), example), (0, f"created: {shown} from config.example.md (mode 0600)\n", ""))
        self.assertEqual(self.main(str(self.home), example), (0, f"present: {shown} (left untouched)\n", ""))
        self.settings.parent.chmod(0o770)
        self.assertEqual(self.main(str(self.home), example),
                         (1, "", f"refused: ~/.config/ifdev-agent-team can be written by its group or by others; {shown} was not created\n"))
        shutil.rmtree(self.home / ".config")
        self.home.chmod(0o775)
        reason = "the home directory can be written by its group or by others"

        for arguments, state in ((("--dry-run",), "skipped"), ((), "not created")):
            self.assertEqual(self.main(*arguments, str(self.home), example),
                             (0, "", f"{state}: {shown}, because {reason}; the installation goes on without it\n"))

        self.assertFalse(os.path.lexists(self.home / ".config"))

    def test_usage_and_a_missing_or_large_example(self) -> None:
        for arguments in ((), (str(self.home),), ("relative", "x"), ("--dry-run",), ("--force", str(self.home), "x"),
                          (str(self.home), "x", "y")):
            self.assertEqual(self.main(*arguments)[0], 2, arguments)

        large = self.tmp / "large.md"
        large.write_bytes(b"\n" * (64 * 1024 + 1))

        for example in (self.tmp / "missing.md", large):
            status, output, errors = self.main(str(self.home), str(example))

            self.assertEqual((status, output), (1, ""))
            self.assertTrue(errors.startswith("refused: ~/.config/ifdev-agent-team/config.md could not be created: "), errors)

        self.assertFalse(self.settings.exists())

    def test_the_options_are_required(self) -> None:
        for options in ((), ("-I",), ("-S",)):
            result = subprocess.run([sys.executable, *options, str(SEEDER), "--dry-run", str(self.home), str(REPO_ROOT / "config.example.md")],
                                    env={"PATH": "/usr/bin:/bin"}, capture_output=True, text=True, timeout=30, check=False)

            self.assertEqual((result.returncode, result.stdout), (2, ""))

        self.assertEqual(list(self.home.iterdir()), [])


class InstallerSeedTests(InstallerTestCase):
    """Criteria 8 to 10, with the real installer."""

    def setUp(self) -> None:
        super().setUp()
        self.settings = self.home / SETTINGS

    def state(self) -> tuple:
        status = self.settings.lstat()

        return self.settings.read_bytes(), status.st_mode, status.st_mtime_ns, status.st_ino, snapshot(self.home / OWNER_DIRECTORY)

    def test_install_creates_the_file_and_links_the_reader_for_each_target(self) -> None:
        for target in ("claude", "codex"):
            with self.subTest(target=target):
                shutil.rmtree(self.home)
                self.make_home()

                result = self.install("--target", target)

                self.assertIn("created: ~/.config/ifdev-agent-team/config.md from config.example.md (mode 0600)", result.stdout)
                self.assertEqual(self.settings.read_bytes(), EXAMPLE)
                self.assertEqual(stat.S_IMODE(self.settings.stat().st_mode), 0o600)
                self.assertEqual(stat.S_IMODE(self.settings.parent.stat().st_mode), 0o700)
                self.assertEqual(os.readlink(self.home / SETTINGS_RUNTIME), str(self.repo_real / "settings"))
                self.assertEqual(os.readlink(self.home / SECOND_AI_RUNTIME), str(self.repo_real / "second-ai"))

    def test_the_dry_run_reports_and_writes_nothing(self) -> None:
        result = self.run_script("install.sh", "--target", "all", "--dry-run")

        self.assert_ok(result)
        self.assertIn("would create: ~/.config/ifdev-agent-team/config.md", result.stdout)
        self.assertFalse(os.path.lexists(self.home / ".config"))
        self.install("--target", "all")
        result = self.run_script("install.sh", "--dry-run")
        self.assertIn("present: ~/.config/ifdev-agent-team/config.md (left untouched)", result.stdout)

    def test_an_existing_file_is_never_changed_and_uninstall_keeps_it(self) -> None:
        for content, mode in ((EXAMPLE, 0o600), (OTHER_CONTENT, 0o666), (b"", 0o400)):
            with self.subTest(mode=oct(mode)):
                self.settings.parent.mkdir(parents=True, exist_ok=True)
                (self.home / ".config").chmod(0o700)
                self.settings.parent.chmod(0o700)
                self.settings.write_bytes(content)
                self.settings.chmod(mode)
                before = self.state()

                for script, extra in (("install.sh", ("--dry-run",)), ("install.sh", ()), ("install.sh", ()), ("status.sh", ()),
                                      ("uninstall.sh", ("--dry-run",)), ("uninstall.sh", ())):
                    result = self.run_script(script, "--target", "all", *extra)
                    self.assert_ok(result)
                    self.assertEqual(self.state(), before, script)

                self.assertFalse(os.path.lexists(self.home / SETTINGS_RUNTIME))

    def test_uninstall_keeps_the_created_file_and_its_directory(self) -> None:
        self.install("--target", "all")
        before = self.state()

        self.assert_ok(self.run_script("uninstall.sh"))

        self.assertEqual(self.state(), before)

    def test_an_unsafe_settings_directory_stops_the_installer_before_any_change(self) -> None:
        def writable_directory() -> None:
            self.settings.parent.mkdir(parents=True)
            (self.home / ".config").chmod(0o700)
            self.settings.parent.chmod(0o777)

        def linked_directory() -> None:
            (self.home / ".config").mkdir(mode=0o700)
            os.symlink(self.outside, self.settings.parent)

        cases = ((writable_directory, "~/.config/ifdev-agent-team can be written by its group or by others"),
                 (linked_directory, "~/.config/ifdev-agent-team is a symbolic link or not a directory"))

        for make, reason in cases:
            for extra in (("--dry-run",), ()):
                with self.subTest(reason=reason, extra=extra):
                    shutil.rmtree(self.home)
                    self.make_home()
                    make()
                    before = snapshot(self.home)

                    result = self.run_script("install.sh", "--target", "all", *extra)

                    self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                    self.assertIn(f"refused: {reason}; ~/.config/ifdev-agent-team/config.md was not created", result.stderr)
                    self.assertIn("no changes were made", result.stderr)
                    self.assertEqual(snapshot(self.home), before)
                    self.assertEqual(list(self.outside.iterdir()), [])

    def test_an_unsafe_home_directory_or_config_skips_the_file_and_installs_the_rest(self) -> None:
        def writable_home() -> None:
            self.home.chmod(0o775)

        def linked_config() -> None:
            os.symlink(self.outside, self.home / ".config")

        cases = ((writable_home, "the home directory can be written by its group or by others"),
                 (linked_config, "~/.config is a symbolic link"))

        for make, reason in cases:
            with self.subTest(reason=reason):
                shutil.rmtree(self.home)
                # Created whatever the umask: a group-writable home is one of the cases.
                self.home.mkdir()
                self.home.chmod(0o755)
                make()

                dry_run = self.run_script("install.sh", "--target", "all", "--dry-run")
                result = self.run_script("install.sh", "--target", "all")

                self.assert_ok(dry_run)
                self.assertIn(f"skipped: ~/.config/ifdev-agent-team/config.md, because {reason}", dry_run.stderr)
                self.assert_ok(result)
                self.assertEqual(result.stderr.count(f"not created: ~/.config/ifdev-agent-team/config.md, because {reason}"), 1, result.stderr)
                self.assertNotIn("skipped:", result.stderr)
                self.assertEqual(os.readlink(self.home / SETTINGS_RUNTIME), str(self.repo_real / "settings"))
                self.assertFalse(os.path.lexists(self.settings))
                self.assertEqual(list(self.outside.iterdir()), [])

    def test_the_installed_reader_checks_the_created_file_and_reads_only_its_code_and_the_file(self) -> None:
        self.install("--target", "codex")
        library = os.path.dirname(os.path.realpath(os.__file__))
        runtime = os.path.realpath(self.home / SETTINGS_RUNTIME)

        for script in (self.home / SETTINGS_RUNTIME / "toolkit_settings.py", self.home / SECOND_AI_RUNTIME / "second_ai.py"):
            with self.subTest(script=script.name):
                result = subprocess.run(
                    [sys.executable, "-I", "-S", "-B", "-c", HARNESS, str(script), str(self.home), "check"],
                    env={"HOME": str(self.home), "PATH": "", "LC_ALL": "C.UTF-8"}, cwd=self.outside, capture_output=True, text=True,
                    timeout=30, check=False,
                )

                *_, events_line = result.stderr.splitlines()
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertTrue(result.stdout.startswith("~/.config/ifdev-agent-team/config.md: valid\n"), result.stdout)
                self.assertIn("\n- Claude: off\n", result.stdout)
                opened = set()

                for name, arguments in ast.literal_eval(events_line):
                    # os.listdir and os.scandir: how the interpreter looks for modules.
                    self.assertIn(name, ("open", "os.listdir", "os.scandir"), arguments)

                    # A number is a descriptor that is already open.
                    if name == "open" and not arguments[0].isdigit():
                        path, _, flags = arguments
                        self.assertEqual(int(flags) & os.O_ACCMODE, os.O_RDONLY, path)
                        self.assertFalse(int(flags) & (os.O_CREAT | os.O_TRUNC), path)
                        opened.add(path)

                own = {path for path in opened if not path.startswith("/dev/null/") and not os.path.realpath(path).startswith(library + os.sep)}
                code = {f"{runtime}/{name}.py" for name in ("ts_schema", "ts_read", "ts_parse")}
                code |= {str(script)} | ({f"{runtime}/toolkit_settings.py"} if script.name == "second_ai.py" else set())
                # The last two are the directory and the file, opened inside it.
                self.assertEqual(own, code | {str(self.home / OWNER_DIRECTORY), "config.md"})

        self.assertFalse((self.repo / "settings/__pycache__").exists())

    def test_symlinked_parents_of_the_runtimes_are_refused_without_changes(self) -> None:
        scripts = (("install.sh", "--target", "claude"), ("install.sh", "--target", "all", "--dry-run"), ("uninstall.sh", "--target", "codex"))

        for parent, command in zip((".local", ".local/share", ".local/share/ifdev-agent-team"), scripts):
            with self.subTest(parent=parent, command=command):
                shutil.rmtree(self.home)
                self.make_home()
                link = self.home / parent
                link.parent.mkdir(parents=True, exist_ok=True)
                os.symlink(self.outside, link)
                before = snapshot(self.home)

                result = self.run_script(*command)

                self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
                self.assertIn(f"refusing symlinked parent directory: {link}", result.stderr)
                self.assertEqual(snapshot(self.home), before)
                self.assertEqual(list(self.outside.iterdir()), [])

    def test_no_item_table_names_the_owners_directory(self) -> None:
        tables = re.findall(r"^(?:MANAGED|MOVED|RETIRED)_ITEMS=\((.*?)^\)", (self.repo / "scripts/lib/common.sh").read_text(),
                            re.MULTILINE | re.DOTALL)
        self.assertEqual(len(tables), 3)
        destinations = re.findall(r'^ *"[^"|]+\|([^"|]+)', "".join(tables), re.MULTILINE)
        self.assertIn(SETTINGS_RUNTIME, destinations)
        self.assertIn(SECOND_AI_RUNTIME, destinations)
        self.assertEqual([item for item in destinations if item.startswith(".config")], [])
        self.assertIn('"settings|.local/share/ifdev-agent-team/settings|claude,codex"', tables[0])


class ValidatorTests(ValidatorTestCase):
    def test_a_missing_settings_file_or_example_is_reported(self) -> None:
        required = ("settings/toolkit_settings.py", "settings/ts_schema.py", "settings/ts_read.py", "settings/ts_parse.py",
                    "second-ai/second_ai.py", "scripts/lib/seed_settings.py", "config.example.md")

        for rel in required:
            (self.root / rel).unlink()

        status, output = self.validate()

        self.assertEqual(status, 1, output)

        for rel in required:
            self.assertRegex(output, rf"ERROR {re.escape(rel)}: .*missing")


if __name__ == "__main__":
    unittest.main()
