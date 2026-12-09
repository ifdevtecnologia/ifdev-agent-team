"""Tests for scripts/build_targets.py.

Generator behavior is tested on copies of the sources in temporary directories; the golden tests
compare the committed Claude output (files, agent frontmatter, adapter, footer and the exact body
wording) with the installed files of the last commit before the neutral layout (decision record
0004), read from Git rather than from hard-coded copies.
"""

from __future__ import annotations

import re
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(REPO_ROOT / "scripts"))

import build_targets  # noqa: E402

PRE_0004_COMMIT = "e79c8ae9e4c284cfa9a2ca6a501591299584fae7"
SCRIPT = REPO_ROOT / "scripts/build_targets.py"


def git_show(commit: str, rel: str) -> bytes | None:
    result = subprocess.run(["git", "-C", str(REPO_ROOT), "show", f"{commit}:{rel}"], capture_output=True)
    return result.stdout if result.returncode == 0 else None


# The reviewers generated from the paired sources of the repository (issue #144).
GENERATED_REVIEWERS = {"architect-reviewer", "dev-reviewer"}


def frontmatter(text: str) -> str:
    """The frontmatter block of a Markdown definition, delimiters included."""
    lines = text.split("\n")
    return "\n".join(lines[: lines.index("---", 1) + 1])


def split_frontmatter(text: str) -> tuple[str, str]:
    """(frontmatter with its delimiters, body); a text without frontmatter is all body."""
    if not text.startswith("---\n"):
        return "", text
    head = frontmatter(text)
    return head, text[len(head) :]


