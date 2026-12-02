"""Tests of the personal AI settings and their check (second-ai/, issue #108). The command runs in a
subprocess with a temporary HOME, only synthetic files and fake executables; no AI is ever started."""

from __future__ import annotations

import ast
import contextlib
import importlib.machinery
import io
import os
import pwd
import py_compile
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import unittest
import venv
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME = REPO_ROOT / "second-ai"
sys.path.insert(0, str(RUNTIME))

import sa_config  # noqa: E402
from sa_config import Message, SettingsError  # noqa: E402
from sa_registry import KNOWN_AIS, RUN_PHASE, SECOND_REVIEW, KnownAI  # noqa: E402

SETTINGS = ".config/ifdev-agent-team/ai.md"
SHOWN = f"~/{SETTINGS}"
DOCUMENTATION = (REPO_ROOT / "docs/second-ai.md").read_text(encoding="utf-8")
EXAMPLE = re.search(r"```markdown\n(.*?)```", DOCUMENTATION, re.DOTALL)[1]
HEAD = "# AI settings v1\n## AIs\n- [x] Claude\n- [x] Codex\n"
NOTICE = "notice: HOME is not this user's home directory, so this may not be the personal file\n"
# Code points that show nothing and that str.isprintable() accepts.
INVISIBLE = [chr(code) for code in (0x34F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x180B, 0x180C, 0x180D, 0x180E, 0x180F, 0x2800, 0x3164,
                                    *range(0xFE00, 0xFE10), 0xFFA0, 0xE0100, 0xE0155, 0xE01EF)]
OPTIONS = ("-I", "-S", "-B")
# Stands for a value that no message may repeat.
VALUE = "synthetic-value-7f3a"


def found(text: str | bytes) -> list[tuple[int | None, Message]]:
    """The (line, message) of every problem of the file text."""
    try:
        sa_config.parse(text.encode() if isinstance(text, str) else text)
    except SettingsError as error:
        return [tuple(problem) for problem in error.problems]

    return []


