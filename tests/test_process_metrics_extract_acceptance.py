"""QA acceptance tests of process-metrics/pm_extract.py (issue #82): the command as the owner runs it, in its own
process, on synthetic files. Each test is named after the criterion it proves."""

from __future__ import annotations

import copy
import csv
import itertools
import json
import os
import random
import re
import shutil
import subprocess
import sys
import unittest

from process_metrics_support import (
    CONFIG,
    EXTRACTOR_DIR,
    LOGIN,
    MARKER,
    REPO,
    REPO_ROOT,
    ExtractorTestCase,
    at,
    board,
    body,
    bug,
    comment,
    estimate,
    finding,
    header,
    invocation,
    issue,
    json_lines,
    label,
    page,
    planning,
    resolution,
    transition,
)

SCRIPT = EXTRACTOR_DIR / "pm_extract.py"
NAMES = ("issues.csv", "role_effort.csv", "findings.csv")
OTHER_LOGIN = "second-user"
OTHER_REPO = "example-owner/other.repo"
TWO_REPOS = {
    "trusted_logins": [LOGIN, OTHER_LOGIN],
    "repos": {REPO: CONFIG["repos"][REPO], OTHER_REPO: {"alias": "p2", "kind": "client"}},
}
PLAN = comment(planning("dev", "reviewer", "qa"), at("09:00"), 1)
DOING = board("Doing", at("10:00"))
# One text that would be unsafe or identifying in every place it could leak to.
SENTINEL = "=HYPERLINK-zq9sentinel"
CELL = re.compile(r"(?:[a-z0-9][a-z0-9._-]*|[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}Z|(?:F|AC|RC)[1-9][0-9]*)?")
ERROR = re.compile(r"error: [a-z_.-]+(?: [0-9]+)?(?:: [a-z]+ [0-9]+)?: [a-z_]+\n")
# Runs the script under an audit hook and reports the files it opened and any network or process event.
AUDIT = """
import json, runpy, sys
report, script, *argv = sys.argv[1:]
events = []
def hook(name, args):
    if name == "open" and isinstance(args[0], (str, bytes)):
        events.append(["open", str(args[0])])
    elif name.split(".")[0] in ("socket", "subprocess", "urllib", "http", "webbrowser") or name in (
            "os.system", "os.exec", "os.fork", "os.posix_spawn", "os.putenv"):
        events.append([name, ""])
sys.path.insert(0, script.rsplit("/", 1)[0])
sys.argv = [script, *argv]
sys.addaudithook(hook)
try:
    runpy.run_path(script, run_name="__main__")
except SystemExit as end:
    code = end.code
seen = list(events)
open(report, "w").write(json.dumps({"code": code, "events": seen}))
"""


class CommandTestCase(ExtractorTestCase):
    """Runs the command in a subprocess, from a directory outside the checkout."""

    def argv(self, *exports: object, config: object = CONFIG, local_dir: object = None) -> list[str]:
        argv = ["--config", self.write("config.json", config), "--out", self.out]

        for ordinal, content in enumerate(exports, start=1):
            argv += ["--export", self.write(f"export-{ordinal}.jsonl", json_lines(content))]

        return [str(arg) for arg in argv + (["--local-dir", local_dir] if local_dir else [])]

    def run_main(self, *argv: object, env: dict | None = None, umask: int = -1) -> int:
        result = subprocess.run([sys.executable, str(SCRIPT), *(str(arg) for arg in argv)], cwd=self.tmp, text=True,
                                env={**os.environ, **(env or {})}, umask=umask, capture_output=True, timeout=60,
                                check=False)
        self.stdout, self.stderr = result.stdout, result.stderr

        return result.returncode

    def files(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.out.iterdir()}

    def row(self, number: int, name: str = "issues") -> dict[str, str]:
        (found,) = [row for row in self.rows(name) if row["issue_number"] == str(number)]

        return found

    def assert_no_leak(self, *texts: str) -> None:
        written = [content.decode() for content in self.files().values()] if self.out.exists() else []

        for text, where in itertools.product(texts, [self.stdout, self.stderr, *written]):
            self.assertNotIn(text.lower(), where.lower())


def leaves(value: object, path: tuple = ()):
    """(path, value) of every scalar in a JSON value."""
    if isinstance(value, dict):
        for key, child in value.items():
            yield from leaves(child, (*path, key))
    elif isinstance(value, list):
        for index, child in enumerate(value):
            yield from leaves(child, (*path, index))
    else:
        yield path, value


def replaced(value: object, path: tuple, new: object) -> object:
    changed = copy.deepcopy(value)
    node = changed

    for step in path[:-1]:
        node = node[step]

    node[path[-1]] = new

    return changed


def removed(value: object, path: tuple) -> object:
    changed = copy.deepcopy(value)
    node = changed

    for step in path[:-1]:
        node = node[step]

    del node[path[-1]]

    return changed


