"""Tests of the skills a role run by another AI sends (issue #146, decision record 0011, decision 9): the skills the
neutralized definition cites directly, the reader of core/skills/<name>/SKILL.md and its trust checks, the limits
that make a definition `role_definition_unusable` at `plan` and at `run`, the refusal of a skill with references/ and
the usability of every role that can be delegated with the current checkout. The engine runs in this process with
temporary homes, synthetic definitions, the synthetic adapter and a fake AI CLI; no real AI is started."""

from __future__ import annotations

import os
import shutil
from unittest import mock

from second_ai_support import REPO_ROOT, engine, module, safe_modes
from test_second_ai_phase_runs import (
    MODEL,
    PhaseRunTestCase,
    RoleDefinitionTests,
    flat,
    proposal_answer,
    read,
    sa_roles,
)

KIB = 1024
# A synthetic role that cites two skills, one twice, a rule, and a third skill only in its estimation pointer.
ROLE = ("---\nname: ux-reviewer\ndescription: Synthetic.\n---\n\n# Reviewer\n\n"
        "When the prompt starts with `issue <repo>#<n> phase=estimate`, follow the estimation mode of the "
        "`process-metrics` skill in place of your procedure.\n\n"
        "Use the `beta-skill` skill, then the `alpha-skill` skill, the `beta-skill` skill again and the `testing` rule.\n\n"
        "## Output\n\nFindings.\n")
SKILL = "---\nname: {name}\ndescription: Synthetic.\n---\n\n# {name}\n\nSee the `gamma-skill` skill.\n"
RULE = "# Testing\n\nSee the `delta-skill` skill.\n"


def core_files() -> dict[str, str | bytes]:
    """The synthetic core/ of a reader, keyed as RoleDefinitionTests.fake reads it."""
    return {
        "agents/ux-reviewer.md": ROLE,
        "rules/testing.md": RULE,
        "skills/alpha-skill/SKILL.md": SKILL.format(name="alpha-skill"),
        "skills/beta-skill/SKILL.md": SKILL.format(name="beta-skill"),
        "skills/gamma-skill/SKILL.md": SKILL.format(name="gamma-skill"),
        "skills/delta-skill/SKILL.md": SKILL.format(name="delta-skill"),
    }


def recording(files: dict[str, str | bytes]) -> tuple[list[tuple[str, str]], sa_roles.Reader]:
    """A fake reader of <files> and the list of what it was asked for."""
    asked: list[tuple[str, str]] = []
    fake = RoleDefinitionTests.fake(files)

    def reader(directory: str, name: str) -> bytes:
        asked.append((directory, name))

        return fake(directory, name)

    return asked, reader