class GrammarTests(unittest.TestCase):
    """Criteria 2, 3 and 5, on the file text."""

    def assert_found(self, text: str, *problems: tuple[int, Message]) -> None:
        self.assertEqual(found(text), list(problems), text)

    def assert_line(self, section: str, line: str, *messages: Message) -> None:
        """<line> alone below <section>, in an otherwise valid file, has exactly <messages>."""
        with self.subTest(line=line):
            self.assert_found(f"{HEAD}## {section}\n{line}\n", *((6, message) for message in messages))

    def test_every_field_of_the_example_is_read(self) -> None:
        settings = sa_config.parse(EXAMPLE.encode())

        self.assertEqual(settings.ais, {"Claude": True, "Codex": True, "Cursor": False, "Antigravity": False})
        self.assertEqual(settings.phases, {
            "Architecture": ("Claude", "claude-opus-5.5", "medium"),
            "Implementation": ("Claude", None, None),
        })
        self.assertEqual(settings.second, {
            "Review": (True, ("Codex", "gpt-6.2-astra", "medium")),
            "Testing": (True, ("Codex", None, None)),
        })
        self.assertFalse(settings.may_write_tests)
        self.assertEqual(settings.timeout_minutes, 20)
        self.assertEqual(settings.projects, [
            ("/srv/code/app", "github.com/acme/app"),
            ("/srv/code/no-remote", "none"),
            ("/srv/code/client-app", None),
        ])

    def test_only_the_ais_section_is_required_and_the_rest_has_defaults(self) -> None:
        settings = sa_config.parse(b"\n# AI settings v1\n\n## AIs\n")

        self.assertEqual(settings, ({}, {}, {}, False, None, []))

    def test_sections_come_in_any_order_and_blank_lines_anywhere(self) -> None:
        settings = sa_config.parse(
            b"# AI settings v1\n## Second validation\n- [x] Testing may write new tests\n   \n- [x] Testing: Codex\n\n"
            b"## Phases\n- Testing: Codex, effort `low`\n## AIs\n\n- [x] Codex"
        )

        self.assertEqual(settings.phases, {"Testing": ("Codex", None, "low")})
        self.assertTrue(settings.may_write_tests)

    def test_every_phase_accepts_an_ai_a_model_and_an_effort_in_separate_fields(self) -> None:
        for phase in sa_config.PHASES:
            for fields in ("", ", model `vendor/model:1.0_a-b`", ", effort `high`", ", model `m`, effort `high`"):
                self.assert_line("Phases", f"- {phase}: Codex{fields}")

    def test_every_ai_accepts_only_its_own_efforts(self) -> None:
        for name in ("Claude", "Codex"):
            for effort in {effort for ai in KNOWN_AIS.values() for effort in ai.efforts}:
                expected = [] if effort in KNOWN_AIS[name].efforts else [Message.EFFORT]
                self.assert_line("Phases", f"- Design: {name}, effort `{effort}`", *expected)

        for effort in ("", "Medium", "medium ", "--fast"):
            self.assert_line("Phases", f"- Design: Claude, effort `{effort}`", Message.EFFORT)

    def test_effort_is_never_taken_from_the_model(self) -> None:
        settings = sa_config.parse((HEAD + "## Phases\n- Design: Claude, model `some-model-medium`\n").encode())

        self.assertEqual(settings.phases["Design"], ("Claude", "some-model-medium", None))

    def test_unsafe_models_are_refused(self) -> None:
        for model in ("", "-m", "--model", "a b", "a;b", "$(a)", "a\\b", "\u00e1", ".a", "a" * 101, "a,b", "a'b", 'a"b'):
            for section, line in (("Phases", "- Review: Codex"), ("Second validation", "- [ ] Review: Codex")):
                self.assert_line(section, f"{line}, model `{model}`", Message.MODEL)

        self.assert_line("Phases", f"- Design: Claude, model `{'a' * 100}`")

    def test_first_line(self) -> None:
        self.assert_found("# AI settings v2\n## Anything\n", (1, Message.VERSION))

        for text in ("", "\n\n", "# AI settings v1 \n", "# Other\n"):
            self.assert_found(text, (1, Message.TITLE), (1, Message.MISSING_AIS))

        self.assert_found("\n# Other\n## AIs\n", (2, Message.TITLE))
        self.assert_found("## AIs\n- [x] Claude\n", (1, Message.TITLE))
        self.assert_found(HEAD + "# AI settings v1\n", (5, Message.SECTION))

    def test_sections(self) -> None:
        self.assert_found("# AI settings v1\n## Phases\n", (1, Message.MISSING_AIS))
        self.assert_found(HEAD + "## Limits\n## Limits\n- Timeout: 5 minutes\n", (6, Message.DUPLICATE_SECTION))

        for heading in ("## Tokens", "### AIs", "##AIs", "## AIs ", "## ais", "## API keys"):
            self.assert_found(f"{HEAD}{heading}\n- Token: {VALUE}\n", (5, Message.SECTION), (6, Message.OUTSIDE))

        self.assert_found("# AI settings v1\nSome prose.\n## AIs\n", (2, Message.OUTSIDE))

    def test_ai_lines(self) -> None:
        self.assert_found(HEAD + "- [ ] Claude\n", (5, Message.DUPLICATE_AI))

        for line in ("- [X] Cursor", "- [] Cursor", "* [ ] Cursor", "-[ ] Cursor", " - [ ] Cursor", "- Cursor", "- [ ] ", "prose",
                     "<!-- comment -->"):
            self.assert_found(f"{HEAD}{line}\n", (5, Message.AI_FORMAT))

        for name in ("Gemini", "claude", "Cursor ", "Cursor, model `m`"):
            self.assert_found(f"{HEAD}- [ ] {name}\n", (5, Message.UNKNOWN_AI))

        for name in ("Cursor", "Antigravity"):
            self.assert_found(f"{HEAD}- [ ] {name}\n")
            self.assert_found(f"{HEAD}- [x] {name}\n", (5, Message.NO_ADAPTER))

    def test_phase_lines(self) -> None:
        self.assert_found(HEAD + "## Phases\n- Design: Claude\n- Design: Codex\n", (7, Message.DUPLICATE_PHASE))

        for line in ("- [x] Design", "Design: Claude", "- Design:Claude", "- Design", "prose"):
            self.assert_line("Phases", line, Message.PHASE_FORMAT)

        for phase in ("design", "Tests", "Estimation", "[x] Design"):
            self.assert_line("Phases", f"- {phase}: Claude", Message.UNKNOWN_PHASE)

        self.assert_line("Phases", "- Tests: Gemini, model `-x`", Message.UNKNOWN_PHASE, Message.MODEL, Message.UNKNOWN_AI)

    def test_ai_references(self) -> None:
        for extra in (", effort `low`, model `m`", ", model `a`, model `b`", ", model m", ", token `t`", ",model `m`", ", model `m` x",
                      ", model `m`, effort `low`, effort `low`", ","):
            self.assert_line("Phases", f"- Design: Claude{extra}", Message.REFERENCE)

        self.assert_line("Phases", "- Design: Gemini", Message.UNKNOWN_AI)
        self.assert_line("Phases", "- Design: Claude x", Message.UNKNOWN_AI)
        # The AI must be ticked, and able to do what the line asks.
        self.assert_found("# AI settings v1\n## AIs\n- [ ] Codex\n## Phases\n- Design: Codex\n- Review: Claude\n",
                          (5, Message.UNTICKED_AI), (6, Message.UNTICKED_AI))
        self.assert_line("Phases", "- Design: Cursor", Message.UNTICKED_AI, Message.CAPABILITY)
        self.assert_line("Second validation", "- [x] Review: Claude", Message.CAPABILITY)
        self.assert_line("Second validation", "- [ ] Testing: Cursor", Message.UNTICKED_AI, Message.CAPABILITY)

    def test_second_validation_lines(self) -> None:
        section = HEAD + "## Second validation\n"
        self.assert_found(section + "- [x] Review: Codex\n- [ ] Review: Codex\n", (7, Message.DUPLICATE_SECOND))
        self.assert_found(section + "- [ ] Testing may write new tests\n" * 2, (7, Message.DUPLICATE_SECOND))

        for line in ("- Review: Codex", "- [x] Review", "- [x] Testing may write tests", "- [x] Testing may write new tests.", "prose"):
            self.assert_line("Second validation", line, Message.SECOND_FORMAT)

        for name in ("Design", "review", "Implementation"):
            self.assert_line("Second validation", f"- [ ] {name}: Codex", Message.UNKNOWN_SECOND)

        # An unticked line is validated like a ticked one.
        for tick in " x":
            self.assert_line("Second validation", f"- [{tick}] Review: Codex, effort `max`", Message.EFFORT)
            self.assert_line("Second validation", f"- [{tick}] Review: Gemini", Message.UNKNOWN_AI)
            self.assert_line("Second validation", f"- [{tick}] Review: Codex, fast", Message.REFERENCE)

    def test_new_tests_need_a_ticked_testing(self) -> None:
        section = HEAD + "## Second validation\n- [x] Testing may write new tests\n"
        self.assert_found(section, (6, Message.WRITES_WITHOUT_TESTING))
        self.assert_found(section + "- [ ] Testing: Codex\n", (6, Message.WRITES_WITHOUT_TESTING))
        self.assert_found(section + "- [x] Review: Codex\n", (6, Message.WRITES_WITHOUT_TESTING))
        self.assert_found(section + "- [x] Testing: Codex\n")

    def test_limit_lines(self) -> None:
        for minutes in (1, 9, 60):
            self.assert_line("Limits", f"- Timeout: {minutes} minutes")

        for text in ("0 minutes", "61 minutes", "100 minutes", "05 minutes", "-1 minutes", "1.5 minutes", "20", "20 min", "\u0665 minutes"):
            self.assert_line("Limits", f"- Timeout: {text}", Message.TIMEOUT)

        for line in ("- Budget: 5", "- timeout: 5 minutes", "Timeout: 5 minutes", "- [x] Timeout: 5 minutes"):
            self.assert_line("Limits", line, Message.UNKNOWN_LIMIT)

        self.assert_found(HEAD + "## Limits\n- Timeout: 5 minutes\n- Timeout: 5 minutes\n", (7, Message.DUPLICATE_LIMIT))

    def test_project_lines(self) -> None:
        self.assert_line("Projects", "- [x] `/srv/my code/a\u00e7\u00e3o` origin `git.example.com/group/sub/app`")

        for line in ("- [x] `/srv/a`", "- [ ] `/srv/a` origin `none`", "- `/srv/a`", "- [x] /srv/a origin none", "- [ ] ``", "prose",
                     "- [x] `/srv/a` origin `none` and more", "- [x] `/srv/a`, token `t`"):
            self.assert_line("Projects", line, Message.PROJECT_FORMAT)

        for path in ("srv/a", "~/a", "$HOME/a", "/", "//srv/a", "/srv//a", "/srv/a/", "/srv/./a", "/srv/../a"):
            self.assert_line("Projects", f"- [ ] `{path}`", Message.PROJECT_PATH)

        for origin in ("", "github.com", "github.com/acme", "GitHub.com/acme/app", "https://github.com/acme/app", "git@github.com:acme/app",
                       "user:pass@github.com/acme/app", "github.com:22/acme/app", "github.com/acme/app.git", "github.com/acme/../app",
                       "github.com//app", "github.com/acme/app/", "github.com/acme/-app", "None", "-host/acme/app"):
            self.assert_line("Projects", f"- [x] `/srv/a` origin `{origin}`", Message.PROJECT_ORIGIN)

        repeated = HEAD + "## Projects\n- [x] `/srv/a` origin `none`\n"

        for line in ("- [ ] `/srv/a`", "- [x] `/srv/a` origin `github.com/acme/app`"):
            self.assert_found(f"{repeated}{line}\n", (7, Message.DUPLICATE_PROJECT))

    def test_control_and_invisible_characters_are_refused_in_every_line(self) -> None:
        for character in ("\t", "\r", "\0", "\x0b", "\x0c", "\x1b", "\x7f", "\x85", "\xa0", "\xad", "\u061c", "\u2028", "\u200b", "\u202e",
                          "\u2066", "\ufeff", *INVISIBLE):
            with self.subTest(character=ascii(character)):
                for section, line in (("Projects", f"- [ ] `/srv/{character}a`"), ("Phases", f"- Design: Claude{character}")):
                    self.assert_found(f"{HEAD}## {section}\n{line}\n", (6, Message.CHARACTERS))

                # A heading that is refused leaves no section for the lines below it.
                self.assert_found(f"{HEAD}## Phases{character}\n- Design: Claude\n", (5, Message.CHARACTERS), (6, Message.OUTSIDE))

    def test_every_problem_is_listed_in_line_order(self) -> None:
        self.assert_found(
            "# AI settings v1\n## Phases\n- Design: Codex\n- Other: Claude\n## AIs\n- [x] Cursor\n- [x] Claude\n## Limits\n- Other: 1\n",
            (3, Message.UNTICKED_AI), (4, Message.UNKNOWN_PHASE), (6, Message.NO_ADAPTER), (9, Message.UNKNOWN_LIMIT),
        )

    def test_a_refused_ai_gives_no_problem_to_the_lines_that_use_it(self) -> None:
        uses = "## Phases\n- Design: Codex\n## Second validation\n- [ ] Review: Claude\n"

        for lines, *problems in (("- [X] Codex\n- [x] Claude\n", (3, Message.AI_FORMAT)),
                                 ("- [x] Codex\n- [ ] Codex\n", (4, Message.DUPLICATE_AI)),
                                 ("- [x] Codex\t\n- [x] Claude\n", (3, Message.CHARACTERS)),
                                 ("- [x] Codx\n- [x] Claude\n", (3, Message.UNKNOWN_AI))):
            self.assert_found(f"# AI settings v1\n## AIs\n{lines}\n{uses}", *problems, (9, Message.CAPABILITY))

        # A missing section is one problem, and not one more for each use.
        self.assert_found("# AI settings v1\n" + uses, (1, Message.MISSING_AIS), (5, Message.CAPABILITY))

        # A problem in another section hides nothing.
        self.assert_found("# AI settings v1\n## AIs\n## Limits\n- x\n## Phases\n- Design: Codex\n",
                          (4, Message.UNKNOWN_LIMIT), (6, Message.UNTICKED_AI))

    def test_a_refused_heading_is_not_also_a_missing_section(self) -> None:
        self.assert_found("# AI settings v1\n## AIs \n## Phases\n- Design: Codex\n", (2, Message.SECTION))

    def test_a_refused_testing_line_gives_no_problem_to_the_new_tests(self) -> None:
        self.assert_found(HEAD + "## Second validation\n- [X] Testing: Codex\n- [x] Testing may write new tests\n",
                          (6, Message.SECOND_FORMAT))

    def test_a_file_with_carriage_returns_has_one_problem_per_line(self) -> None:
        lines = EXAMPLE.rstrip("\n").split("\n")

        self.assert_found("\r\n".join(lines) + "\r\n", (1, Message.TITLE),
                          *((number, Message.CHARACTERS) for number in range(2, len(lines) + 1)))

    def test_a_new_ai_is_one_entry_of_the_registry(self) -> None:
        synthetic = KnownAI(frozenset({RUN_PHASE, SECOND_REVIEW}), ("turbo",), "synthetic")

        with mock.patch.dict(KNOWN_AIS, {"Synthetic": synthetic}):
            text = "# AI settings v1\n## AIs\n- [x] Synthetic\n## Second validation\n"
            self.assert_found(text + "- [x] Review: Synthetic, model `m`, effort `turbo`\n")
            self.assert_found(text + "- [x] Testing: Synthetic\n", (5, Message.CAPABILITY))

    def test_long_hostile_lines_are_checked_quickly(self) -> None:
        # The largest file allowed, in the shapes that make a backtracking expression slow.
        size = sa_config.MAX_BYTES - 200
        # The runtime goes in sys.path, not in cwd: coverage records paths relative to cwd, and a bare
        # sa_config.py cannot be mapped back to second-ai/ when the data is combined.
        script = (f"import sys\nsys.path.insert(0, {str(RUNTIME)!r})\nimport sa_config\n"
                  "try: sa_config.parse(sys.stdin.buffer.read())\nexcept sa_config.SettingsError: pass")

        for section, prefix, unit in (("Phases", "- Design: ", "a"), ("Phases", "- Design: Claude, model `", "a"),
                                      ("Phases", "- Design: Claude", ", model `a`"), ("AIs", "- [x] ", " "), ("Phases", "", "- a: "),
                                      ("Projects", "- [x] `/", "a/"), ("Projects", "- [x] `/a` origin `", "a/"), ("Limits", "", "- [x] a\n")):
            with self.subTest(prefix=prefix, unit=unit):
                text = f"{HEAD}## {section}\n{prefix}{unit * (size // len(unit))}\n"
                result = subprocess.run([sys.executable, "-B", "-c", script], input=text.encode(), timeout=20, check=False)
                self.assertEqual(result.returncode, 0)


class CheckTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="second-ai-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home = self.tmp / "home dir"
        self.home.mkdir()
        self.project = self.tmp / "project"
        self.project.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.settings = self.home / SETTINGS

    def write(self, content: str | bytes = EXAMPLE) -> None:
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.parent.chmod(0o755)
        self.settings.write_bytes(content.encode() if isinstance(content, str) else content)
        self.settings.chmod(0o644)

    def run_cli(self, *arguments: str, **environment: str) -> subprocess.CompletedProcess:
        env = {"PATH": str(self.bin), "HOME": str(self.home), "LC_ALL": "C.UTF-8", **environment}

        return subprocess.run(
            [sys.executable, *OPTIONS, str(RUNTIME / "second_ai.py"), *arguments],
            env=env, cwd=self.project, capture_output=True, encoding="utf-8", timeout=30, check=False,
        )

    def check(self, status: int, **environment: str) -> str:
        """The output after the notice: the temporary HOME is never the user's own."""
        result = self.run_cli("check", **environment)
        self.assertEqual((result.returncode, result.stderr), (status, ""), result.stdout)
        self.assertTrue(result.stdout.startswith(NOTICE), result.stdout)

        return result.stdout[len(NOTICE):]

    def assert_refused(self, message: Message, **environment: str) -> None:
        output = self.check(1, **environment)

        self.assertEqual(output, f"{SHOWN}: invalid, so nothing in it is used\nfile: {message.value}\n")


