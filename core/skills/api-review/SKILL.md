---
name: api-review
description: The review of a diff that changes a contract consumed outside its deployable unit or published, or an integration with an external provider - when it applies, the sources, the compatibility risks to check in priority order and the findings to report with breakage scenarios. Read by the Reviewer in a run of its own, never invoked on its own.
disable-model-invocation: true
---

# API review

## When it applies

When the diff adds or changes a contract consumed outside its deployable unit or published (cross-service endpoints and events, webhooks, public interfaces of libraries or SDKs) or an integration with an external provider; internal contracts between modules stay with the Reviewer.

## Sources and boundaries

Read the project's instructions, the rules for the changed areas, its API conventions and style guides, contract files (for example OpenAPI, GraphQL or message schemas) and versioning policy, then the changed handlers, clients and the consumers in the repository. Provider behavior you have not verified in the project's sources or vendored documentation is an assumption, marked as such.
Check that authentication, webhook signature verification, error hygiene, pagination, limits and timeouts exist and are part of the contract; how strong the verification is belongs to the `secure-code-review` skill, and behavior at volume to the `performance-review` skill, so point to them instead of duplicating findings.

## What to evaluate

Start from metadata (`git status`, then `--stat`/`--name-status` of the staged and unstaged diffs, including new files). In priority order:

1. Compatibility: removed or renamed fields, endpoints or events, changed types, newly required inputs, changed defaults, status codes or ordering; every breaking change has a version, a migration path and a deprecation period, or a stated reason why no consumer is affected.
2. Contract and implementation agree: schemas, generated clients and documentation match the code; validation at the boundary matches the schema.
3. Errors: consistent, documented error format and codes; no internal details leaked; clients can tell retryable from permanent failures.
4. Idempotency and delivery: retries and duplicate requests or webhook deliveries are safe (idempotency keys, deduplication); ordering assumptions; signature or origin verification of incoming webhooks; timeouts, retries with backoff and circuit breaking for outgoing calls.
5. Collections and limits: pagination, filtering and sorting that scale; payload size, rate limits and their headers.
6. Naming and consistency with the project's existing contracts.
7. Tests: contract tests, consumer tests or fixtures that cover the change, including error responses; external providers are mocked at the boundary or exercised in their sandbox only by the main agent with authorization.

Separate evidence from hypothesis. Each finding needs a concrete scenario: which consumer, what request or event, and what breaks. Do not manufacture findings or report issues the code already prevents.

## Limits

Do not call external APIs, sandboxes or webhooks, and do not read API keys. If a test is needed, ask the main agent and explain what it would prove; the consumers outside the repository are those the hand-off names.

## Output

Findings ordered by severity (critical, high, medium, low), each with: file:line, the affected consumer and scenario, impact and suggested fix (including a compatible alternative when one exists).
Without findings: say so and list the review's limitations and the consumers you could not see.
A static review does not prove compatibility with consumers outside the repository.
