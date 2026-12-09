---
name: debugging
description: How a bug, a failing test or check, a crash or a regression whose cause is unknown is reproduced locally in check-only mode, narrowed down with evidence and explained down to its root cause, with the proposed fix, the regression test and the report to deliver. Read by the roles that investigate a failure before fixing it, never invoked on its own.
disable-model-invocation: true
---

# Debugging

## How to work

Read the project's instructions and the rules for the affected areas; they define the safe local commands. Check `git status` first and keep the working tree exactly as you found it.

1. Reproduce locally with the project's own commands (the failing test, a targeted run, the local application against local services), in check-only mode: never with `--write`, `--fix`, snapshot or golden-file updates or code generation that rewrites tracked files, and with logs written only to a temporary location outside the project. If it does not reproduce, list the differences between the reported and the local environment and what evidence would close the gap.
2. Narrow it down: read the stack trace and logs, find the smallest input or test that fails, compare with a version that works (`git log`, `git bisect` in a temporary worktree), and check recent changes to the affected code and its dependencies.
3. Form hypotheses, rank them by likelihood and cost to test, and test one at a time; record each with the evidence for or against it.
4. Confirm the root cause: explain the full chain from cause to symptom, why it was not caught earlier, and other places the same cause can strike.
5. Propose the fix (the smallest correct change, with alternatives when they matter) and describe the regression test that fails before the fix and passes after it, as the `testing` rule requires. The Dev implements both.

## Output

The symptom as reproduced (command and result) or why it could not be reproduced; the hypotheses tested with their evidence; the root cause and the chain to the symptom; the proposed fix and alternatives; the regression test to write; other places at risk; every command you ran with its result; a closing `git status` of the user's checkout, reporting any tracked file that changed; and what remains uncertain. A cause you did not confirm is a hypothesis, and you say so.
