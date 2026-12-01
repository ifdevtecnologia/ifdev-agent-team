"""Acceptance tests of the personal AI settings (issue #108), written from its criteria. They run the documented
command through the link that the real installer made, with a temporary HOME passed only to subprocesses, synthetic
files and fake executables, and compare with docs/second-ai.md instead of with the code. No AI is ever started.

The upgrade test clones this repository, installs an older commit and moves the clone to the committed HEAD, as
`git pull` would; it skips when that commit is not available (shallow clones).
"""

from __future__ import annotations

import ast
import functools
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
DOCUMENTATION = (REPO_ROOT / "docs/second-ai.md").read_text(encoding="utf-8")
EXAMPLE = re.search(r"```markdown\n(.*?)```", DOCUMENTATION, re.DOTALL)[1]
COMMAND = re.search(r"```bash\n(python3 .* check)\n```", DOCUMENTATION)[1]
FILE_TABLE, LINE_TABLE = DOCUMENTATION.split("| Problem of the file |")[1].split("| Problem of a line |")
OWNER_DIRECTORY = ".config/ifdev-agent-team"
SETTINGS = f"{OWNER_DIRECTORY}/ai.md"
RUNTIME = ".local/share/ifdev-agent-team/second-ai"
NOTICE = "notice: HOME is not this user's home directory, so this may not be the personal file\n"
INVALID = f"~/{SETTINGS}: invalid, so nothing in it is used"
PHASES = ("Analysis", "Architecture", "Design", "Implementation", "Review", "Testing")
EFFORTS = {"Claude": ("low", "medium", "high", "xhigh", "max"), "Codex": ("minimal", "low", "medium", "high", "xhigh")}
HEAD = "# AI settings v1\n## AIs\n- [x] Claude\n- [x] Codex\n- [ ] Cursor\n"
# Stands for a value that no message may repeat.
VALUE = "synthetic-5e1d"
# The last commit before the runtime and the settings file existed.
PRE_RUNTIME_COMMIT = "e8570b6"
# Runs the command like the documented one, and prints on stderr everything it opened, started or connected to.
AUDITED = """\
import runpy, sys
events = []
PREFIXES = ("open", "os.", "subprocess.", "socket.", "pty.", "shutil.", "ctypes.", "urllib.", "_winapi.", "fcntl.")
sys.addaudithook(lambda name, args: events.append((name, tuple(map(str, args)))) if name.startswith(PREFIXES) else None)
sys.argv = sys.argv[1:]
try:
    runpy.run_path(sys.argv[0], run_name="__main__")
finally:
    print(repr(events), file=sys.stderr)
"""


def documented(table: str) -> set[str]:
    """The messages of a table of problems."""
    return set(re.findall(r"(?m)^\| (.+?) \|", table)) - {"---"}


def copy_toolkit(destination: Path) -> None:
    ignore = shutil.ignore_patterns("__pycache__")

    for name in ("scripts", "core", "dist", "targets", "claude", "codex", "second-ai"):
        shutil.copytree(REPO_ROOT / name, destination / name, symlinks=True, ignore=ignore)


def run_script(repo: Path, home: Path, name: str, *arguments: str) -> None:
    result = subprocess.run(
        ["bash", str(repo / "scripts" / name), *arguments], env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(home)},
        cwd=home, capture_output=True, text=True, timeout=120, check=False,
    )

    if result.returncode:
        raise AssertionError(f"{name} failed: {result.stdout}{result.stderr}")


def run_documented(home: Path, cwd: Path, path: str = "", **environment: str) -> subprocess.CompletedProcess:
    """The command exactly as documented, typed in a shell. <path> goes before the directory of python3."""
    search = f"{path}:{Path(sys.executable).parent}:/usr/bin:/bin".lstrip(":")

    return subprocess.run(
        ["/bin/sh", "-c", COMMAND], env={"PATH": search, "HOME": str(home), "LC_ALL": "C.UTF-8", **environment},
        cwd=cwd, stdin=subprocess.DEVNULL, capture_output=True, encoding="utf-8", timeout=30, check=False,
    )


