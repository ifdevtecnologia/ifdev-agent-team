# 0011. Role restructure: orchestrating main agent, delivering dev, lean agents, review pairs and skills

- **Status:** Accepted (2026-12-07)
- **Date:** 2026-12-07
- **Issue:** #142 (story #139; slices S1 to S9 below). Amends 0004 (generated agents), 0006 (records vocabulary),
  0008 and 0010 (role definitions and families of a role run by another AI).
- **Approval:** proposed by the architect and reviewed by the architecture-reviewer (cycle 1 redo, findings F1 to F10;
  cycle 2 approved with reservations, findings N1 to N4, all incorporated). Accepted by the main agent on 2026-12-07
  under the owner's overnight authorization. Q7 (blocks S8) and Q1 (blocks S9) remain open for the owner, and the
  defaults applied overnight are listed under "Defaults for the owner's confirmation".
- **Amended by:** 0012 (issue #167, accepted by the owner on 2026-12-10): decision 2, the roles that read the
  observability step of the `devops` skill, and the list of review skills (`observability-review`).

## Context

The main agent may still implement and fix "directly", delivery and CI are the main agent's and nobody follows the
pull request's checks, and nineteen long agents repeat review structure and carry domain checklists. The owner
decided (#139): the main agent only orchestrates; the `dev` delivers and follows CI, with an autofix when one is
available; agents stay lean and knowledge moves to skills; three reviewer pairs (`dev` + `dev-reviewer`, `architect` +
`architect-reviewer`, `ux` + `ux-reviewer`) are generated from the same source as their role, with the same knowledge;
there is no `qa-reviewer`, and the `dev-reviewer` reviews the `qa` tests and the second AI's proposed tests; the
specialized reviewers become review skills.

## Decision

1. **Agents.** Nine generated agents per target: `po`, `analyst`, `architect`, `architect-reviewer`, `ux`,
   `ux-reviewer`, `dev`, `dev-reviewer`, `qa`. Six sources in `core/agents/`; the three reviewers have none of their
   own. Retired: `reviewer`, `security-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer`,
   `api-reviewer` and `architecture-reviewer` (renamed `architect-reviewer`) with the switch of the `dev` and
   `architect` pairs; `metrics-analyst`, `designer`, `debugger`, `devops` and `tech-writer` once the owner confirms
   their skills (Q1). `ux-reviewer` keeps its destination and, in its own slice, starts reviewing the `ux` design;
   reviewing a diff's interface then becomes the `ux-review` skill of the `dev-reviewer`.
2. **Skills.** New, all hidden from model invocation (`disable-model-invocation: true` and Codex's
   `agents/openai.yaml` policy) and read by path by their role: `delivery` (the dev's delivery invocation);
   `code-review` (the `dev-reviewer`'s default); `security-review`, `privacy-review`, `db-review`, `api-review`,
   `performance-review`, `ux-review` (one fresh `dev-reviewer` run each); `architecture-review`
   (`architect-reviewer`); `design-review` (`ux-reviewer`); `product-metrics` (`po`, which writes analytics documents,
   and `analyst`); `visual-identity` (`ux`); `devops`, `tech-writing`, `debugging` (`dev`; `debugging` in an
   investigation-only invocation before the fix, read-only by instruction). Rejected: model-invocable review skills,
   which any context could load and follow in place, outside a fresh review.
   *Amendment (#143, S4):* `code-review` is named `change-review` and `security-review` is named
   `secure-code-review`. Claude Code lets a personal skill replace a built-in command of the same name, and it has
   built-in `/code-review` and `/security-review` commands, so the toolkit would have hidden them; the validator
   refuses those two names for a managed skill. Every other mention of the two skills in this record means the new
   names.
3. **Review triggers.** The global instructions keep one compact list, one line per review skill, with the same
   conditions as the former specialized reviewers; the main agent reads it at the Review step, starts one fresh
   `dev-reviewer` per applicable skill and reports which ran or why none did. Rejected: criteria in listed skill
   descriptions (they reach every context and move bytes rather than remove them) and a hidden reference read at the
   Review step (one more step that can be skipped; revisit if the always-loaded budget tightens).
4. **Review pairs.** A role has a pair when its source sets `review_description` and `review_skill`. A paired source
   has, in order: frontmatter, H1, an identity paragraph without a mode, `## Knowledge` (the skills, rules and quality
   criteria of the role), `## How to work` (the role's procedure, inputs and estimation pointer), `## Limits`,
   `## Output`. One shared, neutral review part, `core/reviewers/review.md`, has exactly `## How to work` (the
   reviewer's inputs, checking the work against its Knowledge with the `{review_skill}` skill, and its estimation
   pointer), `## Limits` (read-only) and `## Output` (numbered findings and the verdict the review skill defines). The
   generator writes `<role>-reviewer` with `name: <role>-reviewer`, `description` from `review_description`,
   `read_only: true` and the `review_*` keys removed; the role's H1 plus " reviewer"; the role's identity paragraph and
   `## Knowledge` byte for byte; the review part's three sections, with `{review_skill}` replaced by the
   `review_skill` value. Target addenda of a role never reach its reviewer, and the role's own output drops the
   `review_*` keys. What each reviewer inherits: the `dev-reviewer`, the stack skills, `safe-refactor`, `devops`,
   `tech-writing`, `debugging`, the `engineering-principles` and `testing` rules and the mobile-first rule; the
   `architect-reviewer`, the drivers and constraints with sources, what to map, the criteria to compare options
   (always with the smallest change), what a design must define, risks and signals and a verifiable slicing; the
   `ux-reviewer`, users and context, flow quality, the full inventory of screen states, interaction rules, WCAG 2.2 AA
   with its thresholds, copy rules, mobile-first and `visual-identity`. Claude: the read-only tool lists. Codex:
   exactly `name`, `description`, `developer_instructions` with the read-only notice, and a header naming both
   sources. Per-agent `sandbox_mode` is not adopted: decision 0003 records, as documented for codex-cli 0.160.0 and
   unverified on 0.167.2, that custom agents cannot change the sandbox. Rejected: replacing the role's procedure
   section wholesale (the reviewer loses the role's knowledge), one review part per role, conditional markers,
   hand-written reviewer sources and per-role knowledge skills.
5. **Validator.** It distinguishes source roles (required in `core/agents/`) from generated roles (managed in both
   targets) and requires: the five read-only agents read-only in both targets; the section order of a paired source;
   a valid review part; no own source for a paired reviewer; an existing `review_skill`; no `review_*` key in `dist/`;
   target addenda only for generated roles that are neither read-only nor reviewers; extra target tools only for
   writer roles; the Codex header and description of a pair checked against its two sources; and no direct citation
   of a skill with `references/` in a delegated role's composed definition. The records instrument is not mentioned
   at all in skills other than `process-metrics` or in target addenda, and only as the estimation pointer, once, in
   `core/reviewers/review.md`; in always-loaded text it stays only where the benchmark isolation removes it (the
   global instructions' records paragraph and skill list item, and the `git-workflow` bullets). A test runs the
   isolation's removal over an installation of the checkout.
6. **Per-role target additions.** `targets/<tool>/agents/<role>.md`, when present, is appended to that role only,
   before the agent footer, and the generator may add tools to one writer role for one target. The `dev` addenda hold
   the CI wait and the autofix declaration, and the Claude `dev` also gets the Monitor tool; `core/` names neither.
7. **Main agent.** It runs the second AI's plan, starts roles with their hand-off, takes blocking questions to the
   user, keeps the issue and board, publishes records, verifies each role's claims with read-only evidence (diff,
   logs, pull request and check state, check-only commands leaving `git status` unchanged) and reports what it
   verified apart from what was only reported. Every change to a task file is made by a role: the decision record and
   the mode line by the `dev`, the second AI's `apply` by the `qa`. An unverified claim goes back to its role. A
   supervisor's delegate still acts only as Dev.
8. **Delivery and CI.** Delivery authority stays in the `git-workflow` rule. After the reviewers and the `qa` (with
   the reviewer's review of the `qa` tests) leave no material findings, a fresh `dev` delivery invocation commits the
   listed paths, pushes and opens the pull request, then follows the checks with its target's wait: registration at
   most once a minute for up to five minutes (Claude: the Monitor tool with an until-loop, never `sleep`; Codex: one
   shell command looping 60 seconds apart), then completion with `gh pr checks --watch --interval 60`, repeated when
   a call ends by the tool's time limit. No status query comes less than 60 seconds after the previous one, except the
   first after a push. When the dev cannot wait for registration (no Monitor tool for a Claude subagent), it reports
   `checks not registered`; the main agent waits with its own tool and starts a fresh `dev` delivery invocation to
   continue, a known gap against "the dev follows CI", used only for that phase. No checks after five minutes is
   `no checks`. The dev fixes only trivial failures (formatting, lint, typos, regenerated generated files, changelog
   text, without behavior or test changes), classified before editing, as new commits, and changes nothing for any
   other failure. Defaults: 3 fix attempts per pull request and 60 minutes per round, overridable by the project's
   instructions. It never changes remote CI configuration, reruns or cancels jobs, merges or enables auto-merge. The
   item stays in Testing while checks run, goes to To Homologation when green and verified, and back to Doing for a
   non-trivial fix or a reached limit. No target declares an autofix the `dev` can use, so it reports
   "autofix: not available (<reason>)": a known gap against the story's wording, closed when a target declares one.
9. **Second AI.** A role run sends the role's definition, the rules it cites and the skills its neutralized text
   cites directly (each skill's `SKILL.md`, neutralized like the definition; skills cited inside a sent skill are not
   sent), at most 256 KiB per file and 1 MiB of toolkit text in total, otherwise `role_definition_unusable`; this
   lands before any agent is thinned. A reviewer's definition is composed by the engine from `core/agents`,
   `core/reviewers` and its review skill, with a copy of the generator's composition kept equal by a test; with
   `--skill`, `{review_skill}` is that skill, and without it the reviewer's `review_skill`. Phases, reached through
   the slices: Analysis (`po`, `analyst`), Architecture (`architect`, `architect-reviewer`), Design (`ux`,
   `ux-reviewer`), Implementation (`dev`), Review (`dev-reviewer`), Testing (`qa`). `run --kind role --role
   dev-reviewer [--skill <review skill>]` (default `code-review`, closed list of the diff review skills);
   `architect-reviewer` always uses `architecture-review`. The retired role names are usage errors from the switch;
   `--role ux-reviewer` stays a reviewer role until the `ux` pair slice moves it to Design, which no conductor
   delegates, and then becomes a usage error, with a test and a changelog note. The readiness of `plan` composes the
   `dev-reviewer` with every review skill. The architecture answer keeps `specialized_reviewers` and adds the review
   skill names to its closed list (`v: 1`).
10. **Records and benchmark.** `process-metrics v1`, additive: `dev-reviewer` (review verdicts, findings, estimator,
    origin `reviewer`) and `architect-reviewer` (verdict `none`). The delivery invocation is a `dev` invocation of
    the cycle QA approved: `green`, `no checks` and an unauthorized proposal are `complete`; a reached limit,
    `checks not registered`, a failure not from the change or a non-trivial fix are `partial`; a failed push or
    authentication is `blocked`. The Dev's estimate covers delivery and active CI work. The new use of `ux-reviewer`
    waits for the owner (Q7). The benchmark taxonomy adds the new names and keeps the former ones; its test checks
    that every generated agent is in the taxonomy. The isolation counts estimation pointers over the agent files
    present only, with the generated reviewers listed.
11. **Installation.** New agents and skills are managed items; retired ones move to `RETIRED_ITEMS` with their
    `dist/` sources, their legacy `claude/agents/` sources (leaving `MOVED_ITEMS`) and the Codex copies.
    `plan_retired` groups entries by destination: when one entry removes or settles a copy, the others are silent,
    and a foreign path is reported once; an identical (source, destination) entry is refused.
12. **Slices.** S1 orchestration and delivery; S2 this record; S3 the engine sends cited skills; S4 skills and
    knowledge sections; S5 retirement grouping and the pair generator, inactive; S6 additive vocabularies and
    benchmark; S7 the switch of the `dev` and `architect` pairs with the retirement of the reviewer family; S8 the
    `ux` pair (needs Q7); S9 the retirement of the knowledge agents (needs Q1). Each slice is mergeable with green
    checks and keeps installations working; only S8 and S9 wait for the owner.

## Open questions (owner)

- **Q7 (blocks S8).** Record the new `ux-reviewer` under the same value, told apart by verdict `none` (recommended;
  the readers `pm_records`, `pm_reader.planned_value`, `pm_cohort.is_reviewed` and origins, `pm_quality` M7 and G-P4,
  the tables and catalogs change, and the Evolution section gains the rule), under a new value (readers barely change,
  but records and transcripts no longer join by role) or in `v2`. With any option, transcript-based counts mix the
  former and the new `ux-reviewer` for good, since transcripts carry only the agent's name. Published records are
  append-only.
- **Q1 (blocks S9).** Confirm that `metrics-analyst`, `designer`, `debugger`, `devops` and `tech-writer` become the
  skills of decision 2.

## Defaults for the owner's confirmation

Applied overnight and reversible before the slice that implements each one: hidden review skills with a compact
trigger list in the instructions (decision 3); the knowledge section inherited by reviewers and reviewers that differ
from their role only in frontmatter, title, procedure, limits and output (story #139, AC22) (decision 4); the names
`product-metrics` and `debugging` and debugging held by the `dev` (decision 2); the retirement split between S7 and S9
(decision 12); the CI limits (3 attempts, 60 minutes, registration 5 × 60 seconds) and the Monitor tool for the Claude
`dev`, with the main agent's wait as fallback (decision 8); autofix reported as not available (decision 8); no Codex
`sandbox_mode` (decision 4); the 1 MiB limit of toolkit text sent to another AI (decision 9).

## Consequences

- Shorter always-loaded instructions and no new listed skill descriptions.
- Reviewers carry their role's knowledge; the knowledge sections of `architect` and `ux` are rewritten out of their
  procedures.
- Review runs per cycle stay as many as before; a `dev-reviewer` run by another AI sends more toolkit text.
- Read-only debugging is by instruction only; metrics lose the specialized-reviewer split for new data.
- User projects that name retired agents must follow the Upgrade table.
- Earlier decision records keep the former names; this record says what replaces them.

## Revisit when

- A target offers an autofix the `dev` can use, or Codex custom agents are verified to honor `sandbox_mode`.
- The Claude `dev` has no Monitor tool, or a wait times out or loops in practice.
- The always-loaded budget tightens (move the trigger list to a hidden reference).
- Role runs by another AI grow too large (send only the stack skills the change touches).
- Another conducting AI delegates phases (#136), or records need the review skill.
