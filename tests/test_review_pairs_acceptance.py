"""QA acceptance tests of issue #144 (slice S7a of decision record 0011): the `dev-reviewer` and the `architect-reviewer`
as an installed machine sees them, through the real install.sh, status.sh and uninstall.sh run with a temporary HOME,
the upgrade of a machine installed before the pairs or before the retirement of the reviewers they replace (issue #157,
slice S7b), the `dev-reviewer` run by another AI once per review skill through
the engine with the fake AI CLI, also as the real command with its installation check, the `--skill` option's refusals,
the readiness that `plan` reports for the phases of the pairs, and the trigger of each review skill kept from the flow
this slice replaces. Synthetic data only; the developer's HOME is never used and no real AI is started."""

from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import tarfile
import unittest
from collections.abc import Callable, Collection
from pathlib import Path

from second_ai_support import OPTIONS, PYTHON, safe_modes
from test_install import COPIES_RECORD, SETTINGS_JSON, links_to_checkout, recorded_copies, snapshot
from test_second_ai_phase_runs import MODEL, PROPOSAL, PhaseRunTestCase, flat, role_answer
from test_status import ALL, StatusTestCase

REPO_ROOT = Path(__file__).resolve().parent.parent
# origin/main when this slice started: a machine installed from it has the seven reviewers and no pair.
BEFORE_PAIRS_COMMIT = "eb4040f"
# origin/main when issue #157 started: a machine installed from it has the pairs and the seven reviewers.
BEFORE_RETIREMENT_COMMIT = "37d2897"
# What the installer fixture copies, as a pull would update it.
# "codex" holds only the compatibility link of the notify adapter, which the earlier commits still have and this
# working tree no longer does (issue #155).
CHECKOUT_PARTS = ("scripts", "core", "dist", "targets", "claude", "codex", "second-ai", "settings", "config.example.md")
PAIRS = ("dev-reviewer", "architect-reviewer")
# The seven reviewers the pairs replace, retired by issue #157 in both targets.
FORMER = ("reviewer", "security-reviewer", "privacy-reviewer", "db-reviewer", "performance-reviewer", "api-reviewer",
          "architecture-reviewer")
READ_ONLY_NOTICE = "This role is read-only, and Codex does not enforce it"
# AC24 and AC43: the review skills a `dev-reviewer` run takes, written out here, each with a Limit that the reviewer it
# replaces had in its own definition and that the run must now send to the other AI with the skill.
SKILL_LIMITS = {
    "change-review": "Nothing remote: no requests to external services",
    "secure-code-review": "If a finding depends on a secret's value, report its path only.",
    "privacy-review": "reason from schemas, code and synthetic examples",
    "db-review": "Do not run migrations or connect to any database, local or remote",
    "api-review": "Do not call external APIs, sandboxes or webhooks",
    "performance-review": "Do not run benchmarks, load tests or builds.",
}
# A value no message may repeat: the usage errors never echo what was given.
SYNTHETIC_VALUE = "synthetic-Value-7f3a"


def commit_available(commit: str) -> bool:
    return subprocess.run(["git", "-C", str(REPO_ROOT), "cat-file", "-e", f"{commit}^{{commit}}"],
                          capture_output=True).returncode == 0


def require_earlier_commits(case: unittest.TestCase, *commits: str) -> None:
    """Skips <case> where a checkout of an earlier commit cannot be extracted safely or one of <commits> is missing."""
    if not hasattr(tarfile, "data_filter"):
        case.skipTest("tarfile extraction filters need Python 3.12+ or a security backport")

    for commit in commits:
        if not commit_available(commit):
            case.skipTest(f"commit {commit} is not available in this clone")


def replace_checkout(repo: Path, commit: str | None) -> None:
    """The parts of the fixture's checkout at <repo> as <commit> has them, or as this working tree has them (None), at
    the same path: what a `git pull` between the two versions changes under the installed links."""
    for part in CHECKOUT_PARTS:
        path = repo / part

        if path.is_dir() and not path.is_symlink():
            shutil.rmtree(path)
        elif path.exists() or path.is_symlink():
            path.unlink()

    if commit is None:
        for part in CHECKOUT_PARTS:
            source = REPO_ROOT / part

            if source.is_dir():
                shutil.copytree(source, repo / part, symlinks=True, ignore=shutil.ignore_patterns("__pycache__"))
            elif source.exists():
                shutil.copy2(source, repo / part)

        return

    archive = subprocess.run(["git", "-C", str(REPO_ROOT), "archive", "--format=tar", commit, *CHECKOUT_PARTS],
                             capture_output=True, check=True).stdout

    with tarfile.open(fileobj=io.BytesIO(archive)) as tar:
        tar.extractall(repo, filter="tar")


