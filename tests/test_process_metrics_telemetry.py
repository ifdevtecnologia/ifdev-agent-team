"""Tests of the local telemetry of process-metrics/pm_extract.py on synthetic transcripts (issue #83)."""

from __future__ import annotations

import copy
import json
import os
import shutil
import sys
import unittest
from unittest import mock

from process_metrics_support import (
    CONFIG,
    EXTRACTOR_DIR,
    MODEL,
    REPO,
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
    label,
    planning,
    reply,
    said,
    transition,
)
from test_benchmark_transcripts import FIXTURE, FIXTURE_META

sys.path.insert(0, str(EXTRACTOR_DIR))

import pm_reader  # noqa: E402
import pm_runs  # noqa: E402
import pm_telemetry  # noqa: E402
import pm_transcripts  # noqa: E402
from pm_shared import PriceRow, PriceTableError  # noqa: E402

DOING = board("Doing", at("09:30"))
SAMPLE = {"trusted_logins": ["octo-user"], "repos": {"example-owner/sample": {"alias": "p1", "kind": "own"}}}
SECOND_SESSION = "22222222-2222-3333-4444-555555555555"
# Written by the extractor of d47b6fa, before issue #104.
OLD_INVOCATIONS = (
    "repo_alias,issue_number,role,phase,cycle,link,started_at,ended_at,active_min,human_wait_min,idle_min,idle_cap_s,"
    "tokens_input,tokens_output,tokens_cache_creation,tokens_cache_read,tokens_total,cost_usd_eq,price_table_version,"
    "model_id,models,tool,toolkit_sha,incomplete\n",
    ",,dev,,,no_line,,,1,0,0,300,10,20,30,40,100,0.000598,2026-11-29,claude-opus-5-5,1,claude-code,,false\n",
    "p1,1,dev,execution,1,linked,2026-01-05T10:00:00.000Z,2026-01-05T10:03:00Z,3,0,0,300,123,456,789,12345,13713,0.016026,"
    "2026-11-29,claude-opus-5-5,1,claude-code,,false\n",
    "p1,1,qa,estimation,,linked,2026-01-05T10:07:00.000Z,2026-01-05T10:20:00Z,0,0,13,300,10,20,30,40,100,0.000598,2026-11-29,"
    "claude-opus-5-5,1,claude-code,,false\n",
    "p1,2,dev,execution,,issue_not_loaded,2026-01-05T10:30:00.000Z,2026-01-05T10:31:00Z,1,0,0,300,10,20,30,40,100,,2026-11-29,"
    "other,1,claude-code,,false\n",
)
TOKENS = ("tokens_input", "tokens_output", "tokens_cache_creation", "tokens_cache_read", "tokens_total")


def planned(*lines: str, minutes: float = 30) -> dict:
    """A planning comment with a dev estimate of 30 minutes, 1.5 USD and 50,000 tokens, plus <lines>."""
    return comment([planning()[0], estimate("dev", minutes), *lines], at("09:00"), 1)


def cycle(number: int, *lines: str) -> dict:
    return comment([header(number), *lines], at(f"1{number}:00"), number + 1)


class TelemetryTestCase(ExtractorTestCase):
    def measured(self, *issues: dict, **kwargs: object) -> list[dict[str, str]]:
        self.measure(*(issues or (issue(1),)), **kwargs)

        return self.rows("invocations")

    def effort(self, *issues: dict, **kwargs: object) -> dict[tuple[str, str, str], dict[str, str]]:
        self.measure(*issues, **kwargs)
        rows = self.rows("role_effort")
        found = {(row["role"], row["cycle"], row["phase"]): row for row in rows}
        self.assertEqual(len(found), len(rows))

        return found

    def run_of(self, name: str, start: str = "10:00", end: str = "10:03", number: int = 1, role: str = "dev",
               phase: str = "execute", **fields: object) -> None:
        """A transcript with one linked invocation and one message."""
        self.transcript(name, said(at(start), issue_line(number, phase)), reply(f"m-{name}", at(end), **fields), role=role)


class InputTests(TelemetryTestCase):
    def test_ac1_every_session_of_every_directory_and_nothing_else(self) -> None:
        self.run_of("a1")
        self.transcript("a1", said(at("10:00"), issue_line()), reply("m2", at("10:01")), session=SECOND_SESSION)
        self.transcript("a1", said(at("10:00"), issue_line()), reply("m3", at("10:01")), project="-work-tree")
        opened = []
        real = os.open

        def spy(path: object, *args: object, **kwargs: object) -> int:
            opened.append(str(path))

            return real(path, *args, **kwargs)

        for stray in (f"{SESSION}.jsonl", f"{SESSION}/agent-x.jsonl", f"{SESSION}/subagents/nested/agent-x.jsonl",
                      f"{SESSION}/subagents/notes.jsonl", "memory/subagents/agent-x.jsonl", "not-a-session.txt"):
            self.write(f"projects/-work/{stray}", json.dumps(said(at("10:00"), issue_line())))

        with mock.patch("os.open", spy):
            self.assertEqual(len(self.measured(projects=("-work", "-work-tree"))), 3)

        root = f"{(self.tmp / 'projects').resolve()}/"
        transcripts = [path for path in opened if path.startswith(root)]
        self.assertEqual(len(transcripts), 6)
        self.assertTrue(all("/subagents/agent-a1." in path for path in transcripts))
        self.assertEqual(self.counted("transcripts_read"), 3)
        self.assertEqual(self.counted("invocations_linked"), 3)

    def test_ac2_without_transcripts_only_the_header_and_empty_counts(self) -> None:
        issues = (issue(1, [planned(), cycle(1, invocation("dev", 1, "complete", 45))], [DOING]),)
        self.extract(*issues)
        self.assertEqual(self.rows("invocations"), [])
        (row,) = self.rows("role_effort")
        self.assertEqual((row["invocations_transcript"], row["source"], row["eff_time"]), ("", "declared", "1.5"))
        self.assertNotIn("transcripts", self.stdout)
        plain = self.rows("issues"), self.rows("findings")
        self.run_of("a1", role="qa")
        self.measure(*issues)
        self.assertEqual((self.rows("issues"), self.rows("findings")), plain)

    def test_ac3_refused_directories(self) -> None:
        self.run_of("a1")
        project = self.tmp / "projects/-work"
        (self.tmp / "projects/link").symlink_to(project)
        (self.tmp / "parent").symlink_to(self.tmp / "projects")
        cases = {
            ("absent",): "error: transcripts 1: missing_or_not_a_directory\n",
            ("-work", "link"): "error: transcripts 2: missing_or_not_a_directory\n",
            (f"-work/{SESSION}/subagents/agent-a1.jsonl",): "error: transcripts 1: missing_or_not_a_directory\n",
            ("-work", "-work"): "error: transcripts 2: repeated_directory\n",
            ("-work", "../parent/-work"): "error: transcripts 2: repeated_directory\n",
            ("-work", "../projects/../projects/-work"): "error: transcripts 2: repeated_directory\n",
        }

        for projects, expected in cases.items():
            with self.subTest(projects=projects):
                self.assert_refused(self.run_main(*self.telemetry_argv(issue(1), projects=projects)), expected)
                self.assertEqual(self.stderr, expected)

    def test_ac3_too_many_transcripts(self) -> None:
        self.run_of("a1")
        self.run_of("a2")

        with mock.patch.object(pm_transcripts, "MAX_TRANSCRIPTS", 1):
            self.assert_refused(self.run_main(*self.telemetry_argv(issue(1))), "transcripts 1: too_many_transcripts")

    def test_ac3_a_linked_parent_and_a_git_repository_are_accepted(self) -> None:
        self.run_of("a1")
        (self.tmp / "parent").symlink_to(self.tmp / "projects")
        (self.tmp / "projects" / ".git").mkdir()
        self.assertEqual(len(self.measured(projects=("../parent/-work",))), 1)

    def test_ac4_unsafe_transcripts_are_skipped_and_counted(self) -> None:
        self.run_of("good")
        subagents = self.tmp / f"projects/-work/{SESSION}/subagents"
        target = self.write("outside.jsonl", json.dumps(said(at("10:00"), issue_line())))
        (subagents / "agent-link.jsonl").symlink_to(target)
        os.mkfifo(subagents / "agent-fifo.jsonl")
        (subagents / "agent-dir.jsonl").mkdir()
        self.write(f"projects/-work/{SESSION}/subagents/agent-a b.jsonl", "")
        (self.tmp / f"projects/-work/{SECOND_SESSION}").symlink_to(self.tmp / f"projects/-work/{SESSION}")
        third = self.tmp / f"projects/-work/{SESSION.replace('1111', '3333')}"
        third.mkdir()
        (third / "subagents").symlink_to(subagents)
        self.write(f"projects/-work/{SESSION.replace('1111', '4444')}/subagents", "a file")
        self.write(f"projects/-work/{SESSION.replace('1111', '5555')}/other", "a session without subagents")
        self.assertEqual(len(self.measured()), 1)
        self.assertEqual(self.counted("transcripts_skipped_symlink"), 3)
        self.assertEqual(self.counted("transcripts_skipped_not_regular_or_unreadable"), 3)
        self.assertEqual(self.counted("transcripts_skipped_unexpected_name"), 1)
        self.assertEqual(self.counted("transcripts_read"), 1)

    def test_ac4_oversized_files_and_read_errors_are_skipped(self) -> None:
        self.run_of("a1")
        big = self.transcript("a2", said(at("10:00"), issue_line() + "\n" + "x" * 2000))

        with mock.patch.object(pm_transcripts, "MAX_TRANSCRIPT_BYTES", big.stat().st_size - 1):
            self.assertEqual(len(self.measured()), 1)

        self.assertEqual(self.counted("transcripts_skipped_too_large"), 1)

        with mock.patch.object(pm_transcripts, "MAX_TRANSCRIPT_BYTES", big.stat().st_size):
            self.assertEqual(len(self.measured()), 2)

        with mock.patch.object(pm_transcripts, "read_transcript", side_effect=OSError(5, str(big))):
            self.assertEqual(self.measured(), [])

        self.assertEqual(self.counted("transcripts_skipped_not_regular_or_unreadable"), 2)

        with mock.patch.object(pm_transcripts, "read_subagent_role", side_effect=OSError(5, str(big))):
            self.assertEqual({row["role"] for row in self.measured()}, {"other"})

        with mock.patch.object(os, "listdir", side_effect=PermissionError(13, str(big))):
            self.assertEqual(self.measured(), [])

    def test_ac4_hostile_lines_are_skipped_and_the_run_continues(self) -> None:
        self.transcript("a1", said(at("10:00"), issue_line()), "[" * 100_000, "x" * 3000, reply("m1", at("10:01")))

        with mock.patch("bench.transcripts.MAX_LINE_BYTES", 2000):
            (row,) = self.measured()

        self.assertEqual((row["link"], row["tokens_total"], row["incomplete"]), ("linked", "100", "true"))

    def test_ac5_empty_transcripts_and_roles_outside_the_taxonomy(self) -> None:
        self.transcript("empty")
        self.transcript("blank", "", {"type": "summary", "timestamp": at("10:00")})
        roles = {"a1": "main", "a2": "general-purpose", "a3": None, "a4": ["dev"], "a5": "Dev"}

        for name, role in roles.items():
            self.run_of(name, role=role)

        self.run_of("a6", role="qa")
        self.write(f"projects/-work/{SESSION}/subagents/agent-a6.meta.json", "{broken")
        self.assertEqual({row["role"] for row in self.measured()}, {"other"})
        self.assertEqual(len(self.rows("invocations")), 6)
        self.assertEqual((self.counted("transcripts_empty"), self.counted("transcripts_without_meta")), (2, 2))


