"""Acceptance test of test-first development as installed (issue #153, independent QA).

The Dev's module pins the texts in core/ and dist/. This test installs the Claude target into a temporary HOME with the
real install.sh and checks that the names the installed `testing` rule's "Test first" section uses (the `debugger`
agent of AC2, the `safe-refactor` skill of AC3) resolve to installed files. The rules are outside the by-name scan of
test_by_name_references_acceptance, which reads CLAUDE.md, the agents and the skills only. The developer's HOME is
never used.
"""

from __future__ import annotations

import unittest

from test_by_name_references_acceptance import ByNameReferenceTestCase, references
from test_dev_test_first_acceptance import section

# Names the "Test first" section uses, each resolving to an installed agent or skill.
SECTION_NAMES = {("agent", "debugger"), ("skill", "safe-refactor")}


class InstalledTestFirstTests(ByNameReferenceTestCase):
    def setUp(self) -> None:
        super().setUp()
        self.install()

    def test_the_names_in_the_installed_test_first_section_resolve_to_installed_files(self) -> None:
        rule = self.destination("rule", "testing").read_text(encoding="utf-8")
        named = references(section(rule, "Test first"))

        self.assertLessEqual(SECTION_NAMES, named)

        for kind, name in sorted(named):
            with self.subTest(kind=kind, name=name):
                self.assertTrue(self.destination(kind, name).is_file(), f"the `{name}` {kind} is not installed")


if __name__ == "__main__":
    unittest.main()
