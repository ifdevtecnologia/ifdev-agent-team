"""Tests of the toolkit settings reader (settings/, issue #119, decision record 0009). The command runs in this
process through its module API, main(argv, home=...), with a temporary home and synthetic files, and in subprocesses
only where the real home is never read: usage, the required options and a HOME that is not the user's."""

from __future__ import annotations

import ast
import contextlib
import importlib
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
RUNTIME = REPO_ROOT / "settings"
sys.path.insert(0, str(RUNTIME))

import ts_parse  # noqa: E402
import ts_read  # noqa: E402
import ts_schema  # noqa: E402
from ts_schema import KNOWN_AIS, RUN_PHASE, SECOND_REVIEW, VALUE_SETTINGS, KnownAI, Message, SettingsError  # noqa: E402

SETTINGS = ".config/ifdev-agent-team/config.md"
SHOWN = f"~/{SETTINGS}"
NOT_USED = f"{SHOWN}: not usable, so nothing in it is used"
DOCUMENTATION = (REPO_ROOT / "docs/second-ai.md").read_text(encoding="utf-8")
# The documented example with every section; config.example.md has the defaults.
EXAMPLE = re.search(r"```markdown\n(.*?)```", DOCUMENTATION, re.DOTALL)[1]
DEFAULTS_FILE = (REPO_ROOT / "config.example.md").read_text(encoding="utf-8")
HEAD = "# Toolkit settings v1\n## AIs\n- [x] Claude\n- [x] Codex\n"
# Code points that show nothing and that str.isprintable() accepts.
INVISIBLE = [chr(code) for code in (0x34F, 0x115F, 0x1160, 0x17B4, 0x17B5, 0x180B, 0x180C, 0x180D, 0x180E, 0x180F, 0x2800, 0x3164,
                                    *range(0xFE00, 0xFE10), 0xFFA0, 0xE0100, 0xE0155, 0xE01EF)]
OPTIONS = ("-I", "-S", "-B")
# Stands for a value that no message may repeat.
VALUE = "synthetic-value-7f3a"
VARIABLES = {setting.key: setting.variable for setting in VALUE_SETTINGS if setting.variable}
GET_DEFAULTS = {"metrics.dir": None, "bench.runs-dir": None, "bench.tasks-dir": None}
GET_EXAMPLE = {"metrics.dir": "/srv/process-metrics", "bench.runs-dir": "/srv/benchmark/runs", "bench.tasks-dir": "/srv/benchmark/tasks"}
# A valid value of each variable that differs from the documented example.
GET_VARIABLES = {"metrics.dir": "/var/metrics", "bench.runs-dir": "/var/runs", "bench.tasks-dir": "/var/tasks"}
# The section of earlier versions that a file may still hold (issue #155), with lines that no longer mean anything.
RETIRED = "## Notifications\n- Desktop: off\n- Sound: on\n"
RETIRED_NOTICE = f'notice: the section "## Notifications" of {SHOWN} is no longer used and can be removed\n'
# A synthetic on/off setting: no setting of the schema has this kind since the notifications were removed.
BELL = ts_schema.ValueSetting("synthetic.bell", ts_schema.LIMITS, "Bell", ts_schema.SWITCH, True, "SYNTHETIC_BELL")


def found(text: str | bytes) -> list[tuple[int | None, Message]]:
    """The (line, message) of every problem of the file text."""
    try:
        ts_parse.parse(text.encode() if isinstance(text, str) else text)
    except SettingsError as error:
        return [tuple(problem) for problem in error.problems]

    return []


def uncommented(line: str) -> str:
    return line[len("<!-- "):-len(" -->")]


