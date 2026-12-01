"""End-to-end tests of process-metrics/pm_extract.py on synthetic exports and local files (issue #82)."""

from __future__ import annotations

import contextlib
import copy
import io
import itertools
import json
import os
import random
import stat
import subprocess
import sys
import unittest
from unittest import mock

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
    label,
    page,
    planning,
    reference,
    resolution,
    transition,
)

sys.path.insert(0, str(EXTRACTOR_DIR))

import pm_extract  # noqa: E402
import pm_runs  # noqa: E402
import pm_tables  # noqa: E402
from pm_shared import CsvValueError, render_csv  # noqa: E402

PLAN = comment(planning("dev", "reviewer"), at("09:00"), 1)
DOING = board("Doing", at("10:00"))
HEADERS = {
    "issues": "repo_alias,issue_number,repo_kind,source,planning_status,requested_by,planning_created_at,first_doing_at,"
              "first_doing_source,"
              "estimate_before_doing,scope_change,eff_eligible,first_to_homologation_at,first_to_homologation_source,last_to_homologation_at,"
              "last_to_homologation_source,closed_at,closed_reason,escaped_tracked,cycles,findings,defects,"
              "improvements,test_bugs,recurrences,unresolved_findings,invocations,records_valid,records_rejected,"
              "blocks_duplicate,blocks_conflict,comments_malformed,comments_edited,coverage",
    "role_effort": "repo_alias,issue_number,role,cycle,phase,planned,invocations,invocations_by_main,"
                   "invocations_transcript,checks_run,checks_blocked,estimate_min,estimate_usd_eq,estimate_tokens,active_min,cost_usd_eq,tokens_input,tokens_output,"
                   "tokens_cache_creation,tokens_cache_read,tokens_total,eff_time,eff_cost,eff_tokens,source",
    "findings": "repo_alias,issue_number,cycle,finding_id,role,kind,severity,test_bug,criterion,criterion_type,class,"
                "evidence,root_cause_key,classified_by,recurrence,resolution,reason",
    "escaped_defects": "repo_alias,issue_number,origin_issue_number,opened_at,link",
    "invocations": "repo_alias,issue_number,role,phase,cycle,link,started_at,ended_at,active_min,human_wait_min,"
                   "idle_min,idle_cap_s,tokens_input,tokens_output,tokens_cache_creation,tokens_cache_read,"
                   "tokens_total,cost_usd_eq,price_table_version,model_id,models,tool,toolkit_sha,incomplete",
}
PENDING_COLUMNS = ("cost_usd_eq", "tokens_input", "tokens_output", "tokens_cache_creation", "tokens_cache_read",
                   "tokens_total", "eff_cost", "eff_tokens", "invocations_transcript")


def cycle(number: int, *lines: str) -> list[str]:
    return [header(number), *lines]


class SelectionTests(ExtractorTestCase):
    """AC5 to AC7, AC9 and AC10: which comments and blocks count."""

    def test_ac5_author_is_compared_without_case(self) -> None:
        row = self.issue_row(comment(cycle(1, invocation("dev", 1, "complete")), at("11:00"), login="Octo-User"))
        self.assertEqual((row["source"], row["invocations"], row["blocks_conflict"]), ("comment", "1", "0"))

    def test_ac6_malformed_comments_are_counted_and_quotes_ignored(self) -> None:
        block = body(cycle(1, invocation("dev", 1, "complete")))
        row = self.issue_row(
            comment(block + "\nprose", at("11:00"), 1),
            comment(block + "\n" + block, at("11:01"), 2),
            comment(MARKER + "\nno fence", at("11:02"), 3),
            comment("> " + block, at("11:03"), 4),
            comment("See:\n" + block, at("11:04"), 5),
            comment("````text\n" + block + "\n````", at("11:05"), 6),
        )
        self.assertEqual((row["comments_malformed"], row["source"], row["records_rejected"]), ("3", "none", "0"))

    def test_ac7_other_authors_never_affect_a_cell(self) -> None:
        mine = [PLAN, comment(cycle(1, invocation("dev", 1, "complete")), at("11:00"), 2)]
        others = [
            comment(cycle(2, invocation("qa", 2, "ready")), at("08:00"), 3, login="intruder"),
            comment(planning("qa"), at("08:00"), 4, login=None),
            comment(planning("qa"), at("08:00"), 5, login="app-bot", typename="Bot"),
            comment(planning("qa"), at("08:00"), 6, login=LOGIN, typename="Bot"),
            comment(MARKER + "\nmalformed", at("08:00"), 7, login="intruder", edited=at("08:01")),
            comment([header(1), "x"], at("08:00"), 8, login=LOGIN + "-2"),
        ]
        self.extract(issue(1, mine, [DOING]))
        before = {name: self.rows(name) for name in HEADERS}
        self.extract(issue(1, others + mine, [DOING]))
        self.assertEqual({name: self.rows(name) for name in HEADERS}, before)

    def test_a_comment_blanked_by_the_export_is_ignored(self) -> None:
        row = self.issue_row(comment("", at("09:00"), login="third-party"), comment("", at("09:01")))
        self.assertEqual((row["source"], row["comments_malformed"]), ("none", "0"))

    def test_ac8_the_rest_of_a_block_survives_a_rejected_line(self) -> None:
        row = self.issue_row(comment(cycle(1, "x", invocation("dev", 1, "none"), invocation("qa", 1, "ready")), at("11:00")))
        self.assertEqual((row["records_valid"], row["records_rejected"], row["invocations"]), ("1", "2", "1"))

    def test_ac10_earliest_comment_wins_then_numeric_id_and_conflicts_are_counted(self) -> None:
        config = copy.deepcopy(CONFIG)
        config["trusted_logins"].append("second-user")
        row = self.issue_row(
            comment(cycle(1, invocation("qa", 1, "ready")), at("11:01"), 1),
            # 9 < 10 as numbers, not as text; another trusted login is a conflict.
            comment(cycle(1, invocation("dev", 1, "complete")), at("11:00"), 10, login="second-user"),
            comment(cycle(1, invocation("reviewer", 1, "no_findings")), at("11:00"), 9),
            config=config,
        )
        self.assertEqual((row["blocks_duplicate"], row["blocks_conflict"]), ("2", "1"))
        self.assertEqual([r["role"] for r in self.rows("role_effort")], ["reviewer"])

    def test_ac10_second_planning_block_is_a_duplicate_and_first_estimate_wins(self) -> None:
        first = comment([*planning("dev"), estimate("dev", 99)], at("09:00"), 1)
        row = self.issue_row(first, comment(planning("qa", requested_by="dev"), at("09:30"), 2), events=[DOING])
        self.assertEqual((row["requested_by"], row["blocks_duplicate"], row["records_rejected"]), ("po", "1", "0"))
        self.assertEqual([(r["role"], r["estimate_min"]) for r in self.rows("role_effort")], [("dev", "30")])


