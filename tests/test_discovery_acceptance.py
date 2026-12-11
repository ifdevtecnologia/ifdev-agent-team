"""Acceptance tests of discovery from meeting transcripts and notes (issue #127, decision record 0013).

The `po` and the `analyst` cite the `discovery` skill and gain one step after the question filter of issue #125 (AC1,
AC3, AC4); the `po` is the only writer of the questions file and the `analyst` stays read-only, returning its questions
for a `po` invocation the main agent starts (AC2, AC3); the text lives in the tool-neutral sources and in every
generated target, `docs/team.md` explains the use, the decision record is accepted and the changelog announces it
(AC6). Expected phrases are literal on purpose.
"""

from __future__ import annotations

import re
import unittest

from test_question_filter_acceptance import FILTER, REPO_ROOT, changelog_entries, flat, read, section, targets
from test_role_knowledge_skills import frontmatter

AGENTS = ("analyst", "po")
CITATION = "the `discovery` skill"
KNOWLEDGE = {
    "analyst": "Discovery from meeting transcripts and notes: the `discovery` skill (what was decided, left open and"
               " not discussed; the questions file the product owner keeps and how its answers are read).",
    "po": "Discovery from meeting transcripts and notes: the `discovery` skill (what was decided, left open and not"
          " discussed; the questions file you write and read back).",
}
# F6 of the architecture review: the full step sentences, pinned.
STEPS = {
    "analyst": "When the sources include a meeting transcript, notes or a questions file, follow the `discovery` skill:"
               " separate what was decided, what stayed open and what was not discussed, mark the gaps in the scope,"
               " read the answers already given as a source, and return the blocking questions that passed the filter"
               " in the file's format; the main agent then starts the `po` to append them unchanged, or takes them to"
               " the user in the chat when no file is named. You do not write the file.",
    "po": "When the sources include a meeting transcript or notes, or the output location has a questions file, follow"
          " the `discovery` skill: separate what was decided, what stayed open and what was not discussed, mark the gaps"
          " in the scope, re-read the file right before writing and append the blocking questions that passed the"
          " filter (never renumber or edit an answer), apply the answers of an earlier run and say which stories they"
          " unblocked and which questions stay open, and append unchanged the questions the main agent hands you from"
          " the `analyst`.",
}
ANALYST_OUTPUT = ("**Discovery:**", "what was decided, what stayed open and what was not discussed",
                  "the answers applied and the slices they unblocked", "the questions still open",
                  "the new questions in the file's format, for the `po` invocation the main agent starts to append them",
                  # F13 of the issue's reviews: the trigger reaches the main agent through the report.
                  "for the `po` invocation the main agent starts to append them and record the answers applied, also"
                  " when there are no new questions")
PO_LIMITS = ("Write only product artifacts (vision notes, personas, epics, stories, backlog, roadmap, questions file)"
             " inside the output location the main agent named.")
PO_OUTPUT = ("In a discovery, also the path of the questions file and, by id, the answers applied with the stories they"
             " unblocked and the questions still open, new or needing clarification.")
READ_ONLY_NOTICE = "This role is read-only, and Codex does not enforce it"

TEAM = {
    "Main agent": "In a discovery, it names the location of the questions file and of the transcript, and starts the"
                  " `po` to append the `analyst`'s questions and record the answers the `analyst` applied.",
    "Product owner": "In a discovery from a meeting transcript or notes, it writes the questions file the"
                     " [`discovery`](../core/skills/discovery/SKILL.md) skill defines, in the product location the main"
                     " agent names, versioned and delivered through the pull request like its other files; you answer"
                     " in the file and the role reads the answers on its next run.",
    "Analyst": "It reads the answers of the questions file as a source and returns its own blocking questions in the"
               " file's format; it stays read-only. When a file is named, the main agent starts a `po` invocation to"
               " append them unchanged and record the answers the `analyst` applied, also when no `po` ran for the"
               " task; without a file, the questions go to you in the chat as before.",
}
# F5 and F6 of the issue's reviews: what the file keeps, how personal data leaves it and whose the legal basis is.
TEAM_PRIVACY = ("The questions file is versioned with the repository and kept in its history: leave names, contacts and"
                " personal remarks out of it.",
                "When an answer carries personal data, the role recommends removing or redacting it, since the Git"
                " history and the pull request keep earlier versions, and at your explicit request the `po` replaces it"
                " in the answer.",
                "The legal basis for processing meeting content is the responsibility of the product's owner, outside"
                " the toolkit.")