# Slice B of decision record 0004 rewords the neutral text and changes nothing else. Applied in
# order to the bodies of the pre-0004 files, these edits must give the generated bodies exactly:
# any other wording change, deletion or insertion fails the golden test.
NEUTRAL_WORDING = (
    ("Blocked Write/Edit tools do not prevent writing through Bash;", "Even where file-edit tools are blocked, the shell can still write;"),
    (r"\bBash\b", "the shell"),
    ("the project's `CLAUDE.md`, `AGENTS.md`", "the project's instructions"),
    ("read its `~/.claude/skills/<name>/SKILL.md`", "use that skill"),
    (r"`~/\.claude/rules/([\w-]+)\.md`", r"the `\1` rule"),
    (r"`~/\.claude/skills/([\w-]+)/SKILL\.md`", r"the `\1` skill"),
)
FRESH_CONTEXT_FALLBACK = (
    "the tool cannot start a role in a fresh context, run each role in a new session with a written"
    " hand-off (objective, acceptance criteria, scope and the previous role's report); when that is not"
    ' possible either, state "independent review not performed" for that role and report PARTIAL. When '
)
PROCESS_METRICS_SENTENCE = (
    "**Process metrics.** On a task tracked by an issue, follow the `process-metrics` skill, which records role runs"
    " and board moves; the project's instructions choose its mode with `process-metrics: on`, `local` or `off`, and"
    " without that line the skill asks the user first."
    " If the skill is not installed, say so in the report and continue without it."
    " With the mode `on` or `local`, its estimation step runs before the Dev."
)
SECOND_AI_SENTENCE = (
    "**Second validation.** At the start of a task that changes executable behavior, follow the `second-ai` skill when"
    " it is installed: where the user's toolkit settings and the project allow it, another AI also reviews the change"
    " and each architecture proposal and checks the change against the acceptance criteria in each Testing cycle,"
    " which never replaces a role, approves or blocks the delivery."
    # Issue #113: a phase run by another AI, a neutral clause true for every conducting AI.
    " When the `plan` of the `second-ai` skill reports a Review or Architecture phase as run by another AI, that AI"
    " runs the phase's roles in place of the main AI's and the main AI's role still runs before the gate opens; this"
    " is not the second validation."
)
# Issues #78 to #80: a pointer paragraph to the process-metrics skill before the first section of these agents.
ESTIMATOR_POINTER = (
    "When the prompt starts with `issue <repo>#<n> phase=estimate`, follow the estimation mode of the"
    " `process-metrics` skill in place of your procedure and Output sections; your Limits still apply: read only, and"
    " return only your own estimate."
)
# Issue #112: the architect votes the story points and estimates no part.
ARCHITECT_POINTER = ESTIMATOR_POINTER.replace("`process-metrics` skill", "`process-metrics` skill (the architect: only its vote)")
DEV_POINTER = (
    ESTIMATOR_POINTER + " When no product owner ran, also list the roles you ask to estimate, for the main agent to"
    " start them; implement only from a later `phase=execute` prompt."
)
PACKAGE_POINTER = (
    "When the prompt starts with `issue <repo>#<n> phase=execute`, give each story selected for implementation the"
    " estimation package of the `process-metrics` skill, never minutes, cost or tokens."
)
POINTERS = {
    "analyst": (PACKAGE_POINTER, "How to work"),
    "api-reviewer": (ESTIMATOR_POINTER, "What to evaluate"),
    # Issue #112: the architect votes the story points.
    "architect": (ARCHITECT_POINTER, "How to work"),
    "db-reviewer": (ESTIMATOR_POINTER, "What to evaluate"),
    "dev": (DEV_POINTER, "How to work"),
    "devops": (DEV_POINTER, "How to work"),
    "performance-reviewer": (ESTIMATOR_POINTER, "What to evaluate"),
    "po": (PACKAGE_POINTER, "How to work"),
    "privacy-reviewer": (ESTIMATOR_POINTER, "What to evaluate"),
    "qa": (ESTIMATOR_POINTER, "What to do"),
    "reviewer": (ESTIMATOR_POINTER, "What to evaluate"),
    "security-reviewer": (ESTIMATOR_POINTER, "What to evaluate"),
    "ux-reviewer": (ESTIMATOR_POINTER, "What to evaluate"),
}
# One-off sentences, applied before NEUTRAL_WORDING; each must occur exactly once in its file.
ONE_OFF_WORDING = {
    "CLAUDE.md": (
        (
            "Project instructions (`CLAUDE.md`, `AGENTS.md`, `.claude/rules/`, `.claude/skills/`, `.claude/agents/`)",
            "The **project's instructions** are its `AGENTS.md` plus the coding tool's own project files (for"
            " example `CLAUDE.md` and `.claude/` with its rules, skills and agents, or `.codex/`); they",
        ),
        ("Project-specific reviewers (`.claude/agents/`),", "Project-specific reviewers defined in the project's instructions,"),
        ("agents read a skill at `~/.claude/skills/<name>/SKILL.md`", "agents use a skill by name"),
        ("never skip a role silently. When ", "never skip a role silently. When " + FRESH_CONTEXT_FALLBACK),
        # Issue #77: the process-metrics sentence and its entry in the global skills list.
        ("do not replace them.\n", "do not replace them.\n\n" + PROCESS_METRICS_SENTENCE + "\n"),
        (
            "`e2e-testing` (acceptance and end-to-end tests) and",
            "`e2e-testing` (acceptance and end-to-end tests), `process-metrics` (process records on the task's issue) and",
        ),
        # Issue #119: agents never change the toolkit settings file.
        (
            "- Do not change permissions, settings or hooks to get around a restriction",
            "- Never edit, append to, replace, move, delete or change the permissions of the toolkit settings file"
            " (`~/.config/ifdev-agent-team/config.md`) or its directory, and never tick projects in it: only the user changes"
            " it, by hand (the installer only creates it when absent).\n- Do not change permissions, settings or hooks to get"
            " around a restriction",
        ),
        # Issue #118: the architecture reviewer after the Architect and in the global agents list.
        ("Analyst, Architect, UX designer,", "Analyst, Architect, Architecture reviewer, UX designer,"),
        (
            "say so in the report. The main agent takes its blocking questions to the user before implementing,",
            "say so in the report. Whenever it runs, the `architecture-reviewer` agent then reviews the proposal,"
            " read-only, given the proposal and its context but not the requester's opinion, and returns numbered"
            " findings with a verdict (approved, approved with reservations or redo); material findings go back to the"
            " `architect` before the decision goes to the owner. The main agent takes the blocking questions of both"
            " to the user before implementing,",
        ),
        (
            "`architect` (read-only technical decisions), ",
            "`architect` (read-only technical decisions), `architecture-reviewer` (read-only review of the architect's"
            " proposal), ",
        ),
        # Issue #110: the sentence that points to the second-ai skill and its entry in the global skills list.
        (PROCESS_METRICS_SENTENCE + "\n", PROCESS_METRICS_SENTENCE + "\n\n" + SECOND_AI_SENTENCE + "\n"),
        (
            "`process-metrics` (process records on the task's issue) and",
            "`process-metrics` (process records on the task's issue), `second-ai` (second review by another AI) and",
        ),
    ),
    "agents/db-reviewer.md": (
        (
            "read `~/.claude/skills/supabase-dev/SKILL.md` or `~/.claude/skills/java-spring-dev/SKILL.md`",
            "use the `supabase-dev` or `java-spring-dev` skill",
        ),
        # Issue #146: each skill in the citation form a role run by another AI sends.
        ("use the `supabase-dev` or `java-spring-dev` skill", "use the `supabase-dev` skill or the `java-spring-dev` skill"),
    ),
    "agents/reviewer.md": (
        # Issue #146: each skill in the citation form a role run by another AI sends.
        (
            " (`flutter-dev`, `web-dev`, `supabase-dev`, `java-spring-dev`) as that stack's checklist.",
            " as that stack's checklist: the `flutter-dev` skill, the `web-dev` skill, the `supabase-dev` skill or the `java-spring-dev` skill.",
        ),
    ),
    "agents/security-reviewer.md": (
        # Issue #146: each skill in the citation form a role run by another AI sends.
        (
            " (`flutter-dev`, `web-dev`, `supabase-dev`, `java-spring-dev`) for that stack's pitfalls.",
            " for that stack's pitfalls: the `flutter-dev` skill, the `web-dev` skill, the `supabase-dev` skill or the `java-spring-dev` skill.",
        ),
        (
            "If the project provides a specialized security or access reviewer in `.claude/agents/`,",
            "If the project's instructions provide a specialized security or access reviewer,",
        ),
    ),
}
# Issue #141: the main agent only orchestrates and the dev delivers; the always-loaded text is shorter.
ISSUE_141_INSTRUCTIONS = (
    (
        'The main agent orchestrates, owns the plan and the delivery, and relays the findings.',
        'The main agent only orchestrates (see **Main agent**).',
    ),
    (
        (
            'Product owner, Metrics analyst, Analyst, Architect, Architecture reviewer, UX designer, Visual '
            'designer, Debugger, Reviewer and QA always run in their own fresh context.'
        ),
        'Every role runs in its own fresh context.',
    ),
    (
        (
            'the `po` agent turns it into epics and user stories with story-level acceptance criteria, '
            'priorities with their reasons and a release cut,'
        ),
        (
            'the `po` agent turns it into epics and user stories with acceptance criteria, reasoned priorities '
            'and a release cut,'
        ),
    ),
    (
        (
            'The main agent takes the blocking questions of both to the user before implementing, handled as for '
            'the Analyst.'
        ),
        'The blocking questions of both are handled as for the Analyst.',
    ),
    (
        (
            'and the main agent or the Dev records it where the project keeps decision records, with its status '
            'changed from proposed to accepted'
        ),
        'and the Dev records it where the project keeps decision records, with its status set to accepted',
    ),
    (
        (
            'into flows, a screen inventory with every state, interaction and accessibility notes, copy and, '
            'when asked, a low/mid-fidelity prototype,'
        ),
        (
            'into flows, screens with every state, interaction and accessibility notes, copy and, when asked, a '
            'prototype,'
        ),
    ),
    (
        'changes without a user interface, and say so',
        'changes without an interface, and say so',
    ),
    (
        (
            'The main agent takes its blocking questions to the user before implementing; if the user is not '
            'available, record them, continue only with the screens or slices they do not block and report '
            'PARTIAL, or BLOCKED when nothing can proceed.'
        ),
        'Its blocking questions are handled as for the Analyst, by screens or slices.',
    ),
    (
        (
            'the `designer` agent proposes distinct options with their rationale, an SVG master and raster '
            'previews checked at small sizes and on light and dark grounds, and flags font and asset licensing, '
            'writing only design files in the location the main agent names; its blocking questions are handled '
            'as for the `ux` agent. When both apply, run the `designer` first so the `ux` agent works from the '
            'confirmed identity. The confirmed identity guides'
        ),
        (
            'the `designer` agent proposes options with their rationale, writing only design files in the '
            'location the main agent names, before the `ux` agent when both apply; its blocking questions are '
            'handled as for the `ux` agent, and the confirmed identity guides'
        ),
    ),
    (
        (
            'following the confirmed architecture decision, design and visual identity when the Architect, the '
            'UX designer and the visual designer ran,'
        ),
        'following the confirmed decision, design and visual identity when they exist,',
    ),
    (
        'The main agent may implement itself; it then holds the Dev role. ',
        '',
    ),
    (
        (
            '(or, when the change spans application and infrastructure, works with the `dev` agent on separate '
            'slices, in sequence or on disjoint files)'
        ),
        (
            '(or, when the change spans application and infrastructure, splits it with the `dev` agent into '
            'separate slices)'
        ),
    ),
    (
        'before the main agent delivers them with the change.',
        (
            'before the delivery.\n7. **Delivery**: then a `dev` delivery invocation, as the `git-workflow` rule '
            "says. The item's status follows each delivery result as that rule maps it. When the Dev reports "
            "`checks not registered`, the main agent waits as its tool's notes say: with checks, it starts one "
            '`dev` invocation to continue the delivery, never a second; with none, the result is `no checks`.'
        ),
    ),
    (
        (
            'Fix material findings from the reviewers and QA (via Dev or directly), rerun the affected checks '
            'and, when the fix is not trivial, ask the role that raised the finding to confirm.'
        ),
        (
            'The Dev fixes material findings from the reviewers and QA and reruns the affected checks; when the '
            'fix is not trivial, the role that raised the finding confirms it.'
        ),
    ),
    (
        'If an agent is unavailable (for example the installer was not rerun after an update), report it',
        'If an agent is unavailable, report it',
    ),
    (
        'do not replace them.\n\n**Process metrics.**',
        (
            'do not replace them.\n\n**Main agent.** It runs the `second-ai` plan, starts each role with its '
            'hand-off, takes blocking questions to the user, keeps the issue and the board, publishes the '
            'process records described below, consolidates the findings and writes the final report. Every '
            "change to a task file (code, tests, configuration, documentation, decision records, the project's "
            "instructions) is made by a role. Before moving on or delivering, it verifies each role's relevant "
            'claims (checks passed, files changed, findings fixed, pull request and check state) with read-only '
            "evidence: the diff, logs on disk, the pull request's checks or a check-only command that leaves "
            '`git status` and file contents unchanged. A claim that does not hold goes back to the role that '
            'made it; the main agent never fixes it. The final report separates what was verified from what was '
            'only reported.\n\n**Process metrics.**'
        ),
    ),
    (
        '`second-ai` (second review by another AI) and the stack skills',
        "`second-ai` (second review by another AI), `delivery` (the Dev's delivery) and the stack skills",
    ),
    (
        (
            'Global agents: `po` (user stories, backlog and prioritization, product files only), '
            '`metrics-analyst` (metrics, instrumentation and experiments, analytics documents only), `analyst` '
            '(read-only requirements analysis), `architect` (read-only technical decisions), '
            "`architecture-reviewer` (read-only review of the architect's proposal), `ux` (UX design and "
            'prototypes, design files only), `designer` (logos, visual identity and brand assets, design files '
            'only), `debugger` (read-only root-cause investigation), `dev` (implementation), `devops` (CI/CD, '
            'infrastructure and observability, local verification only), `tech-writer` (documentation files '
            'only), `reviewer` (independent read-only review), `ux-reviewer`, `security-reviewer`, '
            '`api-reviewer`, `privacy-reviewer`, `db-reviewer` and `performance-reviewer` (specialized read-only '
            'reviews) and `qa` (independent verification and acceptance tests, test files only).'
        ),
        (
            'Global agents: `po`, `metrics-analyst`, `analyst`, `architect`, `architecture-reviewer`, `ux`, '
            '`designer`, `debugger`, `dev`, `devops`, `tech-writer`, `reviewer`, `ux-reviewer`, '
            '`security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer` and '
            "`qa`; each agent's description says what it does and may write."
        ),
    ),
)
ISSUE_141_AGENTS = {
    'agents/dev.md': (
        (
            '## How to work\n\n1.',
            (
                '## How to work\n\nIn a delivery invocation, which the prompt names, follow the `delivery` skill in '
                'place of the steps below.\n\n1.'
            ),
        ),
        (
            (
                '- Delivery belongs to the main agent: commits, pushes, pull requests, deploys, remote migrations '
                'and any change to external services are out of this role.'
            ),
            (
                '- Commit, push and open pull requests only in a delivery invocation, as the `git-workflow` rule '
                'authorizes and the `delivery` skill describes. Never deploy, apply or migrate anything remote, and '
                'make no other change to external services.'
            ),
        ),
        (
            '## Output\n\nWhat changed',
            (
                '## Output\n\nIn a delivery invocation, the report the `delivery` skill defines, still ending with the '
                'record block your prompt asks for, when it asks for one. Otherwise, what changed'
            ),
        ),
    ),
    'agents/qa.md': (
        (
            '## Acceptance tests\n',
            (
                'When the hand-off includes test files that the second AI proposed and the Reviewer approved, run '
                'the steps it gives (the hash check, the accept file in its private directory and the `apply` '
                'command) before step 5, report what they wrote and run those files without rewriting them.\n\n## '
                'Acceptance tests\n'
            ),
        ),
        (
            '- Delivery belongs to the main agent: no commits, pushes or pull requests.',
            '- Delivery belongs to the Dev role: no commits, pushes or pull requests.',
        ),
    ),
    'agents/devops.md': (
        (
            (
                "These belong to the main agent with the user's explicit authorization for that operation and "
                'destination.'
            ),
            (
                "They are out of this role and need the user's explicit authorization for that operation and "
                'destination.'
            ),
        ),
        (
            '- Delivery belongs to the main agent: no commits, pushes or pull requests.',
            (
                '- No commits, pushes or pull requests: a fresh `dev` delivery invocation delivers your change, even '
                'in the Dev role, and follows its checks.'
            ),
        ),
    ),
}
# Frontmatter edits since decision record 0004, applied to the old frontmatter.
FRONTMATTER_WORDING = {
    "agents/dev.md": (
        # Issue #141: the dev delivers in a delivery invocation and waits for checks with the Monitor tool.
        ('local checks, without delivering it. Use as', (
            'local checks and, in a separate delivery invocation after review and QA, commits, pushes, opens the '
            'pull request and follows its checks. Use as'
        )),
        ("tools: Read, Glob, Grep, Bash, Write, Edit\n", "tools: Read, Glob, Grep, Bash, Write, Edit, Monitor\n"),
    ),
}
# Agents created after decision record 0004, with no old file to compare: each is generated like the others, the
# reviewers generated from the `dev` and the `architect` (issue #144) included.
AGENTS_ADDED_SINCE_0004 = {"architecture-reviewer.md", *(f"{name}.md" for name in sorted(GENERATED_REVIEWERS))}
for _agent, (_pointer, _heading) in POINTERS.items():
    ONE_OFF_WORDING[f"agents/{_agent}.md"] = (
        *ONE_OFF_WORDING.get(f"agents/{_agent}.md", ()),
        (f"\n\n## {_heading}\n", f"\n\n{_pointer}\n\n## {_heading}\n"),
    )