class LocalTests(ExtractorTestCase):
    """AC11: the local record files."""

    def test_a_comment_beats_a_local_block_and_the_issue_is_mixed(self) -> None:
        directory = self.local(1, cycle(1, invocation("qa", 1, "ready")), cycle(2, invocation("qa", 2, "ready")),
                               cycle(2, invocation("dev", 2, "complete")))
        row = self.issue_row(comment(cycle(1, invocation("dev", 1, "complete")), at("11:00")), local_dir=directory)
        self.assertEqual((row["source"], row["blocks_duplicate"], row["blocks_conflict"]), ("mixed", "2", "0"))
        self.assertEqual([(r["role"], r["cycle"]) for r in self.rows("role_effort")], [("dev", "1"), ("qa", "2")])

    def test_a_local_only_issue_gets_rows_with_unknown_labels(self) -> None:
        directory = self.local(7, planning("dev"), cycle(1, transition("doing", at("08:00")),
                                                         invocation("dev", 1, "complete", 45)))
        self.extract(local_dir=directory)
        row = self.rows("issues")[0]
        self.assertEqual((row["issue_number"], row["source"], row["scope_change"]), ("7", "local", ""))
        self.assertEqual((row["planning_created_at"], row["estimate_before_doing"]), ("", ""))
        self.assertEqual((row["first_doing_at"], row["eff_eligible"]), (at("08:00"), "true"))
        self.assertEqual(self.rows("role_effort")[0]["eff_time"], "1.5")

    def test_the_summary_counts_the_local_repositories_without_an_export(self) -> None:
        config = copy.deepcopy(CONFIG)
        config["repos"].update({"a/b": {"alias": "p2", "kind": "own"}, "a/c": {"alias": "p3", "kind": "own"}})
        directory = self.local(1, planning("dev"))

        for number, repo in ((1, "a/b"), (2, "a/b"), (1, "a/c")):
            self.local(number, planning("dev"), repo=repo)

        # The export of a/c has no issue, but it exists.
        self.assertEqual(self.run_pages([page([issue(1)])], [page([], repo="a/c")], config=config, local_dir=directory), 0)
        self.assertIn("local_repositories_without_export: 1\n", self.stdout)
        self.assertEqual(len(self.rows("issues")), 4)
        self.extract(issue(1))
        self.assertIn("local_repositories_without_export: 0\n", self.stdout)

    def test_path_uses_the_contract_sanitizing(self) -> None:
        config = {"trusted_logins": [LOGIN], "repos": {"Example.Owner/My_Repo": {"alias": "p1", "kind": "client"}}}
        directory = self.local(1, planning("dev"), repo="example-owner/my-repo")
        self.assertEqual(self.run_pages([page([issue(1)], repo="example.owner/my_repo")], config=config,
                                        local_dir=directory), 0, self.stderr)
        self.assertEqual((self.rows("issues")[0]["source"], self.rows("issues")[0]["repo_kind"]), ("local", "client"))

    def test_bytes_that_are_not_utf8_reject_only_their_line(self) -> None:
        directory = self.local(1, cycle(1, invocation("dev", 1, "complete")))

        with (directory / REPO / "1.jsonl").open("ab") as stream:
            stream.write(b"\xff\xfe\n")

        self.extract(local_dir=directory)
        self.assertEqual(self.rows("issues")[0]["coverage"], "0.5")

    def test_refuses_unconfigured_ambiguous_and_unexpected_entries(self) -> None:
        self.local(1, planning("dev"))
        self.write("local/.DS_Store", "ignored")
        self.assertEqual(self.run_pages([page([])], local_dir=self.tmp / "local"), 0, self.stderr)

        for path in self.out.iterdir():
            path.unlink()

        path = self.local(1, planning("dev"), repo="example-owner/other")
        self.assert_refused(self.run_pages([page([])], local_dir=path), "unconfigured_repository")
        (self.tmp / "local/example-owner/other/1.jsonl").unlink()

        for name in ("notes.txt", "0.jsonl", "01.jsonl"):
            with self.subTest(name=name):
                stray = self.write(f"local/{REPO}/{name}", "")
                self.assert_refused(self.run_pages([page([])], local_dir=path), "unexpected_entry")
                stray.unlink()

        config = copy.deepcopy(CONFIG)
        config["repos"]["example-owner/example.repo"] = {"alias": "p2", "kind": "own"}
        self.assert_refused(self.run_pages([page([])], config=config, local_dir=path), "ambiguous_sanitized_repository")

    def test_never_follows_links(self) -> None:
        target = self.write("outside.jsonl", "\n".join(planning("dev")))

        for place in ("local/owner-link", f"local/{REPO}/1.jsonl", "local/example-owner/repo-link"):
            with self.subTest(place=place):
                link = self.tmp / place
                link.parent.mkdir(parents=True, exist_ok=True)
                link.symlink_to(target if place.endswith("jsonl") else self.tmp)
                self.assert_refused(self.run_pages([page([])], local_dir=self.tmp / "local"), "unexpected_entry")
                link.unlink()

        (self.tmp / f"local/{REPO}").mkdir(parents=True, exist_ok=True)
        os.mkfifo(self.tmp / f"local/{REPO}/2.jsonl")
        self.assert_refused(self.run_pages([page([])], local_dir=self.tmp / "local"), "unexpected_entry")


class PlanningTests(ExtractorTestCase):
    """AC12 to AC16: the time of the planning block and the planned status."""

    def planning_cells(self, *events: dict, plan: dict = PLAN, **kwargs: object) -> tuple[str, ...]:
        row = self.issue_row(*([plan] if plan else []), events=list(events), **kwargs)

        return row["first_doing_at"], row["estimate_before_doing"], row["eff_eligible"]

    def test_ac12_equal_is_before_and_later_is_late(self) -> None:
        for moment, expected in (("09:00", "true"), ("09:01", "true"), ("08:59", "false")):
            with self.subTest(doing=moment):
                self.assertEqual(self.planning_cells(board("Doing", at(moment))), (at(moment), expected, expected))

    def test_ac12_board_beats_the_transition_which_is_only_the_fallback(self) -> None:
        block = comment(cycle(1, transition("doing", at("08:00")), transition("doing", at("07:00"))), at("11:00"), 2)
        self.assertEqual(self.issue_row(PLAN, block, events=[DOING])["first_doing_at"], at("10:00"))
        self.assertEqual(self.issue_row(PLAN, block, events=[board("Review", at("06:00"))])["first_doing_at"], at("07:00"))
        row = self.issue_row(PLAN, block)
        self.assertEqual((row["first_doing_at"], row["estimate_before_doing"]), (at("07:00"), "false"))

    def test_board_events_come_from_the_configured_project(self) -> None:
        other = board("Doing", at("08:00"), project="PVT_other")
        self.assertEqual(self.planning_cells(other, DOING)[0], at("10:00"))
        self.assertEqual(self.planning_cells(other)[0], "")
        self.assertEqual(self.planning_cells(board("Doing", at("08:00"), project=None), DOING)[0], at("10:00"))

    def test_without_a_configured_project_board_events_need_a_single_one(self) -> None:
        config = copy.deepcopy(CONFIG)
        del config["repos"][REPO]["project"]
        other = board("Review", at("08:00"), project="PVT_other")
        self.assertEqual(self.planning_cells(DOING, board("Review", at("11:00")), config=config)[0], at("10:00"))
        self.assertEqual(self.planning_cells(DOING, other, config=config)[0], "")
        self.assertEqual(self.planning_cells(board("Doing", at("08:00"), project=None), config=config)[0], "")

    def test_ac13_undetermined_cases_are_empty_and_not_eligible(self) -> None:
        edited = comment(planning("dev"), at("09:00"), edited=at("09:05"))
        self.assertEqual(self.planning_cells(DOING, plan=edited), (at("10:00"), "", "false"))
        self.assertEqual(self.planning_cells(), ("", "", "false"))
        self.assertEqual(self.planning_cells(DOING, plan=None), (at("10:00"), "", "false"))

    def test_ac13_local_planning_is_eligible_unless_the_scope_changed(self) -> None:
        directory = self.local(1, planning("dev"))
        self.assertEqual(self.planning_cells(board("Doing", at("01:00")), plan=None, local_dir=directory)[1:], ("", "true"))
        self.assertEqual(self.planning_cells(label(at("12:00")), plan=None, local_dir=directory)[1:], ("", "false"))

    def test_ac14_a_return_to_doing_does_not_move_the_first(self) -> None:
        self.assertEqual(self.planning_cells(board("Doing", at("15:00")), board("Testing", at("12:00")), DOING)[0], at("10:00"))

    def test_each_time_says_whether_the_board_or_a_transition_gave_it(self) -> None:
        block = comment(cycle(1, transition("doing", at("08:00")), transition("to_homologation", at("13:00"))), at("13:01"), 2)
        names = ("first_doing_source", "last_to_homologation_source")
        row = self.issue_row(block, events=[DOING])
        self.assertEqual([row[name] for name in names], ["board", "transition"])
        row = self.issue_row(block, events=[board("To Homologation", at("14:00"))])
        self.assertEqual([row[name] for name in names], ["transition", "board"])
        row = self.issue_row()
        self.assertEqual([row[name] for name in names], ["", ""])

    def test_closed_reason_is_known_only_for_a_closed_issue(self) -> None:
        for closed, reason, expected in (
            (at("18:00"), "COMPLETED", "completed"),
            (at("18:00"), "NOT_PLANNED", "not_planned"),
            (at("18:00"), "DUPLICATE", "duplicate"),
            (at("18:00"), None, ""),
            (None, None, ""),
            (None, "REOPENED", ""),
        ):
            with self.subTest(closed=closed, reason=reason):
                self.extract(issue(1, closed=closed, reason=reason))
                self.assertEqual(self.rows("issues")[0]["closed_reason"], expected)

    def test_last_to_homologation_is_the_latest(self) -> None:
        block = comment(cycle(1, transition("to_homologation", at("13:00"))), at("13:01"), 2)
        events = [board("To Homologation", at(moment)) for moment in ("14:00", "16:00", "15:00")]
        self.assertEqual(self.issue_row(block, events=events)["last_to_homologation_at"], at("16:00"))
        self.assertEqual(self.issue_row(block)["last_to_homologation_at"], at("13:00"))

    def test_first_to_homologation_is_the_earliest(self) -> None:
        """AC1 and AC2 of issue #104."""
        block = comment(cycle(2, transition("to_homologation", at("07:00"))), at("13:01"), 3)
        first = comment(cycle(1, transition("to_homologation", at("13:30")), transition("to_homologation", at("13:00"))), at("13:02"), 2)
        events = [board("To Homologation", at("15:00")), board("To Homologation", at("10:00")),
                  board("To Homologation", at("06:00"), project="PVT_other"), board("Homologation", at("05:00"))]
        names = ("first_to_homologation_at", "first_to_homologation_source", "last_to_homologation_at", "last_to_homologation_source")

        for comments, moves, expected in (
            ((first, block), events, (at("10:00"), "board", at("15:00"), "board")),
            # The lowest cycle comes first, then the time; the last one takes the highest cycle.
            ((first, block), events[2:], (at("13:00"), "transition", at("07:00"), "transition")),
            ((), events[2:], ("", "", "", "")),
        ):
            with self.subTest(expected=expected):
                row = self.issue_row(*comments, events=moves)
                self.assertEqual(tuple(row[name] for name in names), expected)

        local = self.local(5, cycle(1, transition("to_homologation", at("12:00"))))
        self.extract(local_dir=local)
        self.assertEqual([self.rows("issues")[0][name] for name in names], [at("12:00"), "transition"] * 2)

    def test_ac15_scope_change_is_the_last_trusted_label_event(self) -> None:
        cases = {
            "labelled": ([label(at("12:00"))], "true"),
            "removed": ([label(at("12:00")), label(at("13:00"), added=False)], "false"),
            "added again": ([label(at("14:00")), label(at("12:00")), label(at("13:00"), added=False)], "true"),
            "untrusted": ([label(at("12:00"), login="intruder")], "false"),
            "deleted account": ([label(at("12:00"), login=None)], "false"),
            "untrusted removal": ([label(at("12:00")), label(at("13:00"), added=False, login="intruder")], "true"),
            "untrusted after removal": ([label(at("12:00")), label(at("13:00"), added=False),
                                         label(at("14:00"), login="intruder")], "false"),
            "added and removed in the same second": ([label(at("12:00")), label(at("12:00"), added=False)], "true"),
            "another label": ([label(at("12:00"), name="bug")], "false"),
        }

        for name, (events, expected) in cases.items():
            for ordered in (events, events[::-1]):
                with self.subTest(case=name):
                    row = self.issue_row(PLAN, events=[DOING, *ordered])
                    self.assertEqual(row["scope_change"], expected)
                    self.assertEqual(row["eff_eligible"], "false" if expected == "true" else "true")

    def planned(self) -> dict[tuple[str, str], str]:
        return {(row["role"], row["cycle"]): row["planned"] for row in self.rows("role_effort")}

    def test_ac16_planned_values(self) -> None:
        block = cycle(1, invocation("dev", 1, "complete", 20), invocation("db-reviewer", 1, "no_findings"),
                      invocation("main", 1, "none"), invocation("analyst", 1, "none"))
        self.extract(issue(1, [PLAN, comment(block, at("11:00"), 2)], [DOING]))
        self.assertEqual(self.planned(), {("dev", "1"): "planned", ("db-reviewer", "1"): "unplanned", ("main", "1"): "",
                                          ("analyst", "1"): "", ("reviewer", ""): "planned_not_run"})
        self.extract(issue(1, [comment(block, at("11:00"), 2)], [DOING]))
        self.assertEqual(set(self.planned().values()), {""})

    def test_ac16_dev_and_devops_are_one_unit_unless_both_estimated(self) -> None:
        block = comment(cycle(1, invocation("devops", 1, "complete")), at("11:00"), 2)
        self.extract(issue(1, [comment(planning("dev"), at("09:00")), block]))
        self.assertEqual(self.planned(), {("dev", ""): "planned", ("devops", "1"): "planned"})
        self.extract(issue(1, [comment(planning("dev", "devops"), at("09:00")), block]))
        self.assertEqual(self.planned(), {("dev", ""): "planned_not_run", ("devops", "1"): "planned"})


