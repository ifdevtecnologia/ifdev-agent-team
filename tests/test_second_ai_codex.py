"""Tests of the Codex adapter and of what #110 adds to the second validation: the real adapter of second-ai/ against a
fake `codex` that mirrors what the isolation checks saw with codex-cli 0.167.2 (its arguments, its JSON events, its
answer file, `login status` and the files it creates in its home), the earlier findings (--previous), the consent
text of `plan` and the refusals of the interpreter (F2) and of the installation (F3). No network and no real AI CLI
are used; the dedicated home is a synthetic directory below the temporary home. Each test names its criteria."""

from __future__ import annotations

import errno
import grp
import json
import os
import pwd
import shutil
import stat
import subprocess
import sys
import unittest
from pathlib import Path
from typing import Any

from second_ai_support import (
    BRIEF,
    MODEL,
    OPTIONS,
    PYTHON,
    REPO_ROOT,
    RUNTIME,
    SECRETS,
    EngineTestCase,
    answer,
    finding,
    git,
    safe_modes,
)

TOOL_HOME = ".local/state/ifdev-agent-team/codex-home"
ANSWER_FILE = "codex-answer.txt"
INTERPRETER = ("error: run this command with the system's python3, outside a virtual environment and outside the "
               "repository and the working trees around it\n")
INSTALLATION = ("error: the files of the toolkit's second-ai and settings directories must belong to you, and only you "
                "may write in them (your own private group may)\n")
BYPASS = ("--dangerously-bypass-approvals-and-sandbox", "--full-auto", "danger-full-access", "workspace-write", "-a",
          "--ask-for-approval", "--yolo", "--add-dir")

# The shapes of codex-cli 0.167.2: `login status` on standard output, `exec --json` events, the final answer in the
# -o file, and the directories Codex creates in its home with mode 0775 even with --ephemeral.
CODEX_CLI = '''\
#!{python} -IS
"""A fake codex: reports what it received, then follows its mode file."""
import json, os, signal, sys, time

REPORTS = {reports!r}
with open({mode!r}) as stream:
    MODE = json.load(stream)


def report(record):
    with open(os.path.join(REPORTS, "%d-%d.json" % (time.time_ns(), os.getpid())), "w") as stream:
        json.dump(record, stream)


def codex_files():
    home = os.environ.get("CODEX_HOME", "")
    for name in ("tmp", "cache", "log", "plugins", "shell_snapshots", os.path.join("skills", ".system")):
        os.makedirs(os.path.join(home, name), exist_ok=True)
        os.chmod(os.path.join(home, name), 0o775)
    for name in ("state_5.sqlite", "installation_id", ".sandbox_migration"):
        with open(os.path.join(home, name), "a"):
            pass


def event(value):
    sys.stdout.write(json.dumps(value) + "\\n")


arguments = sys.argv[1:]

if arguments == ["login", "status"]:
    report({{"kind": "probe", "argv": arguments, "env": dict(os.environ)}})
    codex_files()
    time.sleep(MODE.get("login_sleep", 0))
    if MODE.get("login_killed"):
        os.kill(os.getpid(), signal.SIGKILL)
    logged_in = MODE.get("login", 0) == 0
    print("Logged in using ChatGPT" if logged_in else "Not logged in")
    sys.exit(0 if logged_in else 1)

prompt = sys.stdin.buffer.read().decode("utf-8", "replace")
report({{"kind": "run", "argv": arguments, "executable": sys.argv[0], "env": dict(os.environ), "cwd": os.getcwd(),
        "cwd_entries": os.listdir("."), "prompt": prompt}})
codex_files()
output = arguments[arguments.index("-o") + 1]
event({{"type": "thread.started", "thread_id": "synthetic-thread"}})
event({{"type": "turn.started"}})

for index in range(MODE.get("events", 0)):
    event({{"type": "item.completed", "item": {{"id": "item_%d" % index, "type": "command_execution", "output": "y" * 4000}}}})

if "fail" in MODE:
    event({{"type": "error", "message": MODE["fail"]}})
    event({{"type": "turn.failed", "error": {{"message": MODE["fail"]}}}})
    sys.exit(1)

event({{"type": "item.completed", "item": {{"id": "item_0", "type": "agent_message", "text": "synthetic"}}}})
event({{"type": "turn.completed", "usage": {{"input_tokens": 10, "cached_input_tokens": 0, "output_tokens": 5}}}})

if "answer_bytes" in MODE:
    with open(output, "wb") as stream:
        stream.write(bytes.fromhex(MODE["answer_bytes"]))
elif "answer_link" in MODE:
    os.symlink(MODE["answer_link"], output)
elif "answer" in MODE:
    with open(output, "w") as stream:
        stream.write(MODE["answer"])

sys.exit(MODE.get("exit", 0))
'''


class CodexTestCase(EngineTestCase):
    """The real adapter of second-ai/, the fake codex first in PATH and a dedicated home made like the owner's."""

    def setUp(self) -> None:
        super().setUp()
        self.tool_home = self.home / TOOL_HOME
        self.tool_home.mkdir(parents=True)
        self.tool_home.chmod(0o700)

        # The directories on the way, whatever the umask of the tests.
        for parent in self.tool_home.relative_to(self.home).parents:
            (self.home / parent).chmod(0o700 if parent == Path(".") else 0o755)
        (self.tool_home / "auth.json").write_text("{}")
        self.set_mode(answer=answer())
        cli = self.bin / "codex"
        cli.write_text(CODEX_CLI.format(python=sys.executable, reports=str(self.reports), mode=str(self.mode)))
        cli.chmod(0o755)

    def run_review(self, *extra: str, **options: Any) -> dict[str, Any]:
        return super().run_review(*extra, adapters=options.pop("adapters", RUNTIME), **options)

    def plan(self, conductor: str = "claude", repo: Path | None = None, **options: Any) -> dict[str, Any]:
        return super().plan(conductor, repo, adapters=options.pop("adapters", RUNTIME), **options)

    def expected_arguments(self, work: str, *model: str) -> list[str]:
        """The read-only command, with the answer file in the directory beside the working directory (#111)."""
        return ["exec", "-s", "read-only", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check", "--json", "-o",
                os.path.join(os.path.dirname(work), "out", ANSWER_FILE), *model, "-"]


