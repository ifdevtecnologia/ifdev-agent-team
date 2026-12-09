"""QA acceptance tests of issue #146 (decision record 0011): the skills a role run by another AI sends, through `plan`
and `run --kind role` of the engine over a trusted copy of core/, for scenarios the implementation's tests prove only
at the unit level. Synthetic skills and the fake AI CLI only; no real AI is started."""

from __future__ import annotations

import shutil

from second_ai_support import REPO_ROOT
from test_second_ai_phase_runs import MODEL, PROPOSAL, PhaseRunTestCase, architecture_answer

# A neutralizable SKILL.md just under the 256 KiB limit of one file.
LARGE_SKILL = "# Large\n\n" + ("x" * 1023 + "\n") * 255


class CopiedCoreTestCase(PhaseRunTestCase):
    """The engine reads core/ from a copy of the checkout's core/agents, core/reviewers, core/rules and core/skills."""

    def setUp(self) -> None:
        super().setUp()
        self.core = self.tmp / "core"

        for name in ("agents", "reviewers", "rules", "skills"):
            shutil.copytree(REPO_ROOT / "core" / name, self.core / name)

    def patches(self) -> tuple:
        return (("second_ai", "CORE", str(self.core)),)

    def cite(self, role: str, text: str) -> None:
        path = self.core / "agents" / f"{role}.md"
        path.write_text(path.read_text(encoding="utf-8") + f"\n{text}\n", encoding="utf-8")

    def skill(self, name: str, text: str) -> None:
        directory = self.core / "skills" / name
        directory.mkdir()
        (directory / "SKILL.md").write_text(f"---\nname: {name}\ndescription: Synthetic.\n---\n\n{text}", encoding="utf-8")

    def review_readiness(self) -> tuple[str, str | None]:
        review = self.plan(patches=self.patches())["phases"]["Review"]

        return review["readiness"], review.get("reason")


class TotalToolkitTextGateTests(CopiedCoreTestCase):
    """AC3: more than 1 MiB of toolkit text in total is reported at `plan` readiness and at `run`."""

    def test_ac3_a_total_under_one_mib_is_ready_and_runs(self) -> None:
        for name in ("big-a", "big-b", "big-c"):
            self.skill(name, LARGE_SKILL)

        self.cite("ux-reviewer", "Use the `big-a` skill, the `big-b` skill and the `big-c` skill.")

        self.assertEqual(self.review_readiness()[0], "ready")
        self.assertEqual(self.role("ux-reviewer", patches=self.patches())["status"], "done")
        prompt = self.records()[0]["prompt"]

        for name in ("big-a", "big-b", "big-c"):
            self.assertIn(f"The toolkit's {name} skill (the toolkit's instructions):", prompt)

    def test_ac3_a_total_over_one_mib_is_role_definition_unusable_at_plan_and_run(self) -> None:
        for name in ("big-a", "big-b", "big-c", "big-d"):
            self.skill(name, LARGE_SKILL)

        self.cite("ux-reviewer", "Use the `big-a` skill, the `big-b` skill, the `big-c` skill and the `big-d` skill.")

        self.assertEqual(self.review_readiness(), ("not_run", "role_definition_unusable"))
        self.assert_not_run(self.role("ux-reviewer", patches=self.patches()), "role_definition_unusable")
        self.assertEqual(self.records(), [])


class MissingSkillFileGateTests(CopiedCoreTestCase):
    """AC3: a cited skill whose directory exists without a SKILL.md does not exist for a role run."""

    def test_ac3_a_skill_directory_without_skill_md_is_role_definition_unusable(self) -> None:
        self.cite("ux-reviewer", "Use the `web-dev` skill.")
        (self.core / "skills" / "web-dev" / "SKILL.md").unlink()

        self.assertEqual(self.review_readiness(), ("not_run", "role_definition_unusable"))
        self.assert_not_run(self.role("ux-reviewer", patches=self.patches()), "role_definition_unusable")
        self.assert_nothing_started()