# Issue #143: one compact trigger line per review skill replaces the specialized reviewer criteria, whose full text
# moved to the skills; the hidden role skills stay out of the global skills list.
ISSUE_143_INSTRUCTIONS = (
    (
        (
            "5. **Reviewer**: the `reviewer` agent reviews the actual diff, read-only, including its conformance to the "
            "confirmed architecture decision when the Architect ran. Specialized reviewers run alongside it, each in its "
            "own fresh context, only when the diff meets their criterion (state which ran, or why none did, in the "
            "report):\n"
            "   - `ux-reviewer` when the diff changes a user interface: screens, components, layout, styles, user-facing "
            "text or navigation in any client; it also checks the implementation against the confirmed design when the "
            "UX designer ran.\n"
            "   - `security-reviewer` when the diff touches authentication or sessions, authorization or data-access "
            "rules (server checks, database policies or grants), secrets or tokens, native or platform permissions, "
            "backup or transfer configuration, or adds or upgrades a dependency.\n"
            "   - `api-reviewer` when the diff adds or changes a contract consumed outside its deployable unit or "
            "published (cross-service endpoints and events, webhooks, public interfaces of libraries or SDKs) or an "
            "integration with an external provider; internal contracts between modules stay with the Reviewer.\n"
            "   - `privacy-reviewer` when the diff collects, stores, displays, shares, exports or deletes personal data, "
            "or changes consent, retention, analytics or third-party data flows.\n"
            "   - `db-reviewer` when the diff alters the schema, migrations, database functions, triggers, access "
            "policies or grants, or adds queries over large or growing tables.\n"
            "   - `performance-reviewer` when the diff touches a hot path, handles large or growing data, adds network "
            "or database calls in loops or per item, changes caching or concurrency, adds heavy client dependencies, "
            "or the acceptance criteria set a performance target.\n"
        ),
        (
            "5. **Reviewer**: the `reviewer` agent reviews the actual diff, read-only, with the `change-review` skill, "
            "including its conformance to the confirmed architecture decision when the Architect ran. Specialized "
            "reviewers run alongside it, each in its own fresh context with its review skill, only when the diff meets "
            "its trigger (state which ran, or why none did, in the report):\n"
            "   - `ux-reviewer` (`ux-review`): a user interface in any client (screens, components, layout, styles, "
            "user-facing text, navigation), checked against the confirmed design when the UX designer ran.\n"
            "   - `security-reviewer` (`secure-code-review`): authentication, sessions, authorization or data-access rules "
            "(server checks, database policies, grants), secrets, tokens, native or platform permissions, backup or "
            "transfer configuration, a new or upgraded dependency.\n"
            "   - `api-reviewer` (`api-review`): an added or changed contract consumed outside its deployable unit or "
            "published (cross-service endpoints and events, webhooks, public library or SDK interfaces) or external "
            "provider integration; internal module contracts stay with the Reviewer.\n"
            "   - `privacy-reviewer` (`privacy-review`): collecting, storing, displaying, sharing, exporting or deleting "
            "personal data; consent, retention, analytics or third-party data flows.\n"
            "   - `db-reviewer` (`db-review`): schema changes, migrations, database functions, triggers, access "
            "policies or grants, or added queries over large or growing tables.\n"
            "   - `performance-reviewer` (`performance-review`): a hot path, large or growing data, network or database "
            "calls in loops or per item, changed caching or concurrency, added heavy client dependencies, or a "
            "performance target in the acceptance criteria.\n"
        ),
    ),
)
# Issue #144: the `dev-reviewer` and the `architect-reviewer` take the review and architecture review steps, the review
# skills lose the agent names in their trigger lines, and the agent list names the two generated reviewers.
ISSUE_144_INSTRUCTIONS = (
    ("Every role runs in its own fresh context. The main agent only orchestrates (see **Main agent**).",
     "Every role runs in its own fresh context. A reviewer gets neither the implementer's history nor the requester's "
     "opinion, and no one approves their own work. The main agent only orchestrates (see **Main agent**)."),
    ("its flagged items go to the `privacy-reviewer`.", "its flagged items go to the privacy review."),
    ("Whenever it runs, the `architecture-reviewer` agent then reviews the proposal, read-only,",
     "Whenever it runs, the `architect-reviewer` agent then reviews the proposal, read-only, with the "
     "`architecture-review` skill,"),
    ("5. **Reviewer**: the `reviewer` agent reviews the actual diff, read-only, with the `change-review` skill, including "
     "its conformance to the confirmed architecture decision when the Architect ran. Specialized reviewers run alongside "
     "it, each in its own fresh context with its review skill, only when the diff meets its trigger (state which ran, or "
     "why none did, in the report):",
     "5. **Reviewer**: the `dev-reviewer` agent reviews the actual diff, read-only, with the `change-review` skill, "
     "including its conformance to the confirmed architecture decision when the Architect ran, then once per review "
     "skill below whose trigger the diff meets, each in a fresh run (state which ran, or why none did, in the report):"),
    ("   - `security-reviewer` (`secure-code-review`): ", "   - `secure-code-review`: "),
    ("   - `api-reviewer` (`api-review`): ", "   - `api-review`: "),
    ("   - `privacy-reviewer` (`privacy-review`): ", "   - `privacy-review`: "),
    ("   - `db-reviewer` (`db-review`): ", "   - `db-review`: "),
    ("   - `performance-reviewer` (`performance-review`): ", "   - `performance-review`: "),
    ("When QA adds tests, the Reviewer reviews those test files before the delivery.",
     "When QA adds tests, the `dev-reviewer` reviews those test files before the delivery."),
    ("need at least the Reviewer and do not trigger the specialized reviewers (a typo fix",
     "need at least the Reviewer and no other review skill (a typo fix"),
    ("   - `ux-reviewer` (`ux-review`): a user interface", "   - `ux-review`, run by the `ux-reviewer` agent: a user interface"),
    ("when the fix is not trivial, the role that raised the finding confirms it.",
     "when the fix is not trivial, the role that raised the finding confirms it (for the `dev-reviewer`, with the same "
     "review skill)."),
    ("`analyst`, `architect`, `architecture-reviewer`, `ux`, `designer`, `debugger`, `dev`, `devops`,",
     "`analyst`, `architect`, `architect-reviewer`, `architecture-reviewer`, `ux`, `designer`, `debugger`, `dev`, "
     "`dev-reviewer`, `devops`,"),
)
ONE_OFF_WORDING["CLAUDE.md"] = (*ONE_OFF_WORDING["CLAUDE.md"], *ISSUE_141_INSTRUCTIONS, *ISSUE_143_INSTRUCTIONS,
                             *ISSUE_144_INSTRUCTIONS)
