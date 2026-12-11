"""The role knowledge skills (issue #143, slice S4 of decision record 0011, decisions 2, 3, 4 and 12).

Fourteen hidden skills hold the knowledge the agents carried; the agents that carried it become lean and cite them in
the form a role run by another AI sends; the six role sources gain a Knowledge section in a fixed section order; the
global instructions keep one compact trigger line per review skill. The knowledge moved without being rewritten: every
line of each agent before this slice is still found, after the slice, in the agent or in the skill it cites, except
the steps listed in REWRITTEN, whose content is checked phrase by phrase.
"""

from __future__ import annotations

import re
import subprocess
import sys
import unittest
from pathlib import Path

import yaml

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import validate  # noqa: E402

# The last commit before this slice, on main, and the commit whose core/agents total the agents must stay below (AC31).
BEFORE_COMMIT = "73d91ac"
AGENTS_BUDGET_COMMIT = "1f7580c"
AGENTS_BUDGET_BYTES = 89931
# AC34: the size of core/instructions.md at 1f7580c, which it must stay below.
INSTRUCTIONS_BUDGET_BYTES = 16387

REVIEW_SKILLS = {
    "change-review": "reviewer",
    "secure-code-review": "security-reviewer",
    "privacy-review": "privacy-reviewer",
    "db-review": "db-reviewer",
    "api-review": "api-reviewer",
    "performance-review": "performance-reviewer",
    "ux-review": "ux-reviewer",
}
# The skill each lean agent follows, cited as "the `<skill>` skill".
LEAN_AGENTS = {
    "ux-reviewer": "ux-review",
    "metrics-analyst": "product-metrics",
    "designer": "visual-identity",
    "devops": "devops",
    "tech-writer": "tech-writing",
    "debugger": "debugging",
}
# Issue #157 retired the other lean agents of this slice, the reviewers the `dev-reviewer` and the `architect-reviewer`
# replace; their last definitions are those of the commit below, and their skills keep the knowledge they moved.
RETIRED_LEAN_AGENTS = {
    **{agent: skill for skill, agent in REVIEW_SKILLS.items() if agent not in LEAN_AGENTS},
    "architecture-reviewer": "architecture-review",
}
LAST_COMMIT_WITH_RETIRED_AGENTS = "37d2897"
NEW_SKILLS = (*REVIEW_SKILLS, "architecture-review", "design-review", "product-metrics", "visual-identity", "devops",
              "tech-writing", "debugging")
ROLE_SOURCES = ("po", "analyst", "architect", "ux", "dev", "qa")
SOURCE_SECTIONS = ["Knowledge", "How to work", "Limits", "Output"]
CHECKLIST_HEADINGS = ("## What to evaluate", "## What to do", "## Acceptance tests")