def full_export() -> list[dict]:
    """Two pages with every kind of node the export holds."""
    first = issue(
        1,
        [PLAN,
         comment([header(1), invocation("dev", 1, "complete"), invocation("qa", 1, "not_ready"), bug("F1", 1, "RC1"),
                  resolution("F1", "applied")], at("11:00"), 2),
         comment([header(2), invocation("dev", 2, "complete", 10), bug("F2", 2, "RC1"),
                  invocation("privacy-reviewer", 2, "no_findings")], at("12:00"), 3),
         comment("ordinary text", at("12:30"), 4, "someone-else"), comment("gone", at("12:40"), 5, None)],
        [DOING, board("To Homologation", at("13:00")), label(at("09:30")), label(at("09:40"), added=False)],
        at("14:00"), "COMPLETED",
    )

    return [page([first], more=True), page([issue(2)])]


class IssueCriterionSevenTests(CommandTestCase):
    """AC29: the seven cases the issue lists, together in one export."""

    def test_ac29_the_seven_cases_in_one_run(self) -> None:
        cycle = [header(1), invocation("dev", 1, "complete")]
        status = self.run_pages([page([
            issue(1, [PLAN, comment(cycle, at("11:00"), 2)], [DOING]),
            issue(2, [PLAN, comment([*cycle, invocation("qa", 1, "approved")], at("11:00"), 2)], [DOING]),
            issue(3, [PLAN, comment([*cycle, f"{SENTINEL} free text",
                                     cycle[1].replace("complete", SENTINEL)], at("11:00"), 2)], [DOING]),
            issue(4, [comment(cycle, at("11:00"), 2)], [DOING]),
            issue(5, [comment(planning("dev"), at("10:01"), 1), comment(cycle, at("11:00"), 2)], [DOING]),
            issue(6, [PLAN, comment(cycle, at("11:00"), 2),
                      comment([header(2), invocation("dev", 2, "complete")], at("12:00"), 3)], [DOING]),
            issue(7, [PLAN, comment([*cycle, invocation("security-reviewer", 1, "findings")], at("11:00"), 2)], [DOING]),
        ])])
        self.assertEqual(status, 0, self.stderr)

        valid = self.row(1)
        self.assertEqual((valid["records_valid"], valid["records_rejected"], valid["coverage"], valid["eff_eligible"]),
                         ("4", "0", "1", "true"))
        self.assertEqual((self.row(2)["records_rejected"], self.row(2)["coverage"]), ("1", "0.8"))
        self.assertEqual((self.row(3)["records_valid"], self.row(3)["records_rejected"]), ("4", "2"))
        self.assert_no_leak(SENTINEL, "free text")
        self.assertEqual((self.row(4)["planning_status"], self.row(4)["estimate_before_doing"],
                          self.row(4)["eff_eligible"]), ("no_planning", "", "false"))
        self.assertEqual([row["planned"] for row in self.rows("role_effort") if row["issue_number"] == "4"], [""])
        self.assertEqual((self.row(5)["estimate_before_doing"], self.row(5)["eff_eligible"]), ("false", "false"))
        self.assertEqual([(row["cycle"], row["estimate_min"]) for row in self.rows("role_effort")
                          if row["issue_number"] == "6" and row["role"] == "dev"], [("1", "30"), ("2", "")])
        self.assertEqual({row["role"]: row["planned"] for row in self.rows("role_effort") if row["issue_number"] == "7"},
                         {"dev": "planned", "reviewer": "planned_not_run", "qa": "planned_not_run",
                          "security-reviewer": "unplanned"})

    def test_ac12_nothing_the_agent_writes_moves_the_boards_doing(self) -> None:
        for moment in ("2020-01-01T00:00:00Z", "2030-01-01T00:00:00Z"):
            with self.subTest(transition=moment):
                row = self.issue_row(comment(planning("dev"), at("10:01"), 1),
                                     comment([header(1), transition("doing", moment)], at("08:00"), 2), events=[DOING])
                self.assertEqual((row["first_doing_at"], row["first_doing_source"], row["estimate_before_doing"]),
                                 (at("10:00"), "board", "false"))

    def test_ac12_a_board_the_owner_did_not_configure_does_not_prove_the_order(self) -> None:
        row = self.issue_row(PLAN, events=[board("Doing", at("08:00"), "PVT_other"), board("Doing", at("07:00"), None)])
        self.assertEqual((row["first_doing_at"], row["estimate_before_doing"], row["eff_eligible"]), ("", "", "false"))

    def test_ac13_an_edit_to_a_cycle_comment_keeps_the_planning_proof(self) -> None:
        row = self.issue_row(PLAN, comment([header(1), invocation("dev", 1, "complete")], at("11:00"), 2,
                                           edited=at("12:00")), events=[DOING])
        self.assertEqual((row["estimate_before_doing"], row["eff_eligible"], row["comments_edited"]), ("true", "true", "1"))

    def test_ac13_an_edited_planning_comment_that_survives_is_not_replaced_by_a_later_one(self) -> None:
        row = self.issue_row(comment(planning("dev"), at("09:00"), 1, edited=at("09:30")),
                             comment(planning("dev"), at("09:10"), 2), events=[DOING])
        self.assertEqual((row["planning_created_at"], row["estimate_before_doing"], row["eff_eligible"],
                          row["blocks_duplicate"]), (at("09:00"), "", "false", "1"))


