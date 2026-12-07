"""Fixtures of the second validation's engine tests (issue #109): temporary homes and Git repositories, a fake AI
CLI that reports what it received and does what its mode file says, and one synthetic adapter that exists only
here, bound to an AI the settings registry already knows. No network and no real AI CLI are ever used."""

from __future__ import annotations

import contextlib
import importlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from collections.abc import Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
RUNTIME = REPO_ROOT / "second-ai"
SETTINGS_DIR = REPO_ROOT / "settings"

for directory in (RUNTIME, SETTINGS_DIR):
    if str(directory) not in sys.path:
        sys.path.insert(0, str(directory))

GIT = shutil.which("git", path="/usr/bin:/bin:/usr/local/bin:/opt/homebrew/bin") or "git"
# The interpreter of the real command in a subprocess: plan and run refuse one of a virtual environment, which the
# development tools may be.
PYTHON = getattr(sys, "_base_executable", None) or sys.executable
OPTIONS = ("-I", "-S", "-B")
SETTINGS = ".config/ifdev-agent-team/config.md"
ORIGIN = "github.com/example/app"
MODEL = "synthetic-model-1"
BRIEF = "Objective: synthetic objective 51c2.\nCriteria: AC1 the synthetic thing works."
# Values only for checking that they never reach the child; none of them is a credential.
SECRETS = {
    "GH_TOKEN": "synthetic-gh-value", "GITHUB_TOKEN": "synthetic-github-value", "OPENAI_API_KEY": "synthetic-openai-value",
    "ANTHROPIC_API_KEY": "synthetic-anthropic-value", "SSH_AUTH_SOCK": "/nonexistent/synthetic-agent.sock",
    "HTTPS_PROXY": "http://synthetic-proxy.invalid:3128", "https_proxy": "http://synthetic-proxy.invalid:3128",
    "HTTP_PROXY": "http://synthetic-proxy.invalid:3128", "ALL_PROXY": "http://synthetic-proxy.invalid:3128",
    "NO_PROXY": "synthetic.invalid",
}
# The sandboxes of the synthetic adapter, as the Codex adapter declares them.
SANDBOXES = '{"read_only": None, "scratch_write": ("linux",)}'
MODULE_NAMES = ("second_ai", "toolkit_settings", "ts_schema", "ts_read", "ts_parse", "sa_adapters", "sa_answer", "sa_change",
                "sa_gate", "sa_git", "sa_guard", "sa_phases", "sa_process", "sa_project", "sa_prompt", "sa_roles", "sa_run",
                "sa_tests")

ADAPTER = '''\
"""A synthetic adapter, defined only in the tests: the contract of sa_adapters.py, for a fake CLI."""
import json

from sa_adapters import Answer, Command

READ_SCOPE = "{read_scope}"
VERIFIED = "verified on a synthetic date, synthetic-cli 0.0.0"
PROVIDER = "Synthetic Provider"
LOCAL_DATA = ""
STDOUT_TAIL = None
SANDBOXES = {sandboxes}


def preflight(job, probe):
    return None if probe(["auth-status"]).returncode == 0 else "not_authenticated"


def command(job):
    return Command(("review", "--model", job.model or "-", "--effort", job.effort or "-", "--repository", job.repository),
                   {{"SYNTHETIC_TOOL_HOME": job.scratch}})


def parse(job, completed):
    data = json.loads(completed.stdout)

    if not isinstance(data, dict) or not isinstance(data.get("answer"), str):
        raise ValueError("no answer")

    return Answer(data["answer"], data.get("model"))


def failure(completed):
    return None
'''

FAKE_CLI = '''\
#!{python} -IS
"""A fake AI CLI: reports what it received, then follows its mode file."""
import json, os, stat, subprocess, sys, time

REPORTS = {reports!r}
with open({mode!r}) as stream:
    MODE = json.load(stream)


def report(record):
    with open(os.path.join(REPORTS, "%d-%d.json" % (time.time_ns(), os.getpid())), "w") as stream:
        json.dump(record, stream)


arguments = sys.argv[1:]

if arguments[:1] == ["auth-status"]:
    report({{"kind": "probe", "argv": arguments, "env": dict(os.environ)}})
    sys.exit(MODE.get("auth", 0))

prompt = sys.stdin.buffer.read().decode("utf-8", "replace")
home = os.environ.get("HOME", "")
report({{
    "kind": "run", "argv": arguments, "executable": sys.argv[0], "env": dict(os.environ), "cwd": os.getcwd(),
    "cwd_entries": os.listdir("."), "cwd_mode": stat.S_IMODE(os.stat(".").st_mode),
    "home_entries": os.listdir(home) if os.path.isdir(home) else None,
    "home_mode": stat.S_IMODE(os.stat(home).st_mode) if os.path.isdir(home) else None,
    "parent_mode": stat.S_IMODE(os.stat("..").st_mode), "prompt": prompt, "pgid": os.getpgid(0), "pid": os.getpid(),
}})

for action in MODE.get("actions", []):
    if action[0] == "write":
        with open(action[1], "a") as stream:
            stream.write(action[2])
    elif action[0] == "rewrite":
        # The same size, and the modification time put back: only the change time tells.
        status = os.stat(action[1])
        with open(action[1], "r+") as stream:
            stream.write(action[2])
        os.utime(action[1], ns=(status.st_atime_ns, status.st_mtime_ns))
    elif action[0] == "touch":
        os.utime(action[1])
    elif action[0] == "remove":
        os.remove(action[1])
    elif action[0] == "chmod":
        os.chmod(action[1], action[2])
    elif action[0] == "makedirs":
        os.makedirs(action[1], exist_ok=True)
    elif action[0] == "run":
        subprocess.run(action[1], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    elif action[0] == "child":
        child = subprocess.Popen([sys.executable, "-IS", "-c", "import time; time.sleep(600)"])
        with open(action[1], "w") as stream:
            stream.write(str(child.pid))
    elif action[0] == "sleep":
        time.sleep(action[1])
    elif action[0] == "stdout":
        sys.stdout.write("x" * action[1])
        sys.stdout.flush()
    elif action[0] == "stderr":
        sys.stderr.write("x" * action[1])
        sys.stderr.flush()

if "raw" in MODE:
    sys.stdout.write(MODE["raw"])
else:
    sys.stdout.write(json.dumps({{"answer": MODE.get("answer", ""), "model": MODE.get("model")}}))

sys.exit(MODE.get("exit", 0))
'''


