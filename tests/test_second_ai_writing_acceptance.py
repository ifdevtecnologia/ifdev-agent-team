"""Acceptance tests of the tests a verification proposes (issue #111, slice S2), written by QA from the acceptance
criteria: the whole flow from `run` to `apply` through the real Codex adapter and through the real process (AC8, AC11,
AC17), `apply` once the working tree and HEAD moved on (AC11), a refused set that keeps the states end to end for the
content checks (AC9), the bytes and digests the main agent compares (AC8, AC17), review results unchanged with the
new-tests line ticked (AC14), and `check` and `plan` read from a synthetic settings file (AC1, AC2). They use the
synthetic adapter or the real Codex adapter against the fake CLIs of tests/second_ai_support.py and
tests/test_second_ai_codex.py, with temporary homes and Git repositories and an injected platform: no network, no real
AI CLI, and every value is synthetic. Each test names the acceptance criteria it covers."""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import subprocess
from pathlib import Path

from second_ai_support import MODEL, OPTIONS, PYTHON, REPO_ROOT, answer, git, safe_modes
from test_second_ai_testing import (
    REVIEW_LINE,
    TESTING_LINE,
    WORKSPACE_WRITE,
    CodexTestingCase,
    state,
    suggested,
    testing_answer,
)
from test_second_ai_writing import CONTENT, WRITING_LINE, WritingCase, proposed, writing_answer

# Never printed by run or apply: neither the content of a proposed file nor the path of a refused one.
MARKER = "synthetic-marker-9c1d"
SECOND = "def test_second():\n    assert 'x'.upper() == 'X'\n"
# CRLF line ends and a non-ASCII character: apply writes the staged bytes as they are.
UNICODE = "def test_unicode():\r\n    assert 'ação'.upper() == 'AÇÃO'\r\n"


def sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class FlowAcceptanceTests(WritingCase):
    """AC8, AC11, AC17: run stages the set, the main agent checks the digests, apply writes only the approved files."""

    def test_ac8_ac11_ac17_run_then_apply_writes_the_approved_bytes_and_leaves_nothing_behind(self) -> None:
        tests = [proposed(content=UNICODE), proposed("tests/test_rejected.py", SECOND),
                 proposed("web/flow.spec.ts", "it('flows', () => {});\n", ["AC1", "AC2"])]
        staged = self.stage(tests)
        directory = Path(staged["directory"])

        # AC17 (F27): what the reviewer read is what the result lists.
        for item in staged["files"]:
            self.assertEqual(sha256((directory / "files" / item["path"]).read_bytes()), item["sha256"])

        result = self.apply(staged, self.accept(staged, ["tests/test_new.py", "web/flow.spec.ts"]))

        self.assertEqual(result, {"v": 1, "kind": "apply", "status": "applied", "reason": None,
                                  "files": ["tests/test_new.py", "web/flow.spec.ts"]})
        written = (self.repo / "tests" / "test_new.py").read_bytes()
        self.assertEqual(written, UNICODE.encode("utf-8"))
        self.assertEqual(sha256(written), staged["files"][0]["sha256"])
        self.assertFalse((self.repo / "tests" / "test_rejected.py").exists())
        self.assertFalse(os.path.lexists(directory))
        self.assertEqual(sorted(git(self.repo, "status", "--porcelain", "--untracked-files=all").splitlines()),
                         ["?? tests/test_new.py", "?? web/flow.spec.ts"])

        # The next verification finds no staging left, and the applied files count as part of the change.
        self.set_mode(answer=testing_answer(), model=MODEL)
        self.lines(TESTING_LINE)
        after = self.run_testing()

        self.assertEqual((after["status"], after["leftover_staged"], after["leftover_scratch"]), ("done", [], []))
        self.assertEqual(after["changed_files"], 2)

    def test_ac11_the_same_staging_applies_only_once(self) -> None:
        # AC11: a replay finds no staging, writes nothing more and changes nothing already written.
        staged = self.stage([proposed()])
        accept = self.accept(staged)

        self.assertEqual(self.apply(staged, accept)["status"], "applied")
        (self.repo / "tests" / "test_new.py").write_text("edited by the user\n")

        self.assert_refused(self.apply(staged, accept), "staged_changed")
        self.assertEqual((self.repo / "tests" / "test_new.py").read_text(), "edited by the user\n")

    def test_ac11_apply_removes_only_its_own_staging(self) -> None:
        # AC11: another verification's staging stays for its own apply.
        first = self.stage([proposed()])
        second = self.stage([proposed("tests/test_other.py", SECOND)])

        self.assertEqual(self.apply(first)["files"], ["tests/test_new.py"])
        self.assertTrue(os.path.isdir(second["directory"]))
        self.assertEqual(self.apply(second)["files"], ["tests/test_other.py"])
        self.assertEqual(list(self.scratch_base.iterdir()), [])

    def test_ac11_apply_from_a_subdirectory_writes_relative_to_the_top_of_the_repository(self) -> None:
        # AC11: --repo may name any directory of the working tree, as the guide's `--repo .` does.
        staged = self.stage([proposed()])
        arguments = self.apply_arguments(staged["directory"], self.accept(staged))
        arguments[arguments.index("--repo") + 1] = str(self.repo / "web")
        status, output, errors = self.call(*arguments)

        self.assertEqual((status, errors, json.loads(output)["status"]), (0, "", "applied"), output)
        self.assertEqual((self.repo / "tests" / "test_new.py").read_text(), CONTENT)
        self.assertFalse((self.repo / "web" / "tests").exists())

    def test_ac11_a_staging_of_another_repository_is_refused_in_this_one(self) -> None:
        # AC11: the manifest names the repository it was staged for; another allowed project with the same layout
        # gets nothing.
        other = self.tmp / "other repo"
        shutil.copytree(self.repo, other, symlinks=True)
        git(other, "remote", "set-url", "origin", "https://github.com/example/other.git")
        self.lines(TESTING_LINE, WRITING_LINE, projects=f"- [x] `{self.repo}` origin `github.com/example/app`\n"
                                                        f"- [x] `{other}` origin `github.com/example/other`")
        staged = self.stage([proposed()])
        arguments = self.apply_arguments(staged["directory"], self.accept(staged))
        arguments[arguments.index("--repo") + 1] = str(other)
        status, output, errors = self.call(*arguments)

        self.assertEqual((status, errors), (0, ""), output)
        self.assert_refused(json.loads(output), "staged_changed")
        self.assertFalse((other / "tests" / "test_new.py").exists())
        self.assertFalse((self.repo / "tests" / "test_new.py").exists())
        self.assertFalse(os.path.lexists(staged["directory"]))