class RejectedLineTests(CommandTestCase):
    """AC8 and AC9 through a whole run: one bad line costs one line."""

    GOOD = invocation("reviewer", 1, "findings")
    BLOCKED = '{"rec":"estimate_blocked","role":"qa","blocked_reason":"too_large"}'

    def test_ac8_each_bad_line_is_counted_and_the_neighbours_survive(self) -> None:
        good = self.GOOD
        bad = {
            "duplicate key": good.replace('"cycle":1', '"cycle":1,"cycle":1'),
            "unknown key": good.replace("}", f',"note":"{SENTINEL}"}}'),
            "nested": good.replace('"findings"', f'{{"a":"{SENTINEL}"}}'),
            "array": f'["{SENTINEL}"]',
            "null": good.replace("false", "null"),
            "backslash": good.replace("findings", "find\\u0069ngs"),
            "NaN": good.replace('"checks_run":1', '"checks_run":NaN'),
            "negative infinity": good.replace('"checks_run":1', '"checks_run":-Infinity'),
            "fraction": good.replace('"cycle":1', '"cycle":1.0'),
            "exponent": good.replace('"checks_run":1', '"checks_run":1e0'),
            "boolean as number": good.replace('"cycle":1', '"cycle":true'),
            "oversized": good.replace('"checks_run":1', '"checks_run":' + "1" * 6000),
            "below the bounds": good.replace('"checks_run":1', '"checks_run":-1'),
            "other role's verdict": good.replace("findings", "ready"),
            "upper case": good.replace("findings", "Findings"),
            "declared without the main agent": good.replace("}", ',"source":"declared","duration_min":5}'),
            "main agent as reviewer": invocation("reviewer", 1, "findings", 5),
            "line separator": good + "\u2028" + good,
            "form feed": good + "\x0c" + good,
            "unpaired surrogate": good.replace("findings", "\ud800"),
            "null character": good.replace("findings", "\x00"),
            "impossible date": transition("doing", "2026-02-30T10:00:00Z"),
            "deep": "[" * 50_000,
            "test bug by a reviewer": bug("F1", 1, "RC1").replace('"qa"', '"reviewer"', 1),
            "id above the pattern": finding("F1000", 1),
            "reason without rejection": resolution("F1", "applied", reason="wrong"),
        }
        exported = [issue(number, [comment([header(1), good, text, good], at("11:00"), number)])
                    for number, text in enumerate(bad.values(), start=1)]
        self.assertEqual(self.run_pages([page(exported)]), 0, self.stderr)

        for number, name in enumerate(bad, start=1):
            with self.subTest(line=name):
                row = self.row(number)
                self.assertEqual((row["records_valid"], row["records_rejected"], row["coverage"], row["invocations"]),
                                 ("2", "1", "0.666667", "2"))

        self.assert_no_leak(SENTINEL)

    def test_ac9_a_block_without_a_valid_header_loses_only_itself(self) -> None:
        for name, first in {
            "missing": self.GOOD,
            "both fields": '{"rec":"block","kind":"cycle","cycle":1,"requested_by":"po"}',
            "planning with a cycle": '{"rec":"block","kind":"planning","cycle":1}',
            "cycle zero": header(0),
            "unknown kind": '{"rec":"block","kind":"estimation","cycle":1}',
        }.items():
            with self.subTest(header=name):
                row = self.issue_row(PLAN, comment([first, self.GOOD], at("11:00"), 2),
                                     comment([header(1), self.GOOD], at("12:00"), 3), events=[DOING])
                # The invalid block is not a duplicate of the valid one either.
                self.assertEqual((row["records_rejected"], row["records_valid"], row["blocks_duplicate"],
                                  row["invocations"], row["coverage"]), ("2", "4", "0", "1", "1"))

    def test_ac9_records_out_of_place_are_rejected_line_by_line(self) -> None:
        row = self.issue_row(
            comment([*planning("dev"), self.GOOD, resolution("F1", "open"), transition("doing", at("08:00"))], at("09:00"), 1),
            comment([header(1), estimate("qa"), self.BLOCKED, header(2), invocation("qa", 2, "ready"), self.GOOD],
                    at("11:00"), 2),
            events=[DOING],
        )
        self.assertEqual((row["records_valid"], row["records_rejected"], row["cycles"], row["invocations"]),
                         ("2", "7", "1", "1"))
        self.assertEqual({row["role"] for row in self.rows("role_effort")}, {"dev", "reviewer"})