# AC25: the trigger of each specialized reviewer in core/instructions.md before this slice, after "when ".
TRIGGERS = {
    "ux-review": "the diff changes a user interface: screens, components, layout, styles, user-facing text or navigation"
                 " in any client; it also checks the implementation against the confirmed design when the UX designer"
                 " ran.",
    "secure-code-review": "the diff touches authentication or sessions, authorization or data-access rules (server checks,"
                       " database policies or grants), secrets or tokens, native or platform permissions, backup or"
                       " transfer configuration, or adds or upgrades a dependency.",
    "api-review": "the diff adds or changes a contract consumed outside its deployable unit or published (cross-service"
                  " endpoints and events, webhooks, public interfaces of libraries or SDKs) or an integration with an"
                  " external provider; internal contracts between modules stay with the Reviewer.",
    "privacy-review": "the diff collects, stores, displays, shares, exports or deletes personal data, or changes consent,"
                      " retention, analytics or third-party data flows.",
    "db-review": "the diff alters the schema, migrations, database functions, triggers, access policies or grants, or"
                 " adds queries over large or growing tables.",
    "performance-review": "the diff touches a hot path, handles large or growing data, adds network or database calls"
                          " in loops or per item, changes caching or concurrency, adds heavy client dependencies, or the"
                          " acceptance criteria set a performance target.",
}
# AC-S4.3: every condition of a trigger, as the compact line of the instructions words it.
CONDITIONS = {
    "ux-review": ("user interface", "screens", "components", "layout", "styles", "user-facing text", "navigation",
                  "any client", "confirmed design when the UX designer ran"),
    "secure-code-review": ("authentication", "sessions", "authorization or data-access rules", "server checks",
                        "database policies", "grants", "secrets", "tokens", "native or platform permissions",
                        "backup or transfer configuration", "new or upgraded dependency"),
    "api-review": ("contract consumed outside its deployable unit or published", "cross-service endpoints and events",
                   "webhooks", "public library or SDK interfaces", "external provider integration",
                   "internal module contracts stay with the Reviewer"),
    "privacy-review": ("collecting", "storing", "displaying", "sharing", "exporting", "deleting personal data",
                       "consent", "retention", "analytics", "third-party data flows"),
    "db-review": ("schema changes", "migrations", "database functions", "triggers", "access policies or grants",
                  "added queries over large or growing tables"),
    "performance-review": ("hot path", "large or growing data", "network or database calls in loops or per item",
                           "changed caching or concurrency", "added heavy client dependencies",
                           "performance target in the acceptance criteria"),
}
# Lines of the agents before this slice that were reworded or split, with the phrases that must still be found in the
# role's agent or skill. Every other line moved unchanged.
REWRITTEN = {
    "db-reviewer": {
        "Read the project's instructions, the rules for the changed areas and its migration conventions": (
            "Read the project's instructions, the rules for the changed areas and its migration conventions, then the"
            " changed migrations, schema, queries, functions and policies together with the existing schema they build"
            " on.",
            "Identify the database engine and version from the project's configuration, not from memory",
            "For a Supabase or Spring project, also use the `supabase-dev` skill or the `java-spring-dev` skill as a"
            " checklist.",
        ),
        # Issue #144: the review skills take the place of the specialized reviewers they point to.
        "Whether an access rule lets the wrong person reach data is shared with the `security-reviewer`": (
            "Whether an access rule lets the wrong person reach data is shared with the `secure-code-review` skill",
            "review that the rule is correct and testable, and point to it for attack scenarios",
        ),
        "Queries and indexes:": (
            "missing or redundant indexes for the new access patterns, unbounded results without pagination, full scans"
            " on growing tables",
            "the number of calls, such as N+1 queries, belongs to the `performance-review` skill when it runs",
            "ask for or read existing query plans instead of guessing",
        ),
    },
    "security-reviewer": {
        "Purpose, consent, minimization and retention belong to the `privacy-reviewer`": (
            "Purpose, consent, minimization and retention belong to the `privacy-review` skill and migration safety to"
            " the `db-review` skill",
            "here focus on exposure and access",
        ),
    },
    "privacy-reviewer": {
        "Access control and secret handling belong to the `security-reviewer`": (
            "Access control and secret handling belong to the `secure-code-review` skill; when a finding is mainly about"
            " them, point to it instead of duplicating it.",
        ),
    },
    "performance-reviewer": {
        "The number of database calls (N+1 queries, calls per item) belongs to this review": (
            "The number of database calls (N+1 queries, calls per item) belongs to this review; query plans and indexes"
            " belong to the `db-review` skill when it runs, so point to it instead of duplicating them.",
        ),
    },
    "api-reviewer": {
        "Check that authentication, webhook signature verification": (
            "Check that authentication, webhook signature verification, error hygiene, pagination, limits and timeouts"
            " exist and are part of the contract",
            "how strong the verification is belongs to the `secure-code-review` skill, and behavior at volume to the"
            " `performance-review` skill, so point to them instead of duplicating findings.",
        ),
    },
    "architecture-reviewer": {
        "Specialized reviewers: what the design will need": (
            "Review skills: which of the `secure-code-review`, `privacy-review`, `db-review`, `api-review`,"
            " `performance-review` and `ux-review` skills the review of the diff will need, named here so the plan"
            " accounts for them",
            "point to them instead of reviewing their areas in depth",
        ),
        "**Specialized reviewers:** which ones the diff will need": (
            '**Review skills:** which ones the diff will need and why, or "none" with the reason.',
        ),
    },
    "devops": {
        "What changed (files and behavior), checks added or updated": (
            "What changed (files and behavior), checks added or updated, every command you ran with its result, and what"
            " could only be verified in a real environment.",
            "whether the change touches secrets, permissions or dependencies so the main agent can start the review with"
            " the `secure-code-review` skill. A check you did not run is not a passing check.",
        ),
        # Issue #153: a minimal reference to the `testing` rule's test-first cycle.
        "Add or update automated checks for every new or changed behavior": (
            "Add or update automated checks for every new or changed behavior, test first where the `testing` rule asks"
            " for it:",
            "pipeline and script tests, policy or lint rules, container build and smoke checks, infrastructure"
            " validation or plan tests, as the project's tooling allows.",
        ),
    },
    "po": {
        # Issue #125: a recorded assumption also says how to reverse it.
        "A product document with: problem, users and outcome with success measures": (
            "A product document with: problem, users and outcome with success measures; epics and user stories with"
            " acceptance criteria; the prioritized backlog with the method and reasons; dependencies and risks; the"
            " proposed release cut and what is out; stories that need the Analyst, Architect or UX designer;",
            "open questions split into blocking (need the user) and recorded assumptions (each with its reason and how"
            " to reverse it). List every file written.",
            "The backlog is a proposal for the user to confirm and reprioritize, not an authorization to implement.",
        ),
        # Issue #127: the questions file of a discovery is a product artifact.
        "Write only product artifacts": (
            "Write only product artifacts (vision notes, personas, epics, stories, backlog, roadmap, questions file)"
            " inside the output location the main agent named.",
            "Never edit production code, tests, configuration, dependencies, migrations or the changelog.",
        ),
    },
    "metrics-analyst": {
        "Plan the instrumentation:": (
            "Avoid personal data in events; when some is unavoidable, flag it for the review with the `privacy-review`"
            " skill.",
        ),
        "The decision and questions; the metrics with exact definitions": (
            "the tracking plan (events, properties, triggers, identity and consent notes, items for the review with the"
            " `privacy-review` skill)",
        ),
    },
    "qa": {
        "Read the project's instructions and the rules for the changed areas; they define the verification": (
            "Read the project's instructions and the rules for the changed areas; they define the verification"
            " commands, the test layout and which operations are safe locally.",
            "use that skill (`flutter-dev`, `web-dev`, `supabase-dev`, `java-spring-dev`) for that stack's test levels,"
            " and the `e2e-testing` skill before writing acceptance tests.",
        ),
        "Close the gaps with acceptance tests (see below)": ("Close the gaps with acceptance tests",),
    },
    "dev": {
        "When the change touches a stack with a global skill": (
            "the `flutter-dev` skill, the `web-dev` skill, the `supabase-dev` skill and the `java-spring-dev` skill",
            "the `safe-refactor` skill when the task is a refactoring",
            "the project's own rules still win",
            "Websites and web applications are built mobile-first, as the `web-dev` skill describes.",
        ),
        # Issue #153: the tests come first, in the `testing` rule's red → green → refactor cycle.
        "Add or update automated tests for every new or changed behavior": (
            "Work test first, red → green → refactor, as the `testing` rule describes",
            "for every new or changed behavior, including negative and edge cases",
        ),
        "In a delivery invocation, the report the `delivery` skill defines": (
            "In a delivery invocation, the report the `delivery` skill defines, still ending with the record block your"
            " prompt asks for, when it asks for one.",
            "Otherwise, what changed (files and behavior), tests added or updated, the test-first record the `testing`"
            " rule asks for (or its exception),",
            "every check you ran with its command and result, and open questions or known limitations. A check you did"
            " not run is not a passing check.",
        ),
    },
    "architect": {
        "State the decision, its drivers": (
            "quality attributes such as security, privacy, reliability, performance, cost, operability, maintainability",
            "existing stack, team, budget, regulation, deadlines",
            "unknown drivers become open questions",
        ),
        "Map the current architecture that the decision touches:": (
            "modules and their dependencies, data ownership, contracts, integrations, deployment and the patterns the"
            " project already follows",
        ),
        "Compare the viable options": (
            "the smallest change to the current architecture (if only one option is viable, say why)",
            "cost, risk, reversibility and effort",
            "Do not introduce a new framework, service, datastore or pattern when the existing ones meet the"
            " requirements (see the `engineering-principles` rule).",
        ),
        "Recommend one option and define what the Dev needs:": (
            "module boundaries and responsibilities, contracts and data shapes at those boundaries, data model and"
            " migration approach, error handling, security and privacy boundaries (authentication, authorization,"
            " tenant or data-owner isolation, secrets), observability and how the design will be tested",
        ),
        "Name the risks and the signals": ("signals that would show it", "what would make the decision worth revisiting"),
        "Slice the implementation into": (
            "small, independently verifiable steps in order, each mapped to the acceptance criteria it satisfies",
            "the Dev, the DevOps engineer or the UX designer",
        ),
    },
    "ux": {
        "Map the users, their goal": ("the context of use (device, frequency, urgency, permissions per role)",),
        "Draw the flows:": (
            "main path, alternatives, errors, cancellation and recovery, with the entry and exit of each flow. Avoid"
            " dead ends.",
        ),
        "List the screens and, for each one, every state that applies:": (
            "first use or empty, loading, partial, error and retry, success, disabled with its reason, permission"
            " denied, and offline when the project supports it",
        ),
        "Specify the interaction:": (
            "what each control does, feedback after every action, guards against double submission, confirmation or"
            " undo for destructive actions, where focus goes when content appears or a step changes",
        ),
        "Design for accessibility from the start": (
            "(WCAG 2.2 AA as the baseline unless the project sets another): native controls with labels, visible focus,"
            " full keyboard operation, contrast of at least 4.5:1 for text and 3:1 for large text and interface"
            " components, targets of at least 24×24 CSS px (44 px or the platform guideline recommended), status never"
            " conveyed by color alone, announcements for dynamic messages, small screens and text scaling.",
        ),
        "Write the user-facing copy": (
            "in the project's language and tone: short, specific, free of jargon; errors say what happened and what to"
            " do next",
        ),
        "For websites and web applications, design mobile-first": (
            "as the `web-dev` skill describes: the phone layout comes first, and wider screens add to it",
            "When you deliver several widths, show the phone one first.",
        ),
    },
}