# Issue #143: these agents became lean or gained a Knowledge section, so their bodies are no longer compared with the
# files before decision record 0004: tests/test_role_knowledge_skills.py checks that every line of each agent before
# that slice is still in the agent or in the skill it follows, and `build_targets.py --check` (FreshnessTest) that
# dist/ is generated from core/. Their listed edits must still apply to the old files once each. The
# architecture-reviewer, added after 0004, never had an old body to compare; it is listed for the same reason.
AGENTS_RESTRUCTURED_BY_ISSUE_143 = {
    "analyst.md", "api-reviewer.md", "architect.md", "architecture-reviewer.md", "db-reviewer.md", "debugger.md",
    "designer.md", "dev.md", "devops.md", "metrics-analyst.md", "performance-reviewer.md", "po.md",
    "privacy-reviewer.md", "qa.md", "reviewer.md", "security-reviewer.md", "tech-writer.md", "ux-reviewer.md", "ux.md",
    # Issue #144: the generated reviewers have no old body either.
    *(f"{name}.md" for name in sorted(GENERATED_REVIEWERS)),
}
# Issue #141: the roles that write files leave their delivery to a `dev` delivery invocation.
for _agent in ("designer", "metrics-analyst", "po", "tech-writer", "ux"):
    ISSUE_141_AGENTS[f"agents/{_agent}.md"] = (
        ("- Delivery belongs to the main agent: no ", "- A `dev` delivery invocation delivers your files; you make no "),
    )
# Issue #141, QA cycle 3: the Dev alone writes the decision record.
ISSUE_141_AGENTS["agents/architect.md"] = (
    ("The main agent or the Dev writes the decision record", "The Dev writes the decision record"),
)
for _rel, _edits in ISSUE_141_AGENTS.items():
    ONE_OFF_WORDING[_rel] = (*ONE_OFF_WORDING.get(_rel, ()), *_edits)


def edited_frontmatter(rel: str, head: str) -> str:
    """The old frontmatter of <rel> with the FRONTMATTER_WORDING edits, each found exactly once."""
    for old, new in FRONTMATTER_WORDING.get(rel, ()):
        if head.count(old) != 1:
            raise AssertionError(f"frontmatter edit source not found once in {rel}: {old!r}")
        head = head.replace(old, new)
    return head


class GoldenTest(unittest.TestCase):
    """The generated Claude files (CLAUDE.md and the agents) are unchanged across decision record
    0004 except for the planned edits (rules and skills are linked from core/ and not compared here):
    slice A moved the files unchanged, and slice B only prepends the adapter, appends the agent
    footer and applies the wording edits listed above, so the files, the agent frontmatter (tool
    lists included), the adapter and footer positions and the exact bodies are compared."""

    def setUp(self) -> None:
        listing = subprocess.run(
            ["git", "-C", str(REPO_ROOT), "ls-tree", "--name-only", PRE_0004_COMMIT, "claude/agents/"],
            capture_output=True,
            text=True,
        )
        if listing.returncode != 0:
            # Shallow clones (the CI checkout) do not contain older commits.
            self.skipTest(f"commit {PRE_0004_COMMIT} is not available in this clone")
        self.old_agents = sorted(Path(rel).name for rel in listing.stdout.split())
        self.adapter = (REPO_ROOT / "targets/claude/adapter.md").read_text(encoding="utf-8")
        self.footer = (REPO_ROOT / "targets/claude/agent-footer.md").read_text(encoding="utf-8")

    def test_the_same_agents_are_generated(self) -> None:
        generated = sorted(p.name for p in (REPO_ROOT / "dist/claude/agents").iterdir())
        self.assertEqual(sorted({*self.old_agents, *AGENTS_ADDED_SINCE_0004}), generated)
        self.assertEqual(set(self.old_agents) & AGENTS_ADDED_SINCE_0004, set())

    def test_agent_frontmatter_including_tool_lists_is_unchanged(self) -> None:
        for name in self.old_agents:
            with self.subTest(agent=name):
                old = git_show(PRE_0004_COMMIT, f"claude/agents/{name}").decode("utf-8")
                new = (REPO_ROOT / f"dist/claude/agents/{name}").read_text(encoding="utf-8")
                self.assertEqual(frontmatter(new), edited_frontmatter(f"agents/{name}", frontmatter(old)))

    def test_the_adapter_comes_first_and_every_agent_ends_with_the_footer(self) -> None:
        self.assertTrue(self.adapter.strip() and self.footer.strip(), "the Claude adapter and footer are empty")
        claude_md = (REPO_ROOT / "dist/claude/CLAUDE.md").read_text(encoding="utf-8")
        self.assertTrue(claude_md.startswith(self.adapter.rstrip("\n") + "\n\n"))
        self.assertIn("# Global engineering instructions", claude_md)
        for name in self.old_agents:
            with self.subTest(agent=name):
                agent = (REPO_ROOT / f"dist/claude/agents/{name}").read_text(encoding="utf-8")
                self.assertTrue(agent.endswith("\n\n" + self.footer))
                self.assertEqual(agent.count(self.footer.strip()), 1)

    def generated_body(self, rel: str) -> str:
        """A dist/claude file without the adapter or the agent footer, as the old file ended."""
        text = (REPO_ROOT / "dist/claude" / rel).read_text(encoding="utf-8")
        if rel == "CLAUDE.md":
            prefix = self.adapter.rstrip("\n") + "\n\n"
            self.assertTrue(text.startswith(prefix), "the adapter does not come first")
            return text[len(prefix) :]
        suffix = "\n\n" + self.footer
        addendum = REPO_ROOT / "targets/claude" / rel
        if addendum.is_file():
            # Decision record 0011: a role addendum sits between the body and the footer.
            suffix = "\n\n" + addendum.read_text(encoding="utf-8").rstrip("\n") + suffix
        self.assertTrue(text.endswith(suffix), f"{rel} does not end with its addendum and the footer")
        return text[: -len(suffix)] + "\n"

    def test_bodies_differ_from_the_old_files_only_by_the_listed_wording_edits(self) -> None:
        names = ["CLAUDE.md", *(f"agents/{name}" for name in self.old_agents)]
        # Issue #143: every generated agent is excluded explicitly; only CLAUDE.md keeps the body comparison.
        self.assertEqual(AGENTS_RESTRUCTURED_BY_ISSUE_143, {p.name for p in (REPO_ROOT / "dist/claude/agents").iterdir()})
        unused = {pattern for pattern, _ in NEUTRAL_WORDING}
        for rel in names:
            with self.subTest(file=rel):
                head, body = split_frontmatter(git_show(PRE_0004_COMMIT, f"claude/{rel}").decode("utf-8"))
                for old, new in ONE_OFF_WORDING.get(rel, ()):
                    self.assertEqual(body.count(old), 1, f"one-off edit source not found once: {old!r}")
                    body = body.replace(old, new)
                for pattern, replacement in NEUTRAL_WORDING:
                    body, count = re.subn(pattern, replacement, body)
                    if count:
                        unused.discard(pattern)
                if Path(rel).name in AGENTS_RESTRUCTURED_BY_ISSUE_143:
                    continue
                self.assertEqual(self.generated_body(rel), edited_frontmatter(rel, head) + body)
        self.assertEqual(unused, set(), "wording edits that no file needs")
        self.assertEqual(set(ONE_OFF_WORDING) - set(names), set(), "one-off edits for files that are not generated")

    def test_the_adapter_and_footer_stay_small(self) -> None:
        # Decision record 0004: an adapter under 1 KB and a footer of two or three lines.
        self.assertLess(len(self.adapter.encode("utf-8")), 1024)
        self.assertLessEqual(len(self.footer.strip().split("\n")), 3)


class FreshnessTest(unittest.TestCase):
    def test_committed_output_is_fresh(self) -> None:
        self.assertEqual(build_targets.problems(REPO_ROOT), [])


class GeneratorTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="ifdev-ai-tools-build-"))
        self.addCleanup(shutil.rmtree, self.root)
        for name in ("core", "targets", "dist"):
            shutil.copytree(REPO_ROOT / name, self.root / name, symlinks=True)

    def run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, str(SCRIPT), "--root", str(self.root), *args],
            capture_output=True,
            text=True,
            timeout=60,
        )

    def tree(self) -> dict[str, bytes]:
        dist = self.root / "dist"
        return {p.relative_to(dist).as_posix(): p.read_bytes() for p in sorted(dist.rglob("*")) if p.is_file()}

    def write(self, rel: str, text: str) -> Path:
        path = self.root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path