class GrammarTests(unittest.TestCase):
    """Criteria 2 and 3, on the file text."""

    def assert_found(self, text: str, *problems: tuple[int, Message]) -> None:
        self.assertEqual(found(text), list(problems), text)

    def assert_line(self, section: str, line: str, *messages: Message) -> None:
        """<line> alone below <section>, in an otherwise valid file, has exactly <messages>."""
        with self.subTest(line=line):
            self.assert_found(f"{HEAD}## {section}\n{line}\n", *((6, message) for message in messages))

    def test_every_field_of_the_documented_example_is_read(self) -> None:
        settings = ts_parse.parse(EXAMPLE.encode())

        self.assertEqual(settings.ais, {"Claude": True, "Codex": True, "Cursor": False, "Antigravity": False})
        self.assertEqual(settings.phases, {
            "Architecture": ("Claude", "opus", "medium"),
            "Implementation": ("Claude", None, None),
            "Review": ("Claude", None, "auto"),
        })
        self.assertEqual(settings.second, {
            "Architecture": (True, ("Codex", None, "high")),
            "Review": (True, ("Codex", "gpt-6.2-astra", "medium")),
            "Testing": (True, ("Codex", None, None)),
        })
        self.assertFalse(settings.may_write_tests)
        self.assertEqual(settings.projects, [
            ("/srv/code/app", "github.com/acme/app"),
            ("/srv/code/no-remote", "none"),
            ("/srv/code/client-app", None),
        ])
        self.assertEqual(settings.values, {"limits.timeout": 20, "metrics.dir": "/srv/process-metrics",
                                           "bench.runs-dir": "/srv/benchmark/runs", "bench.tasks-dir": "/srv/benchmark/tasks"})

    def test_no_section_is_required_and_the_rest_has_defaults(self) -> None:
        for text in (b"# Toolkit settings v1\n", b"\n# Toolkit settings v1\n\n## AIs\n", b"# Toolkit settings v1"):
            settings = ts_parse.parse(text)

            self.assertEqual(settings, ts_schema.DEFAULTS)

        self.assertEqual([settings.value(setting.key) for setting in VALUE_SETTINGS], [20, None, None, None])

    def test_sections_come_in_any_order_and_blank_lines_anywhere(self) -> None:
        settings = ts_parse.parse(
            b"# Toolkit settings v1\n## Limits\n- Timeout: 5 minutes\n## Second validation\n- [x] Testing may write new tests\n   \n"
            b"- [x] Testing: Codex\n\n## Phases\n- Testing: Codex, effort `low`\n## AIs\n\n- [x] Codex"
        )

        self.assertEqual(settings.phases, {"Testing": ("Codex", None, "low")})
        self.assertTrue(settings.may_write_tests)
        self.assertEqual(settings.value("limits.timeout"), 5)

    def test_the_title(self) -> None:
        self.assert_found("# Toolkit settings v2\n## Anything\n", (1, Message.VERSION))

        for text in ("", "\n\n", "# Toolkit settings v1 \n", "# Other\n", "# AI settings v1\n## AIs\n", "# toolkit settings v1\n"):
            self.assert_found(text, (1, Message.TITLE))

        self.assert_found("\n# Other\n## AIs\n", (2, Message.TITLE))
        self.assert_found("## AIs\n- [x] Claude\n", (1, Message.TITLE))
        self.assert_found(HEAD + "# Toolkit settings v1\n", (5, Message.SECTION))

    def test_whole_line_comments_are_accepted_anywhere_and_others_refused(self) -> None:
        for comment in ("<!-- a note -->", "<!-- - [x] Cursor -->", "<!-- a-b, c! <d -->", "<!-- `x` -->", "<!--  -->"):
            self.assert_found(f"{comment}\n# Toolkit settings v1\n{comment}\n## AIs\n{comment}\n- [x] Claude\n## Limits\n{comment}\n")

        for comment in ("<!-- a -- b -->", "<!-- a > b -->", "<!--a -->", "<!-- a-->", "<!-- -->", "<!---->", "<!-- a --> x",
                        "<!-- a --->", "<!-- <!-- a -->", "<!-- a"):
            with self.subTest(comment=comment):
                self.assert_found(f"{HEAD}{comment}\n", (5, Message.COMMENT))

        self.assert_found(f"{HEAD} <!-- indented -->\n", (5, Message.AI_FORMAT))
        self.assert_found(f"{HEAD}<!-- a\tb -->\n", (5, Message.CHARACTERS))
        # A comment is not a title.
        self.assert_found("<!-- # Toolkit settings v1 -->\n## AIs\n", (2, Message.TITLE))

    def test_sections(self) -> None:
        self.assert_found(HEAD + "## Limits\n## Limits\n- Timeout: 5 minutes\n", (6, Message.DUPLICATE_SECTION))

        for heading in ("## Tokens", "### AIs", "##AIs", "## AIs ", "## ais", "## API keys", "## Notification", "## Process Metrics",
                        "## notifications", "## Notifications ", "### Notifications", "## Notifications:"):
            self.assert_found(f"{HEAD}{heading}\n- Token: {VALUE}\n", (5, Message.SECTION), (6, Message.OUTSIDE))

        self.assert_found("# Toolkit settings v1\nSome prose.\n## AIs\n", (2, Message.OUTSIDE))

    def test_every_phase_accepts_an_ai_a_model_and_an_effort_in_separate_fields(self) -> None:
        for phase in ts_schema.PHASES:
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
        settings = ts_parse.parse((HEAD + "## Phases\n- Design: Claude, model `some-model-medium`\n").encode())

        self.assertEqual(settings.phases["Design"], ("Claude", "some-model-medium", None))

    def test_unsafe_models_are_refused(self) -> None:
        for model in ("", "-m", "--model", "a b", "a;b", "$(a)", "a\\b", "á", ".a", "a" * 101, "a,b", "a'b", 'a"b'):
            for section, line in (("Phases", "- Review: Codex"), ("Second validation", "- [ ] Review: Codex")):
                self.assert_line(section, f"{line}, model `{model}`", Message.MODEL)

        self.assert_line("Phases", f"- Design: Claude, model `{'a' * 100}`")

    def test_ai_lines(self) -> None:
        self.assert_found(HEAD + "- [ ] Claude\n", (5, Message.DUPLICATE_AI))

        for line in ("- [X] Cursor", "- [] Cursor", "* [ ] Cursor", "-[ ] Cursor", " - [ ] Cursor", "- Cursor", "- [ ] ", "prose"):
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
        # The AI must be ticked, and able to do what the line asks; without the section, no AI is ticked.
        self.assert_found("# Toolkit settings v1\n## AIs\n- [ ] Codex\n## Phases\n- Design: Codex\n- Review: Claude\n",
                          (5, Message.UNTICKED_AI), (6, Message.UNTICKED_AI))
        self.assert_found("# Toolkit settings v1\n## Phases\n- Design: Codex\n- Review: Claude\n",
                          (3, Message.UNTICKED_AI), (4, Message.UNTICKED_AI))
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
            self.assert_line("Second validation", f"- [{tick}] Review: Codex, effort `turbo`", Message.EFFORT)
            self.assert_line("Second validation", f"- [{tick}] Review: Gemini", Message.UNKNOWN_AI)
            self.assert_line("Second validation", f"- [{tick}] Review: Codex, fast", Message.REFERENCE)

    def test_the_architecture_line(self) -> None:
        # #124 AC1, AC2: its own line, Codex only, ticked, once; the messages name the three lines.
        section = HEAD + "## Second validation\n"
        settings = ts_parse.parse((section + "- [x] Architecture: Codex, model `m-1`, effort `high`\n- [ ] Review: Codex\n").encode())

        self.assertEqual(settings.second, {"Architecture": (True, ("Codex", "m-1", "high")), "Review": (False, ("Codex", None, None))})
        self.assertEqual(ts_parse.parse((section + "- [ ] Architecture: Codex\n").encode()).second["Architecture"].ticked, False)
        self.assert_line("Second validation", "- [x] Architecture: Claude", Message.CAPABILITY)
        self.assert_found("# Toolkit settings v1\n## AIs\n- [x] Claude\n- [ ] Codex\n## Second validation\n- [ ] Architecture: Codex\n",
                          (6, Message.UNTICKED_AI))
        self.assert_found(section + "- [x] Architecture: Codex\n- [ ] Architecture: Codex\n", (7, Message.DUPLICATE_SECOND))
        self.assert_line("Second validation", "- [x] architecture: Codex", Message.UNKNOWN_SECOND)
        self.assert_line("Second validation", "- [x] Architecture", Message.SECOND_FORMAT)

        for message in (Message.UNKNOWN_SECOND, Message.SECOND_FORMAT):
            self.assertLess(message.value.index("Architecture"), message.value.index("Review"))
            self.assertLess(message.value.index("Review"), message.value.index("Testing"))

    def test_new_tests_need_a_ticked_testing(self) -> None:
        section = HEAD + "## Second validation\n- [x] Testing may write new tests\n"
        self.assert_found(section, (6, Message.WRITES_WITHOUT_TESTING))
        self.assert_found(section + "- [ ] Testing: Codex\n", (6, Message.WRITES_WITHOUT_TESTING))
        self.assert_found(section + "- [x] Review: Codex\n", (6, Message.WRITES_WITHOUT_TESTING))
        self.assert_found(section + "- [x] Testing: Codex\n")

    def test_limit_lines(self) -> None:
        for minutes in (1, 9, 60):
            self.assert_line("Limits", f"- Timeout: {minutes} minutes")

        for text in ("0 minutes", "61 minutes", "100 minutes", "05 minutes", "-1 minutes", "1.5 minutes", "20", "20 min", "٥ minutes", ""):
            self.assert_line("Limits", f"- Timeout: {text}", Message.TIMEOUT)

        for line in ("- Budget: 5", "- timeout: 5 minutes", "Timeout: 5 minutes", "- [x] Timeout: 5 minutes", "- Timeout:5 minutes",
                     "- Desktop: on"):
            self.assert_line("Limits", line, Message.UNKNOWN_SETTING)

        self.assert_found(HEAD + "## Limits\n- Timeout: 5 minutes\n- Timeout: 5 minutes\n", (7, Message.DUPLICATE_SETTING))

    def test_switch_lines(self) -> None:
        with mock.patch.object(ts_parse, "VALUE_SETTINGS", (*VALUE_SETTINGS, BELL)):
            for text, expected in (("on", True), ("off", False)):
                settings = ts_parse.parse(f"{HEAD}## Limits\n- Bell: {text}\n".encode())
                self.assertIs(settings.values["synthetic.bell"], expected)

            for text in ("On", "OFF", "1", "0", "yes", "true", "on ", "`on`", ""):
                self.assert_line("Limits", f"- Bell: {text}", Message.SWITCH)

            self.assert_found(f"{HEAD}## Limits\n- Bell: on\n- Bell: off\n", (7, Message.DUPLICATE_SETTING))

            for line in ("- bell: on", "- [x] Bell", "Bell: on"):
                self.assert_line("Limits", line, Message.UNKNOWN_SETTING)

    def test_the_retired_notifications_section_is_accepted_and_ignored(self) -> None:
        # #155 AC15, AC16: whatever values its Desktop and Sound lines hold, the settings are those of the file without
        # the section.
        for lines in ("- Desktop: on\n- Sound: off\n", "- Desktop: off\n", "- Sound: on\n", "", "<!-- - Desktop: on -->\n",
                      "- Desktop: talvez\n", f"- Desktop: {VALUE}\n- Sound: {VALUE}\n", "- Sound: \n"):
            with self.subTest(lines=lines):
                for text in (EXAMPLE, DEFAULTS_FILE, HEAD):
                    first = text.replace(f"{ts_schema.TITLE}\n", f"{ts_schema.TITLE}\n## Notifications\n{lines}", 1)
                    self.assertEqual(ts_parse.parse(f"{text}## Notifications\n{lines}".encode()), ts_parse.parse(text.encode()))
                    self.assertEqual(ts_parse.parse(first.encode()), ts_parse.parse(text.encode()))

        self.assertNotIn("Notifications", ts_schema.SECTIONS)
        self.assertFalse([setting for setting in VALUE_SETTINGS if setting.section == "Notifications" or setting.key.startswith("notify.")])

    def test_the_lines_of_the_retired_section_follow_the_rules_of_every_line(self) -> None:
        # #155 AC17: only the exact heading is tolerated, once, and a problem elsewhere still makes the file unusable.
        self.assert_found(f"{HEAD}## Notifications\n- Desktop: on\t\n", (6, Message.CHARACTERS))
        self.assert_found(f"{HEAD}## Notifications\n<!-- a -- b -->\n", (6, Message.COMMENT))
        self.assert_found(f"{HEAD}## Notifications\n## Notifications\n", (6, Message.DUPLICATE_SECTION))
        self.assert_found(f"{HEAD}## Notifications\u200b\n- Desktop: on\n", (5, Message.CHARACTERS), (6, Message.OUTSIDE))
        self.assert_found(f"{HEAD}{RETIRED}## Limits\n- Timeout: 0 minutes\n## Phases\n- Design: Gemini\n",
                          (9, Message.TIMEOUT), (11, Message.UNKNOWN_AI))
        self.assert_found(f"{HEAD}{RETIRED}## Tokens\n- Token: {VALUE}\n", (8, Message.SECTION), (9, Message.OUTSIDE))

    def test_any_other_line_of_the_retired_section_is_a_problem(self) -> None:
        # #155 AC17: only Desktop and Sound lines are tolerated there, so a line meant for another section (a project
        # forbidden by mistake below the retired heading) makes the file unusable instead of vanishing.
        for line in ("- [ ] `/srv/code/app`", "- [x] `/srv/code/app` origin `none`", "- [x] Claude", "- [ ] Desktop",
                     f"prose {VALUE}", "- Bell: 1", "- desktop: on", "Desktop: on", "- Desktop:on", "- Desktop", "- Timeout: 20 minutes"):
            self.assert_line("Notifications", line, Message.UNKNOWN_SETTING)

        self.assert_found(f"{HEAD}## Notifications\n- Desktop: on\n- [ ] `/srv/code/app`\n- Sound: off\n", (7, Message.UNKNOWN_SETTING))
        forbidden_by_mistake = EXAMPLE.replace("## Benchmark", "## Notifications\n- [ ] `/srv/code/app`\n\n## Benchmark")
        self.assertNotEqual(forbidden_by_mistake, EXAMPLE)
        self.assertEqual([message for _, message in found(forbidden_by_mistake)], [Message.UNKNOWN_SETTING])

    def test_the_retired_sections_of_a_file(self) -> None:
        self.assertEqual(ts_parse.retired_sections(f"{HEAD}{RETIRED}".encode()), ["Notifications"])
        self.assertEqual(ts_parse.retired_sections(f"{HEAD}## Notifications".encode()), ["Notifications"])

        for text in (HEAD, EXAMPLE, DEFAULTS_FILE, f"{HEAD}<!-- ## Notifications -->\n"):
            self.assertEqual(ts_parse.retired_sections(text.encode()), [], text)

    def test_path_lines(self) -> None:
        for section, label, key in (("Process metrics", "Local directory", "metrics.dir"), ("Benchmark", "Runs directory", "bench.runs-dir"),
                                    ("Benchmark", "Tasks directory", "bench.tasks-dir")):
            for path in ("/srv/a", "/srv/my dir/ação", "/a"):
                settings = ts_parse.parse(f"{HEAD}## {section}\n- {label}: `{path}`\n".encode())
                self.assertEqual(settings.value(key), path)

            for text in ("/srv/a", "`srv/a`", "`~/a`", "`$HOME/a`", "`/`", "`//srv/a`", "`/srv//a`", "`/srv/a/`", "`/srv/./a`",
                         "`/srv/../a`", "``", "`/srv/a` x", "`/a`, `/b`"):
                self.assert_line(section, f"- {label}: {text}", Message.SETTING_PATH)

            self.assert_found(f"{HEAD}## {section}\n- {label}: `/a`\n- {label}: `/a`\n", (7, Message.DUPLICATE_SETTING))

        for line in ("- Directory: `/a`", "- Runs directory: `/a`"):
            self.assert_line("Process metrics", line, Message.UNKNOWN_SETTING)

    def test_project_lines(self) -> None:
        self.assert_line("Projects", "- [x] `/srv/my code/ação` origin `git.example.com/group/sub/app`")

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
                for section, line in (("Projects", f"- [ ] `/srv/{character}a`"), ("Phases", f"- Design: Claude{character}"),
                                      ("Benchmark", f"- Runs directory: `/srv/{character}a`")):
                    self.assert_found(f"{HEAD}## {section}\n{line}\n", (6, Message.CHARACTERS))

                # A heading that is refused leaves no section for the lines below it.
                self.assert_found(f"{HEAD}## Phases{character}\n- Design: Claude\n", (5, Message.CHARACTERS), (6, Message.OUTSIDE))

    def test_every_problem_is_listed_in_line_order(self) -> None:
        self.assert_found(
            "# Toolkit settings v1\n## Phases\n- Design: Codex\n- Other: Claude\n## AIs\n- [x] Cursor\n- [x] Claude\n## Limits\n- Other: 1\n",
            (3, Message.UNTICKED_AI), (4, Message.UNKNOWN_PHASE), (6, Message.NO_ADAPTER), (9, Message.UNKNOWN_SETTING),
        )

    def test_a_refused_ai_gives_no_problem_to_the_lines_that_use_it(self) -> None:
        uses = "## Phases\n- Design: Codex\n## Second validation\n- [ ] Review: Claude\n"

        for lines, *problems in (("- [X] Codex\n- [x] Claude\n", (3, Message.AI_FORMAT)),
                                 ("- [x] Codex\n- [ ] Codex\n", (4, Message.DUPLICATE_AI)),
                                 ("- [x] Codex\t\n- [x] Claude\n", (3, Message.CHARACTERS)),
                                 ("- [x] Codx\n- [x] Claude\n", (3, Message.UNKNOWN_AI))):
            self.assert_found(f"# Toolkit settings v1\n## AIs\n{lines}\n{uses}", *problems, (9, Message.CAPABILITY))

        # A repeated section of the AIs, and a problem in another section.
        self.assert_found(f"# Toolkit settings v1\n## AIs\n- [x] Claude\n## AIs\n{uses}", (4, Message.DUPLICATE_SECTION), (8, Message.CAPABILITY))
        self.assert_found("# Toolkit settings v1\n## AIs\n## Limits\n- x\n## Phases\n- Design: Codex\n",
                          (4, Message.UNKNOWN_SETTING), (6, Message.UNTICKED_AI))

    def test_a_refused_heading_hides_the_unticked_ais(self) -> None:
        self.assert_found("# Toolkit settings v1\n## AIs \n## Phases\n- Design: Codex\n", (2, Message.SECTION))

    def test_a_refused_testing_line_gives_no_problem_to_the_new_tests(self) -> None:
        self.assert_found(HEAD + "## Second validation\n- [X] Testing: Codex\n- [x] Testing may write new tests\n",
                          (6, Message.SECOND_FORMAT))

    def test_a_file_with_carriage_returns_has_one_problem_per_line(self) -> None:
        lines = EXAMPLE.rstrip("\n").split("\n")
        self.assert_found("\r\n".join(lines) + "\r\n", (1, Message.TITLE),
                          *((number, Message.CHARACTERS) for number in range(2, len(lines) + 1)))

    def test_a_new_ai_or_setting_is_one_entry_of_the_schema(self) -> None:
        synthetic = KnownAI(frozenset({RUN_PHASE, SECOND_REVIEW}), ("turbo",), "synthetic")

        with mock.patch.dict(KNOWN_AIS, {"Synthetic": synthetic}):
            text = "# Toolkit settings v1\n## AIs\n- [x] Synthetic\n## Second validation\n"
            self.assert_found(text + "- [x] Review: Synthetic, model `m`, effort `turbo`\n")
            self.assert_found(text + "- [x] Testing: Synthetic\n", (5, Message.CAPABILITY))

        with mock.patch.object(ts_parse, "VALUE_SETTINGS", (*VALUE_SETTINGS, BELL)):
            self.assertEqual(ts_parse.parse(b"# Toolkit settings v1\n## Limits\n- Bell: off\n").values, {"synthetic.bell": False})

    def test_long_hostile_lines_are_checked_quickly(self) -> None:
        # The largest file allowed, in the shapes that make a backtracking expression slow.
        size = ts_schema.MAX_BYTES - 200
        # The runtime goes in sys.path, not in cwd: coverage records paths relative to cwd.
        script = (f"import sys\nsys.path.insert(0, {str(RUNTIME)!r})\nimport ts_parse, ts_schema\n"
                  "try: ts_parse.parse(sys.stdin.buffer.read())\nexcept ts_schema.SettingsError: pass")

        for section, prefix, unit in (("Phases", "- Design: ", "a"), ("Phases", "- Design: Claude, model `", "a"),
                                      ("Phases", "- Design: Claude", ", model `a`"), ("AIs", "- [x] ", " "), ("Phases", "", "- a: "),
                                      ("Projects", "- [x] `/", "a/"), ("Projects", "- [x] `/a` origin `", "a/"), ("Limits", "", "- [x] a\n"),
                                      ("Benchmark", "- Runs directory: `/", "a/"), ("AIs", "<!-- ", "a-"), ("AIs", "", "<!-- a -->")):
            with self.subTest(prefix=prefix, unit=unit):
                text = f"{HEAD}## {section}\n{prefix}{unit * (size // len(unit))}\n"
                result = subprocess.run([sys.executable, "-B", "-c", script], input=text.encode(), timeout=20, check=False)
                self.assertEqual(result.returncode, 0)