TEAM_ROLES = {
    "Product owner": "the questions file of a discovery",
    "Analyst": "reads the answers of the questions file and returns its questions in its format",
}
ADR = "docs/decisions/0013-discovery-questions-file.md"
CHANGELOG_ADDED = "`discovery` skill, hidden"
CHANGELOG_CHANGED = "The `po` and `analyst` agents accept meeting transcripts and notes as a source"


def team_bullet(text: str, role: str) -> str:
    match = re.search(rf"^- \*\*{re.escape(role)}:\*\* (.*)$", text, re.MULTILINE)

    return match.group(1) if match else ""


def unreleased_upgrade(changelog: str) -> str:
    unreleased = changelog.split("\n## Unreleased\n", 1)[1].split("\n## ", 1)[0]

    return unreleased.split("\n### Upgrade\n", 1)[1]


class AgentTextTests(unittest.TestCase):
    """AC1, AC3 and AC4 in each source and in every generated target (AC6)."""

    def test_each_agent_cites_the_skill_in_its_knowledge(self) -> None:
        for agent in AGENTS:
            for path, text in targets(agent).items():
                with self.subTest(file=path):
                    self.assertIn(KNOWLEDGE[agent], flat(section(text, "Knowledge")))

    def test_each_agent_has_the_pinned_discovery_step(self) -> None:
        for agent in AGENTS:
            for path, text in targets(agent).items():
                with self.subTest(file=path):
                    self.assertIn(STEPS[agent], flat(section(text, "How to work")))

    def test_the_discovery_step_comes_after_the_question_filter(self) -> None:
        # AC4: only questions that passed the filter of issue #125 reach the file.
        for agent in AGENTS:
            for path, text in targets(agent).items():
                work = flat(section(text, "How to work"))

                with self.subTest(file=path):
                    self.assertLess(work.index(FILTER), work.index(CITATION))

    def test_the_analyst_reports_its_discovery_for_the_append_invocation(self) -> None:
        for path, text in targets("analyst").items():
            output = flat(section(text, "Output"))

            with self.subTest(file=path):
                for phrase in ANALYST_OUTPUT:
                    self.assertIn(phrase, output)

    def test_the_po_writes_the_questions_file_as_a_product_artifact_and_reports_it(self) -> None:
        for path, text in targets("po").items():
            with self.subTest(file=path):
                self.assertIn(PO_LIMITS, flat(section(text, "Limits")))
                self.assertIn(PO_OUTPUT, flat(section(text, "Output")))

    def test_only_the_po_and_the_analyst_cite_the_skill(self) -> None:
        # The `ux` agent reads the file in issue #159, not here.
        citing = sorted(path.stem for path in (REPO_ROOT / "core/agents").glob("*.md")
                        if CITATION in path.read_text(encoding="utf-8"))

        self.assertEqual(citing, sorted(AGENTS))


class ReadOnlyAnalystTests(unittest.TestCase):
    """Decision 2 (AC2): the `analyst` stays read-only in its source and in both targets."""

    def test_the_analyst_source_stays_read_only(self) -> None:
        source = read("core/agents/analyst.md")

        self.assertIs(frontmatter(source)["read_only"], True)
        self.assertIn("- Read-only. Use the shell only for inspection", source)

    def test_claude_blocks_the_edit_tools_of_the_analyst(self) -> None:
        head = read("dist/claude/agents/analyst.md").split("\n---\n", 1)[0]

        self.assertIn("\ntools: Read, Glob, Grep, Bash\n", head)
        self.assertIn("\ndisallowedTools: Write, Edit", head)

    def test_codex_tells_the_analyst_it_is_read_only(self) -> None:
        self.assertIn(READ_ONLY_NOTICE, read("dist/codex/agents/analyst.toml"))


