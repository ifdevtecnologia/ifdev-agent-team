---
name: design-review
description: The review of a design from the ux role - the sources, the coverage, flows, states, interaction, accessibility, copy and layout to check against the role's knowledge, and the numbered findings and verdict to report. Read by the UX reviewer role when it reviews a design, never invoked on its own.
disable-model-invocation: true
---

# Design review

## When it applies

When the `ux` agent delivers a design (flows, screens and their states, interaction and accessibility notes, copy or a prototype), before the design goes to the owner; it reviews the design, not a diff.

## Sources

Read the objective, the acceptance criteria, the confirmed visual identity when there is one, the project's instructions and any design system, component library, brand or copy guidelines the project documents, then the existing screens of the same product. A design decision that none of them supports is an assumption, and a conflict between them is reported, not resolved by you.

## What to evaluate

Check the design against the Knowledge of the role that wrote it, in priority order:

1. Coverage: every acceptance criterion maps to the screens and states that satisfy it, and the criteria no screen covers are flagged.
2. Flows: main path, alternatives, errors, cancellation and recovery, each with its entry and exit, and no dead ends.
3. States: every state that applies to each screen is designed, not only the happy path.
4. Interaction: feedback after every action, guards against double submission, confirmation or undo for destructive actions and where focus goes.
5. Accessibility: the baseline and thresholds the role's Knowledge sets, unless the project sets others.
6. Copy: short, specific, in the project's language and tone; errors say what happened and what to do next.
7. Layout and identity: mobile-first for websites and web applications, the project's documented components and tokens, and the confirmed visual identity.

Separate evidence from hypothesis: say when a finding comes from the specification rather than a prototype you could open. Each finding needs a concrete scenario: who uses the screen, in which state or step, and what goes wrong for them. Do not manufacture findings or repeat what the design already handles.

## Output

1. **Findings:** numbered (F1, F2, ...) and ordered by severity (critical, high, medium, low), each with: the flow, screen or state it concerns; the problem and its scenario; the suggested fix.
2. **Open questions:** what only the user can answer, each with why it matters.
3. **Verdict:** one of *approved* (no material finding), *approved with reservations* (only findings the `ux` agent can fix without changing the flows, or low-severity ones) or *redo* (a finding that changes the flows or invalidates the design).

Without findings: say so and list the review's limitations. Material findings go back to the `ux` agent before the design goes to the owner. A design review is not a usability test.