class ExampleFileTests(unittest.TestCase):
    """Criterion 7: config.example.md."""

    def comments(self) -> list[tuple[int, str]]:
        """The commented examples: every comment that starts like a setting."""
        lines = enumerate(DEFAULTS_FILE.split("\n"))

        return [(index, uncommented(line)) for index, line in lines if line.startswith("<!-- - ")]

    def with_ais_ticked(self) -> str:
        return DEFAULTS_FILE.replace("- [ ] Claude\n", "- [x] Claude\n").replace("- [ ] Codex\n", "- [x] Codex\n")

    def test_it_parses_to_the_defaults(self) -> None:
        settings = ts_parse.parse(DEFAULTS_FILE.encode())

        self.assertEqual(settings.ais, {"Claude": False, "Codex": False})
        self.assertEqual((settings.phases, settings.second, settings.may_write_tests, settings.projects), ({}, {}, False, []))

        for setting in VALUE_SETTINGS:
            self.assertEqual(settings.value(setting.key), setting.default, setting.key)
            self.assertEqual(setting.key in settings.values, setting.default is not None, setting.key)

    def test_every_setting_appears_active_or_commented(self) -> None:
        lines = [uncommented(line) if line.startswith("<!-- ") else line for line in DEFAULTS_FILE.split("\n")]
        text = "\n".join(lines)

        for name in KNOWN_AIS:
            self.assertRegex(text, rf"(?m)^- \[[ x]\] {name}$")

        for setting in VALUE_SETTINGS:
            self.assertRegex(text, rf"(?m)^## {setting.section}\n(?:.*\n)*?- {setting.label}: ", setting.key)

        for pattern in (r"- [A-Za-z]+: Claude, model `[^`]+`, effort `[^`]+`", r"- [A-Za-z]+: Claude$", r"- \[x\] Architecture: Codex",
                        r"- \[x\] Review: Codex",
                        r"- \[x\] Testing: Codex", rf"- \[ \] {ts_schema.MAY_WRITE_TESTS}", r"- \[x\] `/[^`]+` origin `[a-z.]+/[^`]+`",
                        r"- \[x\] `/[^`]+` origin `none`", r"- \[ \] `/[^`]+`$"):
            self.assertRegex(text, rf"(?m)^{pattern}")

        self.assertEqual(sorted({line for line in lines if line.startswith("## ")}), sorted(f"## {name}" for name in ts_schema.SECTIONS))

    def test_every_commented_example_is_valid_once_uncommented(self) -> None:
        lines = self.with_ais_ticked().split("\n")
        self.assertGreater(len(self.comments()), 10)

        for index, example in self.comments():
            with self.subTest(example=example):
                self.assertEqual(found("\n".join([*lines[:index], example, *lines[index + 1:]])), [])

        # And all of them together, which needs the new tests' line to come after a ticked Testing.
        everything = "\n".join(uncommented(line) if line.startswith("<!-- - ") else line for line in lines)
        self.assertEqual(found(everything), [])

    def test_the_examples_are_synthetic_and_hold_no_secret(self) -> None:
        self.assertNotRegex(DEFAULTS_FILE, r"(?i)token|key|password|secret|/home/|/Users/")
        self.assertTrue(DEFAULTS_FILE.startswith(f"{ts_schema.TITLE}\n"))
        self.assertTrue(DEFAULTS_FILE.endswith("\n"))
        self.assertLessEqual(len(DEFAULTS_FILE.encode()), ts_schema.MAX_BYTES)