class MovedTreeAcceptanceTests(WritingCase):
    """AC11: apply checks the rule against the current tree and the manifest's base, whatever happened since run."""

    def test_ac11_unrelated_commits_and_edits_after_run_do_not_stop_apply(self) -> None:
        staged = self.stage([proposed()])
        (self.repo / "src" / "app.py").write_text("VALUE = 2\n")
        git(self.repo, "commit", "--quiet", "-am", "later")
        (self.repo / "app.txt").write_text("edited, not committed\n")

        self.assertNotEqual(git(self.repo, "rev-parse", "HEAD").strip(), self.base)
        self.assertEqual(self.apply(staged)["status"], "applied")
        self.assertEqual((self.repo / "tests" / "test_new.py").read_text(), CONTENT)

    def test_ac11_the_family_is_read_at_the_base_of_the_manifest(self) -> None:
        # The tracked test that made the directory a place for tests was removed after the base: still accepted.
        staged = self.stage([proposed()])
        # Another file keeps the directory, which Git would remove with its last file.
        (self.repo / "tests" / "notes.txt").write_text("synthetic\n")
        git(self.repo, "rm", "--quiet", "tests/test_existing.py")
        git(self.repo, "commit", "--quiet", "-m", "remove")

        self.assertEqual(self.apply(staged)["status"], "applied")

    def test_ac11_a_target_created_or_a_parent_removed_since_run_refuses_everything(self) -> None:
        cases = {
            "target_exists": lambda: (self.repo / "tests" / "TEST_SECOND.py").write_text("mine\n"),
            "parent_unsafe": lambda: shutil.rmtree(self.repo / "web"),
        }

        for reason, change in cases.items():
            with self.subTest(reason=reason):
                git(self.repo, "reset", "--quiet", "--hard", self.base)
                git(self.repo, "clean", "--quiet", "-fdx")
                staged = self.stage([proposed(), proposed("tests/test_second.py", SECOND),
                                     proposed("web/moved.test.ts", "test('m');\n")])
                change()

                self.assert_refused(self.apply(staged), reason)
                self.assertFalse((self.repo / "tests" / "test_new.py").exists())
                self.assertFalse((self.repo / "tests" / "test_second.py").exists())
                self.assertFalse(os.path.lexists(staged["directory"]))


