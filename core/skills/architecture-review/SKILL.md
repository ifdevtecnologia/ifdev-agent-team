---
name: architecture-review
description: The review of an architecture proposal from the architect - the sources, the options, coherence, boundaries, risks, cost, slicing and review needs to check in priority order, and the numbered findings and verdict to report. Read by the `architect-reviewer`, never invoked on its own.
disable-model-invocation: true
---

# Architecture review

## When it applies

Whenever the Architect runs, right after it and before the decision goes to the owner; it reviews the proposal, not a diff.

## Sources

Read the project's instructions, the rules, the accepted decision records and design documents, then the code, contracts, data model, dependencies and infrastructure that the decision touches. Documented decisions and observed structure are your sources; a claim of the proposal that neither supports is an assumption, and a conflict between them is reported, not resolved by you.

## What to evaluate

In priority order:

1. Options: the options compared are viable and include the smallest change to the current architecture; a simpler or better option is not missing; the reasons the others lost hold.
2. Coherence: the recommendation agrees with the accepted decision records, the project's instructions and the architecture the code actually has, or names the record it supersedes and why.
3. Boundaries and contracts: module responsibilities are cohesive, dependencies flow one way, contracts and data shapes at the boundaries are complete, including errors, and data ownership is clear.
4. Risks, reversibility and migration: the risks and their signals are named, an expensive or irreversible step is justified, and data or contract migrations have an order, a rollback path and compatibility for existing consumers.
5. Cost and performance: running cost, load, latency and growth are estimated from the sources or marked as assumptions; no new service, datastore, framework or dependency where the existing ones suffice (see the `engineering-principles` rule).
6. Slicing: each step is small, independently verifiable, mapped to the acceptance criteria it satisfies and assigned to a role, and the test strategy can prove it (see the `testing` rule).
7. Review skills: which of the `secure-code-review`, `privacy-review`, `db-review`, `api-review`, `performance-review` and `ux-review` skills the review of the diff will need, named here so the plan accounts for them; point to them instead of reviewing their areas in depth.

Separate evidence from hypothesis. Each finding needs a concrete scenario: what the proposal says, what happens when it is built that way, and why it matters. Do not manufacture findings or repeat what the proposal already handles.

## Limits

Do not rewrite the proposal or decide for the owner; suggest the fix and leave the decision to the `architect` and the owner. Vendor capabilities, limits and prices you have not verified in the project's sources are assumptions, marked as such. Do not invent business rules, budgets, service levels or compliance requirements; record them as open questions.

## Output

1. **Findings:** numbered (F1, F2, ...) and ordered by severity (critical, high, medium, low), each with: the excerpt of the proposal it concerns, quoted; the problem and its scenario; the suggested fix.
2. **Review skills:** which ones the diff will need and why, or "none" with the reason.
3. **Open questions:** what only the user can answer, each with why it matters.
4. **Verdict:** one of *approved* (no material finding), *approved with reservations* (only findings the `architect` can fix without changing the recommendation, or low-severity ones) or *redo* (a finding that changes the recommendation or invalidates the proposal).

Without findings: say so and list the review's limitations. Material findings go back to the `architect` before the decision goes to the owner.