def load_command(name: str = "toolkit_settings") -> object:
    """The command's module in this process: it refuses to load without the options and changes these for its own
    process. Its modules are loaded again, by its own finder; patch.dict restores the ones of the other tests."""
    current = {flag: getattr(sys.flags, flag) for flag in dir(sys.flags) if isinstance(getattr(sys.flags, flag), int)}
    flags = SimpleNamespace(**{**current, "isolated": 1, "no_site": 1})
    finders = [*sys.meta_path]

    with mock.patch.object(sys, "flags", flags), mock.patch.object(sys, "pycache_prefix", None), \
            mock.patch.object(sys, "meta_path", finders), mock.patch.dict(sys.modules):
        for module in ("ts_schema", "ts_read", "ts_parse", "toolkit_settings", "second_ai"):
            sys.modules.pop(module, None)

        return importlib.import_module(name)


class CommandTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="toolkit-settings-test-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp)
        self.home = self.tmp / "home dir"
        self.home.mkdir()
        self.project = self.tmp / "project"
        self.project.mkdir()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.settings = self.home / SETTINGS
        self.command = load_command()

    def write(self, content: str | bytes = EXAMPLE, mode: int = 0o600) -> None:
        self.settings.parent.mkdir(parents=True, exist_ok=True)
        self.settings.parent.chmod(0o755)
        self.settings.write_bytes(content.encode() if isinstance(content, str) else content)
        self.settings.chmod(mode)

    def main(self, *arguments: str, home: str | None = "", **environment: str) -> tuple[int, str, str]:
        """The command with <environment> as the whole environment, HOME the temporary home unless given, and
        <home> the temporary home unless given (None: the user's own, from the user database)."""
        environment = {"HOME": str(self.home), "PATH": str(self.bin), **environment}
        output = io.TextIOWrapper(io.BytesIO(), encoding="utf-8", newline="")
        errors = io.StringIO()

        with mock.patch.dict(os.environ, {name: value for name, value in environment.items() if value is not None}, clear=True), \
                contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
            status = self.command.main(list(arguments), str(self.home) if home == "" else home)
            output.flush()

        return status, output.buffer.getvalue().decode(), errors.getvalue()

    def check(self, status: int, **environment: str) -> str:
        result = self.main("check", **environment)
        self.assertEqual((result[0], result[2]), (status, ""), result[1])

        return result[1]

    def assert_refused(self, message: Message, **environment: str) -> None:
        self.assertEqual(self.check(1, **environment), f"{NOT_USED}\nfile: {message.value}\n")

    def run_cli(self, *arguments: str, script: Path = RUNTIME / "toolkit_settings.py", **environment: str) -> subprocess.CompletedProcess:
        """The real command in a subprocess. Its HOME is the temporary one, never the user's: every result that would
        read a file is the refusal of that HOME."""
        env = {"PATH": str(self.bin), "HOME": str(self.home), "LC_ALL": "C.UTF-8", **environment}

        return subprocess.run(
            [sys.executable, *OPTIONS, str(script), *arguments],
            env={name: value for name, value in env.items() if value is not None}, cwd=self.project, capture_output=True,
            encoding="utf-8", timeout=30, check=False,
        )


