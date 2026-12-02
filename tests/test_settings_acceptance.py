"""Acceptance tests of issue #119 written by QA from the acceptance criteria and decision record 0009 (decision 7 as
amended by the owner). They complement tests/test_toolkit_settings.py and tests/test_settings_install.py with the
combinations those do not cover. Every home is temporary; the user's real settings file is never read or written."""

from __future__ import annotations

import os
import shutil
import stat
from unittest import mock

from test_install import InstallerTestCase, snapshot
from test_settings_install import EXAMPLE as SEEDED_EXAMPLE
from test_settings_install import OTHER_CONTENT, SETTINGS_RUNTIME, SeedTestCase, load_seeder
from test_toolkit_settings import (
    EXAMPLE,
    GET_DEFAULTS,
    GET_EXAMPLE,
    GET_VARIABLES,
    NOT_USED,
    SHOWN,
    VALUE,
    VARIABLES,
    CommandTestCase,
)

SHOWN_FILE = "~/.config/ifdev-agent-team/config.md"
# A non-empty value of each variable that get must refuse, holding a value no message may repeat.
INVALID_VARIABLES = {name: (f"relative-{VALUE}" if GET_DEFAULTS[name] is None else VALUE) for name in GET_DEFAULTS}


class GetExitTableAcceptanceTests(CommandTestCase):
    """Criterion 5: every get name, for every variable state crossed with every file state, follows the exit table."""

    def make_file(self, state: str) -> None:
        if state == "absent":
            return

        if state == "symbolic link":
            self.write()
            target = self.tmp / "elsewhere.md"
            self.settings.rename(target)
            os.symlink(target, self.settings)

            return

        self.write({"valid": EXAMPLE, "invalid": EXAMPLE + f"- [ ] {VALUE}\n", "writable by others": EXAMPLE}[state],
                   mode=0o666 if state == "writable by others" else 0o600)

    def expected(self, name: str, variable: str, file_state: str) -> tuple[int, str] | None:
        """The (status, stdout) of the table, or None for an error with nothing on stdout (status 1)."""
        if variable == "valid":
            value = GET_VARIABLES[name]
            return 0, {"1": "on", "0": "off"}.get(value, value) + "\n"

        if variable == "invalid" or file_state not in ("absent", "valid"):
            return None

        value = GET_EXAMPLE[name] if file_state == "valid" else GET_DEFAULTS[name]

        return (0, f"{value}\n") if value is not None else (3, "")

    def test_criterion_5_every_name_follows_the_exit_table_in_every_case(self) -> None:
        variables = {"unset": None, "empty": "", "valid": GET_VARIABLES, "invalid": INVALID_VARIABLES}

        for file_state in ("absent", "valid", "invalid", "writable by others", "symbolic link"):
            shutil.rmtree(self.home / ".config", ignore_errors=True)
            self.make_file(file_state)

            for name in GET_DEFAULTS:
                for variable, values in variables.items():
                    environment = {} if values is None else {VARIABLES[name]: values if values == "" else values[name]}

                    with self.subTest(file=file_state, name=name, variable=variable):
                        status, output, errors = self.main("get", name, **environment)
                        expected = self.expected(name, variable, file_state)

                        self.assertNotIn(VALUE, output + errors)

                        if expected is None:
                            self.assertEqual((status, output), (1, ""))
                            self.assertTrue(errors.startswith((NOT_USED, f"error: {VARIABLES[name]} ")), errors)
                        else:
                            self.assertEqual((status, output, errors), (*expected, ""))


class SeededFileReaderAcceptanceTests(CommandTestCase):
    """Criteria 7 and 8 end to end: the file the seeder creates is valid for the reader and gives the defaults."""

    def test_criteria_7_and_8_the_seeded_file_is_valid_and_gives_the_defaults(self) -> None:
        self.home.chmod(0o755)
        seeder = load_seeder()

        self.assertEqual(seeder.seed(str(self.home), SEEDED_EXAMPLE, False), "created")
        self.assertEqual(stat.S_IMODE(self.settings.stat().st_mode), 0o600)
        status, output, errors = self.main("check")
        self.assertEqual((status, errors), (0, ""), output)
        self.assertTrue(output.startswith(f"{SHOWN}: valid\n"), output)

        for name, default in GET_DEFAULTS.items():
            self.assertEqual(self.main("get", name), (0, f"{default}\n", "") if default else (3, "", ""), name)