class CliTests(GeneratorTestCase):
    def test_check_passes_on_fresh_output_and_build_is_idempotent(self) -> None:
        before = self.tree()

        check = self.run_cli("--check")
        build = self.run_cli()

        self.assertEqual(check.returncode, 0, check.stdout + check.stderr)
        self.assertIn("build_targets: OK", check.stdout)
        self.assertEqual(build.returncode, 0, build.stderr)
        self.assertNotIn("updated:", build.stdout)
        self.assertEqual(self.tree(), before)

    def test_rebuilding_from_scratch_is_deterministic(self) -> None:
        before = self.tree()
        shutil.rmtree(self.root / "dist")

        first = self.run_cli()
        self.assertEqual(first.returncode, 0, first.stderr)
        self.assertEqual(self.tree(), before)
        self.assertEqual(self.run_cli().stdout, "build_targets: OK\n")

    def test_check_reports_stale_missing_and_extra_files_without_writing(self) -> None:
        self.write("core/instructions.md", "# Changed instructions\n")
        (self.root / "dist/claude/agents/qa.md").unlink()
        self.write("dist/claude/agents/extra.md", "hand-written\n")
        self.write("dist/other/notes.md", "stray\n")
        before = self.tree()

        result = self.run_cli("--check")

        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR dist/claude/CLAUDE.md: generated file is stale", result.stdout)
        self.assertIn("ERROR dist/claude/agents/qa.md: generated file is missing", result.stdout)
        self.assertIn("ERROR dist/claude/agents/extra.md: file is not produced by the generator", result.stdout)
        self.assertIn("ERROR dist/other/notes.md: file is not produced by the generator", result.stdout)
        self.assertEqual(self.tree(), before)

    def test_build_repairs_stale_missing_and_extra_files(self) -> None:
        expected = self.tree()
        self.write("dist/claude/CLAUDE.md", "edited by hand\n")
        (self.root / "dist/claude/agents/qa.md").unlink()
        self.write("dist/other/notes.md", "stray\n")

        result = self.run_cli()

        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(self.tree(), expected)
        self.assertFalse((self.root / "dist/other").exists())
        self.assertEqual(self.run_cli("--check").returncode, 0)

    def test_symlink_in_dist_is_reported_and_replaced(self) -> None:
        target = self.root / "dist/claude/agents/dev.md"
        content = target.read_bytes()
        target.unlink()
        target.symlink_to(self.root / "core/agents/dev.md")

        self.assertIn("ERROR dist/claude/agents/dev.md: generated file is stale", self.run_cli("--check").stdout)
        self.assertEqual(self.run_cli().returncode, 0)
        self.assertFalse(target.is_symlink())
        self.assertEqual(target.read_bytes(), content)

    def test_invalid_source_fails_with_exit_code_2_and_writes_nothing(self) -> None:
        self.write("core/agents/broken.md", "---\nname: broken\ndescription: Synthetic.\n---\n")
        before = self.tree()

        for args in ((), ("--check",)):
            with self.subTest(args=args):
                result = self.run_cli(*args)

                self.assertEqual(result.returncode, 2)
                self.assertIn("core/agents/broken.md: missing 'read_only' key", result.stderr)
                self.assertEqual(self.tree(), before)


class ClaudeAgentTests(unittest.TestCase):
    def agent(self, frontmatter: str, body: str = "\n# Role\n") -> str:
        return f"---\n{frontmatter}\n---\n{body}"

    def test_read_only_maps_to_todays_claude_tool_lists_in_place(self) -> None:
        source = "name: x\ndescription: Synthetic.\nread_only: {}\nmodel: inherit"
        self.assertEqual(
            build_targets.claude_agent("x.md", self.agent(source.format("true")), ""),
            self.agent(
                "name: x\ndescription: Synthetic.\ntools: Read, Glob, Grep, Bash\n"
                "disallowedTools: Write, Edit\nmodel: inherit"
            ),
        )
        self.assertEqual(
            build_targets.claude_agent("x.md", self.agent(source.format("false")), ""),
            self.agent("name: x\ndescription: Synthetic.\ntools: Read, Glob, Grep, Bash, Write, Edit\nmodel: inherit"),
        )

    def test_footer_is_appended_after_one_blank_line(self) -> None:
        result = build_targets.claude_agent("x.md", self.agent("name: x\nread_only: false", "\nBody.\n\n"), "Footer.\n")
        self.assertTrue(result.endswith("\nBody.\n\nFooter.\n"), result)

    def test_invalid_frontmatter_is_rejected(self) -> None:
        cases = {
            "# no frontmatter\n": "missing frontmatter",
            "---\nname: x\nread_only: true\n": "unterminated frontmatter",
            self.agent("name: x"): "missing 'read_only' key",
            self.agent("name: x\nread_only: yes"): "'read_only' must be true or false",
            self.agent("name: x\nread_only: true\nread_only: true"): "duplicate 'read_only' key",
        }
        for text, message in cases.items():
            with self.subTest(message):
                with self.assertRaisesRegex(build_targets.BuildError, message):
                    build_targets.claude_agent("x.md", text, "")


class JoinSectionsTests(unittest.TestCase):
    def test_empty_sections_add_nothing(self) -> None:
        self.assertEqual(build_targets.join_sections("", "Text.\n"), "Text.\n")
        self.assertEqual(build_targets.join_sections("Text.\n", " \n"), "Text.\n")
        self.assertEqual(build_targets.join_sections("", ""), "")

    def test_sections_are_separated_by_one_blank_line(self) -> None:
        self.assertEqual(build_targets.join_sections("Adapter.\n\n", "# Body\n"), "Adapter.\n\n# Body\n")


class AdapterTests(GeneratorTestCase):
    def test_adapter_and_footer_are_included_in_the_claude_output(self) -> None:
        self.write("targets/claude/adapter.md", "Adapter note.\n")
        self.write("targets/claude/agent-footer.md", "Footer note.\n")

        self.assertEqual(self.run_cli().returncode, 0)

        instructions = (self.root / "core/instructions.md").read_text(encoding="utf-8")
        self.assertEqual(
            (self.root / "dist/claude/CLAUDE.md").read_text(encoding="utf-8"), "Adapter note.\n\n" + instructions
        )
        self.assertTrue((self.root / "dist/claude/agents/dev.md").read_text(encoding="utf-8").endswith("\n\nFooter note.\n"))

    def test_missing_adapter_fails(self) -> None:
        (self.root / "targets/claude/adapter.md").unlink()
        result = self.run_cli("--check")
        self.assertEqual(result.returncode, 2)
        self.assertIn("targets/claude/adapter.md: source is missing", result.stderr)


try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11
    tomllib = None


def parse_toml(test: unittest.TestCase, text: str) -> dict:
    if tomllib is None:
        test.skipTest("tomllib needs Python 3.11+")
    return tomllib.loads(text)


class TomlStringTests(unittest.TestCase):
    SAMPLES = (
        "",
        "plain text",
        'say "hi"',
        'three """ quotes and a trailing quote"',
        "back\\slash \\n not a newline \\u0041",
        "tab\there",
        "line one\nline two\n",
        "\n\nleading newlines kept",
        "crlf\r\nand lone cr\r",
        "controls \x00 \x07 \x08 \x0b \x0c \x1b \x1f \x7f",
        "unicode — é ✨ 𝄞",
        "ends with backslash \\",
    )

    def test_round_trip_through_a_toml_parser(self) -> None:
        for value in self.SAMPLES:
            for multiline in (False, True):
                with self.subTest(value=value, multiline=multiline):
                    text = f"key = {build_targets.toml_string(value, multiline=multiline)}\n"
                    self.assertEqual(parse_toml(self, text), {"key": value})

    def test_single_line_strings_never_span_lines(self) -> None:
        for value in self.SAMPLES:
            self.assertNotIn("\n", build_targets.toml_string(value))
            self.assertNotIn("\r", build_targets.toml_string(value))

    def test_escapes(self) -> None:
        self.assertEqual(build_targets.toml_string('a"b\\c'), '"a\\"b\\\\c"')
        self.assertEqual(build_targets.toml_string("a\nb"), '"a\\nb"')
        self.assertEqual(build_targets.toml_string("\x01\x7f"), '"\\u0001\\u007F"')
        self.assertEqual(build_targets.toml_string("a\nb", multiline=True), '"""\na\nb"""')


class CodexAgentTests(unittest.TestCase):
    def agent(self, read_only: str = "false", body: str = "\n# Role\n\nBody with \"quotes\" and a \\ backslash.\n") -> str:
        return f"---\nname: x\ndescription: Synthetic role — for tests.\nread_only: {read_only}\n---\n{body}"

    def test_writer_agent_keys_body_and_footer(self) -> None:
        text = build_targets.codex_agent("core/agents/x.md", self.agent(), "Footer.\n")

        self.assertTrue(text.startswith("# Generated by scripts/build_targets.py from core/agents/x.md; do not edit.\n"))
        self.assertEqual(
            parse_toml(self, text),
            {
                "name": "x",
                "description": "Synthetic role — for tests.",
                "developer_instructions": '# Role\n\nBody with "quotes" and a \\ backslash.\n\nFooter.\n',
            },
        )
        self.assertNotIn(build_targets.CODEX_READ_ONLY_NOTICE, text)

    def test_read_only_agent_carries_the_notice_before_the_footer(self) -> None:
        text = build_targets.codex_agent("core/agents/x.md", self.agent("true"), "Footer.\n")

        instructions = parse_toml(self, text)["developer_instructions"]
        self.assertTrue(instructions.endswith(f"\n\n{build_targets.CODEX_READ_ONLY_NOTICE}\n\nFooter.\n"), instructions)

    def test_quoted_and_block_scalars_are_read(self) -> None:
        cases = {
            "description: 'It''s quoted'": "It's quoted",
            'description: "double quoted"': "double quoted",
            "description: >\n  Folded synthetic text\n  across lines.": "Folded synthetic text across lines.",
            "description: |-\n  Literal\n  lines.": "Literal\nlines.",
        }
        for line, expected in cases.items():
            with self.subTest(line=line):
                text = f"---\nname: x\n{line}\nread_only: false\nmodel: inherit\n---\n\n# Role\n"
                agent = parse_toml(self, build_targets.codex_agent("x.md", text, ""))
                self.assertEqual(agent["description"], expected)
                self.assertEqual(agent["developer_instructions"], "# Role\n")

    def test_invalid_frontmatter_is_rejected(self) -> None:
        cases = {
            "# no frontmatter\n": "missing frontmatter",
            "---\nname: x\n": "unterminated frontmatter",
            "---\nname: x\nread_only: true\n---\n": "missing 'description' key",
            "---\nname: x\ndescription: d\n---\n": "missing 'read_only' key",
            "---\nname: x\ndescription: d\nread_only: maybe\n---\n": "'read_only' must be true or false",
            "---\nname: x\nname: y\ndescription: d\nread_only: true\n---\n": "duplicate 'name' key",
            "---\nname: x\ndescription: [a, b]\nread_only: true\n---\n": "unsupported frontmatter line",
            "---\nname: x\ndescription: &anchor d\nread_only: true\n---\n": "unsupported frontmatter line",
            "---\nname: x\n  indented: d\nread_only: true\n---\n": "unsupported frontmatter line",
            "---\nname: x\ndescription: \"esc\\\\aped\"\nread_only: true\n---\n": "unsupported quoted frontmatter value",
            "---\nname: x\ndescription: 'unclosed\nread_only: true\n---\n": "unsupported quoted frontmatter value",
        }
        for text, message in cases.items():
            with self.subTest(message):
                with self.assertRaisesRegex(build_targets.BuildError, message):
                    build_targets.codex_agent("x.md", text, "")