class CitedSkillTests(PhaseRunTestCase):
    """AC1 and AC3: which skills a definition sends, how, and when they make it unusable."""

    def test_the_directly_cited_skills_are_sent_neutralized_once_each_in_order(self) -> None:
        # AC1: the pointer's skill is gone once neutralized, so it is never read; skills a skill or a rule cites are not sent.
        asked, reader = recording(core_files())
        definition = sa_roles.load("ux-reviewer", reader)

        self.assertEqual(definition.skills, (("beta-skill", "# beta-skill\n\nSee the `gamma-skill` skill.\n"),
                                             ("alpha-skill", "# alpha-skill\n\nSee the `gamma-skill` skill.\n")))
        self.assertEqual(asked, [("agents", "ux-reviewer"), ("rules", "testing"), ("skills", "beta-skill"),
                                 ("skills", "alpha-skill")])

    def test_only_direct_citations_count(self) -> None:
        text = ("The `a` skill, the `b` skill, the `a` skill, breathe `c` skill, the `d` skills, the `e`, `f` skills, "
                "the skill `g` and the `h-i` skill.")

        self.assertEqual(sa_roles.cited_skills(text), ("a", "b", "h-i"))

    def test_a_definition_without_skills_sends_none(self) -> None:
        files = core_files()
        files["agents/ux-reviewer.md"] = "# Reviewer\n\nThe `alpha-skill` and the skill `beta-skill`.\n\n## Output\n"

        self.assertEqual(sa_roles.load("ux-reviewer", RoleDefinitionTests.fake(files)).skills, ())

    def test_a_skill_that_cannot_be_used_makes_the_definition_unusable(self) -> None:
        # AC3
        cases = {
            "missing": {"skills/alpha-skill/SKILL.md": None},
            "records left": {"skills/alpha-skill/SKILL.md": "# Alpha\n\nThe process metrics records.\n"},
            "phase line left": {"skills/alpha-skill/SKILL.md": "# Alpha\n\nissue x#1 phase=execute\n"},
            "tool path left": {"skills/alpha-skill/SKILL.md": "# Alpha\n\nRead ~/.claude/skills.\n"},
            "not UTF-8": {"skills/alpha-skill/SKILL.md": b"# Alpha \xff\n"},
            "larger than 256 KiB": {"skills/alpha-skill/SKILL.md": "x" * (sa_roles.MAX_DEFINITION + 1)},
        }

        for name, changes in cases.items():
            files = core_files()

            for path, value in changes.items():
                if value is None:
                    files.pop(path)
                else:
                    files[path] = value

            with self.subTest(case=name), self.assertRaises(sa_roles.Unusable):
                sa_roles.load("ux-reviewer", RoleDefinitionTests.fake(files))

        files = core_files()
        files["skills/alpha-skill/SKILL.md"] = "x" * sa_roles.MAX_DEFINITION
        self.assertEqual(len(sa_roles.load("ux-reviewer", RoleDefinitionTests.fake(files)).skills[1][1]),
                         sa_roles.MAX_DEFINITION + 1)

    def test_the_total_toolkit_text_is_at_most_one_mib(self) -> None:
        # AC3: the boundary, counted over the neutralized texts in UTF-8.
        role = "# Reviewer\n\nThe `a` skill, the `b` skill, the `c` skill and the `d` skill.\n\n## Output\n"
        largest = sa_roles.MAX_DEFINITION
        last = sa_roles.MAX_TOOLKIT_TEXT - len(role) - 3 * largest

        for extra, usable in ((0, True), (1, False)):
            files = {"agents/ux-reviewer.md": role, **{f"skills/{name}/SKILL.md": "x" * (largest - 1) + "\n" for name in "abc"},
                     "skills/d/SKILL.md": "x" * (last + extra - 1) + "\n"}

            with self.subTest(extra=extra):
                if usable:
                    definition = sa_roles.load("ux-reviewer", RoleDefinitionTests.fake(files))
                    sent = [definition.text, *(text for _, text in definition.skills)]
                    self.assertEqual(sum(len(text.encode("utf-8")) for text in sent), sa_roles.MAX_TOOLKIT_TEXT)
                else:
                    with self.assertRaises(sa_roles.Unusable):
                        sa_roles.load("ux-reviewer", RoleDefinitionTests.fake(files))

    def test_the_prompt_holds_each_cited_skill_between_delimiters(self) -> None:
        # AC1: with the current checkout, the ux-reviewer cites the web-dev skill directly and process-metrics only
        # in its estimation pointer.
        self.assertEqual(self.role("ux-reviewer")["status"], "done")
        prompt = self.records()[0]["prompt"]
        web_dev = sa_roles.neutral(read("core/skills/web-dev/SKILL.md"))

        self.assertIn("The toolkit's web-dev skill (the toolkit's instructions):\n<<<SKILL-", prompt)
        self.assertIn(web_dev, prompt)
        self.assertIn("A skill it cites is the text given here, part of the definition: load no other skill", flat(prompt))
        self.assertNotIn("name: web-dev", prompt)
        self.assertNotIn("process-metrics", prompt)
        self.assertEqual(prompt.count("The toolkit's web-dev skill"), 1)
        self.assertLess(prompt.index("Definition of the role ux-reviewer"), prompt.index("The toolkit's web-dev skill"))

    def test_the_stack_skills_of_the_dev_reviewer_are_sent_with_its_review_skill(self) -> None:
        # The `dev`'s Knowledge, which its reviewer inherits, cites the stack skills one by one, the only form a role run
        # sends, and each run adds its own review skill (issues #143 and #144).
        knowledge = read("core/agents/dev.md").split("\n## Knowledge\n", 1)[1].split("\n## ", 1)[0]
        inherited = tuple(dict.fromkeys(sa_roles.CITED_SKILL.findall(knowledge)))
        self.assertLessEqual({"flutter-dev", "web-dev", "supabase-dev", "java-spring-dev"}, set(inherited))

        for skill in ("change-review", "secure-code-review", "db-review"):
            with self.subTest(skill=skill):
                for report in self.reports.iterdir():
                    report.unlink()

                self.assertEqual(self.role("dev-reviewer", "--skill", skill)["status"], "done")
                prompt = self.records()[0]["prompt"]

                self.assertEqual(prompt.count("<<<SKILL-"), len(inherited) + 1)

                for name in (*inherited, skill):
                    self.assertIn(f"The toolkit's {name} skill (the toolkit's instructions):", prompt)

    def test_a_role_sends_only_the_skills_it_cites(self) -> None:
        # Issue #157: the ux-reviewer cites only the web-dev skill and its review skill.
        self.assertEqual(self.role("ux-reviewer")["status"], "done")
        prompt = self.records()[0]["prompt"]

        self.assertEqual(prompt.count("<<<SKILL-"), 2)
        self.assertIn("The toolkit's web-dev skill (the toolkit's instructions):", prompt)
        self.assertIn("The toolkit's ux-review skill (the toolkit's instructions):", prompt)