class LinkTests(TelemetryTestCase):
    def test_ac6_the_issue_76_fixture(self) -> None:
        path = self.transcript("a1", role=FIXTURE_META["agentType"])
        path.write_text(FIXTURE, encoding="utf-8")
        (row,) = self.measured(config=SAMPLE, repo="example-owner/sample")
        self.assertEqual((row["repo_alias"], row["issue_number"], row["role"], row["phase"], row["link"]),
                         ("p1", "1", "reviewer", "execution", "linked"))
        self.assertEqual([row[name] for name in TOKENS], ["25", "480", "5300", "15600", "21405"])
        self.assertEqual((row["active_min"], row["human_wait_min"], row["idle_min"], row["idle_cap_s"]),
                         ("1.5", "2", "57", "300"))
        self.assertEqual((row["started_at"], row["ended_at"]), ("2026-01-10T10:00:00.000Z", "2026-01-10T11:00:30Z"))
        self.assertEqual((row["tool"], row["toolkit_sha"], row["incomplete"]), ("claude-code", "", "false"))

    def test_ac7_a_follow_up_with_the_line_starts_a_new_invocation(self) -> None:
        self.transcript(
            "a1",
            said(at("10:00"), issue_line(1, "estimate")), reply("m1", at("10:01"), (1, 0, 0, 0)),
            follow_up(at("10:03"), f"{WRAPPER}\n{issue_line(1)}\nmore"), reply("m2", at("10:05"), (2, 0, 0, 0)),
            follow_up(at("10:06"), f"{issue_line(2)}\n{issue_line(1)}"), reply("m3", at("10:07"), (4, 0, 0, 0)),
        )
        rows = sorted(self.measured(issue(1), issue(2)), key=lambda row: row["started_at"])
        self.assertEqual([(r["issue_number"], r["phase"], r["tokens_total"], r["active_min"], r["idle_min"]) for r in rows],
                         [("1", "estimation", "1", "1", "0"), ("1", "execution", "2", "2", "0"), ("2", "execution", "4", "1", "0")])
        self.assertEqual([r["started_at"][11:16] for r in rows], ["10:00", "10:03", "10:06"])

    def test_ac8_what_continues_the_open_invocation(self) -> None:
        line = issue_line(2)
        continuing = {
            "follow-up without the line": follow_up(at("10:01"), f"{WRAPPER}\nplain"),
            "line on the third line": follow_up(at("10:01"), f"{WRAPPER}\n\n{line}"),
            "not meta": follow_up(at("10:01"), line, isMeta=False),
            "meta as text": follow_up(at("10:01"), line, isMeta="true"),
            "task notification": follow_up(at("10:01"), line, origin={"kind": "task-notification"}),
            "no origin": follow_up(at("10:01"), line, origin=None),
            "meta without origin": said(at("10:01"), line, isMeta=True),
            "origin as text": follow_up(at("10:01"), line, origin="coordinator"),
            "plain later message": said(at("10:01"), line),
            "blocks": follow_up(at("10:01"), [{"type": "text", "text": line}]),
            "tool result": said(at("10:01"), [{"type": "tool_result", "content": line}], toolUseResult=line),
            "assistant": {"type": "assistant", "timestamp": at("10:01"), "isMeta": True, "origin": {"kind": "coordinator"},
                          "message": {"content": line}},
            "another field": follow_up(at("10:01"), "x", text=line, prompt=line),
        }

        for name, event in continuing.items():
            with self.subTest(case=name):
                self.transcript("a1", said(at("10:00"), issue_line()), event, reply("m1", at("10:02"), (3, 0, 0, 0)))
                (row,) = self.measured(issue(1), issue(2))
                self.assertEqual((row["issue_number"], row["tokens_total"], row["active_min"]), ("1", "3", "2"))

    def test_ac9_after_a_skipped_first_line_only_a_follow_up_opens(self) -> None:
        for skipped in ("not json", "[1]", "x" * 3000, '{"type":'):
            with self.subTest(line=skipped[:8]), mock.patch("bench.transcripts.MAX_LINE_BYTES", 2000):
                self.transcript("a1", skipped, said(at("10:00"), issue_line()), reply("m1", at("10:01")),
                                follow_up(at("10:02"), f"{WRAPPER}\n{issue_line()}"), reply("m2", at("10:03")))
                self.assertEqual([(r["link"], r["tokens_total"], r["incomplete"]) for r in self.measured()],
                                 [("no_line", "100", "true"), ("linked", "100", "true")])

    def test_ac8_what_comes_before_the_first_line_is_one_unlinked_invocation(self) -> None:
        # A fork starts with blocks, so a later plain message never links it; a follow-up does.
        fork = said(at("10:00"), [{"type": "text", "text": issue_line()}, {"type": "tool_result"}])
        self.transcript("a1", fork, reply("m1", at("10:01"), (1, 0, 0, 0)), said(at("10:02"), issue_line()),
                        follow_up(at("10:03"), f"{WRAPPER}\n{issue_line()}"), reply("m2", at("10:04"), (2, 0, 0, 0)))
        rows = self.measured()
        self.assertEqual([(r["link"], r["tokens_total"], r["active_min"]) for r in rows],
                         [("no_line", "1", "2"), ("linked", "2", "1")])

    def test_ac9_only_the_exact_first_line_opens(self) -> None:
        line = issue_line()
        wrong = (f" {line}", f"{line} ", f"{line}\r\nx", f"{line}.", f"x\n{line}", f"\n{line}", line.upper(), line.replace("#1", "#01"),
                 line.replace("#1", "#0"), line.replace("execute", "run"), line.replace(" phase=execute", ""),
                 line.replace("example-repo", "x" * 33), line.replace("#1", f"#{'9' * 5000}"), f"{line} x",
                 line.replace("#1", "#١"))

        for number, text in enumerate(wrong):
            self.transcript(f"a{number}", said(at("10:00"), text), reply(f"m{number}", at("10:01")))

        self.transcript("b1", said(at("10:00"), line + "\nmore"), reply("mb", at("10:01")))
        rows = self.measured()
        self.assertEqual(len(rows), len(wrong) + 1)
        self.assertEqual((self.counted("invocations_no_line"), self.counted("invocations_linked")), (len(wrong), 1))

    def test_ac10_the_name_is_sanitized_and_replaced_by_the_alias(self) -> None:
        config = {"trusted_logins": ["octo-user"], "repos": {"example-owner/My_Long.Repo": {"alias": "p9", "kind": "own"}}}
        self.transcript("a1", said(at("10:00"), issue_line(3, "estimate", "my-long-repo")), reply("m1", at("10:01")))
        (row,) = self.measured(issue(3), config=config, repo="example-owner/My_Long.Repo")
        self.assertEqual((row["repo_alias"], row["issue_number"], row["phase"], row["cycle"]), ("p9", "3", "estimation", ""))

    def test_ac11_unlinked_invocations_keep_only_role_and_numbers(self) -> None:
        config = copy.deepcopy(CONFIG)
        config["repos"].update({"a/same.name": {"alias": "p2", "kind": "own"}, "b/same-name": {"alias": "p3", "kind": "own"}})
        self.transcript("a1", said(at("10:00"), "free text"), reply("m1", at("10:01")), role="qa")
        self.transcript("a2", said(at("10:00"), issue_line(repo="unknown")), reply("m2", at("10:01")))
        self.transcript("a3", said(at("10:00"), issue_line(repo="same-name")), reply("m3", at("10:01")))
        rows = self.measured(config=config)
        self.assertEqual(sorted((r["link"], r["role"]) for r in rows),
                         [("ambiguous_repository", "dev"), ("no_line", "qa"), ("unconfigured_repository", "dev")])

        for row in rows:
            self.assertEqual({row[name] for name in ("repo_alias", "issue_number", "phase", "cycle", "started_at", "ended_at")}, {""})
            self.assertEqual((row["tokens_total"], row["active_min"]), ("100", "1"))
            self.assertEqual(self.counted(f"invocations_{row['link']}"), 1)

        self.assertEqual(self.rows("role_effort"), [])

    def test_ac12_issues_that_were_not_loaded_or_are_skipped(self) -> None:
        config = copy.deepcopy(CONFIG)
        config["repos"][REPO]["skip_issues"] = [7, 8]
        self.run_of("a1", number=99)
        self.run_of("a2", number=7)
        self.run_of("a3", number=8)
        (row,) = self.measured(issue(1), {"number": 7}, config=config)
        self.assertEqual((row["link"], row["issue_number"], row["cycle"]), ("issue_not_loaded", "99", ""))
        self.assertEqual(self.rows("role_effort"), [])
        self.assertEqual((self.counted("invocations_issue_not_loaded"), self.counted("invocations_skipped_issue")), (1, 2))

    def test_ac12_an_issue_known_only_from_a_local_file_is_loaded(self) -> None:
        self.run_of("a1", number=5)
        directory = self.local(5, [header(1), invocation("dev", 1, "complete")])
        self.measure(issue(1), extra=("--local-dir", directory))
        self.assertEqual([(r["link"], r["cycle"]) for r in self.rows("invocations")], [("linked", "1")])

    def test_ac13_a_nested_subagent_is_linked_only_by_its_own_line(self) -> None:
        self.run_of("a1", role="analyst")
        self.transcript("a2", said(at("10:01"), "nested task"), reply("m2", at("10:02")), role="debugger")
        rows = {row["role"]: row for row in self.measured()}
        self.assertEqual((rows["analyst"]["link"], rows["analyst"]["tokens_total"]), ("linked", "100"))
        self.assertEqual((rows["debugger"]["link"], rows["debugger"]["tokens_total"]), ("no_line", "100"))

    def test_ac14_a_message_counts_once_in_a_fixed_order(self) -> None:
        first = (said(at("10:00"), issue_line()), reply("m1", at("10:01"), (5, 0, 0, 0)))
        self.transcript("a1", *first, project="-one")
        self.transcript("a1", *first, reply("m2", at("10:02"), (7, 0, 0, 0)), role="qa", project="-two")

        for projects in (("-one", "-two"), ("-two", "-one")):
            rows = {row["role"]: row["tokens_total"] for row in self.measured(projects=projects)}
            self.assertEqual(rows, {"dev": "5", "qa": "7"})
            self.assertEqual(self.counted("messages_repeated_across_transcripts"), 1)

    def test_ac14_a_whole_copy_adds_no_invocation_time_or_count(self) -> None:
        events = (said(at("10:00"), issue_line()), reply("m1", at("10:03")))
        records = cycle(1, invocation("dev", 1, "complete"), invocation("dev", 1, "complete"))
        issues = (issue(1, [planned(), records], [DOING]),)
        self.transcript("a1", *events)
        self.measure(*issues)
        (once,) = self.rows("invocations")
        self.transcript("a2", *events)
        self.transcript("a3", *events, role="qa")
        self.assertEqual(self.measured(*issues), [once])
        (row,) = self.rows("role_effort")
        # Two records and one real transcript: the copies must not hide that one is missing.
        self.assertEqual((row["active_min"], row["invocations_transcript"], row["eff_time"], row["eff_cost"]), ("3", "1", "", ""))
        self.assertEqual(self.counted("invocations_missing"), 1)
        self.assertEqual(self.counted("invocations_repeated_across_transcripts"), 2)
        self.assertEqual(self.counted("transcripts_read"), 3)
        one = (issue(1, [planned(), cycle(1, invocation("dev", 1, "complete"))], [DOING]),)
        self.measure(*one)
        (row,) = self.rows("role_effort")
        self.assertEqual((row["eff_time"], row["cost_usd_eq"]), ("0.1", once["cost_usd_eq"]))

    def test_ac14_a_partial_copy_is_incomplete_and_empties_the_efficiencies(self) -> None:
        self.transcript("a1", said(at("10:00"), issue_line()), reply("m1", at("10:03")))
        self.transcript("a2", said(at("10:00"), issue_line()), reply("m1", at("10:03")), reply("m2", at("10:04")),
                        follow_up(at("10:05"), issue_line(phase="estimate")), reply("m3", at("10:06")))
        records = cycle(1, invocation("dev", 1, "complete"))
        rows = self.measured(issue(1, [planned(), records], [DOING]))
        self.assertEqual([(r["phase"], r["tokens_total"], r["incomplete"]) for r in rows],
                         [("estimation", "100", "false"), ("execution", "100", "false"), ("execution", "100", "true")])
        self.assertEqual(self.counted("invocations_repeated_across_transcripts"), 0)
        execution = [row for row in self.rows("role_effort") if row["phase"] == "execution"]
        self.assertEqual([(r["invocations_transcript"], r["eff_time"]) for r in execution], [("2", "")])

    def unlinked_copy(self, *more: dict) -> None:
        """A fork that sorts before every other transcript and holds m1, the first message of a linked one."""
        self.transcript("a0", said(at("10:00"), [{"type": "text", "text": "forked"}]), reply("m1", at("10:01")), *more)

    def test_ac14_an_unlinked_copy_never_takes_the_place_of_the_linked_invocation(self) -> None:
        issues = (issue(1, [planned(), cycle(1, invocation("dev", 1, "complete"))], [DOING]),)
        self.transcript("a1", said(at("10:00"), issue_line()), reply("m1", at("10:03")))
        self.measure(*issues)
        linked, effort = self.rows("invocations"), self.rows("role_effort")
        self.assertEqual((linked[0]["tokens_total"], effort[0]["eff_time"]), ("100", "0.1"))
        self.unlinked_copy()
        self.measure(*issues)
        self.assertEqual((self.rows("invocations"), self.rows("role_effort")), (linked, effort))
        self.assertEqual(self.counted("invocations_repeated_across_transcripts"), 1)
        self.assertEqual(self.counted("messages_repeated_across_transcripts"), 1)
        self.assertEqual(self.counted("invocations_missing"), 0)

    def test_ac14_an_unlinked_copy_of_one_message_leaves_the_linked_invocation_complete(self) -> None:
        issues = (issue(1, [planned(), cycle(1, invocation("dev", 1, "complete"))], [DOING]),)
        self.transcript("a1", said(at("10:00"), issue_line()), reply("m1", at("10:01")), reply("m2", at("10:03")))
        self.measure(*issues)
        linked, effort = self.rows("invocations"), self.rows("role_effort")

        for more, unlinked in (((), []), ((reply("m3", at("10:02")),), [("no_line", "100", "true")])):
            self.unlinked_copy(*more)
            self.measure(*issues)
            rows = self.rows("invocations")
            self.assertEqual([row for row in rows if row["link"] == "linked"], linked)
            self.assertEqual([(r["link"], r["tokens_total"], r["incomplete"]) for r in rows if r["link"] != "linked"], unlinked)
            self.assertEqual(self.rows("role_effort"), effort)

    def test_ac14_unlinked_invocations_that_share_messages_stay_in_path_order(self) -> None:
        self.unlinked_copy()
        self.transcript("a1", said(at("10:00"), "free"), reply("m1", at("10:01")), reply("m2", at("10:05")))
        # The part of a resumed fork before its line is a copy too, and the part after it is linked.
        self.transcript("a2", said(at("10:00"), "free"), reply("m1", at("10:01")),
                        follow_up(at("10:06"), issue_line()), reply("m3", at("10:07")))
        rows = self.measured()
        self.assertEqual([(r["link"], r["tokens_total"], r["active_min"], r["incomplete"]) for r in rows],
                         [("no_line", "100", "1", "false"), ("no_line", "100", "5", "true"), ("linked", "100", "1", "false")])
        self.assertEqual(self.counted("messages_repeated_across_transcripts"), 2)

    def test_ac14_an_invocation_without_messages_is_not_a_copy(self) -> None:
        for name in ("a1", "a2"):
            self.transcript(name, said(at("10:00"), issue_line()), said(at("10:01"), []))

        self.assertEqual([(r["active_min"], r["incomplete"]) for r in self.measured()], [("1", "false")] * 2)

    def test_ac14_within_a_file_the_last_line_wins_where_the_message_first_appeared(self) -> None:
        self.transcript("a1", said(at("10:00"), issue_line()), reply("m1", at("10:01"), (1, 0, 0, 0)),
                        follow_up(at("10:02"), issue_line(2)), reply("m1", at("10:03"), (9, 0, 0, 0)))
        rows = {row["issue_number"]: row["tokens_total"] for row in self.measured(issue(1), issue(2))}
        self.assertEqual(rows, {"1": "9", "2": "0"})