class RoleEffortTests(ExtractorTestCase):
    """AC17 to AC20."""

    def role_rows(self, *blocks: list[str], plan: list[str] = (), events: tuple = (DOING,)) -> dict[tuple[str, str], dict]:
        comments = [comment(lines, at(f"11:0{order}"), order + 2) for order, lines in enumerate(blocks)]
        self.extract(issue(1, ([comment(list(plan), at("09:00"), 1)] if plan else []) + comments, list(events)))

        return {(row["role"], row["cycle"]): row for row in self.rows("role_effort")}

    def test_ac17_one_row_per_role_and_cycle(self) -> None:
        rows = self.role_rows(
            cycle(1, invocation("dev", 1, "complete"), invocation("dev", 1, "partial"), invocation("qa", 1, "not_ready")),
            cycle(2, invocation("dev", 2, "complete", 5)),
        )
        self.assertEqual(sorted(rows), [("dev", "1"), ("dev", "2"), ("qa", "1")])
        self.assertEqual((rows["dev", "1"]["invocations"], rows["dev", "1"]["invocations_by_main"]), ("2", "0"))
        self.assertEqual((rows["dev", "2"]["invocations"], rows["dev", "2"]["invocations_by_main"]), ("1", "1"))
        self.assertEqual({row["phase"] for row in rows.values()}, {"execution"})

    def test_ac18_each_estimate_is_on_one_row_and_sums_to_the_plan(self) -> None:
        rows = self.role_rows(
            cycle(1, invocation("devops", 1, "complete"), invocation("qa", 1, "not_ready")),
            cycle(2, invocation("qa", 2, "ready")),
            plan=planning("dev", "qa", "reviewer"),
        )
        placed = {key: row["estimate_min"] for key, row in rows.items() if row["estimate_min"]}
        self.assertEqual(placed, {("dev", ""): "30", ("qa", "1"): "30", ("reviewer", ""): "30"})
        self.assertEqual(sum(int(row["estimate_tokens"] or 0) for row in rows.values()), 150000)
        self.assertEqual((rows["dev", ""]["estimate_usd_eq"], rows["dev", ""]["invocations"]), ("1.5", "0"))

    def test_ac18_the_numerator_of_a_devops_estimate_is_the_units_work(self) -> None:
        rows = self.role_rows(cycle(1, invocation("dev", 1, "complete", 45)), plan=planning("devops"))
        self.assertEqual((rows["devops", ""]["eff_time"], rows["devops", ""]["active_min"]), ("1.5", ""))
        self.assertEqual((rows["dev", "1"]["eff_time"], rows["dev", "1"]["active_min"]), ("", "45"))

    def test_ac19_efficiency_sums_every_cycle_and_needs_every_actual(self) -> None:
        both = (cycle(1, invocation("dev", 1, "complete", 30)), cycle(2, invocation("dev", 2, "complete", 7.5)))
        rows = self.role_rows(*both, plan=planning("dev"))
        self.assertEqual((rows["dev", "1"]["eff_time"], rows["dev", "2"]["eff_time"]), ("1.25", ""))
        partial = (both[0], cycle(2, invocation("dev", 2, "complete")))
        self.assertEqual(self.role_rows(*partial, plan=planning("dev"))["dev", "1"]["eff_time"], "")
        self.assertEqual(self.role_rows(*both)["dev", "1"]["eff_time"], "")
        late = self.role_rows(*both, plan=planning("dev"), events=(board("Doing", at("08:00")),))
        self.assertEqual((late["dev", "1"]["eff_time"], late["dev", "1"]["estimate_min"]), ("", "30"))

    def test_ac19_zero_is_an_actual_and_a_missing_one_is_not(self) -> None:
        self.assertEqual(pm_tables.efficiency(10, [0]), 0)
        self.assertEqual(pm_tables.efficiency(10, [0, 5]), 0.5)
        self.assertIsNone(pm_tables.efficiency(10, [None, 5]))
        self.assertIsNone(pm_tables.efficiency(10, []))
        self.assertIsNone(pm_tables.efficiency(5e-324, [10080]))

    def test_ac20_declared_only_when_the_main_agent_did_all_of_the_row(self) -> None:
        rows = self.role_rows(
            cycle(1, invocation("dev", 1, "complete", 10), invocation("dev", 1, "complete", 2.5), invocation("qa", 1, "ready")),
            cycle(2, invocation("dev", 2, "complete", 10), invocation("dev", 2, "complete")),
        )
        self.assertEqual((rows["dev", "1"]["source"], rows["dev", "1"]["active_min"]), ("declared", "12.5"))
        self.assertEqual((rows["dev", "2"]["source"], rows["dev", "2"]["active_min"]), ("none", ""))
        self.assertEqual((rows["qa", "1"]["source"], rows["qa", "1"]["active_min"]), ("none", ""))

        for row, column in itertools.product(rows.values(), PENDING_COLUMNS):
            self.assertEqual(row[column], "")

    def test_the_checks_of_a_row_are_the_sums_of_its_valid_records(self) -> None:
        """AC3 of issue #104."""
        rows = self.role_rows(
            cycle(1, invocation("qa", 1, "not_ready", run=6, blocked=1), invocation("qa", 1, "ready", run=4, blocked=0),
                  invocation("dev", 1, "complete", 10, run=3, blocked=2), invocation("dev", 1, "complete", run=5),
                  invocation("reviewer", 1, "findings", run=0)),
            cycle(2, invocation("qa", 2, "ready", run=7), invocation("qa", 1, "ready", run=9)),
            plan=planning("qa", "privacy-reviewer"),
        )
        self.assertEqual({key: (row["checks_run"], row["checks_blocked"]) for key, row in rows.items()}, {
            ("qa", "1"): ("10", "1"), ("dev", "1"): ("8", "2"), ("reviewer", "1"): ("0", "0"), ("qa", "2"): ("7", "0"),
            ("privacy-reviewer", ""): ("", "")})