def read(rel: str) -> str:
    return (REPO_ROOT / rel).read_text(encoding="utf-8")


def git_show(commit: str, rel: str) -> str | None:
    result = subprocess.run(["git", "-C", str(REPO_ROOT), "show", f"{commit}:{rel}"], capture_output=True)
    return result.stdout.decode("utf-8") if result.returncode == 0 else None


def frontmatter(text: str) -> dict:
    return yaml.safe_load(text.split("---\n", 2)[1])


def body(text: str) -> str:
    return text.split("\n---\n", 1)[1] if text.startswith("---\n") else text


def units(text: str) -> list[str]:
    """The content lines of a Markdown body: no headings or blank lines, list markers and indentation removed."""
    lines = (line.strip() for line in body(text).split("\n"))
    return [re.sub(r"^(?:- |\d+\. )", "", line) for line in lines if line and not line.startswith("#")]


def section_titles(text: str) -> list[str]:
    return re.findall(r"(?m)^## (.+)$", text)


def review_step(instructions: str) -> str:
    return instructions.split("5. **Reviewer**", 1)[1].split("\n6. **QA**", 1)[0]


class SkillsTests(unittest.TestCase):
    """AC-S4.1, AC32 and N1: fourteen hidden skills, managed and required, without references or copied rules."""

    def test_the_fourteen_skills_are_hidden_like_delivery(self) -> None:
        self.assertEqual(len(NEW_SKILLS), 14)

        for name in NEW_SKILLS:
            with self.subTest(skill=name):
                fields = frontmatter(read(f"core/skills/{name}/SKILL.md"))
                policy = yaml.safe_load(read(f"core/skills/{name}/agents/openai.yaml"))

                self.assertEqual(fields["name"], name)
                self.assertTrue(fields["description"].strip())
                self.assertIs(fields["disable-model-invocation"], True)
                self.assertEqual(policy, {"policy": {"allow_implicit_invocation": False}})
                self.assertFalse((REPO_ROOT / f"core/skills/{name}/references").exists())

    def test_each_skill_is_managed_for_both_targets_and_required_by_the_validator(self) -> None:
        managed = read("scripts/lib/common.sh")

        for name in NEW_SKILLS:
            with self.subTest(skill=name):
                self.assertIn(f'"core/skills/{name}|.claude/skills/{name}|claude"', managed)
                self.assertIn(f'"core/skills/{name}|.agents/skills/{name}|codex"', managed)
                self.assertIn(f"core/skills/{name}/SKILL.md", validate.REQUIRED_FILES)
                self.assertIn(f"core/skills/{name}/agents/openai.yaml", validate.REQUIRED_FILES)

    def test_no_skill_copies_a_paragraph_of_a_rule(self) -> None:
        # AC32: rules are cited by name; no line of at least 60 characters of a rule appears in a new skill.
        rule_lines = {line for path in (REPO_ROOT / "core/rules").glob("*.md") for line in units(read(path.relative_to(REPO_ROOT).as_posix()))
                      if len(line) >= 60}

        for name in NEW_SKILLS:
            with self.subTest(skill=name):
                self.assertEqual(set(units(read(f"core/skills/{name}/SKILL.md"))) & rule_lines, set())

    def test_no_new_skill_names_the_records_instrument(self) -> None:
        # N1: the benchmark's isolation finds the instrument only where it removes it.
        for name in NEW_SKILLS:
            with self.subTest(skill=name):
                self.assertIsNone(re.search(r"process[- ]metrics|phase=", read(f"core/skills/{name}/SKILL.md"), re.I))


