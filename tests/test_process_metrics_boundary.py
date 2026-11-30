"""The boundary and wiring of the extractor (issue #82, decision record 0007): imports, no network, never
installed, the tool configuration and the documentation."""

from __future__ import annotations

import ast
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import test_install
from process_metrics_support import (
    CONFIG,
    EXTRACTOR_DIR,
    MARKER,
    REPO,
    REPO_ROOT,
    SESSION,
    at,
    board,
    body,
    comment,
    header,
    issue,
    issue_line,
    json_lines,
    page,
    reply,
    said,
)

MODULES = sorted(EXTRACTOR_DIR.glob("*.py"))
SHARED = {"bench.csvio", "bench.prices", "bench.taxonomy", "bench.transcripts"}
FORBIDDEN_IMPORTS = {"socket", "ssl", "urllib", "http", "ftplib", "smtplib", "asyncio", "subprocess", "multiprocessing",
                     "ctypes", "webbrowser", "importlib", "time", "random", "locale"}
FORBIDDEN_CALLS = {"system", "popen", "fork", "execv", "execve", "spawnv", "posix_spawn", "eval", "exec", "__import__",
                   "now", "utcnow", "today", "getenv"}


def read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def imported(tree: ast.AST) -> list[str]:
    names = []

    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names += [alias.name for alias in node.names]
        elif isinstance(node, ast.ImportFrom):
            names.append("." * node.level + (node.module or ""))

    return names