class SkippedIssueTests(ExtractorTestCase):
    """`skip_issues`: an issue too large for the export never stops the run and emits no row."""

    def config(self, *numbers: int) -> dict:
        config = copy.deepcopy(CONFIG)
        config["repos"][REPO]["skip_issues"] = list(numbers)

        return config

    def test_skipped_issues_are_not_read_emit_no_row_and_are_counted(self) -> None:
        truncated = issue(3, [comment(planning("dev"), at("09:00"))])
        truncated["comments"]["pageInfo"]["hasNextPage"] = True
        directory = self.local(3, cycle(1, finding("F1", 1)))
        self.local(5, cycle(1, finding("F1", 1)))
        self.extract(issue(1), truncated, {"number": 4}, config=self.config(3, 4, 5, 99), local_dir=directory)
        self.assertEqual([row["issue_number"] for row in self.rows("issues")], ["1"])
        self.assertEqual((self.rows("role_effort"), self.rows("findings")), ([], []))
        # Issue 99 is in no input; the local file of 3 is the same issue.
        self.assertIn("issues_skipped: 3\n", self.stdout)

    def test_other_truncated_issues_still_stop_the_run(self) -> None:
        truncated = issue(3)
        truncated["comments"]["pageInfo"]["hasNextPage"] = True
        self.assert_refused(self.run_pages([page([truncated])], config=self.config(4)), "nested_page_incomplete")

    def test_a_skipped_issue_repeated_in_the_export_is_still_refused(self) -> None:
        self.assert_refused(self.run_pages([page([issue(3), issue(3)])], config=self.config(3)), "repeated_issue")

    def test_the_summary_counts_board_events_of_an_unknown_project(self) -> None:
        self.extract(issue(1, [], [DOING, board("Review", at("11:00"), project=None)]),
                     issue(2, [], [board("Doing", at("11:00"), project=None)]))
        self.assertIn("board_events_unknown_project: 2\n", self.stdout)
        self.assertIn("issues_skipped: 0\n", self.stdout)


class FindingTests(ExtractorTestCase):
    """AC21 and the quality columns."""

    BLOCKS = (
        cycle(1, finding("F1", 1), finding("F2", 1, kind="improvement"), bug("F3", 1, "RC1"), bug("F10", 1, "RC1"),
              resolution("F1", "open"), resolution("F1", "applied"), resolution("F3", "applied"), resolution("F10", "applied"),
              resolution("F9", "applied")),
        cycle(2, bug("F4", 2, "RC1"), finding("F2", 2, role="qa"), resolution("F2", "applied"),
              resolution("F1", "rejected", reason="wrong")),
    )

    def setUp(self) -> None:
        super().setUp()
        # Posted in the opposite order: cycles come from the headers.
        self.extract(issue(1, [comment(list(lines), at(f"11:0{2 - order}"), order + 1)
                               for order, lines in enumerate(self.BLOCKS)]))
        self.found = {row["finding_id"]: row for row in self.rows("findings")}

    def test_rows_are_sorted_and_the_lowest_cycle_wins(self) -> None:
        self.assertEqual([row["finding_id"] for row in self.rows("findings")], ["F1", "F2", "F3", "F10", "F4"])
        self.assertEqual((self.found["F2"]["role"], self.found["F2"]["cycle"]), ("reviewer", "1"))

    def test_resolutions(self) -> None:
        self.assertEqual((self.found["F1"]["resolution"], self.found["F1"]["reason"]), ("rejected", "wrong"))
        # Its only resolution was next to a repeated finding line; unresolved is empty, not `open`.
        self.assertEqual((self.found["F2"]["resolution"], self.found["F4"]["resolution"]), ("", ""))

    def test_recurrence_is_for_test_bugs_only(self) -> None:
        self.assertEqual({key: row["recurrence"] for key, row in self.found.items()},
                         {"F1": "", "F2": "", "F3": "false", "F10": "false", "F4": "true"})
        self.assertEqual((self.found["F4"]["class"], self.found["F4"]["root_cause_key"]), ("main", "RC1"))
        self.assertEqual(self.found["F1"]["criterion"], "")

    def test_issue_counts(self) -> None:
        row = self.rows("issues")[0]
        names = ("cycles", "findings", "defects", "improvements", "test_bugs", "recurrences", "unresolved_findings")
        self.assertEqual([row[name] for name in names], ["2", "5", "4", "1", "1", "1", "2"])
        # The orphan F9, the repeated F2 and its resolution.
        self.assertEqual((row["records_valid"], row["records_rejected"]), ("10", "3"))
        self.assertEqual(row["coverage"], "0.769231")


class CoverageTests(ExtractorTestCase):
    def test_ac22_coverage_and_unknown_quality_without_records(self) -> None:
        row = self.issue_row()
        self.assertEqual((row["source"], row["planning_status"], row["coverage"]), ("none", "no_planning", ""))
        self.assertEqual((row["cycles"], row["findings"], row["invocations"], row["records_valid"]), ("", "", "", "0"))
        self.assertEqual(self.issue_row(PLAN)["coverage"], "1")
        self.assertEqual(self.issue_row(comment(cycle(1, "x"), at("11:00")))["coverage"], "0")
        self.assertEqual(self.issue_row(comment(cycle(3), at("11:00")))["cycles"], "3")

    def test_edited_comments_are_counted_and_read(self) -> None:
        row = self.issue_row(comment(cycle(1, invocation("dev", 1, "complete")), at("11:00"), edited=at("12:00")))
        self.assertEqual((row["comments_edited"], row["invocations"]), ("1", "1"))