class SeedOrderAcceptanceTests(SeedTestCase):
    """Criteria 8 and 9 with decision 7 as amended: an existing file is present whatever the home directory or
    ~/.config; otherwise an unsafe home directory or ~/.config skips; an unsafe settings directory always refuses."""

    def test_criterion_9_a_safe_settings_directory_without_the_file_below_a_writable_home_skips(self) -> None:
        self.make_directory()
        self.home.chmod(0o775)

        self.assert_skipped("the home directory can be written by its group or by others")
        self.assertFalse(os.path.lexists(self.settings))

    def test_criterion_9_a_safe_settings_directory_without_the_file_below_a_linked_config_skips(self) -> None:
        real_config = self.tmp / "dotfiles config"
        (real_config / "ifdev-agent-team").mkdir(parents=True, mode=0o700)
        real_config.chmod(0o700)
        os.symlink(real_config, self.home / ".config")

        self.assert_skipped("~/.config is a symbolic link")
        self.assertEqual(list((real_config / "ifdev-agent-team").iterdir()), [])

    def test_criterion_8_directories_created_meanwhile_by_another_process_are_used_once_checked(self) -> None:
        """Between the failed opening and its own mkdir, another process creates each directory, mode 0700: the
        seeder opens and checks it like any other and creates the file."""
        real_mkdir = os.mkdir

        def created_meanwhile(name: str, mode: int = 0o777, *, dir_fd: int | None = None) -> None:
            real_mkdir(name, 0o700, dir_fd=dir_fd)
            real_mkdir(name, mode, dir_fd=dir_fd)

        with mock.patch.object(self.seeder.os, "mkdir", side_effect=created_meanwhile):
            self.assertEqual(self.seed(), "created")

        self.assertEqual(self.settings.read_bytes(), SEEDED_EXAMPLE)
        self.assertEqual(stat.S_IMODE(self.settings.stat().st_mode), 0o600)

    def test_criterion_9_a_directory_created_meanwhile_that_others_can_write_is_refused(self) -> None:
        real_mkdir = os.mkdir

        def created_meanwhile(name: str, mode: int = 0o777, *, dir_fd: int | None = None) -> None:
            real_mkdir(name, 0o700, dir_fd=dir_fd)

            if name == "ifdev-agent-team":
                os.chmod(name, 0o777, dir_fd=dir_fd)

            real_mkdir(name, mode, dir_fd=dir_fd)

        with mock.patch.object(self.seeder.os, "mkdir", side_effect=created_meanwhile), self.assertRaises(self.seeder.Refused) as refused:
            self.seed()

        self.assertEqual(str(refused.exception), "~/.config/ifdev-agent-team can be written by its group or by others")
        self.assertFalse(os.path.lexists(self.settings))

    def test_criterion_9_a_dangling_config_link_skips_and_writes_nothing(self) -> None:
        os.symlink(self.outside / "missing", self.home / ".config")

        self.assert_skipped("~/.config is a symbolic link")
        self.assertEqual(list(self.outside.iterdir()), [])

    def test_criterion_9_an_unsafe_settings_directory_refuses_even_below_an_unsafe_home(self) -> None:
        self.make_directory(0o777)
        self.home.chmod(0o777)

        self.assert_refused("~/.config/ifdev-agent-team can be written by its group or by others")

    def test_criterion_9_an_unsafe_settings_directory_refuses_even_with_an_existing_file(self) -> None:
        """Decision 7: the existing settings directory is checked on its descriptor first, with the strict rule."""
        self.make_directory(0o770)
        self.settings.write_bytes(OTHER_CONTENT)

        self.assert_refused("~/.config/ifdev-agent-team can be written by its group or by others")
        self.assertEqual(self.settings.read_bytes(), OTHER_CONTENT)


class InstallerPresentAcceptanceTests(InstallerTestCase):
    """Criteria 8 and 9 with the real installer: an existing file is present and untouched even when the home
    directory or ~/.config would make the installer skip the creation, and the rest is installed."""

    def assert_present_and_installed(self, before: dict) -> None:
        dry_run = self.run_script("install.sh", "--target", "all", "--dry-run")
        result = self.run_script("install.sh", "--target", "all")

        for run in (dry_run, result):
            self.assert_ok(run)
            self.assertIn(f"present: {SHOWN_FILE} (left untouched)", run.stdout)
            self.assertNotIn("not created:", run.stderr)
            self.assertNotIn("skipped:", run.stderr)

        self.assertEqual(os.readlink(self.home / SETTINGS_RUNTIME), str(self.repo_real / "settings"))
        self.assertEqual(snapshot(self.home / ".config"), before)

    def test_criterion_8_an_existing_file_below_a_group_writable_home_is_present(self) -> None:
        settings = self.home / SHOWN_FILE[2:]
        settings.parent.mkdir(parents=True, mode=0o700)
        settings.parent.parent.chmod(0o700)
        settings.write_bytes(OTHER_CONTENT)
        self.home.chmod(0o775)
        before = snapshot(self.home / ".config")

        self.assert_present_and_installed(before)
        self.assertEqual(settings.read_bytes(), OTHER_CONTENT)

    def test_criterion_8_an_existing_file_below_a_linked_config_is_present(self) -> None:
        real_config = self.tmp / "dotfiles config"
        (real_config / "ifdev-agent-team").mkdir(parents=True, mode=0o700)
        real_config.chmod(0o700)
        (real_config / "ifdev-agent-team/config.md").write_bytes(OTHER_CONTENT)
        os.symlink(real_config, self.home / ".config")
        before = snapshot(self.home / ".config")
        real_before = snapshot(real_config)

        self.assert_present_and_installed(before)
        self.assertEqual(snapshot(real_config), real_before)
        self.assertEqual(list(self.outside.iterdir()), [])