def frontmatter(text: str) -> str:
    return text.split("---\n", 2)[1]


def core_reader(refused: Collection[tuple[str, str]] = frozenset(),
                extra: dict[tuple[str, str], bytes] | None = None) -> Callable[[str, str], bytes]:
    """A reader of the definitions in this checkout's core/ that refuses the (directory, name) in <refused>, as an
    untrusted or missing file would be, and serves <extra> as files that the checkout does not have."""
    extra = extra or {}

    def read_definition(directory: str, name: str) -> bytes:
        if (directory, name) in refused:
            raise PermissionError("synthetic refusal")

        if (directory, name) in extra:
            return extra[(directory, name)]

        relative = f"{name}/SKILL.md" if directory == "skills" else f"{name}.md"

        return (REPO_ROOT / "core" / directory / relative).read_bytes()

    return read_definition


def clear_reports(reports: Path) -> None:
    """Removes the records of the fake AI CLI, so the next run's records are the only ones."""
    for report in reports.iterdir():
        report.unlink()


class InstalledPairsTests(StatusTestCase):
    """AC22 on a machine: both generated reviewers installed read-only for both targets and reported by status, and none
    of the seven reviewers they replace (issue #157)."""

    def test_ac22_install_all_places_both_reviewers_read_only_and_status_reports_them(self) -> None:
        self.install(*ALL)

        for pair in PAIRS:
            with self.subTest(target="claude", pair=pair):
                destination = self.home / ".claude/agents" / f"{pair}.md"

                self.assertEqual(os.readlink(destination), str(self.repo_real / "dist/claude/agents" / f"{pair}.md"))
                head = frontmatter(destination.read_text(encoding="utf-8"))
                tools = re.search(r"^tools: (.*)$", head, re.M)[1].split(", ")
                self.assertIn(f"name: {pair}\n", head)
                self.assertEqual(re.search(r"^disallowedTools: (.*)$", head, re.M)[1], "Write, Edit")
                self.assertFalse({"Write", "Edit", "NotebookEdit"} & set(tools), tools)

            with self.subTest(target="codex", pair=pair):
                copy = self.home / ".codex/agents" / f"{pair}.toml"
                text = copy.read_text(encoding="utf-8")

                self.assertFalse(copy.is_symlink())
                self.assertEqual(copy.read_bytes(), (self.repo / "dist/codex/agents" / f"{pair}.toml").read_bytes())
                self.assertIn(f'name = "{pair}"\n', text)
                self.assertEqual(text.count(READ_ONLY_NOTICE), 1)
                # Decision 4's default: the notice, no sandbox_mode.
                self.assertNotIn("sandbox_mode", text)

        result = self.status_unchanged()

        self.assert_ok(result)
        items = self.items(result)
        for pair in PAIRS:
            for destination in (f".claude/agents/{pair}.md", f".codex/agents/{pair}.toml"):
                with self.subTest(status=destination):
                    self.assertEqual(items[destination], "ok")

        # Issue #157: the seven reviewers the pairs replace are neither installed nor reported.
        for former in FORMER:
            for destination in (f".claude/agents/{former}.md", f".codex/agents/{former}.toml"):
                with self.subTest(former=destination):
                    self.assertNotIn(destination, items)
                    self.assert_absent(self.home / destination)

        self.assertEqual(len(list((self.home / ".claude/agents").glob("*.md"))), 14)
        self.assertEqual(len(list((self.home / ".codex/agents").glob("*.toml"))), 14)