class PrivacyTests(ExtractorTestCase):
    """AC23 and AC24."""

    SENTINEL = "zz-sentinel-zz"

    def outputs(self) -> str:
        files = [path.read_text(encoding="utf-8") for path in self.out.glob("*")] if self.out.exists() else []

        return self.stdout + self.stderr + "".join(files)

    def test_ac23_sentinels_never_leave_the_inputs(self) -> None:
        sentinel = self.SENTINEL
        lines = cycle(1, sentinel, f'{{"rec":"{sentinel}"}}', f'{{"{sentinel}":1}}',
                      invocation("dev", 1, "complete").replace("complete", sentinel), finding(sentinel, 1),
                      resolution("F1", sentinel), transition(sentinel, at("10:00")))
        noisy = issue(1, [
            comment(lines, at("11:00"), 1),
            comment(sentinel, at("11:00"), 2),
            comment(f"{MARKER}\n{sentinel}", at("11:00"), 3),
            comment(lines, at("11:00"), 4, login=sentinel),
        ], [board(sentinel, at("10:00")), label(at("10:00"), name=sentinel), label(at("10:00"), login=sentinel),
            label(at("10:00"), name="escaped-defect"), label(at("10:00"), name=f"escaped-defect {sentinel}"),
            {"__typename": sentinel}],
            references=[reference(2, login=sentinel), {**reference(2), sentinel: sentinel}, {"__typename": sentinel},
                        {**reference(None), "source": {"__typename": sentinel, "title": sentinel}}])
        noisy["title"] = noisy["body"] = sentinel
        self.extract(noisy)
        self.assertNotIn(sentinel, self.outputs())
        self.assertEqual(self.rows("issues")[0]["records_rejected"], "7")

    def test_ac23_errors_hold_only_a_place_and_a_category(self) -> None:
        sentinel = self.SENTINEL
        bad_time = issue(1)
        bad_time["closedAt"] = sentinel
        config = copy.deepcopy(CONFIG)
        config["repos"][REPO]["alias"] = sentinel.upper()
        unknown = {**CONFIG, sentinel: 1}
        second = {"a/b": {"alias": "p2", "kind": "own"}}
        bad_date = {**CONFIG, "repos": {**CONFIG["repos"], "a/b": {**second["a/b"], "escaped_tracking_since": sentinel}}}
        unknown_in_repo = {**CONFIG, "repos": {**CONFIG["repos"], "a/b": {**second["a/b"], sentinel: 1}}}
        bad_reference = issue(1, references=[reference(2)])
        bad_reference["references"]["nodes"][0]["source"]["number"] = sentinel
        cases = (
            ([page([issue(2), bad_time])], CONFIG, "error: export 1: issue 2: invalid_field\n"),
            ([page([], repo=f"{sentinel}/x")], CONFIG, "error: export 1: unmapped_repository\n"),
            ([{"errors": [{"message": sentinel}]}], CONFIG, "error: export 1: graphql_errors\n"),
            (f'{{"{sentinel}"', CONFIG, "error: export 1: invalid_json\n"),
            ([page([])], config, "error: config: repository 1: invalid_alias\n"),
            ([page([])], bad_date, "error: config: repository 2: invalid_field\n"),
            ([page([])], unknown_in_repo, "error: config: repository 2: unknown_field\n"),
            ([page([issue(2), bad_reference])], CONFIG, "error: export 1: issue 2: invalid_field\n"),
            ([page([])], unknown, "error: config: unknown_field\n"),
            ([page([])], f"{{{sentinel}", "error: config: invalid_json\n"),
        )

        for export, owner_config, expected in cases:
            with self.subTest(expected=expected):
                self.assertEqual(self.run_pages(export, config=owner_config), 2)
                self.assertEqual((self.stdout, self.stderr), ("", expected))

    def test_ac23_an_unexpected_error_shows_its_type_only(self) -> None:
        with mock.patch.object(pm_extract, "build_tables", side_effect=KeyError(self.SENTINEL)):
            self.assertEqual(self.run_pages([page([])]), 3)

        self.assertEqual((self.stdout, self.stderr), ("", "error: internal: KeyError\n"))
        self.assertFalse(self.out.exists())

    def test_ac24_no_names_logins_or_urls_in_the_files(self) -> None:
        directory = self.local(2, planning("qa"))
        self.extract(issue(1, [PLAN, comment(cycle(1, finding("F1", 1)), at("11:00"), 2)], [DOING]), local_dir=directory)

        for word in ("example", "octo", "http", str(self.tmp)):
            self.assertNotIn(word, self.outputs())

    def test_ac24_an_alias_equal_to_a_configured_name_is_refused(self) -> None:
        for alias in ("example-owner", "example-repo", "other-name", "octo-user", "second-user"):
            with self.subTest(alias=alias):
                config = {"trusted_logins": [LOGIN.upper(), "Second_User"], "repos": {REPO: {"alias": alias, "kind": "own"},
                                                               "x/Other.Name": {"alias": "p2", "kind": "own"}}}
                self.assert_refused(self.run_pages([page([])], config=config), "alias_reveals_a_name")

    def test_ac24_every_text_column_is_closed_and_never_starts_a_formula(self) -> None:
        for columns in (pm_tables.ISSUE_COLUMNS, pm_tables.ROLE_COLUMNS, pm_tables.FINDING_COLUMNS, pm_tables.ESCAPED_COLUMNS,
                        pm_runs.COLUMNS):
            for column in columns:
                for first in "=+-@\t\r":
                    self.assertFalse(any(value.startswith(first) for value in column.vocab), column.name)
                    self.assertFalse(column.pattern and column.pattern.fullmatch(first + "a1"), column.name)

                if column.kind in ("id", "vocab"):
                    with self.assertRaises(CsvValueError):
                        render_csv([column], [{column.name: "=x"}])


