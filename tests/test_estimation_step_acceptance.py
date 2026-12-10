"""QA acceptance tests for issues #78, #79 and #80, the estimation step of the process-metrics instrument.

Each test is named after the acceptance criterion it proves (AC1 to AC36 of the confirmed requirements and the fix
decisions E1 to E12). The flow tests play the main agent's procedure from the estimation guide with the record
checker of test_process_metrics as the oracle; the read-only check runs the guide's git commands in a temporary
repository; the installer tests run the real install.sh with a temporary HOME passed only to the subprocess (see
test_install.py). Only synthetic data is used.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from test_install import InstallerTestCase
from test_process_metrics import (
    ESTIMATION,
    ESTIMATORS,
    PAIRED_REVIEWERS,
    REFERENCE,
    REPO_ROOT,
    RETIRED_ROLES,
    REVIEWERS,
    block_layout_errors,
    earliest_doing,
    estimated_late,
    estimation_report_errors,
    fenced,
    parse_line,
    planned_estimates,
    planning_block,
    planning_status,
    read,
    reconstruct,
)

SKILL_DIR = "core/skills/process-metrics"
CLAUDE_SKILL = ".claude/skills/process-metrics"
CODEX_SKILL = ".agents/skills/process-metrics"
SKILL_FILES = ("SKILL.md", "references/records-v1.md", "references/findings.md", "references/estimation.md")
PACKAGE_ROLES = ("po", "analyst")
# The twelve estimators of the estimation step (#78): the records accepted the paired reviewers before the toolkit
# generated them (issue #144), and the `dev-reviewer` takes its pointer from the review part.
AGENT_ESTIMATORS = ESTIMATORS - PAIRED_REVIEWERS
# The estimators with an agent today: issue #157 retired the reviewer family, whose records stay valid.
INSTALLED_ESTIMATORS = ESTIMATORS - RETIRED_ROLES
POINTER_START = "When the prompt starts with `issue <repo>#<n> phase=estimate`"
PACKAGE_START = "When the prompt starts with `issue <repo>#<n> phase=execute`, give each story"
LINK = re.compile(r"\]\((?P<path>[^)#:]*)(?:#(?P<anchor>[^)]*))?\)")
CYCLE_1 = '{"rec":"block","kind":"cycle","cycle":1}'


def line(**fields: object) -> str:
    return json.dumps(fields, separators=(",", ":"))


def estimate(role: str, minutes: float = 20, **extra: object) -> str:
    return line(rec="estimate", role=role, estimate_min=minutes, estimate_usd_eq=0.8, estimate_tokens=40000, **extra)


def points(role: str, value: int = 3) -> str:
    return line(rec="points", role=role, points=value)


def report(role: str, minutes: float = 20, value: int = 3, **extra: object) -> list[str]:
    """An estimator's report since issue #112: its estimate and its vote of the whole story."""
    return [estimate(role, minutes, **extra), points(role, value)]


def blocked(role: str, reason: str) -> str:
    return line(rec="estimate_blocked", role=role, blocked_reason=reason)


def invocation(role: str, cycle: int, verdict: str, dev_by_main: bool = False) -> str:
    fields: dict[str, object] = {
        "rec": "invocation", "role": role, "cycle": cycle, "verdict": verdict, "checks_run": 2, "checks_blocked": 0,
        "dev_by_main": dev_by_main,
    }

    if dev_by_main:
        fields |= {"source": "declared", "duration_min": 40}

    return line(**fields)


def doing(at: str) -> str:
    return line(rec="transition", status="doing", at=at)


def role_list_errors(listed: list[str], ux_review: bool = False, reasons: dict[str, str] | None = None) -> list[str]:
    """The guide's check of the Dev's no-PO role list, applied without rewriting it (issue #144, AC45): `dev-reviewer`
    must be present, with one estimate for all its runs, and every name must be `dev-reviewer`, `qa` or the `ux-reviewer`,
    which estimates until the `ux` pair, when the package lists `ux-review` (<ux_review>) or the list gives the
    `ux-review` trigger as its reason (<reasons>, the reason the Dev gives for each role)."""
    errors = [] if "dev-reviewer" in listed else ["dev-reviewer is missing"]
    ux_trigger = "ux-review" in (reasons or {}).get("ux-reviewer", "")
    askable = {"dev-reviewer", "qa", *(("ux-reviewer",) if ux_review or ux_trigger else ())}

    return errors + [f"{name} cannot be asked to estimate" for name in listed if name not in askable]