def answer(**fields: Any) -> str:
    """A valid answer of the second AI, with <fields> replaced."""
    value = {"completed": True, "summary": "Checked the synthetic change.", "findings": [finding()]}
    value.update(fields)

    return json.dumps(value)


def finding(**fields: Any) -> dict[str, Any]:
    value = {"kind": "defect", "severity": "medium", "file": "app.txt", "line": 1, "title": "Synthetic finding",
             "explanation": "The synthetic line is wrong.", "suggestion": "Fix the synthetic line."}
    value.update(fields)

    return value


def git(directory: Path, *arguments: str) -> str:
    env = {"PATH": "/usr/bin:/bin", "HOME": str(directory), "GIT_CONFIG_NOSYSTEM": "1", "LC_ALL": "C"}
    command = [GIT, "-C", str(directory), "-c", "user.name=Synthetic", "-c", "user.email=synthetic@example.invalid",
               "-c", "init.defaultBranch=main", "-c", "commit.gpgSign=false", *arguments]

    return subprocess.run(command, env=env, capture_output=True, text=True, check=True, timeout=60).stdout


@contextlib.contextmanager
def engine() -> Iterator[Any]:
    """The command's module in this process, with its own source finder, as python3 -I -S -B would load it. Every
    module of the engine and of the settings is loaded again, and the ones of other tests come back afterwards. The
    interpreter counts as the system's, also when the tests run in a virtual environment."""
    current = {flag: getattr(sys.flags, flag) for flag in dir(sys.flags) if isinstance(getattr(sys.flags, flag), int)}
    flags = SimpleNamespace(**{**current, "isolated": 1, "no_site": 1})

    with mock.patch.object(sys, "flags", flags), mock.patch.object(sys, "pycache_prefix", None), \
            mock.patch.object(sys, "meta_path", [*sys.meta_path]), mock.patch.dict(sys.modules), \
            mock.patch.object(sys, "prefix", sys.base_prefix):
        for name in MODULE_NAMES:
            sys.modules.pop(name, None)

        yield importlib.import_module("second_ai")


def safe_modes(root: Path) -> Path:
    """<root> with group and other write permission removed from every directory and file: a copy of the checkout
    that the installation check of plan and run accepts, whatever the umask."""
    for path in (root, *root.rglob("*")):
        path.chmod(path.stat().st_mode & 0o755)

    return root


def module(name: str) -> Any:
    """A module of the engine, inside engine()."""
    return importlib.import_module(name)