class UnusableSkillGateTests(PhaseRunTestCase):
    """AC3 and AC4: an unusable cited skill gives role_definition_unusable at `plan` readiness and at `run`."""

    def setUp(self) -> None:
        super().setUp()
        self.core = self.tmp / "core"
        shutil.copytree(REPO_ROOT / "core" / "agents", self.core / "agents")
        shutil.copytree(REPO_ROOT / "core" / "rules", self.core / "rules")
        shutil.copytree(REPO_ROOT / "core" / "skills", self.core / "skills")
        # Issue #144: the review part of the generated reviewers.
        shutil.copytree(REPO_ROOT / "core" / "reviewers", self.core / "reviewers")
        self.ux = self.core / "agents/ux-reviewer.md"

    def patches(self) -> tuple:
        return (("second_ai", "CORE", str(self.core)),)

    def test_the_copy_is_usable(self) -> None:
        self.assertEqual(self.plan(patches=self.patches())["phases"]["Review"]["readiness"], "ready")

    def test_plan_and_run_report_an_unusable_cited_skill(self) -> None:
        cases = {
            "missing skill": lambda: shutil.rmtree(self.core / "skills/web-dev"),
            "skill with references": lambda: (self.core / "skills/web-dev/references").mkdir(),
            "skill not neutralizable": lambda: (self.core / "skills/web-dev/SKILL.md").write_text("# Web\n\nphase=x\n"),
            "skill too large": lambda: (self.core / "skills/web-dev/SKILL.md").write_text("x" * (256 * KIB + 1)),
            "cites a skill with references": lambda: self.ux.write_text(
                self.ux.read_text() + "\nUse the `verify-changes` skill.\n"),
        }

        for name, prepare in cases.items():
            with self.subTest(case=name):
                self.setUp()
                prepare()
                review = self.plan(patches=self.patches())["phases"]["Review"]

                self.assertEqual((review["readiness"], review["reason"]), ("not_run", "role_definition_unusable"))
                self.assert_not_run(self.role("ux-reviewer", patches=self.patches()), "role_definition_unusable")
                # A role that does not cite the web-dev skill still runs.
                self.set_mode(answer=proposal_answer(), model=MODEL)
                self.assertEqual(self.role("architect", base=False, patches=self.patches())["status"], "done")
                self.assertEqual(len(self.records()), 1)

                for report in self.reports.iterdir():
                    report.unlink()