class RefusalTests(ExtractorTestCase):
    """AC25: nothing is written and the exit status is not zero."""

    def test_config_problems(self) -> None:
        entry = {"alias": "p1", "kind": "own"}
        cases = {
            "missing_field": [{}, {"trusted_logins": [LOGIN]}, {"repos": {REPO: entry}},
                              {**CONFIG, "repos": {REPO: {"kind": "own"}}}, {**CONFIG, "repos": {REPO: {"alias": "p1"}}}, []],
            "invalid_field": [{**CONFIG, "trusted_logins": LOGIN}, {**CONFIG, "repos": []},
                              {**CONFIG, "repos": {REPO: {**entry, "kind": "other"}}},
                              *({**CONFIG, "repos": {REPO: {**entry, "escaped_tracking_since": value}}}
                                for value in ("", "2026-13-01", "2027-02-29", "2026-1-5", "20260105", "2026-01-05T00:00:00Z",
                                              "2026-01-05\n", "\u0662\u0660\u0662\u0666-01-05", "0000-01-01", 20260105, True, None,
                                              ["2026-01-05"])),
                              {**CONFIG, "repos": {REPO: {**entry, "project": 1}}},
                              {**CONFIG, "repos": {REPO: {**entry, "project": "PVT_"}}},
                              {**CONFIG, "repos": {REPO: {**entry, "project": "PVT_a b"}}},
                              *({**CONFIG, "repos": {REPO: {**entry, "skip_issues": value}}}
                                for value in (5, [0], [-1], ["3"], [True], [1.5], None))],
            "empty_trust_list": [{**CONFIG, "trusted_logins": []}],
            "invalid_trusted_login": [{**CONFIG, "trusted_logins": [""]}, {**CONFIG, "trusted_logins": ["app[bot]"]},
                                      {**CONFIG, "trusted_logins": [None]}],
            "no_repository": [{**CONFIG, "repos": {}}],
            "invalid_repository": [{**CONFIG, "repos": {"example-repo": entry}}, {**CONFIG, "repos": {"a/b/c": entry}}],
            "duplicate_repository": [{**CONFIG, "repos": {REPO: entry, REPO.upper(): {**entry, "alias": "p2"}}}],
            "duplicate_alias": [{**CONFIG, "repos": {REPO: entry, "a/b": entry}}],
            "invalid_alias": [{**CONFIG, "repos": {REPO: {**entry, "alias": alias}}}
                              for alias in ("", "P1", "-p", "=p", "a" * 33, "p\n", "a/b")],
            "unknown_field": [{**CONFIG, "repos": {REPO: {**entry, "projct": 1}}}],
            "repeated_skip_issue": [{**CONFIG, "repos": {REPO: {**entry, "skip_issues": [3, 4, 3]}}}],
            "invalid_json": ['{"repos":{},"repos":{}}', "", "[" * 100_000],
        }

        for category, configs in cases.items():
            for config in configs:
                with self.subTest(category=category, config=str(config)[:80]):
                    self.assert_refused(self.run_pages([page([])], config=config), category)

    def test_export_problems(self) -> None:
        def broken(key: str, value: object, where: str = "comment") -> list[dict]:
            full = issue(1, [copy.deepcopy(PLAN)], [copy.deepcopy(DOING), label(at("12:00"))],
                         references=[reference(2)])
            target = {"comment": full["comments"]["nodes"][0], "issue": full, "board": full["timelineItems"]["nodes"][0],
                      "label": full["timelineItems"]["nodes"][1], "reference": full["references"]["nodes"][0]}[where]

            if value is KeyError:
                del target[key]
            else:
                target[key] = value

            return [page([full])]

        more = issue(1)
        more["comments"]["pageInfo"]["hasNextPage"] = True
        more_events = issue(1)
        more_events["timelineItems"]["pageInfo"]["hasNextPage"] = True
        null_reference = issue(1, references=[None])
        more_references = issue(1)
        more_references["references"]["pageInfo"]["hasNextPage"] = True
        cases = {
            "invalid_json": ["{", "[NaN]", "{}\n{", "{\n}"],
            "empty_export": ["", "\n \n"],
            "graphql_errors": [[{**page([]), "errors": []}], [page([], more=True), {"errors": [{}], "data": None}]],
            "unmapped_repository": [[page([], repo="a/b")]],
            "incomplete_pages": [[page([], more=True)], [page([]), page([])]],
            "nested_page_incomplete": [[page([more])], [page([more_events])], [page([more_references])]],
            "repeated_issue": [[page([issue(1)], more=True), page([issue(1)])]],
            "missing_field": ["null", "[]", [[page([])]], [{}], [{"data": {}}], *(broken(key, KeyError) for key in PLAN),
                              *(broken(key, KeyError, "issue") for key in issue(1)), broken("status", KeyError, "board"),
                              broken("project", KeyError, "board"), broken("actor", KeyError, "label"), broken("author", {"login": LOGIN}),
                              broken("actor", {"login": LOGIN}, "label"), broken("project", {"number": 1}, "board"),
                              *(broken(key, KeyError, "reference") for key in reference(2)), broken("source", {}, "reference"),
                              broken("source", {"__typename": "Issue"}, "reference"), broken("actor", {"login": LOGIN}, "reference"),
                              broken("references", {"nodes": []}, "issue"), [page([null_reference])],
                              [page([None])]],
            "invalid_field": [[{"data": None}], broken("createdAt", "2026-01-05"), broken("databaseId", "7"),
                              broken("databaseId", True), broken("body", None), broken("lastEditedAt", "x"),
                              broken("author", "x"), broken("number", 0, "issue"), broken("closedAt", 5, "issue"),
                              broken("createdAt", None, "board"), broken("project", 1, "board"),
                              broken("label", None, "label"), broken("stateReason", "SENTINEL", "issue"),
                              broken("stateReason", "completed", "issue"), broken("project", {"id": 1}, "board"),
                              broken("createdAt", None, "issue"), broken("createdAt", "x", "reference"),
                              broken("references", None, "issue"),
                              broken("isCrossRepository", "false", "reference"), broken("source", None, "reference"),
                              *(broken("source", {"__typename": "Issue", "number": value}, "reference")
                                for value in (0, -2, "2", True, None))],
        }

        for category, exports in cases.items():
            for export in exports:
                with self.subTest(category=category, export=str(export)[-120:]):
                    self.assert_refused(self.run_pages(export), category)

    def test_issue_repeated_across_exports_and_several_repositories(self) -> None:
        self.assert_refused(self.run_pages([page([issue(1)])], [page([issue(1)])]), "export 2: issue 1: repeated_issue")
        config = copy.deepcopy(CONFIG)
        config["repos"]["a/b"] = {"alias": "p2", "kind": "own"}
        mixed = [page([issue(1)], more=True), page([issue(1)], repo="a/b")]
        self.assert_refused(self.run_pages(mixed, config=config), "several_repositories")

    def test_paths_that_are_missing_links_or_not_regular(self) -> None:
        export, config = self.write("e.json", page([])), self.write("c.json", CONFIG)
        local = self.tmp / "local"
        local.mkdir()
        links = {}

        for name, target in (("export", export), ("config", config), ("local-dir", local), ("out", local)):
            links[name] = self.tmp / f"link-{name}"
            links[name].symlink_to(target)

        valid = {"export": export, "config": config, "local-dir": local, "out": self.out}
        os.mkfifo(self.tmp / "fifo")
        wrong = [(name, link) for name, link in links.items()]
        wrong += [(name, self.tmp / "absent") for name in ("export", "config", "local-dir")]
        wrong += [(name, self.tmp) for name in ("export", "config")]
        wrong += [("export", self.tmp / "fifo"), ("out", export), ("out", self.tmp / "no" / "parent"), ("local-dir", export)]

        for name, path in wrong:
            with self.subTest(name=name, path=path.name):
                argv = [part for key, value in {**valid, name: path}.items() for part in (f"--{key}", value)]
                self.assert_refused(self.run_main(*argv), "error: ")
                self.assertNotIn(str(self.tmp), self.stderr)

    def test_paths_inside_a_git_repository_also_through_a_linked_parent(self) -> None:
        repository = self.tmp / "repository"
        (repository / ".git").mkdir(parents=True)
        (repository / "sub").mkdir()
        (self.tmp / "linked").symlink_to(repository)
        valid = {"export": self.write("e.json", page([])), "config": self.write("c.json", CONFIG), "out": self.out}
        self.write("repository/sub/e.json", page([]))
        self.write("repository/sub/c.json", CONFIG)

        for root, (name, rel) in itertools.product(
            ("repository", "linked"),
            (("export", "sub/e.json"), ("config", "sub/c.json"), ("out", "sub"), ("out", "sub/new"), ("out", "new"), ("local-dir", "sub")),
        ):
            with self.subTest(root=root, name=name, rel=rel):
                argv = [part for key, value in {**valid, name: self.tmp / root / rel}.items() for part in (f"--{key}", value)]
                self.assert_refused(self.run_main(*argv), "inside_git_repository")

        # A worktree or submodule has a .git file.
        (self.tmp / ".git").write_text("gitdir: elsewhere\n")
        self.assert_refused(self.run_pages([page([])]), "inside_git_repository")

    def test_a_new_output_directory_may_have_a_linked_parent(self) -> None:
        (self.tmp / "disk").mkdir()
        (self.tmp / "linked").symlink_to(self.tmp / "disk")
        self.out = self.tmp / "linked" / "new"
        self.extract(issue(1))
        self.assertEqual(len(list((self.tmp / "disk" / "new").iterdir())), 5)
        (self.tmp / "broken").symlink_to(self.tmp / "absent")
        self.out = self.tmp / "broken" / "new"
        self.assert_refused(self.run_pages([page([])]), "missing_or_not_a_directory")
        self.out = self.tmp / "dangling"
        self.out.symlink_to(self.tmp / "absent-out")
        self.assert_refused(self.run_pages([page([])]), "missing_or_not_a_directory")
        self.assertFalse((self.tmp / "absent-out").exists())

    def test_an_existing_output_that_is_not_regular_is_refused(self) -> None:
        self.out.mkdir()
        (self.out / "findings.csv").symlink_to(self.tmp / "elsewhere")
        self.assertEqual(self.run_pages([page([])]), 2)
        self.assertEqual([path.name for path in self.out.iterdir()], ["findings.csv"])
        self.assertIn("existing_output_not_a_regular_file", self.stderr)

    def test_nothing_is_replaced_when_a_later_file_cannot_be_rendered(self) -> None:
        self.extract(issue(1))
        before = {path.name: path.read_bytes() for path in self.out.iterdir()}
        tables = {name: (columns, [{"unknown": 1}] if name == pm_tables.FINDINGS_FILE else [])
                  for name, (columns, _) in pm_tables.build_tables([]).items()}

        with mock.patch.object(pm_extract, "build_tables", return_value=tables):
            self.assertEqual(self.run_pages([page([])]), 2)

        self.assertEqual({path.name: path.read_bytes() for path in self.out.iterdir()}, before)
        self.assertEqual(self.stderr, "error: findings.csv: invalid_value\n")

    def test_a_write_failure_shows_no_path(self) -> None:
        with mock.patch.object(pm_extract, "write_atomic", side_effect=OSError(13, "denied", str(self.out))):
            self.assertEqual(self.run_pages([page([])]), 2)

        self.assertEqual(self.stderr, "error: out: not_writable\n")