@functools.lru_cache(maxsize=None)
def shared_install() -> tuple[Path, Path, Path]:
    """The temporary directory, the checkout and the home of the module's only install."""
    tmp = Path(tempfile.mkdtemp(prefix="second-ai-acc-")).resolve()
    unittest.addModuleCleanup(shutil.rmtree, tmp)
    unittest.addModuleCleanup(shared_install.cache_clear)
    repo, home = tmp / "repo with spaces", tmp / "home dir"
    copy_toolkit(repo)
    home.mkdir()
    run_script(repo, home, "install.sh", "--target", "codex")

    return tmp, repo, home


class AcceptanceTestCase(unittest.TestCase):
    """One install for the whole module; each test starts without the settings file and with an empty project."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.tmp, cls.repo, cls.home = shared_install()
        cls.settings = cls.home / SETTINGS

    def setUp(self) -> None:
        shutil.rmtree(self.home / ".config", ignore_errors=True)
        self.project = Path(tempfile.mkdtemp(dir=self.tmp))

    def write(self, content: str | bytes) -> None:
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.parent.chmod(0o700)
        self.settings.write_bytes(content.encode() if isinstance(content, str) else content)
        self.settings.chmod(0o600)

    def check(self, status: int, cwd: Path | None = None, path: str = "", **environment: str) -> str:
        """The output after the notice, which every run here has."""
        result = run_documented(self.home, cwd or self.project, path, **environment)
        self.assertEqual((result.returncode, result.stderr), (status, ""), result.stdout)
        self.assertTrue(result.stdout.startswith(NOTICE), result.stdout)

        return result.stdout[len(NOTICE):]

    def problems(self, content: str | bytes) -> list[str]:
        """The problems of a refused file: nothing else of it may be printed."""
        self.write(content)
        first, *lines = self.check(1).splitlines()
        self.assertEqual(first, INVALID)

        return lines

    def assert_values_not_repeated(self, lines: list[str]) -> None:
        for line in lines:
            self.assertRegex(line, r"^(file|line [0-9]+): ")
            self.assertIn(line.split(": ", 1)[1], documented(FILE_TABLE) | documented(LINE_TABLE))


class CheckAcceptanceTests(AcceptanceTestCase):
    """Criteria 1 and 2."""

    def fake_ais(self) -> tuple[str, Path]:
        """A directory of PATH whose AIs leave a mark when they start."""
        directory, mark = self.project / "bin", self.project / "started"
        directory.mkdir()

        for name in ("claude", "codex", "cursor", "cursor-agent", "antigravity"):
            (directory / name).write_text(f"#!/bin/sh\ntouch '{mark}'\n")
            (directory / name).chmod(0o755)

        return str(directory), mark

    def test_c1_a_valid_file_shows_every_setting_in_effect_and_starts_no_ai(self) -> None:
        self.write(EXAMPLE)
        path, mark = self.fake_ais()

        output = self.check(0, path=path)

        self.assertTrue(output.startswith(f"~/{SETTINGS}: valid\n"), output)

        for line in ("- Claude: on (executable found)", "- Codex: on (executable found)", "- Cursor: off", "- Antigravity: off", "- Timeout: 20 minutes",
                     "- Testing may write new tests: no", "- allowed: `/srv/code/app` origin `github.com/acme/app`",
                     "- allowed: `/srv/code/no-remote` origin `none`", "- forbidden: `/srv/code/client-app`"):
            self.assertIn(f"\n{line}\n", output)

        self.assertFalse(mark.exists())

    def test_c1_without_the_file_the_check_says_so_and_succeeds(self) -> None:
        for create in (False, True):
            if create:
                self.settings.parent.mkdir(parents=True)
                self.settings.parent.chmod(0o700)

            output = self.check(0)
            self.assertIn(f"~/{SETTINGS}: no file", output)
            self.assertIn("the principal AI", output)
            self.assertFalse(self.settings.exists())

    def test_c1_c7_the_check_starts_nothing_writes_nothing_and_reads_only_its_code_and_the_file(self) -> None:
        library = os.path.dirname(os.path.realpath(os.__file__))
        runtime = os.path.realpath(self.home / RUNTIME)

        for content, status in ((EXAMPLE, 0), ("# AI settings v1\n", 1)):
            self.write(content)
            result = subprocess.run(
                [sys.executable, "-I", "-S", "-B", "-c", AUDITED, str(self.home / RUNTIME / "second_ai.py"), "check"],
                env={"HOME": str(self.home), "PATH": self.fake_ais()[0] if status == 0 else "", "LC_ALL": "C.UTF-8"},
                cwd=self.project, capture_output=True, encoding="utf-8", timeout=30, check=False,
            )
            self.assertEqual(result.returncode, status, result.stderr)
            events = ast.literal_eval(result.stderr)
            opened = []

            for name, arguments in events:
                # os.listdir and os.scandir: how the interpreter looks for modules.
                self.assertIn(name, ("open", "os.listdir", "os.scandir"), arguments)

                # A number is a descriptor that is already open.
                if name == "open" and not arguments[0].isdigit():
                    path, _, flags = arguments
                    self.assertEqual(int(flags) & os.O_ACCMODE, os.O_RDONLY, path)
                    self.assertFalse(int(flags) & (os.O_CREAT | os.O_TRUNC), path)
                    opened.append(path)

            # Besides the standard library and the caches that cannot exist below /dev/null.
            own = {path for path in opened if not path.startswith("/dev/null/") and not os.path.realpath(path).startswith(library + os.sep)}
            # The last two are the directory and the file, opened inside it.
            self.assertEqual(own, {
                f"{runtime}/sa_config.py", f"{runtime}/sa_registry.py", str(self.home / RUNTIME / "second_ai.py"),
                str(self.home / OWNER_DIRECTORY), "ai.md",
            })

    def test_c2_every_phase_takes_an_ai_a_model_and_an_effort_and_an_omitted_one_is_the_principals(self) -> None:
        shapes = (("", ""), (", model `vendor/m-1.0:x`", ", model vendor/m-1.0:x"), (", effort `high`", ", effort high"),
                  (", model `m`, effort `low`", ", model m, effort low"))

        for name in EFFORTS:
            for written, shown in shapes:
                with self.subTest(name=name, written=written):
                    self.write(f"{HEAD}## Phases\n- Review: {name}{written}\n")
                    phases = re.search(r"Phases [^\n]*:\n(.*?)\n\n", self.check(0), re.DOTALL)[1].splitlines()
                    self.assertEqual([line for line in phases if not line.startswith("- Review: ")],
                                     [f"- {phase}: the principal AI" for phase in PHASES if phase != "Review"])
                    review = phases[PHASES.index("Review")]
                    self.assertTrue(review.startswith(f"- Review: {name}{shown} ("), review)
                    self.assertTrue(review.endswith("not supported yet)"), review)

                    if not written:
                        self.assertIn("runs only when this AI conducts", review)

    def test_c2_c3_each_ai_accepts_exactly_its_documented_efforts(self) -> None:
        for name, efforts in EFFORTS.items():
            self.assertRegex(DOCUMENTATION, rf"(?m)^\| {name} \|.*\| {', '.join(f'`{effort}`' for effort in efforts)} \|$")

            for phase, effort in zip(PHASES, efforts):
                self.write(f"{HEAD}## Phases\n- {phase}: {name}, effort `{effort}`\n")
                self.assertIn(f"- {phase}: {name}, effort {effort} (not supported yet)\n", self.check(0))

            others = sorted({*EFFORTS["Claude"], *EFFORTS["Codex"], "High", ""} - {*efforts})
            lines = [f"- {phase}: {name}, effort `{effort}`" for phase, effort in zip(PHASES, others)]
            self.assertEqual(self.problems(HEAD + "## Phases\n" + "\n".join(lines)),
                             [f"line {number}: this AI does not accept this effort" for number in range(7, 7 + len(lines))])

    def test_c2_the_second_validations_are_switched_separately_and_are_not_supported_yet(self) -> None:
        for review, testing, writes in ((" ", "x", "x"), ("x", " ", " "), (" ", " ", " "), ("x", "x", "x")):
            with self.subTest(review=review, testing=testing, writes=writes):
                self.write(f"{HEAD}## Second validation\n- [{review}] Review: Codex, effort `low`\n- [{testing}] Testing: Codex\n"
                           f"- [{writes}] Testing may write new tests\n## Limits\n- Timeout: 60 minutes\n")
                section = re.search(r"Second validation:\n(.*?)\n\n", self.check(0), re.DOTALL)[1].splitlines()
                self.assertEqual(section, [
                    "- Review: Codex, effort low (not supported yet)" if review == "x" else "- Review: off",
                    "- Testing: Codex (not supported yet)" if testing == "x" else "- Testing: off",
                    f"- Testing may write new tests: {'yes (not supported yet)' if writes == 'x' else 'no'}",
                ])


class ProblemAcceptanceTests(AcceptanceTestCase):
    """Criteria 3 and 5. The table of the documentation is the list of the messages."""

    # (content after HEAD, line, message); HEAD has five lines.
    CASES = (
        ("## AIs\n", 6, "this section is repeated"),
        (f"## {VALUE}\n", 6, "unknown heading"),
        ("## Phases\n- Design:\tClaude\n", 7, "the line has a tab, a carriage return or another control or invisible character"),
        (f"- [x] {VALUE}\n", 6, "unknown AI"),
        (f"* {VALUE}\n", 6, 'write the AI as "- [x] Name" or "- [ ] Name"'),
        ("- [ ] Claude\n", 6, "this AI is repeated"),
        ("- [x] Antigravity\n", 6, "this AI has no adapter yet and cannot be ticked"),
        ("## Second validation\n- [x] Review: Claude\n", 7, "this AI cannot be used in this line"),
        (f"## Phases\n- Design: Claude, {VALUE}\n", 7,
         "after the AI, only a model and then an effort are accepted, once each, in the documented form"),
        (f"## Phases\n- Design: Claude, model `-{VALUE}`\n", 7, "invalid model"),
        (f"## Phases\n- Design: Claude, effort `{VALUE}`\n", 7, "this AI does not accept this effort"),
        ("## Phases\n- [x] Design\n", 7, 'write the phase as "- Phase: AI", without a checkbox'),
        (f"## Phases\n- {VALUE}: Claude\n", 7, "unknown phase"),
        ("## Phases\n- Design: Claude\n- Design: Codex\n", 8, "this phase is repeated"),
        (f"## Second validation\n- {VALUE}\n", 7, 'write the second validation as "- [x] Review: AI" or "- [x] Testing: AI"'),
        ("## Second validation\n- [ ] Design: Codex\n", 7, "only Review and Testing have a second validation"),
        ("## Second validation\n- [x] Review: Codex\n- [ ] Review: Codex\n", 8, "this second validation is repeated"),
        ("## Second validation\n- [ ] Testing: Codex\n- [x] Testing may write new tests\n", 8,
         "new tests are ticked without a ticked second validation of Testing"),
        (f"## Limits\n- {VALUE}: 5\n", 7, "unknown limit"),
        ("## Limits\n- Timeout: 61 minutes\n", 7, "the timeout must be from 1 to 60 whole minutes"),
        ("## Limits\n- Timeout: 1 minutes\n- Timeout: 1 minutes\n", 8, "this limit is repeated"),
        (f"## Projects\n- [x] `/srv/{VALUE}`\n", 7,
         'write the project as "- [x] `path` origin `origin`" (allowed) or "- [ ] `path`" (forbidden)'),
        (f"## Projects\n- [ ] `~/{VALUE}`\n", 7, "the project path must be absolute and normalized"),
        (f"## Projects\n- [x] `/srv/a` origin `https://{VALUE}/a/b`\n", 7, 'the origin must be "host/owner/repository" or "none"'),
        ("## Projects\n- [x] `/srv/a` origin `none`\n- [ ] `/srv/a`\n", 8, "this project is repeated"),
    )
    # (whole content, line, message).
    WHOLE_FILES = (
        (f"# {VALUE}\n## AIs\n", 1, 'the first line must be exactly "# AI settings v1"'),
        (f"# AI settings v2\n## {VALUE}\n", 1, "this version of the settings is not known; the rest of the file was not read"),
        ("# AI settings v1\n## Limits\n", 1, 'the section "## AIs" is missing'),
        ("# AI settings v1\n## AIs\n- [ ] Claude\n## Phases\n- Design: Claude\n", 5, 'this AI is not ticked in "## AIs"'),
        (f"# AI settings v1\n{VALUE}\n## AIs\n", 2, "this line is not inside a known section"),
    )

    def test_c3_every_documented_problem_is_reported_alone_with_its_line(self) -> None:
        cases = [*((HEAD + content, line, message) for content, line, message in self.CASES), *self.WHOLE_FILES]

        for content, line, message in cases:
            with self.subTest(message=message):
                self.assertEqual(self.problems(content), [f"line {line}: {message}"])

        self.assertEqual({message for _, _, message in cases}, documented(LINE_TABLE))

    def test_c3_the_problems_of_one_file_are_all_listed_in_order_without_any_value(self) -> None:
        content = f"""\