class ValueTests(TelemetryTestCase):
    def test_ac15_the_cap_is_inclusive_and_an_approval_wins_over_it(self) -> None:
        approval = {"permissionDecision": {"source": "user_temporary"}}
        self.transcript(
            "a1",
            said(at("10:00"), issue_line()), reply("m1", at("10:05")), said("2026-01-05T10:10:00.001Z", []),
            said("2026-01-05T10:11:00.001Z", [], **approval), said("2026-01-05T10:31:00.001Z", [], **approval),
            said("2026-01-05T10:32:00.001Z", [], permissionDecision={"source": "config"}),
        )
        (row,) = self.measured()
        self.assertEqual((row["active_min"], row["human_wait_min"], row["idle_min"]), ("6", "21", "5.000017"))
        self.measure(issue(1), extra=("--idle-cap-seconds", "301"))
        (row,) = self.rows("invocations")
        self.assertEqual((row["active_min"], row["idle_min"], row["idle_cap_s"]), ("11.000017", "0", "301"))

    def test_ac15_an_invalid_cap_is_refused(self) -> None:
        for value in ("0", "-1", "1.5", "x", "", "1e3", " 5", "١", "9" * 5000):
            with self.subTest(value=value[:8]):
                argv = [*self.telemetry_argv(issue(1), projects=()), f"--idle-cap-seconds={value}"]
                self.assert_refused(self.run_main(*argv), "error: idle-cap-seconds: not_a_positive_integer\n")

    def test_ac16_cost_and_tokens_by_type(self) -> None:
        self.run_of("a1", tokens=(1_000_000, 1_000_000, 1_000_000, 1_000_000))
        (row,) = self.measured()
        self.assertEqual([row[name] for name in TOKENS], ["1000000"] * 4 + ["4000000"])
        self.assertEqual((row["cost_usd_eq"], row["price_table_version"], row["model_id"], row["models"]),
                         ("29.2", "2026-11-29", MODEL, "1"))

    def test_ac16_a_version_can_be_chosen_and_the_latest_is_the_default(self) -> None:
        table = [PriceRow("old", MODEL, "2026-01-01", 1, 1, 1, 1, "owner"), PriceRow("new", MODEL, "2026-02-01", 2, 2, 2, 2, "owner")]
        self.run_of("a1", tokens=(1_000_000, 0, 0, 0))

        with mock.patch.object(pm_telemetry, "load_prices", return_value=table):
            for extra, expected in (((), ("new", "2")), (("--price-table-version", "old"), ("old", "1"))):
                self.measure(issue(1), extra=extra)
                (row,) = self.rows("invocations")
                self.assertEqual((row["price_table_version"], row["cost_usd_eq"]), expected)

    def test_ac17_an_unpriced_model_leaves_the_cost_empty_everywhere(self) -> None:
        self.run_of("a1", model="claude-unknown-9")
        self.run_of("a2", start="10:10", end="10:12")
        records = cycle(1, invocation("dev", 1, "complete"), invocation("dev", 1, "complete"))
        row = self.effort(issue(1, [planned(), records], [DOING]))["dev", "1", "execution"]
        self.assertEqual((row["cost_usd_eq"], row["eff_cost"]), ("", ""))
        self.assertEqual((row["tokens_total"], row["active_min"], row["eff_time"], row["eff_tokens"]), ("200", "5", "0.166667", "0.0024"))
        self.assertEqual([(r["cost_usd_eq"], r["model_id"], r["models"]) for r in self.rows("invocations")],
                         [("", "other", "1"), ("0.000598", MODEL, "1")])
        self.assertEqual(self.counted("invocations_unpriced"), 1)

    def test_ac17_an_unknown_version_or_an_invalid_table_is_refused(self) -> None:
        for projects in ((), ("-work",)):
            self.run_of("a1")
            argv = [*self.telemetry_argv(issue(1), projects=projects), "--price-table-version", "zz-sentinel"]
            self.assert_refused(self.run_main(*argv), "error: price-table-version: unknown_or_ambiguous\n")
            self.assertNotIn("sentinel", self.stderr)

        with mock.patch.object(pm_telemetry, "load_prices", side_effect=PriceTableError(2, "source", "zz")):
            self.assert_refused(self.run_main(*self.telemetry_argv(issue(1))), "error: price-table: invalid\n")

    def test_ac18_several_models_are_priced_each_and_counted(self) -> None:
        self.transcript("a1", said(at("10:00"), issue_line()), reply("m1", at("10:01"), (1_000_000, 0, 0, 0)),
                        reply("m2", at("10:02"), (1_000_000, 0, 0, 0), "claude-haiku-5-5"),
                        reply("m3", at("10:02"), (0, 0, 0, 0), "<synthetic>"))
        (row,) = self.measured()
        self.assertEqual((row["cost_usd_eq"], row["model_id"], row["models"]), ("4.1", "", "2"))

    def test_ac18_text_in_the_model_never_passes_as_an_id(self) -> None:
        for number, model in enumerate(("zz-client-name", "=zz", None, ["zz"], "zz two words")):
            self.run_of(f"a{number}", model=model)

        self.assertEqual({(row["model_id"], row["models"]) for row in self.measured()}, {("other", "1")})

    def test_ac19_data_problems_mark_every_invocation_of_the_file(self) -> None:
        opening = (said(at("10:00"), issue_line()), reply("m1", at("10:01")), follow_up(at("10:02"), issue_line(1, "estimate")))
        problems = {
            "malformed": "not json",
            "truncated": None,
            "no timestamp": said(None, []),
            "bad timestamp": said("yesterday", []),
            "reply without time": reply("m2", None),
            "negative count": reply("m2", at("10:03"), (-1, 0, 0, 0)),
            "usage without an id": reply("not an id", at("10:03")),
            "a time that does not fit UTC": said("9999-12-31T23:59:59-23:00", []),
        }

        for name, event in problems.items():
            with self.subTest(case=name):
                path = self.transcript("a1", *opening, *([event] if event else []))

                if event is None:
                    path.write_text(path.read_text() + '{"type":"user"')

                expected = ["true"] if name == "a time that does not fit UTC" else ["true", "true"]
                found = [row["incomplete"] for row in self.measured() if row["incomplete"] == "true"]
                self.assertEqual(found, expected)

        self.transcript("a1", *opening)
        self.assertEqual({row["incomplete"] for row in self.measured()}, {"false"})

    def test_ac19_an_interrupted_invocation_keeps_real_zeros(self) -> None:
        self.transcript("a1", said(at("10:00"), issue_line()))
        (row,) = self.measured()
        self.assertEqual([row[name] for name in (*TOKENS, "active_min", "cost_usd_eq", "models")], ["0"] * 8)
        self.assertEqual((row["model_id"], row["incomplete"]), ("", "false"))

    def test_ac20_offsets_become_utc_milliseconds_and_events_are_sorted(self) -> None:
        self.transcript("a1", said("2026-01-05T12:00:00.5+02:00", issue_line()), reply("m1", "2026-01-05T07:02:00.123456-03:00"),
                        said(at("10:01"), []))
        (row,) = self.measured()
        self.assertEqual((row["started_at"], row["ended_at"]), ("2026-01-05T10:00:00.500Z", "2026-01-05T10:02:00Z"))
        self.assertEqual(row["active_min"], "1.993717")