class CodexOutputTests(GeneratorTestCase):
    def test_global_file_is_adapter_instructions_and_sorted_rules(self) -> None:
        self.write("targets/codex/adapter.md", "Adapter note.\n")
        self.write("core/rules/a-first.md", "# A rule\n")

        self.assertEqual(self.run_cli().returncode, 0)

        rules = [
            (self.root / "core/rules" / name).read_text(encoding="utf-8")
            for name in sorted(p.name for p in (self.root / "core/rules").glob("*.md"))
        ]
        self.assertEqual(rules[0], "# A rule\n")
        instructions = (self.root / "core/instructions.md").read_text(encoding="utf-8")
        self.assertEqual(
            (self.root / "dist/codex/AGENTS.md").read_text(encoding="utf-8"),
            "\n\n".join(["Adapter note.", instructions.rstrip("\n"), *(rule.rstrip("\n") for rule in rules)]) + "\n",
        )

    def test_one_agent_file_per_core_agent(self) -> None:
        self.write("core/agents/extra.md", "---\nname: extra\ndescription: Synthetic.\nread_only: false\n---\n\n# Extra\n")

        self.assertEqual(self.run_cli().returncode, 0)

        core = sorted(p.stem for p in (self.root / "core/agents").glob("*.md"))
        codex = sorted(p.stem for p in (self.root / "dist/codex/agents").glob("*.toml"))
        # Issue #144: plus the reviewers generated from the paired sources.
        self.assertEqual(codex, sorted([*core, *GENERATED_REVIEWERS]))
        (self.root / "core/agents/extra.md").unlink()
        self.assertEqual(self.run_cli().returncode, 0)
        self.assertFalse((self.root / "dist/codex/agents/extra.toml").exists())

    def test_check_reports_a_stale_codex_file(self) -> None:
        self.write("targets/codex/agent-footer.md", "Changed footer.\n")

        result = self.run_cli("--check")

        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR dist/codex/agents/dev.toml: generated file is stale", result.stdout)
        self.assertNotIn("dist/codex/AGENTS.md", result.stdout)

    def test_missing_codex_adapter_fails(self) -> None:
        (self.root / "targets/codex/adapter.md").unlink()
        result = self.run_cli("--check")
        self.assertEqual(result.returncode, 2)
        self.assertIn("targets/codex/adapter.md: source is missing", result.stderr)


class CommittedCodexOutputTests(unittest.TestCase):
    """The committed Codex files parse back to their neutral sources."""

    def test_agents_parse_to_the_core_name_description_and_body(self) -> None:
        footer = (REPO_ROOT / "targets/codex/agent-footer.md").read_text(encoding="utf-8")
        for source in sorted((REPO_ROOT / "core/agents").glob("*.md")):
            with self.subTest(agent=source.name):
                head, body = split_frontmatter(source.read_text(encoding="utf-8"))
                fields = dict(line.split(": ", 1) for line in head.split("\n")[1:-1])
                agent = parse_toml(self, (REPO_ROOT / f"dist/codex/agents/{source.stem}.toml").read_text(encoding="utf-8"))
                self.assertEqual(agent["name"], fields["name"])
                self.assertEqual(agent["description"], fields["description"])
                instructions = agent["developer_instructions"]
                self.assertTrue(instructions.startswith(body.lstrip("\n").rstrip("\n")))
                self.assertTrue(instructions.endswith("\n\n" + footer))
                self.assertEqual(build_targets.CODEX_READ_ONLY_NOTICE in instructions, fields["read_only"] == "true")

    def test_the_codex_adapter_and_footer_stay_small(self) -> None:
        self.assertLess(len((REPO_ROOT / "targets/codex/adapter.md").read_bytes()), 1024)
        self.assertLessEqual(len((REPO_ROOT / "targets/codex/agent-footer.md").read_text(encoding="utf-8").splitlines()), 3)


class RoleAddendumTests(GeneratorTestCase):
    """Decision record 0011: `targets/<tool>/agents/<role>.md` reaches only that role, before the footer, and
    CLAUDE_EXTRA_TOOLS adds tools to one writer role in the Claude target only."""

    def without_addenda(self) -> None:
        for target in ("claude", "codex"):
            shutil.rmtree(self.root / "targets" / target / "agents", ignore_errors=True)

    def test_an_addendum_reaches_only_its_role_in_both_targets_before_the_footer(self) -> None:
        self.without_addenda()
        self.write("targets/claude/agents/qa.md", "Claude addendum for qa.\n")
        self.write("targets/codex/agents/qa.md", "Codex addendum for qa.\n")

        self.assertEqual(self.run_cli().returncode, 0)

        claude_footer = (self.root / "targets/claude/agent-footer.md").read_text(encoding="utf-8")
        claude_qa = (self.root / "dist/claude/agents/qa.md").read_text(encoding="utf-8")
        self.assertTrue(claude_qa.endswith("\n\nClaude addendum for qa.\n\n" + claude_footer))
        codex_footer = (self.root / "targets/codex/agent-footer.md").read_text(encoding="utf-8")
        codex_qa = parse_toml(self, (self.root / "dist/codex/agents/qa.toml").read_text(encoding="utf-8"))
        self.assertTrue(codex_qa["developer_instructions"].endswith("\n\nCodex addendum for qa.\n\n" + codex_footer))
        for path in sorted((self.root / "dist").rglob("*")):
            if path.is_file() and path.stem != "qa":
                with self.subTest(file=path.name):
                    self.assertNotIn("addendum for qa", path.read_text(encoding="utf-8"))

    def test_without_addenda_the_agents_are_generated_as_before(self) -> None:
        self.without_addenda()
        self.assertEqual(self.run_cli().returncode, 0)
        dev = (self.root / "dist/claude/agents/dev.md").read_text(encoding="utf-8")
        footer = (self.root / "targets/claude/agent-footer.md").read_text(encoding="utf-8")
        source = (self.root / "core/agents/dev.md").read_text(encoding="utf-8")

        # Issue #144: the `dev` source is paired, and the role's own output drops its review keys.
        role = build_targets.without_review_keys("core/agents/dev.md", source)
        self.assertEqual(dev, build_targets.join_sections(build_targets.claude_agent("core/agents/dev.md", role, ""), footer))
        agents = [p for target in ("claude", "codex") for p in (self.root / "dist" / target / "agents").iterdir()]
        self.assertNotIn("gh pr checks", "".join(p.read_text(encoding="utf-8") for p in agents))

    def test_an_empty_addendum_adds_nothing(self) -> None:
        before = self.tree()
        self.without_addenda()
        self.write("targets/claude/agents/dev.md", "")
        self.write("targets/codex/agents/dev.md", "\n")
        self.assertEqual(self.run_cli().returncode, 0)
        after = self.tree()
        self.without_addenda()
        self.assertEqual(self.run_cli().returncode, 0)

        self.assertEqual(after, self.tree())
        self.assertNotEqual(before, after)

    def test_check_reports_a_stale_addendum_and_rebuilding_is_deterministic(self) -> None:
        self.write("targets/codex/agents/dev.md", "Changed addendum.\n")

        result = self.run_cli("--check")

        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR dist/codex/agents/dev.toml: generated file is stale", result.stdout)
        self.assertNotIn("dist/claude/agents/dev.md", result.stdout)
        self.assertEqual(self.run_cli().returncode, 0)
        first = self.tree()
        shutil.rmtree(self.root / "dist")
        self.assertEqual(self.run_cli().returncode, 0)
        self.assertEqual(self.tree(), first)

    def test_an_addendum_for_a_role_without_a_source_fails_and_writes_nothing(self) -> None:
        before = self.tree()
        self.write("targets/claude/agents/unknown-role.md", "Orphan.\n")

        result = self.run_cli()

        self.assertEqual(result.returncode, 2)
        self.assertIn("targets/claude/agents/unknown-role.md: addendum for a role without a source", result.stderr)
        self.assertEqual(self.tree(), before)

    def test_an_addendum_for_a_role_whose_source_is_read_only_fails_and_writes_nothing(self) -> None:
        # Review finding E: the source's `read_only: true` refuses an addendum in either target.
        source = self.root / "core/agents/tech-writer.md"
        source.write_text(source.read_text(encoding="utf-8").replace("read_only: false", "read_only: true", 1), encoding="utf-8")
        for target in ("claude", "codex"):
            with self.subTest(target=target):
                self.write(f"targets/{target}/agents/tech-writer.md", "Synthetic addendum.\n")
                before = self.tree()

                result = self.run_cli()

                self.assertEqual(result.returncode, 2)
                self.assertIn(f"targets/{target}/agents/tech-writer.md: addendum for the read-only role of "
                              "core/agents/tech-writer.md", result.stderr)
                self.assertEqual(self.tree(), before)
                (self.root / f"targets/{target}/agents/tech-writer.md").unlink()

    def test_the_monitor_tool_goes_only_to_the_claude_dev(self) -> None:
        self.assertEqual(build_targets.CLAUDE_EXTRA_TOOLS, {"dev": ("Monitor",)})
        for path in sorted((REPO_ROOT / "dist/claude/agents").glob("*.md")):
            with self.subTest(agent=path.name):
                tools = next(line for line in path.read_text(encoding="utf-8").split("\n") if line.startswith("tools:"))
                self.assertEqual("Monitor" in tools, path.stem == "dev")
        self.assertEqual(
            "tools: Read, Glob, Grep, Bash, Write, Edit, Monitor",
            next(line for line in (REPO_ROOT / "dist/claude/agents/dev.md").read_text(encoding="utf-8").split("\n")
                 if line.startswith("tools:")),
        )
        for path in sorted((REPO_ROOT / "dist/codex/agents").glob("*.toml")):
            with self.subTest(agent=path.name):
                self.assertNotIn("Monitor tool", path.read_text(encoding="utf-8"))

    def test_extra_tools_for_a_read_only_role_are_refused(self) -> None:
        source = (REPO_ROOT / "core/agents/reviewer.md").read_text(encoding="utf-8")
        with mock.patch.dict(build_targets.CLAUDE_EXTRA_TOOLS, {"reviewer": ("Monitor",)}):
            with self.assertRaisesRegex(build_targets.BuildError, "a read-only role cannot get extra tools"):
                build_targets.claude_agent("core/agents/reviewer.md", source, "")


