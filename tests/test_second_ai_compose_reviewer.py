"""Tests of the composition of a reviewer generated from a role's source by the second AI's engine (issues #148 and #144,
decision record 0011, decisions 4 and 9): `sa_roles.compose_reviewer` with the role's review skill or the one a run
takes, its equality with the composition of scripts/build_targets.py, the same checks before it is sent
(`sa_roles.load`), and the trusted reader of core/reviewers/review.md. Synthetic checkouts in temporary directories and
the repository's own pairs; nothing starts an AI."""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from second_ai_support import REPO_ROOT, engine, module, safe_modes

sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_targets  # noqa: E402
import sa_phases  # noqa: E402
import sa_roles  # noqa: E402
import validate  # noqa: E402

# Assembled from fragments so this file never names the instrument in the form the validator checks.
TOKEN = "process" + "-metrics"
POINTER = (f"When the prompt starts with `issue <repo>#<n> phase=estimate`, follow the estimation mode of the `{TOKEN}` "
           "skill in place of your procedure and Output sections.\n\n")
# A paired source with a folded description, a fenced block whose `## ` lines are not headings and its own procedure.
SOURCE = (
    "---\nname: designer\ndescription: Synthetic designer role.\nread_only: false\n"
    "review_description: >\n  Synthetic read-only review\n  of a design.\nreview_skill: safe-refactor\n---\n\n"
    "# Visual designer\n\nSynthetic identity paragraph,\non two lines.\n\n## Knowledge\n\n- Synthetic knowledge.\n\n"
    "```markdown\n## Not a heading\n```\n\n- More knowledge.\n\n"
    "## How to work\n\n1. The role's own procedure.\n\n## Limits\n\n- The role's limit.\n\n## Output\n\nThe role's output.\n"
)
REVIEW = (f"## How to work\n\n{POINTER}Check the work against your Knowledge, using the `{{review_skill}}` skill or the "
          "review skill your prompt names.\n\n## Limits\n\nRead only.\n\n## Output\n\nNumbered findings and the verdict.\n")
COMPOSED = (
    "# Visual designer reviewer\n\nSynthetic identity paragraph,\non two lines.\n\n## Knowledge\n\n- Synthetic knowledge.\n\n"
    "```markdown\n## Not a heading\n```\n\n- More knowledge.\n\n"
    f"## How to work\n\n{POINTER}Check the work against your Knowledge, using the `safe-refactor` skill or the review "
    "skill your prompt names.\n\n## Limits\n\nRead only.\n\n## Output\n\nNumbered findings and the verdict.\n"
)


def write_core(root: Path, source: str = SOURCE, review: str | None = REVIEW) -> Path:
    """A synthetic checkout's core/ with the paired `designer` source, the review part and the review skill."""
    core = root / "core"

    for rel, text in {"agents/designer.md": source, "reviewers/review.md": review,
                      "skills/safe-refactor/SKILL.md": "---\nname: safe-refactor\ndescription: Synthetic.\n---\n\n# S\n"}.items():
        if text is not None:
            (core / rel).parent.mkdir(parents=True, exist_ok=True)
            (core / rel).write_text(text, encoding="utf-8")

    return core


def reader(core: Path) -> sa_roles.Reader:
    """Reads the files of <core> as the command's reader names them: core/skills/<name>/SKILL.md for a skill and
    core/<directory>/<name>.md otherwise."""
    return lambda directory, name: (core / directory / (f"{name}/SKILL.md" if directory == "skills" else f"{name}.md")).read_bytes()


def generated(root: Path) -> str:
    """The neutral definition of `designer-reviewer` that build_targets generates from the checkout at <root>."""
    agents = {path.name: path.read_text(encoding="utf-8") for path in sorted((root / "core/agents").glob("*.md"))}

    return build_targets.paired_reviewers(root, agents)["designer-reviewer.md"][1]