class CheckTests(CommandTestCase):
    """Criteria 2 and 3, on the command."""

    def test_valid_file_prints_the_settings_in_effect(self) -> None:
        self.write()

        self.assertEqual(self.check(0), f"""\
{SHOWN}: valid
The second validations of Architecture, Review and Testing, another AI for the Review and Architecture phases
when Claude conducts, and a phase's model and effort when Claude or Codex conducts, change a session; another
AI for the other phases, or for any phase with Codex conducting, is not supported yet,
the process metrics take their local directory from it, and the benchmark does not read it yet.

AIs:
- Claude: on (executable not found)
- Codex: on (executable not found)
- Cursor: off
- Antigravity: off

Phases (the principal AI is the one that conducts the session):
- Analysis: the principal AI
- Architecture: Claude, model opus, effort medium (applied when Claude conducts; with another AI conducting, the main agent asks first)
- Design: the principal AI
- Implementation: Claude (runs only when this AI conducts; with another AI conducting, not supported yet)
- Review: Claude, effort auto (applied when Claude conducts; the effort follows the task's estimate; with another AI conducting, the main agent asks first)
- Testing: the principal AI

Second validation:
- Architecture: Codex, effort high (runs when another AI conducts, in an allowed project)
- Review: Codex, model gpt-6.2-astra, effort medium (runs when another AI conducts, in an allowed project)
- Testing: Codex (runs when another AI conducts, in an allowed project)
- Testing may write new tests: no

Limits of the second validation:
- Timeout: 20 minutes

Projects of the second validation (a project that is not listed is not allowed):
- allowed: `/srv/code/app` origin `github.com/acme/app`
- allowed: `/srv/code/no-remote` origin `none`
- forbidden: `/srv/code/client-app`

Process metrics:
- Local directory: `/srv/process-metrics`

Benchmark:
- Runs directory: `/srv/benchmark/runs`
- Tasks directory: `/srv/benchmark/tasks`

For the last two sections, an environment variable that is set and not empty wins over the file (see get).
""")

    def test_a_file_with_the_retired_section_is_valid_with_a_notice(self) -> None:
        # #155 AC15, AC18: the settings in effect of the file without the section, after a notice that repeats nothing of
        # the file, and neither check nor get changes the file.
        self.write()
        expected = self.check(0)

        for text in (EXAMPLE + RETIRED, EXAMPLE.replace("## Benchmark", f"{RETIRED}## Benchmark"),
                     f"{EXAMPLE}## Notifications\n- Desktop: {VALUE}\n- Sound: {VALUE}\n", f"{EXAMPLE}## Notifications\n"):
            with self.subTest(text=text[-50:]):
                self.write(text)
                before = (self.settings.read_bytes(), self.settings.stat().st_mode, self.settings.stat().st_mtime_ns)
                output = self.check(0)

                self.assertEqual(output, RETIRED_NOTICE + expected)
                self.assertNotIn(VALUE, output)
                self.main("get", "metrics.dir")
                self.assertEqual((self.settings.read_bytes(), self.settings.stat().st_mode, self.settings.stat().st_mtime_ns), before)

        # After the notice that others can read the file.
        self.write(EXAMPLE + RETIRED, 0o644)
        self.assertTrue(self.check(0).startswith(f"notice: others can read {SHOWN}; run chmod 600 on it to keep its paths private\n"
                                                 f"{RETIRED_NOTICE}{SHOWN}: valid\n"))

    def test_a_file_with_the_retired_section_and_a_problem_is_not_used(self) -> None:
        # #155 AC17
        for text in (EXAMPLE.replace("- Timeout: 20 minutes", "- Timeout: 0 minutes") + RETIRED, EXAMPLE + RETIRED + RETIRED,
                     f"{EXAMPLE}{RETIRED}## Notification\n", f"{EXAMPLE}{RETIRED}- [ ] `/srv/code/{VALUE}`\n",
                     f"{EXAMPLE}{RETIRED}- [x] {VALUE}\n", f"{EXAMPLE}{RETIRED}{VALUE} prose\n"):
            with self.subTest(text=text[-50:]):
                self.write(text)
                output = self.check(1)

                self.assertTrue(output.startswith(f"{NOT_USED}\nline "), output)
                self.assertNotIn("notice:", output)
                self.assertNotIn(VALUE, output)

    def test_the_retired_section_changes_nothing_that_get_prints(self) -> None:
        # #155 AC16
        for text in (EXAMPLE, HEAD, DEFAULTS_FILE, EXAMPLE.replace("- Timeout: 20 minutes", "- Timeout: 0 minutes")):
            for name in GET_DEFAULTS:
                with self.subTest(text=text[:40], name=name):
                    self.write(text)
                    expected = self.main("get", name)
                    self.write(text + RETIRED)
                    self.assertEqual(self.main("get", name), expected)

    def test_the_old_notification_variables_change_nothing(self) -> None:
        # #155 AC19: they are ignored, whatever their value.
        for content in (EXAMPLE, EXAMPLE + RETIRED, HEAD, "invalid", None):
            if content is None:
                self.settings.unlink()
            else:
                self.write(content)

            for arguments in (("check",), *(("get", name) for name in GET_DEFAULTS)):
                expected = self.main(*arguments)

                for environment in ({"IFDEV_AGENT_NOTIFY": "0"}, {"IFDEV_AGENT_SOUND": "1"}, {"IFDEV_AGENT_NOTIFY": "", "IFDEV_AGENT_SOUND": ""},
                                    {"IFDEV_AGENT_NOTIFY": VALUE, "IFDEV_AGENT_SOUND": "2"}):
                    with self.subTest(content=content and content[:20], arguments=arguments, environment=environment):
                        self.assertEqual(self.main(*arguments, **environment), expected)

    def test_a_ticked_architecture_line_runs_and_an_unticked_one_is_off(self) -> None:
        # #124 AC1
        self.write(HEAD + "## Second validation\n- [x] Architecture: Codex\n")

        self.assertIn("\n- Architecture: Codex (runs when another AI conducts, in an allowed project)\n- Review: off\n", self.check(0))
        self.write(HEAD + "## Second validation\n- [ ] Architecture: Codex\n")
        self.assertIn("\nSecond validation:\n- Architecture: off\n- Review: off\n", self.check(0))

    def test_a_refused_architecture_line_repeats_no_value(self) -> None:
        # #124 AC2
        self.write(HEAD + "## Second validation\n- [x] Architecture: Claude, model `synthetic-value-7f3a`\n- [x] Design: Codex\n")
        output = self.check(1)

        self.assertIn("line 6: this AI cannot be used in this line\n", output)
        self.assertIn("line 7: only Architecture, Review and Testing have a second validation\n", output)
        self.assertNotIn("synthetic-value-7f3a", output)

    def test_defaults_and_switched_off_lines(self) -> None:
        self.write(HEAD + "## Second validation\n- [ ] Review: Codex\n")

        output = self.check(0)

        for line in ("- Review: off", "- Testing: off", "- Testing may write new tests: no", "- Timeout: 20 minutes (default)", "- none",
                     "- Local directory: not set", "- Runs directory: not set"):
            self.assertIn(f"\n{line}\n", output)

        self.assertEqual(output.count("the principal AI\n"), len(ts_schema.PHASES))

    def test_everything_that_is_not_executed_yet_says_so(self) -> None:
        phases = "".join(f"- {phase}: Codex, effort `low`\n" for phase in ts_schema.PHASES)
        self.write(f"{HEAD}## Phases\n{phases}## Second validation\n- [x] Testing: Codex\n- [x] Testing may write new tests\n")

        output = self.check(0)

        # #113: Review and Architecture naming Codex run when Claude conducts (test_second_ai_phase_runs.py); #136: a
        # Codex line with a model or an effort applies when Codex conducts (test_second_ai_phases.py).
        for line in (f"- {phase}: Codex, effort low" for phase in ts_schema.PHASES if phase not in ("Architecture", "Review")):
            self.assertIn(f"\n{line} (applied when Codex conducts; with another AI conducting, the main agent asks first)\n",
                          output)

        # #111 AC1: the second validation of Testing runs, and so do the tests it proposes (slice S2).
        self.assertIn("\n- Testing: Codex (runs when another AI conducts, in an allowed project)\n", output)
        self.assertIn("\n- Testing may write new tests: yes\n", output)
        self.assertNotIn("new tests: yes (", output)

    def test_the_new_tests_line_without_testing_is_still_refused(self) -> None:
        # #111 AC1
        self.write(f"{HEAD}## Second validation\n- [ ] Testing: Codex\n- [x] Testing may write new tests\n")

        self.assertIn("line 7: new tests are ticked without a ticked second validation of Testing\n", self.check(1))

    def test_without_the_file_it_says_so_and_succeeds(self) -> None:
        expected = (f"{SHOWN}: no file, so every setting has its default; rerun the installer to create it.\n"
                    "The principal AI, the one that conducts the session, runs every phase, and there is no second validation.\n")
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
        previous = os.getcwd()
        os.chdir(self.project)
        self.addCleanup(os.chdir, previous)

        for path in ("", ".", f":{self.bin}", "./"):
            self.assertIn("- Codex: on (executable not found)\n", self.check(0, PATH=path))

    def test_problems_are_listed_by_line_without_any_value(self) -> None:
        lines = ["# Toolkit settings v1", "## AIs", f"- [x] {VALUE}", "## Phases", f"- {VALUE}: Claude", f"- Design: Claude, model `-{VALUE}`",
                 f"- Review: Claude, effort `{VALUE}`", f"- Testing: {VALUE}", f"- Analysis: Claude, {VALUE}", "## Second validation",
                 f"- [x] {VALUE}: Codex", f"- [x] Review {VALUE}", "## Limits", f"- {VALUE}: 1", f"- Timeout: {VALUE} minutes", "## Projects",
                 f"- [ ] `{VALUE}`", f"- [x] `/srv/a` origin `{VALUE}`", f"- {VALUE}",
                 "## Benchmark", f"- Runs directory: `{VALUE}`", f"- {VALUE}: `/a`", f"<!-- {VALUE} -- -->", f"## {VALUE}", f"api_key: {VALUE}"]
        self.write("\n".join(lines))

        output = self.check(1)

        self.assertNotIn(VALUE, output)
        self.assertTrue(output.startswith(f"{NOT_USED}\n"), output)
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
        for arguments in ((), (VALUE,), ("check", VALUE), ("--" + VALUE,), ("get",), ("get", VALUE), ("get", "limits.timeout"),
                          ("get", "metrics.dir", VALUE), ("get", "Metrics.dir"), ("get", "notify.desktop"), ("get", "notify.sound"),
                          ("plan",), ("run",), ("check", "--help")):
            status, output, errors = self.main(*arguments)

            self.assertEqual((status, output), (2, ""), arguments)
            self.assertIn("Usage: toolkit_settings.py check", errors)
            self.assertNotIn(VALUE, errors)

        for arguments in (("--help",), ("-h",)):
            status, output, errors = self.main(*arguments)

            self.assertEqual((status, errors), (0, ""))
            self.assertIn("get <name>", output)

            for name in GET_DEFAULTS:
                self.assertIn(name, output)

            # #155 AC14
            self.assertNotIn("notify", output)

    def test_run_turns_a_closed_output_into_a_usage_error(self) -> None:
        output = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")

        with mock.patch.object(sys, "stdout", output), mock.patch.object(sys, "argv", ["toolkit_settings.py", "--help"]):
            self.assertEqual(self.command.run(), 0)

        with mock.patch.object(sys, "stdout", None), contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.command.run(), 2)

    def test_the_check_writes_nothing(self) -> None:
        self.write()
        before = {path: path.stat().st_mtime_ns for path in self.tmp.rglob("*")}
        self.check(0)
        self.main("get", "metrics.dir")
        self.assertEqual({path: path.stat().st_mtime_ns for path in self.tmp.rglob("*")}, before)


