"""Tests for the transcript reader (benchmark/bench/transcripts.py, issue #90 AC6, AC7 and AC12), with the
synthetic fixture of issue #76 and other synthetic files generated in temporary directories."""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from benchmark_support import BENCH_DIR

sys.path.insert(0, str(BENCH_DIR))

from bench import transcripts  # noqa: E402
from bench.transcripts import (  # noqa: E402
    Event,
    TimeSplit,
    TokenCounts,
    active_ms,
    parse_timestamp_ms,
    read_session,
    read_subagent_role,
    read_transcript,
    split_ms,
)

MARKER = "FREE-TEXT-MUST-NOT-LEAK"
SESSION = "11111111-2222-3333-4444-555555555555"
# Issue #76, section 7: every value is synthetic.
FIXTURE_META = {"agentType": "reviewer", "toolUseId": "toolu_00000000000000000000001", "spawnDepth": 1, "finished": True}
FIXTURE = """\
{"type":"user","isSidechain":true,"timestamp":"2026-01-10T10:00:00.000Z","message":{"role":"user","content":"issue sample#1 phase=execute\\nSYNTHETIC"}}
{"type":"assistant","isSidechain":true,"timestamp":"2026-01-10T10:00:20.000Z","message":{"id":"msg_01","model":"claude-opus-5-5","role":"assistant","content":[{"type":"thinking"}],"usage":{"input_tokens":10,"output_tokens":200,"cache_creation_input_tokens":5000,"cache_read_input_tokens":0}}}
{"type":"assistant","isSidechain":true,"timestamp":"2026-01-10T10:00:21.000Z","message":{"id":"msg_01","model":"claude-opus-5-5","role":"assistant","content":[{"type":"tool_use","id":"toolu_a","name":"Bash"}],"usage":{"input_tokens":10,"output_tokens":200,"cache_creation_input_tokens":5000,"cache_read_input_tokens":0}}}
{"type":"user","isSidechain":true,"timestamp":"2026-01-10T10:02:21.000Z","permissionDecision":{"source":"user_temporary","decision":"accept"},"message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"toolu_a"}]}}
{"type":"assistant","isSidechain":true,"timestamp":"2026-01-10T10:02:40.000Z","message":{"id":"msg_02","model":"claude-opus-5-5","role":"assistant","content":[{"type":"tool_use","id":"toolu_b","name":"Read"}],"usage":{"input_tokens":5,"output_tokens":80,"cache_creation_input_tokens":300,"cache_read_input_tokens":5000}}}
{"type":"user","isSidechain":true,"timestamp":"2026-01-10T10:02:41.000Z","permissionDecision":{"source":"config","decision":"accept"},"message":{"role":"user","content":[{"type":"tool_result","tool_use_id":"toolu_b"}]}}
{"type":"assistant","isSidechain":true,"timestamp":"2026-01-10T10:03:00.000Z","message":{"id":"msg_03","model":"claude-opus-5-5","role":"assistant","content":[{"type":"text"}],"usage":{"input_tokens":5,"output_tokens":150,"cache_creation_input_tokens":0,"cache_read_input_tokens":5300}}}
{"type":"user","isSidechain":true,"timestamp":"2026-01-10T11:00:00.000Z","message":{"role":"user","content":"SYNTHETIC follow-up"}}
{"type":"assistant","isSidechain":true,"timestamp":"2026-01-10T11:00:30.000Z","message":{"id":"msg_04","model":"claude-opus-5-5","role":"assistant","content":[{"type":"text"}],"usage":{"input_tokens":5,"output_tokens":50,"cache_creation_input_tokens":0,"cache_read_input_tokens":5300}}}
"""


def assistant(message_id: str, second: int, **usage: object) -> dict:
    return {"type": "assistant", "timestamp": f"2026-01-10T10:00:{second:02d}Z", "cwd": MARKER, "gitBranch": MARKER,
            "message": {"id": message_id, "model": "claude-test-1", "content": [{"type": "text", "text": MARKER}],
                        "usage": usage}}


class TranscriptTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="bench-transcripts-")).resolve()
        self.addCleanup(shutil.rmtree, self.tmp, True)
        self.projects = self.tmp / "home" / ".claude" / "projects"
        self.project = self.projects / "-work"
        self.subagents = self.project / SESSION / "subagents"
        self.subagents.mkdir(parents=True)

    def write_lines(self, path: Path, *events: object, final_newline: bool = True) -> Path:
        text = "\n".join(event if isinstance(event, str) else json.dumps(event) for event in events)
        path.write_text(text + ("\n" if final_newline else ""), encoding="utf-8")

        return path

    def write_fixture(self) -> None:
        (self.subagents / "agent-a0000000000000001.meta.json").write_text(json.dumps(FIXTURE_META))
        (self.subagents / "agent-a0000000000000001.jsonl").write_text(FIXTURE)
        self.write_lines(self.project / f"{SESSION}.jsonl", assistant("msg_main", 1, input_tokens=1))


class Issue76FixtureTests(TranscriptTestCase):
    def test_ac6_tokens_are_deduplicated_by_message_id(self) -> None:
        self.write_fixture()

        session = read_session(self.projects, SESSION)

        self.assertEqual(len(session.subagents), 1)
        subagent = session.subagents[0]
        self.assertEqual((subagent.role, subagent.problems), ("reviewer", ()))
        self.assertEqual(len(subagent.transcript.messages), 4)
        self.assertEqual(subagent.transcript.tokens(), TokenCounts(input=25, output=480, cache_creation=5300, cache_read=15600))
        self.assertEqual({m.model for m in subagent.transcript.messages}, {"claude-opus-5-5"})
        self.assertEqual(subagent.transcript.problems, ())

    def test_ac7_active_time_leaves_out_human_approval_and_idle_intervals(self) -> None:
        self.write_fixture()
        transcript = read_session(self.projects, SESSION).subagents[0].transcript

        self.assertEqual(active_ms(transcript.events), 90_000)
        self.assertEqual(active_ms(transcript.events, idle_cap_ms=3_420_000), 90_000 + 3_420_000)
        self.assertEqual(active_ms(transcript.events, idle_cap_ms=19_999), 90_000 - 20_000 - 30_000)

    def test_human_wait_marks_can_be_ignored(self) -> None:
        self.write_fixture()
        events = read_session(self.projects, SESSION).subagents[0].transcript.events

        self.assertEqual(active_ms(events, honor_human_wait=False), 90_000 + 120_000)
        self.assertEqual(active_ms(events, honor_human_wait=True), 90_000)

    def test_ac7_interval_equal_to_the_cap_counts_and_one_longer_does_not(self) -> None:
        events = [Event(0), Event(300_000), Event(600_001)]

        self.assertEqual(active_ms(events), 300_000)
        self.assertEqual(active_ms([]), 0)
        self.assertEqual(active_ms([Event(5)]), 0)
        self.assertEqual(active_ms([Event(10), Event(0)]), 10)

    def test_main_transcript_is_read_and_unknown_session_is_missing(self) -> None:
        self.write_fixture()

        self.assertEqual(read_session(self.projects, SESSION).main.tokens(), TokenCounts(input=1))
        self.assertEqual(read_session(self.projects, "99999999-2222-3333-4444-555555555555").main.problems, ("missing",))
        self.assertEqual(read_session(self.projects, "../escape").main.problems, ("missing",))
        self.assertEqual(read_session(self.tmp / "absent", SESSION).main.problems, ("missing",))


