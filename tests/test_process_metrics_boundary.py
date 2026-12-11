"""The boundary and wiring of the extractor (issue #82, decision record 0007): imports, no network, never
installed, the tool configuration and the documentation."""

from __future__ import annotations

import ast
import copy
import itertools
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
    label,
    page,
    reference,
    reply,
    said,
)

MODULES = sorted(EXTRACTOR_DIR.glob("*.py"))
SHARED = {"bench.csvio", "bench.prices", "bench.stats", "bench.taxonomy", "bench.transcripts"}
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
                      "body", "status", "project{id}", "label{name}", "nodes{number createdAt closedAt"):
            self.assertIn(field, query)

        self.assertNotRegex(query, r"(?i)title|url|email")
        self.assertEqual((query.count("body"), query.count("nameWithOwner")), (1, 1))

    def test_the_references_have_a_page_of_their_own_with_numbers_only(self) -> None:
        """AC6 of issue #104."""
        query = re.search(r"-f query='([^']*)'", read("docs/process-metrics.md")).group(1)
        self.assertTrue(query.endswith(
            " references:timelineItems(first:100,itemTypes:[CROSS_REFERENCED_EVENT]){pageInfo{hasNextPage} nodes{__typename"
            " ... on CrossReferencedEvent{createdAt isCrossRepository actor{__typename login} source{__typename ... on Issue{number}}}}}"
            "}}}}"))

    def test_the_escaped_defects_are_documented(self) -> None:
        """AC56 and AC57 of issue #84, the parts in issue #104."""
        doc = read("docs/process-metrics.md")

        for text in ("into five CSV files", "escaped_defects.csv", "escaped_tracking_since", "escaped_tracked",
                     "first_to_homologation_at", "checks_run", "checks_blocked", "`Refs #12`", "before_homologation",
                     "A closed duplicate still counts until you remove its label", "escaped_labels_untrusted"):
            self.assertIn(text, doc)

        self.assertNotIn("four CSV", doc)
        self.assertIn("by the current header", read("docs/decisions/0007-shared-measurement-code.md"))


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
            self.assertRegex(self.command, rf'{option} "(\$HOME|\$work|\$config|\$out|\$local_dir|/)')

        # One place each, so that another project cannot get this one's config or earlier rows.
        for text in ('  config="$HOME/.config/process-metrics/config.json"\n', '  out="$HOME/process-metrics-csv"\n'):
            self.assertEqual(self.command.count(text), 1)
            self.assertEqual(self.command.count(text.split('"')[1]), 1)

        self.assertIn('--previous "$out/invocations.csv"', self.command)

        self.assertNotIn("--slurp", self.command)

    def run_documented(
        self, pages: dict[str, list[dict]], gh_end: str = "", shell: str = "bash", files: dict[str, str] | None = None,
        local_dir: bool = True,
    ) -> tuple[subprocess.CompletedProcess, Path]:
        """The documented block with a fake gh that ends with <gh_end>; returns the result and the temporary HOME.
        <pages> is keyed by repository name and <files> by path in that HOME. Without <local_dir>, PROCESS_METRICS_DIR
        is empty and the settings reader refuses the temporary HOME, so no local directory is found."""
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
        env = {**os.environ, "HOME": str(home), "TMPDIR": str(home / "tmp"), "PROCESS_METRICS_DIR": str(home / "local") if local_dir else "",
               "PATH": f"{home / 'bin'}{os.pathsep}{os.environ['PATH']}"}
        result = subprocess.run([shell, "-c", command], cwd=REPO_ROOT, env=env, capture_output=True, text=True,
                                timeout=60, check=False)

        if local_dir:
            modes = (home / "modes").read_text().splitlines()
            self.assertEqual({mode[:10] for mode in modes}, {"-rw-------"})
        else:
            # It stops before the first export.
            self.assertFalse((home / "modes").exists())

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
                self.assertEqual(len(list(out.iterdir())), 5)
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

    def test_without_a_local_directory_it_stops_before_exporting_or_extracting(self) -> None:
        """Issue #121: neither PROCESS_METRICS_DIR nor the settings give a directory, so pm_extract.py never runs."""
        pages = {"example-repo": [page([issue(1)])], "other-repo": [page([], repo="example-owner/other-repo")]}

        for shell in filter(shutil.which, ("bash", "zsh")):
            with self.subTest(shell=shell):
                result, home = self.run_documented(pages, shell=shell, local_dir=False)
                self.assertEqual((result.returncode, result.stdout), (1, ""), result.stderr)
                self.assertNotIn("Traceback", result.stderr)
                self.assertFalse((home / "process-metrics-csv").exists())

    def test_the_signal_trap_follows_the_exit_trap(self) -> None:
        self.assertIn("' EXIT\n  trap 'exit 1' HUP INT TERM\n", self.command)

    def truncation_command(self) -> str:
        doc = read("docs/process-metrics.md")
        found = re.findall(r"```bash\n(.*?)```", doc, re.DOTALL)

        return next(text for text in found if "gh api graphql" in text and text.startswith("gh "))

    def test_the_truncation_command_matches_the_export_and_writes_nothing(self) -> None:
        command = self.truncation_command()
        item_types = [re.findall(r"itemTypes:\[([^]]*)\]", text) for text in (self.command, command)]
        query = re.search(r"-f query='([^']*)'", command).group(1)
        self.assertEqual(item_types[0], item_types[1])
        self.assertEqual([len(types) for types in item_types], [2, 2])
        # Every connection is of an issue node, next to its number.
        self.assertTrue(query.endswith("references:timelineItems(first:100,itemTypes:[CROSS_REFERENCED_EVENT]){pageInfo{hasNextPage}}}}}}"))
        self.assertIn("comments(first:100)", query)
        self.assertEqual(query.count("{"), query.count("}"))
        self.assertNotIn(">", command)
        self.assertNotRegex(query, r"body|title|login")
        self.assertNotIn("at that position", read("docs/process-metrics.md"))

    @unittest.skipUnless(shutil.which("jq"), "jq is not installed")
    def test_the_truncation_filter_prints_only_the_affected_numbers(self) -> None:
        issues = [issue(number) for number in (1, 2, 3, 4, 5)]
        issues[1]["comments"]["pageInfo"]["hasNextPage"] = True
        issues[3]["timelineItems"]["pageInfo"]["hasNextPage"] = True
        issues[4]["references"]["pageInfo"]["hasNextPage"] = True
        jq_filter = re.search(r"--jq '([^']*)'", self.truncation_command()).group(1)
        result = subprocess.run(["jq", "-c", jq_filter], input=json.dumps(page(issues)), capture_output=True, text=True,
                                timeout=60, check=True)
        self.assertEqual(result.stdout, "2\n4\n5\n")

    def test_the_filter_is_documented_with_the_marker(self) -> None:
        self.assertIn(f'startswith("{MARKER}")', self.jq_filter)
        self.assertIn('|= ""', self.jq_filter)
        self.assertIn('--jq \'', self.command)

    def filtered(self, value: object) -> object:
        result = subprocess.run(["jq", "-c", self.jq_filter], input=json.dumps(value), capture_output=True, text=True,
                                timeout=60, check=True)

        return json.loads(result.stdout)

    @unittest.skipUnless(shutil.which("jq"), "jq is not installed")
    def test_the_filter_drops_only_the_references_that_can_never_link(self) -> None:
        kept = [None, reference(2), reference(3, login="intruder"), reference(4, login=None), {}, {"source": None}, "text",
                {"source": "text"}, {**reference(5), "isCrossRepository": None}, {**reference(6), "isCrossRepository": "true"},
                {**reference(7), "source": {"__typename": "Other"}}]
        dropped = [reference(8, cross=True), reference(None), reference(None, cross=True), reference(None, login="intruder")]
        mixed = [node for pair in itertools.zip_longest(dropped, kept, fillvalue=dropped[0]) for node in pair]
        full = page([issue(1, references=mixed), issue(2, references=dropped + dropped), issue(3, references=kept)])
        nodes = full["data"]["repository"]["issues"]["nodes"]
        nodes[1]["references"]["pageInfo"]["hasNextPage"] = True
        expected = copy.deepcopy(full)

        for node, references in zip(expected["data"]["repository"]["issues"]["nodes"], (kept, [], kept)):
            node["references"]["nodes"] = references

        self.assertEqual(self.filtered(full), expected)

        # An unfiltered copy of a page, as with GraphQL errors, and pages without the connection.
        for value in (page([{"number": 1, "references": None}]), page([{"number": 1, "references": {"nodes": None}}]),
                      {"errors": [{"message": "x"}], "data": {"repository": {"issues": None}}}):
            self.assertEqual(self.filtered(value), value)

    @unittest.skipUnless(shutil.which("jq"), "jq is not installed")
    def test_the_filter_changes_no_link(self) -> None:
        pages = {"other-repo": [page([], repo="example-owner/other-repo")]}
        labelled = [issue(number, events=[label(at("09:00"), name="escaped-defect")], created=at("12:00")) for number in (7, 8, 9)]
        homologated = [board("To Homologation", at("10:00"))]
        pages["example-repo"] = [page([
            *labelled,
            issue(1, events=homologated, references=[reference(None), reference(7), reference(8, cross=True), reference(9)]),
            issue(2, events=homologated, references=[reference(9), reference(7, cross=True), reference(None)]),
        ])]
        found = set()

        for content in (pages, {name: [self.filtered(value) for value in values] for name, values in pages.items()}):
            result, home = self.run_documented(content)
            self.assertEqual(result.returncode, 0, result.stderr)
            found.add((home / "process-metrics-csv/escaped_defects.csv").read_text().split("\n", 1)[1])

        opened = at("12:00")
        self.assertEqual(found, {f"p1,7,1,{opened},linked\np1,8,,{opened},no_origin\np1,9,,{opened},ambiguous_origin\n"})

    @unittest.skipUnless(shutil.which("jq"), "jq is not installed")
    def test_the_filter_blanks_only_other_comments(self) -> None:
        bodies = ["third party text", f" {MARKER}", "", MARKER, body([header(1)])]
        full = page([issue(1, [comment(text, at("11:00")) for text in bodies], [board("Doing", at("10:00"))]), issue(2)])
        expected = copy.deepcopy(full)

        for node in expected["data"]["repository"]["issues"]["nodes"][0]["comments"]["nodes"][:3]:
            node["body"] = ""

        self.assertEqual(self.filtered(full), expected)

        for kept in ({"errors": [{"message": "x"}]}, {"errors": [], "data": None}, {"data": {"repository": None}}, {},
                     page([None]), page([{"number": 1, "comments": None}])):
            self.assertEqual(self.filtered(kept), kept)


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