class CommandTests(CodexTestCase):
    """AC1, AC2, AC3, AC6, AC16: one `codex exec` with the verified arguments, the prompt by standard input and only
    the allowlisted environment plus CODEX_HOME."""

    def test_a_run_executes_codex_once_read_only_with_the_prompt_on_standard_input(self) -> None:
        # AC1, AC16
        result = self.run_review()
        records = self.records()

        self.assertEqual((result["status"], result["reason"], result["read_scope"]), ("done", None, "user_files"), result)
        self.assertEqual(result["result"]["findings"], [finding()])
        self.assertEqual(len(records), 1)
        record = records[0]
        self.assertEqual(record["executable"], str(self.bin / "codex"))
        self.assertEqual(record["argv"], self.expected_arguments(record["cwd"], "-m", MODEL, "-c",
                                                                 'model_reasoning_effort="medium"'))
        # #111: the working directory holds only the empty HOME and TMPDIR of the process.
        self.assertEqual(sorted(record["cwd_entries"]), ["home", "tmp"])
        self.assertNotEqual(Path(record["cwd"]).resolve(), self.repo)
        self.assertIn(BRIEF, record["prompt"])
        self.assertIn(f"Repository (absolute path): {self.repo}", record["prompt"])

        for flag in BYPASS:
            self.assertNotIn(flag, record["argv"])

        self.assert_scratch_removed()

    def test_without_a_model_or_an_effort_no_option_is_added(self) -> None:
        # AC2
        self.write_settings(self.settings_text(review="- [x] Review: Codex"))
        result = self.run_review()
        record = self.records()[0]

        self.assertEqual(record["argv"], self.expected_arguments(record["cwd"]))
        self.assertEqual((result["requested_model"], result["requested_effort"], result["model_confirmation"]),
                         (None, None, "not_requested"))

    def test_an_effort_alone_sets_only_the_effort_key(self) -> None:
        # AC2
        self.write_settings(self.settings_text(review="- [x] Review: Codex, effort `high`"))
        self.run_review()
        record = self.records()[0]

        self.assertEqual(record["argv"], self.expected_arguments(record["cwd"], "-c", 'model_reasoning_effort="high"'))

    def test_the_model_is_never_confirmed_and_never_swapped(self) -> None:
        # AC3: the events of Codex do not name the model, so the run is kept and the model is not confirmed.
        result = self.run_review()

        self.assertEqual((result["status"], result["model_confirmation"], result["requested_model"]),
                         ("done", "not_reported", MODEL))
        self.assertEqual(len(self.records()), 1)

    def test_only_the_allowlisted_environment_and_codex_home_reach_codex(self) -> None:
        # AC6: also the login check.
        self.run_review(env={**self.env, "TZ": "UTC", "CODEX_HOME": str(self.tmp / "other"), "OPENAI_BASE_URL": "x"})
        allowed = {"HOME", "IFDEV_SECOND_AI", "LANG", "PATH", "TMPDIR", "TZ", "CODEX_HOME"}

        for record in (self.records()[0], self.records("probe")[0]):
            self.assertEqual(set(record["env"]), allowed)
            self.assertEqual(record["env"]["CODEX_HOME"], str(self.tool_home))

            for name, value in SECRETS.items():
                self.assertNotIn(name, record["env"])
                self.assertNotIn(value, json.dumps(record["env"]))


class FailureTests(CodexTestCase):
    """AC4, AC7: the failures of Codex, each once, without a retry."""

    def test_a_model_the_account_cannot_use_is_model_unavailable(self) -> None:
        # AC4: the message codex-cli 0.167.2 gives for an unknown model.
        self.set_mode(fail="The 'synthetic-model-1' model is not supported when using Codex with a ChatGPT account.")
        result = self.run_review()

        self.assert_not_run(result, "model_unavailable")
        self.assertEqual(len(self.records()), 1)

    def test_any_other_failure_is_exit_error(self) -> None:
        # AC4: a revoked login, an invalid effort, or an exit status without any event.
        for mode in ({"fail": "unexpected status 401 Unauthorized"},
                     {"fail": "invalid_request_error: Unsupported value: 'bogus'. Supported values are: 'low', 'high'."},
                     {"answer": answer(), "exit": 3}):
            with self.subTest(mode=mode):
                self.set_mode(**mode)

                self.assert_not_run(self.run_review(), "exit_error")

        self.assertEqual(len(self.records()), 3)

    def test_a_missing_or_unreadable_answer_file_is_bad_output(self) -> None:
        # AC7
        target = self.tmp / "elsewhere.txt"
        target.write_text(answer())
        cases = {"missing": {}, "not utf-8": {"answer_bytes": "ff fe 00"}, "a link": {"answer_link": str(target)},
                 "not json": {"answer": "not json"}, "too large": {"answer": "x" * (1024 * 1024 + 1)}}

        for name, mode in cases.items():
            with self.subTest(case=name):
                self.set_mode(**mode)

                self.assert_not_run(self.run_review(), "bad_output")

        self.assert_scratch_removed()


class PreflightTests(CodexTestCase):
    """AC5: the dedicated home and the login are checked without starting a model."""

    def test_an_unsafe_dedicated_home_starts_nothing(self) -> None:
        # AC5
        other = self.tmp / "other home"
        other.mkdir(mode=0o700)
        cases = {
            "missing": lambda: shutil.rmtree(self.tool_home),
            "group readable": lambda: self.tool_home.chmod(0o750),
            "group writable": lambda: self.tool_home.chmod(0o770),
            "other writable": lambda: self.tool_home.chmod(0o703),
            "a link": lambda: (shutil.rmtree(self.tool_home), self.tool_home.symlink_to(other)),
            "a file": lambda: (shutil.rmtree(self.tool_home), self.tool_home.write_text("")),
        }

        for name, prepare in cases.items():
            with self.subTest(case=name):
                if self.tool_home.is_symlink() or self.tool_home.is_file():
                    self.tool_home.unlink()

                self.tool_home.mkdir(mode=0o700, exist_ok=True)
                self.tool_home.chmod(0o700)
                prepare()

                self.assert_not_run(self.run_review(), "unsafe_tool_home")

        self.assert_nothing_started()
        self.assertFalse(self.tool_home.is_dir() and not self.tool_home.is_symlink() and any(self.tool_home.iterdir()))

    def test_a_missing_home_is_never_created(self) -> None:
        # AC5, A9
        shutil.rmtree(self.home / ".local")

        self.assert_not_run(self.run_review(), "unsafe_tool_home")
        self.assertFalse((self.home / ".local").exists())

    def test_a_home_of_another_user_is_unsafe(self) -> None:
        # AC5
        real_lstat = os.lstat

        def lstat_of(path: object, *arguments: object, **options: object) -> object:
            status = real_lstat(path, *arguments, **options)

            if os.fspath(path) == str(self.tool_home):
                return os.stat_result((*status[:4], os.geteuid() + 1, *status[5:]))

            return status

        self.assert_not_run(self.run_review(patches=(("os", "lstat", lstat_of),)), "unsafe_tool_home")
        self.assert_nothing_started()

    def test_configuration_the_owner_could_add_is_refused_without_opening_it(self) -> None:
        # AC5: the names only are read.
        names = ("AGENTS.md", "AGENTS.override.md", "config.toml", "Config.TOML", "hooks", "hooks.json", "rules", "agents")
        real_open = os.open
        opened = []

        def open_spy(path: object, *arguments: object, **options: object) -> int:
            if os.fspath(path).startswith(str(self.tool_home)):
                opened.append(os.fspath(path))

            return real_open(path, *arguments, **options)

        for name in names:
            with self.subTest(name=name):
                path = self.tool_home / name
                path.mkdir() if name in ("hooks", "rules", "agents") else path.write_text("synthetic")

                self.assert_not_run(self.run_review(patches=(("os", "open", open_spy),)), "unsafe_tool_home")

                path.rmdir() if path.is_dir() else path.unlink()

        self.assertEqual(opened, [])
        self.assert_nothing_started()

    def test_the_files_codex_creates_in_its_home_keep_it_safe(self) -> None:
        # AC5: the 0775 directories, the databases and the login files that codex-cli 0.167.2 leaves there.
        for name in ("tmp", "cache", "log", "plugins", "shell_snapshots", "skills/.system"):
            (self.tool_home / name).mkdir(parents=True)
            (self.tool_home / name).chmod(0o775)

        for name in ("state_5.sqlite", "models_cache.json", "auth.json.lock", "installation_id"):
            (self.tool_home / name).write_text("")

        self.assertEqual(self.run_review()["status"], "done")
        # The first run created them too, and a second run is still allowed.
        self.assertEqual(self.run_review()["status"], "done")

    def test_a_logged_out_codex_is_not_authenticated_and_no_model_is_called(self) -> None:
        # AC5
        self.set_mode(login=1, answer=answer())
        result = self.run_review()

        self.assert_not_run(result, "not_authenticated")
        self.assertEqual([record["argv"] for record in self.records("probe")], [["login", "status"]])
        self.assertEqual(self.records(), [])