class EngineTestCase(unittest.TestCase):
    """A home with a valid settings file that allows the repository, a repository with one commit and an origin,
    the synthetic adapter bound to Codex, and the fake `codex` first in PATH."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="second-ai-engine-")).resolve()
        self.addCleanup(self._remove, self.tmp)
        self.home = self.tmp / "home"
        self.home.mkdir(mode=0o700)
        self.repo = self.tmp / "repo dir"
        self.repo.mkdir()
        git(self.repo, "init", "--quiet")
        (self.repo / "app.txt").write_text("line one\n")
        (self.repo / ".gitignore").write_text("*.env\nignored/\n")
        git(self.repo, "add", "app.txt", ".gitignore")
        git(self.repo, "commit", "--quiet", "-m", "base")
        git(self.repo, "remote", "add", "origin", f"https://{ORIGIN}.git")
        self.base = git(self.repo, "rev-parse", "HEAD").strip()
        self.adapters = self.tmp / "adapters"
        self.adapters.mkdir()
        self.write_adapter()
        self.bin = self.tmp / "bin"
        self.bin.mkdir()
        self.reports = self.tmp / "reports"
        self.reports.mkdir()
        self.mode = self.tmp / "mode.json"
        self.set_mode(answer=answer(), model=MODEL)
        self.write_cli()
        self.brief = self.tmp / "brief.md"
        self.brief.write_text(BRIEF)
        self.scratch_base = self.tmp / "scratch base"
        self.scratch_base.mkdir()
        self.write_settings()
        self.env = {"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "LANG": "C.UTF-8", **SECRETS}

    @staticmethod
    def _remove(path: Path) -> None:
        for directory, subdirectories, _ in os.walk(path):
            for name in subdirectories:
                with contextlib.suppress(OSError):
                    os.chmod(os.path.join(directory, name), 0o700)

        shutil.rmtree(path, ignore_errors=True)

    def write_adapter(self, read_scope: str = "project_only", sandboxes: str = SANDBOXES) -> None:
        adapter = self.adapters / "sa_adapter_codex.py"
        adapter.write_text(ADAPTER.format(read_scope=read_scope, sandboxes=sandboxes))
        # The modes the installation check of plan and run requires, whatever the umask of the tests.
        adapter.chmod(0o600)
        self.adapters.chmod(0o700)

    def write_cli(self, directory: Path | None = None) -> Path:
        cli = (directory or self.bin) / "codex"
        cli.write_text(FAKE_CLI.format(python=sys.executable, reports=str(self.reports), mode=str(self.mode)))
        cli.chmod(0o755)

        return cli

    def set_mode(self, **mode: Any) -> None:
        self.mode.write_text(json.dumps(mode))

    def settings_text(self, review: str = f"- [x] Review: Codex, model `{MODEL}`, effort `medium`",
                      projects: str | None = None) -> str:
        projects = f"- [x] `{self.repo}` origin `{ORIGIN}`" if projects is None else projects

        return f"# Toolkit settings v1\n\n## AIs\n- [x] Claude\n- [x] Codex\n\n## Second validation\n{review}\n\n## Projects\n{projects}\n"

    def write_settings(self, text: str | None = None, mode: int = 0o600) -> Path:
        path = self.home / SETTINGS

        for directory in (path.parent.parent, path.parent):
            directory.mkdir(exist_ok=True)
            directory.chmod(0o700)

        path.write_text(self.settings_text() if text is None else text)
        path.chmod(mode)

        return path

    def records(self, kind: str = "run") -> list[dict[str, Any]]:
        found = []

        for path in sorted(self.reports.iterdir()):
            record = json.loads(path.read_text())

            if record["kind"] == kind:
                found.append(record)

        return found

    def call(self, *arguments: str, env: dict[str, str] | None = None, home: Path | None = None,
             adapters: Path | None = None, timeout: float | None = 30, patches: tuple = (),
             installation: bool = False, refused: tuple[str, ...] = (), platform: str = "linux") -> tuple[int, str, str]:
        """The command in this process: (exit status, stdout, stderr). The modes of this checkout's files depend on
        the umask of whoever cloned it, so the installation check runs only with <installation>; its own tests use a
        copy of the checkout. The temporary directories of the tests are below /tmp, so no root is <refused> to a
        writing sandbox unless a test says so, and the platform is <platform> whatever the host is."""
        output, errors = io.StringIO(), io.StringIO()

        with engine() as command, mock.patch.dict(os.environ, self.env if env is None else env, clear=True), \
                mock.patch.object(tempfile, "tempdir", str(self.scratch_base)), contextlib.ExitStack() as stack:
            if not installation:
                stack.enter_context(mock.patch.object(command, "_check_installation", lambda directory: None))

            for target, name, value in patches:
                stack.enter_context(mock.patch.object(module(target), name, value))

            with contextlib.redirect_stdout(output), contextlib.redirect_stderr(errors):
                status = command.main(list(arguments), str(home or self.home), adapter_directory=str(adapters or self.adapters),
                                      timeout_seconds=timeout, writable_refused=refused, platform=platform)

        return status, output.getvalue(), errors.getvalue()

    def run_review(self, *extra: str, conductor: str = "claude", repo: Path | None = None, **options: Any) -> dict[str, Any]:
        """`run --kind review`, which must print exactly one JSON object and exit 0."""
        status, output, errors = self.call("run", "--kind", "review", "--conductor", conductor, "--repo", str(repo or self.repo),
                                           "--base", self.base, "--brief", str(self.brief), *extra, **options)

        self.assertEqual((status, errors), (0, ""), output)
        self.assertEqual(output.count("\n"), 1, output)

        return json.loads(output)

    def plan(self, conductor: str = "claude", repo: Path | None = None, **options: Any) -> dict[str, Any]:
        status, output, errors = self.call("plan", "--conductor", conductor, "--repo", str(repo or self.repo), **options)

        self.assertEqual((status, errors), (0, ""), output)

        return json.loads(output)

    def assert_not_run(self, result: dict[str, Any], reason: str) -> None:
        self.assertEqual((result["status"], result["reason"], result["result"]), ("not_run", reason, None), result)

    def assert_nothing_started(self) -> None:
        self.assertEqual(list(self.reports.iterdir()), [])

    def assert_scratch_removed(self) -> None:
        self.assertEqual(list(self.scratch_base.iterdir()), [])
