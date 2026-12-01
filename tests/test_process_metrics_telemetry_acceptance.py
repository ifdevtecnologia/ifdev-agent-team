"""QA acceptance tests of the local telemetry of process-metrics/pm_extract.py (issue #83): the command as the owner
runs it, in its own process and under `python -OO`, on synthetic transcripts. Each test is named after the criterion
it proves."""

from __future__ import annotations

import copy
import json
import os
import random
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

from process_metrics_support import (
    CONFIG,
    EXTRACTOR_DIR,
    LOGIN,
    MODEL,
    REPO,
    REPO_ROOT,
    SESSION,
    WRAPPER,
    ExtractorTestCase,
    at,
    board,
    comment,
    estimate,
    follow_up,
    header,
    invocation,
    issue,
    issue_line,
    json_lines,
    page,
    planning,
    reply,
    said,
    transition,
)
from test_process_metrics_extract_acceptance import AUDIT

try:
    import resource
except ImportError:
    resource = None

SCRIPT = EXTRACTOR_DIR / "pm_extract.py"
OTHER_REPO = "example-owner/other.repo"
TWO_REPOS = {
    "trusted_logins": [LOGIN],
    "repos": {REPO: CONFIG["repos"][REPO], OTHER_REPO: {"alias": "p2", "kind": "client"}},
}
HAIKU = "claude-haiku-5-5"
HEADER = (
    "repo_alias,issue_number,role,phase,cycle,link,started_at,ended_at,active_min,human_wait_min,idle_min,idle_cap_s,"
    "tokens_input,tokens_output,tokens_cache_creation,tokens_cache_read,tokens_total,cost_usd_eq,price_table_version,"
    "model_id,models,tool,toolkit_sha,incomplete"
)
CELL = re.compile(r"[a-z0-9][a-z0-9._-]*|[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{3})?Z|")
EFFICIENCIES = ("eff_time", "eff_cost", "eff_tokens")
SENTINEL = "zq9sentinel"
DOING = board("Doing", at("09:30"))
MEMORY_LIMIT = 400 * 1024**2


def plan(*roles: str) -> dict:
    return comment(planning(*roles), at("09:00"), 1)


def ended(number: int, *records: str, moment: str) -> dict:
    return comment([header(number), *records, transition("doing", at(moment))], at(moment), number + 1)


def documentation() -> str:
    return (REPO_ROOT / "docs/process-metrics.md").read_text(encoding="utf-8")


class TelemetryCommandTestCase(ExtractorTestCase):
    """Runs the command in a subprocess, from a directory outside the checkout."""

    def run_main(self, *argv: object, **kwargs: object) -> int:
        result = subprocess.run([sys.executable, "-OO", str(SCRIPT), *(str(arg) for arg in argv)], cwd=self.tmp,
                                capture_output=True, text=True, timeout=120, check=False, **kwargs)
        self.stdout, self.stderr = result.stdout, result.stderr

        return result.returncode

    def linked(self, name: str, start: str = "10:00", end: str = "10:03", role: str = "dev", phase: str = "execute",
               project: str = "-work", **usage: object) -> Path:
        return self.transcript(name, said(at(start), issue_line(phase=phase)), reply(f"m-{name}", at(end), **usage),
                               role=role, project=project)

    def effort(self, *issues: dict, **kwargs: object) -> dict[tuple[str, str, str], dict[str, str]]:
        self.measure(*issues, **kwargs)

        return {(row["role"], row["cycle"], row["phase"]): row for row in self.rows("role_effort")}

    def files(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.out.iterdir()}

    def keep_previous(self) -> Path:
        path = self.write("previous.csv", (self.out / "invocations.csv").read_text(encoding="utf-8"))
        shutil.rmtree(self.tmp / "projects")

        return path


