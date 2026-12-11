"""QA acceptance tests of the questions-file template of the `discovery` skill (issue #127, decision record 0013).

The template shown to the `po` and the `analyst` is checked against the skill's own reading rules: every answer it
shows passes its `Type` check, every theme groups at least one question (AC2) and the file carries no contact data
(AC5). Text tests only, in the fast tier; the installed view is in `test_discovery_installed_acceptance`.
"""

from __future__ import annotations

import re
import unittest

from test_discovery import questions, template
from test_question_filter_acceptance import read

CONTACT_DATA = re.compile(r"@|https?://|\+?\d[\d ()-]{7,}\d")


class QuestionsTemplateSelfCheckTests(unittest.TestCase):
    """AC2 and AC5: the template shown to the roles passes the skill's own Type check and carries no contact data."""

    def setUp(self) -> None:
        self.template = template(read("core/skills/discovery/SKILL.md"))
        self.questions = questions(self.template)

    def test_ac2_every_answer_in_the_template_passes_its_own_type_check(self) -> None:
        answered = [(number, fields) for number, fields in self.questions if fields["Answer"]]

        self.assertGreaterEqual(len(answered), 1)

        for number, fields in answered:
            with self.subTest(question=number):
                kind, answer = fields["Type"], fields["Answer"]

                if kind == "yes/no":
                    self.assertRegex(answer, r"^(yes|no)\b")
                elif kind.startswith("choice ("):
                    options = [option.strip() for option in kind[len("choice ("):-1].split("|")]
                    self.assertTrue(any(answer == option or answer.startswith(option + " ") for option in options),
                                    f"{answer!r} is not one of {options}")
                elif kind.startswith("number ("):
                    self.assertRegex(answer, r"^\d+(\.\d+)?\b")
                else:
                    self.assertEqual(kind, "text")

    def test_ac2_every_theme_of_the_template_groups_at_least_one_question(self) -> None:
        themes = re.split(r"(?m)^## ", self.template)[1:]

        self.assertEqual(themes[0].split("\n", 1)[0], "Status")
        for theme in themes[1:]:
            with self.subTest(theme=theme.split("\n", 1)[0]):
                self.assertRegex(theme, r"(?m)^### Q\d+\. ")

    def test_ac5_the_template_carries_no_contact_data(self) -> None:
        # ISO dates are removed first: they would read as a phone number; an email, a link or a phone number match.
        self.assertIsNone(CONTACT_DATA.search(re.sub(r"\b\d{4}-\d{2}-\d{2}\b", "<date>", self.template)))


if __name__ == "__main__":
    unittest.main()