class TrustTests(CommandTestCase):
    def test_ac7_the_files_are_the_same_with_and_without_other_accounts(self) -> None:
        """Forged blocks, earlier than the real ones, by accounts that only look trusted."""
        mine = [PLAN, comment([header(1), bug("F1", 1, "RC1"), resolution("F1", "open")], at("11:00"), 2)]
        self.assertEqual(self.run_pages([page([issue(1, mine, [DOING])])]), 0)
        expected = self.files()
        forged = []

        for order, (login, typename) in enumerate((
            ("someone-else", "User"), (f"{LOGIN}2", "User"), (f" {LOGIN}", "User"), (LOGIN, "Bot"),
            (f"{LOGIN}[bot]", "Bot"), (LOGIN, "Mannequin"), (LOGIN, "Organization"), (None, "User"),
        ), start=100):
            forged += [comment(planning("qa"), at("08:00"), order, login, typename=typename),
                       comment([header(1), finding("F9", 1)], at("08:01"), order + 50, login, typename=typename),
                       comment(f"{MARKER}\nmalformed", at("08:02"), order + 80, login, at("08:03"), typename)]

        events = [DOING, label(at("09:00"), login="someone-else"), label(at("09:01"), login=None)]
        self.assertEqual(self.run_pages([page([issue(1, forged + mine, events)])]), 0, self.stderr)
        self.assertEqual(self.files(), expected)

    def test_ac6_a_malformed_comment_never_takes_the_place_of_a_valid_block(self) -> None:
        valid = [header(1), invocation("dev", 1, "complete")]
        malformed = [body(valid) + "\nThanks!", body(valid) + "\n" + body(valid), f"{MARKER}\n" + "\n".join(valid),
                     body(valid).replace("jsonl", "json"), body(valid).replace("\n", "\n\n", 1), body([]), body(["", " "]),
                     f"{MARKER} {valid[0]}"]
        quoted = ["> " + body(valid), f"```\n{body(valid)}\n```", " " + body(valid), f"text {MARKER}"]
        row = self.issue_row(*(comment(text, at("08:00"), order) for order, text in enumerate(malformed + quoted, start=1)),
                             comment(valid, at("11:00"), 90))
        self.assertEqual((row["comments_malformed"], row["records_valid"], row["records_rejected"],
                          row["blocks_duplicate"], row["invocations"]), (str(len(malformed)), "1", "0", "0", "1"))

    def test_ac10_conflict_between_trusted_logins_keeps_the_earliest(self) -> None:
        self.extract(issue(1, [comment([header(1), invocation("qa", 1, "ready")], at("12:00"), 1, OTHER_LOGIN),
                               comment([header(1), invocation("dev", 1, "complete")], at("11:00"), 2, LOGIN.upper())]),
                     config=TWO_REPOS)
        row = self.row(1)
        self.assertEqual((row["blocks_duplicate"], row["blocks_conflict"], row["records_valid"]), ("1", "1", "1"))
        self.assertEqual([row["role"] for row in self.rows("role_effort")], ["dev"])

    def test_ac15_the_label_of_another_account_neither_adds_nor_removes(self) -> None:
        for name, events, expected in (
            ("removed by another account", [label(at("09:00")), label(at("11:00"), False, "someone-else")], "true"),
            ("added by another account", [label(at("09:00"), login="someone-else")], "false"),
            ("removed by a trusted one", [label(at("11:00"), False), label(at("09:00"))], "false"),
            ("added again", [label(at("12:00")), label(at("09:00")), label(at("11:00"), False)], "true"),
        ):
            with self.subTest(case=name):
                row = self.issue_row(PLAN, events=[DOING, *events])
                self.assertEqual((row["scope_change"], row["eff_eligible"]),
                                 (expected, "false" if expected == "true" else "true"))


class LocalRecordTests(CommandTestCase):
    def test_ac11_the_references_local_file_is_extracted_without_an_export_of_its_issue(self) -> None:
        reference = (REPO_ROOT / "core/skills/process-metrics/references/records-v1.md").read_text(encoding="utf-8")
        text = re.search(r"A synthetic local file with two blocks:\n\n```text\n(.*?)```", reference, re.DOTALL).group(1)
        self.write(f"local/{REPO}/12.jsonl", text)
        self.extract(local_dir=self.tmp / "local")
        row = self.row(12)
        self.assertEqual(
            (row["source"], row["cycles"], row["findings"], row["invocations"], row["records_valid"], row["coverage"],
             row["first_doing_at"], row["first_doing_source"], row["last_to_homologation_at"], row["scope_change"],
             row["closed_at"], row["planning_status"]),
            ("local", "2", "1", "2", "6", "1", at("15:00"), "transition", at("17:00"), "", "", "no_planning"),
        )
        self.assertEqual([(row["finding_id"], row["resolution"]) for row in self.rows("findings")], [("F1", "applied")])

    def test_ac10_local_and_comment_blocks_of_one_issue_are_joined_by_header(self) -> None:
        local = self.local(1, planning("dev", "qa", requested_by="dev"),
                           [header(1), invocation("qa", 1, "ready")], [header(2), invocation("dev", 2, "complete", 15)],
                           [header(2), invocation("qa", 2, "ready")])
        self.extract(issue(1, [comment([header(1), invocation("dev", 1, "complete", 45)], at("11:00"), 2)], [DOING]),
                     local_dir=local)
        row = self.row(1)
        # A local planning block cannot prove its time, and stays in the efficiencies.
        self.assertEqual((row["source"], row["planning_created_at"], row["estimate_before_doing"], row["eff_eligible"],
                          row["blocks_duplicate"], row["requested_by"]), ("mixed", "", "", "true", "2", "dev"))
        dev = [row for row in self.rows("role_effort") if row["role"] == "dev"]
        self.assertEqual([(row["cycle"], row["active_min"], row["eff_time"], row["source"]) for row in dev],
                         [("1", "45", "2", "declared"), ("2", "15", "", "declared")])

    def test_ac8_a_local_file_is_split_on_line_feeds_only(self) -> None:
        good = invocation("qa", 1, "ready")

        for name, separator in {"line separator": "\u2028", "form feed": "\x0c", "next line": "\x85"}.items():
            with self.subTest(separator=name):
                local = self.local(1, [header(1), good + separator + good, good])
                self.extract(local_dir=local)
                row = self.row(1)
                self.assertEqual((row["records_valid"], row["records_rejected"], row["coverage"]), ("1", "1", "0.5"))

    def test_ac11_a_refused_local_directory_writes_nothing_and_names_nothing(self) -> None:
        self.write("local/hidden-owner/hidden-repo/1.jsonl", header(1))
        self.assert_refused(self.run_pages([page([issue(1)])], local_dir=self.tmp / "local"), "unconfigured_repository")
        self.assert_no_leak("hidden")

    def test_ac11_the_sanitized_path_is_the_only_one_accepted(self) -> None:
        self.write("local/example-owner/other-repo/3.jsonl", f"{header(1)}\n")
        self.extract(config=TWO_REPOS, local_dir=self.tmp / "local")
        self.assertEqual([(row["repo_alias"], row["repo_kind"]) for row in self.rows("issues")], [("p2", "client")])
        self.write("local/example-owner/other.repo/3.jsonl", f"{header(1)}\n")
        self.assertEqual(self.run_pages([page([])], config=TWO_REPOS, local_dir=self.tmp / "local"), 2)