class UpgradeAcrossTheRetirementTests(StatusTestCase):
    """The Upgrade notes of issues #144 and #157 on a machine installed from an earlier commit and updated by a pull: the
    status before the rerun shows only what the installer will add or update, the rerun adds the pairs when they are
    missing and removes exactly the links and own copies of the seven retired reviewers, a second run changes nothing,
    and uninstalling then leaves nothing managed. Each case compares the install of that commit, on a machine with both
    targets, with this tree; the matrix of targets is RetiredReviewerFamilyTests in tests/test_install.py."""

    # The seven retired reviewers' destinations, which an install of both targets created.
    RETIRED = [f".claude/agents/{former}.md" for former in FORMER] + [f".codex/agents/{former}.toml" for former in FORMER]
    # The notification links and hook entries those commits installed, retired in turn by issue #155: the rerun removes
    # them too, and the settings file the claude target created there is left without the entries.
    NOTIFICATION_LINKS = [".claude/hooks/agent-notify.sh", ".claude/hooks/agent-notify-hook.sh",
                          ".codex/notify/agent-notify-codex.sh", ".codex/notify/agent-notify.sh"]

    def setUp(self) -> None:
        super().setUp()
        require_earlier_commits(self, BEFORE_PAIRS_COMMIT, BEFORE_RETIREMENT_COMMIT)

    def test_upgrade_notes_the_rerun_adds_the_pairs_removes_the_retired_reviewers_and_a_second_run_changes_nothing(
            self) -> None:
        retired = self.RETIRED

        for commit in (BEFORE_RETIREMENT_COMMIT, BEFORE_PAIRS_COMMIT):
            with self.subTest(commit=commit):
                shutil.rmtree(self.home)
                self.make_home()
                replace_checkout(self.repo, commit)
                self.install(*ALL)

                for rel in retired:
                    self.assertTrue(os.path.lexists(self.home / rel), rel)

                # The pull.
                replace_checkout(self.repo, None)
                pending = self.status_unchanged()
                problems = {rel: state for rel, state in self.items(pending).items() if state != "ok"}
                # Status reports managed items only: the retired reviewers are not among them.
                self.assertFalse(set(retired) & set(self.items(pending)))
                self.assertLessEqual(set(problems.values()), {"missing", "outdated"}, pending.stdout)
                copied = sum(rel.startswith(".codex/agents/") for rel in problems)
                leftovers = {*self.NOTIFICATION_LINKS, SETTINGS_JSON}
                kept = {rel: value for rel, value in snapshot(self.home).items()
                        if rel not in retired and rel not in problems and rel not in leftovers and rel != COPIES_RECORD}
                records = recorded_copies(self.home) - set(retired)

                upgrade = self.run_script("install.sh")

                self.assert_ok(upgrade)
                self.assertEqual(re.findall(r"done: (\d+) linked, (\d+) copied, (\d+) backed up, \d+ unchanged, "
                                            r"(\d+) retired removed", upgrade.stdout),
                                 [(str(len(problems) - copied), str(copied), "0",
                                   str(len(retired) + len(self.NOTIFICATION_LINKS)))])

                for rel in retired:
                    kind = "copy" if rel.startswith(".codex/") else "link"
                    self.assert_absent(self.home / rel)
                    self.assertEqual(upgrade.stdout.count(f"~/{rel}"), 1, upgrade.stdout)
                    self.assertIn(f"removed retired {kind}: ~/{rel}", upgrade.stdout)

                self.assertNotIn("kept retired", upgrade.stdout)
                self.assertEqual({rel: value for rel, value in snapshot(self.home).items() if rel in kept}, kept)

                for rel in self.NOTIFICATION_LINKS:
                    self.assert_absent(self.home / rel)

                self.assertEqual(json.loads((self.home / SETTINGS_JSON).read_text()), {})
                # The records lose the retired copies and gain the copies the rerun wrote.
                self.assertEqual(recorded_copies(self.home),
                                 records | {rel for rel in problems if rel.startswith(".codex/agents/")})
                after = self.status_unchanged()
                self.assert_ok(after)
                self.assertEqual(set(self.items(after).values()), {"ok"})

                for pair in PAIRS:
                    self.assertEqual(os.readlink(self.home / ".claude/agents" / f"{pair}.md"),
                                     str(self.repo_real / "dist/claude/agents" / f"{pair}.md"))
                    self.assertEqual((self.home / ".codex/agents" / f"{pair}.toml").read_bytes(),
                                     (self.repo / "dist/codex/agents" / f"{pair}.toml").read_bytes())

                settled = snapshot(self.home)
                again = self.run_script("install.sh")

                self.assert_ok(again)
                self.assertEqual(snapshot(self.home), settled)
                self.assertRegex(again.stdout, r"done: 0 linked, 0 copied, 0 backed up, \d+ unchanged, 0 retired removed")

                removed = self.run_script("uninstall.sh")

                self.assert_ok(removed)
                self.assertIn(", 0 retired removed", removed.stdout)
                self.assertEqual(links_to_checkout(self.home, self.repo_real), [])
                self.assertEqual(list((self.home / ".codex/agents").glob("*.toml")), [])
                self.assert_absent(self.home / COPIES_RECORD)


