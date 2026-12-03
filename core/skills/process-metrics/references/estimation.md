# Estimation step

Each executing role estimates its own part of a refined story before anyone implements it, so the actual values can later be compared with the estimates, role by role. This guide defines the estimation package, the estimation mode of the roles and the step the main agent runs. Field names, vocabularies and bounds are in [the v1 record reference](records-v1.md#record-types).

## When it applies

Only on a task with an issue and with the mode `on` or `local`. With no mode chosen yet, the mode question comes first; without an answer, nobody estimates and the main agent's report says so. With the mode `off`, without this skill or without an issue, nothing here applies: no `phase=estimate` prompt, no package, no gate, and an issue the main agent creates for the task starts in Doing, as the `git-workflow` rule says.

The step is skipped, and the report says so, when:

- the user restricts it in the session (for example "do not estimate" or "do not collect metrics");
- the item had already left To Do when the mode became `on` or `local`: no retroactive estimate (readers see `no_planning`);
- a planning block by the main agent's own account already exists for the issue, as a comment or in the local file: never estimate again or publish a second one.

## Estimation package

When the prompt of the `po` or the `analyst` starts with `issue <repo>#<n> phase=execute`, each story selected for implementation carries this package, in the role's output:

1. **Story:** the user story or the objective.
2. **Acceptance criteria:** numbered, one per line as `AC<n> [P|A|E]: <criterion>`, each with exactly one mark: `[P]` for the main path, `[A]` for an alternative path and `[E]` for an exception, with the meanings of main, alternative and exception in [the findings guide](findings.md#class-of-a-test-bug).
3. **Specialized reviewers:** each expected one (`ux-reviewer`, `security-reviewer`, `api-reviewer`, `privacy-reviewer`, `db-reviewer`, `performance-reviewer`) with the criterion that triggers it as the reason, applying the team's criteria to the planned change.
4. **QA:** whether `qa` applies (not only for a documentation-only or trivial change).
5. **Dependencies.**
6. **Out of scope.**

The package is product, not an estimate: it never carries minutes, cost, tokens or estimates, and an `estimate` from the `po` or the `analyst` is rejected. Without that first line (mode `off`, no issue, or a backlog without issues), their output stays as without this skill: no marks and no package.

A synthetic package:

```text
Story: as a member, I want to accept an invitation, so that I join the space.
AC1 [P]: an invited user accepts the invitation and joins the space.
AC2 [A]: a user who is already a member accepting again sees the space, with no duplicate.
AC3 [E]: an expired invitation is refused with a message.
Specialized reviewers: security-reviewer (AC3 changes an authorization check).
QA: applies.
Dependencies: none.
Out of scope: resending invitations.
```

## Estimation mode

A role whose prompt starts with `issue <repo>#<n> phase=estimate` receives the package, whether a product owner ran, and no cycle. It works in estimation mode in place of its usual procedure and output; the role's Limits still apply:

- **Read only**, also for `dev`, `devops` and `qa`: reading files and the repository history is allowed; editing files, running tests, builds, migrations or installers, committing and any remote access are not. Never open secret-like paths (credentials, keys, `.env` files).
- **Own part only**, assuming cycle 1 with no rework: active AI minutes (`estimate_min`), the USD equivalent (`estimate_usd_eq`) and tokens (`estimate_tokens`: input, cache creation and output, without cache reads) for that role's own work. Never estimate for another role.
- **Optional premise**: at most one `assumption` category, never free text in the line.
- **No basis, no number**: when the package does not let the role estimate, it returns `estimate_blocked` with its `blocked_reason` (for example `missing_criteria` when there are no numbered acceptance criteria) and states the gap in the report text.

The report ends with a `process-metrics v1` block of exactly one line, `estimate` or `estimate_blocked`, with `role` set to the role itself, and no `invocation` or `finding`:

````text
```process-metrics v1
{"rec":"estimate","role":"qa","estimate_min":25,"estimate_usd_eq":0.9,"estimate_tokens":60000,"assumption":"assumes_existing_tests"}
```
````

**Dev without a product owner.** When the prompt says no product owner ran, the holder of the Dev role (`dev`, or `devops` when it holds the Dev role) also lists in its report text the roles it asks to estimate: `reviewer` always; each specialized reviewer whose criterion the planned change meets, with the reason (or the analyst package's list); and `qa` unless the change is documentation-only or trivial. It implements only from a later prompt starting with `issue <repo>#<n> phase=execute`.

## The step (main agent)

The step runs after the `po`, `analyst`, `architect`, `architecture-reviewer`, `ux` and `debugger` (those that run) and before any implementation, including the main agent's own. The item stays in To Do throughout.

1. **Start the estimators**, each in a fresh context, with the first line `issue <repo>#<n> phase=estimate`, the package and whether a product owner ran, never another role's estimate. `requested_by` is `po` whenever the product owner's package fed the step, including when you hold the Dev role, and `dev` otherwise:
   - **with a product owner** (`requested_by` `po`): in parallel, the holder of the Dev role, `reviewer`, the package's specialized reviewers and `qa` when it applies. A role list returned on this path is ignored;
   - **without one** (`requested_by` `dev`, including when only the `analyst` ran): first the holder of the Dev role, with the analyst's package or one built from the user's request. Check its list of roles without rewriting it: send it back when `reviewer` is missing or a name is not `reviewer`, `qa` or one of the six specialized reviewers. Then start the listed roles in parallel;
   - **when you hold the Dev role**: write and keep your own `dev` estimate first, then start the others, chosen by the product owner's package when one exists and otherwise by the list you would ask for without one. Your estimate does not come from a fresh context; say so in the report.
2. **Check that nothing changed**: before starting the estimators and after each returns, record `git rev-parse HEAD`, the current branch, `git stash list`, a hash of `git diff HEAD --binary`, a hash of `git diff --cached --binary` and the untracked files (`git ls-files -z --others --exclude-standard`) with a hash of each one's content (`git hash-object`, which never prints the content). Any difference rejects the estimate of every estimator that was running; report it to the user and discard nothing yourself. Ignored files and files outside the repository are not covered: there the role's read-only instruction and Limits are the control.
3. **Check each report**: exactly one line, `estimate` or `estimate_blocked`, from the role you started, valid under the reference. Reject anything else: another role, a role outside the estimators, more than one line, both records. Never fill in, round or adjust a number.
4. **Gate**: while any requested role has an `estimate_blocked`, a rejected report or no estimate, the item stays in To Do, nobody implements and nothing is published. Take the reasons to the user, or back to the `po` or the `analyst` for refinement; after it, every requested role estimates again on the revised package. When the user is not available, record the questions and report PARTIAL, or BLOCKED when nothing can proceed.
5. **Record the planning block** once every requested role has an accepted estimate: its header `{"rec":"block","kind":"planning","requested_by":"po"}` (or `dev`), then one re-serialized `estimate` per role and nothing else, published like any block (a comment with the mode `on`; the local file with `local` or when the comment fails). Without delivery authorization, propose it with the delivery and publish nothing; implementation may then start once every estimate was accepted in the session, and a planning block the user approves is posted before any later block. In that case `estimated_late` cannot be proven.
6. **Move the item from To Do to Doing** only after that, record the `doing` transition in the cycle 1 block, and start the Dev with a new prompt starting with `issue <repo>#<n> phase=execute`.

**After Doing:**

- A specialized reviewer that was not estimated, whose criterion the diff came to meet, runs normally without a retroactive estimate (readers see it as `unplanned`). Never add an estimate after the planning block is recorded.
- Cycles 2 and later get no new estimate or planning block: rework shows as an overrun.
- **Scope change**: an acceptance criterion added, removed or rewritten with another meaning after the item entered Doing. Tell the user and propose the `scope-change` label on the issue; apply it only after the user's explicit agreement in the session. The label is visible on the issue in any mode; with `local`, say so when proposing it. If the repository has no such label, propose creating it and create it only with the user's explicit agreement for that operation. Readers honour the label only when a trusted posting login applied it (the issue timeline). The estimates are never rewritten, and readers leave the issue out of the estimate efficiencies. Rewording with the same meaning, or a change in the list of specialized reviewers, is not a scope change.