class EffortTests(CommandTestCase):
    def test_ac18_every_plan_is_counted_once_whatever_ran(self) -> None:
        """Seeded random plans and runs: per issue the estimates add up to the planning block and the key is unique."""
        generator = random.Random(82)
        roles = ("dev", "devops", "reviewer", "ux-reviewer", "qa")
        verdicts = {"dev": "complete", "devops": "partial", "reviewer": "findings", "ux-reviewer": "no_findings",
                    "qa": "ready", "architect": "none"}
        exported, plans = [], {}

        for number in range(1, 41):
            planned = {role: (generator.randint(1, 99), generator.randint(1, 9) / 4, generator.randint(1, 10**6))
                       for role in generator.sample(roles, generator.randint(0, 5))}
            plan = [planning()[0], *(estimate(role, *values) for role, values in planned.items())]
            # A repeated estimate never counts.
            plan += [estimate(role) for role in list(planned)[:1]]
            cycles = [comment([header(cycle), *(invocation(role, cycle, verdicts[role]) for role in
                                                generator.choices(list(verdicts), k=generator.randint(0, 5)))],
                              at("11:00"), 10 + cycle) for cycle in generator.sample(range(1, 6), 3)]
            plans[number] = planned
            exported.append(issue(number, [comment(plan, at("09:00"), 1), *cycles], [DOING]))

        self.assertEqual(self.run_pages([page(exported)]), 0, self.stderr)
        rows = self.rows("role_effort")
        keys = [tuple(row[name] for name in ("repo_alias", "issue_number", "role", "cycle", "phase")) for row in rows]
        self.assertEqual(len(keys), len(set(keys)))

        for number, planned in plans.items():
            mine = [row for row in rows if row["issue_number"] == str(number)]
            carriers = [row["role"] for row in mine if row["estimate_min"]]
            with self.subTest(issue=number):
                self.assertEqual(sorted(carriers), sorted(planned))

                for position, name in enumerate(("estimate_min", "estimate_usd_eq", "estimate_tokens")):
                    self.assertEqual({row["role"]: float(row[name]) for row in mine if row[name]},
                                     {role: values[position] for role, values in planned.items()})

                for row in mine:
                    self.assertEqual(row["planned"] == "", row["role"] == "architect")
                    self.assertTrue(row["cycle"] or (row["invocations"] == "0" and row["estimate_min"]))
                    self.assertNotEqual((row["planned"], bool(row["cycle"])), ("planned_not_run", True))

    def test_ac18_the_estimate_is_on_the_lowest_cycle_that_ran_even_published_out_of_order(self) -> None:
        self.extract(issue(1, [PLAN, comment([header(10), invocation("dev", 10, "complete", 10)], at("11:00"), 2),
                               comment([header(2), invocation("dev", 2, "complete", 50)], at("12:00"), 3)], [DOING]))
        rows = [row for row in self.rows("role_effort") if row["role"] == "dev"]
        self.assertEqual([(row["cycle"], row["estimate_min"], row["eff_time"]) for row in rows],
                         [("2", "30", "2"), ("10", "", "")])

    def test_ac19_one_invocation_without_an_actual_empties_the_efficiency(self) -> None:
        for name, extra in {"dev as a subagent": invocation("dev", 2, "complete"),
                            "devops holds the role": invocation("devops", 2, "complete")}.items():
            with self.subTest(case=name):
                self.extract(issue(1, [PLAN, comment([header(1), invocation("dev", 1, "complete", 30)], at("11:00"), 2),
                                       comment([header(2), extra], at("12:00"), 3)], [DOING]))
                self.assertEqual({row["eff_time"] for row in self.rows("role_effort")}, {""})

    def test_ac19_a_late_plan_keeps_its_estimates_and_loses_its_efficiency(self) -> None:
        self.extract(issue(1, [comment(planning("dev"), at("10:01"), 1),
                               comment([header(1), invocation("dev", 1, "complete", 30)], at("11:00"), 2)], [DOING]))
        (row,) = self.rows("role_effort")
        self.assertEqual((row["estimate_min"], row["active_min"], row["eff_time"], row["source"]),
                         ("30", "30", "", "declared"))

    def test_ac19_the_columns_of_the_telemetry_stay_empty(self) -> None:
        self.assertEqual(self.run_pages(full_export()), 0, self.stderr)
        empty = ("cost_usd_eq", "tokens_input", "tokens_output", "tokens_cache_creation", "tokens_cache_read",
                 "tokens_total", "eff_cost", "eff_tokens")
        self.assertEqual({row[name] for row in self.rows("role_effort") for name in empty}, {""})
        self.assertEqual({row["phase"] for row in self.rows("role_effort")}, {"execution"})