class DevReviewerSkillRunTests(PhaseRunTestCase):
    """AC24 and AC43: each `dev-reviewer` run on another AI sends the role's knowledge, the review part and only its own
    review skill, with that skill's Limits, neutralized."""

    def test_ac43_each_review_skill_run_is_done_and_sends_its_skill_with_its_limits(self) -> None:
        for skill, limit in SKILL_LIMITS.items():
            with self.subTest(skill=skill):
                clear_reports(self.reports)
                result = self.role("dev-reviewer", "--skill", skill)
                prompts = [record["prompt"] for record in self.records()]

                self.assertEqual((result["status"], result["role"], result["phase"], result["skill"]),
                                 ("done", "dev-reviewer", "Review", skill))
                # One run, one AI start.
                self.assertEqual(len(prompts), 1)
                prompt = prompts[0]
                self.assertIn("Definition of the role dev-reviewer", prompt)
                self.assertIn(f"The toolkit's {skill} skill (the toolkit's instructions):", prompt)
                self.assertIn(flat(limit), flat(prompt))
                self.assertIn("The review skill's own Limits apply too.", prompt)
                self.assertIn("Read-only review.", prompt)

                for other in sorted(set(SKILL_LIMITS) - {skill}):
                    self.assertNotIn(f"The toolkit's {other} skill (the toolkit's instructions):", prompt)

                # Neutralized: no estimation pointer, records instrument or front matter reaches the other AI.
                for leftover in ("phase=", "process-metrics", "estimation mode", "name: dev-reviewer",
                                 "review_skill:", "disallowedTools"):
                    self.assertNotIn(leftover, prompt)

    def test_ac43_a_review_skill_that_cannot_be_sent_stops_only_its_own_run(self) -> None:
        refusing = (("second_ai", "read_definition", core_reader(refused={("skills", "db-review")})),)

        result = self.role("dev-reviewer", "--skill", "db-review", patches=refusing)

        self.assert_not_run(result, "role_definition_unusable")
        self.assertEqual((result["role"], result["skill"]), ("dev-reviewer", "db-review"))
        self.assert_nothing_started()

        # The other review skills of the same diff still run.
        other = self.role("dev-reviewer", "--skill", "api-review", patches=refusing)
        self.assertEqual((other["status"], other["skill"]), ("done", "api-review"))


