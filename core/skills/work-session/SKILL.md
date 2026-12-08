---
name: work-session
description: Runs a bounded objective in any repository with a short plan, verification and a resume report. Use when the user explicitly asks for a work session, a long/unattended run or milestone-based continuation.
disable-model-invocation: true
argument-hint: "<objective, completion criterion and optional limit>"
---

# Bounded work session

Input: the request that invoked this skill. Follow the project's instructions and preserve authorizations already granted.
Without an identifiable objective in the request or in a resume report, ask for the objective before editing.

## Where to record

Use the progress directory the project documents (for example `docs/progress/`).
If there is none, ask before creating one; without an answer, record only in the final conversation report.
Use a descriptive, timestamped ID (`YYYY-MM-DD-HHMM-<topic>`) so earlier sessions are never overwritten.

## Steps

Follow **Analyze → Plan → Implement → Test → Review → Document**. Apply the `engineering-principles`, `testing` and `git-workflow` rules; do not copy their content into the plan.

1. **Analyze:** check the checkout, branch, initial diff and any relevant previous report; identify the affected behavior and the project instructions. For a bug whose cause is unknown, run the `debugger` agent in a fresh context before planning the fix (and before the Architect when the fix may need a technical decision), and plan from its confirmed root cause. A previous report does not prove the current state.
2. **Plan:** when the team in the global instructions calls for the Analyst (new feature, business-rule change or ambiguous request), run the `analyst` agent in a fresh context first and take its blocking questions to the user before implementing; if the user is absent, record them, continue only with the slices whose acceptance criteria they do not block and finish PARTIAL, or BLOCKED when nothing can proceed. When it calls for the Architect (a change that needs a technical decision), run the `architect` agent in a fresh context after the Analyst, then the `architecture-reviewer` agent in a fresh context on its proposal, return material findings to the `architect` before the decision goes to the user, and handle the blocking questions of both the same way. When it calls for the UX designer (a request that creates or substantially changes screens or navigation), run the `ux` agent in a fresh context after the Analyst, with the output location for its design files, and handle its blocking questions as for the Analyst. When it calls for the visual designer (a request that creates or changes a logo, visual identity or brand assets), run the `designer` agent in a fresh context before the `ux` agent, with the output location for its design files, and handle its blocking questions as for the Analyst. Have the `dev` write `<id>-plan.md` from your hand-off, with objective, acceptance criteria (the Analyst's, when it ran), the confirmed architecture decision when the Architect ran, the confirmed design or visual identity when the UX designer or visual designer ran, scope, behavior to cover, planned tests and authorized limits (services, destinations). When the session implements delegated work that already has a supervisor's plan, sanity-check and reference that plan instead of writing a second one; report real plan defects. The plan itself does not authorize delivery steps.
3. **Implement:** the `dev` agent, in a fresh context with the plan as its hand-off, works in verifiable steps with the appropriate tests, on a dedicated task branch as defined by the git workflow; when the session runs delegated for a supervisor, you act as that Dev yourself. Do not expand to new milestones or refactor code outside the scope.
4. **Test:** the Dev uses `verify-changes` to map changed behavior to coverage and run the relevant checks, allocated by phase as in `testing.md`. Reread failures; if the same cause persists without a new hypothesis, record the blocker and continue only with independent work. Missing coverage without a justified exception, failing mandatory tests or uncertain validation prevent COMPLETE.
5. **Review:** explicitly review the final diff against the engineering checklist and the testing rule. Before delivery, run the Reviewer and QA roles of the team in the global instructions in fresh contexts: the `reviewer` agent and the `qa` agent, plus the specialized reviewers (`ux-reviewer`, `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer`) whose criteria the diff meets there, and any specialized reviewer the project provides for the touched areas. Apply only the exception defined there (documentation-only or trivial changes need at least the Reviewer) and say so in the report. A same-model review reduces but does not remove shared blind spots; human review of the pull request stays the approval boundary. The Dev fixes relevant findings and reruns the affected checks before finishing; verify each role's claims with read-only evidence.
6. **Document:** when reaching the objective, limit or a blocker, the `dev` writes `<id>-result.md` from your hand-off, with actual results, justified exceptions and risks. When the project keeps a continuity record (for example `docs/operations/current-state.md`), the `tech-writer` (or the `dev`) updates it with the Git revision, what was delivered and verified, new decisions, pending items, branch/pull request state and the next task; link to details instead of copying them.

## Delivery

A fresh `dev` delivery invocation, after review and QA, carries out these steps and then follows the pull request's checks, as the `delivery` skill describes. Your hand-off gives it the task paths, the preexisting paths to leave alone and the issue reference; it groups the task paths into logical commits and writes the messages itself. Verify its report.

1. Inspect `git status` and the `--stat`/`--name-status` of `git diff` and `git diff --staged`, including new files, before reading selected diffs. Separate the task paths from the preexisting paths the hand-off lists.
2. Group by logical change: one commit per feature, fix, refactor, test or docs change that makes sense on its own; keep refactors separate from features/fixes when separable. Order commits so each one is coherent alone.
3. Write each message following the commit convention in the `git-workflow` rule and check it with `verify-changes`.
4. Commit, push and open a pull request only as the `git-workflow` rule allows: proceed without redundant approval when the task or workflow authorizes delivery; otherwise present a proposal in [the commit proposal format](references/commit-proposal.md) and wait for explicit approval. Honor any explicit restriction such as "no commits".

## Resume report

- Status: COMPLETE, PARTIAL or BLOCKED, according to the acceptance criteria and the `testing` rule.
- Objective, changes and relevant files.
- Checks executed with results; pending checks with reasons.
- Commits proposed or created (messages, files, hashes), pushed branch and pull request, when applicable.
- Concrete next step, pending decisions and how to reproduce relevant failures.

Do not record tokens, real personal data or dumps.
Do not block implementation waiting for approval of a routine plan already covered by the request.
If an action needs new authorization and the user is absent, record it and do not execute it.
Invoking this skill does not schedule future runs or grant permissions beyond the request.