class TriggerTests(unittest.TestCase):
    """AC25, AC28 and AC-S4.3: the triggers live in full in the skills and as one compact line each in the
    instructions."""

    def test_ac25_each_review_skill_states_todays_trigger_in_full(self) -> None:
        for name, trigger in TRIGGERS.items():
            with self.subTest(skill=name):
                applies = read(f"core/skills/{name}/SKILL.md").split("## When it applies\n\n", 1)[1].split("\n\n")[0]

                self.assertEqual(applies, "When " + trigger)

    def test_ac25_the_triggers_are_those_of_the_instructions_before_this_slice(self) -> None:
        before = git_show(BEFORE_COMMIT, "core/instructions.md")

        if before is None:
            self.skipTest(f"commit {BEFORE_COMMIT} is not available in this clone")

        for name, trigger in TRIGGERS.items():
            with self.subTest(skill=name):
                self.assertIn(f"   - `{REVIEW_SKILLS[name]}` when {trigger}\n", before)

    def test_ac28_ux_review_checks_the_interface_against_the_confirmed_design(self) -> None:
        skill = read("core/skills/ux-review/SKILL.md")

        self.assertIn("it also checks the implementation against the confirmed design when the UX designer ran", skill)
        self.assertIn("they and the confirmed design, when there is one, define the expected patterns and states", skill)

    def test_ac_s4_3_one_compact_line_per_review_skill_with_every_condition(self) -> None:
        step = review_step(read("core/instructions.md"))
        bullets = re.findall(r"(?m)^   - (.*)$", step)

        self.assertEqual(len(bullets), len(CONDITIONS))
        self.assertIn("with the `change-review` skill", step)
        self.assertFalse([bullet for bullet in bullets if " when the diff " in bullet])

        for name, conditions in CONDITIONS.items():
            # Issue #144: a review skill's line names only the skill, which a `dev-reviewer` run takes; `ux-review`
            # stays with the `ux-reviewer` agent until the `ux` pair.
            start = "`ux-review`, run by the `ux-reviewer` agent: " if name == "ux-review" else f"`{name}`: "
            line = next(bullet for bullet in bullets if bullet.startswith(start))

            with self.subTest(skill=name):
                self.assertTrue(line.startswith(start))

                for condition in conditions:
                    self.assertIn(condition, line)

    def test_ac34_the_instructions_stay_below_their_budget(self) -> None:
        self.assertLess(len(read("core/instructions.md").encode("utf-8")), INSTRUCTIONS_BUDGET_BYTES)