class DeterminismTests(ExtractorTestCase):
    """AC26 and AC27."""

    def files(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.out.iterdir()}

    def test_ac26_any_input_order_gives_the_same_bytes(self) -> None:
        config = copy.deepcopy(CONFIG)
        config["repos"]["a/b"] = {"alias": "p2", "kind": "client"}
        comments = [PLAN, comment(planning("qa"), at("09:00"), 3),
                    comment(cycle(1, invocation("dev", 1, "complete", 0.1), invocation("dev", 1, "complete", 0.2)), at("11:00"), 4),
                    comment(cycle(2, invocation("dev", 2, "complete", 0.3), finding("F1", 2)), at("12:00"), 5)]
        events = [DOING, board("Doing", at("13:00")), label(at("12:00")), label(at("12:00"), added=False)]
        directory = self.local(10, planning("dev"))
        self.local(9, cycle(1, invocation("qa", 1, "ready")))
        seen = set()

        for seed in range(6):
            shuffled = random.Random(seed)
            mine, theirs = list(comments), list(events)
            shuffled.shuffle(mine)
            shuffled.shuffle(theirs)
            issues = [issue(10, mine, theirs), issue(2, mine, theirs), issue(3)]
            shuffled.shuffle(issues)
            pages = [page(issues[:1], more=True), page(issues[1:])]
            shuffled.shuffle(pages)
            exports = [pages, [page([issue(1, mine, theirs)], repo="a/b")]]
            shuffled.shuffle(exports)
            self.assertEqual(self.run_pages(*exports, config=config, local_dir=directory), 0, self.stderr)
            seen.add(tuple(sorted(self.files().items())))

        self.assertEqual(len(seen), 1)
        self.assertEqual([(r["repo_alias"], r["issue_number"]) for r in self.rows("issues")],
                         [("p1", "2"), ("p1", "3"), ("p1", "9"), ("p1", "10"), ("p2", "1")])

    def test_ac26_environment_does_not_matter_and_files_are_private(self) -> None:
        export, config = self.write("e.json", page([issue(1, [PLAN], [DOING])])), self.write("c.json", CONFIG)
        results = []

        for number, changes in enumerate(({"TZ": "Asia/Tokyo", "LC_ALL": "C"}, {"TZ": "UTC", "PYTHONHASHSEED": "7"})):
            out = self.tmp / f"out-{number}"
            result = subprocess.run(
                [sys.executable, str(EXTRACTOR_DIR / "pm_extract.py"), "--export", str(export), "--config", str(config),
                 "--out", str(out)],
                cwd=REPO_ROOT, env={**os.environ, **changes}, capture_output=True, text=True, timeout=60, check=False,
            )
            self.assertEqual(result.returncode, 0, result.stderr)
            results.append({path.name: path.read_bytes() for path in out.iterdir()})
            self.assertEqual({stat.S_IMODE(path.stat().st_mode) for path in out.iterdir()}, {0o600})

        self.assertEqual(results[0], results[1])
        self.assertEqual(sorted(results[0]), ["escaped_defects.csv", "findings.csv", "invocations.csv", "issues.csv", "role_effort.csv"])

    def test_ac27_zero_issues_gives_header_only_files(self) -> None:
        self.extract()

        for name, expected in HEADERS.items():
            self.assertEqual((self.out / f"{name}.csv").read_text(encoding="utf-8"), expected + "\n")

    def test_ac27_rejected_lines_keep_the_exit_status_and_the_summary_has_only_numbers(self) -> None:
        self.extract(issue(1, [comment(cycle(1, "x", "y"), at("11:00"))]))
        self.assertIn("records_rejected: 2\n", self.stdout)
        self.assertEqual(self.stderr, "")

        for row in self.stdout.splitlines():
            self.assertRegex(row, r"^[a-z_.]+: [0-9]+( rows)?$")

    def test_usage_errors_exit_with_two(self) -> None:
        with self.assertRaises(SystemExit) as raised:
            self.run_main("--out", self.out)

        self.assertEqual(raised.exception.code, 2)

    def test_usage_errors_show_option_names_and_never_a_value(self) -> None:
        value = "zz-sentinel"
        paths = ["--export", value, "--config", value, "--out", value]
        options = "--export|--config|--out|--local-dir|--transcripts|--previous|--idle-cap-seconds|--price-table-version"
        cases = {
            "unrecognized arguments": ([*paths, value, f"/{value}/b"], ""),
            "unknown option": ([*paths, f"--{value}", f"--x={value}"], ""),
            "ambiguous option": ([*paths, f"--pr={value}"], " (--previous, --price-table-version)"),
            "value for a flag": ([*paths, f"--help={value}"], " (--help)"),
            "option without its value": ([*paths, "--previous"], " (--previous)"),
            "abbreviation without its value": ([*paths, value, "--idle"], " (--idle-cap-seconds)"),
            "missing options": (["--out", value], " (--export, --config)"),
            "missing options and a stray value": (["--out", value, value], " (--export, --config)"),
            "a value named like an option": ([*paths, "--", f"--out{value}"], ""),
            "line breaks": ([*paths, f"a\n{value}\r"], ""),
        }

        for name, (argv, named) in cases.items():
            with self.subTest(case=name):
                out, err = io.StringIO(), io.StringIO()

                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err), self.assertRaises(SystemExit) as raised:
                    pm_extract.main(argv)

                self.assertEqual((raised.exception.code, out.getvalue()), (2, ""))
                usage, _, error = err.getvalue().rpartition("error: ")
                self.assertEqual(error, f"arguments: missing_or_invalid{named}\n")
                self.assertTrue(usage.startswith("usage: pm_extract.py "))
                self.assertRegex(usage, options)
                self.assertNotIn(value, err.getvalue())

    def test_help_is_shown_as_before(self) -> None:
        out = io.StringIO()

        with contextlib.redirect_stdout(out), self.assertRaises(SystemExit) as raised:
            pm_extract.main(["--help"])

        self.assertEqual(raised.exception.code, 0)
        self.assertIn(pm_extract.DESCRIPTION.split()[0], out.getvalue())


class EscapedTrackedTests(ExtractorTestCase):
    """AC4 of issue #104."""

    def tracked(self, since: str | None, *events: dict, **kwargs: object) -> str:
        config = copy.deepcopy(CONFIG)

        if since is not None:
            config["repos"][REPO]["escaped_tracking_since"] = since

        return self.issue_row(events=list(events), config=config, **kwargs)["escaped_tracked"]

    def test_the_first_entry_is_compared_with_the_start_of_the_day(self) -> None:
        last = board("To Homologation", "2026-03-01T00:00:00Z")

        for moment, expected in (("2026-01-04T23:59:59Z", "false"), ("2026-01-05T00:00:00Z", "true"), (at("10:00"), "true")):
            with self.subTest(moment=moment):
                self.assertEqual(self.tracked("2026-01-05", board("To Homologation", moment), last), expected)

        self.assertEqual(self.tracked("2028-02-29", last), "false")
        self.assertEqual(self.tracked(None, last), "false")

    def test_unknown_without_a_homologation_time_or_an_export(self) -> None:
        self.assertEqual(self.tracked("2026-01-05"), "")
        self.assertEqual(self.tracked(None), "")
        directory = self.local(5, cycle(1, transition("to_homologation", at("12:00"))))
        config = copy.deepcopy(CONFIG)
        config["repos"][REPO]["escaped_tracking_since"] = "2026-01-05"
        self.extract(local_dir=directory, config=config)
        self.assertEqual([self.rows("issues")[0][name] for name in ("first_to_homologation_at", "escaped_tracked")], [at("12:00"), ""])


def escaped(moment: str = at("09:00"), **fields: object) -> dict:
    return label(moment, **{"name": "escaped-defect", **fields})


def defect(number: int, *events: dict, created: str = at("12:00"), **fields: object) -> dict:
    return issue(number, events=list(events or (escaped(),)), created=created, **fields)


def delivered(number: int, moment: str | None, *references: dict) -> dict:
    """An issue that entered To Homologation at <moment>, mentioned by <references>."""
    return issue(number, events=[board("To Homologation", moment)] if moment else [], references=list(references))