class ReaderTests(TranscriptTestCase):
    def test_only_numbers_ids_and_models_are_kept(self) -> None:
        path = self.write_lines(self.tmp / "t.jsonl", assistant("m1", 1, input_tokens=3, output_tokens=4),
                                {"type": "user", "timestamp": "2026-01-10T10:00:02Z", "toolUseResult": {MARKER: MARKER},
                                 "message": {"content": MARKER}})

        transcript = read_transcript(path, self.tmp)

        self.assertNotIn(MARKER, repr(transcript))
        self.assertEqual(transcript.tokens(), TokenCounts(input=3, output=4))
        self.assertEqual(len(transcript.events), 2)

    def test_cache_creation_sums_the_5m_and_1h_writes_when_the_total_is_absent(self) -> None:
        path = self.write_lines(self.tmp / "t.jsonl",
                                assistant("m1", 1, cache_creation={"ephemeral_5m_input_tokens": 7, "ephemeral_1h_input_tokens": 5}),
                                assistant("m2", 2, cache_creation_input_tokens=11, cache_creation={"ephemeral_5m_input_tokens": 99}))

        self.assertEqual(read_transcript(path, self.tmp).tokens().cache_creation, 12 + 11)

    def test_invalid_counts_models_and_ids_are_ignored(self) -> None:
        path = self.write_lines(
            self.tmp / "t.jsonl",
            assistant("m1", 1, input_tokens=7, output_tokens=True, cache_read_input_tokens=1.5),
            assistant(MARKER + " with spaces", 2, input_tokens=100),
            {"type": "assistant", "message": {"id": "m3", "model": MARKER + " x", "usage": {"input_tokens": 2}}},
        )

        transcript = read_transcript(path, self.tmp)

        self.assertEqual(transcript.tokens(), TokenCounts(input=7 + 2))
        self.assertEqual([m.model for m in transcript.messages], ["claude-test-1", None])
        self.assertEqual(transcript.problems, ())

    def test_token_counts_out_of_range_make_the_line_malformed(self) -> None:
        # F11: a 400-digit count would overflow the cost; the line's counts are not used.
        path = self.write_lines(
            self.tmp / "t.jsonl",
            '{"type": "assistant", "message": {"id": "m1", "model": "claude-test-1", "usage": {"input_tokens": 1' + "0" * 399 + "}}}",
            assistant("m2", 2, output_tokens=-5),
            assistant("m3", 3, cache_creation={"ephemeral_5m_input_tokens": 10**12 + 1}),
            assistant("m4", 4, input_tokens=10**12, output_tokens=4),
        )

        transcript = read_transcript(path, self.tmp)

        self.assertEqual(transcript.problems, ("malformed",))
        self.assertEqual([m.message_id for m in transcript.messages], ["m4"])
        self.assertEqual(transcript.tokens(), TokenCounts(input=10**12, output=4))

    def test_ac12_malformed_and_truncated_lines_are_skipped_and_recorded(self) -> None:
        path = self.write_lines(self.tmp / "t.jsonl", "not json", "[1, 2]", assistant("m1", 1, input_tokens=3),
                                '{"type": "assistant", "message": {"id": "m2"', final_newline=False)

        transcript = read_transcript(path, self.tmp)

        self.assertEqual(transcript.problems, ("malformed", "truncated"))
        self.assertTrue(transcript.readable)
        self.assertEqual(transcript.tokens(), TokenCounts(input=3))

    def test_deeply_nested_and_huge_number_lines_are_malformed_not_fatal(self) -> None:
        # F1: a RecursionError (nesting) and a ValueError (digits over the interpreter's limit) are line errors.
        hostile = ["[" * 200_000, '{"type": "assistant", "n": ' + "9" * 5000 + "}"]
        path = self.write_lines(self.tmp / "t.jsonl", *hostile, assistant("m1", 1, input_tokens=3))

        transcript = read_transcript(path, self.tmp)

        self.assertIn("malformed", transcript.problems)
        self.assertEqual(transcript.tokens(), TokenCounts(input=3))

        for index, text in enumerate(hostile):
            meta = self.tmp / f"agent-h{index}.meta.json"
            meta.write_text(text)

            self.assertEqual(read_subagent_role(meta, self.tmp), ("other", "meta_missing"))

    def test_oversized_lines_are_skipped_to_their_newline(self) -> None:
        path = self.write_lines(self.tmp / "t.jsonl", assistant("m1", 1, input_tokens=3), "x" * 2000,
                                assistant("m2", 2, output_tokens=4), "y" * 1200, final_newline=False)

        with mock.patch.object(transcripts, "MAX_LINE_BYTES", 400):
            transcript = read_transcript(path, self.tmp)

        self.assertEqual(transcript.problems, ("malformed",))
        self.assertEqual(transcript.tokens(), TokenCounts(input=3, output=4))

    def test_ac12_links_special_files_and_paths_outside_the_root_are_not_read(self) -> None:
        real = self.write_lines(self.tmp / "real.jsonl", assistant("m1", 1, input_tokens=3))
        link = self.tmp / "link.jsonl"
        link.symlink_to(real)
        fifo = self.tmp / "fifo.jsonl"
        os.mkfifo(fifo)
        outside = self.tmp.parent / f"{self.tmp.name}-outside.jsonl"
        self.write_lines(outside, assistant("m1", 1, input_tokens=3))
        self.addCleanup(outside.unlink)

        cases = {
            "symlink": read_transcript(link, self.tmp),
            "not_regular": read_transcript(fifo, self.tmp),
            "missing": read_transcript(self.tmp / "absent.jsonl", self.tmp),
            "outside_root": read_transcript(outside, self.tmp / "home"),
        }

        for problem, transcript in cases.items():
            with self.subTest(problem=problem):
                self.assertEqual(transcript.problems, (problem,))
                self.assertFalse(transcript.readable)
                self.assertEqual(transcript.messages, ())

        self.assertEqual(read_transcript(self.tmp, self.tmp).problems, ("not_regular",))

    def test_ac12_linked_directories_are_not_followed(self) -> None:
        self.write_fixture()
        elsewhere = self.tmp / "elsewhere"
        shutil.move(str(self.project), elsewhere)
        self.project.symlink_to(elsewhere)

        self.assertEqual(read_session(self.projects, SESSION).main.problems, ("missing",))

        linked_projects = self.tmp / "linked-projects"
        linked_projects.symlink_to(self.projects)

        self.assertEqual(read_session(linked_projects, SESSION).main.problems, ("outside_root",))

    def test_ac12_missing_or_invalid_subagent_meta_gives_other_and_is_recorded(self) -> None:
        self.write_fixture()
        (self.subagents / "agent-a0000000000000001.meta.json").unlink()
        self.write_lines(self.subagents / "agent-b2.jsonl", assistant("m9", 1, input_tokens=4))
        (self.subagents / "agent-b2.meta.json").write_text("{not json")

        subagents = read_session(self.projects, SESSION).subagents

        self.assertEqual([(s.role, s.problems) for s in subagents], [("other", ("meta_missing",)), ("other", ("meta_missing",))])
        self.assertEqual(subagents[0].transcript.tokens().output, 480)

    def test_subagent_role_outside_the_taxonomy_is_other(self) -> None:
        for agent_type in ("general-purpose", "plugin:reviewer", None, MARKER):
            with self.subTest(agent_type=agent_type):
                meta = self.tmp / "agent-x.meta.json"
                meta.write_text(json.dumps({"agentType": agent_type, "description": MARKER}))

                self.assertEqual(read_subagent_role(meta, self.tmp), ("other", None))

    def test_timestamps(self) -> None:
        self.assertEqual(parse_timestamp_ms("1970-01-01T00:00:01.5Z"), 1500)
        self.assertEqual(parse_timestamp_ms("1970-01-01T01:00:00+01:00"), 0)
        self.assertEqual(parse_timestamp_ms("1970-01-01T00:00:00.123456Z"), 123)

        for value in ("1970-01-01T00:00:00", "1970-13-01T00:00:00Z", "yesterday", None, 5):
            self.assertIsNone(parse_timestamp_ms(value), value)