class FindingRowTests(CommandTestCase):
    def test_ac21_the_contracts_finding_rules_in_the_files(self) -> None:
        self.extract(issue(1, [
            comment([header(1), bug("F1", 1, "RC1"), bug("F2", 1, "RC1"), finding("F3", 1), finding("F3", 1, kind="improvement"),
                     resolution("F1", "applied"), resolution("F1", "open"), resolution("F2", "applied"),
                     resolution("F9", "open")], at("11:00"), 1),
            comment([header(2), bug("F4", 2, "RC1"), bug("F5", 2, "RC2"), finding("F3", 2), resolution("F3", "applied"),
                     resolution("F1", "rejected", reason="wrong"), resolution("F5", "open")], at("12:00"), 2),
        ]))
        self.assertEqual(
            [(row["finding_id"], row["cycle"], row["recurrence"], row["resolution"], row["reason"])
             for row in self.rows("findings")],
            [("F1", "1", "false", "rejected", "wrong"), ("F2", "1", "false", "applied", ""), ("F3", "1", "", "", ""),
             ("F4", "2", "true", "", ""), ("F5", "2", "false", "open", "")],
        )
        row = self.row(1)
        self.assertEqual((row["findings"], row["test_bugs"], row["recurrences"], row["unresolved_findings"],
                          row["records_rejected"]), ("5", "2", "1", "2", "4"))


class PrivacyTests(CommandTestCase):
    def test_ac23_a_sentinel_in_any_text_of_the_export_never_leaks(self) -> None:
        """Every text of the export in turn, so a field added later is covered too."""
        pages = full_export()

        for path, value in leaves(pages):
            if not isinstance(value, str):
                continue

            with self.subTest(path=path):
                shutil.rmtree(self.out, ignore_errors=True)
                status = self.run_pages(replaced(pages, path, SENTINEL))
                self.assertIn(status, (0, 2), self.stderr)
                self.assert_no_leak(SENTINEL, "Traceback", str(self.tmp))

                if status == 2:
                    self.assertRegex(self.stderr, ERROR)
                    self.assertFalse(self.out.exists())

    def test_ac23_a_sentinel_in_the_config_or_the_file_names_never_leaks(self) -> None:
        for path, value in leaves(CONFIG):
            if isinstance(value, str):
                with self.subTest(path=path):
                    self.assertEqual(self.run_pages([page([])], config=replaced(CONFIG, path, SENTINEL)), 2)
                    self.assert_no_leak(SENTINEL)

        named = replaced(CONFIG, ("repos", SENTINEL), {"alias": "p2", "kind": "own"})
        self.assertEqual(self.run_pages([page([])], config=named), 2)
        self.assert_no_leak(SENTINEL)

        for text in (f"{{{SENTINEL}", f'{{"a":"{SENTINEL}","a":1}}', f'"{SENTINEL}"'):
            self.assertEqual(self.run_pages(text), 2)
            self.assert_no_leak(SENTINEL)

        self.local(1, [header(1), SENTINEL])
        self.write(f"local/{REPO}/{SENTINEL}", "")
        self.assertEqual(self.run_pages([page([])], local_dir=self.tmp / "local"), 2)
        self.assert_no_leak(SENTINEL)

    def test_ac24_every_cell_is_an_id_a_category_a_time_or_a_number(self) -> None:
        self.assertEqual(self.run_pages(full_export()), 0, self.stderr)
        self.assert_no_leak(LOGIN, "someone-else", *REPO.split("/"), "PVT_", "http", "ordinary text")

        for name in NAMES:
            with (self.out / name).open(encoding="utf-8", newline="") as stream:
                rows = list(csv.reader(stream))

            self.assertGreater(len(rows), 1, name)
            self.assertEqual([cell for row in rows for cell in row if not CELL.fullmatch(cell)], [])

    def test_ac24_an_alias_that_equals_a_sanitized_name_is_refused(self) -> None:
        for name, alias in (("Example_Owner/some.repo", "some-repo"), ("Example_Owner/some.repo", "example-owner"),
                            (f"owner/{'n' * 40}", "n" * 32), ("owner/repo", LOGIN)):
            with self.subTest(alias=alias):
                config = {"trusted_logins": [LOGIN], "repos": {name: {"alias": alias, "kind": "own"}}}
                self.assert_refused(self.run_pages([page([], repo=name)], config=config), "alias_reveals_a_name")

    def test_ac3_only_the_given_files_are_opened_at_run_time(self) -> None:
        local = self.local(1, [header(3), invocation("qa", 3, "ready")])
        report = self.tmp / "audit.json"
        argv = self.argv(full_export(), local_dir=local)
        result = subprocess.run([sys.executable, "-c", AUDIT, str(report), str(SCRIPT), *argv], cwd=self.tmp,
                                capture_output=True, text=True, timeout=60, check=False)
        self.assertEqual(result.returncode, 0, result.stderr)
        audit = json.loads(report.read_text())
        self.assertEqual(audit["code"], 0)
        self.assertEqual([event for event in audit["events"] if event[0] != "open"], [])
        opened = {path for _, path in audit["events"] if path.startswith(str(self.tmp))}
        allowed = {str(self.tmp / name) for name in ("config.json", "export-1.jsonl", f"local/{REPO}/1.jsonl")}
        self.assertTrue(allowed <= opened)
        self.assertEqual([path for path in opened - allowed if not path.startswith(f"{self.out}/.")], [])
        home = os.path.expanduser("~")
        code = (str(REPO_ROOT), sys.prefix, sys.base_prefix, str(self.tmp), os.path.dirname(os.__file__))
        self.assertEqual([path for kind, path in audit["events"] if kind == "open" and path.startswith(home)
                          and not path.startswith(code)], [])