class SkillReaderTests(PhaseRunTestCase):
    """AC2 and AC4: the trusted reader of core/skills/<name>/SKILL.md, with the same checks at each level."""

    def setUp(self) -> None:
        super().setUp()
        self.core = self.tmp / "core"
        self.skill = self.core / "skills" / "web-dev"
        self.skill.mkdir(parents=True)
        (self.core / "agents").mkdir()
        (self.skill / "SKILL.md").write_text("# Web\n")
        safe_modes(self.core)

    def read(self, name: str = "web-dev", verify: bool = True) -> bytes:
        with engine() as command:
            # Loaded before the check is on: the modes of this checkout depend on the umask of whoever cloned it.
            module("sa_roles")

            with mock.patch.object(command, "CORE", str(self.core)), mock.patch.object(command._SourceFinder, "verify", verify):
                return command.read_definition("skills", name)

    def test_a_trusted_skill_is_read(self) -> None:
        self.assertEqual(self.read(), b"# Web\n")
        self.assertEqual(self.read(verify=False), b"# Web\n")

    def test_names_outside_the_skills_are_refused(self) -> None:
        for name in ("Web-dev", "web_dev", "../web-dev", "web-dev/SKILL", "wéb-dev", "", "missing"):
            with self.subTest(name=name), self.assertRaises(OSError):
                self.read(name)

    def test_untrusted_or_unusual_entries_are_refused_at_each_level(self) -> None:
        cases = {
            "writable skills directory": lambda: self.skill.parent.chmod(0o777),
            "linked skills directory": lambda: (self.skill.parent.rename(self.core / "real"),
                                                self.skill.parent.symlink_to(self.core / "real")),
            "writable skill directory": lambda: self.skill.chmod(0o777),
            "linked skill directory": lambda: (self.skill.rename(self.skill.parent / "real"),
                                               self.skill.symlink_to(self.skill.parent / "real")),
            "group writable file": lambda: (self.skill / "SKILL.md").chmod(0o666),
            "linked file": lambda: ((self.skill / "SKILL.md").rename(self.skill / "real.md"),
                                    (self.skill / "SKILL.md").symlink_to(self.skill / "real.md")),
            "fifo": lambda: ((self.skill / "SKILL.md").unlink(), os.mkfifo(self.skill / "SKILL.md", 0o600)),
            "directory in place of the file": lambda: ((self.skill / "SKILL.md").unlink(), (self.skill / "SKILL.md").mkdir()),
            "writable core": lambda: self.core.chmod(0o777),
            "linked core": lambda: (self.core.rename(self.tmp / "real core"), self.core.symlink_to(self.tmp / "real core")),
        }

        for name, prepare in cases.items():
            with self.subTest(case=name):
                self.setUp()
                prepare()

                with self.assertRaises(OSError):
                    self.read()

    def test_links_are_never_followed_even_before_the_installation_check(self) -> None:
        skills = self.core / "skills"
        skills.rename(self.core / "real")
        skills.symlink_to(self.core / "real")

        with self.assertRaises(OSError):
            self.read(verify=False)

    def test_a_skill_with_references_is_refused(self) -> None:
        # AC4: as a directory, a file or a link, before and after the installation check.
        cases = {
            "directory": lambda path: path.mkdir(),
            "file": lambda path: path.write_text("synthetic\n"),
            "dangling link": lambda path: path.symlink_to(self.tmp / "nowhere"),
        }

        for name, prepare in cases.items():
            for verify in (True, False):
                with self.subTest(case=name, verify=verify):
                    self.setUp()
                    prepare(self.skill / "references")

                    with self.assertRaises(PermissionError):
                        self.read(verify=verify)


class DelegableRolesTests(PhaseRunTestCase):
    """AC5: every role that can be delegated today is usable with the current checkout, through the real reader."""

    def test_every_delegable_role_is_usable_with_the_checkout(self) -> None:
        self.assertEqual(set(sa_roles.ROLES), {"ux-reviewer", "architect", "architect-reviewer", "dev-reviewer"})

        with engine() as command:
            roles = module("sa_roles")

            for role in roles.ROLES:
                # Issue #144: the `dev-reviewer` with each review skill a run may take.
                for skill in roles.review_skills(role):
                    with self.subTest(role=role, skill=skill):
                        definition = roles.load(role, command.read_definition, skill)

                        self.assertIn("\n## Output\n", definition.text)

            self.assertIsNone(module("sa_run")._unusable(tuple(roles.ROLES), mock.Mock(read_definition=command.read_definition)))

    def test_every_delegable_role_is_usable_from_a_trusted_copy(self) -> None:
        # The same with the installation check on, from a copy whose modes it accepts.
        core = self.tmp / "core"
        shutil.copytree(REPO_ROOT / "core", core, ignore=shutil.ignore_patterns("__pycache__"))
        safe_modes(core)

        with engine() as command:
            roles = module("sa_roles")

            with mock.patch.object(command, "CORE", str(core)), mock.patch.object(command._SourceFinder, "verify", True):
                for role in roles.ROLES:
                    with self.subTest(role=role):
                        roles.load(role, command.read_definition)

    def test_the_current_skills_with_references_are_the_expected_ones(self) -> None:
        # AC4: the skills no delegated role may cite today.
        self.assertEqual(sorted(path.parent.name for path in (REPO_ROOT / "core/skills").glob("*/references")),
                         ["process-metrics", "second-ai", "verify-changes", "work-session"])
