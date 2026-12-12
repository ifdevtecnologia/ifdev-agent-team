"""Tests of the second validation's command (second-ai/, decision records 0008 and 0009): its `check` is the check of
the toolkit settings, loaded from the settings/ directory of its own checkout. The settings themselves are tested in
tests/test_toolkit_settings.py; no AI is ever started."""

from __future__ import annotations

import contextlib
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from test_toolkit_settings import EXAMPLE, NOT_USED, OPTIONS, RETIRED, SETTINGS, VALUE, load_command

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME = REPO_ROOT / "second-ai"
sys.path.insert(0, str(RUNTIME))
REFUSED_HOME = f"{NOT_USED}\nfile: HOME is not this user's home directory\n"


class SecondAITestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="second-ai-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home = self.tmp / "home dir"
        self.home.mkdir()

    def run_cli(self, script: Path, *arguments: str, cwd: Path | None = None) -> subprocess.CompletedProcess:
        """The real command, with the temporary HOME, which it refuses after loading every module."""
        return subprocess.run(
            [sys.executable, *OPTIONS, str(script), *arguments], env={"HOME": str(self.home), "PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"},
            cwd=cwd or self.tmp, capture_output=True, encoding="utf-8", timeout=30, check=False,
        )


class DelegationTests(SecondAITestCase):
    def call(self, module: object, *arguments: str) -> tuple[int, str, str]:
        """main() of <module>, which may import the settings command only now: with the options it requires and with
        the finders and modules of the other tests put back afterwards. The installation check of plan, whose result
        depends on the umask of the checkout, is left out."""
        output, errors = io.StringIO(), io.StringIO()
        current = {flag: getattr(sys.flags, flag) for flag in dir(sys.flags) if isinstance(getattr(sys.flags, flag), int)}
        flags = SimpleNamespace(**{**current, "isolated": 1, "no_site": 1})

        with mock.patch.dict(os.environ, {"HOME": str(self.home), "PATH": "/usr/bin:/bin"}, clear=True), \
                mock.patch.object(sys, "flags", flags), mock.patch.object(sys, "meta_path", [*sys.meta_path]), \
                mock.patch.object(sys, "pycache_prefix", None), mock.patch.dict(sys.modules), contextlib.ExitStack() as stack, \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            if hasattr(module, "_check_installation"):
                stack.enter_context(mock.patch.object(module, "_check_installation", lambda directory: None))

            status = module.main(list(arguments), str(self.home))

        return status, output.getvalue(), errors.getvalue()

    def test_check_is_the_check_of_the_toolkit_settings(self) -> None:
        command = load_command("second_ai")
        settings = load_command()
        path = self.home / SETTINGS

        # #155 AC15: also with the section of the notifications, which earlier versions read.
        for content in (EXAMPLE, EXAMPLE + RETIRED, "invalid", None):
            if content is not None:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.parent.chmod(0o700)
                path.write_text(content)
                path.chmod(0o600)
            elif path.exists():
                path.unlink()

            with self.subTest(content=content and content[:7]):
                result = self.call(command, "check")
                self.assertEqual(result, self.call(settings, "check"))
                self.assertEqual(result[0], 1 if content == "invalid" else 0)

    def test_usage(self) -> None:
        command = load_command("second_ai")

        for arguments in ((), (VALUE,), ("check", VALUE), ("get", "metrics.dir"), ("plan",)):
            status, output, errors = self.call(command, *arguments)

            self.assertEqual((status, output), (2, ""), arguments)
            self.assertIn("Usage: second_ai.py check", errors)
            self.assertNotIn(VALUE, errors)

        for arguments in (("--help",), ("-h",), ("check", "--help")):
            status, output, errors = self.call(command, *arguments)

            self.assertEqual((status, errors), (0, ""))
            self.assertIn("Usage: second_ai.py check", output)

    def test_the_real_command_refuses_like_the_settings_check(self) -> None:
        for script in (RUNTIME / "second_ai.py", REPO_ROOT / "settings/toolkit_settings.py"):
            result = self.run_cli(script, "check")

            self.assertEqual((result.returncode, result.stdout, result.stderr), (1, REFUSED_HOME, ""), script.name)

    def test_the_options_are_required(self) -> None:
        for options in ((), ("-I", "-B"), ("-S", "-B")):
            result = subprocess.run([sys.executable, *options, str(RUNTIME / "second_ai.py"), "check"], env={"HOME": str(self.home)},
                                    capture_output=True, encoding="utf-8", timeout=30, check=False)

            self.assertEqual((result.returncode, result.stdout, result.stderr), (2, "", "error: run this command as python3 -I -S -B\n"))


class SameCheckoutTests(SecondAITestCase):
    """Decision record 0009, decision 4: the settings code is the one of the checkout the command belongs to."""

    def checkout(self) -> Path:
        checkout = self.tmp / "checkout"

        for name in ("second-ai", "settings"):
            shutil.copytree(REPO_ROOT / name, checkout / name, ignore=shutil.ignore_patterns("__pycache__"))

        return checkout

    def test_the_settings_are_loaded_from_the_realpath_of_the_command(self) -> None:
        checkout = self.checkout()
        # Installed as a link: next to the link, a planted settings directory must not be used.
        installed = self.tmp / "share"
        (installed / "settings").mkdir(parents=True)
        os.symlink(checkout / "second-ai", installed / "second-ai")
        planted = "raise SystemExit('planted code ran')\n"

        for name in ("toolkit_settings.py", "ts_schema.py", "ts_read.py", "ts_parse.py"):
            (installed / "settings" / name).write_text(planted)
            (checkout / "second-ai" / name).write_text(planted)
            (self.tmp / name).write_text(planted)

        result = self.run_cli(installed / "second-ai" / "second_ai.py", "check", cwd=self.tmp)

        self.assertEqual((result.returncode, result.stdout, result.stderr), (1, REFUSED_HOME, ""))

    def test_the_settings_of_the_checkout_are_the_ones_that_run(self) -> None:
        checkout = self.checkout()
        schema = checkout / "settings/ts_schema.py"
        schema.write_text(schema.read_text().replace("HOME is not this user's home directory", "synthetic message of this checkout"))

        result = self.run_cli(checkout / "second-ai" / "second_ai.py", "check")

        self.assertEqual((result.returncode, result.stdout), (1, f"{NOT_USED}\nfile: synthetic message of this checkout\n"))

    def test_the_settings_never_import_the_second_ai(self) -> None:
        for path in sorted((REPO_ROOT / "settings").glob("*.py")):
            self.assertNotIn("second_ai", path.read_text(encoding="utf-8"), path.name)

        command = load_command("second_ai")
        # The adapters are loaded by sa_adapters.load() from their own files, not by the source finder.
        engine = sorted(path.name for path in RUNTIME.glob("*.py") if not path.name.startswith("sa_adapter_"))
        self.assertEqual(engine, sorted(["second_ai.py", *(f"{name}.py" for name in command.ENGINE_MODULES)]))


if __name__ == "__main__":
    unittest.main()
