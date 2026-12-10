"""QA acceptance tests for issue #121: the local directory of the process metrics comes from PROCESS_METRICS_DIR,
otherwise from the toolkit settings reader (`get metrics.dir`).

Each test is named after the acceptance criterion it proves. The installer runs on a copy of the toolkit with a
temporary HOME passed only to its subprocess (see test_install.py). The settings file of the developer is never
read: a reader started from the installed skill gets a non-empty variable or a HOME that it refuses before reading,
and the documented extraction command runs with a stand-in for the reader and the extractor.
"""

from __future__ import annotations

import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from test_install import REPO_ROOT, InstallerTestCase

SKILL_LINKS = {"claude": ".claude/skills/process-metrics", "codex": ".agents/skills/process-metrics"}
# The command as the installed skill writes it, with its placeholder.
SKILL_COMMAND = re.compile(r"run `(python3 -I -S -B <skill directory>/\.\./\.\./\.\./settings/toolkit_settings\.py get metrics\.dir)`")
INSTALLED_READER = ".local/share/ifdev-agent-team/settings/toolkit_settings.py"
SYNTHETIC_DIR = "/srv/synthetic metrics"


class InstalledSkillReachesTheReaderAcceptanceTest(InstallerTestCase):
    """AC1 and AC2 through the real installation of both targets."""

    def setUp(self) -> None:
        super().setUp()

        # One installation of each target for the whole class: it has a single test.
        for target in SKILL_LINKS:
            self.install("--target", target)

    def skill_command(self, link: str) -> str:
        skill = (self.home / link / "SKILL.md").read_text(encoding="utf-8")
        match = SKILL_COMMAND.search(skill)
        self.assertIsNotNone(match, link)

        return match.group(1).replace("<skill directory>", shlex.quote(str(self.home / link)))

    def run_command(self, command: str, env: dict[str, str]) -> subprocess.CompletedProcess:
        return subprocess.run(["bash", "-c", command], env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), **env},
                              cwd=self.tmp, capture_output=True, text=True, timeout=30, check=False)

    def test_ac1_ac2_the_skill_command_of_each_target_runs_the_checkout_reader_the_installer_links(self) -> None:
        reader = (self.repo_real / "settings/toolkit_settings.py").resolve()
        self.assertEqual((self.home / INSTALLED_READER).resolve(), reader)

        for target, link in SKILL_LINKS.items():
            with self.subTest(target=target):
                command = self.skill_command(link)
                self.assertEqual(Path(shlex.split(command)[4]).resolve(), reader)
                # Without HOME the reader takes the home directory from the user database; the variable decides,
                # so it reads no file.
                result = self.run_command(command, {"PROCESS_METRICS_DIR": SYNTHETIC_DIR})
                self.assertEqual((result.returncode, result.stdout, result.stderr), (0, f"{SYNTHETIC_DIR}\n", ""))
                # AC2: a HOME that a project environment changed is refused before any file is read (exit 1).
                result = self.run_command(command, {"HOME": str(self.home), "PROCESS_METRICS_DIR": ""})
                self.assertEqual((result.returncode, result.stdout), (1, ""))
                self.assertNotIn(str(self.home), result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                # AC2: without -I -S -B the installed reader refuses with a usage error (exit 2).
                bare = command.replace("python3 -I -S -B ", f"{shlex.quote(sys.executable)} ")
                result = self.run_command(bare, {"PROCESS_METRICS_DIR": SYNTHETIC_DIR})
                self.assertEqual((result.returncode, result.stdout), (2, ""))
                self.assertEqual(result.stderr, "error: run this command as python3 -I -S -B\n")

STAND_IN = """#!/bin/bash
# Stands in for python3: records the call of the settings reader and of the extractor; anything else is refused.
for argument in "$@"; do
  case "$argument" in
    */settings/toolkit_settings.py)
      printf 'reader %s\\n' "$*" >> "$HOME/calls"
      if [ -n "$READER_OUTPUT" ]; then printf '%s\\n' "$READER_OUTPUT"; fi
      exit "$READER_STATUS" ;;
    */process-metrics/pm_extract.py)
      printf 'extract\\n' >> "$HOME/calls"
      printf '%s\\n' "$@" > "$HOME/extract-arguments"
      exit 0 ;;
  esac
done
exit 99
"""
GH = """#!/bin/bash
printf 'gh\\n' >> "$HOME/calls"
"""


class DocumentedCommandLocalDirectoryAcceptanceTest(unittest.TestCase):
    """AC1, AC2 and AC4: the documented extraction command takes the same directory as the skill."""

    def setUp(self) -> None:
        doc = (REPO_ROOT / "docs/process-metrics.md").read_text(encoding="utf-8")
        self.command = next(text for text in re.findall(r"```bash\n(.*?)```", doc, re.DOTALL) if "gh api graphql" in text)
        self.home = Path(tempfile.mkdtemp(prefix="metrics-dir-doc-"))
        self.addCleanup(shutil.rmtree, self.home)
        (self.home / "bin").mkdir()
        (self.home / "tmp").mkdir()

        for name, text in (("python3", STAND_IN), ("gh", GH)):
            path = self.home / "bin" / name
            path.write_text(text, encoding="utf-8")
            path.chmod(0o700)

    def run_documented(self, variable: str | None, reader_status: int, reader_output: str = "") -> subprocess.CompletedProcess:
        """<variable> None leaves PROCESS_METRICS_DIR unset."""
        env = {"PATH": f"{self.home / 'bin'}{os.pathsep}{os.environ.get('PATH', '/usr/bin:/bin')}", "HOME": str(self.home),
               "TMPDIR": str(self.home / "tmp"), "READER_STATUS": str(reader_status), "READER_OUTPUT": reader_output}

        if variable is not None:
            env["PROCESS_METRICS_DIR"] = variable

        command = self.command.replace("/path/to/ifdev-agent-team", str(REPO_ROOT))
        result = subprocess.run(["bash", "-c", command], cwd=self.home, env=env, capture_output=True, text=True, timeout=60,
                                check=False)
        self.assertEqual(list((self.home / "tmp").iterdir()), [])

        return result

    def calls(self) -> list[str]:
        path = self.home / "calls"

        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def local_dir_argument(self) -> str:
        arguments = (self.home / "extract-arguments").read_text(encoding="utf-8").splitlines()

        return arguments[arguments.index("--local-dir") + 1]

    def test_ac1_without_the_variable_the_extractor_gets_the_directory_the_reader_prints(self) -> None:
        for variable in (None, ""):
            with self.subTest(variable=variable):
                (self.home / "calls").unlink(missing_ok=True)
                result = self.run_documented(variable, 0, SYNTHETIC_DIR)
                self.assertEqual(result.returncode, 0, result.stderr)
                reader = f"reader -I -S -B {REPO_ROOT}/settings/toolkit_settings.py get metrics.dir"
                self.assertEqual(self.calls(), [reader, "gh", "gh", "extract"])
                # One argument, spaces included.
                self.assertEqual(self.local_dir_argument(), SYNTHETIC_DIR)

    def test_ac1_a_non_empty_variable_decides_and_the_reader_is_not_run(self) -> None:
        result = self.run_documented("/var/synthetic-metrics", 1)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.calls(), ["gh", "gh", "extract"])
        self.assertEqual(self.local_dir_argument(), "/var/synthetic-metrics")

    def test_ac2_each_reader_failure_stops_before_any_export_or_extraction(self) -> None:
        for status, meaning in ((3, "set nowhere"), (1, "not usable"), (2, "usage error")):
            with self.subTest(status=status, meaning=meaning):
                (self.home / "calls").unlink(missing_ok=True)
                result = self.run_documented("", status)
                self.assertEqual((result.returncode, result.stdout), (1, ""), result.stderr)
                self.assertEqual(self.calls(), [f"reader -I -S -B {REPO_ROOT}/settings/toolkit_settings.py get metrics.dir"])
                self.assertFalse((self.home / "extract-arguments").exists())


if __name__ == "__main__":
    unittest.main()