class EscapedDefectTests(ExtractorTestCase):
    """AC8 to AC11 of issue #104."""

    LINKS = ("linked", "ambiguous_origin", "before_homologation", "no_origin")

    def found(self, *issues: dict, **kwargs: object) -> list[tuple[str, ...]]:
        self.extract(*issues, **kwargs)
        rows = [tuple(row.values()) for row in self.rows("escaped_defects")]

        for link in self.LINKS:
            self.assertEqual(self.counted(f"escaped_{link}"), sum(row[-1] == link for row in rows))

        return rows

    def test_ac8_the_last_trusted_label_event_decides(self) -> None:
        removed = escaped(at("10:00"), added=False)
        cases = {
            "labelled": ([escaped()], True, 0),
            "any case": ([escaped(name="Escaped-DEFECT")], True, 0),
            "removed": ([escaped(), removed], False, 0),
            "added again": ([escaped(), removed, escaped(at("11:00"))], True, 0),
            "same second": ([escaped(), escaped(added=False)], True, 0),
            "removed by an untrusted account": ([escaped(), escaped(at("10:00"), added=False, login="intruder")], True, 0),
            "untrusted": ([escaped(login="intruder")], False, 1),
            "deleted account": ([escaped(login=None)], False, 1),
            "bot with a trusted login": ([{**escaped(), "actor": {"__typename": "Bot", "login": LOGIN}}], False, 1),
            "untrusted after a trusted removal": ([escaped(), removed, escaped(at("11:00"), login="intruder")], False, 1),
            "untrusted, then removed by a trusted one": ([escaped(login="intruder"), removed], False, 0),
            "untrusted, then removed by another": ([escaped(login="intruder"), escaped(at("10:00"), added=False, login="x")], False, 0),
            "trusted after an untrusted one": ([escaped(login="intruder"), escaped(at("10:00"))], True, 0),
            "other labels": ([label(at("09:00")), escaped(name="escaped-defects"), escaped(name=" escaped-defect")], False, 0),
        }

        for name, (events, counts, untrusted) in cases.items():
            for ordered in (events, events[::-1]):
                with self.subTest(case=name):
                    expected = [("p1", "7", "", at("12:00"), "no_origin")] if counts else []
                    self.assertEqual(self.found(defect(7, *ordered)), expected)
                    self.assertEqual(self.counted("escaped_labels_untrusted"), untrusted)

        # The two labels do not touch each other.
        self.assertEqual(self.rows("issues")[0]["scope_change"], "true")
        self.extract(defect(7))
        self.assertEqual(self.rows("issues")[0]["scope_change"], "false")

    def test_ac9_the_origin_is_the_only_one_homologated_when_the_defect_was_opened(self) -> None:
        mention = reference(7)
        cases = {
            "one": ([delivered(1, at("10:00"), mention)], "1", "linked"),
            "at the same second": ([delivered(1, at("12:00"), mention)], "1", "linked"),
            "one second later": ([delivered(1, "2026-01-05T12:00:01Z", mention)], "", "before_homologation"),
            "repeated mentions": ([delivered(1, at("10:00"), mention, mention)], "1", "linked"),
            "two": ([delivered(1, at("10:00"), mention), delivered(2, at("11:00"), mention)], "", "ambiguous_origin"),
            "one and a later one": ([delivered(1, at("10:00"), mention), delivered(2, at("13:00"), mention)], "1", "linked"),
            "one and one never": ([delivered(1, None, mention), delivered(2, at("10:00"), mention)], "2", "linked"),
            "never and later": ([delivered(1, None, mention), delivered(2, at("13:00"), mention)], "", "before_homologation"),
            "never": ([delivered(1, None, mention)], "", "no_origin"),
            "none": ([delivered(1, at("10:00"))], "", "no_origin"),
            "another defect's mention": ([delivered(1, at("10:00"), reference(8))], "", "no_origin"),
        }

        for name, (others, origin, link) in cases.items():
            for ordered in (others, others[::-1]):
                with self.subTest(case=name):
                    self.assertEqual(self.found(defect(7), *ordered), [("p1", "7", origin, at("12:00"), link)])

    def test_ac9_the_first_homologation_counts_also_from_a_transition(self) -> None:
        twice = issue(1, events=[board("To Homologation", at("13:00")), board("To Homologation", at("10:00"))], references=[reference(7)])
        self.assertEqual(self.found(defect(7), twice)[0][2:], ("1", at("12:00"), "linked"))
        block = comment(cycle(1, transition("to_homologation", at("10:00"))), at("10:01"))
        self.assertEqual(self.found(defect(7), issue(1, [block], references=[reference(7)]))[0][-1], "linked")
        directory = self.local(1, cycle(1, transition("to_homologation", at("10:00"))))
        self.assertEqual(self.found(defect(7), issue(1, references=[reference(7)]), local_dir=directory)[0][-1], "linked")

    def test_ac10_untrusted_and_foreign_mentions_never_link(self) -> None:
        cases = {
            "untrusted": reference(7, login="intruder"),
            "bot": reference(7, typename="Bot"),
            "deleted": reference(7, login=None),
            "pull request": reference(None),
            "pull request with the number": {**reference(None), "source": {"__typename": "PullRequest", "number": 7}},
            "cross-repository": reference(7, cross=True),
            "another event": {**reference(7), "__typename": "MentionedEvent"},
        }

        for name, mention in cases.items():
            with self.subTest(case=name):
                self.assertEqual(self.found(defect(7), delivered(1, at("10:00"), mention))[0][2:], ("", at("12:00"), "no_origin"))
                # It does not make a real origin ambiguous either.
                found = self.found(defect(7), delivered(1, at("10:00"), reference(7)), delivered(2, at("10:00"), mention))
                self.assertEqual(found[0][2:], ("1", at("12:00"), "linked"))

        self.assertEqual(self.found(defect(7), delivered(1, at("10:00"), reference(7, login=LOGIN.upper())))[0][-1], "linked")

    def test_ac9_a_defect_is_never_its_own_origin(self) -> None:
        events = (escaped(), board("To Homologation", at("11:00")))
        self.assertEqual(self.found(defect(7, *events, references=[reference(7)]))[0][2:], ("", at("12:00"), "no_origin"))

    def test_ac10_skipped_and_local_only_issues_never_link(self) -> None:
        config = copy.deepcopy(CONFIG)
        config["repos"][REPO]["skip_issues"] = [1, 8]
        directory = self.local(3, cycle(1, transition("to_homologation", at("10:00"))))
        # Issue 8 is a skipped defect and issue 2 would be ambiguous with the skipped one.
        issues = (defect(7), defect(8), delivered(1, at("10:00"), reference(7)))
        self.assertEqual(self.found(*issues, config=config, local_dir=directory), [("p1", "7", "", at("12:00"), "no_origin")])
        self.assertEqual(self.found(*issues, delivered(2, at("10:00"), reference(7)), config=config),
                         [("p1", "7", "2", at("12:00"), "linked")])

    def test_ac9_the_origin_is_of_the_same_repository(self) -> None:
        config = copy.deepcopy(CONFIG)
        config["repos"]["a/b"] = {"alias": "a1", "kind": "client"}
        mine = [page([defect(10), defect(9), delivered(2, at("10:00"), reference(9))])]
        theirs = [page([defect(9), delivered(1, at("10:00"), reference(9), reference(10))], repo="a/b")]
        seen = set()

        for exports in ((mine, theirs), (theirs, mine)):
            self.assertEqual(self.run_pages(*exports, config=config), 0, self.stderr)
            seen.add((self.out / "escaped_defects.csv").read_text(encoding="utf-8"))

        self.assertEqual(seen, {
            f"{HEADERS['escaped_defects']}\na1,9,1,{at('12:00')},linked\np1,9,2,{at('12:00')},linked\np1,10,,{at('12:00')},no_origin\n"})

    def test_ac11_a_file_that_cannot_be_rendered_stops_the_run_before_any_write(self) -> None:
        tables = {name: (columns, [{"link": self.id()}] if name == pm_tables.ESCAPED_FILE else [])
                  for name, (columns, _) in pm_tables.build_tables([]).items()}

        with mock.patch.object(pm_extract, "build_tables", return_value=tables):
            self.assert_refused(self.run_pages([page([])]), "error: escaped_defects.csv: invalid_value\n")

    def test_ac11_a_rerun_gives_the_same_bytes_in_private_files(self) -> None:
        runs = []

        for references in ([reference(7), reference(9)], [reference(9), reference(7)]):
            self.extract(defect(7), defect(9), delivered(1, at("10:00"), *references), delivered(2, at("10:00"), reference(9)))
            runs.append({path.name: path.read_bytes() for path in self.out.iterdir()})
            self.assertEqual({stat.S_IMODE(path.stat().st_mode) for path in self.out.iterdir()}, {0o600})

        self.assertEqual(len(runs[0]), 5)
        self.assertEqual(runs[0], runs[1])


class StoryTests(ExtractorTestCase):
    """AC29: one issue from planning to closing, as the records are published."""

    def test_a_whole_issue(self) -> None:
        self.extract(issue(12, [
            comment(planning("dev", "reviewer", "qa"), at("09:00"), 1),
            comment("A human comment.", at("09:30"), 2),
            comment(cycle(1, transition("doing", at("09:59")), invocation("dev", 1, "complete", 30),
                          invocation("reviewer", 1, "findings"), finding("F1", 1), resolution("F1", "applied"),
                          invocation("qa", 1, "not_ready"), bug("F2", 1, "RC1"), resolution("F2", "applied")), at("12:00"), 3),
            comment(cycle(2, invocation("dev", 2, "complete", 15), invocation("reviewer", 2, "no_findings"),
                          invocation("qa", 2, "ready"), transition("to_homologation", at("14:00"))), at("14:01"), 4),
        ], [DOING, board("To Homologation", at("14:02"))], closed=at("18:00"), reason="COMPLETED"))
        row = self.rows("issues")[0]
        self.assertEqual(list(row.values()), [
            "p1", "12", "own", "comment", "planned", "po", at("09:00"), at("10:00"), "board", "true",
            "false", "true", at("14:02"), "board", at("14:02"),
            "board", at("18:00"), "completed", "false", "2", "2", "2", "0", "1", "0", "0", "6", "15", "0", "0", "0", "0", "0", "1"])
        self.assertEqual([(r["role"], r["cycle"], r["estimate_min"], r["eff_time"]) for r in self.rows("role_effort")], [
            ("dev", "1", "30", "1.5"), ("dev", "2", "", ""), ("qa", "1", "30", ""), ("qa", "2", "", ""),
            ("reviewer", "1", "30", ""), ("reviewer", "2", "", "")])
        self.assertEqual(len(self.rows("findings")), 2)
        self.assertNotIn("human", json.dumps(self.rows("issues")))


if __name__ == "__main__":
    unittest.main()