class PreviousTests(CodexTestCase):
    """AC8, AC9: the findings of the earlier answer, sent as data, and the confirmations of the answer."""

    def write_previous(self, value: object) -> Path:
        path = self.tmp / "previous.json"
        path.write_text(value if isinstance(value, str) else json.dumps(value))

        return path

    def previous(self, count: int = 2) -> dict[str, Any]:
        return {"findings": [{"id": f"S{index}", **finding(title=f"Earlier finding {index}")} for index in range(1, count + 1)]}

    def test_the_earlier_findings_go_in_the_prompt_as_data_and_come_back_confirmed(self) -> None:
        # AC8
        token = "gh" + "p_" + "D" * 36
        self.set_mode(answer=answer(findings=[], confirmations=[
            {"id": "S1", "status": "fixed", "note": f"Fixed\nwith {token}."},
            {"id": "S2", "status": "unclear", "note": ""},
        ]))
        result = self.run_review("--previous", str(self.write_previous(self.previous())))
        prompt = self.records()[0]["prompt"]

        self.assertEqual(result["status"], "done", result)
        self.assertEqual(result["result"]["confirmations"], [{"id": "S1", "status": "fixed", "note": "Fixed with [redacted]."},
                                                             {"id": "S2", "status": "unclear", "note": ""}])
        start = [line for line in prompt.split("\n") if line.startswith("<<<PREVIOUS-")]
        self.assertEqual(len(start), 1)
        nonce = start[0][len("<<<PREVIOUS-"):]
        self.assertIn(f"\nPREVIOUS-{nonce}>>>\n", prompt)
        self.assertIn('"id": "S1"', prompt)
        self.assertIn('"confirmations"', prompt)

    def test_without_previous_findings_the_answer_has_no_confirmations(self) -> None:
        # AC8, AC9
        self.assertNotIn("confirmations", self.run_review()["result"])
        self.assertNotIn("<<<PREVIOUS-", self.records()[0]["prompt"])
        self.set_mode(answer=answer(confirmations=[]))

        self.assert_not_run(self.run_review(), "bad_output")

    def test_invalid_confirmations_discard_the_answer(self) -> None:
        # AC9
        cases = {
            "unknown id": [{"id": "S9", "status": "fixed", "note": ""}],
            "duplicate id": [{"id": "S1", "status": "fixed", "note": ""}, {"id": "S1", "status": "not_fixed", "note": ""}],
            "unknown status": [{"id": "S1", "status": "approved", "note": ""}],
            "long note": [{"id": "S1", "status": "fixed", "note": "x" * 2001}],
            "extra key": [{"id": "S1", "status": "fixed", "note": "", "approved": True}],
            "not a list": {"id": "S1"},
        }
        previous = str(self.write_previous(self.previous()))

        for name, confirmations in cases.items():
            with self.subTest(case=name):
                self.set_mode(answer=answer(confirmations=confirmations))

                self.assert_not_run(self.run_review("--previous", previous), "bad_output")

        with self.subTest(case="missing confirmations"):
            self.set_mode(answer=answer())

            self.assert_not_run(self.run_review("--previous", previous), "bad_output")

    def test_invalid_previous_findings_are_a_usage_error_without_values(self) -> None:
        # AC9
        secret = "synthetic-value-7f3a"
        one = {"id": "S1", **finding(title=secret)}
        cases = {
            "not json": f"not json {secret}",
            "not an object": [one],
            "extra key": {"findings": [one], "note": secret},
            "too many": self.previous(31),
            "bad id": {"findings": [{**one, "id": "F1"}]},
            "duplicate id": {"findings": [one, one]},
            "missing field": {"findings": [{"id": "S1", "title": secret}]},
            "bad severity": {"findings": [{**one, "severity": secret}]},
            "record marker": {"findings": [{**one, "explanation": "process-metrics v1"}]},
            "too large": {"findings": [{**one, "explanation": "x" * (64 * 1024)}]},
        }

        for name, value in cases.items():
            with self.subTest(case=name):
                status, output, errors = self.call("run", "--kind", "review", "--conductor", "claude", "--repo", str(self.repo),
                                                   "--base", self.base, "--brief", str(self.brief), "--previous",
                                                   str(self.write_previous(value)), adapters=RUNTIME)

                self.assertEqual((status, output), (2, ""))
                self.assertNotIn(secret, errors)
                self.assertIn("error: the previous findings", errors)

        with self.subTest(case="not utf-8"):
            path = self.tmp / "previous.bin"
            path.write_bytes(b"\xff\xfe")
            status, _, _ = self.call("run", "--kind", "review", "--conductor", "claude", "--repo", str(self.repo), "--base",
                                     self.base, "--brief", str(self.brief), "--previous", str(path), adapters=RUNTIME)

            self.assertEqual(status, 2)

        with self.subTest(case="repeated option"):
            path = str(self.write_previous(self.previous()))
            status, _, _ = self.call("run", "--kind", "review", "--conductor", "claude", "--repo", str(self.repo), "--base",
                                     self.base, "--brief", str(self.brief), "--previous", path, "--previous", path,
                                     adapters=RUNTIME)

            self.assertEqual(status, 2)

        self.assert_nothing_started()

    def test_an_empty_list_of_earlier_findings_is_accepted(self) -> None:
        # AC8: at most 30, so none is accepted too.
        self.set_mode(answer=answer(confirmations=[]))
        result = self.run_review("--previous", str(self.write_previous({"findings": []})))

        self.assertEqual(result["result"]["confirmations"], [])


