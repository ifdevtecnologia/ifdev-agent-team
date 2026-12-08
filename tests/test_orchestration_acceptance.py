"""Acceptance tests for issue #141 (decision record 0011, slice S1), written by QA from the acceptance criteria.

They check what installs, not only the sources: the generated dist/ agents carry the Dev's addendum and the Monitor
tool in the right place and nowhere else, the waiting intervals of every target respect the 60-second floor, core/
holds no tool command, each delivery result has a board status and a record verdict, and no installed text still
lets the main agent write a task file.
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None

REPO_ROOT = Path(__file__).resolve().parent.parent
CORE = REPO_ROOT / "core"
DIST = REPO_ROOT / "dist"
TARGETS = ("claude", "codex")
# The files of core/ that hold text an agent reads; any other suffix fails the neutrality test until added here.
TEXT_SUFFIXES = {".md", ".yaml", ".yml", ".toml", ".txt"}
# The results the delivery skill's report may give (AC12, AC16, AC19, design brief item 5).
DELIVERY_RESULTS = ("green", "no checks", "checks not registered", "partial", "proposal", "blocked")


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def flat(text: str) -> str:
    return " ".join(text.split())


def addendum(target: str) -> str:
    return read(REPO_ROOT / f"targets/{target}/agents/dev.md").strip()


def codex_instructions(role: str) -> str:
    text = read(DIST / f"codex/agents/{role}.toml")
    if tomllib is None:
        return text
    return tomllib.loads(text)["developer_instructions"]


def generated_agents() -> dict[str, str]:
    """{target/role: agent text as the tool reads it} for every generated agent."""
    agents = {f"claude/{path.stem}": read(path) for path in sorted((DIST / "claude/agents").glob("*.md"))}
    agents.update({f"codex/{path.stem}": codex_instructions(path.stem) for path in sorted((DIST / "codex/agents").glob("*.toml"))})
    return agents


class GeneratedDevAgentAcceptanceTests(unittest.TestCase):
    """AC11, AC15, AC48: the tool-specific way of following checks reaches only the installed `dev`."""

    def test_ac11_each_generated_dev_carries_its_whole_addendum_between_the_body_and_the_footer(self) -> None:
        for target in TARGETS:
            with self.subTest(target=target):
                text = read(DIST / "claude/agents/dev.md") if target == "claude" else codex_instructions("dev")
                footer = read(REPO_ROOT / f"targets/{target}/agent-footer.md").strip()
                extra = addendum(target)
                self.assertEqual(text.count(extra), 1, "the addendum must appear once, unchanged")
                self.assertLess(text.index("## Output"), text.index(extra))
                self.assertLess(text.index(extra), text.rindex(footer))
                self.assertTrue(text.rstrip().endswith(footer))

    def test_ac11_no_other_generated_agent_gets_the_addendum_the_monitor_tool_or_a_check_command(self) -> None:
        for name, text in generated_agents().items():
            if name.endswith("/dev"):
                continue
            with self.subTest(agent=name):
                self.assertNotIn("gh pr checks", text)
                self.assertNotIn("Monitor", text)
                self.assertNotIn("autofix: not available", text)

    def test_ac11_only_the_claude_dev_lists_the_monitor_tool_and_read_only_agents_keep_their_tools(self) -> None:
        for path in sorted((DIST / "claude/agents").glob("*.md")):
            tools = re.search(r"^tools: (.*)$", read(path), re.M).group(1)
            disallowed = re.search(r"^disallowedTools: (.*)$", read(path), re.M)
            with self.subTest(agent=path.stem):
                if path.stem == "dev":
                    self.assertEqual(tools, "Read, Glob, Grep, Bash, Write, Edit, Monitor")
                elif disallowed:
                    self.assertEqual(tools, "Read, Glob, Grep, Bash")
                    self.assertEqual(disallowed.group(1), "Write, Edit")
                else:
                    self.assertEqual(tools, "Read, Glob, Grep, Bash, Write, Edit")

    @unittest.skipIf(tomllib is None, "needs tomllib (Python 3.11+)")
    def test_ac48_the_generated_codex_dev_is_valid_toml_with_only_the_keys_codex_reads(self) -> None:
        data = tomllib.loads(read(DIST / "codex/agents/dev.toml"))
        self.assertEqual(set(data), {"name", "description", "developer_instructions"})
        self.assertEqual(data["name"], "dev")
        self.assertNotIn("Monitor", data["developer_instructions"])

    def test_ac15_each_target_reports_the_autofix_line_in_the_agreed_format(self) -> None:
        for target in TARGETS:
            with self.subTest(target=target):
                lines = re.findall(r"`autofix: [^`]*`", addendum(target))
                self.assertEqual(len(lines), 1)
                self.assertRegex(lines[0], r"^`autofix: not available \([^()]+\)`$")


class WaitingIntervalAcceptanceTests(unittest.TestCase):
    """AC11 (revised): no status query comes less than 60 s after the previous one, `--watch` uses at least 60 s,
    in every target."""

    def target_texts(self) -> dict[str, str]:
        paths = sorted((REPO_ROOT / "targets").rglob("*.md"))
        return {path.relative_to(REPO_ROOT).as_posix(): read(path) for path in paths}

    def test_ac11_every_watch_interval_in_the_targets_is_at_least_60_seconds(self) -> None:
        found = 0
        for rel, text in self.target_texts().items():
            for match in re.finditer(r"--watch(?P<rest>[^`\n]*)`", text):
                found += 1
                interval = re.search(r"--interval (\d+)", match.group("rest"))
                with self.subTest(file=rel, command=match.group(0)):
                    self.assertIsNotNone(interval, "a --watch without --interval uses gh's 10-second default")
                    self.assertGreaterEqual(int(interval.group(1)), 60)
        self.assertGreaterEqual(found, 2, "each target follows the checks with --watch")

    def test_ac11_every_polling_period_in_the_targets_and_the_skill_is_at_least_60_seconds(self) -> None:
        texts = dict(self.target_texts())
        texts["core/skills/delivery/SKILL.md"] = read(CORE / "skills/delivery/SKILL.md")
        for rel, text in texts.items():
            for match in re.finditer(r"(?:every|each) (\d+) seconds|(\d+) seconds apart", text):
                seconds = int(match.group(1) or match.group(2))
                with self.subTest(file=rel, phrase=match.group(0)):
                    self.assertGreaterEqual(seconds, 60)


class ToolNeutralCoreAcceptanceTests(unittest.TestCase):
    def test_ac48_core_names_no_pull_request_command_wait_tool_or_spawn_call(self) -> None:
        pattern = re.compile(r"gh pr |--watch|--interval|\bMonitor\b|spawn_agent|\bsleep \d")
        for path in sorted(CORE.rglob("*")):
            if not path.is_file():
                continue

            rel = path.relative_to(REPO_ROOT).as_posix()
            self.assertIn(path.suffix, TEXT_SUFFIXES, f"{rel}: unknown suffix, add it to TEXT_SUFFIXES if it is text")
            text = read(path)
            for match in pattern.finditer(text):
                with self.subTest(file=rel, token=match.group(0)):
                    self.fail("tool commands live in targets/<tool>/, never in core/")


class DeliveryResultAcceptanceTests(unittest.TestCase):
    """AC12, AC14, AC16, AC19: every result the delivery may report has one board status, or a continuation."""

    def setUp(self) -> None:
        workflow = flat(read(CORE / "rules/git-workflow.md"))
        bullet = re.search(r"During a delivery the item stays in Testing\.(.*?)(?= - | #+ |$)", workflow)
        self.assertIsNotNone(bullet, "git-workflow maps each delivery result to a board status")
        self.sentences = [sentence.strip() for sentence in re.split(r"(?<=\.) ", bullet.group(1)) if sentence.strip()]

    def sentence_for(self, status: str) -> str:
        matches = [sentence for sentence in self.sentences if re.search(status, sentence)]
        self.assertEqual(len(matches), 1, f"exactly one sentence maps results to {status}: {self.sentences}")
        return matches[0]

    def test_ac12_green_and_no_checks_move_the_verified_item_to_to_homologation(self) -> None:
        sentence = self.sentence_for(r"moves it to To Homologation")
        self.assertIn("With QA verified", sentence)
        for result in ("`green`", "`no checks`"):
            with self.subTest(result=result):
                self.assertIn(result, sentence)

    def test_ac14_ac16_ac19_every_reached_limit_and_a_non_trivial_failure_send_the_item_back_to_doing(self) -> None:
        sentence = self.sentence_for(r"back to Doing")
        for case in ("Reaching any limit", "the fix-attempt limit", "a failure from the change that is not trivial",
                     "checks registered but still pending or queued after 60 minutes"):
            with self.subTest(case=case):
                self.assertIn(case, sentence)

    def test_ac17_results_that_need_the_user_keep_the_item_in_testing(self) -> None:
        sentence = self.sentence_for(r"keep it in Testing")
        for case in ("`blocked`", "`proposal`", "a failure that does not come from the change",
                     "`partial` because checks did not register again or cannot be waited for", "takes them to the user"):
            with self.subTest(case=case):
                self.assertIn(case, sentence)

    def test_ac12_each_result_named_in_a_single_status_sentence_has_exactly_one_status(self) -> None:
        # `partial` has a status per reason (Doing for a limit, Testing otherwise), and `checks not registered` leads to a
        # continuation in the instructions, not to a board status, so both are left out here.
        statuses = (r"moves it to To Homologation", r"back to Doing", r"keep it in Testing")
        for result in ("`green`", "`no checks`", "`blocked`", "`proposal`"):
            owners = [status for status in statuses if result in self.sentence_for(status)]
            with self.subTest(result=result):
                self.assertEqual(len(owners), 1, owners)

    def test_ac19_checks_not_registered_leads_to_one_continuation_or_no_checks(self) -> None:
        instructions = flat(read(CORE / "instructions.md"))
        sentence = re.search(r"When the Dev reports `checks not registered`[^.]*\.", instructions)
        self.assertIsNotNone(sentence)
        for part in ("starts one `dev` invocation to continue the delivery", "never a second", "`no checks`"):
            with self.subTest(part=part):
                self.assertIn(part, sentence.group(0))

    def test_ac12_every_delivery_result_has_a_board_outcome_and_a_record_verdict(self) -> None:
        board = " ".join(self.sentences)
        continuation = re.search(r"When the Dev reports `checks not registered`[^.]*\.", flat(read(CORE / "instructions.md")))
        self.assertIsNotNone(continuation)
        records = flat(read(CORE / "skills/process-metrics/references/records-v1.md"))
        verdicts = re.search(r"A `dev` delivery invocation counts in the cycle QA approved: (.*?)\.(?: |$)", records)
        self.assertIsNotNone(verdicts)
        for result in DELIVERY_RESULTS:
            with self.subTest(result=result):
                self.assertIn(result, board + " " + continuation.group(0))
                self.assertIn(result, verdicts.group(1))

    def test_ac12_each_delivery_result_maps_to_a_record_verdict(self) -> None:
        records = flat(read(CORE / "skills/process-metrics/references/records-v1.md"))
        mapping = re.search(r"A `dev` delivery invocation counts in the cycle QA approved: (.*?)\.(?: |$)", records)
        self.assertIsNotNone(mapping)
        verdicts = dict(re.findall(r"`(complete|partial|blocked)` (when its result is [^;]*|for [^;]*)", mapping.group(1)))
        expected = {
            "complete": ("`green`", "`no checks`", "a proposal"),
            "partial": ("a reached limit", "`checks not registered`", "a failure that does not come from the change",
                        "a failure from the change that is not trivial"),
            "blocked": ("any `blocked` result", "a failed push"),
        }
        for verdict, results in expected.items():
            for result in results:
                with self.subTest(verdict=verdict, result=result):
                    self.assertIn(result, verdicts.get(verdict, ""))


class NoMainAgentWriterAcceptanceTests(unittest.TestCase):
    """AC1, AC3: no installed text, agents included, still names the main agent as the writer of a task file."""

    WRITER = re.compile(
        r"the main agent(?: or the [A-Za-z`-]+)? (?:writes|records|commits|pushes|implements|edits|fixes|delivers)"
        r" (?:(?:the |a |an |its )(?:decision record|code|change|fix|commit|pull request|test|file)|it\b)",
        re.IGNORECASE,
    )

    def test_ac1_ac3_no_core_text_names_the_main_agent_as_a_writer_of_task_files(self) -> None:
        for path in sorted(CORE.rglob("*.md")):
            text = flat(read(path))
            for match in self.WRITER.finditer(text):
                with self.subTest(file=path.relative_to(REPO_ROOT).as_posix(), phrase=match.group(0)):
                    self.fail("every change to a task file is made by a role")


if __name__ == "__main__":
    unittest.main()