class CycleTests(TelemetryTestCase):
    def cycle_of(self, start: str, *blocks: dict, phase: str = "execute") -> str:
        self.transcript("a1", said(start, issue_line(1, phase)), reply("m1", start))
        (row,) = self.measured(issue(1, list(blocks)))
        self.assertEqual(self.counted("invocations_without_cycle"), int(phase == "execute" and not row["cycle"]))

        return row["cycle"]

    def test_ac21_the_first_cycle_that_ends_after_the_start(self) -> None:
        blocks = (cycle(1, transition("review", at("10:30")), transition("doing", at("10:00"))),
                  cycle(2, transition("done", at("12:00"))))
        expected = {at("08:00"): "1", "2026-01-05T10:29:59.999Z": "1", at("10:30"): "2", "2026-01-05T10:30:00.999Z": "2",
                    "2026-01-05T11:59:59.999Z": "2", at("12:00"): "", at("13:00"): ""}

        for start, number in expected.items():
            with self.subTest(start=start):
                self.assertEqual(self.cycle_of(start, *blocks), number)

        self.assertEqual(self.cycle_of(at("08:00"), *blocks, phase="estimate"), "")

    def test_ac22_what_cannot_be_told_is_empty(self) -> None:
        ended = {number: cycle(number, transition("doing", at(f"1{number}:00"))) for number in (1, 2, 3)}
        unended = {number: cycle(number) for number in (1, 2)}
        cases = {
            "no blocks": ("10:00", (), ""),
            "one open first cycle": ("23:00", (unended[1],), "1"),
            "one open second cycle": ("10:00", (unended[2],), ""),
            "an open cycle after the last end": ("11:30", (ended[1], unended[2]), ""),
            "before an open cycle": ("10:00", (ended[1], unended[2]), "1"),
            "an open cycle in between": ("12:30", (ended[1], unended[2], ended[3]), ""),
            "a missing header in between": ("12:30", (ended[1], ended[3]), ""),
            "before a missing header": ("10:00", (ended[1], ended[3]), "1"),
            "no first header": ("10:00", (ended[2],), ""),
            "ends that go back": ("09:00", (cycle(1, transition("doing", at("13:00"))), ended[2]), ""),
            "equal ends": ("09:00", (cycle(1, transition("doing", at("12:00"))), ended[2]), ""),
        }

        for name, (start, blocks, number) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(self.cycle_of(at(start), *blocks), number)

    def test_ac22_a_start_that_is_unknown_has_a_cycle_only_when_there_is_one(self) -> None:
        ended = cycle(1, transition("doing", at("12:00")))

        for block, number in ((ended, ""), (cycle(1), "1")):
            self.transcript("a1", said(None, issue_line()))
            (row,) = self.measured(issue(1, [block]))
            self.assertEqual((row["cycle"], row["started_at"]), (number, ""))

    def test_ac22_comment_and_board_times_do_not_count(self) -> None:
        self.run_of("a1", start="10:00")
        (row,) = self.measured(issue(1, [cycle(1), cycle(2)], [DOING, board("Review", at("11:00"))]))
        self.assertEqual(row["cycle"], "")

    def test_the_rule_on_plain_values(self) -> None:
        self.assertEqual(pm_reader.cycle_at({1: "b", 2: None, 3: "d"}, "a"), 1)
        self.assertIsNone(pm_reader.cycle_at({1: "b", 2: None, 3: "a"}, "a"))
        self.assertIsNone(pm_reader.cycle_at({}, "a"))


