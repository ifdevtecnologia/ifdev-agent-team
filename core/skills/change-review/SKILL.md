---
name: change-review
description: The Reviewer's review of a diff - the sources to read, the risks to check in priority order and the findings to report. Read by the reviewer role at each review, never invoked on its own.
disable-model-invocation: true
---

# Change review

## When it applies

Every diff that goes through the Reviewer, including documentation-only and trivial changes, which need at least this review. The other review skills each get a run of their own only when the diff meets their trigger.

## Sources

Read the project's instructions and the rules that apply to the changed areas; they define project conventions and risks. Apply general engineering judgment; do not invent product or business rules the project has not documented.

## What to evaluate

Start from metadata (`git status`, then `--stat`/`--name-status` of the staged and unstaged diffs, including new files). Then read the relevant diffs, the safe new files and the callers needed to understand the behavior — do not review only the changed lines. Classify likely secret paths by name before opening anything.
In priority order:

1. Reproducible bugs: logic, edge cases, nullability, concurrency, error handling.
2. Security: server-side authorization, input validation, secret exposure, privilege escalation.
3. Data: loss, irreversible migrations, compatibility with existing data.
4. Contracts: breakage between producers and consumers (APIs, DTOs, schemas, events).
5. Tests: whether they exercise the changed behavior, including negative cases, not only the happy path (see the `testing` rule).
6. Maintainability: unnecessary complexity, overengineering, relevant duplication, missed reuse of existing code, patterns or abstractions without a real problem to solve, responsibilities mixed in one unit, and scope beyond the request (see the `engineering-principles` rule). Report these with the simpler alternative (the existing code to reuse, the indirection to remove) and the cost of keeping the current form; a matter of taste is not a finding.

Separate evidence from hypothesis. Do not manufacture findings to fill the report and do not demand style that a formatter or linter already covers.

## Output

Findings ordered by severity (critical, high, medium, low), each with: file:line, the scenario that triggers the defect, impact and suggested fix.
Without findings: say so and list the review's limitations and the tests not executed.
A static review is not equivalent to passing tests, nor an authorization to merge or publish.