class HomeTests(CommandTestCase):
    """Criterion 4: the home directory comes from the effective user, and a HOME that differs reads nothing."""

    def own(self, directory: str | None) -> mock._patch:
        entry = {"return_value": SimpleNamespace(pw_dir=directory)} if directory is not None else {"side_effect": KeyError}

        return mock.patch.object(pwd, "getpwuid", **entry)

    def test_the_home_is_the_effective_users_own(self) -> None:
        self.write()
        link = self.tmp / "link"
        os.symlink(self.home, link)

        for variable in (str(self.home), str(link), f"{self.home}/", None):
            with self.subTest(variable=variable), self.own(str(self.home)) as getpwuid:
                self.assertTrue(self.main("check", home=None, HOME=variable)[1].startswith(f"{SHOWN}: valid\n"))
                self.assertEqual(self.main("get", "metrics.dir", home=None, HOME=variable)[:2], (0, "/srv/process-metrics\n"))
                getpwuid.assert_called_with(os.geteuid())

    def test_a_home_variable_that_differs_reads_nothing(self) -> None:
        self.write()
        other = self.tmp / "other"
        shutil.copytree(self.home, other)
        expected = f"{NOT_USED}\nfile: {Message.HOME_VARIABLE.value}\n"

        for variable in (str(other), str(self.project), "", "relative", "~", "/"):
            for home in (None, str(self.home)):
                with self.subTest(variable=variable, home=home), self.own(str(self.home)), \
                        mock.patch.object(self.command, "read_file", side_effect=AssertionError("read")) as read:
                    self.assertEqual(self.main("check", home=home, HOME=variable), (1, expected, ""))

                    for name in GET_DEFAULTS:
                        # Even when the variable would decide.
                        self.assertEqual(self.main("get", name, home=home, HOME=variable, **{VARIABLES[name]: GET_VARIABLES[name]}),
                                         (1, "", expected))

                    read.assert_not_called()

    def test_an_unknown_or_relative_home_of_the_user_reads_nothing(self) -> None:
        expected = f"{NOT_USED}\nfile: {Message.HOME.value}\n"

        for directory in (None, "", "relative", "~"):
            with self.subTest(directory=directory), self.own(directory):
                self.assertEqual(self.main("check", home=None, HOME=None), (1, expected, ""))
                self.assertEqual(self.main("get", "metrics.dir", home=None, HOME=None), (1, "", expected))

        self.assertEqual(self.main("check", home="relative", HOME=None), (1, expected, ""))

    def test_the_real_command_refuses_a_home_that_is_not_the_users(self) -> None:
        self.write()

        for arguments in (("check",), ("get", "metrics.dir")):
            result = self.run_cli(*arguments, PROCESS_METRICS_DIR="/var/metrics")
            message = f"{NOT_USED}\nfile: {Message.HOME_VARIABLE.value}\n"

            self.assertEqual((result.returncode, result.stdout + result.stderr), (1, message), arguments)

    def test_the_real_command_reads_no_file_when_the_variable_decides(self) -> None:
        for name, value in GET_VARIABLES.items():
            result = self.run_cli("get", name, HOME=None, **{VARIABLES[name]: value})

            self.assertEqual((result.returncode, result.stdout, result.stderr), (0, f"{value}\n", ""))

    def test_nothing_in_argv_or_the_environment_selects_another_home(self) -> None:
        source = (RUNTIME / "toolkit_settings.py").read_text(encoding="utf-8")

        self.assertNotRegex(source, r"--home|XDG_|USERPROFILE")
        self.assertEqual(sorted(set(re.findall(r"environ\S*\(\"(\w+)\"", source))), ["HOME", "PATH"])


class GetTests(CommandTestCase):
    """Criterion 5: the exit statuses of get for each name."""

    def get(self, name: str, **environment: str) -> tuple[int, str, str]:
        return self.main("get", name, **environment)

    def test_a_variable_that_is_set_and_not_empty_decides_without_reading_the_file(self) -> None:
        for content in (EXAMPLE, "invalid", None):
            if content is None:
                self.settings.unlink()
            else:
                self.write(content)

            for name, value in GET_VARIABLES.items():
                with self.subTest(name=name, content=content and content[:7]), \
                        mock.patch.object(self.command, "read_file", side_effect=AssertionError("read")):
                    self.assertEqual(self.get(name, **{VARIABLES[name]: value}), (0, f"{value}\n", ""))

    def test_an_empty_variable_is_absent(self) -> None:
        self.write()

        for name, expected in GET_EXAMPLE.items():
            self.assertEqual(self.get(name, **{VARIABLES[name]: ""}), (0, f"{expected}\n", ""), name)

    def test_an_invalid_variable_is_an_error_without_its_value(self) -> None:
        self.write()
        invalid = (VALUE, f"~/{VALUE}", f"/{VALUE}/", f"/a/../{VALUE}", f"//{VALUE}", "/", f"/{VALUE}\n", f"/{VALUE}\t", f"/{VALUE}\u200b",
                   f"/{VALUE}\udcff")

        for name, variable in VARIABLES.items():
            self.assertEqual(ts_schema.BY_KEY[name].kind, ts_schema.PATH, name)

            for value in invalid:
                with self.subTest(name=name, value=ascii(value)):
                    self.assertEqual(self.get(name, **{variable: value}), (1, "", f"error: {variable} must be an absolute and normalized path\n"))

    def test_a_switch_variable_is_0_or_1_and_otherwise_an_error_without_its_value(self) -> None:
        # A synthetic setting: no setting of the schema is a switch since the notifications were removed (#155).
        with mock.patch.dict(self.command.BY_KEY, {BELL.key: BELL}), \
                mock.patch.object(self.command, "GET_NAMES", (*self.command.GET_NAMES, BELL.key)):
            self.assertEqual(self.get(BELL.key), (0, "on\n", ""))

            for value, shown in (("1", "on\n"), ("0", "off\n"), ("", "on\n")):
                self.assertEqual(self.get(BELL.key, SYNTHETIC_BELL=value), (0, shown, ""), value)

            for value in ("2", "on", "true", "01", " 1", "1\n", VALUE):
                with self.subTest(value=ascii(value)):
                    self.assertEqual(self.get(BELL.key, SYNTHETIC_BELL=value), (1, "", "error: SYNTHETIC_BELL must be 0 or 1\n"))

    def test_without_a_file_a_path_is_not_set(self) -> None:
        for name, expected in GET_DEFAULTS.items():
            self.assertEqual(self.get(name), (0, f"{expected}\n", "") if expected else (3, "", ""), name)

        self.write(HEAD)

        for name, expected in GET_DEFAULTS.items():
            self.assertEqual(self.get(name), (0, f"{expected}\n", "") if expected else (3, "", ""), name)

    def test_the_file_decides_without_a_variable(self) -> None:
        self.write()

        for name, expected in GET_EXAMPLE.items():
            self.assertEqual(self.get(name), (0, f"{expected}\n", ""), name)

    def test_an_invalid_file_is_an_error_without_its_values(self) -> None:
        self.write(EXAMPLE + f"- [ ] {VALUE}\n")

        for name in GET_DEFAULTS:
            status, output, errors = self.get(name)

            self.assertEqual((status, output), (1, ""), name)
            self.assertTrue(errors.startswith(f"{NOT_USED}\nline "), errors)
            self.assertNotIn(VALUE, errors)

    def test_an_unsafe_file_is_an_error(self) -> None:
        self.write()
        self.settings.chmod(0o666)

        for name in GET_DEFAULTS:
            self.assertEqual(self.get(name), (1, "", f"{NOT_USED}\nfile: {Message.WRITABLE.value}\n"), name)

    def test_a_path_is_printed_as_it_is_whatever_the_terminal(self) -> None:
        path = "/srv/日本/ação b"
        self.write(f"{HEAD}## Benchmark\n- Runs directory: `{path}`\n")

        result = subprocess.run(
            [sys.executable, *OPTIONS, "-X", "utf8=0", "-c",
             f"import sys; sys.argv = ['x', 'get', 'bench.runs-dir']; sys.path.insert(0, {str(RUNTIME)!r}); import toolkit_settings; "
             f"sys.exit(toolkit_settings.run(lambda arguments: toolkit_settings.main(arguments, {str(self.home)!r})))"],
            env={"HOME": str(self.home), "LC_ALL": "POSIX"}, capture_output=True, timeout=30, check=False,
        )

        self.assertEqual((result.returncode, result.stdout, result.stderr), (0, f"{path}\n".encode(), b""))