class IndirectSkillPromptTests(CopiedCoreTestCase):
    """AC1: in the prompt of a real role run, only the skills the definition cites are sent, neutralized."""

    def test_ac1_a_skill_cited_only_by_a_sent_skill_or_by_a_rule_is_not_sent(self) -> None:
        self.skill("indirect-from-skill", "# Indirect A\n\nSYNTHETIC-INDIRECT-A\n")
        self.skill("indirect-from-rule", "# Indirect B\n\nSYNTHETIC-INDIRECT-B\n")
        web_dev = self.core / "skills" / "web-dev" / "SKILL.md"
        web_dev.write_text(web_dev.read_text(encoding="utf-8") + "\nSYNTHETIC-WEB-DEV. Use the `indirect-from-skill` skill.\n",
                           encoding="utf-8")
        testing = self.core / "rules" / "testing.md"
        testing.write_text(testing.read_text(encoding="utf-8") + "\nUse the `indirect-from-rule` skill.\n", encoding="utf-8")
        self.cite("ux-reviewer", "Use the `web-dev` skill and apply the `testing` rule.")

        self.assertEqual(self.role("ux-reviewer", patches=self.patches())["status"], "done")
        prompt = self.records()[0]["prompt"]

        self.assertIn("The toolkit's web-dev skill (the toolkit's instructions):", prompt)
        self.assertIn("SYNTHETIC-WEB-DEV", prompt)
        self.assertNotIn("SYNTHETIC-INDIRECT-A", prompt)
        self.assertNotIn("SYNTHETIC-INDIRECT-B", prompt)
        self.assertNotIn("The toolkit's indirect-from-skill skill", prompt)
        self.assertNotIn("The toolkit's indirect-from-rule skill", prompt)

    def test_ac1_a_capitalized_citation_sends_the_skill_without_its_front_matter(self) -> None:
        self.skill("upper-skill", "# Upper\n\nSYNTHETIC-UPPER\n")
        self.cite("privacy-reviewer", "The `upper-skill` skill applies here.")

        self.assertEqual(self.role("privacy-reviewer", patches=self.patches())["status"], "done")
        prompt = self.records()[0]["prompt"]

        self.assertIn("The toolkit's upper-skill skill (the toolkit's instructions):", prompt)
        self.assertIn("SYNTHETIC-UPPER", prompt)
        self.assertNotIn("name: upper-skill", prompt)


class ArchitectureFamilyGateTests(CopiedCoreTestCase):
    """AC3 and AC4 for the Architecture phase: the same gate as the Review phase."""

    def test_ac4_an_architecture_role_citing_a_skill_with_references_falls_back(self) -> None:
        self.skill("ref-skill", "# Ref\n\nSYNTHETIC-REF\n")
        (self.core / "skills" / "ref-skill" / "references").mkdir()
        self.cite("architecture-reviewer", "Use the `ref-skill` skill.")
        architecture = self.plan(patches=self.patches())["phases"]["Architecture"]

        self.assertEqual((architecture["readiness"], architecture["reason"]), ("not_run", "role_definition_unusable"))
        proposal = self.file("proposal.md", PROPOSAL)
        result = self.role("architecture-reviewer", "--proposal", str(proposal), base=False, patches=self.patches())

        self.assert_not_run(result, "role_definition_unusable")
        self.assert_nothing_started()
        # The other phase is untouched.
        self.assertEqual(self.review_readiness()[0], "ready")

    def test_ac1_an_architecture_role_citing_a_skill_sends_it(self) -> None:
        self.skill("arch-skill", "# Arch\n\nSYNTHETIC-ARCH\n")
        self.cite("architecture-reviewer", "Use the `arch-skill` skill.")
        self.set_mode(answer=architecture_answer(), model=MODEL)
        proposal = self.file("proposal.md", PROPOSAL)

        result = self.role("architecture-reviewer", "--proposal", str(proposal), base=False, patches=self.patches())

        self.assertEqual(result["status"], "done")
        self.assertIn("SYNTHETIC-ARCH", self.records()[0]["prompt"])