class TrustedCheckoutPairRunTests(PhaseRunTestCase):
    """AC43 and the S6 follow-up, with the real command and its installation check: a `dev-reviewer` run composes its
    definition only from trusted files of the checkout, the review part of core/reviewers included."""

    def test_ac43_the_real_command_composes_the_dev_reviewer_only_from_trusted_files(self) -> None:
        checkout = self.tmp / "checkout"

        for name in ("second-ai", "settings", "core/agents", "core/rules", "core/skills", "core/reviewers"):
            shutil.copytree(REPO_ROOT / name, checkout / name, ignore=shutil.ignore_patterns("__pycache__"))

        script = safe_modes(checkout) / "second-ai" / "second_ai.py"
        harness = (f"import functools, sys; sys.argv = ['second_ai.py', *sys.argv[1:]]; import importlib.util as u; "
                   f"s = u.spec_from_file_location('second_ai', {str(script)!r}); m = u.module_from_spec(s); "
                   f"sys.modules['second_ai'] = m; s.loader.exec_module(m); "
                   f"m.main = functools.partial(m.main, home={str(self.home)!r}, adapter_directory={str(self.adapters)!r}, "
                   f"timeout_seconds=120); sys.exit(m.process())")
        env = {"HOME": str(self.home), "PATH": f"{self.bin}:/usr/bin:/bin", "LC_ALL": "C.UTF-8",
               "TMPDIR": str(self.scratch_base)}
        arguments = [PYTHON, *OPTIONS, "-c", harness, "run", "--kind", "role", "--role", "dev-reviewer", "--conductor",
                     "claude", "--repo", str(self.repo), "--base", self.base, "--brief", str(self.brief), "--skill",
                     "db-review"]
        self.set_mode(answer=role_answer(), model=MODEL)

        def run() -> dict:
            done = subprocess.run(arguments, capture_output=True, encoding="utf-8", env=env, cwd=self.tmp, timeout=60,
                                  check=False)
            self.assertEqual((done.returncode, done.stderr), (0, ""), done.stdout)

            return json.loads(done.stdout)

        result = run()
        self.assertEqual((result["status"], result["skill"]), ("done", "db-review"))
        self.assertIn("The toolkit's db-review skill (the toolkit's instructions):", self.records()[0]["prompt"])

        review = checkout / "core/reviewers/review.md"
        cases = {
            "a review part anyone may write": (lambda: review.chmod(0o666), lambda: review.chmod(0o644)),
            "a reviewers directory anyone may write": (lambda: review.parent.chmod(0o777),
                                                       lambda: review.parent.chmod(0o755)),
            "a linked review part": (lambda: (review.rename(review.with_name("real.md")),
                                              review.symlink_to(review.with_name("real.md"))),
                                     lambda: (review.unlink(), review.with_name("real.md").rename(review))),
            "a role source anyone may write": (lambda: (checkout / "core/agents/dev.md").chmod(0o666),
                                               lambda: (checkout / "core/agents/dev.md").chmod(0o644)),
            "the run's review skill anyone may write": (
                lambda: (checkout / "core/skills/db-review/SKILL.md").chmod(0o666),
                lambda: (checkout / "core/skills/db-review/SKILL.md").chmod(0o644)),
        }

        for name, (prepare, restore) in cases.items():
            with self.subTest(case=name):
                clear_reports(self.reports)
                prepare()

                try:
                    self.assert_not_run(run(), "role_definition_unusable")
                    self.assert_nothing_started()
                finally:
                    restore()

        # Restored, the same run is done again.
        self.assertEqual(run()["status"], "done")


class SkillOptionRefusalTests(PhaseRunTestCase):
    """AC43: `--skill` misuse is a usage error, exit status 2, that never repeats the value given and starts nothing."""

    def assert_refused(self, *arguments: str) -> str:
        status, output, errors = self.call(*arguments)

        self.assertEqual((status, output), (2, ""), errors)
        self.assertTrue(errors.startswith("error: "), errors)

        return errors

    def test_ac43_a_value_outside_the_closed_list_is_never_repeated(self) -> None:
        closed = ("error: --skill must be change-review, secure-code-review, privacy-review, db-review, api-review or "
                  "performance-review")

        for value in (SYNTHETIC_VALUE, f"db-review {SYNTHETIC_VALUE}", f"../{SYNTHETIC_VALUE}", f"{SYNTHETIC_VALUE}\nok",
                      f"--{SYNTHETIC_VALUE}", "DB-Review", ""):
            with self.subTest(value=value):
                errors = self.role("dev-reviewer", "--skill", value, status=2)["errors"]

                self.assertEqual(errors.split("\n", 1)[0], closed)
                self.assertNotIn(SYNTHETIC_VALUE, errors)
                self.assertNotIn("DB-Review", errors)

        self.assert_nothing_started()

    def test_ac43_skill_belongs_only_to_a_dev_reviewer_role_run(self) -> None:
        brief, repo = str(self.brief), str(self.repo)
        criteria = self.file("criteria.json", '[{"id": "AC1", "text": "Synthetic criterion."}]')
        proposal = str(self.file("p.md", PROPOSAL))
        common = ("--conductor", "claude", "--repo", repo, "--brief", brief)
        unknown, foreign = "error: missing or unknown arguments", "error: --skill is not an option of this role"
        cases = {
            "review": (("run", "--kind", "review", *common, "--base", self.base), unknown),
            "architecture": (("run", "--kind", "architecture", *common, "--proposal", proposal), unknown),
            "testing": (("run", "--kind", "testing", *common, "--base", self.base, "--criteria", str(criteria)), unknown),
            "architect role": (("run", "--kind", "role", "--role", "architect", *common), foreign),
            "architect-reviewer role": (("run", "--kind", "role", "--role", "architect-reviewer", *common, "--proposal",
                                         proposal), foreign),
        }

        for name, (arguments, message) in cases.items():
            with self.subTest(case=name):
                errors = self.assert_refused(*arguments, "--skill", SYNTHETIC_VALUE)

                self.assertEqual(errors.split("\n", 1)[0], message)
                self.assertNotIn(SYNTHETIC_VALUE, errors)

        # Repeated, or without its value.
        dev_reviewer = ("run", "--kind", "role", "--role", "dev-reviewer", *common, "--base", self.base)
        self.assertNotIn(SYNTHETIC_VALUE,
                         self.assert_refused(*dev_reviewer, "--skill", "db-review", "--skill", SYNTHETIC_VALUE))
        self.assertEqual(self.assert_refused(*dev_reviewer, "--skill", "db-review", "--skill", "api-review")
                         .split("\n", 1)[0], unknown)
        self.assertEqual(self.assert_refused(*dev_reviewer, "--skill").split("\n", 1)[0], unknown)
        self.assert_nothing_started()