class ConsentTextTests(CodexTestCase):
    """AC13, AC14, AC15: the question plan prints for a project that is not listed."""

    def unlisted(self) -> None:
        self.write_settings(self.settings_text(projects="- [x] `/srv/other` origin `github.com/example/other`"))

    def test_the_consent_text_of_codex_says_what_it_can_read_and_when_that_was_verified(self) -> None:
        # AC13: user_files.
        self.unlisted()
        project = self.plan()["project"]
        text = project["consent_text"]

        for part in ("May Codex review this project?", "objective and the acceptance criteria", "their diff",
                     "absolute path of the project, which may identify you or a client", "files Git ignores", ".env",
                     "the Git history", "internal subagents", "terms of the account logged in to Codex",
                     "can neither see nor prevent", "an instruction, not a technical barrier", "it is not reverted",
                     "other files of your user on this computer, such as SSH keys",
                     "(verified on 2026-12-04, codex-cli 0.167.2)", project["proposed_line"]):
            self.assertIn(part, text)

        self.assertEqual(self.plan()["second_validation"]["review"]["reason"], "no_consent")
        self.assert_nothing_started()

    def test_the_consent_text_of_a_project_only_adapter_says_so(self) -> None:
        # AC13: project_only, with the synthetic adapter.
        self.unlisted()
        text = self.plan(adapters=self.adapters)["project"]["consent_text"]

        self.assertIn("It cannot read the other files of your user on this computer (verified on a synthetic date", text)
        self.assertNotIn("SSH keys", text)

    def test_the_consent_text_is_printed_in_ascii(self) -> None:
        # AC13
        repo = self.tmp / "café"
        shutil.copytree(self.repo, repo, symlinks=True)
        status, output, errors = self.call("plan", "--conductor", "claude", "--repo", str(repo), adapters=RUNTIME)

        self.assertEqual((status, errors), (0, ""))
        self.assertTrue(output.isascii())
        self.assertIn("caf\\u00e9", json.loads(json.dumps(output)))
        self.assertIn("café", json.loads(output)["project"]["consent_text"])

    def test_no_consent_text_where_nothing_would_be_asked(self) -> None:
        # AC14, AC15
        cases = {
            "allowed": lambda: self.write_settings(),
            "forbidden": lambda: self.write_settings(self.settings_text(projects=f"- [ ] `{self.repo}`")),
            "opted out": lambda: (self.unlisted(), (self.repo / "AGENTS.md").write_text("second-ai: off\n")),
            "review off": lambda: self.write_settings(self.settings_text(
                review="- [ ] Review: Codex", projects="- [x] `/srv/other` origin `github.com/example/other`")),
        }

        for name, prepare in cases.items():
            with self.subTest(case=name):
                (self.repo / "AGENTS.md").unlink(missing_ok=True)
                prepare()

                self.assertIsNone(self.plan()["project"]["consent_text"])

        with self.subTest(case="same AI"):
            (self.repo / "AGENTS.md").unlink(missing_ok=True)
            self.unlisted()

            self.assertIsNone(self.plan(conductor="codex")["project"]["consent_text"])

        with self.subTest(case="no file"):
            (self.home / ".config/ifdev-agent-team/config.md").unlink()

            self.assertIsNone(self.plan()["project"])

        self.assert_nothing_started()

    def test_review_off_or_no_file_starts_nothing(self) -> None:
        # AC15
        self.write_settings(self.settings_text(review="- [ ] Review: Codex"))
        self.assert_not_run(self.run_review(), "off")
        (self.home / ".config/ifdev-agent-team/config.md").unlink()
        self.assert_not_run(self.run_review(), "no_file")
        self.assert_nothing_started()


class InterpreterTests(CodexTestCase):
    """AC10 (F2): plan and run refuse an interpreter of a virtual environment or of the repository; check does not."""

    def refused(self, *patches: tuple, repo: Path | None = None) -> None:
        for command in ("plan", "run"):
            with self.subTest(command=command):
                arguments = ["--conductor", "claude", "--repo", str(repo or self.repo)]

                if command == "run":
                    arguments = ["--kind", "review", *arguments, "--base", self.base, "--brief", str(self.brief)]

                status, output, errors = self.call(command, *arguments, adapters=RUNTIME, patches=patches)

                self.assertEqual((status, output, errors), (2, "", INTERPRETER))

        self.assert_nothing_started()

    def test_a_virtual_environment_is_refused(self) -> None:
        self.refused(("sys", "prefix", str(self.tmp / "venv")))

    def test_an_interpreter_inside_the_repository_is_refused(self) -> None:
        self.refused(("sys", "executable", str(self.repo / ".venv/bin/python3")))

    def test_an_interpreter_in_the_main_working_tree_of_a_linked_worktree_is_refused(self) -> None:
        linked = self.tmp / "linked"
        git(self.repo, "worktree", "add", "--quiet", str(linked))

        self.refused(("sys", "executable", str(self.repo / "tools/python3")), repo=linked)

    def test_plan_is_usual_in_any_interpreter_when_the_reviewing_ai_conducts_the_session(self) -> None:
        # same_ai: no second validation would run, so plan prints its JSON; run still refuses.
        venv = (("sys", "prefix", str(self.tmp / "venv")),)
        status, output, errors = self.call("plan", "--conductor", "codex", "--repo", str(self.repo), adapters=RUNTIME,
                                           patches=venv)

        self.assertEqual((status, errors), (0, ""))
        self.assertEqual(json.loads(output)["second_validation"]["review"]["reason"], "same_ai")

        status, output, errors = self.call("run", "--kind", "review", "--conductor", "codex", "--repo", str(self.repo),
                                           "--base", self.base, "--brief", str(self.brief), adapters=RUNTIME, patches=venv)

        self.assertEqual((status, output, errors), (2, "", INTERPRETER))
        self.assert_nothing_started()

    def test_check_is_unchanged(self) -> None:
        status, output, _ = self.call("check", patches=(("sys", "prefix", str(self.tmp / "venv")),))

        self.assertEqual(status, 0)
        self.assertIn(": valid\n", output)