class RefusalTests(CommandTestCase):
    def test_ac25_every_field_of_the_export_is_required(self) -> None:
        """Each key in turn: without it the run stops and nothing is written."""
        pages = full_export()
        paths = {path[:end] for path, _ in leaves(pages) for end in range(1, len(path) + 1)
                 if isinstance(path[end - 1], str)}

        for path in sorted(paths, key=str):
            # The cursor is for `gh` only.
            if path[-1] == "endCursor":
                continue

            with self.subTest(path=path):
                self.assert_refused(self.run_pages(removed(pages, path)), "missing_field")

    def test_ac25_an_export_cut_anywhere_is_refused(self) -> None:
        text = json_lines(full_export())

        for size in [*range(0, len(text) - 1, len(text) // 40), text.index("\n"), text.index("\n") + 1, len(text) - 2]:
            with self.subTest(size=size):
                self.assertEqual(self.run_pages(text[:size]), 2)
                self.assertFalse(self.out.exists())

    def test_ac25_a_refused_run_keeps_the_files_of_the_run_before(self) -> None:
        self.assertEqual(self.run_pages(full_export()), 0)
        before = self.files()
        changed = full_export()
        changed[1]["data"]["repository"]["issues"]["nodes"] += [issue(3), issue(1)]

        for name, pages, category in (
            ("repeated issue", changed, "repeated_issue"),
            ("errors", [*full_export()[:1], {**full_export()[1], "errors": [{"message": SENTINEL}]}], "graphql_errors"),
            ("several repositories", [full_export()[0], page([], repo=OTHER_REPO)], "several_repositories"),
            ("no page", [], "empty_export"),
        ):
            with self.subTest(case=name):
                self.assertEqual(self.run_pages(pages, config=TWO_REPOS), 2)
                self.assertIn(category, self.stderr)
                self.assertEqual(self.files(), before)
                self.assert_no_leak(SENTINEL)

    def test_ac25_one_bad_export_among_good_ones_writes_nothing(self) -> None:
        good = full_export()
        other = page([issue(1)], more=True, repo=OTHER_REPO)
        self.assert_refused(self.run_pages(good, [other], config=TWO_REPOS), "export 2: incomplete_pages")
        self.assert_refused(self.run_pages(good, good, config=TWO_REPOS), "export 2: issue 1: repeated_issue")
        self.assert_refused(self.run_pages(good, [page([], repo="another/repo")], config=TWO_REPOS), "unmapped_repository")

    def test_ac25_each_path_inside_a_worktree_or_submodule_is_refused(self) -> None:
        """Both have a `.git` file instead of a directory."""
        self.write("work/.git", "gitdir: elsewhere\n")
        local = self.local(1, [header(1)])
        argv = self.argv([page([issue(1)])], local_dir=local)

        for option in ("--config", "--export", "--local-dir", "--out"):
            with self.subTest(option=option):
                moved = list(argv)
                position = moved.index(option) + 1
                inside = self.tmp / "work" / option.strip("-")

                if option == "--local-dir":
                    shutil.copytree(local, inside)
                elif option != "--out":
                    shutil.copy(moved[position], inside)

                moved[position] = str(inside)
                self.assert_refused(self.run_main(*moved), "inside_git_repository")
                self.assertFalse((self.tmp / "work/out").exists())

    def test_ac25_a_link_is_refused_for_each_path(self) -> None:
        local = self.local(1, [header(1)])
        (self.tmp / "real-out").mkdir()
        argv = self.argv([page([issue(1)])], local_dir=local)

        for option in ("--config", "--export", "--local-dir", "--out"):
            with self.subTest(option=option):
                linked = list(argv)
                position = linked.index(option) + 1
                link = self.tmp / f"link{option}"
                link.symlink_to(self.tmp / "real-out" if option == "--out" else linked[position])
                linked[position] = str(link)
                self.assertEqual(self.run_main(*linked), 2, self.stderr)
                self.assertRegex(self.stderr, ERROR)
                self.assertEqual(list((self.tmp / "real-out").iterdir()), [])
                self.assertFalse(self.out.exists())


class DeterminismTests(CommandTestCase):
    def test_ac26_order_and_environment_do_not_change_a_byte(self) -> None:
        first = [PLAN, comment([header(1), invocation("dev", 1, "complete", 0.1), invocation("dev", 1, "complete", 0.2),
                                invocation("dev", 1, "complete", 0.3), bug("F1", 1, "RC1")], at("11:00"), 2),
                 comment([header(1), invocation("qa", 1, "ready")], at("11:00"), 10, OTHER_LOGIN)]
        events = [DOING, label(at("09:00")), label(at("09:00"), False), board("Doing", at("12:00"))]
        nodes = [issue(10, first, events), issue(9, first, events), issue(2)]
        other = [page([issue(2, [PLAN])], repo=OTHER_REPO)]
        local = self.local(2, [header(1), invocation("qa", 1, "ready")])
        self.assertEqual(self.run_pages([page(nodes)], other, config=TWO_REPOS, local_dir=local), 0, self.stderr)
        expected = self.files()
        self.assertEqual([(row["repo_alias"], row["issue_number"]) for row in self.rows("issues")],
                         [("p1", "2"), ("p1", "9"), ("p1", "10"), ("p2", "2")])
        shuffled = [issue(10, first[::-1], events[::-1]), issue(2), issue(9, first[1:] + first[:1], events[2:] + events[:2])]
        pages = [page(shuffled[2:]), page(shuffled[:2], more=True)]
        config = {"repos": dict(reversed(TWO_REPOS["repos"].items())), "trusted_logins": [OTHER_LOGIN, LOGIN]}

        for seed, env in enumerate(({"TZ": "Asia/Tokyo"}, {"LC_ALL": "C", "PYTHONUTF8": "0"},
                                    {"PYTHONIOENCODING": "ascii", "HOME": "/nonexistent"})):
            with self.subTest(env=env):
                shutil.rmtree(self.out)
                argv = self.argv(other, pages, config=config, local_dir=local)
                self.assertEqual(self.run_main(*argv, env={**env, "PYTHONHASHSEED": str(seed)}, umask=0), 0, self.stderr)
                self.assertEqual(self.files(), expected)
                self.assertEqual({path.stat().st_mode & 0o777 for path in self.out.iterdir()}, {0o600})
                self.assertEqual(self.out.stat().st_mode & 0o777, 0o700)

    def test_ac26_an_optimized_interpreter_gives_the_same_files(self) -> None:
        """PYTHONOPTIMIZE=2 strips the docstrings and the assertions."""
        self.assertEqual(self.run_pages(full_export()), 0)
        expected = self.files()
        self.assertEqual(self.run_main(*self.argv(full_export()), env={"PYTHONOPTIMIZE": "2"}), 0, self.stderr)
        self.assertEqual(self.files(), expected)

    def test_ac26_a_second_run_replaces_the_files_and_leaves_nothing_else(self) -> None:
        self.assertEqual(self.run_pages(full_export()), 0)
        (self.out / "issues.csv").chmod(0o644)
        self.assertEqual(self.run_pages([page([])]), 0)
        self.assertEqual(sorted(self.files()), sorted((*NAMES, "escaped_defects.csv", "invocations.csv")))
        self.assertEqual([len(content.splitlines()) for content in self.files().values()], [1] * 5)
        self.assertEqual({path.stat().st_mode & 0o777 for path in self.out.iterdir()}, {0o600})

    def test_ac27_the_summary_holds_only_names_and_numbers(self) -> None:
        self.assertEqual(self.run_pages(full_export()), 0)
        self.assertEqual(self.stderr, "")

        for row in self.stdout.splitlines():
            self.assertRegex(row, r"^[a-z_.]+: [0-9]+( rows)?$")

    @unittest.skipUnless(shutil.which("jq"), "jq is not installed")
    def test_ac5_the_documented_filter_does_not_change_the_files(self) -> None:
        """Blanking the ordinary comments, as the documented export does, loses no record."""
        doc = (REPO_ROOT / "docs/process-metrics.md").read_text(encoding="utf-8")
        jq_filter = next(text for text in re.findall(r"--jq '([^']*)'", doc) if "process-metrics v1" in text)
        self.assertEqual(self.run_pages(full_export()), 0)
        expected = self.files()
        filtered = subprocess.run(["jq", "-c", jq_filter], input=json_lines(full_export()), capture_output=True, text=True,
                                  timeout=60, check=True).stdout
        self.assertNotIn("ordinary text", filtered)
        self.assertEqual(self.run_pages(filtered), 0, self.stderr)
        self.assertEqual(self.files(), expected)


if __name__ == "__main__":
    unittest.main()