class RefusedSetAcceptanceTests(WritingCase):
    """AC9: a set refused for its content stages nothing, keeps every other part of the result and prints no value."""

    def test_ac9_a_credential_or_an_address_refuses_the_whole_set_and_keeps_the_states(self) -> None:
        cases = {
            "credential_pattern": CONTENT + f"API_KEY = '{MARKER}-0123456789'\n",
            "personal_data": CONTENT + f"EMAIL = '{MARKER}@mail.synthetic-refusal.com'\n",
        }
        criteria = [state("AC1", state="not_met", basis="read", evidence="no test"), state("AC2", state="blocked")]

        for reason, content in cases.items():
            with self.subTest(reason=reason):
                tests = [proposed(), proposed("tests/test_second.py", SECOND), proposed("web/x.test.ts", content)]
                self.set_mode(answer=writing_answer(tests, criteria=criteria, suggested_tests=[suggested()]), model=MODEL)
                status, output, errors = self.call(*self.run_arguments())
                result = json.loads(output)

                self.assertEqual((status, errors, result["status"], result["reason"]), (0, "", "done", None))
                self.assertEqual(result["result"]["criteria"], criteria)
                self.assertEqual(result["result"]["suggested_tests"], [suggested()])
                self.assertEqual(result["result"]["staged"], {"state": "refused", "reason": reason, "entry": 3,
                                                              "directory": None, "manifest": None, "files": []})
                self.assertNotIn("tests", result["result"])
                self.assertNotIn(MARKER, output)
                self.assertEqual(result["leftover_staged"], [])
                self.assert_scratch_removed()
                self.assert_tree_clean()

    def test_ac9_synthetic_addresses_of_reserved_domains_are_staged(self) -> None:
        content = CONTENT + "USERS = ['ana@example.com', 'bo@qa.example.org', 'cy@host.test', 'git@github.com:example/x.git']\n"
        staged = self.stage([proposed(content=content)])

        self.assertEqual(staged["files"][0]["sha256"], sha256(content.encode()))


class ReviewUnchangedAcceptanceTests(WritingCase):
    """AC14: with the new-tests line ticked, a review result has no staged part and its findings as before."""

    def test_ac14_a_review_with_the_new_tests_line_ticked_keeps_its_result(self) -> None:
        self.lines(REVIEW_LINE, TESTING_LINE, WRITING_LINE)
        self.set_mode(answer=answer(), model=MODEL)
        result = self.run_review()

        self.assertEqual(result["status"], "done", result)
        self.assertEqual(sorted(result["result"]), ["completed", "findings", "summary"])
        self.assertEqual(result["leftover_staged"], [])
        self.assertNotIn('"tests"', self.records()[-1]["prompt"])
        self.assert_scratch_removed()


class PlanAndCheckAcceptanceTests(WritingCase):
    """AC1, AC2: what check and plan say about the new-tests line, from the settings file alone."""

    def check_command(self) -> tuple[int, str, str]:
        return self.call("check")

    def test_ac1_check_reports_testing_running_and_the_new_tests_line_as_yes(self) -> None:
        status, output, errors = self.check_command()

        self.assertEqual((status, errors), (0, ""), output)
        self.assertIn("\n- Testing: Codex (runs when another AI conducts, in an allowed project)\n", output)
        self.assertIn("\n- Testing may write new tests: yes\n", output)
        self.assertNotIn("new tests: yes (", output)

    def test_ac1_ac2_the_new_tests_line_without_testing_is_refused_by_check_plan_and_run(self) -> None:
        self.lines("- [ ] Testing: Codex", WRITING_LINE)
        status, output, _ = self.check_command()

        self.assertEqual(status, 1, output)
        plan = self.plan()
        self.assertEqual(plan["settings"], "settings_invalid", plan)
        self.assertEqual(plan["second_validation"]["testing"], {"state": "not_run", "reason": "settings_invalid",
                                                                 "writing": False})
        self.assert_not_run(self.run_testing(), "settings_invalid")
        self.assert_nothing_started()

    def test_ac2_plan_says_writing_only_when_both_lines_are_ticked(self) -> None:
        cases = {(TESTING_LINE, WRITING_LINE): ("ready", True), (TESTING_LINE,): ("ready", False),
                 (REVIEW_LINE, "- [ ] Testing: Codex"): ("off", False)}

        for lines, (expected, writing) in cases.items():
            with self.subTest(lines=lines):
                self.lines(*lines)
                testing = self.plan()["second_validation"]["testing"]

                self.assertEqual(testing["state"], expected, testing)
                self.assertIs(testing["writing"], writing)

        # Testing stays independent of Review: a ticked Review never switches writing on.
        self.lines(REVIEW_LINE, TESTING_LINE)
        second = self.plan()["second_validation"]
        self.assertEqual((second["review"]["state"], second["testing"]["writing"]), ("ready", False))


