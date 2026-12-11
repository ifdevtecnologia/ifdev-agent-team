# 0010. Review and Architecture phases run by another AI

- **Status:** Accepted (2026-12-07)
- **Date:** 2026-12-07
- **Issue:** #113. Amends 0006 (records of role runs by another AI), 0008 (role runs read role definitions at run
  time) and 0009 (a Review or Architecture phase line that names another AI runs).
- **Approval:** proposed by the architect and reviewed by the architecture-reviewer (approved with reservations,
  findings F1 to F10 answered in a revision); the owner approved the revised proposal on 2026-12-07, with parallel
  runs after the owner's check of the same day.
- **Amended by:** 0011 (issue #142, accepted on 2026-12-07 under the owner's overnight authorization): families of a
  role run by another AI: `dev-reviewer` and `architect-reviewer`, with the former names refused.

## Context

With Claude Code conducting, the owner wants Codex to do the work of the Review phase (the `reviewer` and the
specialized reviewers) and of the Architecture phase (the `architect` and the `architecture-reviewer`), so that those
roles are done by another provider's model, while the main AI's own role still runs before a gate opens. Until now a
phase line that names another AI was `not_supported_yet`, and the second validation (0008) only looks at the work
beside a role, never in its place.

## Decision

1. **A new phase state.** `plan` (still `v: 1`, new keys and values only) reports a phase as `another_ai` when the conducting
   AI delegates that phase (a new registry field, `delegates_phases`: Claude delegates Architecture and Review) and
   the line names another AI that can run a phase. The entry has `ai`, `model` exactly as written or null, `effort`,
   `applied_effort` and `effort_basis` as for a phase line (the effort `auto` maps the story points to `medium`,
   `high` or `xhigh`, which Codex accepts), `roles`, `readiness` (`ready` or `not_run` with a closed `reason`),
   `read_scope`, `sandbox` (`read_only`) and `parallel`. The readiness runs the gates of `run` with the phase line in
   place of the second validation's line: the Git identity, the project, the adapter, the definitions of the
   phase's roles (`role_definition_unusable`), the executable, `unsafe_git_config` and `unsafe_filters`. Other phases
   naming another AI, and any phase line with Codex conducting, keep their states. Rejected: reusing `applied` with an
   executor (the skill would pass a Codex model to Claude Code's Agent tool) and a `v: 2`. (Note, issue #136: with
   Codex conducting, a line that names Codex, Review and Architecture included, is now `applied`, as 0009's amendment
   of 2026-12-10 says; Codex still delegates no phase, so no state of this record changes.)
2. **A new second-validation reason.** A Review or Architecture second validation whose AI already runs that phase's
   roles does not run, with `phase_ai`, decided from the settings and the registry only. `same_ai` keeps its meaning
   (the conducting AI); the Testing second validation is unchanged. Rejected: reusing `same_ai`.
3. **`run --kind role`.** One generic kind with `--role`, in three families: the reviewer roles (`--base` required,
   optional `--previous`), the `architect` (optional `--proposal`, its earlier proposal on a revision) and the
   `architecture-reviewer` (`--proposal` required, optional `--previous`), each with `--brief` and an optional
   `--story-points`. A role outside the delegated phases is a usage error. At run time the phase line is read again:
   a role whose phase is no longer run by another AI is `not_run` with `phase_not_assigned`, before anything starts.
   The model and the effort come only from the settings. Every later gate and reason of a review applies. The answer
   of a reviewer role has findings with `kind`, `severity` (`critical` to `low`), `file`, `line`, `title`,
   `scenario`, `impact` and `suggestion`; the architect returns a proposal (at most 256 KiB once cleaned and before escaping,
   keeping its line breaks, with the ten sections of its Output in order, matched tolerantly, and render-active syntax
   escaped, never deleted, outside fenced code that opens at column 0, up to 1 MiB once escaped, with
   `proposal_altered` saying whether anything changed), usable unchanged as the `--proposal` of a role run (1 MiB);
   the architecture-reviewer answers like the review of an architecture proposal. The earlier findings of a role run
   carry the issue-wide identifiers `F<n>` and the records' resolution values (`applied`, `deferred`, `rejected` with
   a reason, `open`); the reason of a role run is free text, cleaned and bounded, and up to 60 earlier findings are
   accepted; a second validation keeps `S<n>`. Rejected: one kind per role (nine kinds) and `--kind review
   --role` (it mixes the gates of two kinds).
4. **Role definitions read at run time.** A role run sends the toolkit's own definition of the role and the rules it
   cites, read from `core/agents` and `core/rules` of the checkout that runs the engine, through a trusted reader
   (the same checks as the engine's sources, also on `core/` and its directories), only in a role run and in the
   `plan` of a phase run by another AI. The definitions and the rules are neutralized with the same patterns as the
   benchmark's removal of the records instrument (kept equal by a test): the front matter, the estimation pointer and
   the records bullet are removed, and a definition that still mentions the records, a phase line or a tool's path,
   that has no Output section, or that cannot be read or trusted is `role_definition_unusable`, never an exit 2.
   Decision 12 of 0008 (the engine reads no agent file at run time) stays true for the second validation. Rejected:
   the installed copies (tool footers, conductor-dependent), a generated neutral copy and embedded summaries.
5. **Parallel runs.** The runs of a cycle are sequential unless the adapter declares `PARALLEL_RUNS` after an
   owner's check; Codex declares it (two and three parallel runs on its dedicated home, 2026-12-07, codex-cli
   0.167.2). There is no engine lock.
6. **The flow and the records.** The `second-ai` skill's phase runs say how the main agent runs each role on the
   phase's AI, verifies every finding, repeats a role without findings (or with only refused ones) on the main AI on
   the same tree, without the line's model and effort, before the gate opens, and asks the owner before running a
   role on the main AI when a run did not run. The records rule is in the process-metrics skill: the main agent
   records each role run by another AI as that role's invocation from the validated result, the main AI's repeat as
   its own invocation, and no record names the AI. The `second-ai` skill, its references, the global instruction and
   the Claude Code adapter never name the instrument (benchmark isolation).
7. **Consent.** The same project line allows phase runs; the consent text always describes what a role run sends
   (the role's definition and the rules it cites, the hand-off with the test evidence, the architecture decision and,
   from the second cycle on, the earlier findings with the main agent's decision, and the change or the proposal).

## Consequences

- No new managed item, setting or installer step; `sa_roles.py` joins the engine modules, inside the managed
  `second-ai` directory, and the skill's `references/phase-runs.md` sits in its managed directory.
- The always-loaded text grows by one sentence in the global instructions and one in the Claude Code adapter.
- A Review cycle costs up to two runs per role on the success path (the phase's AI, then the main AI).
- That the phase's AI starts no subagents of its own is an instruction only: Codex's internal subagents cannot be
  switched off, and the consent text says it may use them.
- A development checkout with changes in `core/agents` or `core/rules` changes what a role run sends: the skill's
  ask-before-run rule covers them.

## Revisit when

- Another conducting AI can delegate phases, or another adapter can run them (#136 only let Codex apply its own phase
  lines).
- The records can name the AI that ran a role (#116).
- A new Codex version: repeat the parallel check.
- The owner asks for other phases run by another AI.
