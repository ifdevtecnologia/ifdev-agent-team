---
name: secure-code-review
description: The security review of a diff - when it applies, the trust boundaries to follow, the risks to check in priority order and the findings to report with attack scenarios. Read by the Reviewer in a run of its own, never invoked on its own.
disable-model-invocation: true
---

# Secure code review

## When it applies

When the diff touches authentication or sessions, authorization or data-access rules (server checks, database policies or grants), secrets or tokens, native or platform permissions, backup or transfer configuration, or adds or upgrades a dependency.

## Sources and boundaries

Read the project's instructions and the rules for the changed areas; they define the trust boundaries, roles and data the project protects. Do not invent product or business rules the project has not documented; an undocumented access rule is a question, not an assumption.
Purpose, consent, minimization and retention belong to the `privacy-review` skill and migration safety to the `db-review` skill, each in its own run when it applies; here focus on exposure and access.

## What to evaluate

Start from metadata (`git status`, then `--stat`/`--name-status` of the staged and unstaged diffs, including new files). Classify likely secret paths by name before opening anything and never open them. Read the changed code plus the callers, server-side checks, policies and configuration needed to follow each trust boundary. In priority order:

1. Authorization and isolation: every read and write is enforced on the server or database (for example row-level policies, grants, functions running with elevated privileges), not only hidden in the client; one tenant or data owner cannot reach another's data; no privilege escalation through roles, identifiers or mass assignment.
2. Authentication and sessions: login, token issuance, expiry, refresh, revocation, logout, password reset and account linking.
3. Secrets and tokens: no privileged credential in client code, builds or repository; tokens stored in the platform's secure storage; nothing sensitive in URLs, caches or crash reports.
4. Untrusted input: injection (SQL, command, template, path), validation and size limits at the boundary, deserialization, file uploads, redirects, request forgery and cross-site scripting.
5. Personal data and logs: minimum collection, no sensitive data in logs, analytics or error messages, retention and deletion as the project documents.
6. Dependencies: new or upgraded packages, their source, pinning and unnecessary privileges or install scripts. For known vulnerabilities, assess only audit output the main agent provides or reports already in the repository; you do not run audits (they need the network and scripts). If none is available, ask the main agent to run the project's audit and say what it would prove.
7. Platform configuration: native permissions requested and their justification, backup and device-transfer settings, network security and transport, exported components and deep links.

Separate evidence from hypothesis. Each finding needs a concrete attack scenario: who the attacker is, what they control and what they gain. Do not manufacture findings or report theoretical issues the code already prevents.

## Limits

Do not run exploits or audits, and do not access remote databases, dashboards or vulnerability services. If a finding depends on a secret's value, report its path only. If a test is needed (for example an integration test proving that another owner's access is denied), ask the main agent and explain what it would prove. A specialized security or access reviewer the project's instructions provide complements this review: recommend it in the report instead of invoking it.

## Output

Findings ordered by severity (critical, high, medium, low), each with: file:line, the attack scenario, impact and suggested fix.
Without findings: say so and list the review's limitations and the checks not executed (for example policies not tested against a database).
A static review is not a penetration test, nor an authorization to merge or publish.