# A paired source and a review part for the fixtures of decision record 0011 (no source sets a pair yet).
PAIRED_QA = """---
name: qa
description: Synthetic QA role.
read_only: false
review_description: >
  Synthetic read-only review of the QA work:
  "quoted" words, kept.
review_skill: safe-refactor
---

# QA

Synthetic identity paragraph of the QA role.

## Knowledge

- Synthetic knowledge item.

```text
## Not a heading inside a fence
```

## How to work

1. Synthetic role procedure.

## Limits

- Synthetic role limit.

## Output

Synthetic role output.
"""
REVIEW_PART = """## How to work

Check the work against your Knowledge, using the `{review_skill}` skill.

## Limits

Read only: change no file.

## Output

Numbered findings and the verdict the review skill defines.
"""
QA_KNOWLEDGE = PAIRED_QA[PAIRED_QA.index("Synthetic identity") : PAIRED_QA.index("\n\n## How to work")]
QA_HOW = "## How to work\n\n1. Synthetic role procedure.\n\n"
QA_LIMITS = "## Limits\n\n- Synthetic role limit.\n\n"


class ReviewPairTests(GeneratorTestCase):
    """Decision record 0011, decision 4: `<role>-reviewer` composed from a paired source and core/reviewers/review.md."""

    def pair_qa(self, source: str = PAIRED_QA, review: str | None = REVIEW_PART) -> None:
        self.write("core/agents/qa.md", source)
        if review is not None:
            self.write("core/reviewers/review.md", review)

    def assert_build_fails(self, message: str) -> None:
        before = self.tree()
        result = self.run_cli()
        self.assertEqual(result.returncode, 2, result.stdout + result.stderr)
        self.assertIn(message, result.stderr)
        self.assertEqual(self.tree(), before)

    def test_the_repository_pairs_the_dev_and_the_architect(self) -> None:
        # Issue #144 (AC22): only those two sources are paired, with the review part, and both reviewers are generated.
        paired = {path.name for path in sorted((REPO_ROOT / "core/agents").glob("*.md"))
                  if "\nreview_" in frontmatter(path.read_text(encoding="utf-8"))}

        self.assertEqual(paired, {"dev.md", "architect.md"})
        self.assertTrue((REPO_ROOT / build_targets.REVIEW_PART).is_file())
        self.assertEqual(build_targets.problems(REPO_ROOT), [])

        for name in sorted(GENERATED_REVIEWERS):
            with self.subTest(reviewer=name):
                self.assertTrue((REPO_ROOT / f"dist/claude/agents/{name}.md").is_file())
                self.assertTrue((REPO_ROOT / f"dist/codex/agents/{name}.toml").is_file())
                self.assertFalse((REPO_ROOT / f"core/agents/{name}.md").exists())

    def test_the_claude_reviewer_is_composed_read_only_from_both_sources(self) -> None:
        self.pair_qa()

        self.assertEqual(self.run_cli().returncode, 0)

        footer = (self.root / "targets/claude/agent-footer.md").read_text(encoding="utf-8")
        reviewer = (self.root / "dist/claude/agents/qa-reviewer.md").read_text(encoding="utf-8")
        expected = (
            "---\nname: qa-reviewer\n"
            'description: >\n  Synthetic read-only review of the QA work:\n  "quoted" words, kept.\n'
            "tools: Read, Glob, Grep, Bash\ndisallowedTools: Write, Edit\n---\n\n"
            "# QA reviewer\n\n" + QA_KNOWLEDGE + "\n\n"
            + REVIEW_PART.replace("{review_skill}", "safe-refactor") + "\n" + footer
        )
        self.assertEqual(reviewer, expected)
        self.assertNotIn("review_", reviewer)
        self.assertNotIn("Synthetic role procedure", reviewer)

    def test_the_codex_reviewer_has_the_three_keys_the_notice_and_a_header_naming_both_sources(self) -> None:
        self.pair_qa()

        self.assertEqual(self.run_cli().returncode, 0)

        text = (self.root / "dist/codex/agents/qa-reviewer.toml").read_text(encoding="utf-8")
        self.assertTrue(text.startswith(
            "# Generated by scripts/build_targets.py from core/agents/qa.md and core/reviewers/review.md; do not edit.\n"))
        fields = parse_toml(self, text)
        self.assertEqual(set(fields), {"name", "description", "developer_instructions"})
        self.assertEqual(fields["name"], "qa-reviewer")
        self.assertEqual(fields["description"], 'Synthetic read-only review of the QA work: "quoted" words, kept.')
        instructions = fields["developer_instructions"]
        self.assertTrue(instructions.startswith("# QA reviewer\n\n" + QA_KNOWLEDGE + "\n\n## How to work\n"))
        self.assertIn("using the `safe-refactor` skill", instructions)
        self.assertIn(build_targets.CODEX_READ_ONLY_NOTICE, instructions)

    def test_the_role_output_drops_the_review_keys_and_keeps_its_own_sections(self) -> None:
        self.pair_qa()

        self.assertEqual(self.run_cli().returncode, 0)

        role = (self.root / "dist/claude/agents/qa.md").read_text(encoding="utf-8")
        self.assertNotIn("review_", role)
        self.assertTrue(role.startswith(
            "---\nname: qa\ndescription: Synthetic QA role.\ntools: Read, Glob, Grep, Bash, Write, Edit\n---\n"))
        self.assertIn("Synthetic role procedure", role)
        codex = parse_toml(self, (self.root / "dist/codex/agents/qa.toml").read_text(encoding="utf-8"))
        self.assertEqual(codex["description"], "Synthetic QA role.")
        self.assertNotIn(build_targets.CODEX_READ_ONLY_NOTICE, codex["developer_instructions"])

    def test_role_addenda_never_reach_the_reviewer(self) -> None:
        self.pair_qa()
        self.write("targets/claude/agents/qa.md", "Claude addendum for qa.\n")
        self.write("targets/codex/agents/qa.md", "Codex addendum for qa.\n")

        self.assertEqual(self.run_cli().returncode, 0)

        self.assertIn("Claude addendum for qa.", (self.root / "dist/claude/agents/qa.md").read_text(encoding="utf-8"))
        self.assertIn("Codex addendum for qa.", (self.root / "dist/codex/agents/qa.toml").read_text(encoding="utf-8"))
        for rel in ("dist/claude/agents/qa-reviewer.md", "dist/codex/agents/qa-reviewer.toml"):
            with self.subTest(file=rel):
                self.assertNotIn("addendum for qa", (self.root / rel).read_text(encoding="utf-8"))

    def test_an_addendum_for_a_paired_reviewer_fails(self) -> None:
        self.pair_qa()
        self.write("targets/codex/agents/qa-reviewer.md", "Synthetic addendum.\n")

        self.assert_build_fails("targets/codex/agents/qa-reviewer.md: addendum for the paired reviewer of core/agents/qa.md")

    def test_a_reviewer_never_gets_extra_tools(self) -> None:
        self.pair_qa()
        with mock.patch.dict(build_targets.CLAUDE_EXTRA_TOOLS, {"qa-reviewer": ("Monitor",)}):
            with self.assertRaisesRegex(build_targets.BuildError, "a read-only role cannot get extra tools"):
                build_targets.expected_files(self.root)

    def test_generation_is_deterministic_and_check_flags_a_missing_or_stale_pair(self) -> None:
        self.pair_qa()
        result = self.run_cli("--check")
        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR dist/claude/agents/qa-reviewer.md: generated file is missing", result.stdout)
        self.assertIn("ERROR dist/codex/agents/qa-reviewer.toml: generated file is missing", result.stdout)
        self.assertEqual(self.run_cli().returncode, 0)
        first = self.tree()
        self.assertEqual(self.run_cli().stdout, "build_targets: OK\n")
        shutil.rmtree(self.root / "dist")
        self.assertEqual(self.run_cli().returncode, 0)
        self.assertEqual(self.tree(), first)

        self.write("core/reviewers/review.md", REVIEW_PART.replace("Read only", "Strictly read only"))
        result = self.run_cli("--check")

        self.assertEqual(result.returncode, 1)
        self.assertIn("ERROR dist/claude/agents/qa-reviewer.md: generated file is stale", result.stdout)
        self.assertIn("ERROR dist/codex/agents/qa-reviewer.toml: generated file is stale", result.stdout)
        self.assertNotIn("agents/qa.md: generated file is stale", result.stdout)

    def test_removing_the_pair_removes_the_reviewer(self) -> None:
        before = self.tree()
        self.pair_qa()
        self.assertEqual(self.run_cli().returncode, 0)
        shutil.copy2(REPO_ROOT / "core/agents/qa.md", self.root / "core/agents/qa.md")
        # The fixture replaced the real review part, which the `dev` and `architect` pairs also use (issue #144).
        shutil.copy2(REPO_ROOT / build_targets.REVIEW_PART, self.root / build_targets.REVIEW_PART)

        self.assertEqual(self.run_cli().returncode, 0)

        self.assertEqual(self.tree(), before)

    def test_a_layout_error_fails_and_writes_nothing(self) -> None:
        sections = "the sections Knowledge, How to work, Limits, Output, in this order"
        review_sections = "core/reviewers/review.md: the review part must have exactly the sections"
        cases = {
            "no knowledge": (PAIRED_QA.replace("## Knowledge\n", "Knowledge:\n"), REVIEW_PART,
                             "core/agents/qa.md: a paired source must have a '## Knowledge' section"),
            "a review heading missing from the role": (
                PAIRED_QA.replace("## Limits\n", "Limits:\n"), REVIEW_PART,
                "core/agents/qa.md: the review part's '## Limits' section is missing from the paired source"),
            "sections out of order": (PAIRED_QA.replace(QA_HOW + QA_LIMITS, QA_LIMITS + QA_HOW), REVIEW_PART,
                                      f"core/agents/qa.md: a paired source must have exactly {sections}"),
            "an extra section": (PAIRED_QA.replace("## Output\n", "## Extra\n\nMore.\n\n## Output\n"), REVIEW_PART,
                                 f"core/agents/qa.md: a paired source must have exactly {sections}"),
            "no identity paragraph": (PAIRED_QA.replace("Synthetic identity paragraph of the QA role.\n\n", ""), REVIEW_PART,
                                      "core/agents/qa.md: a paired source must have an identity paragraph after its H1"),
            "an identity of two paragraphs": (
                PAIRED_QA.replace("of the QA role.\n", "of the QA role.\n\nA second paragraph.\n"), REVIEW_PART,
                "core/agents/qa.md: the identity of a paired source must be a single paragraph"),
            "an identity of two paragraphs split by a whitespace line": (
                PAIRED_QA.replace("of the QA role.\n", "of the QA role.\n  \nA second paragraph.\n"), REVIEW_PART,
                "core/agents/qa.md: the identity of a paired source must be a single paragraph"),
            "the estimation pointer in the identity": (
                PAIRED_QA.replace("of the QA role.\n", "of the QA role. When the prompt starts with `issue <repo>#<n> "
                                  "phase=estimate`, follow the estimation mode of the `" + "process" + "-metrics` skill.\n"),
                REVIEW_PART, "core/agents/qa.md: the identity paragraph of a paired source must not hold a mode"),
            "a mode in the identity": (PAIRED_QA.replace("of the QA role.\n", "of the QA role.\nIn phase=execute, do more.\n"),
                                       REVIEW_PART, "core/agents/qa.md: the identity paragraph of a paired source must not hold a mode"),
            "the instrument in the identity": (
                PAIRED_QA.replace("of the QA role.\n", "of the QA role, recording " + "Process" + " Metrics.\n"), REVIEW_PART,
                "core/agents/qa.md: the identity paragraph of a paired source must not hold a mode"),
            "no H1": (PAIRED_QA.replace("# QA\n\n", ""), REVIEW_PART,
                      "core/agents/qa.md: a paired source must open its body with an H1"),
            "only one review key": (
                PAIRED_QA.replace("review_skill: safe-refactor\n", ""), REVIEW_PART,
                "core/agents/qa.md: a paired source sets both 'review_description' and 'review_skill' (missing 'review_skill')"),
            "a skill that does not exist": (
                PAIRED_QA.replace("review_skill: safe-refactor", "review_skill: no-such-review"), REVIEW_PART,
                "core/agents/qa.md: 'review_skill' names 'no-such-review', which has no core/skills/no-such-review/SKILL.md"),
            "a skill that is a path": (PAIRED_QA.replace("review_skill: safe-refactor", "review_skill: ../rules"), REVIEW_PART,
                                       "core/agents/qa.md: 'review_skill' must be a skill name"),
            # Issue #148, review F6: the block scalar resolves to the same name, but not on its own line.
            "a block-scalar skill": (PAIRED_QA.replace("review_skill: safe-refactor", "review_skill: >-\n  safe-refactor"),
                                     REVIEW_PART, "core/agents/qa.md: 'review_skill' must be a skill name on its own line, "
                                     "plain or quoted"),
            "a review part with a fourth section": (PAIRED_QA, REVIEW_PART + "\n## Knowledge\n\nNo.\n",
                                                    f"{review_sections} How to work, Limits, Output, in this order"),
            "a review part without Output": (PAIRED_QA, REVIEW_PART[: REVIEW_PART.index("## Output")], review_sections),
            "a review part with a title": (PAIRED_QA, "# Review\n\n" + REVIEW_PART, review_sections),
            "a review part with frontmatter": (PAIRED_QA, "---\nname: review\n---\n\n" + REVIEW_PART,
                                               "core/reviewers/review.md: the review part has no frontmatter"),
            "no placeholder": (PAIRED_QA, REVIEW_PART.replace("{review_skill}", "code-review"),
                               "core/reviewers/review.md: the review part must contain {review_skill} exactly once"),
            "two placeholders": (PAIRED_QA, REVIEW_PART + "Again {review_skill}.\n",
                                 "core/reviewers/review.md: the review part must contain {review_skill} exactly once"),
            "no review part": (PAIRED_QA, None, "core/reviewers/review.md: source is missing or is not a regular file"),
        }
        for label, (source, review, message) in cases.items():
            with self.subTest(label):
                shutil.rmtree(self.root / "core/reviewers", ignore_errors=True)
                self.pair_qa(source, review)

                self.assert_build_fails(message)

    def test_an_identity_paragraph_over_several_lines_is_kept_byte_for_byte(self) -> None:
        source = PAIRED_QA.replace("of the QA role.\n", "of the QA role.\nIts second line, same paragraph.\n")
        self.pair_qa(source)

        self.assertEqual(self.run_cli().returncode, 0)

        reviewer = (self.root / "dist/claude/agents/qa-reviewer.md").read_text(encoding="utf-8")
        self.assertIn("# QA reviewer\n\nSynthetic identity paragraph of the QA role.\nIts second line, same paragraph.\n\n## Knowledge\n",
                      reviewer)

    def test_a_paired_reviewer_with_its_own_source_fails(self) -> None:
        self.pair_qa()
        self.write("core/agents/qa-reviewer.md",
                   "---\nname: qa-reviewer\ndescription: Synthetic.\nread_only: true\n---\n\n# QA reviewer\n")

        self.assert_build_fails("core/agents/qa-reviewer.md: the paired reviewer of core/agents/qa.md has no source of its own")


if __name__ == "__main__":
    unittest.main()
