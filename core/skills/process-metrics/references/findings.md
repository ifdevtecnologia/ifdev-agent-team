# Classifying findings

How `qa` or a reviewer role that [the reference](records-v1.md#record-types) allows in `finding` records classifies each finding it reports, and how the main agent checks the classification. Read it when your prompt starts with `issue <repo>#<n> phase=execute` and your report lists findings. Field names, vocabularies and patterns are in [the v1 record reference](records-v1.md#record-types); this guide only says which value to choose.

## Findings and labels

- A finding is something your report asks to change. Hypotheses, questions and notes are not findings and get no line.
- Give each new finding listed in your report a local label, `F1`, `F2`... in report order (above the highest id your prompt lists), and write the same label as the `id` of its `finding` line. The main agent renumbers the labels issue-wide when it publishes.
- One `finding` line per new finding, with `role` and `cycle` from your prompt.

## Earlier findings

From cycle 2 on, every `qa` prompt and the prompt of every reviewer role allowed in `finding` records lists that role's earlier finding ids with their current resolution, and the `qa` prompt also lists the earlier test bugs with their root cause keys.

- **Reviewers:** an earlier finding that is still present gets no new line: cite its id in the report. A verdict `findings` with no new line is valid only when the report cites at least one earlier id; `no_findings` has no line.
- **`qa`:** when a scenario of an earlier test bug fails again, write a new line reusing its root cause key only when that key's latest resolution before this cycle is `applied` (a real reopen); otherwise cite the id and write no new line.
- A new problem gets a new label.
- The report text keeps the description and location of each finding; the line never does.

## Defect or improvement

`kind` is `defect` when at least one of these holds:

- it causes incorrect observable behavior, or makes an acceptance criterion, a test or a check fail;
- it breaks security, privacy or data integrity;
- it breaks a mandatory rule of the project or the toolkit, such as the coverage the `testing` rule requires, a published contract or an access policy;
- it causes a regression.

Otherwise `kind` is `improvement`: the finding makes the delivery better without fixing any of the above (simplification, readability, naming, removing duplication, an optional extra test, documentation, performance without a violated target, accessibility beyond the required minimum).

**When in doubt:** `defect` if the change is required by an acceptance criterion or a mandatory rule, otherwise `improvement`.

## Severity

`severity` is `critical`, `high`, `medium` or `low`, the scale the reviewers already use to order their findings, and it is required for `qa` findings too. A finding that touches security or privacy shows it through a high severity; there is no separate security field.

## Test bugs

A **test bug** (`test_bug` `true`) is a defect found by `qa` during Testing: a scenario derived from a numbered acceptance criterion (or from the objective when there are none) behaves differently from what is expected, shown by a failing test or check (`evidence` `failing_test` or `failing_check`) or by a reproduction with steps (`reproduction`). Only `qa` sets `test_bug` `true`, always with `kind` `defect`.

Not a test bug:

| Situation | Record |
| --- | --- |
| A finding of `dev-reviewer`, of `reviewer` or of a specialized reviewer | A `finding` with `test_bug` `false`, counted apart |
| A failure that already happens on the base branch | No `finding`: report it as preexisting |
| A BLOCKED check | No `finding`: it is already counted in `checks_blocked` |
| A coverage gap without wrong behavior ("a test for X is missing") | A `finding` with `test_bug` `false`: `improvement`, or `defect` when the `testing` rule makes the test mandatory |
| A defect found after To Homologation (human homologation or production) | Not recorded by this step: it is an escaped defect |

## Class of a test bug

Apply these rules in order; the first that holds wins:

1. **Scope**, when the defect comes from the scope rather than from running a defined scenario:
   - (a) an acceptance criterion was not implemented;
   - (b) the delivered behavior contradicts the criterion because the text was read differently;
   - (c) behavior nobody asked for was delivered and changes the observable result;
   - (d) the criterion was wrong or missing, and the scenario was found only in QA.

   `scope_requirement` for (d), and for (b) when the text was ambiguous; `scope_implementation` for (a), (c), and for (b) when the text was clear.
2. **`exception`**, when the expected result of the scenario is a controlled rejection: invalid input, a value outside the valid range, access denied, a missing resource, a conflict, a network or dependency failure, a timeout, an error message.
3. **`main`**, when the scenario is the central success path of the story: the criterion marked main or, without marks, the first success criterion that achieves the story's goal with typical inputs.
4. **`alternative`**, for every other scenario whose expected result is also success: a valid input variation, an optional branch, another authorized role, an empty state, a limit inside the valid range, another platform or screen size, a different order of steps.

Synthetic examples:

| Criterion (synthetic) | Observed failure | `class` |
| --- | --- | --- |
| AC1, main: an invited user accepts the invitation and joins the space | Accepting returns a server error | `main` |
| AC2, alternative: an invitation accepted by a member shows the space | A duplicate member is created | `alternative` |
| AC3, exception: an expired invitation is refused with a message | The expired invitation is accepted | `exception` |
| AC4, exception: a non-member cannot list the invitations | Another space's invitations are listed | `exception`, with a high `severity` |
| AC5: resend an invitation | The resend action does not exist | `scope_implementation` |
| No criterion covers inviting an already registered address | QA finds undefined behavior | `scope_requirement`, without `criterion` |

## Criterion and type

- `criterion` is the acceptance criterion the scenario comes from, as `AC<n>`. It is omitted when the issue has no numbered acceptance criteria (the scenario comes from the objective) and, when it has them, only for a `scope_requirement` test bug caused by a missing criterion (case d).
- When the criterion carries a type mark (main, alternative or exception), copy it to `criterion_type` and omit `classified_by`. When it has no mark, or there is no criterion, write `classified_by` `qa` and omit `criterion_type`. A test bug has exactly one of the two.
- The marks of [the estimation package](estimation.md#estimation-package) map as `[P]` to `main`, `[A]` to `alternative` and `[E]` to `exception`. A criterion with no mark or with more than one counts as unmarked.
- `class` comes from the rules above and may differ from `criterion_type`: a criterion marked main that was never implemented is `scope_implementation`.

## Root cause keys

- One test bug is one root cause, that is one distinct fix. Give each new root cause the next free key the prompt names (`RC<k>`, then `RC<k+1>`...).
- When several scenarios fail for the same root cause, write one `finding` per affected scenario with the same `root_cause_key`; readers count it once.
- A reopened root cause reuses its key, as [Earlier findings](#earlier-findings) says: readers count the key once, and the reopen once as a recurrence.

## Resolutions

The main agent records one per finding, in the cycle block:

- `applied`: decided to change in this issue. The change may still be pending when the item returns to Doing, and a later block may change the decision.
- `deferred`: turned into a proposed or created follow-up.
- `rejected`: refused by the main agent or the user, with a `reason`: `wrong` (the finding is incorrect), `out_of_scope` (valid but outside this issue, with no follow-up) or `not_worth` (valid, but the cost exceeds the benefit).
- `open`: no decision yet.

## Checking a role block (main agent)

- Reject a line that breaks a rule of the reference, including the conditional ones (`test_bug` `true` only with `qa`, `kind` `defect` and its required fields; `test_bug` `false` without the test bug fields).
- Reject a `root_cause_key` above the next free key the `qa` prompt gave plus the new keys introduced earlier in the same block, in order (the first new key equals the next free one, the second the next, and so on), a reused `root_cause_key` whose latest resolution before this cycle is not `applied`, a `criterion` that is not one of the confirmed acceptance criteria, a `criterion_type` that differs from its criterion's mark or is given for an unmarked criterion, and an omitted `criterion` when the issue has confirmed numbered criteria, except on a `scope_requirement` test bug for a missing criterion (case d).
- A reviewer verdict that disagrees with its lines (`findings` with no new line and no earlier id cited in the report, or `no_findings` with lines) is a mismatch: report it in your final report, publish the invocation as received and drop the mismatched finding lines.
- Report the number of rejected lines; never fix a value yourself.
