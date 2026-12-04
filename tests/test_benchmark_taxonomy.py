"""Tests for the role taxonomy (benchmark/bench/taxonomy.py, issue #90 AC4 and AC5) and for the import
boundary of the shared measurement modules (decision record 0007)."""

from __future__ import annotations

import ast
import re
import sys
import unittest

from benchmark_support import BENCH_DIR, REPO_ROOT

sys.path.insert(0, str(BENCH_DIR))

from bench.taxonomy import AGENT_ROLES, MAIN, OTHER, ROLES, role_of  # noqa: E402

SHARED_MODULES = ("taxonomy", "prices", "csvio", "transcripts", "reconcile", "stats")
RECORDS = REPO_ROOT / "core/skills/process-metrics/references/records-v1.md"


class TaxonomyTests(unittest.TestCase):
    def test_ac4_agent_roles_are_exactly_the_agent_definitions(self) -> None:
        agents = {path.stem for path in (REPO_ROOT / "core/agents").glob("*.md")}

        self.assertEqual(len(AGENT_ROLES), 19)
        self.assertEqual(set(AGENT_ROLES), agents)
        self.assertEqual(ROLES, (MAIN, *AGENT_ROLES, OTHER))

    def test_ac4_roles_follow_the_records_v1_role_vocabulary_in_order(self) -> None:
        line = next(line for line in RECORDS.read_text(encoding="utf-8").splitlines() if line.startswith("- `role`:"))

        self.assertEqual(tuple(re.findall(r"`([a-z-]+)`", line)[1:]), ROLES)

    def test_ac5_unknown_subagent_types_are_other(self) -> None:
        for value in ("general-purpose", "plugin:reviewer", "Reviewer", "reviewer ", "", "main", "other", None, 3, ["qa"]):
            with self.subTest(value=value):
                self.assertEqual(role_of(value), OTHER)

        for role in AGENT_ROLES:
            self.assertEqual(role_of(role), role)


class SharedModuleImportTests(unittest.TestCase):
    """The shared modules import only the standard library and each other, so #82 and #83 can reuse them."""

    def test_shared_modules_import_only_stdlib_and_each_other(self) -> None:
        allowed = set(sys.stdlib_module_names) | {"__future__"}
        shared = {f"bench.{name}" for name in SHARED_MODULES}

        for name in SHARED_MODULES:
            tree = ast.parse((BENCH_DIR / "bench" / f"{name}.py").read_text(encoding="utf-8"))

            for node in ast.walk(tree):
                if isinstance(node, ast.Import):
                    modules = [alias.name for alias in node.names]
                elif isinstance(node, ast.ImportFrom):
                    self.assertEqual(node.level, 0, f"{name}: relative import")
                    modules = [node.module or ""]
                else:
                    continue

                for module in modules:
                    with self.subTest(module=name, imports=module):
                        self.assertTrue(module in shared or module.split(".")[0] in allowed, module)


if __name__ == "__main__":
    unittest.main()