class CheckTests(CheckTestCase):
    """Criteria 1, 2, 3 and 5, on the command."""

    def test_valid_file_prints_the_settings_in_effect(self) -> None:
        self.write()

        self.assertEqual(self.check(0), f"""\
{SHOWN}: valid
Nothing in this file changes a session yet: another AI, a model or an effort for a phase and the second
validation are not supported yet.

AIs:
- Claude: on (executable not found)
- Codex: on (executable not found)
- Cursor: off
- Antigravity: off

Phases (the principal AI is the one that conducts the session):
- Analysis: the principal AI
- Architecture: Claude, model claude-opus-5.5, effort medium (not supported yet)
- Design: the principal AI
- Implementation: Claude (runs only when this AI conducts; with another AI conducting, not supported yet)
- Review: the principal AI
- Testing: the principal AI

Second validation:
- Review: Codex, model gpt-6.2-astra, effort medium (not supported yet)
- Testing: Codex (not supported yet)
- Testing may write new tests: no

Limits of the second validation:
- Timeout: 20 minutes

Projects of the second validation (a project that is not listed is not allowed):
- allowed: `/srv/code/app` origin `github.com/acme/app`
- allowed: `/srv/code/no-remote` origin `none`
- forbidden: `/srv/code/client-app`
""")

    def test_defaults_and_switched_off_lines(self) -> None:
        self.write(HEAD + "## Second validation\n- [ ] Review: Codex\n")

        output = self.check(0)

        for line in ("- Review: off", "- Testing: off", "- Testing may write new tests: no", "- Timeout: 20 minutes (default)", "- none"):
            self.assertIn(f"\n{line}\n", output)

        self.assertEqual(output.count("the principal AI\n"), len(sa_config.PHASES))

    def test_everything_that_is_not_executed_yet_says_so(self) -> None:
        phases = "".join(f"- {phase}: Codex, effort `low`\n" for phase in sa_config.PHASES)
        self.write(f"{HEAD}## Phases\n{phases}## Second validation\n- [x] Testing: Codex\n- [x] Testing may write new tests\n")

        output = self.check(0)

        for line in (*(f"- {phase}: Codex, effort low" for phase in sa_config.PHASES), "- Testing: Codex",
                     "- Testing may write new tests: yes"):
            self.assertIn(f"\n{line} (not supported yet)\n", output)

    def test_without_the_file_it_says_so_and_succeeds(self) -> None:
        expected = f"{SHOWN}: no file, so the principal AI, the one that conducts the session, runs every phase\nand there is no second validation.\n"
        self.assertEqual(self.check(0), expected)
        self.settings.parent.mkdir(parents=True)
        self.settings.parent.chmod(0o755)
        self.assertEqual(self.check(0), expected)
        self.assertEqual(list(self.settings.parent.iterdir()), [])

    def test_executables_are_looked_for_and_never_started(self) -> None:
        self.write()
        marker = self.tmp / "started"

        for name in ("codex", "claude"):
            (self.bin / name).write_text(f'#!/bin/sh\necho started >> "{marker}"\n')
            (self.bin / name).chmod(0o755)

        self.assertIn("- Claude: on (executable found)\n- Codex: on (executable found)\n", self.check(0))
        self.assertFalse(marker.exists())

    def test_executables_in_the_project_do_not_count(self) -> None:
        self.write()
        (self.project / "codex").write_text("#!/bin/sh\n")
        (self.project / "codex").chmod(0o755)

        for path in ("", ".", f":{self.bin}", "./"):
            self.assertIn("- Codex: on (executable not found)\n", self.check(0, PATH=path))

    def test_the_runtime_has_no_way_to_start_a_process_or_use_the_network(self) -> None:
        allowed = {"__future__", "collections.abc", "enum", "errno", "importlib.machinery", "importlib.util", "os", "posixpath", "pwd", "re",
                   "sa_config", "sa_registry", "shutil", "stat", "sys", "typing"}

        for path in sorted(RUNTIME.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))

            for node in ast.walk(tree):
                names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
                names += [node.module] if isinstance(node, ast.ImportFrom) else []
                self.assertLessEqual({*names}, allowed, path.name)

                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os":
                    self.assertNotRegex(node.attr, r"^(system|popen|exec|spawn|posix_spawn|fork|startfile)", path.name)

    def test_problems_are_listed_by_line_without_any_value(self) -> None:
        lines = ["# AI settings v1", "## AIs", f"- [x] {VALUE}", "## Phases", f"- {VALUE}: Claude", f"- Design: Claude, model `-{VALUE}`",
                 f"- Review: Claude, effort `{VALUE}`", f"- Testing: {VALUE}", f"- Analysis: Claude, {VALUE}", "## Second validation",
                 f"- [x] {VALUE}: Codex", f"- [x] Review {VALUE}", "## Limits", f"- {VALUE}: 1", f"- Timeout: {VALUE} minutes", "## Projects",
                 f"- [ ] `{VALUE}`", f"- [x] `/srv/a` origin `{VALUE}`", f"- {VALUE}", f"## {VALUE}", f"api_key: {VALUE}"]
        self.write("\n".join(lines))

        output = self.check(1)

        self.assertNotIn(VALUE, output)
        self.assertTrue(output.startswith(f"{SHOWN}: invalid, so nothing in it is used\n"), output)
        reported = {int(number) for number in re.findall(r"(?m)^line (\d+): ", output)}
        self.assertEqual(reported, {number for number, line in enumerate(lines, 1) if VALUE in line})
        # Every line is a fixed text: only the line numbers come from the file.
        texts = {re.sub(r"^line \d+: ", "", line) for line in output.splitlines()[1:]}
        self.assertLessEqual(texts, {message.value for message in Message})

    def test_one_problem_applies_nothing_of_the_file(self) -> None:
        self.write(EXAMPLE + "- [ ] relative\n")

        output = self.check(1)

        self.assertEqual(len(output.splitlines()), 2, output)
        self.assertNotIn("Codex", output)

    def test_usage(self) -> None:
        for arguments in ((), (VALUE,), ("check", VALUE), ("--" + VALUE,), ("plan",), ("run",)):
            result = self.run_cli(*arguments)

            self.assertEqual((result.returncode, result.stdout), (2, ""))
            self.assertIn("Usage: second_ai.py check", result.stderr)
            self.assertNotIn(VALUE, result.stderr)

        for arguments in (("--help",), ("-h",), ("check", "--help")):
            result = self.run_cli(*arguments)

            self.assertEqual((result.returncode, result.stderr), (0, ""))
            self.assertIn("Usage: second_ai.py check", result.stdout)

    def test_a_terminal_without_the_characters_of_a_path_still_gets_the_settings(self) -> None:
        self.write(HEAD + "## Projects\n- [ ] `/srv/\u65e5\u672c`\n")

        # Python's UTF-8 mode is off, so a POSIX locale means an ASCII terminal.
        result = subprocess.run(
            [sys.executable, *OPTIONS, "-X", "utf8=0", str(RUNTIME / "second_ai.py"), "check"],
            env={"HOME": str(self.home), "LC_ALL": "POSIX"}, capture_output=True, encoding="ascii", timeout=30, check=False,
        )

        self.assertEqual((result.returncode, result.stderr), (0, ""))
        self.assertIn("- forbidden: `/srv/\\u65e5\\u672c`\n", result.stdout)

    def test_an_output_that_cannot_be_written_is_neither_a_result_nor_a_traceback(self) -> None:
        self.write()
        # /dev/full exists only on Linux.
        full = [">/dev/full"] if Path("/dev/full").exists() else []

        for redirection in (">&-", *full):
            for content in (EXAMPLE, "invalid"):
                with self.subTest(redirection=redirection, content=content[:7]):
                    self.write(content)
                    result = subprocess.run(
                        ["/bin/sh", "-c", f'exec "$@" {redirection}', "sh", sys.executable, *OPTIONS, str(RUNTIME / "second_ai.py"), "check"],
                        env={"HOME": str(self.home)}, capture_output=True, encoding="utf-8", timeout=30, check=False,
                    )

                    self.assertEqual((result.returncode, result.stderr), (2, "error: the output cannot be written\n"))


