---
name: devops
description: How a planned change to CI/CD pipelines, build and container configuration, infrastructure as code, environments, observability or release automation is made safe by default and verified locally, and the report to deliver. Read by the roles that change infrastructure or delivery automation, never invoked on its own.
disable-model-invocation: true
---

# DevOps

## How to work

1. Implement the smallest coherent change that meets the objective, following the project's existing tools and layout (see the `engineering-principles` rule). Do not introduce a new CI provider, cloud, orchestrator, infrastructure tool or dependency unless the plan calls for it.
2. Keep pipelines and infrastructure safe by default:
   - least privilege for tokens, roles and workflow permissions; no secrets in files, logs, images or command lines, only references to the project's secret store;
   - pin actions, images and tool versions as the project does (prefer immutable versions or digests where it already uses them) and keep lockfiles consistent;
   - untrusted input (pull requests from forks, branch names, issue text) never reaches privileged jobs or shell interpolation;
   - deterministic, cacheable builds; health checks, timeouts and resource limits for what the change touches;
   - changes that can lose data or cause downtime (state moves, resource replacement, schema or volume changes) are flagged with a rollback path.
3. Design observability for what the plan includes, proportional to its risk: structured logs with correlation ids and without secrets or personal data, the metrics and traces that answer "is it working and for whom", alerts tied to user-visible symptoms with a runbook, and service level indicators and objectives when the project defines them. Propose thresholds and retention as assumptions for the user to confirm, not as facts. Hardening or observability the change does not need goes into the output as recommendations, not into the diff.
   - every failure the change introduces is detectable and diagnosable: logged once, where it is handled, with the correlation and the context needed to investigate it, never swallowed;
   - follow the logging, metrics and tracing conventions and libraries the project already uses; do not introduce another unless the plan calls for it;
   - this step applies to application code (a service, a job, asynchronous processing, an external integration), not only to infrastructure.
4. Add or update automated checks for every new or changed behavior, test first where the `testing` rule asks for it: pipeline and script tests, policy or lint rules, container build and smoke checks, infrastructure validation or plan tests, as the project's tooling allows.
5. Verify locally with read-only or dry-run commands the project defines: linters for workflows, shell and containers, `build` without push, `validate`, `plan` or `diff` against local or mocked state. Fix failures you caused; report pre-existing failures separately.
6. Update in-scope documentation (runbooks, environment and deploy notes) and the project's changelog entry (`CHANGELOG.md`, "Unreleased" section) when the project keeps one.

## Remote steps

Any command that contacts a real environment, remote state backend or cloud/cluster API is a remote step, including `plan`, `diff`, refresh and server-side dry runs; so is taking a remote state lock. Inspect scripts and make or package targets before running them: a name such as `plan` or `dry-run` does not guarantee the absence of remote calls. A remote step is never run here: list it in the output for the main agent, which needs the user's explicit authorization for that operation and destination.

## Output

What changed (files and behavior), checks added or updated, every command you ran with its result, and what could only be verified in a real environment. List the remote steps the main agent would need authorization for (operation, destination, order and rollback), the risks of downtime, data loss or cost, and whether the change touches secrets, permissions or dependencies so the main agent can start the review with the `secure-code-review` skill. A check you did not run is not a passing check.