class LeanAgentTests(unittest.TestCase):
    """AC31: the agents hold no checklist, cite their skill in the canonical form and are smaller in total."""

    def test_no_agent_holds_a_checklist_section(self) -> None:
        for path in sorted((REPO_ROOT / "core/agents").glob("*.md")):
            text = path.read_text(encoding="utf-8")

            with self.subTest(agent=path.stem):
                for heading in CHECKLIST_HEADINGS:
                    self.assertNotIn(f"\n{heading}\n", text)

    def test_each_lean_agent_follows_its_skill_cited_in_the_canonical_form(self) -> None:
        for agent, skill in LEAN_AGENTS.items():
            text = read(f"core/agents/{agent}.md")
            how = text.split("\n## How to work\n\n", 1)[1].split("\n\n## ", 1)[0]
            output = text.split("\n## Output\n\n", 1)[1]

            with self.subTest(agent=agent):
                self.assertIn(f"the `{skill}` skill describes", how)
                self.assertIn(f"the `{skill}` skill defines.", output)

    def test_the_agents_total_is_below_the_budget_commit(self) -> None:
        total = sum(len(path.read_bytes()) for path in (REPO_ROOT / "core/agents").glob("*.md"))

        self.assertLess(total, AGENTS_BUDGET_BYTES)

    def test_the_budget_is_the_total_of_its_commit(self) -> None:
        listing = subprocess.run(["git", "-C", str(REPO_ROOT), "ls-tree", "-l", AGENTS_BUDGET_COMMIT, "core/agents/"],
                                 capture_output=True, text=True)

        if listing.returncode != 0 or not listing.stdout:
            self.skipTest(f"commit {AGENTS_BUDGET_COMMIT} is not available in this clone")

        self.assertEqual(sum(int(line.split()[3]) for line in listing.stdout.splitlines()), AGENTS_BUDGET_BYTES)