class EffortTests(TelemetryTestCase):
    DONE = cycle(1, invocation("dev", 1, "complete"), transition("done", at("11:00")))

    def test_ac23_a_row_sums_its_runs_and_counts_records_apart(self) -> None:
        self.run_of("a1")
        self.run_of("a2", start="10:10", end="10:12")
        self.run_of("a3", role="other-agent")
        rows = self.effort(issue(1, [self.DONE]))
        row = rows["dev", "1", "execution"]
        self.assertEqual([row[name] for name in TOKENS], ["20", "40", "60", "80", "200"])
        self.assertEqual((row["source"], row["active_min"], row["cost_usd_eq"]), ("transcript", "5", "0.001196"))
        self.assertEqual((row["invocations"], row["invocations_by_main"], row["invocations_transcript"]), ("1", "0", "2"))
        other = rows["other", "1", "execution"]
        self.assertEqual((other["invocations"], other["invocations_transcript"], other["planned"]), ("0", "1", ""))

    def test_ac24_one_estimation_row_per_role_outside_the_efficiencies(self) -> None:
        self.run_of("e1", start="09:00", end="09:04", phase="estimate")
        self.run_of("e2", start="09:10", end="09:11", phase="estimate")
        self.run_of("e3", start="09:10", end="09:11", phase="estimate", role="qa")
        self.run_of("a1")
        rows = self.effort(issue(1, [planned(), self.DONE], [DOING]))
        self.assertEqual(sorted(rows), [("dev", "", "estimation"), ("dev", "1", "execution"), ("qa", "", "estimation")])
        row = rows["dev", "", "estimation"]
        self.assertEqual({row[name] for name in ("planned", "estimate_min", "estimate_usd_eq", "estimate_tokens", "eff_time",
                                                 "eff_cost", "eff_tokens")}, {""})
        self.assertEqual((row["active_min"], row["invocations"], row["invocations_transcript"], row["source"]),
                         ("5", "0", "2", "transcript"))
        self.assertEqual(rows["dev", "1", "execution"]["eff_time"], "0.1")

    def test_ac25_the_estimate_is_on_the_first_known_cycle_of_either_source(self) -> None:
        second = cycle(2, invocation("dev", 2, "complete"), transition("done", at("12:00")))
        first = cycle(1, transition("review", at("11:00")))
        self.run_of("a1")
        rows = self.effort(issue(1, [planned(), first, second], [DOING]))
        self.assertEqual({key: row["estimate_min"] for key, row in rows.items()},
                         {("dev", "1", "execution"): "30", ("dev", "2", "execution"): ""})
        self.run_of("a1", start="13:00", end="13:01")
        rows = self.effort(issue(1, [planned(), first, second], [DOING]))
        self.assertEqual({key: row["estimate_min"] for key, row in rows.items()},
                         {("dev", "", "execution"): "", ("dev", "2", "execution"): "30"})

    def test_ac25_the_empty_cycle_row_carries_the_estimate_only_without_a_known_cycle(self) -> None:
        self.run_of("a1")
        rows = self.effort(issue(1, [planned()], [DOING]))
        ((key, row),) = rows.items()
        self.assertEqual(key, ("dev", "", "execution"))
        self.assertEqual((row["planned"], row["estimate_min"], row["eff_time"], row["source"]), ("planned", "30", "0.1", "transcript"))

    def test_ac25_planned_uses_both_sources(self) -> None:
        self.run_of("a1", role="devops")
        self.run_of("a2", role="qa")
        self.run_of("a3", role="reviewer", phase="estimate")
        self.run_of("a4", role="architect")
        rows = self.effort(issue(1, [planned(estimate("reviewer")), cycle(1)], [DOING]))
        self.assertEqual({key: row["planned"] for key, row in rows.items()}, {
            ("dev", "", "execution"): "planned", ("devops", "1", "execution"): "planned", ("qa", "1", "execution"): "unplanned",
            ("reviewer", "", "execution"): "planned_not_run", ("reviewer", "", "estimation"): "",
            ("architect", "1", "execution"): ""})
        self.assertEqual(rows["dev", "", "execution"]["eff_time"], "0.1")
        self.assertEqual(rows["dev", "", "execution"]["invocations_transcript"], "0")

    def test_ac26_every_execution_counts_and_tokens_leave_out_cache_reads(self) -> None:
        self.run_of("a1", tokens=(1000, 2000, 3000, 900_000))
        self.run_of("a2", start="11:30", end="11:33", tokens=(0, 4000, 0, 0))
        self.run_of("a3", start="20:00", end="20:03")
        second = cycle(2, invocation("dev", 2, "complete"), transition("done", at("12:00")))
        rows = self.effort(issue(1, [planned(), self.DONE, second], [DOING]))
        self.assertEqual([key[1] for key in rows], ["", "1", "2"])
        row = rows["dev", "1", "execution"]
        # 9 of 30 minutes; 10,060 of 50,000 tokens; the costs of the three rows over 1.5 USD.
        self.assertEqual((row["eff_time"], row["eff_tokens"]), ("0.3", "0.2012"))
        cost = sum(float(each["cost_usd_eq"]) for each in rows.values())
        self.assertAlmostEqual(float(row["eff_cost"]), cost / 1.5, places=5)
        self.assertEqual({rows["dev", number, "execution"]["eff_time"] for number in ("", "2")}, {""})

    def test_ac26_only_eligible_issues(self) -> None:
        self.run_of("a1")
        rows = self.effort(issue(1, [planned(), self.DONE], [DOING, label(at("12:00"))]))
        row = rows["dev", "1", "execution"]
        self.assertEqual((row["eff_time"], row["eff_cost"], row["eff_tokens"], row["active_min"]), ("", "", "", "3"))

    def test_ac27_missing_or_incomplete_transcripts_empty_the_efficiencies(self) -> None:
        two = cycle(1, invocation("dev", 1, "complete"), invocation("devops", 1, "complete"), invocation("main", 1, "none"))
        names = ("eff_time", "eff_cost", "eff_tokens")
        self.run_of("a1")
        row = self.effort(issue(1, [planned(), two], [DOING]))["dev", "1", "execution"]
        self.assertEqual({row[name] for name in names}, {""})
        self.assertEqual((row["active_min"], self.counted("invocations_missing")), ("3", 1))
        self.run_of("a2", role="devops")
        row = self.effort(issue(1, [planned(), two], [DOING]))["dev", "1", "execution"]
        self.assertEqual((row["eff_time"], self.counted("invocations_missing")), ("0.2", 0))
        # More transcripts than records: a lost block.
        self.run_of("a3")
        row = self.effort(issue(1, [planned(), two], [DOING]))["dev", "1", "execution"]
        self.assertEqual((row["eff_time"], self.counted("invocations_missing")), ("0.3", 0))
        self.transcript("a3", said(at("10:00"), issue_line()), "broken")
        row = self.effort(issue(1, [planned(), two], [DOING]))["dev", "1", "execution"]
        self.assertEqual({row[name] for name in names}, {""})
        self.assertEqual(self.counted("invocations_incomplete"), 1)

    def test_ac28_declared_work_alone_and_mixed_with_transcripts(self) -> None:
        declared = cycle(1, invocation("dev", 1, "complete", 45), transition("done", at("11:00")))
        mixed = cycle(2, invocation("dev", 2, "complete", 15), invocation("dev", 2, "complete"), transition("done", at("12:00")))
        self.run_of("q1", role="qa")
        row = self.effort(issue(1, [planned(), declared], [DOING]))["dev", "1", "execution"]
        self.assertEqual((row["source"], row["active_min"], row["tokens_total"], row["eff_time"], row["eff_cost"]),
                         ("declared", "45", "", "1.5", ""))
        self.run_of("a1", start="11:30", end="11:33")
        rows = self.effort(issue(1, [planned(), declared, mixed], [DOING]))
        row = rows["dev", "2", "execution"]
        self.assertEqual((row["source"], row["active_min"], row["tokens_total"]), ("transcript", "3", "100"))
        self.assertEqual((row["invocations"], row["invocations_by_main"], row["invocations_transcript"]), ("2", "1", "1"))
        first = rows["dev", "1", "execution"]
        # (45 + 15 declared + 3 measured) of 30 minutes.
        self.assertEqual((first["source"], first["eff_time"], first["eff_cost"], first["eff_tokens"]), ("declared", "2.1", "", ""))

    def test_ac29_nothing_measured_is_empty_and_never_zero(self) -> None:
        self.run_of("q1", role="qa")
        row = self.effort(issue(1, [planned(), self.DONE], [DOING]))["dev", "1", "execution"]
        self.assertEqual((row["source"], row["invocations_transcript"]), ("none", "0"))
        self.assertEqual({row[name] for name in (*TOKENS, "active_min", "cost_usd_eq", "eff_time", "eff_cost", "eff_tokens")}, {""})

    def test_ac23_the_key_is_unique_and_the_estimates_add_up(self) -> None:
        for number, (role, phase) in enumerate([("dev", "execute"), ("dev", "estimate"), ("qa", "execute"), ("other", "execute")] * 3):
            self.run_of(f"a{number}", start=f"1{number % 5}:00", end=f"1{number % 5}:01", role=role, phase=phase)

        rows = self.effort(issue(1, [planned(estimate("reviewer"), estimate("qa")), self.DONE], [DOING]))
        self.assertEqual(sorted(key[0] for key, row in rows.items() if row["estimate_min"]), ["dev", "qa", "reviewer"])