class IsolationTests(CommandTestCase):
    """Criterion 1: the standard library only, and nothing of a project or of a cache takes the place of the code."""

    def test_the_modules_import_only_the_standard_library_and_never_the_second_ai(self) -> None:
        allowed = {"__future__", "collections.abc", "enum", "errno", "importlib.machinery", "importlib.util", "os", "posixpath", "pwd", "re",
                   "shutil", "stat", "sys", "typing", "ts_schema", "ts_read", "ts_parse"}

        self.assertEqual(sorted(path.name for path in RUNTIME.glob("*.py")),
                         ["toolkit_settings.py", "ts_parse.py", "ts_read.py", "ts_schema.py"])

        for path in sorted(RUNTIME.glob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"))

            for node in ast.walk(tree):
                names = [alias.name for alias in node.names] if isinstance(node, ast.Import) else []
                names += [node.module] if isinstance(node, ast.ImportFrom) else []
                self.assertLessEqual({*names}, allowed, path.name)

                if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name) and node.value.id == "os":
                    self.assertNotRegex(node.attr, r"^(system|popen|exec|spawn|posix_spawn|fork|startfile)", path.name)

        self.assertNotRegex(" ".join(path.read_text(encoding="utf-8") for path in RUNTIME.glob("*.py")), r"second_ai|sa_config|sa_registry")

    def test_the_options_are_required(self) -> None:
        for options in ((), ("-I", "-B"), ("-S", "-B"), ("-B",), ("-E", "-s", "-S")):
            for arguments in (("check",), ("--help",), ("get", "metrics.dir")):
                result = subprocess.run(
                    [sys.executable, *options, str(RUNTIME / "toolkit_settings.py"), *arguments],
                    env={"HOME": str(self.home), "PYTHONDONTWRITEBYTECODE": "1"}, capture_output=True, encoding="utf-8", timeout=30, check=False,
                )

                self.assertEqual(
                    (result.returncode, result.stdout, result.stderr), (2, "", "error: run this command as python3 -I -S -B\n"), options
                )

    def test_nothing_is_imported_before_the_options_are_required(self) -> None:
        (self.project / "__future__.py").write_text("raise SystemExit('planted code ran')\n")

        for options in ((), ("-S", "-B")):
            result = subprocess.run(
                [sys.executable, *options, str(RUNTIME / "toolkit_settings.py"), "check"],
                env={"HOME": str(self.home), "PYTHONPATH": str(self.project), "PYTHONDONTWRITEBYTECODE": "1"},
                cwd=self.project, capture_output=True, encoding="utf-8", timeout=30, check=False,
            )

            self.assertEqual((result.returncode, result.stdout, result.stderr), (2, "", "error: run this command as python3 -I -S -B\n"), options)

    def expected(self) -> tuple[int, str, str]:
        """The result of the real command here: the refusal of the temporary HOME, after every module was loaded."""
        return 1, f"{NOT_USED}\nfile: {Message.HOME_VARIABLE.value}\n", ""

    def test_the_startup_files_of_a_virtual_environment_do_not_run(self) -> None:
        environment = self.tmp / "venv"
        venv.create(environment, with_pip=False, symlinks=True)
        packages = next(environment.glob("lib/python*/site-packages"))
        marker = self.tmp / "started"
        (packages / "planted.pth").write_text(f"import pathlib; pathlib.Path({str(marker)!r}).touch()\n")
        command = [str(environment / "bin/python3"), "-I", "-B", str(RUNTIME / "toolkit_settings.py"), "check"]
        env = {"HOME": str(self.home), "PATH": str(self.bin), "LC_ALL": "C.UTF-8"}

        # Without -S the planted file does run, and the command refuses to continue.
        result = subprocess.run(command, env=env, capture_output=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual(result.returncode, 2)
        self.assertTrue(marker.exists())
        marker.unlink()

        result = subprocess.run([command[0], "-S", *command[1:]], env=env, capture_output=True, encoding="utf-8", timeout=30, check=False)
        self.assertEqual((result.returncode, result.stdout, result.stderr), self.expected())
        self.assertFalse(marker.exists())

    def planted_copy(self) -> tuple[Path, Path]:
        """A copy of the runtime to plant files in, and a file to plant."""
        copy = Path(tempfile.mkdtemp(dir=self.tmp)) / "settings"
        shutil.copytree(RUNTIME, copy, ignore=shutil.ignore_patterns("__pycache__"))
        planted = copy.parent / "planted.py"
        planted.write_text("raise SystemExit('planted code ran')\n")

        return copy, planted

    def compile_planted(self, planted: Path, target: Path) -> None:
        py_compile.compile(str(planted), str(target), invalidation_mode=py_compile.PycInvalidationMode.UNCHECKED_HASH)

    def assert_planted_code_does_not_run(self, copy: Path) -> None:
        """The copy, run through a link as it is installed, gives the result of the original."""
        link = copy.parent / "link"
        os.symlink(copy, link)
        result = self.run_cli("check", script=link / "toolkit_settings.py")

        self.assertEqual((result.returncode, result.stdout, result.stderr), self.expected())

    def test_a_planted_cache_or_standard_module_next_to_the_runtime_does_not_run(self) -> None:
        copy, planted = self.planted_copy()

        for name in ("ts_schema", "ts_read", "ts_parse"):
            self.compile_planted(planted, copy / "__pycache__" / f"{name}.{sys.implementation.cache_tag}.pyc")

        for name in ("typing.py", "enum.py", "pwd.py", "shutil.py", "errno.py"):
            shutil.copy(planted, copy / name)

        (self.project / "ts_read.py").write_text(planted.read_text())
        self.assert_planted_code_does_not_run(copy)

    def test_a_planted_package_or_extension_module_does_not_replace_a_module(self) -> None:
        for name in ("ts_schema", "ts_read", "ts_parse"):
            for file in ("__init__.py", "__init__.pyc", *importlib.machinery.EXTENSION_SUFFIXES):
                with self.subTest(name=name, file=file):
                    copy, planted = self.planted_copy()

                    if file.startswith("__init__"):
                        (copy / name).mkdir()

                    target = copy / name / file if file.startswith("__init__") else copy / f"{name}{file}"

                    if file == "__init__.pyc":
                        self.compile_planted(planted, target)
                    else:
                        # An extension module that is not a real library: an attempt to load it fails.
                        shutil.copy(planted, target)

                    self.assert_planted_code_does_not_run(copy)

    def test_an_output_that_cannot_be_written_is_neither_a_result_nor_a_traceback(self) -> None:
        # /dev/full exists only on Linux.
        full = [">/dev/full"] if Path("/dev/full").exists() else []
        # check refuses the temporary HOME on its output; get, without HOME, prints the variable's value.
        runs = ((("check",), {"HOME": str(self.home)}), (("get", "metrics.dir"), {"PROCESS_METRICS_DIR": "/var/metrics"}))

        for redirection in (">&-", *full):
            for arguments, environment in runs:
                with self.subTest(redirection=redirection, arguments=arguments):
                    result = subprocess.run(
                        ["/bin/sh", "-c", f'exec "$@" {redirection}', "sh", sys.executable, *OPTIONS, str(RUNTIME / "toolkit_settings.py"),
                         *arguments],
                        env=environment, capture_output=True, encoding="utf-8", timeout=30, check=False,
                    )

                    self.assertEqual((result.returncode, result.stderr), (2, "error: the output cannot be written\n"))


class FileSafetyTests(CommandTestCase):
    """Criterion 6: the directory and the file are opened without following a link and checked on the descriptor."""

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

    def test_a_file_that_others_can_read_gives_a_notice_and_not_a_refusal(self) -> None:
        notice = f"notice: others can read {SHOWN}; run chmod 600 on it to keep its paths private\n"

        for mode in (0o640, 0o604, 0o644):
            for content, status, first in ((EXAMPLE, 0, f"{SHOWN}: valid\n"), ("invalid", 1, f"{NOT_USED}\n")):
                with self.subTest(mode=oct(mode), status=status):
                    self.write(content, mode)
                    output = self.check(status)

                    self.assertTrue(output.startswith(notice + first), output)
                    # get prints one line, without the notice.
                    self.assertEqual(self.main("get", "metrics.dir")[1], "/srv/process-metrics\n" if status == 0 else "")

        for mode in (0o600, 0o400):
            self.write(EXAMPLE, mode)
            self.assertNotIn("notice:", self.check(0))

    def test_a_file_that_others_can_write_is_refused(self) -> None:
        self.write()

        for mode, refused in ((0o600, False), (0o644, False), (0o400, False), (0o664, True), (0o646, True), (0o666, True), (0o620, True)):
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

        with mock.patch.object(ts_read.os, "geteuid", return_value=mine + 1), self.assertRaises(SettingsError) as directory:
            ts_read.read_file(str(self.home))

        # The directory is mine and the file is not.
        with mock.patch.object(ts_read.os, "geteuid", side_effect=[mine, mine + 1]), self.assertRaises(SettingsError) as file:
            ts_read.read_file(str(self.home))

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
        for content in (b"# Toolkit settings v1\n## AIs\n- [x] \xff\n", EXAMPLE.encode("utf-16"), b"\xed\xa0\x80", b"\xef\xbb\xbf" + HEAD.encode()):
            self.write(content)

            if content.startswith(b"\xef\xbb\xbf"):
                # A byte order mark is valid UTF-8, and an invisible character of the first line.
                self.assertEqual(self.check(1), f"{NOT_USED}\nline 1: {Message.TITLE.value}\nline 1: {Message.CHARACTERS.value}\n")
            else:
                self.assert_refused(Message.NOT_UTF8)

    def test_the_size_limit(self) -> None:
        padding = ts_schema.MAX_BYTES - len(HEAD)
        self.write(HEAD + "\n" * padding)
        self.check(0)
        self.write(HEAD + "\n" * (padding + 1))
        self.assert_refused(Message.TOO_LARGE)

    def test_a_file_replaced_after_it_was_opened_is_not_read(self) -> None:
        self.write(HEAD)
        real_open = os.open

        def open_then_replace(path: str, *arguments: int, **options: int) -> int:
            handle = real_open(path, *arguments, **options)

            if path == ts_schema.FILE_NAME:
                self.settings.unlink()
                os.symlink("/dev/null", self.settings)

            return handle

        with mock.patch.object(ts_read.os, "open", side_effect=open_then_replace):
            self.assertEqual(ts_read.read_file(str(self.home)), HEAD.encode())

    def test_nothing_of_the_project_or_of_its_environment_changes_the_settings(self) -> None:
        self.write()
        expected = self.check(0)
        other = HEAD + "## Projects\n- [x] `/srv/planted` origin `none`\n"

        for rel in ("config.md", SETTINGS, ".claude/config.md", "AGENTS.md", "CLAUDE.md", "xdg/ifdev-agent-team/config.md"):
            path = self.project / rel
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(other)

        previous = os.getcwd()
        os.chdir(self.project)
        self.addCleanup(os.chdir, previous)

        self.assertEqual(expected, self.check(
            0, XDG_CONFIG_HOME=str(self.project / "xdg"), PWD=str(self.project), USERPROFILE=str(self.project),
            IFDEV_AGENT_TEAM_CONFIG=str(self.project / "config.md"), TOOLKIT_SETTINGS=str(self.project / "config.md"),
            PROCESS_METRICS_DIR="/var/elsewhere", IFDEV_AGENT_NOTIFY="1", IFDEV_AGENT_SOUND="0", BENCH_RUNS_DIR="/var/elsewhere",
        ))


class DocumentationTests(unittest.TestCase):
    """Criteria 3, 11 and 12."""

    def test_every_message_setting_and_effort_is_documented(self) -> None:
        for message in Message:
            self.assertIn(f"| {message.value} |", DOCUMENTATION, message.name)

        # An enum member with the text of another one would silently be an alias.
        self.assertEqual(len(Message), len(Message.__members__))

        for name, ai in KNOWN_AIS.items():
            efforts = ", ".join(f"`{effort}`" for effort in ai.efforts) or "none"
            self.assertRegex(DOCUMENTATION, rf"(?m)^\| {name} \| .* \| {efforts} \|$")

        for setting in VALUE_SETTINGS:
            if setting.variable:
                self.assertRegex(DOCUMENTATION, rf"(?m)^\| {setting.section} \| .*`{setting.key}` \| `{setting.variable}`", setting.key)

    def test_the_documented_example_is_valid(self) -> None:
        self.assertEqual(found(EXAMPLE), [])

    def test_the_documentation_is_linked_and_names_the_commands(self) -> None:
        for rel in ("README.md", "docs/customization.md", "docs/installation.md", "docs/development.md"):
            self.assertIn("second-ai.md", (REPO_ROOT / rel).read_text(encoding="utf-8"), rel)

        self.assertIn("decisions/0009-toolkit-settings.md", DOCUMENTATION)
        self.assertIn('python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/settings/toolkit_settings.py" check', DOCUMENTATION)
        self.assertIn('python3 -I -S -B "$HOME/.local/share/ifdev-agent-team/settings/toolkit_settings.py" get metrics.dir', DOCUMENTATION)
        self.assertIn("config.example.md", DOCUMENTATION)

    def test_the_installed_instructions_forbid_agents_to_change_the_file(self) -> None:
        line = ("- Never edit, append to, replace, move, delete or change the permissions of the toolkit settings file "
                "(`~/.config/ifdev-agent-team/config.md`) or its directory, and never tick projects in it: only the user changes "
                "it, by hand (the installer only creates it when absent).")

        for rel in ("core/instructions.md", "dist/claude/CLAUDE.md", "dist/codex/AGENTS.md"):
            self.assertIn(line, (REPO_ROOT / rel).read_text(encoding="utf-8"), rel)

    def test_the_guide_warns_where_the_paths_go(self) -> None:
        self.assertIn("when an agent runs it, they enter that agent's session and reach its provider", DOCUMENTATION)
        self.assertIn("do not version it in a dotfiles repository", DOCUMENTATION)
        self.assertIn("chmod 600 ~/.config/ifdev-agent-team/config.md", DOCUMENTATION)
        self.assertNotIn("only here, in your terminal", DOCUMENTATION)

    def test_the_decision_records_say_how_they_relate(self) -> None:
        decisions = REPO_ROOT / "docs/decisions"
        record = (decisions / "0009-toolkit-settings.md").read_text(encoding="utf-8")

        self.assertRegex(record, r"(?m)^- \*\*Status:\*\* Accepted")
        self.assertNotIn("\n---\n", record)
        self.assertIn("- **Amended by:** 0009 (settings file, code location and consent).",
                      (decisions / "0008-second-ai.md").read_text(encoding="utf-8"))

    def test_the_changelog_has_the_entry_and_the_upgrade_note(self) -> None:
        unreleased = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("\n## ")[1]
        added, upgrade = unreleased.split("### Upgrade")

        self.assertIn("~/.config/ifdev-agent-team/config.md", added)
        self.assertIn("docs/second-ai.md", added)
        self.assertIn(".local/share/ifdev-agent-team/settings", upgrade)
        self.assertIn("config.md", upgrade)

    def test_the_earlier_file_name_is_not_named_anywhere(self) -> None:
        # Built, so that this test does not name it either.
        earlier = re.compile(r"(?<![\w.-])" + re.escape("ai" + ".md"))
        tracked = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-files", "-co", "--exclude-standard"], capture_output=True, text=True,
                                 check=True, timeout=30).stdout.split()
        # The decision records keep their history.
        checked = [rel for rel in tracked if not rel.startswith("docs/decisions/") and (REPO_ROOT / rel).is_file()
                   and not (REPO_ROOT / rel).is_symlink()]

        for rel in checked:
            with self.subTest(rel=rel):
                self.assertIsNone(earlier.search((REPO_ROOT / rel).read_text(encoding="utf-8", errors="replace")))

    def test_lint_coverage_and_sonar_cover_the_directory(self) -> None:
        def read(rel: str) -> str:
            return (REPO_ROOT / rel).read_text(encoding="utf-8")

        for rel in (".github/workflows/validate.yml", "AGENTS.md", "CONTRIBUTING.md", "docs/development.md"):
            self.assertIn("ruff check scripts tests benchmark process-metrics second-ai settings", read(rel), rel)

        self.assertRegex(read("ruff.toml"), r'(?m)^src = \[.*"second-ai", "settings"\]$')
        self.assertRegex(read(".coveragerc"), r"(?m)^    settings$")
        self.assertRegex(read("sonar-project.properties"), r"(?m)^sonar\.sources=.*\bsettings\b")


if __name__ == "__main__":
    unittest.main()