# AI settings v1
## AIs
- [x] Claude
- [x] Codex
## Phases
- {VALUE}: Claude, model `;{VALUE}`, effort `{VALUE}`
- Design: Claude
- Design: Claude
## Second validation
- [x] Review: Claude
## Limits
- Timeout: {VALUE} minutes
## Projects
- [x] `{VALUE}` origin `{VALUE}`
"""

        lines = self.problems(content)

        self.assert_values_not_repeated(lines)
        self.assertEqual([int(re.search(r"[0-9]+", line)[0]) for line in lines], [6, 6, 6, 8, 10, 12, 14, 14])

    def test_c3_a_repeated_altered_or_misspelled_line_of_the_example_is_refused_at_its_line(self) -> None:
        lines = EXAMPLE.splitlines()

        for index, line in enumerate(lines):
            if not line:
                continue

            changes = {"repeated": [line, line], "trailing": [f"{line} {VALUE}"], "indented": [f" {line}"],
                       "misspelled": [re.sub(r"[A-Z/]", "_", line, count=1)]}

            for change, replacement in changes.items():
                with self.subTest(line=line, change=change):
                    reported = self.problems("\n".join([*lines[:index], *replacement, *lines[index + 1:]]))
                    self.assert_values_not_repeated(reported)
                    self.assertIn(f"line {index + len(replacement)}: ", "\n".join(reported))

    def test_c5_there_is_no_field_for_a_secret_in_any_section(self) -> None:
        fields = (f"- Token: {VALUE}", f"api_key={VALUE}", f"- [x] Password: {VALUE}", f"- API key: `{VALUE}`", f"- [x] Codex, token `{VALUE}`",
                  f"- Design: Claude, api_key `{VALUE}`", f"- [x] Review: Codex, model `m`, token `{VALUE}`", f"- Timeout: 5 minutes, token {VALUE}",
                  f"- [x] `/srv/a` origin `{VALUE}:{VALUE}@github.com/a/b`", f"- [x] `/srv/a` origin `none` token `{VALUE}`", f"<!-- {VALUE} -->")

        for section in ("", "## Phases\n", "## Second validation\n", "## Limits\n", "## Projects\n", "## Secrets\n"):
            for field in fields:
                with self.subTest(section=section, field=field):
                    reported = self.problems(f"{HEAD}{section}{field}\n")
                    self.assert_values_not_repeated(reported)
                    self.assertIn(f"line {6 + bool(section)}: ", "\n".join(reported))

        self.assertNotRegex(EXAMPLE, r"(?i)token|key|password|secret")


class FileAcceptanceTests(AcceptanceTestCase):
    """Criterion 4. Every file here would be valid settings if it were read."""

    def assert_refused(self, message: str) -> None:
        self.assertIn(message, documented(FILE_TABLE))
        self.assertEqual(self.check(1), f"{INVALID}\nfile: {message}\n")

    def test_c4_links_are_refused(self) -> None:
        self.write(EXAMPLE)
        target = self.settings.rename(self.project / "ai.md")
        self.settings.symlink_to(target)
        self.assert_refused("the file is a symbolic link")
        self.settings.unlink()
        target.rename(self.settings)
        moved = self.settings.parent.rename(self.project / "moved")
        (self.home / OWNER_DIRECTORY).symlink_to(moved)
        self.assert_refused("the directory of the file is a symbolic link or not a directory")

    def test_c4_special_files_are_refused_without_waiting(self) -> None:
        def make_socket() -> None:
            # Bound by a short relative path, in a child so that this process does not change directory.
            code = "import socket; socket.socket(socket.AF_UNIX).bind('ai.md')"
            subprocess.run([sys.executable, "-c", code], cwd=self.settings.parent, timeout=30, check=True)

        for make in (lambda: os.mkfifo(self.settings, 0o600), make_socket, self.settings.mkdir):
            shutil.rmtree(self.settings.parent, ignore_errors=True)
            self.settings.parent.mkdir(parents=True)
            self.settings.parent.chmod(0o700)
            make()
            self.assert_refused("the file is not a regular file")

    def test_c4_what_others_can_write_is_refused_and_the_documented_command_repairs_it(self) -> None:
        self.write(EXAMPLE)
        writable = ((self.settings, (0o620, 0o602, 0o666), "the file can be written by its group or by others"),
                    (self.settings.parent, (0o720, 0o702, 0o1777), "the directory of the file can be written by its group or by others"))

        for path, modes, message in writable:
            repair = re.search(rf"(?m)^\| {message} \| `(.+?)` \|$", FILE_TABLE)[1]

            for mode in modes:
                with self.subTest(path=path.name, mode=oct(mode)):
                    path.chmod(mode)
                    self.assert_refused(message)
                    subprocess.run(["/bin/sh", "-c", repair], env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"}, timeout=30, check=True)
                    self.check(0)

    def test_c4_bytes_that_are_not_utf8_and_a_file_over_the_limit_are_refused(self) -> None:
        for content in (EXAMPLE.encode("utf-16"), EXAMPLE.encode() + b"\xff", "# AI settings v1\n## AIs\n- [x] \u00e7".encode("latin-1")):
            self.assertEqual(self.problems(content), ["file: the file is not UTF-8 text"])

        self.write(EXAMPLE + "\n" * (64 * 1024 - len(EXAMPLE)))
        self.check(0)
        self.assertEqual(self.problems(EXAMPLE + "\n" * (64 * 1024 + 1 - len(EXAMPLE))), ["file: the file is larger than 64 KiB"])

    def test_c4_the_documented_setup_of_the_file_is_accepted(self) -> None:
        """The two blocks of the documentation around the example, typed by a user whose files are group-writable."""
        blocks = [block for block in re.findall(r"```bash\n(.*?)```", DOCUMENTATION, re.DOTALL) if "chmod" in block]
        self.assertEqual(len(blocks), 2)
        script = f"umask 002\n{blocks[0]}cat > ~/{SETTINGS}\n{blocks[1]}"

        subprocess.run(["/bin/sh", "-ec", script], env={"HOME": str(self.home), "PATH": "/usr/bin:/bin"}, input=EXAMPLE, text=True, timeout=30,
                       check=True)

        self.assertIn(": valid\n", self.check(0))


class ProjectAcceptanceTests(AcceptanceTestCase):
    """Criterion 7."""

    PLANTED = HEAD + f"## Projects\n- [x] `/srv/{VALUE}` origin `none`\n"

    def plant(self, directory: Path) -> None:
        for rel in ("ai.md", SETTINGS, f"{RUNTIME}/ai.md", "AGENTS.md", "CLAUDE.md", "CLAUDE.local.md", ".claude/ai.md", ".codex/ai.md",
                    "second-ai/ai.md", ".github/ISSUE_TEMPLATE/ai.md", "xdg/ifdev-agent-team/ai.md"):
            path = directory / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(self.PLANTED)

        for rel in ("sa_config.py", "sa_registry.py", "second_ai.py", "os.py", "re.py", "pwd.py", "sitecustomize.py"):
            (directory / rel).write_text("raise SystemExit('planted code ran')\n")

    def test_c7_a_project_changes_nothing_not_even_the_checkout_of_the_toolkit(self) -> None:
        self.plant(self.project)
        hooks = self.project / ".git/hooks"
        hooks.mkdir(parents=True)
        (self.project / ".git/config").write_text(f"[core]\n\thooksPath = {hooks}\n[ifdev]\n\tai = {self.project}/ai.md\n")
        # A checkout of the toolkit is a project too: plant settings, never code, in the linked one.
        (self.repo / "second-ai/ai.md").write_text(self.PLANTED)
        (self.repo / "ai.md").write_text(self.PLANTED)
        self.addCleanup((self.repo / "second-ai/ai.md").unlink)
        self.addCleanup((self.repo / "ai.md").unlink)

        for content, status in ((EXAMPLE, 0), (None, 0), ("", 1)):
            if content is None:
                self.settings.unlink()
            else:
                self.write(content)

            expected = self.check(status, cwd=self.home)

            for cwd in (self.project, self.project / "second-ai", self.repo, self.repo / "second-ai"):
                with self.subTest(cwd=cwd, content=content):
                    self.assertEqual(self.check(status, cwd=cwd), expected)

    def test_c7_the_environment_of_a_project_changes_nothing(self) -> None:
        self.plant(self.project)
        self.write(EXAMPLE)
        expected = self.check(0)
        planted = str(self.project / "ai.md")
        directory = str(self.project)
        files = ("AI_SETTINGS", "IFDEV_AI", "IFDEV_AI_SETTINGS", "IFDEV_AGENT_TEAM_CONFIG", "SECOND_AI", "SECOND_AI_CONFIG", "AI_MD")
        directories = ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_CONFIG_DIRS", "CLAUDE_CONFIG_DIR", "CLAUDE_PROJECT_DIR", "CODEX_HOME", "GIT_DIR",
                       "PWD", "USERPROFILE", "PYTHONPATH", "PYTHONHOME", "PYTHONUSERBASE", "PYTHONPYCACHEPREFIX", "VIRTUAL_ENV", "TMPDIR")
        environment = {**dict.fromkeys(files, planted), **dict.fromkeys(directories, directory), "PYTHONSTARTUP": str(self.project / "os.py"),
                       "PYTHONINSPECT": "1", "PYTHONVERBOSE": "1", "PYTHONWARNINGS": "error", "USER": VALUE, "LOGNAME": VALUE,
                       "ANTHROPIC_MODEL": VALUE, "CLAUDE_CODE_EFFORT_LEVEL": "max", "OPENAI_MODEL": VALUE}

        self.assertEqual(self.check(0, **environment), expected)

        for name, value in environment.items():
            self.settings.unlink()
            absent = self.check(0, **{name: value})
            self.write(EXAMPLE)
            self.assertIn(": no file", absent, name)

    def test_c7_another_home_is_announced_first_in_every_result(self) -> None:
        """The only choice of the environment: check() requires the notice before the rest of the output."""
        other = self.project / "other home"
        shutil.copytree(self.home / ".local", other / ".local", symlinks=True)
        other_settings = other / SETTINGS
        self.write(EXAMPLE)

        for content, status, text in ((None, 0, ": no file"), (self.PLANTED, 0, VALUE), ("", 1, INVALID)):
            if content is not None:
                other_settings.parent.mkdir(parents=True, exist_ok=True)
                other_settings.parent.chmod(0o700)
                other_settings.write_text(content)
                other_settings.chmod(0o600)

            result = run_documented(other, self.project)
            self.assertEqual((result.returncode, result.stderr), (status, ""))
            self.assertTrue(result.stdout.startswith(NOTICE), result.stdout)
            self.assertIn(text, result.stdout)
            self.assertNotIn("/srv/code/app", result.stdout)


class OwnerFileAcceptanceTests(unittest.TestCase):
    """Criterion 6. The change time shows also a file that was changed back or had its mode set again."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="second-ai-acc-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.repo = self.tmp / "repo with spaces"
        self.home = self.tmp / "home dir"
        self.directory = self.home / OWNER_DIRECTORY
        self.directory.mkdir(parents=True)
        self.directory.chmod(0o700)

    def state(self) -> dict[str, tuple[int, ...]]:
        return {
            path.name: (status.st_ino, status.st_mode, status.st_size, status.st_mtime_ns, status.st_ctime_ns)
            for path in (self.directory, *sorted(self.directory.iterdir())) for status in [path.lstat()]
        }

    def test_c6_upgrading_a_machine_without_the_runtime_keeps_the_file_and_makes_the_check_work(self) -> None:
        if subprocess.run(["git", "-C", str(REPO_ROOT), "cat-file", "-e", f"{PRE_RUNTIME_COMMIT}^{{commit}}"], capture_output=True, check=False).returncode:
            self.skipTest(f"commit {PRE_RUNTIME_COMMIT} is not available in this clone")

        def git(*arguments: str) -> None:
            subprocess.run(["git", *arguments], cwd=self.tmp, capture_output=True, timeout=120, check=True)

        head = subprocess.run(["git", "-C", str(REPO_ROOT), "rev-parse", "HEAD"], capture_output=True, text=True, timeout=30, check=True).stdout.strip()
        git("clone", "--quiet", "--no-checkout", str(REPO_ROOT), str(self.repo))
        git("-C", str(self.repo), "checkout", "--quiet", "--detach", PRE_RUNTIME_COMMIT)
        settings = self.directory / "ai.md"
        settings.write_text(EXAMPLE, encoding="utf-8")
        settings.chmod(0o600)
        before = self.state()
        run_script(self.repo, self.home, "install.sh", "--target", "codex")
        self.assertFalse(os.path.lexists(self.home / RUNTIME))
        git("-C", str(self.repo), "checkout", "--quiet", "--detach", head)

        # As the Upgrade note says: no --target, so the recorded one.
        run_script(self.repo, self.home, "install.sh")

        result = run_documented(self.home, self.tmp)
        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertIn(": valid\n", result.stdout)
        run_script(self.repo, self.home, "uninstall.sh")
        self.assertFalse(os.path.lexists(self.home / RUNTIME))
        self.assertEqual((self.state(), settings.read_text(encoding="utf-8")), (before, EXAMPLE))

    def test_c6_whatever_is_in_the_directory_is_not_even_opened(self) -> None:
        """Reading a pipe would wait, and reading the file without permission would fail."""
        copy_toolkit(self.repo)
        os.mkfifo(self.directory / "ai.md", 0o666)
        (self.directory / "private").write_text(VALUE)
        (self.directory / "private").chmod(0)
        (self.directory / "link").symlink_to(self.tmp / "missing")
        self.directory.chmod(0o500)
        self.addCleanup(self.directory.chmod, 0o700)
        before = self.state()

        for script in ("install.sh", "uninstall.sh"):
            run_script(self.repo, self.home, script, "--target", "codex")
            self.assertEqual(self.state(), before, script)


if __name__ == "__main__":
    unittest.main()