class ComposeReviewerTests(unittest.TestCase):
    """AC-S6.2: the engine composes a generated reviewer as the generator does."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="compose-reviewer-")).resolve()
        self.addCleanup(shutil.rmtree, self.root)

    def test_the_composition_is_the_generated_body_byte_for_byte(self) -> None:
        core = write_core(self.root)
        text = generated(self.root)
        front_matter = sa_roles.FRONT_MATTER.match(text)

        composed = sa_roles.compose_reviewer("designer-reviewer", reader(core))

        self.assertEqual(composed, COMPOSED)
        # The generated file is its front matter, one blank line, then exactly the engine's composition.
        self.assertIsNotNone(front_matter)
        self.assertEqual(text, front_matter.group(0) + "\n" + composed)
        self.assertIn("name: designer-reviewer\n", front_matter.group(0))

    def test_the_composition_follows_the_generator_on_other_layouts(self) -> None:
        cases = {
            "a quoted review skill": SOURCE.replace("review_skill: safe-refactor", "review_skill: 'safe-refactor'"),
            "a double-quoted review skill": SOURCE.replace("review_skill: safe-refactor", 'review_skill: "safe-refactor"'),
            "a plain review description": SOURCE.replace(">\n  Synthetic read-only review\n  of a design.", "Synthetic review."),
            "a quoted review description": SOURCE.replace(">\n  Synthetic read-only review\n  of a design.", "'Synthetic review.'"),
            "a literal review description": SOURCE.replace("review_description: >", "review_description: |"),
            "blank lines around the H1": SOURCE.replace("---\n\n# Visual", "---\n\n\n# Visual"),
            "a fence with tildes": SOURCE.replace("```markdown\n## Not a heading\n```", "~~~\n## Not a heading\n~~~"),
            "no fence": SOURCE.replace("```markdown\n## Not a heading\n```\n\n", ""),
        }

        for label, source in cases.items():
            with self.subTest(label):
                core = write_core(self.root, source)
                text = generated(self.root)

                composed = sa_roles.compose_reviewer("designer-reviewer", reader(core))

                self.assertEqual(text, sa_roles.FRONT_MATTER.match(text).group(0) + "\n" + composed)

    def test_the_composed_definition_neutralizes_like_any_other(self) -> None:
        # What a role run would send once the reviewer is delegated: without the estimation pointer, citing its skill.
        text = sa_roles.neutral(sa_roles.compose_reviewer("designer-reviewer", reader(write_core(self.root))))

        self.assertNotIn(TOKEN, text)
        self.assertTrue(text.startswith("# Visual designer reviewer\n"))
        self.assertEqual(sa_roles.cited_skills(text), ("safe-refactor",))
        self.assertIn(sa_roles.OUTPUT, text)

    def test_what_the_generator_refuses_or_does_not_pair_is_unusable(self) -> None:
        description = "review_description: >\n  Synthetic read-only review\n  of a design.\n"
        identity = "Synthetic identity paragraph,\non two lines.\n"
        cases = {
            "a role without a review skill": (SOURCE.replace("review_skill: safe-refactor\n", ""), REVIEW),
            # Review F5: the generator's other checks.
            "no review description": (SOURCE.replace(description, ""), REVIEW),
            "an empty review description": (SOURCE.replace(description, "review_description:\n"), REVIEW),
            "a quoted empty review description": (SOURCE.replace(description, "review_description: ''\n"), REVIEW),
            "a blank review description": (SOURCE.replace(description, 'review_description: "  "\n'), REVIEW),
            "an empty block review description": (SOURCE.replace(description, "review_description: >\n"), REVIEW),
            "an identity of two paragraphs": (SOURCE.replace(identity, "First paragraph.\n\nSecond paragraph.\n"), REVIEW),
            "an identity with a blank line of spaces": (SOURCE.replace(identity, "First paragraph.\n  \nSecond paragraph.\n"),
                                                        REVIEW),
            "an identity naming the instrument": (SOURCE.replace(identity, "Synthetic identity, see Process Metrics.\n"), REVIEW),
            "an identity with the estimation pointer": (SOURCE.replace(identity, POINTER.rstrip("\n") + "\n"), REVIEW),
            "an identity with a phase line": (SOURCE.replace(identity, "Synthetic identity; in phase=execute, more.\n"), REVIEW),
            "a review skill that does not exist": (SOURCE.replace("review_skill: safe-refactor", "review_skill: no-such-review"),
                                                   REVIEW),
            # Review F6: a block scalar, which a YAML parser reads as the same name.
            "a block-scalar review skill": (SOURCE.replace("review_skill: safe-refactor", "review_skill: >-\n  safe-refactor"),
                                            REVIEW),
            "two review skills": (SOURCE.replace("review_skill: safe-refactor\n", "review_skill: a\nreview_skill: b\n"), REVIEW),
            "a review skill that is not a skill name": (SOURCE.replace("review_skill: safe-refactor", "review_skill: Safe Refactor"),
                                                        REVIEW),
            "no front matter": (SOURCE.split("---\n", 2)[2], REVIEW),
            "no H1": (SOURCE.replace("# Visual designer\n", "Visual designer\n"), REVIEW),
            "no identity": (SOURCE.replace("Synthetic identity paragraph,\non two lines.\n\n", ""), REVIEW),
            "no Knowledge": (SOURCE.replace("## Knowledge\n", "Knowledge:\n"), REVIEW),
            "an extra section": (SOURCE + "\n## Notes\n\nMore.\n", REVIEW),
            "a review part with front matter": (SOURCE, "---\nname: review\n---\n" + REVIEW),
            "a review part with text before its sections": (SOURCE, "Intro.\n\n" + REVIEW),
            "a review part with Knowledge": (SOURCE, "## Knowledge\n\nNo.\n\n" + REVIEW),
            "a review part without the placeholder": (SOURCE, REVIEW.replace("{review_skill}", "safe-refactor")),
            "a review part with the placeholder twice": (SOURCE, REVIEW + "Again {review_skill}.\n"),
            "no review part": (SOURCE, None),
            # #148 QA F9: the front matter the generator refuses.
            "no read_only": (SOURCE.replace("read_only: false\n", ""), REVIEW),
            "no description": (SOURCE.replace("\ndescription: Synthetic designer role.\n", "\n"), REVIEW),
            "no name": (SOURCE.replace("name: designer\n", ""), REVIEW),
            "a flow value in the front matter": (SOURCE.replace("read_only: false\n", "read_only: false\ntags: [a, b]\n"),
                                                 REVIEW),
            "an anchor in the front matter": (SOURCE.replace("read_only: false\n", "read_only: &flag false\n"), REVIEW),
            "an escape in double quotes": (SOURCE.replace("description: Synthetic designer role.",
                                                          'description: "Synthetic \\t role."'), REVIEW),
            "an unclosed quote": (SOURCE.replace("description: Synthetic designer role.", "description: 'Synthetic"), REVIEW),
            "a repeated key": (SOURCE.replace("read_only: false\n", "read_only: false\nname: other\n"), REVIEW),
            "an indented line": (SOURCE.replace("read_only: false\n", "read_only: false\n  stray: line\n"), REVIEW),
        }

        for label, (source, review) in cases.items():
            with self.subTest(label):
                shutil.rmtree(self.root / "core", ignore_errors=True)
                core = write_core(self.root, source, review)

                with self.assertRaises(sa_roles.Unusable):
                    sa_roles.compose_reviewer("designer-reviewer", reader(core))

                with self.assertRaises(build_targets.BuildError):
                    generated(self.root)

    def test_a_hand_written_reviewer_source_is_unusable_like_in_the_generator(self) -> None:
        # #148 QA F9: a paired reviewer has no source of its own; a file that cannot be told missing counts as one.
        core = write_core(self.root)
        (core / "agents/designer-reviewer.md").write_text("---\nname: designer-reviewer\n---\n\n# Hand-written\n",
                                                          encoding="utf-8")

        with self.assertRaises(sa_roles.Unusable):
            sa_roles.compose_reviewer("designer-reviewer", reader(core))

        with self.assertRaises(build_targets.BuildError):
            generated(self.root)

        (core / "agents/designer-reviewer.md").unlink()

        def unreadable(directory: str, name: str) -> bytes:
            if name == "designer-reviewer":
                raise PermissionError("synthetic")

            return reader(core)(directory, name)

        with self.assertRaises(sa_roles.Unusable):
            sa_roles.compose_reviewer("designer-reviewer", unreadable)

        self.assertEqual(sa_roles.compose_reviewer("designer-reviewer", reader(core)), COMPOSED)

    def test_a_review_skill_given_takes_the_place_of_the_roles_own(self) -> None:
        # Issue #144 (AC43): the review part names the skill of the run, and both skills must exist.
        core = write_core(self.root)
        (core / "skills/db-review").mkdir()
        (core / "skills/db-review/SKILL.md").write_text("---\nname: db-review\ndescription: Synthetic.\n---\n\n# D\n",
                                                       encoding="utf-8")

        composed = sa_roles.compose_reviewer("designer-reviewer", reader(core), "db-review")

        self.assertEqual(composed, COMPOSED.replace("`safe-refactor`", "`db-review`"))
        self.assertEqual(sa_roles.compose_reviewer("designer-reviewer", reader(core), "safe-refactor"), COMPOSED)

        for skill in ("missing-review", "../rules", "Db-Review", "", "db review"):
            with self.subTest(skill=skill), self.assertRaises(sa_roles.Unusable):
                sa_roles.compose_reviewer("designer-reviewer", reader(core), skill)

        (core / "skills/safe-refactor/SKILL.md").unlink()

        with self.assertRaises(sa_roles.Unusable):
            sa_roles.compose_reviewer("designer-reviewer", reader(core), "db-review")

    def test_a_name_that_is_not_a_generated_reviewer_is_unusable(self) -> None:
        core = write_core(self.root)

        for name in ("designer", "-reviewer", "designer-review", "missing-reviewer"):
            with self.subTest(name=name), self.assertRaises(sa_roles.Unusable):
                sa_roles.compose_reviewer(name, reader(core))

    def test_a_file_that_cannot_be_read_or_trusted_is_unusable(self) -> None:
        cases = {
            "unreadable": mock.Mock(side_effect=OSError("synthetic")),
            "not UTF-8": lambda directory, name: b"\xff" if directory == "reviewers" else SOURCE.encode(),
            "too large": lambda directory, name: (REVIEW + "x" * sa_roles.MAX_DEFINITION).encode()
            if directory == "reviewers" else SOURCE.encode(),
        }

        for label, read in cases.items():
            with self.subTest(label), self.assertRaises(sa_roles.Unusable):
                sa_roles.compose_reviewer("designer-reviewer", read)

    def test_the_generated_reviewers_are_reachable_from_a_role_run(self) -> None:
        # Issue #144 (AC42, AC43): wired into the phases and the families, and the same as the validator's pairs.
        self.assertEqual(set(sa_roles.PAIRED_REVIEWERS), set(validate.PAIRED_REVIEWERS))
        self.assertEqual((sa_roles.ROLES["dev-reviewer"], sa_roles.family("dev-reviewer")), ("Review", sa_roles.REVIEWERS))
        self.assertEqual((sa_roles.ROLES["architect-reviewer"], sa_roles.family("architect-reviewer")),
                         ("Architecture", sa_roles.ARCHITECT_REVIEWER))
        self.assertIn("dev-reviewer", sa_phases.PHASE_ROLES["Review"])
        self.assertIn("architect-reviewer", sa_phases.PHASE_ROLES["Architecture"])
        self.assertEqual(sa_roles.review_skills("dev-reviewer"), sa_roles.DIFF_REVIEW_SKILLS)
        self.assertEqual(sa_roles.review_skills("architect-reviewer"), (None,))
        self.assertEqual(sa_roles.review_skills("ux-reviewer"), (None,))
        self.assertEqual(sa_roles.DIFF_REVIEW_SKILLS[0], build_targets.REVIEW_SKILL_LINE.search(
            (REPO_ROOT / "core/agents/dev.md").read_text(encoding="utf-8")).group(2))
        self.assertNotIn("ux-review", sa_roles.DIFF_REVIEW_SKILLS)

        for skill in sa_roles.DIFF_REVIEW_SKILLS:
            with self.subTest(skill=skill):
                self.assertTrue((REPO_ROOT / f"core/skills/{skill}/SKILL.md").is_file())

    def test_load_sends_a_composed_reviewer_neutralized_and_checked_like_a_file(self) -> None:
        # Issue #144 and the S6 follow-up: the composition goes through neutral() and the size check before it is sent.
        read = reader(REPO_ROOT / "core")
        own = {"dev-reviewer": "change-review", "architect-reviewer": "architecture-review"}

        for role in sa_roles.PAIRED_REVIEWERS:
            for skill in sa_roles.review_skills(role):
                with self.subTest(role=role, skill=skill):
                    definition = sa_roles.load(role, read, skill)
                    sent = skill or own[role]

                    self.assertEqual(definition.text, sa_roles.neutral(sa_roles.compose_reviewer(role, read, skill)))
                    self.assertNotIn(TOKEN, definition.text)
                    self.assertNotIn("phase=", definition.text)
                    self.assertIn(f"using the `{sent}` skill or the review skill your prompt names", definition.text)
                    self.assertIn(sent, [name for name, _ in definition.skills])

        for role, skill in (("architect-reviewer", "db-review"), ("dev-reviewer", "ux-review"),
                            ("dev-reviewer", "architecture-review"), ("ux-reviewer", "change-review")):
            with self.subTest(role=role, refused=skill), self.assertRaises(sa_roles.Unusable):
                sa_roles.load(role, read, skill)

    def test_a_composition_larger_than_one_definition_is_unusable(self) -> None:
        # Each file under the limit, together over it: the composed definition is checked like a role's own file.
        core = write_core(self.root, SOURCE.replace("designer", "dev"), REVIEW + "\n" + "Review part text.\n" * 40)
        (core / "agents/dev.md").write_text((core / "agents/designer.md").read_text(encoding="utf-8"), encoding="utf-8")
        (core / "agents/designer.md").unlink()
        sizes = [len((core / rel).read_bytes()) for rel in ("agents/dev.md", "reviewers/review.md")]
        composed = sa_roles.compose_reviewer("dev-reviewer", reader(core))

        with mock.patch.object(sa_roles, "MAX_DEFINITION", len(composed.encode("utf-8")) - 1):
            self.assertLess(max(sizes), sa_roles.MAX_DEFINITION)

            with self.assertRaises(sa_roles.Unusable):
                sa_roles.load("dev-reviewer", reader(core))

        self.assertIn("# Visual dev reviewer\n", sa_roles.load("dev-reviewer", reader(core)).text)

    def test_the_layout_constants_are_the_generator_ones(self) -> None:
        self.assertEqual(sa_roles.PAIRED_SECTIONS, build_targets.PAIRED_SECTIONS)
        self.assertEqual(sa_roles.REVIEW_PART_SECTIONS, build_targets.REVIEW_PART_SECTIONS)
        self.assertEqual(sa_roles.REVIEW_SKILL_PLACEHOLDER, build_targets.REVIEW_SKILL_PLACEHOLDER)
        self.assertEqual(sa_roles.REVIEWER_SUFFIX, build_targets.REVIEWER_SUFFIX)
        self.assertEqual(sa_roles.FENCE.pattern, build_targets.FENCE.pattern)
        self.assertEqual(f"core/{sa_roles.REVIEW_DIRECTORY}/{sa_roles.REVIEW_PART}.md", build_targets.REVIEW_PART)
        self.assertEqual(sa_roles.REVIEW_DESCRIPTION, build_targets.REVIEW_KEYS[0])

        for name in ("BLANK_LINE", "IDENTITY_MODE"):
            with self.subTest(pattern=name):
                ours, theirs = getattr(sa_roles, name), getattr(build_targets, name)
                self.assertEqual((ours.pattern, ours.flags), (theirs.pattern, theirs.flags))

        self.assertEqual((sa_roles.REVIEW_SKILL.pattern, sa_roles.REVIEW_SKILL.flags),
                         (build_targets.REVIEW_SKILL_LINE.pattern, build_targets.REVIEW_SKILL_LINE.flags))


class ReviewPartReaderTests(unittest.TestCase):
    """AC-S6.2: the command's trusted reader opens core/reviewers/review.md with the checks of the other definitions."""

    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="review-reader-")).resolve()
        self.addCleanup(shutil.rmtree, self.root)
        self.core = safe_modes(write_core(self.root))
        self.reviewers = self.core / "reviewers"

    def run_reader(self, action, verify: bool = True):
        with engine() as command:
            # Loaded before the check is on: the modes of this checkout depend on the umask of whoever cloned it.
            roles = module("sa_roles")

            with mock.patch.object(command, "CORE", str(self.core)), mock.patch.object(command._SourceFinder, "verify", verify):
                return action(command, roles)

    def test_the_trusted_reader_composes_the_reviewer_as_the_generator_does(self) -> None:
        for verify in (True, False):
            with self.subTest(verify=verify):
                composed = self.run_reader(lambda command, roles: roles.compose_reviewer("designer-reviewer",
                                                                                         command.read_definition), verify)

                self.assertEqual(composed, COMPOSED)
                self.assertEqual(self.run_reader(lambda command, roles: command.read_definition("reviewers", "review"),
                                                 verify), REVIEW.encode())

    def test_names_outside_the_review_part_are_refused(self) -> None:
        for name in ("Review", "../review", "review/x", "review.md", "rëview", "", "missing"):
            with self.subTest(name=name), self.assertRaises(OSError):
                self.run_reader(lambda command, roles, name=name: command.read_definition("reviewers", name))

        with self.assertRaises(OSError):
            self.run_reader(lambda command, roles: command.read_definition("core", "review"))

    def test_untrusted_or_unusual_entries_are_refused_at_each_level(self) -> None:
        part = self.reviewers / "review.md"
        cases = {
            "writable reviewers directory": lambda: self.reviewers.chmod(0o777),
            "linked reviewers directory": lambda: (self.reviewers.rename(self.core / "real"),
                                                   self.reviewers.symlink_to(self.core / "real")),
            "group writable file": lambda: part.chmod(0o666),
            "linked file": lambda: (part.rename(self.reviewers / "real.md"), part.symlink_to(self.reviewers / "real.md")),
            "fifo": lambda: (part.unlink(), os.mkfifo(part, 0o600)),
            "directory in place of the file": lambda: (part.unlink(), part.mkdir()),
            "writable core": lambda: self.core.chmod(0o777),
        }

        for label, prepare in cases.items():
            with self.subTest(case=label):
                self.setUp()
                part = self.reviewers / "review.md"
                prepare()

                with self.assertRaises(OSError):
                    self.run_reader(lambda command, roles: command.read_definition("reviewers", "review"))

                # The engine's own module, loaded again by engine(), raises its own Unusable.
                self.run_reader(lambda command, roles: self.assertRaises(
                    roles.Unusable, roles.compose_reviewer, "designer-reviewer", command.read_definition))

    def test_the_trusted_reader_composes_each_real_reviewer_as_generated(self) -> None:
        # The S6 follow-up: through the command's reader, the composition equals the body of each generated reviewer in
        # dist/, before the agent footer, for both targets.
        footers = {target: (REPO_ROOT / f"targets/{target}/agent-footer.md").read_text(encoding="utf-8").rstrip("\n")
                   for target in ("claude", "codex")}

        with engine() as command:
            roles = module("sa_roles")

            with mock.patch.object(command._SourceFinder, "verify", False):
                for role in roles.PAIRED_REVIEWERS:
                    with self.subTest(reviewer=role):
                        composed = roles.compose_reviewer(role, command.read_definition).rstrip("\n")
                        claude = (REPO_ROOT / f"dist/claude/agents/{role}.md").read_text(encoding="utf-8")
                        codex = (REPO_ROOT / f"dist/codex/agents/{role}.toml").read_text(encoding="utf-8")

                        self.assertEqual(claude.split("\n---\n", 1)[1], f"\n{composed}\n\n{footers['claude']}\n")
                        self.assertIn(build_targets.toml_string(f"{composed}\n\n{build_targets.CODEX_READ_ONLY_NOTICE}\n\n"
                                                                f"{footers['codex']}\n", multiline=True), codex)

    def test_links_are_never_followed_even_before_the_installation_check(self) -> None:
        self.reviewers.rename(self.core / "real")
        self.reviewers.symlink_to(self.core / "real")

        with self.assertRaises(OSError):
            self.run_reader(lambda command, roles: command.read_definition("reviewers", "review"), verify=False)


if __name__ == "__main__":
    unittest.main()