class OutputTests(TelemetryTestCase):
    SENTINEL = "zz-sentinel-zz"

    def files(self) -> dict[str, bytes]:
        return {path.name: path.read_bytes() for path in self.out.iterdir()}

    def test_ac30_files_are_private_sorted_and_byte_identical(self) -> None:
        for name in ("a1", "a2", "a3"):
            self.run_of(name, number=2)
            self.run_of(f"{name}x", start="09:00", number=1)

        self.transcript("z", said(at("10:00"), "x"))
        issues = (issue(1), issue(2))
        rows = self.measured(*issues)
        first = self.files()
        self.assertEqual([(r["issue_number"], r["started_at"][11:13]) for r in rows],
                         [("", "")] + [("1", "09")] * 3 + [("2", "10")] * 3)
        self.assertEqual({path.stat().st_mode & 0o777 for path in self.out.iterdir()}, {0o600})
        self.measure(*reversed(issues))
        self.assertEqual(self.files(), first)

    def test_ac30_nothing_is_replaced_when_the_runs_cannot_be_rendered(self) -> None:
        self.run_of("a1")
        self.measure(issue(1))
        before = self.files()

        with mock.patch.object(pm_telemetry, "_minutes", return_value=float("nan")):
            self.assertEqual(self.run_main(*self.telemetry_argv(issue(1))), 2)

        self.assertEqual((self.files(), self.stderr), (before, "error: role_effort.csv: invalid_value\n"))

    def test_ac31_no_text_of_the_transcripts_leaves_them(self) -> None:
        s = self.SENTINEL
        noise = {"cwd": s, "gitBranch": s, "organizationUuid": s, "sessionId": s, "uuid": s, s: {s: s}, "toolUseResult": s,
                 "requestId": s, "slug": s, "attributionAgent": s}
        config = copy.deepcopy(CONFIG)
        events = [
            said(at("10:00"), f"{issue_line()}\n{s}", **noise), said(at("10:01"), [{"type": "tool_result", "content": s}], **noise),
            reply(s, at("10:02"), model=s), follow_up(at("10:03"), f"{s}\n{issue_line()}\n{s}", **noise),
            {**reply("m2", at("10:04")), **noise}, said(s, s), reply(f"{s} x", s, (s, s, s, s), s), s, {"type": s, s: s},
        ]
        self.transcript(s, *events, role=s)
        self.transcript("b", said(at("10:00"), f"issue {s}#1 phase=execute"), said(at("10:00"), s), project=f"-{s}")
        self.measure(issue(1), config=config, projects=("-work", f"-{s}"))
        self.assert_no_sentinel()
        self.assertEqual(len(self.rows("invocations")), 3)

    def assert_no_sentinel(self) -> None:
        for text in (self.stdout, self.stderr, *(content.decode() for content in self.files().values())):
            self.assertNotIn("sentinel", text)
            self.assertNotIn(str(self.tmp), text)

            for part in (SESSION, "m-a1", "agent-", "toolu_"):
                self.assertNotIn(part, text)

    def test_ac31_an_internal_error_shows_its_type_only(self) -> None:
        self.run_of("a1")

        with mock.patch.object(pm_transcripts, "split_ms", side_effect=KeyError(self.SENTINEL)):
            self.assertEqual(self.run_main(*self.telemetry_argv(issue(1))), 3)

        self.assertEqual((self.stdout, self.stderr), ("", "error: internal: KeyError\n"))

    def test_ac32_the_summary_gives_counts_and_the_unit(self) -> None:
        self.run_of("a1")
        self.measure(issue(1))
        lines = self.stdout.splitlines()
        self.assertEqual(lines[-1], "cost_unit: API-equivalent USD")

        for text in lines[:-1]:
            self.assertRegex(text, r"^[a-z_.]+: [0-9]+( rows)?$")

        self.assertNotIn("bill", self.stdout)

    def test_ac33_a_session_without_the_line_adds_only_unlinked_rows(self) -> None:
        for name in ("a1", "a2"):
            self.transcript(name, said(at("10:00"), "benchmark task"), reply(f"m-{name}", at("10:01")), role="reviewer")

        self.assertEqual({row["link"] for row in self.measured()}, {"no_line"})
        self.assertEqual(self.rows("role_effort"), [])