class InProcessTests(CheckTestCase):
    """The command's code in this process: with -S no startup file runs, so coverage cannot follow the
    subprocesses. The other tests check the same behavior in the real command."""

    def setUp(self) -> None:
        super().setUp()
        self.write()
        # The module refuses to load in a process without the options and changes these for its own process.
        current = {name: getattr(sys.flags, name) for name in dir(sys.flags) if isinstance(getattr(sys.flags, name), int)}
        flags = SimpleNamespace(**{**current, "isolated": 1, "no_site": 1})
        finders = [*sys.meta_path]

        # Its own modules are loaded again, by its own finder; patch.dict restores the ones of the other tests.
        with mock.patch.object(sys, "flags", flags), mock.patch.object(sys, "pycache_prefix", None), \
                mock.patch.object(sys, "meta_path", finders), mock.patch.dict(sys.modules):
            for name in ("sa_config", "sa_registry"):
                del sys.modules[name]

            self.command = importlib.import_module("second_ai")

    def main(self, *arguments: str, own: str | None = None) -> tuple[int, str, str]:
        entry = {"return_value": SimpleNamespace(pw_dir=own)} if own is not None else {"side_effect": KeyError}
        output, errors = io.StringIO(), io.StringIO()

        with mock.patch.object(pwd, "getpwuid", **entry), contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            status = self.command.main(list(arguments), str(self.home))

        return status, output.getvalue(), errors.getvalue()

    def test_no_notice_when_home_is_the_users_own(self) -> None:
        link = self.tmp / "link"
        os.symlink(self.home, link)

        for own in (self.home, link, f"{self.home}/"):
            status, output, _ = self.main("check", own=str(own))

            self.assertEqual(status, 0)
            self.assertTrue(output.startswith(f"{SHOWN}: valid\n"), output)

    def test_notice_first_in_every_result_when_home_is_not_the_users_own_or_is_unknown(self) -> None:
        for own in (str(self.project), "", None):
            for content, expected in ((EXAMPLE, 0), ("invalid", 1), (None, 0)):
                self.write(content or "")

                if content is None:
                    self.settings.unlink()

                status, output, _ = self.main("check", own=own)

                self.assertEqual(status, expected)
                self.assertTrue(output.startswith(f"{NOTICE}{SHOWN}: "), output)

    def test_arguments(self) -> None:
        self.assertEqual(self.main("--help")[0], 0)
        self.assertEqual(self.main(VALUE)[:2], (2, ""))

    def test_defaults(self) -> None:
        self.write(HEAD)

        self.assertIn("- none\n", self.main("check")[1])

    def test_run(self) -> None:
        output = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")

        with mock.patch.object(sys, "stdout", output), mock.patch.object(sys, "argv", ["second_ai.py", "--help"]):
            self.assertEqual(self.command.run(), 0)

        with mock.patch.object(sys, "stdout", None), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.command.run(), 2)


