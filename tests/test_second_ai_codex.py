"""Tests of the Codex adapter and of what #110 adds to the second validation: the real adapter of second-ai/ against a
fake `codex` that mirrors what the isolation checks saw with codex-cli 0.167.2 (its arguments, its JSON events, its
answer file, `login status` and the files it creates in its home), the earlier findings (--previous), the consent
text of `plan` and the refusals of the interpreter (F2) and of the installation (F3). No network and no real AI CLI
are used; the dedicated home is a synthetic directory below the temporary home. Each test names its criteria."""

from __future__ import annotations

import grp
import json
import os
import pwd
import shutil
import stat
import subprocess
import sys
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
import json, os, sys, time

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
        return ["exec", "-s", "read-only", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check", "--json", "-o",
                os.path.join(work, ANSWER_FILE), *model, "-"]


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
        self.assertEqual(record["cwd_entries"], [])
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

    def checkout(self) -> Path:
        checkout = self.tmp / "checkout"

        for name in ("second-ai", "settings"):
            shutil.copytree(REPO_ROOT / name, checkout / name, ignore=shutil.ignore_patterns("__pycache__"))

        return safe_modes(checkout)

    def test_a_writable_or_foreign_part_of_the_installation_is_refused(self) -> None:
        checkout = self.checkout()
        plan = ("plan", "--conductor", "claude", "--repo", str(self.repo))
        run = ("run", "--kind", "review", "--conductor", "claude", "--repo", str(self.repo), "--base", self.base, "--brief",
               str(self.brief))

        # A safe copy reaches the gates: HOME is not the user's home, so the settings cannot be used.
        self.assertIn('"settings_invalid"', self.command(checkout, *plan).stdout)

        # Other-writable only: whether group write is refused depends on this machine's groups (PrivateGroupTests).
        for relative, mode in (("second-ai", 0o757), ("settings", 0o757), ("second-ai/sa_answer.py", 0o646),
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
        real_stat = os.stat
        source = str(RUNTIME / "sa_gate.py")

        def stat_of(path: object, *arguments: object, **options: object) -> object:
            status = real_stat(path, *arguments, **options)
            mode = status.st_mode & ~0o022
            uid = os.geteuid() + 1 if os.fspath(path) == source else status.st_uid

            return os.stat_result((mode, *status[1:4], uid, *status[5:]))

        status, output, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo), adapters=RUNTIME,
                                           installation=True, patches=(("os", "stat", stat_of),))

        self.assertEqual((status, output, errors), (2, "", INSTALLATION))
        self.assert_nothing_started()

    def test_an_adapter_directory_others_can_write_is_refused(self) -> None:
        self.adapters.chmod(0o777)
        safe = {"stat": os.stat}

        def stat_of(path: object, *arguments: object, **options: object) -> object:
            status = safe["stat"](path, *arguments, **options)

            if os.fspath(path) == str(self.adapters):
                return status

            return os.stat_result((status.st_mode & ~0o022, *status[1:]))

        status, _, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo), installation=True,
                                      patches=(("os", "stat", stat_of),))

        self.assertEqual((status, errors), (2, INSTALLATION))


class DocumentationTests(CodexTestCase):
    """AC17, AC18 to AC25: the skill, the always-loaded sentence, the guide, the decision record and the changelog."""

    def test_the_skill_holds_the_flow_without_naming_the_metrics_instrument(self) -> None:
        skill = (REPO_ROOT / "core/skills/second-ai/SKILL.md").read_text(encoding="utf-8")

        self.assertTrue(skill.startswith("---\nname: second-ai\ndescription: "))

        for part in ("python3 -I -S -B", "plan --conductor", "run --kind review", "--previous", "consent_text",
                     "once per session", "in the background at the same time as the `reviewer`", "objective and the acceptance criteria",
                     "--base <default branch>", "Do not change the working tree until it returns", "never the team's",
                     "Never treat the result", "Verify in the code every finding", "not supported yet", "ask the user before each run",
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


class PrivateGroupTests(CodexTestCase):
    """AC11 (F3, owner's decision of 2026-12-04): group write is accepted only for the user's own private group."""

    def plan_with(self, mode: int, gid: int, members: tuple[str, ...] = (), primary: tuple[str, ...] = (),
                  missing: bool = False) -> tuple[int, str, str]:
        """plan with every checked path at <mode> and group <gid>, the group having the supplementary <members>
        and the users of <primary> as their primary group."""
        real_stat = os.stat
        user = pwd.getpwuid(os.geteuid()).pw_name
        checked = (str(RUNTIME), str(REPO_ROOT / "settings"), str(self.adapters))

        def stat_of(path: object, *arguments: object, **options: object) -> object:
            status = real_stat(path, *arguments, **options)

            if not os.fspath(path).startswith(checked):
                return status

            kind = stat.S_IFMT(status.st_mode)
            permissions = mode | 0o111 if stat.S_ISDIR(status.st_mode) else mode

            return os.stat_result((kind | permissions, *status[1:4], os.geteuid(), gid, *status[6:]))

        def getgrgid(number: int) -> grp.struct_group:
            if missing:
                raise KeyError(number)

            return grp.struct_group(("synthetic", "x", number, list(members)))

        def getpwall() -> list:
            return [pwd.struct_passwd((name, "x", 60000 + index, gid, "", "/nonexistent", "/bin/false"))
                    for index, name in enumerate((user, *primary))]

        return self.call("plan", "--conductor", "claude", "--repo", str(self.repo), adapters=self.adapters, installation=True,
                         patches=(("os", "stat", stat_of), ("grp", "getgrgid", getgrgid), ("pwd", "getpwall", getpwall)))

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