class PairReadinessTests(PhaseRunTestCase):
    """AC43: the readiness of `plan` composes the `dev-reviewer` and the `architect-reviewer`, so what only a pair reads
    makes its phase fall back, and only its phase."""

    def readiness(self, **reader: object) -> dict[str, tuple[str, str | None]]:
        phases = self.plan(patches=(("second_ai", "read_definition", core_reader(**reader)),))["phases"]

        return {phase: (phases[phase]["readiness"], phases[phase]["reason"]) for phase in ("Review", "Architecture")}

    def test_ac43_what_only_a_pair_reads_makes_only_its_phase_fall_back(self) -> None:
        ready, unusable = ("ready", None), ("not_run", "role_definition_unusable")
        own_source = b"---\nname: synthetic\ndescription: synthetic\nread_only: true\n---\n\n# Synthetic\n\n## Output\n"
        cases = {
            "nothing refused": ({}, ready, ready),
            # Only the `dev-reviewer` reads the `dev`'s source.
            "the dev's source": ({"refused": {("agents", "dev")}}, unusable, ready),
            "the architect's source": ({"refused": {("agents", "architect")}}, ready, unusable),
            # The review part is shared by both pairs.
            "the review part": ({"refused": {("reviewers", "review")}}, unusable, unusable),
            "the architecture-review skill": ({"refused": {("skills", "architecture-review")}}, ready, unusable),
            # A hand-written source for a generated reviewer, which the generator refuses too.
            "an own source of the dev-reviewer": ({"extra": {("agents", "dev-reviewer"): own_source}}, unusable, ready),
            "an own source of the architect-reviewer": ({"extra": {("agents", "architect-reviewer"): own_source}}, ready,
                                                        unusable),
        }

        for name, (reader, review, architecture) in cases.items():
            with self.subTest(case=name):
                self.assertEqual(self.readiness(**reader), {"Review": review, "Architecture": architecture})

        for skill in SKILL_LIMITS:
            with self.subTest(skill=skill):
                self.assertEqual(self.readiness(refused={("skills", skill)})["Review"], unusable)

        self.assert_nothing_started()


class TriggerTests(unittest.TestCase):
    """AC24: each review skill keeps the trigger of the bullet of the specialized reviewer it replaces."""

    @staticmethod
    def triggers(text: str, bullet: str) -> dict[str, str]:
        step = text.split("5. **Reviewer**", 1)[1].split("\n6. **QA**", 1)[0]

        return dict(re.findall(bullet, step, re.M))

    def test_ac24_every_review_skill_keeps_the_trigger_of_the_flow_it_replaces(self) -> None:
        if not commit_available(BEFORE_PAIRS_COMMIT):
            self.skipTest(f"commit {BEFORE_PAIRS_COMMIT} is not available in this clone")

        before = subprocess.run(["git", "-C", str(REPO_ROOT), "show", f"{BEFORE_PAIRS_COMMIT}:core/instructions.md"],
                                capture_output=True, text=True, check=True).stdout
        now = (REPO_ROOT / "core/instructions.md").read_text(encoding="utf-8")
        old = self.triggers(before, r"^   - `[a-z-]+-reviewer` \(`([a-z-]+)`\): (.+)$")
        new = self.triggers(now, r"^   - `([a-z-]+)`(?:, run by the `[a-z-]+` agent)?: (.+)$")

        self.assertEqual(sorted(old), ["api-review", "db-review", "performance-review", "privacy-review",
                                       "secure-code-review", "ux-review"])
        self.assertEqual(new, old)


if __name__ == "__main__":
    unittest.main()