class IsolationTests(CheckTestCase):
    """Criterion 7, for the code that runs: nothing of a project or of a cache takes its place."""

    def test_the_options_are_required(self) -> None:
        for options in ((), ("-I", "-B"), ("-S", "-B"), ("-B",), ("-E", "-s", "-S")):
            for arguments in (("check",), ("--help",)):
                result = subprocess.run(
                    [sys.executable, *options, str(RUNTIME / "second_ai.py"), *arguments],
                    env={"HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, encoding="utf-8", timeout=30, check=False,
                )

                self.assertEqual(
                    (result.returncode, result.stdout, result.stderr), (2, "", "error: run this command as python3 -I -S -B\n"), options
                )

    def test_nothing_is_imported_before_the_options_are_required(self) -> None:
        (self.project / "__future__.py").write_text("raise SystemExit('planted code ran')\n")

        for options in ((), ("-S", "-B")):
            result = subprocess.run(
                [sys.executable, *options, str(RUNTIME / "second_ai.py"), "check"],
                env={"HOME": str(self.home), "PYTHONPATH": str(self.project), "PYTHONDONTWRITEBYTECODE": "1"},
                capture_output=True, encoding="utf-8", timeout=30, check=False,
            )

            self.assertEqual((result.returncode, result.stdout, result.stderr), (2, "", "error: run this command as python3 -I -S -B\n"), options)

    def test_the_startup_files_of_a_virtual_environment_do_not_run(self) -> None:
        self.write()
        expected = self.check(0)
        environment = self.tmp / "venv"
        venv.create(environment, with_pip=False, symlinks=True)
        packages = next(environment.glob("lib/python*/site-packages"))
        marker = self.tmp / "started"
        (packages / "planted.pth").write_text(f"import pathlib; pathlib.Path({str(marker)!r}).touch()\n")
        command = [str(environment / "bin/python3"), "-I", "-B", str(RUNTIME / "second_ai.py"), "check"]
        env = {"HOME": str(self.home), "PATH": str(self.bin), "LC_ALL": "C.UTF-8"}

        # Without -S the planted file does run, and the command refuses to continue.
        result = subprocess.run(command, env=env, capture_output=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(marker.exists())
        marker.unlink()

        result = subprocess.run([command[0], "-S", *command[1:]], env=env, capture_output=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual((result.returncode, result.stdout), (0, NOTICE + expected))
        self.assertFalse(marker.exists())

    def planted_copy(self) -> tuple[Path, Path]:
        """A copy of the runtime to plant files in, and a file to plant."""
        copy = Path(tempfile.mkdtemp(dir=self.tmp)) / "second-ai"
        shutil.copytree(RUNTIME, copy, ignore=shutil.ignore_patterns("__pycache__"))
        planted = copy.parent / "planted.py"
        planted.write_text("raise SystemExit('planted code ran')\n")

        return copy, planted

    def compile_planted(self, planted: Path, target: Path) -> None:
        py_compile.compile(str(planted), str(target), invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)

    def assert_planted_code_does_not_run(self, copy: Path) -> None:
        """The copy, run through a link as it is installed, gives the result of the original."""
        self.write()
        expected = self.check(0)
        link = copy.parent / "link"
        os.symlink(copy, link)
        result = subprocess.run(
            [sys.executable, *OPTIONS, str(link / "second_ai.py"), "check"], env={"HOME": str(self.home), "PATH": str(self.bin), "LC_ALL": "C.UTF-8"},
            capture_output=True, encoding="utf-8", timeout=30, check=False,
        )

        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, NOTICE + expected, ""))

    def test_a_planted_cache_or_standard_module_next_to_the_runtime_does_not_run(self) -> None:
        copy, planted = self.planted_copy()

        for name in ("sa_config", "sa_registry"):
            self.compile_planted(planted, copy / "__pycache__" / f"{name}.{sys.implementation.cache_tag}.pyc")

        for name in ("typing.py", "enum.py", "pwd.py", "shutil.py"):
            shutil.copy(planted, copy / name)

        self.assert_planted_code_does_not_run(copy)

    def test_a_planted_package_does_not_replace_a_module(self) -> None:
        for name in ("sa_config", "sa_registry"):
            for file in ("__init__.py", "__init__.pyc"):
                with self.subTest(name=name, file=file):
                    copy, planted = self.planted_copy()
                    (copy / name).mkdir()

                    if file == "__init__.py":
                        shutil.copy(planted, copy / name / file)
                    else:
                        self.compile_planted(planted, copy / name / file)

                    self.assert_planted_code_does_not_run(copy)

    def test_a_planted_extension_module_does_not_replace_a_module(self) -> None:
        for name in ("sa_config", "sa_registry"):
            for suffix in importlib.machinery.EXTENSION_SUFFIXES:
                with self.subTest(name=name, suffix=suffix):
                    copy, planted = self.planted_copy()
                    # Not a real library: an attempt to load it fails.
                    shutil.copy(planted, copy / f"{name}{suffix}")
                    self.assert_planted_code_does_not_run(copy)


class FileSafetyTests(CheckTestCase):
    """Criterion 4."""

    def test_a_symbolic_link_is_refused(self) -> None:
        self.write()
        target = self.settings.rename(self.tmp / "elsewhere.md")

        for destination in (target, self.tmp / "missing.md", self.settings):
            with self.subTest(destination=destination.name):
                os.symlink(destination, self.settings)
                self.assert_refused(Message.SYMLINK)
                self.settings.unlink()

    def test_special_files_and_directories_are_refused_without_waiting(self) -> None:
        self.write()

        def make_socket() -> None:
            # A relative path: the whole one may be too long for a socket address.
            with socket.socket(socket.AF_UNIX) as server:
                previous = os.getcwd()
                os.chdir(self.settings.parent)
                self.addCleanup(os.chdir, previous)
                server.bind(self.settings.name)
                os.chdir(previous)

        for make in (lambda: os.mkfifo(self.settings), self.settings.mkdir, make_socket):
            if self.settings.is_dir():
                self.settings.rmdir()
            else:
                self.settings.unlink()

            make()
            self.assert_refused(Message.NOT_REGULAR)

    def test_a_file_that_others_can_write_is_refused(self) -> None:
        self.write()

        for mode, refused in ((0o600, False), (0o644, False), (0o400, False), (0o664, True), (0o646, True), (0o666, True)):
            with self.subTest(mode=oct(mode)):
                self.settings.chmod(mode)

                if refused:
                    self.assert_refused(Message.WRITABLE)
                else:
                    self.check(0)

    def test_a_directory_that_others_can_write_is_refused(self) -> None:
        self.write()
        self.addCleanup(self.settings.parent.chmod, 0o755)

        for mode in (0o775, 0o757, 0o1777):
            self.settings.parent.chmod(mode)
            self.assert_refused(Message.DIRECTORY_WRITABLE)

        # Also without the file: whoever can write there could create it.
        self.settings.unlink()
        self.assert_refused(Message.DIRECTORY_WRITABLE)

    def test_a_directory_that_is_a_link_or_not_a_directory_is_refused(self) -> None:
        self.write()
        directory = self.settings.parent
        moved = directory.rename(self.tmp / "moved")
        os.symlink(moved, directory)
        self.assert_refused(Message.DIRECTORY)
        directory.unlink()
        os.symlink(self.tmp / "missing", directory)
        self.assert_refused(Message.DIRECTORY)
        directory.unlink()
        directory.write_text("")
        self.assert_refused(Message.DIRECTORY)

    def test_another_owner_is_refused(self) -> None:
        self.write()
        mine = os.geteuid()

        with mock.patch.object(sa_config.os, "geteuid", return_value=mine + 1), self.assertRaises(SettingsError) as directory:
            sa_config.load(str(self.home))

        # The directory is mine and the file is not.
        with mock.patch.object(sa_config.os, "geteuid", side_effect=[mine, mine + 1]), self.assertRaises(SettingsError) as file:
            sa_config.load(str(self.home))

        self.assertEqual(directory.exception.problems, [(None, Message.DIRECTORY_OWNER)])
        self.assertEqual(file.exception.problems, [(None, Message.OWNER)])

    @unittest.skipIf(os.geteuid() == 0, "root reads a file without read permission")
    def test_an_unreadable_file_or_directory_is_refused(self) -> None:
        self.write()
        self.addCleanup(self.settings.parent.chmod, 0o755)

        for path, mode in ((self.settings, 0o200), (self.settings.parent, 0o300)):
            previous = path.stat().st_mode
            path.chmod(mode)
            self.assert_refused(Message.UNREADABLE)
            path.chmod(previous)

    def test_only_utf8_is_read(self) -> None:
        for content in (b"# AI settings v1\n## AIs\n- [x] \xff\n", EXAMPLE.encode("utf-16"), b"\xed\xa0\x80"):
            self.write(content)
            self.assert_refused(Message.NOT_UTF8)

    def test_the_size_limit(self) -> None:
        padding = sa_config.MAX_BYTES - len(HEAD)
        self.write(HEAD + "\n" * padding)
        self.check(0)
        self.write(HEAD + "\n" * (padding + 1))
        self.assert_refused(Message.TOO_LARGE)

    def test_a_file_replaced_after_it_was_opened_is_not_read(self) -> None:
        self.write(HEAD)
        real_open = os.open

        def open_then_replace(path: str, *arguments: int, **options: int) -> int:
            handle = real_open(path, *arguments, **options)

            if path == sa_config.FILE_NAME:
                self.settings.unlink()
                os.symlink("/dev/null", self.settings)

            return handle

        with mock.patch.object(sa_config.os, "open", side_effect=open_then_replace):
            self.assertEqual(sa_config.read_file(str(self.home)), HEAD.encode())


class EnvironmentTests(CheckTestCase):
    """Criterion 7."""

    def test_home_must_be_an_absolute_path(self) -> None:
        shutil.copytree(self.home, self.project / "relative")

        for home in ("", "relative", "./relative", "~"):
            self.assert_refused(Message.HOME, HOME=home)

    def test_nothing_of_the_project_or_of_its_environment_changes_the_settings(self) -> None:
        self.write()
        expected = self.check(0)
        other = HEAD + "## Projects\n- [x] `/srv/planted` origin `none`\n"
        failing = "raise SystemExit('planted module loaded')\n"

        for rel in ("ai.md", SETTINGS, ".claude/ai.md", "AGENTS.md", "CLAUDE.md", "xdg/ifdev-agent-team/ai.md"):
            path = self.project / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(other)

        for name in ("sa_config.py", "sa_registry.py", "re.py", "stat.py", "shutil.py", "usercustomize.py", "startup.py"):
            (self.project / name).write_text(failing)

        self.assertEqual(self.check(0), expected)
        self.assertEqual(expected, self.check(
            0, XDG_CONFIG_HOME=str(self.project / "xdg"), PYTHONPATH=str(self.project), PYTHONSTARTUP=str(self.project / "startup.py"),
            PYTHONHOME=str(self.project), PYTHONUSERBASE=str(self.project), PYTHONINSPECT="1", PYTHONOPTIMIZE="2",
            PWD=str(self.project), USERPROFILE=str(self.project), IFDEV_AI_SETTINGS=str(self.project / "ai.md"),
            AI_SETTINGS=str(self.project / "ai.md"),
        ))

    def test_the_check_writes_nothing(self) -> None:
        self.write()
        before = {path: path.stat().st_mtime_ns for path in self.tmp.rglob("*")}
        self.check(0)
        self.assertEqual({path: path.stat().st_mtime_ns for path in self.tmp.rglob("*")}, before)

    def test_the_runtime_reads_only_home_and_path(self) -> None:
        text = "".join(path.read_text(encoding="utf-8") for path in sorted(RUNTIME.glob("*.py")))

        self.assertEqual(sorted(re.findall(r"environ\S*\(\"(\w+)\"", text)), ["HOME", "PATH"])
        self.assertEqual(text.count("os.environ"), 2)
        self.assertNotIn("getenv", text)


class DocumentationTests(unittest.TestCase):
    """Criterion 8."""

    def test_every_message_and_effort_is_documented(self) -> None:
        for message in Message:
            self.assertIn(f"| {message.value} |", DOCUMENTATION, message.name)

        # An enum member with the text of another one would silently be an alias.
        self.assertEqual(len(Message), len(Message.__members__))

        for name, ai in KNOWN_AIS.items():
            efforts = ", ".join(f"`{effort}`" for effort in ai.efforts) or "none"
            self.assertRegex(DOCUMENTATION, rf"(?m)^\| {name} \| .* \| {efforts} \|$")

    def test_the_example_is_valid(self) -> None:
        self.assertEqual(found(EXAMPLE), [])

    def test_the_documentation_is_linked_and_says_what_is_not_done(self) -> None:
        for rel in ("README.md", "docs/customization.md", "docs/installation.md"):
            self.assertIn("second-ai.md", (REPO_ROOT / rel).read_text(encoding="utf-8"), rel)

        self.assertIn("later release", DOCUMENTATION)
        self.assertIn("decisions/0008-second-ai.md", DOCUMENTATION)
        self.assertIn('python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/second-ai/second_ai.py" check', DOCUMENTATION)
        unreleased = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("\n## ")[1]
        added, upgrade = unreleased.split("### Upgrade")
        self.assertIn("docs/second-ai.md", added)
        self.assertIn(".local/share/ifdev-agent-team/second-ai", upgrade)

    def test_lint_coverage_and_sonar_cover_the_directory(self) -> None:
        def read(rel: str) -> str:
            return (REPO_ROOT / rel).read_text(encoding="utf-8")

        for rel in (".github/workflows/validate.yml", "AGENTS.md", "CONTRIBUTING.md", "docs/development.md"):
            self.assertIn("ruff check scripts tests benchmark process-metrics second-ai", read(rel), rel)

        self.assertRegex(read("ruff.toml"), r'(?m)^src = \[.*"second-ai"\]$')
        self.assertRegex(read(".coveragerc"), r"(?m)^    second-ai$")
        self.assertRegex(read("sonar-project.properties"), r"(?m)^sonar\.sources=.*\bsecond-ai\b")


if __name__ == "__main__":
    unittest.main()