class PreviousTests(TelemetryTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.issues = (issue(1, [planned(), cycle(1, invocation("dev", 1, "complete"), transition("done", at("11:00")))], [DOING]),)

    def keep(self, name: str = "previous.csv") -> object:
        """A copy of the last invocations.csv; its transcripts are then deleted."""
        path = self.write(name, (self.out / "invocations.csv").read_text(encoding="utf-8"))
        shutil.rmtree(self.tmp / "projects")
        (self.tmp / "projects/-work").mkdir(parents=True)

        return path

    def all_rows(self) -> list:
        return [self.rows(name) for name in ("invocations", "role_effort", "issues", "findings")]

    def test_ac36_rows_survive_their_transcripts(self) -> None:
        self.run_of("a1", tokens=(123, 456, 789, 12345))
        self.run_of("a2", start="10:07", end="10:08", phase="estimate")
        self.transcript("z", said(at("10:00"), "unlinked"))
        self.measure(*self.issues)
        rows = [row for row in self.rows("invocations") if row["link"] == "linked"]
        effort = self.rows("role_effort")
        previous = self.keep()

        for projects in (("-work",), ()):
            self.measure(*self.issues, previous=previous, projects=projects)
            self.assertEqual((self.rows("invocations"), self.rows("role_effort")), (rows, effort))
            self.assertEqual(self.counted("previous_rows_kept"), 2)

    def test_ac36_the_output_of_a_run_can_be_the_previous_file_of_the_next(self) -> None:
        self.run_of("a1")
        self.measure(*self.issues)
        self.keep()
        self.run_of("a2", start="10:10")

        for _ in range(2):
            self.measure(*self.issues, previous=self.out / "invocations.csv")
            self.assertEqual(len(self.rows("invocations")), 2)

    def test_ac36_a_fresh_row_replaces_its_match_and_kept_rows_keep_their_values(self) -> None:
        for name in ("a1", "a2"):
            self.run_of(name)

        self.run_of("a3", start="10:30", end="10:40")
        self.measure(*self.issues)
        previous = self.keep()
        self.run_of("a1", end="10:20")
        self.measure(*self.issues, previous=previous, extra=("--idle-cap-seconds", "600"))
        # Two earlier rows shared the key and the start of the fresh one.
        self.assertEqual([(r["started_at"][11:16], r["ended_at"][11:16], r["idle_min"], r["idle_cap_s"]) for r in self.rows("invocations")],
                         [("10:00", "10:20", "20", "600"), ("10:30", "10:40", "10", "300")])

    def test_ac36_the_key_tells_role_phase_issue_and_start_apart(self) -> None:
        self.run_of("a1")
        self.measure(*self.issues, issue(2))
        previous = self.keep()
        self.run_of("a1", role="qa")
        self.run_of("a2", phase="estimate")
        self.run_of("a3", number=2)
        self.transcript("a4", said("2026-01-05T10:00:00.001Z", issue_line()))
        self.measure(*self.issues, issue(2), previous=previous)
        self.assertEqual((len(self.rows("invocations")), self.counted("previous_rows_kept")), (5, 1))

    def test_ac36_cycle_and_link_are_derived_again(self) -> None:
        self.run_of("a1")
        self.measure()
        self.assertEqual(self.rows("invocations")[0]["link"], "issue_not_loaded")
        previous = self.keep()
        self.measure(*self.issues, previous=previous)
        (row,) = self.rows("invocations")
        self.assertEqual((row["link"], row["cycle"]), ("linked", "1"))
        self.assertEqual(self.rows("role_effort")[0]["eff_time"], "0.1")
        self.measure(issue(1, [cycle(1, transition("done", at("09:59")))]), previous=previous)
        self.assertEqual(self.rows("invocations")[0]["cycle"], "")

    def test_ac36_a_copy_found_later_does_not_keep_its_earlier_row(self) -> None:
        events = (said(at("10:00"), issue_line()), reply("m1", at("10:03")))
        self.transcript("a1", *events, role="qa", project="-two")
        self.measure(*self.issues, projects=("-two",))
        previous = self.write("previous.csv", (self.out / "invocations.csv").read_text(encoding="utf-8"))
        self.transcript("a1", *events, project="-one")
        self.measure(*self.issues, projects=("-one", "-two"), previous=previous)
        self.assertEqual([row["role"] for row in self.rows("invocations")], ["dev"])
        self.assertEqual(self.counted("previous_rows_kept"), 0)

    def test_ac36_an_unlinked_copy_never_drops_the_measured_row(self) -> None:
        self.transcript("a1", said(at("10:00"), issue_line()), reply("m1", at("10:03")))
        self.measure(*self.issues)
        linked, effort = self.rows("invocations"), self.rows("role_effort")
        previous = self.write("previous.csv", (self.out / "invocations.csv").read_text(encoding="utf-8"))
        self.transcript("a0", said(at("10:00"), "forked"), reply("m1", at("10:03")))
        self.measure(*self.issues, previous=previous)
        self.assertEqual((self.rows("invocations"), self.rows("role_effort")), (linked, effort))

        # Once its transcript is gone, the kept row stays and the copy counts as an unlinked one.
        (self.tmp / f"projects/-work/{SESSION}/subagents/agent-a1.jsonl").unlink()
        self.measure(*self.issues, previous=previous)
        self.assertEqual([row["link"] for row in self.rows("invocations")], ["no_line", "linked"])
        self.assertEqual((self.rows("invocations")[1:], self.rows("role_effort")), (linked, effort))

    def test_an_earlier_file_is_read_and_written_again_as_before(self) -> None:
        """AC12 of issue #104: the header is frozen, so decision record 0007 (point 7) needs no reader."""
        self.assertEqual(",".join(pm_runs.NAMES) + "\n", OLD_INVOCATIONS[0])
        previous = self.write("previous.csv", "".join(OLD_INVOCATIONS))
        (self.tmp / "projects/-work").mkdir(parents=True)

        for projects in (("-work",), ()):
            self.measure(*self.issues, previous=previous, projects=projects)
            self.assertEqual((self.out / "invocations.csv").read_text(encoding="utf-8"), OLD_INVOCATIONS[0] + "".join(OLD_INVOCATIONS[2:]))

        rows = {(row["role"], row["phase"]): row for row in self.rows("role_effort")}
        self.assertEqual([(key, row["active_min"], row["cost_usd_eq"], row["eff_time"], row["checks_run"], row["checks_blocked"])
                          for key, row in rows.items()],
                         [(("dev", "execution"), "3", "0.016026", "0.1", "1", "0"), (("qa", "estimation"), "0", "0.000598", "", "", "")])

        # The same transcripts give the same file as d47b6fa did, the unlinked row included.
        self.run_of("a1", tokens=(123, 456, 789, 12345))
        self.run_of("a2", start="10:07", end="10:20", role="qa", phase="estimate")
        self.run_of("a3", start="10:30", end="10:31", number=2, model="claude-unknown-9")
        self.transcript("z", said(at("10:00"), "unlinked"), reply("m9", at("10:01")))
        self.measure(*self.issues)
        self.assertEqual((self.out / "invocations.csv").read_text(encoding="utf-8"), "".join(OLD_INVOCATIONS))

    def test_ac37_invalid_files_are_refused(self) -> None:
        self.run_of("a1")
        self.measure(*self.issues)
        valid = self.keep().read_text(encoding="utf-8")
        shutil.rmtree(self.out)
        head, row = valid.splitlines()
        record = dict(zip(head.split(","), row.split(",")))

        def changed(**cells: str) -> str:
            return f"{head}\n{','.join({**record, **cells}.values())}\n"

        cases = {
            "previous: invalid_header_or_row": ["", "a,b\n", head.replace("role", "rule") + "\n", f"{head}\n{row},1\n", f"{head},x\n",
                                                f"{head}\n{'x' * 200_000}\n"],
            "previous: row 1: invalid_value": [
                changed(role="zz-sentinel"), changed(link="zz"), changed(phase="run"), changed(repo_alias="=p"),
                changed(repo_alias=""), changed(issue_number=""), changed(issue_number="0"), changed(phase=""),
                changed(issue_number="-1"), changed(tokens_total="5"), changed(tokens_input="-10", tokens_total="80"),
                changed(tokens_input="10.0"), changed(tokens_input=""), changed(active_min="3.0"), changed(active_min="nan"),
                changed(active_min="1e400"), changed(active_min="-1"), changed(incomplete="False"), changed(tool="codex"),
                changed(started_at=at("10:00")), changed(started_at="2026-13-05T10:00:00.000Z"),
                changed(ended_at="2026-01-05T10:03:00.000Z"), changed(ended_at="2026-13-05T10:03:00Z"), changed(toolkit_sha="zz"),
                changed(models="1_0"), changed(cost_usd_eq="inf"), changed(model_id="=x"), changed(price_table_version=""),
            ],
            "previous: unconfigured_alias": [changed(repo_alias="p7")],
            "previous: unknown_model": [changed(model_id="zz-sentinel")],
            "previous: unknown_price_table_version": [changed(price_table_version="zz-sentinel")],
        }

        for category, texts in cases.items():
            for text in texts:
                with self.subTest(category=category, text=text[-80:]):
                    path = self.write("bad.csv", text)
                    self.assert_refused(self.run_main(*self.telemetry_argv(*self.issues, previous=path)), f"error: {category}\n")
                    self.assertNotIn("sentinel", self.stderr)

        (self.tmp / "bad.csv").write_bytes(b"\xff")
        self.assert_refused(self.run_main(*self.telemetry_argv(*self.issues, previous=self.tmp / "bad.csv")), "previous: invalid_text")

    def test_ac37_unsafe_paths_are_refused(self) -> None:
        self.run_of("a1")
        self.measure(*self.issues)
        previous = self.keep()
        shutil.rmtree(self.out)
        (self.tmp / "link.csv").symlink_to(previous)
        (self.tmp / "repo/.git").mkdir(parents=True)
        self.write("repo/previous.csv", previous.read_text(encoding="utf-8"))
        cases = {"link.csv": "missing_unreadable_or_link", "absent.csv": "missing_unreadable_or_link",
                 "local": "missing_unreadable_or_link", "repo/previous.csv": "inside_git_repository"}

        for name, category in cases.items():
            with self.subTest(name=name):
                argv = self.telemetry_argv(*self.issues, previous=self.tmp / name)
                self.assert_refused(self.run_main(*argv), f"error: previous: {category}\n")

    def test_ac37_rows_of_a_newly_skipped_issue_are_dropped_and_counted(self) -> None:
        self.run_of("a1")
        self.run_of("a2", number=2)
        self.measure(*self.issues, issue(2))
        previous = self.keep()
        config = copy.deepcopy(CONFIG)
        config["repos"][REPO]["skip_issues"] = [2]
        self.measure(*self.issues, config=config, previous=previous)
        self.assertEqual([row["issue_number"] for row in self.rows("invocations")], ["1"])
        self.assertEqual((self.counted("previous_rows_kept"), self.counted("previous_rows_skipped_issue")), (1, 1))


if __name__ == "__main__":
    unittest.main()