class MovedKnowledgeTests(unittest.TestCase):
    """AC31 and "move, do not rewrite": every line of each agent before this slice is in the agent or its skill."""

    def setUp(self) -> None:
        for commit in (BEFORE_COMMIT, LAST_COMMIT_WITH_RETIRED_AGENTS):
            if git_show(commit, "core/agents/dev.md") is None:
                self.skipTest(f"commit {commit} is not available in this clone")

    def test_every_line_of_each_agent_before_this_slice_is_still_found(self) -> None:
        # A retired agent (issue #157) is read at the last commit that has it; its skill is read as it is now.
        current = {path.stem for path in (REPO_ROOT / "core/agents").glob("*.md")}

        self.assertFalse(current & set(RETIRED_LEAN_AGENTS))

        for agent in sorted(current | set(RETIRED_LEAN_AGENTS)):
            skill = LEAN_AGENTS.get(agent) or RETIRED_LEAN_AGENTS.get(agent)
            definition = (read(f"core/agents/{agent}.md") if agent in current
                          else git_show(LAST_COMMIT_WITH_RETIRED_AGENTS, f"core/agents/{agent}.md"))
            now = definition + ("\n" + read(f"core/skills/{skill}/SKILL.md") if skill else "")
            lines = set(units(now))
            rewritten = REWRITTEN.get(agent, {})
            used = set()

            for line in units(git_show(BEFORE_COMMIT, f"core/agents/{agent}.md")):
                with self.subTest(agent=agent, line=line[:60]):
                    prefixes = [prefix for prefix in rewritten if line.startswith(prefix)]

                    if not prefixes:
                        self.assertIn(line, lines)
                        continue

                    used.update(prefixes)

                    for phrase in rewritten[prefixes[0]]:
                        self.assertIn(phrase.lower(), now.lower())

            self.assertEqual(set(rewritten) - used, set(), f"rewordings that no line of {agent} needs")