class CodexFlowAcceptanceTests(CodexTestingCase):
    """AC8, AC11, AC15: the real Codex adapter against the fake codex, with writing on, from run to apply."""

    def setUp(self) -> None:
        super().setUp()
        self.lines(TESTING_LINE, WRITING_LINE)
        (self.repo / "tests").mkdir()
        (self.repo / "tests" / "test_existing.py").write_text(CONTENT)
        git(self.repo, "add", ".")
        git(self.repo, "commit", "--quiet", "-m", "tests")
        self.base = git(self.repo, "rev-parse", "HEAD").strip()

    def test_ac8_ac11_codex_proposes_a_test_that_is_staged_then_applied(self) -> None:
        self.set_mode(answer=writing_answer([proposed()]))
        result = self.run_testing()
        record = self.records()[-1]
        staged = result["result"]["staged"]

        self.assertEqual((result["status"], result["sandbox"], staged["state"]), ("done", "scratch_write", "staged"), result)
        self.assertEqual(record["argv"][1:1 + len(WORKSPACE_WRITE)], WORKSPACE_WRITE)
        self.assertIn('"tests": [{"path"', record["prompt"])
        self.assertFalse((self.repo / "tests" / "test_new.py").exists())
        accept = self.tmp / "accept.json"
        accept.write_text(json.dumps({"manifest": staged["manifest"], "paths": ["tests/test_new.py"]}))
        status, output, errors = self.call("apply", "--conductor", "claude", "--repo", str(self.repo), "--staged",
                                           staged["directory"], "--accept", str(accept), adapters=self.adapters)

        self.assertEqual((status, errors), (0, ""), output)
        self.assertEqual(json.loads(output)["files"], ["tests/test_new.py"])
        self.assertEqual((self.repo / "tests" / "test_new.py").read_text(), CONTENT)
        # apply starts no AI.
        self.assertEqual(len(self.records()), 1)
        self.assertEqual(list(self.scratch_base.iterdir()), [])


class ProcessFlowAcceptanceTests(WritingCase):
    """AC8, AC11, AC15: the real command in its own process, from a copy that the installation check accepts: run
    prints one JSON line with the staging, apply one JSON line with the files, both exit 0."""

    def command(self, *arguments: str) -> subprocess.CompletedProcess:
        checkout = self.tmp / "checkout"

        if not checkout.exists():
            for name in ("second-ai", "settings"):
                shutil.copytree(REPO_ROOT / name, checkout / name, ignore=shutil.ignore_patterns("__pycache__"))

            safe_modes(checkout)

        script = checkout / "second-ai" / "second_ai.py"
        # The temporary directories of the tests are below /tmp: no root is refused to the writing sandbox here.
        harness = (f"import functools, sys; sys.argv = ['second_ai.py', *sys.argv[1:]]; import importlib.util as u; "
                   f"s = u.spec_from_file_location('second_ai', {str(script)!r}); m = u.module_from_spec(s); "
                   f"sys.modules['second_ai'] = m; s.loader.exec_module(m); "
                   f"m.main = functools.partial(m.main, home={str(self.home)!r}, adapter_directory={str(self.adapters)!r}, "
                   f"timeout_seconds=60, writable_refused=(), platform='linux'); sys.exit(m.process())")
        env = {"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "LC_ALL": "C.UTF-8", "TMPDIR": str(self.scratch_base)}

        return subprocess.run([PYTHON, *OPTIONS, "-c", harness, *arguments], capture_output=True, encoding="utf-8",
                              env=env, cwd=self.tmp, timeout=120, check=False)

    def test_ac8_ac11_the_real_command_stages_then_applies(self) -> None:
        self.set_mode(answer=writing_answer([proposed(content=CONTENT + f"# {MARKER}\n")]), model=MODEL)
        completed = self.command(*self.run_arguments())

        self.assertEqual((completed.returncode, completed.stderr), (0, ""), completed.stdout)
        self.assertEqual(completed.stdout.count("\n"), 1)
        self.assertNotIn(MARKER, completed.stdout)
        staged = json.loads(completed.stdout)["result"]["staged"]
        self.assertEqual(staged["state"], "staged", staged)
        completed = self.command(*self.apply_arguments(staged["directory"], self.accept(staged)))

        self.assertEqual((completed.returncode, completed.stderr), (0, ""), completed.stdout)
        self.assertEqual(json.loads(completed.stdout), {"v": 1, "kind": "apply", "status": "applied", "reason": None,
                                                        "files": ["tests/test_new.py"]})
        self.assertEqual((self.repo / "tests" / "test_new.py").read_text(), CONTENT + f"# {MARKER}\n")
        self.assertEqual(list(self.scratch_base.iterdir()), [])

    def test_ac11_a_bad_accept_file_is_a_usage_error_and_keeps_the_staging(self) -> None:
        staged = self.stage([proposed()])
        accept = self.tmp / "accept.json"
        accept.write_text(json.dumps({"manifest": staged["manifest"], "paths": [MARKER, MARKER]}))
        completed = self.command(*self.apply_arguments(staged["directory"], accept))

        self.assertEqual((completed.returncode, completed.stdout), (2, ""))
        self.assertTrue(completed.stderr.startswith("error: the accept file is not valid\n"), completed.stderr[:200])
        self.assertNotIn(MARKER, completed.stderr)
        self.assertTrue(os.path.isdir(staged["directory"]))
        self.assertFalse((self.repo / "tests" / "test_new.py").exists())