def gate(requested_by: str, requested: list[str], reports: dict[str, list[str]]) -> list[str] | None:
    """The step's checks and gate: the planning block once every requested role returned its accepted `estimate` and
    `points`, re-serialized unchanged, followed by the votes and the story points (the median of votes that these tests
    never make wide or tied); None (the item stays in To Do, nothing is published) otherwise."""
    accepted, votes = [], []

    for role in requested:
        lines = reports.get(role)

        if lines is None or estimation_report_errors(lines, role):
            return None

        records = {record["rec"]: record for record in map(json.loads, lines)}

        if "estimate" not in records:
            return None

        accepted.append(line(**records["estimate"]))
        votes.append(line(**records["points"]))

    ordered = sorted(json.loads(vote)["points"] for vote in votes)
    assert ordered[(len(ordered) - 1) // 2] == ordered[len(ordered) // 2], "these tests use votes with one median"

    return planning_block(requested_by, [*accepted, *votes, line(rec="story_points", points=ordered[len(ordered) // 2],
                                                                  basis="median")])


def git(repo: Path, *args: str) -> bytes:
    env = {"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(repo.parent), "GIT_CONFIG_NOSYSTEM": "1"}
    command = ["git", "-c", "user.name=QA", "-c", "user.email=qa@example.invalid", "-C", str(repo), *args]

    return subprocess.run(command, env=env, capture_output=True, check=True, timeout=60).stdout


def workspace_state(repo: Path) -> tuple:
    """The guide's read-only check: HEAD, branch, stash list, hashes of the diff against HEAD and of the index, and the
    untracked files with `git hash-object` content hashes."""
    untracked = [name for name in git(repo, "ls-files", "-z", "--others", "--exclude-standard").decode().split("\0") if name]
    hashes = git(repo, "hash-object", "--", *untracked).decode().split() if untracked else []

    return (
        git(repo, "rev-parse", "HEAD"),
        git(repo, "branch", "--show-current"),
        git(repo, "stash", "list"),
        hashlib.sha256(git(repo, "diff", "HEAD", "--binary")).hexdigest(),
        hashlib.sha256(git(repo, "diff", "--cached", "--binary")).hexdigest(),
        tuple(zip(untracked, hashes)),
    )


def slug(heading: str) -> str:
    """GitHub-style heading anchor."""
    return re.sub(r"[^a-z0-9 _-]", "", heading.strip().lower()).replace(" ", "-")


class EstimationFlowAcceptanceTest(unittest.TestCase):
    """AC3, AC5 to AC8, AC11, AC13, AC21 to AC25, AC28, AC29 and AC31: from estimation reports to reader results."""

    def setUp(self) -> None:
        # With a product owner: the package expects security-reviewer, and qa applies.
        self.requested = ["dev", "reviewer", "security-reviewer", "qa"]
        self.reports = {
            "dev": report("dev", 45, assumption="assumes_reuse"),
            "reviewer": report("reviewer", 12),
            "security-reviewer": report("security-reviewer", 10, 5, assumption="assumes_unfamiliar_area"),
            "qa": report("qa", 25.5, assumption="assumes_existing_tests"),
        }

    def test_ac11_ac13_each_report_is_one_line_of_its_started_role(self) -> None:
        for role, lines in self.reports.items():
            with self.subTest(role=role):
                self.assertEqual(estimation_report_errors(lines, role), [])

        # A reviewer estimating for the Dev, or a dev report carrying the qa estimate too, is rejected.
        self.assertNotEqual(estimation_report_errors(self.reports["dev"], "reviewer"), [])
        self.assertNotEqual(estimation_report_errors(self.reports["dev"] + self.reports["qa"], "dev"), [])

    def test_ac3_ac22_ac25_with_a_product_owner_the_planning_block_is_recorded_unchanged(self) -> None:
        block = gate("po", self.requested, self.reports)

        self.assertIsNotNone(block)
        self.assertEqual(json.loads(block[0]), {"rec": "block", "kind": "planning", "requested_by": "po"})
        self.assertEqual([error for raw in block for error in parse_line(raw)[1]], [])
        self.assertEqual(block_layout_errors(block), [])
        # Never fill in, round or adjust a number: each published estimate equals its report.
        self.assertEqual([json.loads(raw) for raw in block[1:1 + len(self.requested)]],
                         [json.loads(self.reports[role][0]) for role in self.requested])

    def test_ac24_any_blocked_missing_or_rejected_estimate_keeps_the_item_in_to_do(self) -> None:
        cases = {
            "blocked": {**self.reports, "qa": [blocked("qa", "missing_criteria")]},
            "missing": {role: lines for role, lines in self.reports.items() if role != "security-reviewer"},
            "another role's line": {**self.reports, "reviewer": [estimate("dev")]},
            "two lines": {**self.reports, "dev": [estimate("dev"), blocked("dev", "too_large")]},
            "out of bounds": {**self.reports, "dev": [estimate("dev", 0)]},
        }

        for name, reports in cases.items():
            with self.subTest(case=name):
                self.assertIsNone(gate("po", self.requested, reports))

    def test_ac24_after_refinement_every_role_estimates_again_and_the_block_is_recorded(self) -> None:
        first_round = {**self.reports, "qa": [blocked("qa", "ambiguous_criteria")]}
        self.assertIsNone(gate("po", self.requested, first_round))

        revised = {role: report(role, 30) for role in self.requested}
        block = gate("po", self.requested, revised)

        self.assertEqual(block_layout_errors(block), [])
        self.assertEqual({json.loads(raw)["role"] for raw in block[1:1 + len(self.requested)]}, set(self.requested))
        self.assertNotIn("estimate_blocked", "".join(block))

    def test_ac16_ac23_without_a_product_owner_the_dev_list_is_checked_without_rewriting(self) -> None:
        self.assertEqual(role_list_errors(["dev-reviewer", "qa"]), [])
        # A documentation-only change: no qa estimate.
        self.assertEqual(role_list_errors(["dev-reviewer"]), [])
        # Issue #144: the reviewers the `dev-reviewer` replaces, one per review skill, are no longer asked, nor the
        # `ux-reviewer` when the package does not list `ux-review`.
        for listed in (["reviewer", "qa"], ["dev-reviewer", "privacy-reviewer", "qa"], ["qa"], ["dev-reviewer", "architect"],
                       ["dev-reviewer", "architect-reviewer"], ["dev-reviewer", "dev"], ["dev-reviewer", "ux-reviewer"]):
            with self.subTest(listed=listed):
                self.assertNotEqual(role_list_errors(listed), [])

        # The `ux-reviewer` keeps estimating until the `ux` pair, when the package lists `ux-review` (F5, F11) or, with
        # no package listing it, when the Dev gives the `ux-review` trigger as its reason (F17).
        self.assertEqual(role_list_errors(["dev-reviewer", "ux-reviewer", "qa"], ux_review=True), [])
        self.assertNotEqual(role_list_errors(["ux-reviewer", "qa"], ux_review=True), [])
        trigger = {"ux-reviewer": "ux-review: the change adds a settings screen"}
        self.assertEqual(role_list_errors(["dev-reviewer", "ux-reviewer", "qa"], reasons=trigger), [])
        self.assertNotEqual(role_list_errors(["dev-reviewer", "ux-reviewer"], reasons={"ux-reviewer": "it may help"}), [])
        self.assertNotEqual(role_list_errors(["ux-reviewer", "qa"], reasons=trigger), [])

        block = gate("dev", ["dev", "dev-reviewer"], {"dev": report("dev"), "dev-reviewer": report("dev-reviewer")})
        self.assertEqual(block_layout_errors(block), [])
        self.assertEqual(json.loads(block[0])["requested_by"], "dev")

    def test_ac7_ac25_ac28_ac29_readers_derive_planning_status_and_timeliness(self) -> None:
        planning = gate("po", self.requested, self.reports)
        cycle_1 = [
            CYCLE_1,
            doing("2026-01-05T15:00:00Z"),
            invocation("dev", 1, "complete"),
            invocation("reviewer", 1, "findings"),
            invocation("security-reviewer", 1, "no_findings"),
            # The diff came to meet the privacy criterion: it runs without a retroactive estimate.
            invocation("privacy-reviewer", 1, "no_findings"),
            invocation("qa", 1, "not_ready"),
        ]
        cycle_2 = [
            line(rec="block", kind="cycle", cycle=2),
            invocation("dev", 2, "complete"),
            invocation("qa", 2, "ready"),
        ]

        kept, counts = reconstruct([planning, cycle_1, cycle_2])

        self.assertEqual(set(counts.values()), {0})
        self.assertEqual(planning_status(kept), {"privacy-reviewer": "unplanned"})
        self.assertEqual(earliest_doing(kept), "2026-01-05T15:00:00Z")
        # The planning comment was created before the move to Doing.
        self.assertIs(estimated_late("2026-01-05T14:58:00Z", earliest_doing(kept)), False)
        self.assertIs(estimated_late("2026-01-05T15:05:00Z", earliest_doing(kept)), True)

    def test_ac29_an_estimate_in_a_later_cycle_is_rejected_and_the_plan_is_unchanged(self) -> None:
        planning = gate("po", self.requested, self.reports)
        rework = [line(rec="block", kind="cycle", cycle=2), estimate("dev", 90), invocation("dev", 2, "complete")]

        kept, counts = reconstruct([planning, rework])

        self.assertEqual(counts["rejected"], 1)
        self.assertEqual(planned_estimates(kept)["dev"]["estimate_min"], 45)

    def test_ac5_ac30_a_second_planning_block_never_rewrites_the_estimates(self) -> None:
        planning = gate("po", self.requested, self.reports)
        # A re-estimate after a scope change, published by mistake.
        late = gate("dev", ["dev"], {"dev": report("dev", 200)})

        kept, counts = reconstruct([planning, late])

        self.assertEqual(counts["duplicates"], 1)
        self.assertEqual(planned_estimates(kept)["dev"]["estimate_min"], 45)

    def test_ac7_the_main_agent_as_dev_counts_as_the_dev_run(self) -> None:
        planning = gate("dev", ["dev", "reviewer"], {"dev": report("dev"), "reviewer": report("reviewer")})
        cycle = [CYCLE_1, invocation("dev", 1, "complete", dev_by_main=True), invocation("reviewer", 1, "no_findings")]

        kept, _ = reconstruct([planning, cycle])

        self.assertEqual(planning_status(kept), {})

    def test_ac31_an_issue_that_left_to_do_before_the_mode_has_no_planning(self) -> None:
        kept, _ = reconstruct([[CYCLE_1, doing("2026-01-05T15:00:00Z"), invocation("dev", 1, "complete")]])

        self.assertEqual(planning_status(kept), "no_planning")


class ReferenceExamplesAcceptanceTest(unittest.TestCase):
    """AC1, AC2, AC9 and AC10: the reference's own example lines behave as its rules say."""

    def setUp(self) -> None:
        self.reference = read(REFERENCE)
        self.records = [json.loads(raw) for raw in fenced(self.reference, "jsonl")]

    def example(self, rec: str, **match: object) -> str:
        found = [record for record in self.records if record["rec"] == rec and match.items() <= record.items()]
        self.assertTrue(found, f"no {rec} example with {match}")

        return line(**found[0])

    def test_ac9_example_planning_header_and_estimates_form_a_valid_planning_block(self) -> None:
        header = self.example("block", kind="planning")
        estimates = [line(**record) for record in self.records if record["rec"] == "estimate"]

        self.assertEqual(json.loads(header)["requested_by"], "po")
        self.assertTrue(any("assumption" in json.loads(raw) for raw in estimates))
        self.assertEqual(block_layout_errors([header, *estimates]), [])

    def test_ac2_ac9_example_blocked_estimate_is_valid_only_as_a_report_line(self) -> None:
        raw = self.example("estimate_blocked")
        role = json.loads(raw)["role"]

        self.assertEqual(estimation_report_errors([raw], role), [])
        self.assertNotEqual(block_layout_errors([self.example("block", kind="planning"), raw]), [])
        self.assertNotEqual(block_layout_errors([self.example("block", kind="cycle"), raw]), [])

    def test_ac9_examples_turned_invalid_are_rejected(self) -> None:
        cases = {
            "unknown blocked_reason": json.loads(self.example("estimate_blocked")) | {"blocked_reason": "no_time"},
            "requested_by on a cycle header": json.loads(self.example("block", kind="cycle")) | {"requested_by": "po"},
            "planning without requested_by": {"rec": "block", "kind": "planning"},
            "estimate from the analyst": json.loads(self.example("estimate", role="dev")) | {"role": "analyst"},
            "estimate from the po": json.loads(self.example("estimate", role="dev")) | {"role": "po"},
        }

        for name, record in cases.items():
            with self.subTest(case=name):
                self.assertNotEqual(parse_line(line(**record))[1], [])

    def test_ac1_every_estimator_and_no_other_role_may_estimate(self) -> None:
        self.assertEqual(ESTIMATORS, REVIEWERS | {"dev", "devops", "qa"})
        table = self.reference.split("| `estimate` |", 1)[1].split("\n", 1)[0]

        for role in sorted(ESTIMATORS):
            with self.subTest(role=role):
                self.assertIn(f"`{role}`", table)

    def test_ac10_evolution_keeps_v1(self) -> None:
        evolution = " ".join(self.reference.split("## Evolution", 1)[1].split())

        self.assertIn("`estimate_blocked`, the optional `assumption` and the planning block's `requested_by` were "
                      "added before any planning block was emitted, so they kept `v1`", evolution)
        self.assertIn("```process-metrics v1", read(ESTIMATION))


class ReadOnlyCheckAcceptanceTest(unittest.TestCase):
    """AC12 and E2: the guide's before-and-after check catches every change an estimator could leave in the
    repository, and its documented limits hold."""

    def setUp(self) -> None:
        tmp = Path(tempfile.mkdtemp(prefix="ifdev-estimation-readonly-"))
        self.addCleanup(shutil.rmtree, tmp)
        self.repo = tmp / "repo with spaces"
        self.repo.mkdir()
        git(self.repo, "init", "--quiet", "--initial-branch=main")
        (self.repo / ".gitignore").write_text("build/\n")
        (self.repo / "tracked.txt").write_text("synthetic tracked content\n")
        git(self.repo, "add", ".")
        git(self.repo, "commit", "--quiet", "-m", "initial")
        (self.repo / "draft.txt").write_text("synthetic untracked content\n")
        (self.repo / "build").mkdir()

    def test_e2_the_check_uses_the_commands_the_guide_names(self) -> None:
        step = " ".join(read(ESTIMATION).split("## The step (main agent)", 1)[1].split())

        for command in ("`git rev-parse HEAD`", "the current branch", "`git stash list`", "`git diff HEAD --binary`",
                        "`git diff --cached --binary`", "`git ls-files -z --others --exclude-standard`", "`git hash-object`"):
            with self.subTest(command=command):
                self.assertIn(command, step)

    def test_e2_staging_an_already_modified_file_is_detected(self) -> None:
        (self.repo / "tracked.txt").write_text("edited before the estimator\n")
        before = workspace_state(self.repo)
        git(self.repo, "add", "tracked.txt")

        self.assertNotEqual(workspace_state(self.repo), before)

    def test_e2_an_untracked_file_with_a_non_ascii_name_is_hashed(self) -> None:
        (self.repo / "caf\u00e9.txt").write_text("synthetic\n")
        before = workspace_state(self.repo)
        (self.repo / "caf\u00e9.txt").write_text("synthetic, edited\n")

        self.assertIn("caf\u00e9.txt", [name for name, _ in before[-1]])
        self.assertNotEqual(workspace_state(self.repo), before)

    def test_ac12_no_change_gives_the_same_state_and_the_check_changes_nothing(self) -> None:
        before = workspace_state(self.repo)
        porcelain = git(self.repo, "status", "--porcelain", "--untracked-files=all")

        self.assertEqual(workspace_state(self.repo), before)
        self.assertEqual(git(self.repo, "status", "--porcelain", "--untracked-files=all"), porcelain)

    def test_ac12_every_change_inside_the_repository_is_detected(self) -> None:
        def edit_tracked() -> None:
            (self.repo / "tracked.txt").write_text("edited\n")

        def delete_tracked() -> None:
            (self.repo / "tracked.txt").unlink()

        def new_untracked() -> None:
            (self.repo / "notes.txt").write_text("new\n")

        def edit_untracked() -> None:
            (self.repo / "draft.txt").write_text("synthetic untracked content, edited\n")

        def delete_untracked() -> None:
            (self.repo / "draft.txt").unlink()

        def stage_untracked() -> None:
            git(self.repo, "add", "draft.txt")

        def commit() -> None:
            git(self.repo, "commit", "--quiet", "--allow-empty", "-m", "estimator commit")

        def switch_branch() -> None:
            git(self.repo, "switch", "--quiet", "-c", "estimator-branch")

        def stash() -> None:
            edit_tracked()
            git(self.repo, "stash", "push", "--quiet")

        mutations = (edit_tracked, delete_tracked, new_untracked, edit_untracked, delete_untracked, stage_untracked,
                     commit, switch_branch, stash)

        for mutation in mutations:
            with self.subTest(mutation=mutation.__name__):
                before = workspace_state(self.repo)
                mutation()
                self.assertNotEqual(workspace_state(self.repo), before)
                # Undo for the next case without touching anything the test did not create.
                git(self.repo, "switch", "--quiet", "main")
                git(self.repo, "reset", "--quiet", "--hard", before[0].decode().strip())
                git(self.repo, "stash", "clear")
                (self.repo / "draft.txt").write_text("synthetic untracked content\n")
                (self.repo / "notes.txt").unlink(missing_ok=True)

    def test_e2_ignored_files_are_outside_the_check_as_documented(self) -> None:
        before = workspace_state(self.repo)
        (self.repo / "build" / "output.bin").write_bytes(b"synthetic build output")

        self.assertEqual(workspace_state(self.repo), before)
        self.assertIn("Ignored files and files outside the repository are not covered", read(ESTIMATION))

    def test_e2_content_hashes_never_print_the_content(self) -> None:
        output = git(self.repo, "hash-object", "--", "draft.txt").decode()

        self.assertRegex(output, r"^[0-9a-f]{40,64}\n$")
        self.assertNotIn("synthetic", output)


class InstalledEstimationAcceptanceTest(InstallerTestCase):
    """AC15, AC17 and AC36: the installed skill carries the guide with resolving links, and a rerun of the installer
    brings the pointer to the Codex agent copies."""

    def test_ac15_installed_skill_links_and_anchors_resolve_on_both_targets(self) -> None:
        self.install("--target", "all")

        for skill in (CLAUDE_SKILL, CODEX_SKILL):
            root = self.home / skill
            self.assertEqual((root / "references/estimation.md").read_bytes(),
                             (REPO_ROOT / SKILL_DIR / "references/estimation.md").read_bytes())

            for rel in SKILL_FILES:
                source = root / rel

                for match in LINK.finditer(source.read_text(encoding="utf-8")):
                    target = source.parent / match["path"] if match["path"] else source
                    with self.subTest(skill=skill, file=rel, link=match.group(0)):
                        self.assertTrue(target.is_file())

                        if match["anchor"]:
                            headings = re.findall(r"^#+ (.+)$", target.read_text(encoding="utf-8"), re.MULTILINE)
                            self.assertIn(match["anchor"], {slug(heading) for heading in headings})

    def test_ac15_ac17_installed_agents_carry_the_pointers_on_both_targets(self) -> None:
        self.install("--target", "all")

        # Issue #144: the `dev-reviewer`, an estimator installed from this slice, included.
        self.assertEqual(ESTIMATORS - AGENT_ESTIMATORS, {"dev-reviewer"})

        for role in sorted(INSTALLED_ESTIMATORS):
            with self.subTest(role=role):
                self.assertIn(POINTER_START, (self.home / f".claude/agents/{role}.md").read_text())
                self.assertIn(POINTER_START, (self.home / f".codex/agents/{role}.toml").read_text())

        for role in PACKAGE_ROLES:
            with self.subTest(role=role):
                self.assertIn(PACKAGE_START, (self.home / f".claude/agents/{role}.md").read_text())
                self.assertIn(PACKAGE_START, (self.home / f".codex/agents/{role}.toml").read_text())

    def test_ac36_rerunning_the_installer_updates_the_codex_agent_copies(self) -> None:
        current = {}

        for role in sorted((AGENT_ESTIMATORS & INSTALLED_ESTIMATORS) | set(PACKAGE_ROLES)):
            rel = f"dist/codex/agents/{role}.toml"
            current[rel] = (self.repo / rel).read_bytes()
            # The copy a machine installed before the estimation step: the same agent without its pointer.
            before = [row for row in current[rel].decode().splitlines(keepends=True)
                      if not row.startswith("When the prompt starts with `issue <repo>#<n> phase=")]
            self.assertEqual(len(before), len(current[rel].decode().splitlines()) - 1)
            (self.repo / rel).write_text("".join(before))

        self.install("--target", "codex")
        self.assertNotIn(POINTER_START, (self.home / ".codex/agents/dev.toml").read_text())

        for rel, content in current.items():
            (self.repo / rel).write_bytes(content)

        self.install("--target", "codex")

        for rel, content in current.items():
            with self.subTest(file=rel):
                self.assertEqual((self.home / ".codex/agents" / Path(rel).name).read_bytes(), content)


class DocumentationAcceptanceTest(unittest.TestCase):
    """AC34 and AC36: the decision record amendment and the changelog."""

    def test_ac36_decision_record_has_the_accepted_amendment_with_the_measured_growth(self) -> None:
        decision = read("docs/decisions/0006-process-metrics-instrument.md")
        amendment = decision.split("## Amendment: estimation step (#78, #79, #80)", 1)[1]

        self.assertIn("- Status: Accepted", amendment.split("\n### ", 1)[0])
        growth = re.search(r"\*\*\+(\d+) bytes", amendment)
        self.assertIsNotNone(growth)
        self.assertLessEqual(int(growth.group(1)), 250)
        self.assertIn("The read-only check does not cover ignored files or files outside the repository", amendment)

    def test_ac36_changelog_has_the_change_and_the_upgrade_note(self) -> None:
        unreleased = read("CHANGELOG.md").split("## Unreleased", 1)[1].split("\n## ", 1)[0]
        changed = " ".join(unreleased.split("### Changed", 1)[1].split("\n### ", 1)[0].split())
        upgrade = " ".join(unreleased.split("### Upgrade", 1)[1].split())

        self.assertIn("Estimation step in `process-metrics`", changed)
        self.assertIn("blocked reasons are never published", changed)
        self.assertIn("rerun `./scripts/install.sh` so the Codex agent copies in `~/.codex/agents/` are updated", upgrade)
        self.assertIn("`estimate_blocked`", upgrade)
        self.assertIn("changes twelve agent definitions", upgrade)
        self.assertEqual(len(AGENT_ESTIMATORS) + len(PACKAGE_ROLES), 12)


if __name__ == "__main__":
    unittest.main()