class DelegatedRoleTests(unittest.TestCase):
    """AC-S4.4: a role run by another AI still sends every rule and skill it sent before this slice, plus the skill
    its agent now follows (a rule or skill cited only inside a sent skill is not sent)."""

    def setUp(self) -> None:
        if git_show(BEFORE_COMMIT, "core/agents/dev.md") is None:
            self.skipTest(f"commit {BEFORE_COMMIT} is not available in this clone")
        sys.path[:0] = [str(REPO_ROOT / "second-ai"), str(REPO_ROOT / "settings")]
        self.addCleanup(lambda: [sys.path.remove(path) for path in (str(REPO_ROOT / "second-ai"), str(REPO_ROOT / "settings"))])
        import sa_roles

        self.roles = sa_roles

    def test_each_delegable_role_sends_what_it_sent_before_and_its_skill(self) -> None:
        # The reviewers generated from a role's source (issue #144) had no definition before this slice.
        for role in sorted(set(self.roles.ROLES) - set(self.roles.PAIRED_REVIEWERS)):
            before = self.roles.neutral(git_show(BEFORE_COMMIT, f"core/agents/{role}.md"))
            now = self.roles.neutral(read(f"core/agents/{role}.md"))

            with self.subTest(role=role):
                self.assertLessEqual(set(self.roles.cited(before)), set(self.roles.cited(now)))
                self.assertLessEqual(set(self.roles.cited_skills(before)), set(self.roles.cited_skills(now)))

                if role in LEAN_AGENTS:
                    self.assertIn(LEAN_AGENTS[role], self.roles.cited_skills(now))


class RoleSourceTests(unittest.TestCase):
    """AC-S4.2: the six role sources have, in order, the identity paragraph, Knowledge, How to work, Limits and Output;
    only the `dev` and the `architect` have review keys (issue #144)."""

    def test_ac_s4_2_section_order_of_the_six_sources(self) -> None:
        for role in ROLE_SOURCES:
            text = read(f"core/agents/{role}.md")
            head = body(text).split("\n## ", 1)[0].strip("\n").split("\n\n")

            with self.subTest(role=role):
                self.assertEqual(section_titles(text), SOURCE_SECTIONS)
                self.assertEqual(len(head), 2)
                self.assertTrue(head[0].startswith("# "))
                self.assertTrue(head[1].startswith("You are a senior "))
                review_keys = sorted(key for key in frontmatter(text) if key.startswith("review_"))
                self.assertEqual(review_keys, ["review_description", "review_skill"] if role in ("dev", "architect") else [])

    def test_the_knowledge_of_the_paired_roles_names_their_skills(self) -> None:
        knowledge = {role: read(f"core/agents/{role}.md").split("\n## Knowledge\n\n", 1)[1].split("\n\n## ", 1)[0]
                     for role in ROLE_SOURCES}

        for skill in ("flutter-dev", "web-dev", "supabase-dev", "java-spring-dev", "safe-refactor", "devops",
                      "tech-writing", "debugging"):
            self.assertRegex(knowledge["dev"], rf"\b[Tt]he `{skill}` skill\b")
        self.assertIn("The `engineering-principles` rule", knowledge["dev"])
        self.assertIn("the `testing` rule", knowledge["dev"])
        self.assertIn("the `visual-identity` skill", knowledge["ux"])
        self.assertIn("the `web-dev` skill", knowledge["ux"])
        self.assertIn("the `product-metrics` skill", knowledge["po"])
        self.assertIn("the `product-metrics` skill", knowledge["analyst"])
        self.assertIn("the `e2e-testing` skill", knowledge["qa"])


if __name__ == "__main__":
    unittest.main()
