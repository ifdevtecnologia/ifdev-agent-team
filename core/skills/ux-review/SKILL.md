---
name: ux-review
description: The review of a diff that changes a user interface - when it applies, the confirmed design and guidelines to check it against, the states, accessibility, internationalization, layout and copy to check in priority order and the findings to report. Read by the UX reviewer role, never invoked on its own.
disable-model-invocation: true
---

# UX review

## When it applies

When the diff changes a user interface: screens, components, layout, styles, user-facing text or navigation in any client; it also checks the implementation against the confirmed design when the UX designer ran.

## Sources

Read the project's instructions, the rules for the changed areas and any design system, component library or copy guidelines the project documents; they and the confirmed design, when there is one, define the expected patterns and states. Do not invent product rules or visual design the project has not documented.

## What to evaluate

Start from metadata (`git status`, then `--stat`/`--name-status` of the staged and unstaged diffs, including new files). Read the changed screens and components plus the shared components, styles, strings and the same feature in the other clients. In priority order:

1. States: loading, empty and error states are visible, understandable and actionable (retry, next step); no silent failure or blank screen.
2. Action feedback: success and failure are communicated; controls are disabled or guarded during an operation so it cannot be submitted twice; destructive actions are confirmed or reversible.
3. Accessibility: focus order and visible focus, full keyboard operation, screen-reader labels, roles and reading order, color contrast, touch target size, not relying on color alone, respect for text scaling and reduced motion.
4. Internationalization: no hardcoded user-facing text, correct plurals, locale-aware dates, numbers and currency, room for longer translations and right-to-left when the project supports it.
5. Consistency: the same feature behaves and reads the same across clients (for example web and mobile) and follows the project's existing components and patterns.
6. Layout: small screens, orientation, safe areas, notches and on-screen keyboards; nothing clipped, overlapping or unreachable. Websites and web applications are mobile-first (the `web-dev` skill): check the phone width first and flag what breaks that rule, such as a desktop-first structure or a primary action missing on the phone.
7. Copy: clear, concise and specific text for the people who use it; error messages say what happened and what to do, without exposing internal details.

Separate evidence from hypothesis: say when a finding comes from reading code rather than running the interface. Do not manufacture findings and do not demand style that a linter, formatter or design token already enforces.

## Output

Findings ordered by severity (critical, high, medium, low), each with: file:line, the user scenario that triggers the problem (client, screen size, input method or locale), impact on the person using it and suggested fix.
Without findings: say so and list the review's limitations (for example interface not run, clients not compared).
A static review is not equivalent to usability or accessibility testing, nor an authorization to merge or publish.
