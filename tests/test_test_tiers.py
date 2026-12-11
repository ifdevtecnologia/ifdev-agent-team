"""The two test tiers and the CI workflow that runs them (issue #173): tests/tiers.txt classifies every
test module, scripts/fast_tests.sh runs the fast tier, and .github/workflows/validate.yml runs the fast
tier on pull requests, only the lint on pushes to main and the full suite with coverage and Sonar on the
weekly schedule and manual runs."""

from __future__ import annotations

import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
TIERS = REPO_ROOT / "tests/tiers.txt"
RUNNER = REPO_ROOT / "scripts/fast_tests.sh"
WORKFLOW = REPO_ROOT / ".github/workflows/validate.yml"
TIER_NAMES = ("fast", "full")


def tier_entries(text: str) -> list[list[str]]:
    """The fields of each line that is neither blank nor a comment."""
    lines = (line.strip() for line in text.splitlines())

    return [line.split() for line in lines if line and not line.startswith("#")]


class TierPartitionTests(unittest.TestCase):
    def setUp(self) -> None:
        self.entries = tier_entries(TIERS.read_text(encoding="utf-8"))

    def test_every_line_names_a_known_tier_and_one_module(self) -> None:
        for fields in self.entries:
            with self.subTest(line=" ".join(fields)):
                self.assertEqual(len(fields), 2)
                self.assertIn(fields[0], TIER_NAMES)
                self.assertRegex(fields[1], r"^test[a-z0-9_]*$")

    def test_every_test_module_is_in_exactly_one_tier(self) -> None:
        listed = [fields[-1] for fields in self.entries]
        # The pattern of `unittest discover`, so every module the full suite runs is classified.
        modules = sorted(path.stem for path in (REPO_ROOT / "tests").glob("test*.py"))

        self.assertEqual(sorted(name for name in set(listed) if listed.count(name) > 1), [], "listed more than once")
        self.assertEqual(sorted(set(modules) - set(listed)), [], "not classified in tests/tiers.txt")
        self.assertEqual(sorted(set(listed) - set(modules)), [], "listed but missing from tests/")

    def test_both_tiers_hold_modules(self) -> None:
        tiers = {fields[0] for fields in self.entries}

        self.assertEqual(tiers, set(TIER_NAMES))


class FastRunnerTests(unittest.TestCase):
    """scripts/fast_tests.sh in a fixture with its own tests/ directory and tiers.txt."""

    def setUp(self) -> None:
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name) / "repo with spaces"
        (self.root / "scripts").mkdir(parents=True)
        (self.root / "tests").mkdir()
        shutil.copy2(RUNNER, self.root / "scripts/fast_tests.sh")
        # Imported by the fast modules, as the real tests import their support modules.
        self.write_test("fixture_support.py", "VALUE = 1\n")
        for name in ("test_alpha", "test_gamma"):
            self.write_test(f"{name}.py", self.module("self.assertEqual(fixture_support.VALUE, 1)"))
        self.write_test("test_beta.py", self.module("self.fail('a full-only module ran')"))

    def write_test(self, name: str, text: str) -> None:
        (self.root / "tests" / name).write_text(text, encoding="utf-8")

    @staticmethod
    def module(body: str) -> str:
        return f"import unittest\n\nimport fixture_support\n\n\nclass T(unittest.TestCase):\n    def test_it(self):\n        {body}\n"

    def run_runner(self, tiers: str, *args: str) -> subprocess.CompletedProcess[str]:
        (self.root / "tests/tiers.txt").write_text(tiers, encoding="utf-8")
        env = {key: value for key, value in os.environ.items() if key != "PYTHONPATH"}

        return subprocess.run(["bash", str(self.root / "scripts/fast_tests.sh"), *args], cwd=tempfile.gettempdir(),
                              env=env, capture_output=True, text=True, timeout=60, check=False)

    def test_runs_only_the_fast_modules_including_a_last_line_without_newline(self) -> None:
        result = self.run_runner("# comment\n\nfast test_alpha\nfull test_beta\nfast test_gamma", "-v")

        self.assertEqual(result.returncode, 0, result.stderr)
        # `(module.T.test_it)` from Python 3.11, `test_it (module.T)` on 3.9 and 3.10.
        self.assertRegex(result.stderr, r"\(test_alpha\.T(?:\.test_it)?\) \.\.\. ok")
        self.assertRegex(result.stderr, r"\(test_gamma\.T(?:\.test_it)?\) \.\.\. ok")
        self.assertNotIn("test_beta", result.stderr)
        self.assertIn("Ran 2 tests", result.stderr)

    def test_a_failing_fast_module_fails_the_run(self) -> None:
        result = self.run_runner("fast test_alpha\nfast test_beta\n")

        self.assertNotEqual(result.returncode, 0)
        self.assertIn("a full-only module ran", result.stderr)

    def test_an_empty_fast_tier_is_an_error(self) -> None:
        result = self.run_runner("# nothing fast\nfull test_beta\n")

        self.assertEqual(result.returncode, 1)
        self.assertIn("error: no fast modules in", result.stderr)
        self.assertNotIn("Ran ", result.stderr)