class CodeBoundaryTests(unittest.TestCase):
    def test_ac1_imports_only_stdlib_its_own_and_the_shared_modules(self) -> None:
        own = {path.stem for path in MODULES}
        self.assertIn("pm_extract", own)
        self.assertEqual([name for name in own if not name.startswith("pm_") or name in sys.stdlib_module_names], [])

        for path in MODULES:
            for module in imported(ast.parse(path.read_text(encoding="utf-8"))):
                with self.subTest(module=path.name, imports=module):
                    self.assertTrue(module in own or module in SHARED or module.split(".")[0] in sys.stdlib_module_names)

                    if module in SHARED:
                        self.assertEqual(path.name, "pm_shared.py")

    def test_ac1_syntax_is_python_39(self) -> None:
        for path in MODULES:
            ast.parse(path.read_text(encoding="utf-8"), feature_version=(3, 9))

    def test_ac3_no_network_subprocess_clock_or_environment_use(self) -> None:
        for path in MODULES:
            tree = ast.parse(path.read_text(encoding="utf-8"))

            with self.subTest(module=path.name):
                self.assertFalse({name.split(".")[0] for name in imported(tree)} & FORBIDDEN_IMPORTS)
                used = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
                used |= {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
                self.assertFalse(used & (FORBIDDEN_CALLS | {"environ"}))

    def test_ac3_the_export_command_is_documented(self) -> None:
        doc = read("docs/process-metrics.md")

        for text in ("gh api graphql --paginate", "read:project", "gh project list --owner", "PROJECT_V2_ITEM_STATUS_CHANGED_EVENT",
                     "unconfigured_repository", "--previous", "--idle-cap-seconds", "API-equivalent USD", "not meant for evaluating people", "pseudonymous, not anonymous"):
            self.assertIn(text, doc)

        query = re.search(r"-f query='([^']*)'", doc).group(1)
        self.assertEqual(query.count("{"), query.count("}"))
        self.assertEqual(query.count("("), query.count(")"))

        # The fields the extractor requires, and nothing that names the issue.
        for field in ("nameWithOwner", "number", "closedAt", "stateReason", "databaseId", "createdAt", "lastEditedAt", "__typename login",
                      "body", "status", "project{id}", "label{name}"):
            self.assertIn(field, query)

        self.assertNotRegex(query, r"title|url|email")


class DocumentedCommandTests(unittest.TestCase):
    """The documented sequence keeps the export private, filters it and removes it."""

    def setUp(self) -> None:
        doc = read("docs/process-metrics.md")
        self.command = next(text for text in re.findall(r"```bash\n(.*?)```", doc, re.DOTALL) if "gh api graphql" in text)
        self.jq_filter = re.search(r"--jq '([^']*)'", self.command).group(1)

    def test_paths_are_private_quoted_and_absolute(self) -> None:
        self.assertRegex(self.command, r"^\(\n  umask 077\n  work=\"\$\(mktemp -d\)\"")
        self.assertNotRegex(self.command, r"> *[^\" ]")

        for option in ("--export", "--config", "--out", "--local-dir", "--transcripts", "--previous"):
            self.assertRegex(self.command, rf'{option} "(\$HOME|\$work|\$config|\$out|\$PROCESS_METRICS_DIR|/)')

        # One place each, so that another project cannot get this one's config or earlier rows.
        for text in ('  config="$HOME/.config/process-metrics/config.json"\n', '  out="$HOME/process-metrics-csv"\n'):
            self.assertEqual(self.command.count(text), 1)
            self.assertEqual(self.command.count(text.split('"')[1]), 1)

        self.assertIn('--previous "$out/invocations.csv"', self.command)

        self.assertNotIn("--slurp", self.command)

    def run_documented(
        self, pages: dict[str, list[dict]], gh_end: str = "", shell: str = "bash", files: dict[str, str] | None = None
    ) -> tuple[subprocess.CompletedProcess, Path]:
        """The documented block with a fake gh that ends with <gh_end>; returns the result and the temporary HOME.
        <pages> is keyed by repository name and <files> by path in that HOME."""
        home = Path(tempfile.mkdtemp(prefix="process-metrics-doc-"))
        self.addCleanup(shutil.rmtree, home)

        for name in ("bin", "tmp", "local", ".config/process-metrics", ".claude/projects/-a", ".claude/projects/-b"):
            (home / name).mkdir(parents=True)

        for path, content in (files or {}).items():
            (home / path).parent.mkdir(parents=True, exist_ok=True)
            (home / path).write_text(content)

        config = copy.deepcopy(CONFIG)
        config["repos"]["example-owner/other-repo"] = {"alias": "p2", "kind": "own"}
        (home / ".config/process-metrics/config.json").write_text(json.dumps(config))

        for name, content in pages.items():
            (home / f"{name}.jsonl").write_text(json_lines(content))

        gh = home / "bin/gh"
        # It also records the mode of the export it writes to.
        gh.write_text(
            '#!/bin/sh\nfor arg in "$@"; do case "$arg" in r=*) name="${arg#r=}";; o=*) owner="${arg#o=}";; esac; done\n'
            '[ "$owner" = example-owner ] || exit 9\ncat "$HOME/$name.jsonl"\n'
            f'ls -lL "$TMPDIR"/*/export-*.jsonl >> "$HOME/modes"\n{gh_end}\n'
        )
        gh.chmod(0o755)
        command = self.command.replace("/path/to/ifdev-agent-team", str(REPO_ROOT))
        command = command.replace("OWNER/REPO", REPO).replace("OWNER/OTHER-REPO", "example-owner/other-repo")
        command = command.replace("PROJECT-SLUG", "-a").replace("WORKTREE-SLUG", "-b")
        env = {**os.environ, "HOME": str(home), "TMPDIR": str(home / "tmp"), "PROCESS_METRICS_DIR": str(home / "local"),
               "PATH": f"{home / 'bin'}{os.pathsep}{os.environ['PATH']}"}
        result = subprocess.run([shell, "-c", command], cwd=REPO_ROOT, env=env, capture_output=True, text=True,
                                timeout=60, check=False)
        modes = (home / "modes").read_text().splitlines()
        self.assertEqual({mode[:10] for mode in modes}, {"-rw-------"})
        self.assertEqual(list((home / "tmp").iterdir()), [])

        return result, home

    def test_two_repositories_go_into_one_run_and_the_exports_are_removed(self) -> None:
        for shell in filter(shutil.which, ("bash", "zsh")):
            with self.subTest(shell=shell):
                result, home = self.run_documented(
                    {"example-repo": [page([issue(1)])], "other-repo": [page([issue(2)], repo="example-owner/other-repo")]},
                    shell=shell,
                )
                self.assertEqual(result.returncode, 0, result.stderr)
                out = home / "process-metrics-csv"
                self.assertEqual(len(list(out.iterdir())), 4)
                self.assertEqual(out.stat().st_mode & 0o777, 0o700)
                rows = (out / "issues.csv").read_text().splitlines()[1:]
                self.assertEqual([row.split(",")[:2] for row in rows], [["p1", "1"], ["p2", "2"]])

    def test_the_first_run_has_no_previous_file_and_the_next_one_keeps_its_rows(self) -> None:
        pages = {"example-repo": [page([issue(1)])], "other-repo": [page([], repo="example-owner/other-repo")]}
        events = (said(at("10:00"), issue_line()), reply("m1", at("10:01")))
        transcript = {f".claude/projects/-b/{SESSION}/subagents/agent-a1.jsonl": "".join(f"{json.dumps(e)}\n" for e in events)}

        for shell in filter(shutil.which, ("bash", "zsh")):
            with self.subTest(shell=shell):
                result, home = self.run_documented(pages, shell=shell, files=transcript)
                self.assertEqual(result.returncode, 0, result.stderr)
                first = (home / "process-metrics-csv/invocations.csv").read_text()
                self.assertIn(",linked,", first)
                result, home = self.run_documented(pages, shell=shell, files={"process-metrics-csv/invocations.csv": first})
                self.assertEqual(result.returncode, 0, result.stderr)
                self.assertIn("previous_rows_kept: 1\n", result.stdout)
                self.assertEqual((home / "process-metrics-csv/invocations.csv").read_text(), first)

    def test_a_failure_or_a_signal_also_removes_the_exports_and_writes_nothing(self) -> None:
        complete = [page([issue(1)])]
        cases = {
            "gh fails": (complete, "exit 1", 1),
            "extraction fails": ([page([issue(1)], more=True)], "", 2),
            # The signal reaches the shell while gh runs, and gh itself still succeeds.
            **{f"SIG{name}": (complete, f"kill -{name} $PPID", 1) for name in ("HUP", "INT", "TERM")},
        }

        for shell in filter(shutil.which, ("bash", "zsh")):
            for name, (pages, end, expected) in cases.items():
                with self.subTest(shell=shell, case=name):
                    other = [page([], repo="example-owner/other-repo")]
                    result, home = self.run_documented({"example-repo": pages, "other-repo": other}, end, shell)
                    self.assertEqual(result.returncode, expected, result.stderr)
                    self.assertFalse((home / "process-metrics-csv").exists())

    def test_the_signal_trap_follows_the_exit_trap(self) -> None:
        self.assertIn("' EXIT\n  trap 'exit 1' HUP INT TERM\n", self.command)

    def truncation_command(self) -> str:
        doc = read("docs/process-metrics.md")
        found = re.findall(r"```bash\n(.*?)```", doc, re.DOTALL)

        return next(text for text in found if "gh api graphql" in text and text.startswith("gh "))

    def test_the_truncation_command_matches_the_export_and_writes_nothing(self) -> None:
        command = self.truncation_command()
        item_types = [re.search(r"itemTypes:\[([^]]*)\]", text).group(1) for text in (self.command, command)]
        query = re.search(r"-f query='([^']*)'", command).group(1)
        self.assertEqual(item_types[0], item_types[1])
        self.assertIn("comments(first:100)", query)
        self.assertEqual(query.count("{"), query.count("}"))
        self.assertNotIn(">", command)
        self.assertNotRegex(query, r"body|title|login")
        self.assertNotIn("at that position", read("docs/process-metrics.md"))

    @unittest.skipUnless(shutil.which("jq"), "jq is not installed")
    def test_the_truncation_filter_prints_only_the_affected_numbers(self) -> None:
        issues = [issue(number) for number in (1, 2, 3, 4)]
        issues[1]["comments"]["pageInfo"]["hasNextPage"] = True
        issues[3]["timelineItems"]["pageInfo"]["hasNextPage"] = True
        jq_filter = re.search(r"--jq '([^']*)'", self.truncation_command()).group(1)
        result = subprocess.run(["jq", "-c", jq_filter], input=json.dumps(page(issues)), capture_output=True, text=True,
                                timeout=60, check=True)
        self.assertEqual(result.stdout, "2\n4\n")

    def test_the_filter_is_documented_with_the_marker(self) -> None:
        self.assertIn(f'startswith("{MARKER}")', self.jq_filter)
        self.assertIn('|= ""', self.jq_filter)
        self.assertIn('--jq \'', self.command)

    @unittest.skipUnless(shutil.which("jq"), "jq is not installed")
    def test_the_filter_blanks_only_other_comments(self) -> None:
        def filtered(value: object) -> object:
            result = subprocess.run(["jq", "-c", self.jq_filter], input=json.dumps(value), capture_output=True, text=True,
                                    timeout=60, check=True)

            return json.loads(result.stdout)

        bodies = ["third party text", f" {MARKER}", "", MARKER, body([header(1)])]
        full = page([issue(1, [comment(text, at("11:00")) for text in bodies], [board("Doing", at("10:00"))]), issue(2)])
        expected = copy.deepcopy(full)

        for node in expected["data"]["repository"]["issues"]["nodes"][0]["comments"]["nodes"][:3]:
            node["body"] = ""

        self.assertEqual(filtered(full), expected)

        for kept in ({"errors": [{"message": "x"}]}, {"errors": [], "data": None}, {"data": {"repository": None}}, {},
                     page([None]), page([{"number": 1, "comments": None}])):
            self.assertEqual(filtered(kept), kept)


class NeverInstalledTests(unittest.TestCase):
    def test_ac2_no_item_table_names_the_extractor(self) -> None:
        common = read("scripts/lib/common.sh")
        tables = re.findall(r"^(MANAGED|MOVED|RETIRED)_ITEMS=\((.*?)^\)", common, re.MULTILINE | re.DOTALL)
        self.assertEqual([name for name, _ in tables], ["MANAGED", "MOVED", "RETIRED"])

        for name, table in tables:
            sources = re.findall(r'^ *"([^"|]+)\|', table, re.MULTILINE)
            self.assertTrue(sources)
            self.assertEqual([s for s in sources if s.split("/")[0] == "process-metrics"], [], name)

        self.assertIn('"core/skills/process-metrics|', common)


class InstallBoundaryTests(test_install.InstallerTestCase):
    def test_ac2_an_install_neither_links_nor_copies_the_extractor(self) -> None:
        shutil.copytree(EXTRACTOR_DIR, self.repo / "process-metrics", ignore=shutil.ignore_patterns("__pycache__"))

        for args in (("--target", "claude"), ("--target", "codex")):
            self.install(*args)

        boundary = (self.repo / "process-metrics").resolve()
        installed = [path for path in self.home.rglob("*")]
        self.assertTrue([path for path in installed if path.name == "process-metrics"])
        self.assertEqual([path for path in installed if boundary in (path.resolve(), *path.resolve().parents)], [])
        self.assertEqual([path for path in installed if path.name.startswith("pm_")], [])


class WiringTests(unittest.TestCase):
    """AC28."""

    def test_ruff_coverage_and_sonar_cover_the_directory(self) -> None:
        command = "ruff check scripts tests benchmark process-metrics"

        for rel in (".github/workflows/validate.yml", "AGENTS.md", "docs/development.md", "CONTRIBUTING.md"):
            with self.subTest(file=rel):
                self.assertIn(command, read(rel))

        self.assertRegex(read("ruff.toml"), r'(?m)^src = \[.*"process-metrics".*\]$')
        self.assertRegex(read(".coveragerc"), r"(?m)^    process-metrics$")
        self.assertRegex(read("sonar-project.properties"), r"(?m)^sonar\.sources=.*\bprocess-metrics\b")

    def test_documentation_describes_the_extractor(self) -> None:
        self.assertRegex(read("docs/development.md"), r"(?m)^process-metrics/ ")
        self.assertIn("## Extracting records", read("docs/process-metrics.md"))
        self.assertIn("process-metrics/pm_extract.py", read("CHANGELOG.md").split("## 0.2.0", 1)[0])
        self.assertIn("## Amendment: Doing time from the board (#82)", read("docs/decisions/0006-process-metrics-instrument.md"))
        self.assertIn("## Amendment: telemetry of real sessions (#83)",
                      read("docs/decisions/0007-shared-measurement-code.md"))
        self.assertIn("**Location of the extractor (#82, confirmed 2026-11-30):**",
                      read("docs/decisions/0007-shared-measurement-code.md"))


if __name__ == "__main__":
    unittest.main()