class JourneyTests(TelemetryCommandTestCase):
    """Two repositories, a project with a worktree, an estimation step and two cycles."""

    def setUp(self) -> None:
        super().setUp()
        first = (invocation("dev", 1, "complete"), invocation("reviewer", 1, "findings"), transition("review", at("10:30")))
        second = (invocation("dev", 2, "complete"), invocation("reviewer", 2, "no_findings"))
        self.issues = [issue(1, [plan("dev", "reviewer"), ended(1, *first, moment="11:00"), ended(2, *second, moment="12:00")],
                             [DOING])]
        self.transcript(
            "dev",
            said(at("09:05"), issue_line(phase="estimate")), reply("e1", at("09:07"), (1, 2, 3, 4)),
            follow_up(at("10:00"), f"{WRAPPER}\n{issue_line()}\nwork"), reply("d1", at("10:04"), (1000, 2000, 3000, 4000)),
            follow_up(at("10:05"), f"{WRAPPER}\nno line here"), reply("d2", at("10:06"), (0, 500, 0, 0)),
            follow_up(at("11:00"), f"{WRAPPER}\n{issue_line()}"), reply("d3", at("11:02"), (100, 200, 300, 400)),
        )
        self.linked("rev1", "10:31", "10:33", "reviewer", project="-work-tree")
        self.linked("rev2", "11:10", "11:12", "reviewer", project="-work-tree", tokens=(1000, 1000, 0, 0), model=HAIKU)
        self.transcript("nested", said(at("10:01"), "nested task"), reply("n1", at("10:02")), role="debugger")
        self.transcript("client", said(at("10:00"), issue_line(1, repo="other-repo")), reply("c1", at("10:01")), role="qa",
                        project="-client")

    def run_journey(self, projects: tuple, reverse: bool = False) -> None:
        exports = [[page(self.issues)], [page([issue(1)], repo=OTHER_REPO)]]
        argv: list[object] = ["--config", self.write("config.json", TWO_REPOS), "--out", self.out]

        for number, content in enumerate(reversed(exports) if reverse else exports):
            argv += ["--export", self.write(f"export-{number}.jsonl", json_lines(content))]

        for project in projects:
            argv += ["--transcripts", self.tmp / "projects" / project]

        self.assertEqual(self.run_main(*argv), 0, self.stderr)

    def test_ac6_ac7_ac21_ac23_ac24_ac26_every_actual_of_an_issue(self) -> None:
        self.run_journey(("-work", "-work-tree", "-client"))
        rows = {(r["repo_alias"], r["role"], r["cycle"], r["phase"]): r for r in self.rows("role_effort")}
        self.assertEqual(sorted(rows), [
            ("p1", "dev", "", "estimation"), ("p1", "dev", "1", "execution"), ("p1", "dev", "2", "execution"),
            ("p1", "reviewer", "1", "execution"), ("p1", "reviewer", "2", "execution"), ("p2", "qa", "", "execution")])
        names = ("active_min", "tokens_total", "cost_usd_eq", "estimate_min", *EFFICIENCIES)
        expected = {
            # 59.8 millionths of a USD, rounded to six decimals.
            ("p1", "dev", "", "estimation"): ("2", "10", "0.00006", "", "", "", ""),
            # 8 of 30 minutes, 0.07578 of 1.5 USD and 7,100 of 50,000 tokens, over both cycles.
            ("p1", "dev", "1", "execution"): ("6", "10500", "0.0698", "30", "0.266667", "0.05052", "0.142"),
            ("p1", "dev", "2", "execution"): ("2", "1000", "0.00598", "", "", "", ""),
            ("p1", "reviewer", "1", "execution"): ("2", "100", "0.000598", "30", "0.133333", "0.000799", "0.0412"),
            ("p1", "reviewer", "2", "execution"): ("2", "2000", "0.0006", "", "", "", ""),
            ("p2", "qa", "", "execution"): ("1", "100", "0.000598", "", "", "", ""),
        }

        for key, cells in expected.items():
            with self.subTest(key=key):
                found = [rows[key][name] for name in names]
                self.assertEqual(found, list(cells))
                self.assertEqual((rows[key]["source"], rows[key]["invocations_transcript"]), ("transcript", "1"))

        self.assertEqual([self.counted(f"invocations_{name}") for name in ("linked", "no_line", "without_cycle", "missing")],
                         [6, 1, 1, 0])
        models = {(r["role"], r["cycle"]): r["model_id"] for r in self.rows("invocations") if r["repo_alias"] == "p1"}
        self.assertEqual((models["reviewer", "1"], models["reviewer", "2"]), (MODEL, HAIKU))

    def test_ac30_the_header_the_order_of_the_arguments_and_the_mode(self) -> None:
        self.run_journey(("-work", "-work-tree", "-client"))
        first = self.files()
        self.assertEqual(sorted(first), ["escaped_defects.csv", "findings.csv", "invocations.csv", "issues.csv", "role_effort.csv"])
        self.assertEqual(first["invocations.csv"].decode().splitlines()[0], HEADER)
        self.assertEqual({path.stat().st_mode & 0o777 for path in self.out.iterdir()}, {0o600})

        for row in self.rows("invocations"):
            for value in row.values():
                self.assertRegex(value, rf"^(?:{CELL.pattern})$")

        # The order of the directories and of the exports, and a second run, change no measured row.
        self.run_journey(("-client", "-work-tree", "-work"))
        self.assertEqual(self.files(), first)
        self.run_journey(("-work-tree", "-client", "-work"), reverse=True)
        self.assertEqual(self.files()["invocations.csv"], first["invocations.csv"])

    def test_ac1_ac34_only_the_subagent_files_are_opened_and_nothing_leaves_the_machine(self) -> None:
        self.write(f"projects/-work/{SESSION}.jsonl", json.dumps(said(at("10:00"), issue_line())))
        self.write(f"projects/-work/{SESSION}/subagents/more/agent-x.jsonl", json.dumps(said(at("10:00"), issue_line())))
        self.write("projects/-unnamed/secret.jsonl", "{}")
        argv = self.telemetry_argv(*self.issues, projects=("-work",), config=TWO_REPOS)
        report = self.tmp / "report.json"
        result = subprocess.run([sys.executable, "-OO", "-c", AUDIT, str(report), str(SCRIPT), *(str(arg) for arg in argv)],
                                cwd=self.tmp, capture_output=True, text=True, timeout=120, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        seen = json.loads(report.read_text(encoding="utf-8"))
        self.assertEqual(seen["code"], 0)
        self.assertEqual([name for name, _ in seen["events"] if name != "open"], [])
        root = f"{(self.tmp / 'projects').resolve()}/"
        opened = sorted(Path(path).name for _, path in seen["events"] if path.startswith(root))
        self.assertEqual(opened, ["agent-dev.jsonl", "agent-dev.meta.json", "agent-nested.jsonl", "agent-nested.meta.json"])

    def test_ac13_a_nested_subagent_adds_nothing_to_its_parent_or_the_issue(self) -> None:
        self.run_journey(("-work",))
        with_nested = self.rows("role_effort")
        (self.tmp / f"projects/-work/{SESSION}/subagents/agent-nested.jsonl").unlink()
        self.run_journey(("-work",))
        self.assertEqual(self.rows("role_effort"), with_nested)


class InputTests(TelemetryCommandTestCase):
    def test_ac3_ac37_a_refused_run_leaves_the_earlier_files_as_they_were(self) -> None:
        self.linked("a1")
        self.measure(issue(1))
        before = self.files()
        (self.tmp / "projects/link").symlink_to(self.tmp / "projects/-work")
        self.write("bad.csv", f"{HEADER}\nrow of {SENTINEL}\n")
        refused = {
            "error: transcripts 2: missing_or_not_a_directory\n": {"projects": ("-work", f"-{SENTINEL}")},
            "error: transcripts 1: missing_or_not_a_directory\n": {"projects": ("link",)},
            "error: transcripts 3: repeated_directory\n": {"projects": ("-work", "", "-work")},
            "error: previous: invalid_header_or_row\n": {"previous": self.tmp / "bad.csv"},
            "error: previous: missing_unreadable_or_link\n": {"previous": self.tmp / f"{SENTINEL}.csv"},
        }

        for expected, kwargs in refused.items():
            with self.subTest(error=expected):
                self.assertEqual(self.run_main(*self.telemetry_argv(issue(1), **kwargs)), 2)
                self.assertEqual((self.stdout, self.stderr, self.files()), ("", expected, before))

        for option, value in (("--idle-cap-seconds", "0"), ("--price-table-version", SENTINEL)):
            with self.subTest(option=option):
                self.assertEqual(self.run_main(*self.telemetry_argv(issue(1)), option, value), 2)
                self.assertEqual((self.stdout, self.files()), ("", before))
                self.assertNotIn(SENTINEL, self.stderr)

    @unittest.skipIf(not hasattr(os, "geteuid") or os.geteuid() == 0, "needs a user whom the file modes restrict")
    def test_ac4_files_and_directories_without_permission_are_counted(self) -> None:
        self.linked("good")
        blocked = self.linked("bad")
        other = SESSION.replace("1111", "9999")
        directory = self.transcript("y", said(at("10:00"), issue_line()), session=other).parent
        blocked.chmod(0)
        directory.chmod(0)
        self.addCleanup(directory.chmod, 0o700)
        self.measure(issue(1))
        self.assertEqual(len(self.rows("invocations")), 1)
        self.assertEqual(self.counted("transcripts_skipped_not_regular_or_unreadable"), 2)

    @unittest.skipUnless(resource and sys.platform == "linux", "needs a limit of the address space")
    def test_ac4_files_over_1_gib_and_huge_lines_need_little_memory(self) -> None:
        """Sparse files: one byte over 1 GiB, and a line of 500 MiB before a resume."""
        self.linked("good")
        over = self.linked("over")
        os.truncate(over, 1024**3 + 1)
        huge = self.linked("huge")
        os.truncate(huge, 500 * 1024**2)

        with huge.open("ab") as stream:
            lines = (follow_up(at("11:00"), f"{WRAPPER}\n{issue_line()}"), reply("later", at("11:01"), (7, 0, 0, 0)))
            stream.write(b"\n" + b"".join(json.dumps(event).encode() + b"\n" for event in lines))

        def limit() -> None:
            resource.setrlimit(resource.RLIMIT_AS, (MEMORY_LIMIT, MEMORY_LIMIT))

        self.assertEqual(self.run_main(*self.telemetry_argv(issue(1)), preexec_fn=limit), 0, self.stderr)
        self.assertEqual(sorted((r["tokens_total"], r["incomplete"]) for r in self.rows("invocations")),
                         [("100", "false"), ("100", "true"), ("7", "true")])
        self.assertEqual((self.counted("transcripts_skipped_too_large"), self.counted("transcripts_read")), (1, 2))

    def test_ac2_a_run_with_transcripts_changes_only_the_telemetry_cells(self) -> None:
        issues = (issue(1, [plan("dev", "qa"), ended(1, invocation("dev", 1, "complete", 45), moment="11:00")], [DOING]),)
        self.measure(*issues, projects=())
        plain = self.files()
        self.assertEqual(plain["invocations.csv"].decode(), f"{HEADER}\n")
        self.assertEqual({row["invocations_transcript"] for row in self.rows("role_effort")}, {""})
        self.linked("a1", role="debugger")
        self.measure(*issues)
        measured = self.files()
        self.assertEqual([measured[name] for name in ("issues.csv", "findings.csv")], [plain[name] for name in ("issues.csv", "findings.csv")])

        for row in self.rows("role_effort"):
            if row["role"] != "debugger":
                row["invocations_transcript"] = ""
                self.assertIn(",".join(row.values()), plain["role_effort.csv"].decode().splitlines())


class LinkTests(TelemetryCommandTestCase):
    def test_ac10_ac11_long_names_are_cut_and_never_guessed(self) -> None:
        stem = "a" * 32
        config = copy.deepcopy(TWO_REPOS)
        config["repos"][f"example-owner/{stem}-one"] = {"alias": "p3", "kind": "own"}
        self.transcript("a1", said(at("10:00"), issue_line(repo=stem)), reply("m1", at("10:01")))
        self.measure(issue(1), config=config)
        (row,) = self.rows("invocations")
        self.assertEqual((row["link"], row["repo_alias"]), ("issue_not_loaded", "p3"))
        config["repos"][f"second-owner/{stem}-two"] = {"alias": "p4", "kind": "own"}
        self.measure(issue(1), config=config)
        (row,) = self.rows("invocations")
        self.assertEqual((row["link"], row["repo_alias"], row["issue_number"]), ("ambiguous_repository", "", ""))

    def test_ac14_a_fork_in_an_earlier_directory_takes_nothing_from_the_linked_transcript(self) -> None:
        issues = (issue(1, [plan("dev"), ended(1, invocation("dev", 1, "complete"), moment="11:00")], [DOING]),)
        self.linked("z", project="-z")
        self.measure(*issues, projects=("-z",))
        effort = self.rows("role_effort")
        self.assertEqual(effort[0]["eff_time"], "0.1")
        fork = said(at("10:00"), [{"type": "text", "text": issue_line()}, {"type": "tool_result", "content": "x"}])
        self.transcript("a", fork, reply("m-z", at("10:03")), reply("own", at("10:04")), project="-a")

        for projects in (("-a", "-z"), ("-z", "-a")):
            self.measure(*issues, projects=projects)
            self.assertEqual(self.rows("role_effort"), effort)
            self.assertEqual([(r["link"], r["tokens_total"], r["incomplete"]) for r in self.rows("invocations")],
                             [("no_line", "100", "true"), ("linked", "100", "false")])


class ValueTests(TelemetryCommandTestCase):
    def test_ac15_the_cap_option_moves_whole_intervals_and_an_approval_stays_human(self) -> None:
        approved = said(at("10:40"), [], permissionDecision={"source": "user_permanent"})
        automatic = said(at("10:42"), [], permissionDecision={"source": "config"})
        self.transcript("a1", said(at("10:00"), issue_line()), reply("m1", at("10:08")), reply("m2", at("10:20")), approved,
                        automatic)

        for cap, expected in (((), ("2", "20", "20", "300")), (("--idle-cap-seconds", "480"), ("10", "20", "12", "480")),
                              (("--idle-cap-seconds", "1"), ("0", "20", "22", "1"))):
            with self.subTest(cap=cap):
                self.measure(issue(1), extra=cap)
                (row,) = self.rows("invocations")
                self.assertEqual(tuple(row[name] for name in ("active_min", "human_wait_min", "idle_min", "idle_cap_s")), expected)

    def test_ac16_the_version_option_accepts_the_version_of_the_price_table(self) -> None:
        self.linked("a1")
        self.measure(issue(1))
        first = self.files()
        (row,) = self.rows("invocations")
        self.measure(issue(1), extra=("--price-table-version", row["price_table_version"]))
        self.assertEqual(self.files(), first)

    def test_ac26_dev_and_devops_with_both_estimates_never_share_their_actuals(self) -> None:
        records = ended(1, invocation("dev", 1, "complete"), invocation("devops", 1, "complete"), moment="11:00")
        self.linked("a1")
        self.linked("a2", "10:00", "10:05", "devops")
        rows = self.effort(issue(1, [comment([*planning("dev"), estimate("devops", 10)], at("09:00"), 1), records], [DOING]))
        self.assertEqual((rows["dev", "1", "execution"]["eff_time"], rows["devops", "1", "execution"]["eff_time"]), ("0.1", "0.5"))

    def test_ac27_an_estimation_transcript_never_stands_for_a_missing_execution(self) -> None:
        records = ended(1, invocation("dev", 1, "complete"), invocation("dev", 1, "complete"), moment="11:00")
        self.linked("e1", phase="estimate")
        self.linked("a1")
        rows = self.effort(issue(1, [plan("dev"), records], [DOING]))
        self.assertEqual({rows["dev", "1", "execution"][name] for name in EFFICIENCIES}, {""})
        self.assertEqual(self.counted("invocations_missing"), 1)
        self.linked("a2", "10:20", "10:23")
        rows = self.effort(issue(1, [plan("dev"), records], [DOING]))
        self.assertEqual(rows["dev", "1", "execution"]["eff_time"], "0.2")
        self.assertEqual(self.counted("invocations_missing"), 0)

    def test_ac28_a_missing_transcript_empties_the_mixed_efficiency_too(self) -> None:
        records = ended(1, invocation("dev", 1, "complete", 15), invocation("dev", 1, "complete"), moment="11:00")
        self.linked("q", role="qa")
        row = self.effort(issue(1, [plan("dev"), records], [DOING]))["dev", "1", "execution"]
        self.assertEqual((row["source"], row["active_min"], row["eff_time"]), ("none", "", ""))
        self.linked("a1")
        row = self.effort(issue(1, [plan("dev"), records], [DOING]))["dev", "1", "execution"]
        self.assertEqual((row["source"], row["active_min"], row["eff_time"], row["eff_cost"]), ("transcript", "3", "0.6", ""))


class PrivacyTests(TelemetryCommandTestCase):
    def test_ac31_nothing_hostile_leaves_the_transcripts(self) -> None:
        noise = {name: SENTINEL for name in ("cwd", "gitBranch", "organizationUuid", "sessionId", "toolUseResult", SENTINEL)}
        self.transcript(
            f"{SENTINEL}1", said(at("10:00"), f"{issue_line()}\n{SENTINEL}", **noise), reply(SENTINEL, at("10:01"), model=SENTINEL),
            follow_up(at("10:02"), f"=cmd|{SENTINEL}\n{issue_line()}\n{SENTINEL}", origin={"kind": "coordinator", SENTINEL: SENTINEL}),
            reply("m2", at("10:03"), (f"{SENTINEL}", 1, 1, 1), model=f"{MODEL}\n{SENTINEL}"), f'{{"{SENTINEL}": ', role=SENTINEL)
        self.transcript("b", said(at("10:00"), f"issue {SENTINEL}#7 phase=execute"), reply("m3", at("10:01")),
                        role={"agentType": SENTINEL}, project=f"-{SENTINEL}")
        self.write(f"projects/-work/{SESSION}/subagents/agent-{SENTINEL} x.jsonl", SENTINEL)
        self.write(f"projects/-work/{SENTINEL}/subagents/agent-a.jsonl", SENTINEL)
        self.measure(issue(1), projects=("-work", f"-{SENTINEL}"))
        self.assertEqual(len(self.rows("invocations")), 3)

        for text in (self.stdout, self.stderr, *(content.decode() for content in self.files().values())):
            for part in (SENTINEL, SESSION, str(self.tmp), "agent-", "=cmd"):
                self.assertNotIn(part, text)

    def test_ac31_a_usage_error_shows_no_directory(self) -> None:
        """`--transcripts DIR/*` expands to one value and several stray arguments."""
        argv = [*self.telemetry_argv(issue(1)), self.tmp / f"projects/-{SENTINEL}"]
        self.assertEqual(self.run_main(*argv), 2)
        self.assertEqual(self.stdout, "")
        self.assertFalse(self.out.exists())
        self.assertNotIn(SENTINEL, self.stderr)

    def test_ac32_costs_are_called_api_equivalent_everywhere(self) -> None:
        self.linked("a1")
        self.measure(issue(1))
        self.assertIn("cost_unit: API-equivalent USD\n", self.stdout)
        summary = self.stdout
        self.assertEqual(self.run_main("--help"), 0)
        self.assertIn("API-equivalent USD", documentation())

        for text in (summary, self.stdout, documentation(), *(content.decode() for content in self.files().values())):
            self.assertNotRegex(text.lower(), r"billed|amount charged|invoiced")

        for name in ("invocations", "role_effort"):
            (row,) = self.rows(name)
            self.assertTrue(all(column.endswith("_usd_eq") for column in row if "cost" in column and column != "eff_cost"))

    def test_ac35_every_column_and_option_is_documented(self) -> None:
        documented = set(re.findall(r"`(--)?([a-z_-]+)`", documentation()))
        names = {name for _, name in documented}

        for column in HEADER.split(","):
            if not column.startswith("tokens_"):
                self.assertIn(column, names)

        for option in ("transcripts", "previous", "idle-cap-seconds", "price-table-version"):
            self.assertIn(f"--{option}", documentation())

        for text in ("tokens_*", "invocations_transcript", "cleanupPeriodDays", "orktree", "no session", "skip_issues"):
            self.assertIn(text, documentation())


class RetentionTests(TelemetryCommandTestCase):
    def setUp(self) -> None:
        super().setUp()
        records = [invocation("dev", 1, "complete")] * 3
        self.issues = (issue(1, [plan("dev"), ended(1, *records, moment="11:00")], [DOING]),)

    def test_ac36_rows_survive_generations_of_deleted_transcripts(self) -> None:
        own = self.out / "invocations.csv"
        runs = {"a1": ("10:00", "10:03"), "a2": ("10:10", "10:12"), "a3": ("10:20", "10:21")}

        for name, times in runs.items():
            self.linked(name, *times)

        self.measure(*self.issues)
        together = self.files()
        self.assertEqual(self.rows("role_effort")[0]["eff_time"], "0.2")
        shutil.rmtree(self.out)
        previous = None

        for name, times in runs.items():
            shutil.rmtree(self.tmp / "projects")
            self.linked(name, *times)
            self.measure(*self.issues, previous=previous)
            previous = own

        self.assertEqual(self.files(), together)
        shutil.rmtree(self.tmp / "projects")

        for _ in range(2):
            self.measure(*self.issues, previous=own, projects=())
            self.assertEqual(self.files(), together)

    def test_ac36_whatever_the_extractor_writes_is_read_back_unchanged(self) -> None:
        """Extreme times, tokens and models: the file of a run is always a valid --previous file."""
        rnd = random.Random(83)

        for case in range(12):
            for name in ("a1", "a2", "a3"):
                year, zone = rnd.choice(("0001", "1969", "2026", "9999")), rnd.choice(("Z", "+14:00", "-12:00"))
                events = [said(f"{year}-0{rnd.randint(1, 9)}-11T00:10:{rnd.randint(10, 59)}.{rnd.randint(0, 999999):06d}{zone}",
                               issue_line(phase=rnd.choice(("estimate", "execute"))))]

                for number in range(rnd.randint(0, 4)):
                    tokens = tuple(rnd.choice((0, 1, rnd.randint(0, 10**6), 10**12)) for _ in range(4))
                    events.append(reply(f"m{name}{number}", f"2026-01-05T10:{rnd.randint(10, 59)}:00.{rnd.randint(0, 999):03d}Z",
                                        tokens, rnd.choice((MODEL, HAIKU, "unknown-1"))))

                self.transcript(name, *events, role=rnd.choice(("dev", "qa")))

            with self.subTest(case=case):
                self.measure(*self.issues)
                first = self.files()
                previous = self.keep_previous()
                self.measure(*self.issues, previous=previous, projects=())
                self.assertEqual(self.files(), first)

    def test_ac37_the_rows_of_a_skipped_issue_do_not_come_back(self) -> None:
        self.linked("a1")
        self.measure(*self.issues)
        self.keep_previous()
        own = self.out / "invocations.csv"
        config = copy.deepcopy(CONFIG)
        config["repos"][REPO]["skip_issues"] = [1]
        self.measure(*self.issues, config=config, previous=own, projects=())
        self.assertEqual((self.rows("invocations"), self.rows("role_effort")), ([], []))
        self.assertEqual(self.counted("previous_rows_skipped_issue"), 1)
        self.measure(*self.issues, previous=own, projects=())
        self.assertEqual(self.rows("invocations"), [])
        self.assertEqual({row["source"] for row in self.rows("role_effort")}, {"none"})


if __name__ == "__main__":
    unittest.main()
