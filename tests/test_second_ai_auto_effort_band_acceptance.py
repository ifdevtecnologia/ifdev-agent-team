"""Acceptance tests of the band of the effort `auto` (issue #140, amendment of 2026-12-09 to decision record 0009),
written by QA from the acceptance criteria for the scenarios the implementation's tests leave open: a role run at
every value of the scale through the real command; the guide, the settings template and decision record 0009 checked
against the one rule in the code, `sa_phases.AUTO_EFFORTS`; and the changelog entries checked against the owner's
table. The runs use a temporary home, a synthetic repository, the synthetic adapter and the fake AI CLI of the
engine's tests; no real AI is started and the user's own settings are never read."""

from __future__ import annotations

import json
import re
import unittest

from second_ai_support import REPO_ROOT
from test_second_ai_phase_runs import PhaseRunTestCase, flat

# isort: split
# second_ai_support sets the path to second-ai/.
import sa_phases  # noqa: E402

# The owner's table of issue #140, written out once so the code is checked against the decision, not against itself.
OWNER_BAND = {1: "medium", 2: "medium", 3: "medium", 5: "high", 8: "high", 13: "xhigh"}
# The owner's table as the changelog entries of issue #140 word it; a changelog is history, so it is not derived
# from the code.
CHANGELOG_BAND = "`medium` for 1, 2 and 3, `high` for 5 and 8, `xhigh` for 13"


def band_groups() -> list[tuple[str, list[int]]]:
    """The efforts of `auto` from the lowest, each with its story points, as the code maps the scale."""
    groups: dict[str, list[int]] = {}

    for points in sa_phases.STORY_POINTS:
        groups.setdefault(sa_phases.auto_effort(points), []).append(points)

    return list(groups.items())


def listed(points: list[int], last: str) -> str:
    """1, 2 <last> 3: the form the texts use for a list of story points."""
    if len(points) == 1:
        return str(points[0])

    return f"{', '.join(map(str, points[:-1]))} {last} {points[-1]}"


class AutoBandRoleRunAcceptanceTests(PhaseRunTestCase):
    """AC1 and AC3: each value of the scale through `plan` and `run --kind role`, the effort reaching the AI's CLI."""

    def test_ac1_ac3_every_story_point_sets_the_effort_passed_by_a_role_run(self) -> None:
        for points, effort in OWNER_BAND.items():
            with self.subTest(points=points):
                status, output, errors = self.call("plan", "--conductor", "claude", "--repo", str(self.repo),
                                                   "--story-points", str(points))
                self.assertEqual((status, errors), (0, ""), output)
                plan = json.loads(output)
                review, architecture = plan["phases"]["Review"], plan["phases"]["Architecture"]

                self.assertEqual(plan["estimate"], {"story_points": points, "auto_effort": effort})
                self.assertEqual((review["effort"], review["applied_effort"], review["effort_basis"]),
                                 ("auto", effort, "estimate"))
                # AC1: a fixed effort never follows the estimate.
                self.assertEqual((architecture["applied_effort"], architecture["effort_basis"]), ("high", "fixed"))
                count = len(self.records())
                # Issue #157: the `dev-reviewer` runs the Review phase in place of the retired `reviewer`.
                result = self.role("dev-reviewer", "--story-points", str(points))

                self.assertEqual((result["status"], result["requested_effort"], result["effort_basis"]),
                                 ("done", effort, "estimate"))
                self.assertEqual([record["argv"][3:5] for record in self.records()[count:]], [["--effort", effort]])


class AutoBandTextAcceptanceTests(unittest.TestCase):
    """AC2 and AC4: the texts that cite the band say what the code and the owner's table say."""

    def read(self, relative: str) -> str:
        return flat((REPO_ROOT / relative).read_text(encoding="utf-8"))

    def test_ac2_the_guide_cites_the_band_of_the_code(self) -> None:
        sentence = ", ".join(f"{listed(points, 'or')} `{effort}`" for effort, points in band_groups())

        self.assertIn(f"choose the effort: {sentence}.", self.read("docs/second-ai.md"))

    def test_ac2_the_settings_template_cites_the_band_of_the_code(self) -> None:
        *lower, (top_effort, top_points) = band_groups()
        self.assertEqual(len(top_points), 1)
        band = ", ".join([*(f"{effort} up to {points[-1]}" for effort, points in lower), f"{top_effort} at {top_points[0]}"])

        self.assertIn(f"The effort auto follows the task's estimate in story points: {band}.", self.read("config.example.md"))

    def test_ac2_the_amendment_of_decision_record_0009_tables_the_band_of_the_code(self) -> None:
        text = (REPO_ROOT / "docs/decisions/0009-toolkit-settings.md").read_text(encoding="utf-8")
        marker = "**Amendment (2026-12-09, issue #140).**"
        amendment = text[text.index(marker) + len(marker):].split("**Amendment", 1)[0]
        rows = re.findall(r"^\| ([\d, ]+) \| `(\w+)` \| `(\w+)` \|$", amendment, re.MULTILINE)
        table = {int(points): new for listed_points, _, new in rows for points in listed_points.split(", ")}

        self.assertEqual(table, OWNER_BAND)
        self.assertIn("**Amended by:** the amendment of 2026-12-09 (issue #140", text)
        # The amendment of 2026-12-06 keeps the earlier band as history.
        self.assertIn("1 or 2 `medium`, 3 or 5 `high`, 8 or 13 `xhigh`", flat(text))

    def test_ac4_both_entries_of_issue_140_cite_the_owners_band_and_the_owner_corrects_config_md(self) -> None:
        entries = [flat(entry) for entry in (REPO_ROOT / "CHANGELOG.md").read_text(encoding="utf-8").split("\n- ")]
        added = [entry for entry in entries if "The new effort `auto`, only on a phase line, follows" in entry]
        changed = [entry for entry in entries if "the effort `auto` of a phase line now follows a new band" in entry]

        self.assertEqual((len(added), len(changed)), (1, 1))
        self.assertIn(f"follows the task's story points: {CHANGELOG_BAND};", added[0])
        self.assertIn(f"a new band of the task's story points: {CHANGELOG_BAND} ", changed[0])
        self.assertIn("only you correct it, by hand, because the toolkit never changes that file", changed[0])


if __name__ == "__main__":
    unittest.main()