class DocsTests(unittest.TestCase):
    """AC6: `docs/team.md` explains the use, the layout lists the skill and the decision record is accepted."""

    def setUp(self) -> None:
        self.team = read("docs/team.md")

    def test_the_team_page_explains_the_discovery_for_each_role(self) -> None:
        for role, sentence in TEAM.items():
            with self.subTest(role=role):
                self.assertIn(sentence, team_bullet(self.team, role))

    def test_the_team_page_discloses_what_the_file_keeps(self) -> None:
        bullet = team_bullet(self.team, "Product owner")

        for sentence in TEAM_PRIVACY:
            with self.subTest(sentence=sentence):
                self.assertIn(sentence, bullet)

    def test_the_roles_table_says_what_each_role_does_with_the_file(self) -> None:
        for role, phrase in TEAM_ROLES.items():
            row = next(line for line in self.team.splitlines() if line.startswith(f"| {role} |"))

            with self.subTest(role=role):
                self.assertIn(phrase, row.split(" | ")[2])

    def test_the_skills_paragraph_lists_fifteen_hidden_role_skills_with_discovery(self) -> None:
        skills = flat(section(self.team, "Skills"))

        self.assertIn("Fifteen hidden role skills", skills)
        self.assertIn("[`discovery`](../core/skills/discovery/SKILL.md) (the `po`, which writes the questions file, and"
                      " the `analyst`)", skills)

    def test_the_layout_lists_the_skill_and_the_live_counts(self) -> None:
        development = flat(read("docs/development.md"))
        installation = flat(read("docs/installation.md"))

        for phrase in ("(forty-nine links)", "the fifteen hidden skills of the roles' knowledge", "tech-writing,"
                       " debugging, discovery)", "thirty-one links and fourteen copies", "the twenty-six skills;"
                       " work-session, delivery and the fifteen role skills have agents/openai.yaml"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, development)

        for phrase in ("forty-nine links for `claude`, and for `codex` thirty-one links",
                       "(forty-nine for `claude`, including the opt-in Codex notify adapter, and thirty-one for"
                       " `codex`"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, installation)

    def test_the_decision_record_is_accepted(self) -> None:
        record = read(ADR)

        self.assertTrue(record.startswith("# 0013. Discovery from transcripts and notes with a questions file\n"))
        self.assertRegex(record, r"(?m)^- \*\*Status:\*\* Accepted \(2026-12-11\)$")
        self.assertIn("- **Issue:** #127.", record)

        for heading in ("## Context", "## Decision", "## Consequences", "## Revisit when"):
            with self.subTest(heading=heading):
                self.assertIn(f"\n{heading}\n", record)

        for decision in ("1. **Single source.**", "2. **One writer, one place (owner's decision).**",
                         "3. **The `analyst`'s questions (owner's decision).**", "4. **Filter first.**",
                         "5. **Privacy.**", "6. **Tests and counts.**", "7. **Unchanged.**"):
            with self.subTest(decision=decision):
                self.assertIn(decision, flat(record))


class ChangelogTests(unittest.TestCase):
    """AC6: one Added and one Changed entry under Unreleased, found by their own text, and an Upgrade note."""

    def setUp(self) -> None:
        self.changelog = read("CHANGELOG.md")

    def test_the_changelog_announces_the_skill(self) -> None:
        entries = changelog_entries(self.changelog, CHANGELOG_ADDED)

        self.assertEqual([heading for heading, _ in entries], ["## Unreleased > ### Added"])

        for phrase in ("`~/.claude/skills/discovery`", "`~/.agents/skills/discovery`", "the `po` and the `analyst`",
                       "Name roles", "decision record 0013",
                       "transcripts are never copied into the repository or the reports, and answers are applied by"
                       " role"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, entries[0][1])

    def test_the_changelog_announces_the_agents_change(self) -> None:
        entries = changelog_entries(self.changelog, CHANGELOG_CHANGED)

        self.assertEqual([heading for heading, _ in entries], ["## Unreleased > ### Changed"])

        for phrase in ("decided", "stayed open", "not discussed", "questions file", "the `po`", "read-only",
                       "the chat", "filter"):
            with self.subTest(phrase=phrase):
                self.assertIn(phrase, entries[0][1])

    def test_the_upgrade_note_asks_to_rerun_the_installer_for_the_skill(self) -> None:
        upgrade = unreleased_upgrade(self.changelog)
        numbers = [int(number) for number in re.findall(r"(?m)^(\d+)\. ", upgrade)]
        # F1 of the issue's reviews: found among all the notes, so a later note does not move it.
        notes = [flat(item) for item in re.split(r"(?m)^\d+\. ", upgrade)[1:]
                 if "link the new `discovery` skill" in flat(item)]

        self.assertEqual(numbers, list(range(1, len(numbers) + 1)))
        self.assertEqual(len(notes), 1)
        self.assertIn("Rerun `./scripts/install.sh` to link the new `discovery` skill", notes[0])
        self.assertIn("Codex copies of the `po` and `analyst` agents", notes[0])


if __name__ == "__main__":
    unittest.main()