class OpeningTests(TranscriptTestCase):
    """The opt-in segments of issue #83."""

    OPENING = re.compile(r"open ([a-z]+)")

    def read(self, *events: object, **kwargs: object) -> transcripts.Transcript:
        return read_transcript(self.write_lines(self.tmp / "t.jsonl", *events), self.tmp, **kwargs)

    def user(self, content: object, second: int = 0, **fields: object) -> dict:
        return {"type": "user", "timestamp": f"2026-01-10T10:00:{second:02d}Z", "message": {"content": content}, **fields}

    def follow_up(self, content: object, second: int = 0) -> dict:
        return self.user(content, second, isMeta=True, origin={"kind": "coordinator"})

    def test_ac33_without_a_pattern_content_is_not_read(self) -> None:
        events = (self.user("open first"), assistant("m1", 1, input_tokens=1), self.follow_up("open second", 2))

        plain = self.read(*events)

        self.assertEqual(plain.openings, ())
        self.assertEqual({item.segment for item in (*plain.messages, *plain.events)}, {0})

        with mock.patch.object(transcripts, "_opening", side_effect=AssertionError):
            self.assertEqual(self.read(*events), plain)

    def test_segments_start_at_each_opening_line(self) -> None:
        found = self.read(assistant("m0", 1), self.user(f"open first\n{MARKER}", 2), assistant("m1", 3),
                          self.follow_up(f"{MARKER}:\nopen second\n{MARKER}", 4), assistant("m2", 5), assistant("m0", 6),
                          opening=self.OPENING)

        self.assertEqual(found.openings, (("first",), ("second",)))
        self.assertEqual({message.message_id: message.segment for message in found.messages}, {"m0": 0, "m1": 1, "m2": 2})
        self.assertEqual([event.segment for event in found.events], [0, 1, 1, 2, 2, 2])
        self.assertNotIn(MARKER, repr(found))

    def test_the_first_message_counts_by_its_first_line_only(self) -> None:
        for first in (f"{MARKER}\nopen first", [{"type": "text", "text": "open first"}], None):
            found = self.read(self.user(first), self.user("open later"), opening=self.OPENING)
            self.assertEqual(found.openings, ())

    def test_a_skipped_line_may_have_been_the_first_message(self) -> None:
        for skipped in ("not json", "[1]"):
            found = self.read(skipped, self.user("open later"), self.follow_up("open second", 1), opening=self.OPENING)
            self.assertEqual(found.openings, (("second",),))

        # A line of an assistant is never the first message, also when its counts are refused.
        found = self.read(assistant("m1", 1, input_tokens=-1), self.user("open first"), opening=self.OPENING)
        self.assertEqual((found.openings, found.problems), ((("first",),), ("malformed",)))

    def test_a_larger_file_is_not_read(self) -> None:
        path = self.write_lines(self.tmp / "t.jsonl", assistant("m1", 1, input_tokens=1))
        size = path.stat().st_size

        self.assertEqual(read_transcript(path, self.tmp, max_bytes=size - 1), transcripts.Transcript(problems=("too_large",)))
        self.assertFalse(transcripts.Transcript(problems=("too_large",)).readable)
        self.assertEqual(len(read_transcript(path, self.tmp, max_bytes=size).messages), 1)

    def test_gaps_count_the_lines_that_lost_a_time_or_an_id(self) -> None:
        found = self.read({"type": "user"}, {"type": "assistant", "timestamp": "x"}, assistant("not an id", 1, input_tokens=1),
                          {"type": "summary"}, assistant("m1", 2, input_tokens=1), self.user("x"))

        self.assertEqual((found.gaps, found.problems), (3, ()))

    def test_every_interval_is_active_human_wait_or_idle(self) -> None:
        events = [Event(0), Event(10), Event(40), Event(45, True), Event(145, True), Event(146)]

        self.assertEqual(split_ms(events, 20), TimeSplit(active=11, human_wait=105, idle=30))
        self.assertEqual(split_ms(events, 20, honor_human_wait=False), TimeSplit(active=16, human_wait=0, idle=130))
        self.assertEqual(split_ms([], 20), TimeSplit())


if __name__ == "__main__":
    unittest.main()
