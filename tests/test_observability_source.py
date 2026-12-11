"""The single source of observability guidance (issue #167, slices C1 and C2 of decision record 0012, decisions 1 and 2).

The observability step of the `devops` skill stays the only place that defines the criteria: its line is kept as it was
and gains sub-items; the four stack skills add stack-specific items that point to it by name without restating it.
"""

from __future__ import annotations

import re
import subprocess
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
SOURCE = "core/skills/devops/SKILL.md"
STACK_SKILLS = ("java-spring-dev", "supabase-dev", "flutter-dev", "web-dev")
# The last commit on main before this slice.
BEFORE_COMMIT = "8723a44"
# Phrases of the step that define its criteria: found in exactly one file of core/.
ANCHORS = (
    "structured logs with correlation ids",
    "alerts tied to user-visible symptoms",
    "Propose thresholds and retention as assumptions",
)
# Shorter forms that a second definition of the criteria would also carry.
SHORT_ANCHORS = ("correlation id", "user-visible symptom")
SUB_ITEMS = (
    "every failure the change introduces is detectable and diagnosable: logged once, where it is handled, with the"
    " correlation and the context needed to investigate it, never swallowed;",
    "follow the logging, metrics and tracing conventions and libraries the project already uses; do not introduce"
    " another unless the plan calls for it;",
    "this step applies to application code (a service, a job, asynchronous processing, an external integration), not"
    " only to infrastructure.",
)
REFERENCE = "the observability step of the `devops` skill"


def read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def read_before(rel: str) -> str:
    result = subprocess.run(["git", "-C", str(REPO_ROOT), "show", f"{BEFORE_COMMIT}:{rel}"], capture_output=True,
                            check=True)
    return result.stdout.decode("utf-8")


def section(text: str, heading: str) -> str:
    return text.split(f"\n## {heading}\n", 1)[1].split("\n## ", 1)[0]


def step(text: str, number: int) -> str:
    return text.split(f"\n{number}. ", 1)[1].split(f"\n{number + 1}. ", 1)[0]


def observability_item(text: str) -> str:
    items = [line for line in text.splitlines() if line.startswith("- Observability, following ")]

    if len(items) != 1:
        raise AssertionError(f"expected one observability item, found {len(items)}")

    return items[0]


class SourceTests(unittest.TestCase):
    """AC1, AC2 and AC3: the observability step of the `devops` skill is the single, extended source."""

    def test_the_anchors_are_found_in_exactly_one_file_of_core(self) -> None:
        for anchor in ANCHORS:
            with self.subTest(anchor=anchor):
                holders = [path.relative_to(REPO_ROOT).as_posix() for path in sorted((REPO_ROOT / "core").rglob("*"))
                           if path.is_file() and anchor in path.read_text(encoding="utf-8", errors="replace")]

                self.assertEqual(holders, [SOURCE])

    def test_the_step_keeps_its_line_and_gains_the_sub_items_in_order(self) -> None:
        before = step(read_before(SOURCE), 3)
        after = step(read(SOURCE), 3)
        lines = after.rstrip("\n").split("\n")

        # Only what the criteria keep is pinned: the step's line and its new sub-items right below it, so later
        # slices may still add to the step or edit the rest of the skill.
        self.assertEqual(lines[0], before.rstrip("\n"))
        self.assertEqual(lines[1:1 + len(SUB_ITEMS)], [f"   - {item}" for item in SUB_ITEMS])

    def test_the_remote_steps_are_unchanged(self) -> None:
        self.assertEqual(section(read(SOURCE), "Remote steps"), section(read_before(SOURCE), "Remote steps"))

    def test_the_sub_items_name_no_technology_vendor_or_product(self) -> None:
        for item in SUB_ITEMS:
            with self.subTest(item=item):
                # A named tool or product would be capitalized or in backticks; the sub-items are plain prose.
                self.assertNotIn("`", item)
                self.assertEqual(re.findall(r"\b[A-Z]\w*", item), [])


class StackSkillTests(unittest.TestCase):
    """AC4, AC5 and AC6: each stack skill points to the source with native features only, without restating it."""

    def test_each_stack_skill_points_to_the_source_once_without_its_anchors(self) -> None:
        for skill in STACK_SKILLS:
            text = read(f"core/skills/{skill}/SKILL.md")
            item = observability_item(text)

            with self.subTest(skill=skill):
                self.assertEqual(text.count(REFERENCE), 1)
                self.assertIn(REFERENCE, item)

                for anchor in (*ANCHORS, *SHORT_ANCHORS):
                    self.assertNotIn(anchor.lower(), text.lower())

    def test_a_third_party_sdk_is_flagged_for_the_security_and_privacy_reviews(self) -> None:
        for skill in STACK_SKILLS:
            item = observability_item(read(f"core/skills/{skill}/SKILL.md"))

            with self.subTest(skill=skill):
                self.assertRegex(item, r"A third-party [a-z -]+SDK is a new dependency")
                self.assertIn("a data flow to a third party: flag it to the main agent for the `secure-code-review` and"
                              " `privacy-review` skills.", item)

    def test_the_existing_bans_on_secrets_in_logs_are_kept(self) -> None:
        bans = {
            "flutter-dev": "- Keep tokens and sensitive values in the platform's secure storage, never in plain"
                           " preferences, logs or crash reports.",
            "java-spring-dev": "secrets only from environment or the secret store, never in `application*.yml`"
                               " committed to the repository or in logs.",
        }

        for skill, ban in bans.items():
            with self.subTest(skill=skill):
                self.assertIn(ban, read_before(f"core/skills/{skill}/SKILL.md"))
                self.assertIn(ban, read(f"core/skills/{skill}/SKILL.md"))

    def test_no_touched_text_names_the_devops_agent_or_a_remote_setup(self) -> None:
        texts = {SOURCE: step(read(SOURCE), 3)}
        texts.update({skill: observability_item(read(f"core/skills/{skill}/SKILL.md")) for skill in STACK_SKILLS})

        for name, text in texts.items():
            with self.subTest(file=name):
                self.assertNotIn("the `devops` agent", text)
                self.assertNotRegex(text, r"(?i)\b(configure|set up|install|enable|deploy)\b")


class DecisionRecordTests(unittest.TestCase):
    """AC7: the decision record is accepted, in the format of the earlier records."""

    def test_the_decision_record_is_accepted(self) -> None:
        records = sorted((REPO_ROOT / "docs/decisions").glob("0012-*.md"))

        self.assertEqual([path.name for path in records], ["0012-observability-in-the-development-flow.md"])
        text = records[0].read_text(encoding="utf-8")
        self.assertTrue(text.startswith("# 0012. Observability in the development flow\n"))
        self.assertIn("\n- **Status:** Accepted (2026-12-10)\n", text)
        self.assertIn("\n- **Issue:** #167.", text)
        self.assertIn("The owner approved it on 2026-12-10", text)

        for heading in ("Context", "Decision", "Consequences", "Revisit when"):
            self.assertIn(f"\n## {heading}\n", text)


if __name__ == "__main__":
    unittest.main()