class InstallationTests(CodexTestCase):
    """AC11 (F3): plan and run refuse a checkout whose engine, settings or adapter files others can change."""

    def command(self, checkout: Path, *arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run([PYTHON, *OPTIONS, str(checkout / "second-ai" / "second_ai.py"), *arguments], capture_output=True,
                              encoding="utf-8", timeout=60, check=False, cwd=self.tmp,
                              env={"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "LC_ALL": "C.UTF-8"})

    def checkout(self, name: str = "checkout") -> Path:
        checkout = self.tmp / name

        for directory in ("second-ai", "settings"):
            shutil.copytree(REPO_ROOT / directory, checkout / directory, ignore=shutil.ignore_patterns("__pycache__"))

        return safe_modes(checkout)

    def plant(self, path: Path) -> Path:
        """<path> with a first line that leaves a marker when it runs: the marker's path."""
        marker = self.tmp / f"ran-{path.parent.name}-{path.name}"
        source = path.read_text(encoding="utf-8")
        # After a docstring and __future__, which must stay first.
        position = source.index("\n\n", source.index("from __future__") if "from __future__" in source else 0)
        path.write_text(f"{source[:position]}\nopen({str(marker)!r}, 'w').close(){source[position:]}", encoding="utf-8")

        return marker

    def test_a_planted_module_others_can_write_never_runs(self) -> None:
        # F6: the installation is checked before any module of the checkout is imported, the settings command included.
        plan = ("plan", "--conductor", "claude", "--repo", str(self.repo))
        run = ("run", "--kind", "review", "--conductor", "claude", "--repo", str(self.repo), "--base", self.base, "--brief",
               str(self.brief))

        for index, relative in enumerate(("settings/toolkit_settings.py", "settings/ts_parse.py", "second-ai/sa_gate.py")):
            checkout = self.checkout(f"checkout-{index}")
            marker = self.plant(checkout / relative)
            (checkout / relative).chmod(0o646)

            for arguments in (plan, run):
                with self.subTest(path=relative, command=arguments[0]):
                    result = self.command(checkout, *arguments)

                    self.assertEqual((result.returncode, result.stdout, result.stderr), (2, "", INSTALLATION))
                    self.assertFalse(marker.exists())

        self.assert_nothing_started()

    def test_a_module_that_is_a_link_never_runs(self) -> None:
        # F6: a source is never read through a link, even to a file of the user.
        checkout = self.checkout()
        target = self.tmp / "elsewhere" / "sa_answer.py"
        target.parent.mkdir(mode=0o700)
        shutil.copy(checkout / "second-ai/sa_answer.py", target)
        target.chmod(0o600)
        marker = self.plant(target)
        (checkout / "second-ai/sa_answer.py").unlink()
        (checkout / "second-ai/sa_answer.py").symlink_to(target)

        result = self.command(checkout, "plan", "--conductor", "claude", "--repo", str(self.repo))

        self.assertEqual((result.returncode, result.stdout, result.stderr), (2, "", INSTALLATION))
        self.assertFalse(marker.exists())

    def test_a_module_is_checked_again_on_the_file_that_is_read(self) -> None:
        # F6: the check by path is made to pass; the module read is checked on its own descriptor, and never runs.
        checkout = self.checkout()
        marker = self.plant(checkout / "settings/ts_parse.py")
        (checkout / "settings/ts_parse.py").chmod(0o646)
        harness = ("import os, sys; real = os.lstat; "
                   "os.lstat = lambda path, *a, **k: (lambda s: os.stat_result((s.st_mode & ~0o022, *s[1:])))(real(path, *a, **k)); "
                   "sys.argv = ['second_ai.py', *sys.argv[1:]]; import importlib.util as u; "
                   f"s = u.spec_from_file_location('second_ai', {str(checkout / 'second-ai/second_ai.py')!r}); "
                   "m = u.module_from_spec(s); sys.modules['second_ai'] = m; s.loader.exec_module(m); sys.exit(m.process())")
        result = subprocess.run([PYTHON, *OPTIONS, "-c", harness, "plan", "--conductor", "claude", "--repo", str(self.repo)],
                                capture_output=True, encoding="utf-8", timeout=60, check=False, cwd=self.tmp,
                                env={"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "LC_ALL": "C.UTF-8"})

        self.assertEqual((result.returncode, result.stdout, result.stderr), (2, "", INSTALLATION))
        self.assertFalse(marker.exists())

    def test_a_writable_or_foreign_part_of_the_installation_is_refused(self) -> None:
        checkout = self.checkout()
        plan = ("plan", "--conductor", "claude", "--repo", str(self.repo))
        run = ("run", "--kind", "review", "--conductor", "claude", "--repo", str(self.repo), "--base", self.base, "--brief",
               str(self.brief))

        # A safe copy reaches the gates: HOME is not the user's home, so the settings cannot be used.
        self.assertIn('"settings_invalid"', self.command(checkout, *plan).stdout)

        # Other-writable only: whether group write is refused depends on this machine's groups (PrivateGroupTests).
        for relative, mode in (("second-ai", 0o757), ("settings", 0o757), (".", 0o757), ("second-ai/sa_answer.py", 0o646),
                               ("settings/ts_parse.py", 0o646), ("second-ai/sa_adapter_codex.py", 0o666),
                               ("second-ai/second_ai.py", 0o666)):
            path = checkout / relative
            safe = stat.S_IMODE(path.stat().st_mode)
            path.chmod(mode)

            for arguments in (plan, run):
                with self.subTest(path=relative, command=arguments[0]):
                    result = self.command(checkout, *arguments)

                    self.assertEqual((result.returncode, result.stdout, result.stderr), (2, "", INSTALLATION))

            with self.subTest(path=relative, command="check"):
                self.assertNotEqual(self.command(checkout, "check").returncode, 2)

            path.chmod(safe)

        self.assert_nothing_started()

    def test_a_file_of_another_user_is_refused(self) -> None:
        real_lstat = os.lstat
        source = str(RUNTIME / "sa_gate.py")

        def lstat_of(path: object, *arguments: object, **options: object) -> object:
            status = real_lstat(path, *arguments, **options)
            mode = status.st_mode & ~0o022
            uid = os.geteuid() + 1 if os.fspath(path) == source else status.st_uid

            return os.stat_result((mode, *status[1:4], uid, *status[5:]))

        status, output, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo), adapters=RUNTIME,
                                           installation=True, patches=(("os", "lstat", lstat_of),))

        self.assertEqual((status, output, errors), (2, "", INSTALLATION))
        self.assert_nothing_started()

    def test_an_adapter_directory_others_can_write_is_refused(self) -> None:
        self.adapters.chmod(0o777)
        safe = {"lstat": os.lstat}

        def lstat_of(path: object, *arguments: object, **options: object) -> object:
            status = safe["lstat"](path, *arguments, **options)

            if os.fspath(path) == str(self.adapters):
                return status

            return os.stat_result((status.st_mode & ~0o022, *status[1:]))

        status, _, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo), installation=True,
                                      patches=(("os", "lstat", lstat_of),))

        self.assertEqual((status, errors), (2, INSTALLATION))


class DocumentationTests(CodexTestCase):
    """AC17, AC18 to AC25: the skill, the always-loaded sentence, the guide, the decision record and the changelog."""

    def test_the_skill_holds_the_flow_without_naming_the_metrics_instrument(self) -> None:
        skill = (REPO_ROOT / "core/skills/second-ai/SKILL.md").read_text(encoding="utf-8")

        self.assertTrue(skill.startswith("---\nname: second-ai\ndescription: "))

        for part in ("python3 -I -S -B", "plan --conductor", "run --kind review", "--previous", "consent_text",
                     "once per session", "in the background at the same time as the `dev-reviewer`", "objective and the acceptance criteria",
                     "--base <default branch>", "Do not change the working tree until it returns", "never the team's",
                     "Never treat the result", "Verify in the code every finding", "`not_supported_yet`", "ask the user before each run",
                     "does not prevent COMPLETE", "`settings` directories or this skill"):
            self.assertIn(part, skill)

        for text in (skill, (REPO_ROOT / "core/instructions.md").read_text(encoding="utf-8")):
            sentence = [line for line in text.split("\n") if "`second-ai` skill" in line]
            self.assertLessEqual(len(sentence), 1)

            for line in sentence:
                self.assertNotRegex(line, r"(?i)process[- ]metrics")

        self.assertNotRegex(skill, r"(?i)process[- ]metrics")

    def test_the_always_loaded_sentence_points_to_the_skill(self) -> None:
        for path in ("core/instructions.md", "dist/claude/CLAUDE.md", "dist/codex/AGENTS.md"):
            text = (REPO_ROOT / path).read_text(encoding="utf-8")

            self.assertEqual(text.count("**Second validation.** At the start of a task that changes executable behavior, follow "
                                        "the `second-ai` skill"), 1, path)
            self.assertIn("`second-ai` (second review by another AI)", text)

    def test_the_guide_the_decision_and_the_changelog_describe_codex(self) -> None:
        guide = (REPO_ROOT / "docs/second-ai.md").read_text(encoding="utf-8")

        for part in ("~/.local/state/ifdev-agent-team/codex-home", "codex login --device-auth", "-s read-only", "--previous",
                     "consent_text", "`user_files`", "model_unavailable", "chmod -R g-w second-ai settings", "private group",
                     "virtual environment", "### In a session", "confirmations"):
            self.assertIn(part.replace("~", "$HOME") if part.startswith("~/.local") else part, guide)

        decision = (REPO_ROOT / "docs/decisions/0008-second-ai.md").read_text(encoding="utf-8")
        self.assertIn("**Amendment (2026-12-04, issue #110).** At the owner's request, the main agent ran the isolation", decision)
        self.assertIn("`user_files`", decision)

        changelog = (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("\n## ")[1]
        self.assertIn("Second validation of Review by Codex", changelog)
        self.assertIn("`second-ai` skill", changelog)


class Cycle2DocumentationTests(CodexTestCase):
    """Cycle 2 (F1, F5, F9, F11 to F13, F22): the skill and the guide."""

    def test_the_skill_uses_the_managed_link_and_says_what_to_do_on_each_refusal(self) -> None:
        skill = (REPO_ROOT / "core/skills/second-ai/SKILL.md").read_text(encoding="utf-8")

        for part in ('"$HOME/.local/share/ifdev-agent-team/second-ai/second_ai.py"', '"$(command -p -v python3)" -I -S -B',
                     "run it once more without `--previous` and say so", "a null `consent_text`",
                     "report the reason and do not ask", "no secrets or real personal data (use synthetic examples)"):
            self.assertIn(part, skill)

        self.assertNotIn("<skill directory>", skill)

    def test_the_guide_describes_the_cycle_2_rules(self) -> None:
        guide = (REPO_ROOT / "docs/second-ai.md").read_text(encoding="utf-8")

        for part in ("before any module of the checkout is imported", "checked again on that descriptor",
                     "access control list", "LDAP, NSS", "prints its usual JSON (exit 0) in any interpreter",
                     "at most 2 MiB", "A `.env` there is refused", "`.remote-plugin-install-staging`",
                     "the toolkit deletes nothing in it", "mv codex-home/auth.json codex-home.new/", "within 10 seconds",
                     "`max`, `ultra`", "only their last 256 KiB are kept", "whichever AI the Review line names"):
            self.assertIn(part, guide)

        self.assertNotIn("before reading anything else", guide)
        self.assertNotIn("are an assumption", guide)


class PrivateGroupTests(CodexTestCase):
    """AC11 (F3, owner's decision of 2026-12-04): group write is accepted only for the user's own private group."""

    def plan_with(self, mode: int, gid: int, members: tuple[str, ...] = (), primary: tuple[str, ...] = (),
                  missing: bool = False, patches: tuple = ()) -> tuple[int, str, str]:
        """plan with every checked path, and every source file read, at <mode> and group <gid>, the group having the
        supplementary <members> and the users of <primary> as their primary group."""
        real_lstat, real_fstat = os.lstat, os.fstat
        user = pwd.getpwuid(os.geteuid()).pw_name
        checked = (str(REPO_ROOT), str(self.adapters))
        # The files read through a descriptor, known by their inode.
        inodes = {(status.st_dev, status.st_ino) for status in map(real_lstat, (
            *REPO_ROOT.glob("second-ai/*.py"), *REPO_ROOT.glob("settings/*.py"), *self.adapters.glob("*.py")))}

        def changed(status: os.stat_result) -> os.stat_result:
            kind = stat.S_IFMT(status.st_mode)
            permissions = mode | 0o111 if stat.S_ISDIR(status.st_mode) else mode

            return os.stat_result((kind | permissions, *status[1:4], os.geteuid(), gid, *status[6:]))

        def lstat_of(path: object, *arguments: object, **options: object) -> object:
            status = real_lstat(path, *arguments, **options)

            return changed(status) if os.fspath(path).startswith(checked) else status

        def fstat_of(descriptor: int) -> os.stat_result:
            status = real_fstat(descriptor)

            return changed(status) if (status.st_dev, status.st_ino) in inodes else status

        def getgrgid(number: int) -> grp.struct_group:
            if missing:
                raise KeyError(number)

            return grp.struct_group(("synthetic", "x", number, list(members)))

        def getpwall() -> list:
            return [pwd.struct_passwd((name, "x", 60000 + index, gid, "", "/nonexistent", "/bin/false"))
                    for index, name in enumerate((user, *primary))]

        return self.call("plan", "--conductor", "claude", "--repo", str(self.repo), adapters=self.adapters, installation=True,
                         patches=(("os", "lstat", lstat_of), ("os", "fstat", fstat_of), ("grp", "getgrgid", getgrgid),
                                  ("pwd", "getpwall", getpwall), *patches))

    def test_the_users_private_group_may_write(self) -> None:
        for mode in (0o664, 0o775):
            with self.subTest(mode=oct(mode)):
                status, output, errors = self.plan_with(mode, os.getegid())

                self.assertEqual((status, errors), (0, ""))
                self.assertEqual(json.loads(output)["second_validation"]["review"]["state"], "ready")

        with self.subTest(case="the user listed as a member of their own group"):
            self.assertEqual(self.plan_with(0o664, os.getegid(), members=(pwd.getpwuid(os.geteuid()).pw_name,))[0], 0)

    def test_a_writable_shared_or_unknown_group_or_others_are_refused(self) -> None:
        cases = {
            "another supplementary member": dict(mode=0o664, gid=os.getegid(), members=("synthetic-other",)),
            "another user's primary group": dict(mode=0o664, gid=os.getegid(), primary=("synthetic-other",)),
            "not the effective group": dict(mode=0o664, gid=os.getegid() + 1),
            "membership unknown": dict(mode=0o664, gid=os.getegid(), missing=True),
            "other writable": dict(mode=0o646, gid=os.getegid()),
            "private group and other writable": dict(mode=0o666, gid=os.getegid()),
        }

        for name, case in cases.items():
            with self.subTest(case=name):
                self.assertEqual(self.plan_with(**case), (2, "", INSTALLATION))

        self.assert_nothing_started()


    @unittest.skipUnless(hasattr(os, "getxattr"), "no extended attributes on this system")
    def test_an_access_control_list_on_a_group_writable_file_is_refused(self) -> None:
        # Cycle 2 (F9): an access control list could let another user write despite the group bits.
        def raising(number: int) -> Any:
            def getxattr(*arguments: object, **options: object) -> bytes:
                raise OSError(number, os.strerror(number))

            return getxattr

        def present(*arguments: object, **options: object) -> bytes:
            return b"\x02\x00\x00\x00"

        cases = {"an ACL": (present, 2), "no ACL": (raising(errno.ENODATA), 0), "no ACL support": (raising(errno.ENOTSUP), 0),
                 "unreadable": (raising(errno.EACCES), 2)}

        for name, (getxattr, expected) in cases.items():
            with self.subTest(case=name):
                status, _, errors = self.plan_with(0o664, os.getegid(), patches=(("os", "getxattr", getxattr),))

                self.assertEqual((status, errors), (expected, "" if expected == 0 else INSTALLATION))

        with self.subTest(case="without group write, no ACL is read"):
            calls = []
            status, _, _ = self.plan_with(0o644, os.getegid(), patches=(("os", "getxattr", lambda *a, **k: calls.append(a)),))

            self.assertEqual((status, calls), (0, []))

class HomeContentTests(CodexTestCase):
    """AC5, cycle 2 (F7, F8, F10, F16): what the dedicated home may hold, the directories on the way to it, and a login
    check that says nothing."""

    def test_a_hidden_file_codex_does_not_create_is_refused(self) -> None:
        # F7: Codex loads `.env` from its home and passes its variables to the commands it runs.
        for name in (".env", ".ENV", ".bashrc", ".synthetic"):
            with self.subTest(name=name):
                path = self.tool_home / name
                path.write_text("SYNTHETIC=1\n")

                self.assert_not_run(self.run_review(), "unsafe_tool_home")

                path.unlink()

        self.assert_nothing_started()
        (self.tool_home / ".sandbox_migration").write_text("")

        self.assertEqual(self.run_review()["status"], "done")

    def test_only_the_skills_and_plugins_codex_creates_are_accepted(self) -> None:
        # F8: Codex loads every skill of skills/ into its prompt.
        other = self.tmp / "other skills"
        (other / ".system").mkdir(parents=True)
        cases = {
            "a custom skill": lambda: (self.tool_home / "skills/custom").mkdir(parents=True),
            "a custom plugin": lambda: (self.tool_home / "plugins/custom").mkdir(parents=True),
            "a file in skills": lambda: (self.tool_home / "skills").mkdir() or (self.tool_home / "skills/SKILL.md").write_text(""),
            "skills as a link": lambda: (self.tool_home / "skills").symlink_to(other),
            "plugins as a file": lambda: (self.tool_home / "plugins").write_text(""),
        }

        for name, prepare in cases.items():
            with self.subTest(case=name):
                prepare()

                self.assert_not_run(self.run_review(), "unsafe_tool_home")

                for entry in ("skills", "plugins"):
                    path = self.tool_home / entry

                    if path.is_symlink() or path.is_file():
                        path.unlink()
                    elif path.exists():
                        shutil.rmtree(path)

        self.assert_nothing_started()

        for name in ("skills/.system", "plugins/.remote-plugin-install-staging", "plugins/cache"):
            (self.tool_home / name).mkdir(parents=True)

        self.assertEqual(self.run_review()["status"], "done")

    def test_every_directory_on_the_way_to_the_home_is_the_users_alone(self) -> None:
        # F10: from the home directory down, no link, no other owner and no group or other write.
        state = self.home / ".local/state"
        owned = state / "ifdev-agent-team"
        moved = self.tmp / "moved"
        real_lstat = os.lstat

        def foreign(path: object, *arguments: object, **options: object) -> object:
            status = real_lstat(path, *arguments, **options)

            if os.fspath(path) == str(state):
                return os.stat_result((*status[:4], os.geteuid() + 1, *status[5:]))

            return status

        cases = {
            ".local group writable": (lambda: (self.home / ".local").chmod(0o775), lambda: (self.home / ".local").chmod(0o755)),
            "state other writable": (lambda: state.chmod(0o757), lambda: state.chmod(0o755)),
            "a link on the way": (lambda: (owned.rename(moved), owned.symlink_to(moved)),
                                  lambda: (owned.unlink(), moved.rename(owned))),
        }

        for name, (prepare, restore) in cases.items():
            with self.subTest(case=name):
                prepare()

                self.assert_not_run(self.run_review(), "unsafe_tool_home")

                restore()

        with self.subTest(case="another owner on the way"):
            self.assert_not_run(self.run_review(patches=(("os", "lstat", foreign),)), "unsafe_tool_home")

        self.assert_nothing_started()
        self.assertEqual(self.run_review()["status"], "done")

    def test_a_login_check_that_hangs_or_is_killed_is_exit_error(self) -> None:
        # F16: it says nothing about the login, so it is not not_authenticated, and no model is called.
        for mode in ({"login_sleep": 30}, {"login_killed": True}):
            with self.subTest(mode=mode):
                self.set_mode(answer=answer(), **mode)

                self.assert_not_run(self.run_review(patches=(("sa_process", "PROBE_SECONDS", 1),)), "exit_error")

        self.assertEqual(len(self.records("probe")), 2)
        self.assertEqual(self.records(), [])


class OutputTests(CodexTestCase):
    """AC1, AC2, AC4, cycle 2 (F14, F15): long event streams and the verified efforts."""

    def test_a_long_stream_of_events_keeps_a_valid_answer(self) -> None:
        # F14: more than 3 MiB of events, past the 2 MiB bound of a standard output that holds the answer.
        self.set_mode(events=800, answer=answer())

        self.assertEqual(self.run_review()["status"], "done")

    def test_a_failure_at_the_end_of_a_long_stream_is_still_recognized(self) -> None:
        # F14: the tail of the events is kept for the failure.
        self.set_mode(events=800, fail="The 'synthetic-model-1' model is not supported when using Codex with a ChatGPT account.")

        self.assert_not_run(self.run_review(), "model_unavailable")

    def test_the_verified_efforts_reach_codex(self) -> None:
        # F15: max and ultra (codex-cli 0.167.2); the model may refuse one, which is exit_error.
        for effort in ("max", "ultra", "minimal"):
            with self.subTest(effort=effort):
                self.write_settings(self.settings_text(review=f"- [x] Review: Codex, effort `{effort}`"))
                self.run_review()

                self.assertIn(f'model_reasoning_effort="{effort}"', self.records()[-1]["argv"])


class Cycle2PreviousTests(CodexTestCase):
    """AC8, AC9, cycle 2 (F13, F17): the largest result comes back as earlier findings, and the schema of the answer
    asks for the confirmations."""

    def test_the_largest_valid_result_comes_back_as_earlier_findings(self) -> None:
        # F13: 30 findings at every bound, of characters that JSON escapes as surrogate pairs.
        wide = "\U0001d538"
        findings = [finding(title=wide * 200, explanation=wide * 2000, suggestion=wide * 2000, file=wide * 500)
                    for _ in range(30)]
        text = json.dumps({"completed": True, "summary": wide * 2000, "findings": findings}, ensure_ascii=False)
        self.set_mode(answer_bytes=text.encode("utf-8").hex())
        first = self.run_review()

        self.assertEqual(first["status"], "done")
        path = self.tmp / "previous.json"
        path.write_text(json.dumps({"findings": [{"id": f"S{index}", **item}
                                                 for index, item in enumerate(first["result"]["findings"], 1)]}))
        self.assertGreater(path.stat().st_size, 1024 * 1024)
        self.set_mode(answer=answer(findings=[], confirmations=[{"id": "S30", "status": "fixed", "note": ""}]))
        second = self.run_review("--previous", str(path))

        self.assertEqual((second["status"], second["result"]["confirmations"][0]["id"]), ("done", "S30"))

        with self.subTest(case="past the bound"):
            path.write_text(json.dumps({"findings": []}) + " " * (2 * 1024 * 1024))
            status, output, errors = self.call("run", "--kind", "review", "--conductor", "claude", "--repo", str(self.repo),
                                               "--base", self.base, "--brief", str(self.brief), "--previous", str(path),
                                               adapters=RUNTIME)

            self.assertEqual((status, output), (2, ""))
            self.assertIn("error: the previous findings file is too large", errors)

    def test_a_text_that_redaction_makes_too_long_is_cut_to_its_bound(self) -> None:
        # F13, F25: a result keeps every text within its bound, so that it is valid as earlier findings; the answer is
        # kept. The cut ends inside a redaction ("pwd=["), which the earlier findings redact and cut again.
        self.set_mode(answer=answer(findings=[finding(explanation="pwd=x " * 333)]))
        first = self.run_review()

        self.assertEqual(first["status"], "done")
        explanation = first["result"]["findings"][0]["explanation"]
        self.assertEqual(len(explanation), 2000)
        self.assertTrue(explanation.startswith("pwd=[redacted] "))
        self.assertNotIn("pwd=x", explanation)

        path = self.tmp / "previous.json"
        path.write_text(json.dumps({"findings": [{"id": "S1", **first["result"]["findings"][0]}]}))
        self.set_mode(answer=answer(findings=[], confirmations=[{"id": "S1", "status": "fixed", "note": ""}]))
        second = self.run_review("--previous", str(path))

        self.assertEqual((second["status"], second["result"]["confirmations"][0]["id"]), ("done", "S1"))

    def test_with_earlier_findings_the_schema_itself_lists_confirmations(self) -> None:
        # F17
        def schema(prompt: str) -> str:
            return prompt.split("with exactly these keys:\n", 1)[1].split("\nAt most 30 findings", 1)[0]

        self.run_review()
        self.assertNotIn("confirmations", schema(self.records()[0]["prompt"]))

        path = self.tmp / "previous.json"
        path.write_text(json.dumps({"findings": [{"id": "S1", **finding()}]}))
        self.set_mode(answer=answer(confirmations=[]))
        self.run_review("--previous", str(path))
        prompt = self.records()[-1]["prompt"]

        self.assertIn('"confirmations": [{"id": "S1", "status": "fixed", "not_fixed" or "unclear", "note": "text"}]}',
                      schema(prompt))
        self.assertNotIn("fourth key", prompt)


class Cycle2ConsentTests(CodexTestCase):
    """AC13, cycle 2 (F1 to F4): the provider, what the line allows, how to stop, what else is sent and what Codex
    keeps on this computer."""

    def unlisted(self) -> None:
        self.write_settings(self.settings_text(projects="- [x] `/srv/other` origin `github.com/example/other`"))

    def test_the_consent_text_names_the_provider_the_revocation_and_what_codex_keeps(self) -> None:
        self.unlisted()
        text = self.plan()["project"]["consent_text"]

        for part in ("its provider, OpenAI", "what was sent stays with OpenAI", "whichever it is at the time of a review",
                     "not Codex in particular", "untick the line (- [ ])", "write second-ai: off",
                     "every new file that Git does not ignore, whole", "check `git status` before a review",
                     "from the second review cycle on the findings of Codex's earlier answer",
                     "Codex keeps its own files in its dedicated home", "its login, a login log",
                     "no content of a review kept there", "the toolkit deletes nothing in it"):
            self.assertIn(part, text)

        self.assertTrue(text.isascii())

    def test_an_adapter_without_local_files_says_nothing_about_them(self) -> None:
        self.unlisted()
        text = self.plan(adapters=self.adapters)["project"]["consent_text"]

        self.assertIn("its provider, Synthetic Provider", text)
        self.assertNotIn("dedicated home", text)
        self.assertNotIn("deletes nothing", text)


class InterpreterOrderTests(CodexTestCase):
    """AC10, AC15, cycle 2 (F12, main agent's decision): plan refuses the interpreter only once the settings ask for a
    second validation of Review; run refuses it before anything else."""

    VENV = ("sys", "prefix", "/nonexistent/synthetic-venv")

    def test_plan_without_a_second_validation_is_the_usual_one_in_a_virtual_environment(self) -> None:
        self.write_settings(self.settings_text(review="- [ ] Review: Codex"))
        status, output, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo), adapters=RUNTIME,
                                           patches=(self.VENV,))

        self.assertEqual((status, errors), (0, ""))
        self.assertEqual(json.loads(output)["second_validation"]["review"]["state"], "off")

        (self.home / ".config/ifdev-agent-team/config.md").unlink()
        status, output, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo), adapters=RUNTIME,
                                           patches=(self.VENV,))

        self.assertEqual((status, errors, json.loads(output)["settings"]), (0, "", "no_file"))

    def test_run_refuses_a_virtual_environment_before_reading_the_settings(self) -> None:
        (self.home / ".config/ifdev-agent-team/config.md").unlink()
        status, output, errors = self.call("run", "--kind", "review", "--conductor", "claude", "--repo", str(self.repo),
                                           "--base", self.base, "--brief", str(self.brief), adapters=RUNTIME,
                                           patches=(self.VENV,))

        self.assertEqual((status, output, errors), (2, "", INTERPRETER))