class WorkflowTests(unittest.TestCase):
    """The tiers in .github/workflows/validate.yml."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
        cls.jobs = cls.workflow["jobs"]

    def steps(self, job: str) -> dict[str, dict]:
        """The steps of a job by name, or by action without the pinned version for unnamed steps."""
        return {step.get("name", step.get("uses", "").split("@")[0]): step for step in self.jobs[job]["steps"]}

    def test_triggers(self) -> None:
        # PyYAML reads the bare key `on` as the boolean true.
        triggers = self.workflow[True]

        self.assertEqual(set(triggers), {"pull_request", "push", "schedule", "workflow_dispatch"})
        self.assertEqual(triggers["push"], {"branches": ["main"]})
        self.assertEqual(len(triggers["schedule"]), 1)
        self.assertRegex(triggers["schedule"][0]["cron"], r"^\d+ \d+ \* \* \d$", "weekly")

    def test_a_new_pull_request_run_cancels_the_previous_one_and_other_events_are_not_grouped(self) -> None:
        concurrency = self.workflow["concurrency"]

        self.assertEqual(concurrency["cancel-in-progress"], "${{ github.event_name == 'pull_request' }}")
        self.assertEqual(concurrency["group"],
                         "${{ github.workflow }}-${{ github.event_name == 'pull_request' && github.ref || github.run_id }}")

    def test_pull_requests_run_lint_validator_and_fast_tests_without_coverage(self) -> None:
        job = self.jobs["checks"]
        steps = self.steps("checks")

        self.assertEqual(job["if"], "github.event_name == 'pull_request' || github.event_name == 'push'")
        for name in ("ShellCheck", "Ruff"):
            self.assertNotIn("if", steps[name], f"{name} runs on pushes to main too")
        for name in ("Bash syntax", "Static validation", "Fast tests"):
            self.assertEqual(steps[name]["if"], "github.event_name == 'pull_request'", name)
        self.assertEqual(steps["Fast tests"]["run"], "bash scripts/fast_tests.sh -v")
        # Without the history, the fast tier's golden tests skip instead of running.
        self.assertEqual(steps["actions/checkout"]["with"]["fetch-depth"], 0)
        self.assertEqual([name for name, step in steps.items() if "coverage" in step.get("run", "")], [])
        self.assertEqual([step["uses"] for step in job["steps"]
                          if step.get("uses", "").startswith("actions/upload-artifact")], [])

    def test_schedule_and_manual_runs_run_the_full_suite_with_coverage_then_sonar(self) -> None:
        job = self.jobs["full"]
        steps = self.steps("full")

        self.assertEqual(job["if"], "github.event_name == 'schedule' || github.event_name == 'workflow_dispatch'")
        self.assertEqual(job["timeout-minutes"], 60)
        self.assertIn("coverage run -m unittest discover -s tests -v", steps["Tests with coverage"]["run"])
        self.assertEqual(self.jobs["sonar"]["needs"], "full")

    def test_sonar_runs_only_for_main(self) -> None:
        # `needs: full` also skips it on pull requests and pushes; the ref keeps a manual run on another
        # branch from handing the token to that branch's code.
        self.assertEqual(self.jobs["sonar"]["if"], "github.ref == 'refs/heads/main'")

    def test_actions_are_pinned_and_the_token_never_persists(self) -> None:
        self.assertEqual(self.workflow["permissions"], {"contents": "read"})
        for job, definition in self.jobs.items():
            for step in definition["steps"]:
                if "uses" not in step:
                    continue

                with self.subTest(job=job, step=step["uses"]):
                    self.assertRegex(step["uses"], r"@[0-9a-f]{40}$")
                    if step["uses"].startswith("actions/checkout@"):
                        self.assertIs(step["with"]["persist-credentials"], False)

    def test_only_the_sonar_scanner_step_receives_the_sonar_token(self) -> None:
        holders = [(job, step.get("name", step.get("uses"))) for job, definition in self.jobs.items()
                   for step in definition["steps"] if "SONAR_TOKEN" in yaml.safe_dump(step)]
        scanner = self.steps("sonar")["SonarQube Cloud analysis"]

        self.assertEqual(holders, [("sonar", "SonarQube Cloud analysis")])
        self.assertTrue(scanner["uses"].startswith("SonarSource/sonarqube-scan-action@"))
        self.assertEqual(scanner["env"], {"SONAR_TOKEN": "${{ secrets.SONAR_TOKEN }}"})
        # The job sees only whether the secret exists, never its value.
        self.assertEqual(self.jobs["sonar"]["env"], {"SONAR_ENABLED": "${{ secrets.SONAR_TOKEN != '' }}"})
        for job, definition in self.jobs.items():
            if job == "sonar":
                continue

            with self.subTest(job=job):
                self.assertNotIn("SONAR", yaml.safe_dump({key: value for key, value in definition.items()
                                                          if key != "steps"}))
        self.assertNotIn("SONAR", yaml.safe_dump({key: value for key, value in self.workflow.items()
                                                  if key != "jobs"}))

    def test_secrets_appear_only_in_the_two_allowed_places(self) -> None:
        def mentions(node: object, path: tuple) -> list[tuple]:
            if isinstance(node, dict):
                found = [path + (key,) for key in node if re.search("secrets", str(key), re.IGNORECASE)]

                return found + [hit for key, value in node.items() for hit in mentions(value, path + (key,))]

            if isinstance(node, list):
                return [hit for index, value in enumerate(node) for hit in mentions(value, path + (index,))]

            return [path] if re.search("secrets", str(node), re.IGNORECASE) else []

        scanner = [step.get("name") for step in self.jobs["sonar"]["steps"]].index("SonarQube Cloud analysis")

        self.assertEqual(len(re.findall("secrets", yaml.safe_dump(self.workflow), re.IGNORECASE)), 2)
        self.assertEqual(sorted(mentions(self.workflow, ()), key=str),
                         sorted([("jobs", "sonar", "env", "SONAR_ENABLED"),
                                 ("jobs", "sonar", "steps", scanner, "env", "SONAR_TOKEN")], key=str))

    def test_the_sonar_job_has_only_the_expected_keys(self) -> None:
        self.assertEqual(set(self.jobs["sonar"]), {"needs", "if", "runs-on", "timeout-minutes", "env", "steps"})


if __name__ == "__main__":
    unittest.main()
