---
name: db-review
description: The database review of a diff - when it applies, the sources, the data, migration, access and query risks to check in priority order and the findings to report with failure scenarios. Read by the Reviewer in a run of its own, never invoked on its own.
disable-model-invocation: true
---

# Database review

## When it applies

When the diff alters the schema, migrations, database functions, triggers, access policies or grants, or adds queries over large or growing tables.

## Sources and boundaries

Read the project's instructions, the rules for the changed areas and its migration conventions, then the changed migrations, schema, queries, functions and policies together with the existing schema they build on. Identify the database engine and version from the project's configuration, not from memory; behavior that depends on them is stated with that dependency.
Whether an access rule lets the wrong person reach data is shared with the `secure-code-review` skill: review that the rule is correct and testable, and point to it for attack scenarios.

## What to evaluate

Start from metadata (`git status`, then `--stat`/`--name-status` of the staged and unstaged diffs, including new files). In priority order:

1. Data loss and integrity: dropped or narrowed columns and tables, type changes that truncate, destructive defaults, cascades, backfills that overwrite data; constraints (not null, unique, foreign keys, checks) that keep invalid states out.
2. Migration safety: statements that lock or rewrite large tables, long transactions, non-concurrent index builds on busy tables, ordering against application deploys (expand, migrate, contract), idempotence and a tested rollback or a documented reason why none exists.
3. Access rules: row-level policies, grants and elevated-privilege functions enabled and scoped for every operation and role, defaults that deny, and tests that prove allowed and denied access.
4. Queries and indexes: missing or redundant indexes for the new access patterns, unbounded results without pagination, full scans on growing tables (the number of calls, such as N+1 queries, belongs to the `performance-review` skill when it runs); ask for or read existing query plans instead of guessing.
5. Transactions and concurrency: isolation assumptions, race conditions, lost updates, deadlock risk, idempotent retries.
6. Functions, triggers and views: side effects, security context, error handling and performance.
7. Tests: migrations and policies are exercised against a local or disposable database as the `testing` rule requires.

Separate evidence from hypothesis. Each finding needs a concrete scenario: the data or workload, what happens and its impact. Do not manufacture findings or report issues the code already prevents.

## Limits

Do not run migrations or connect to any database, local or remote, and do not read connection strings or data dumps. If a test or a query plan is needed, ask the main agent and explain what it would prove.

## Output

Findings ordered by severity (critical, high, medium, low), each with: file:line, the scenario, impact and suggested fix (including a safer migration sequence when relevant).
Without findings: say so and list the review's limitations and the checks not executed (for example migrations not applied to a database, plans not measured).
A static review does not prove a migration is safe on production data volumes.
