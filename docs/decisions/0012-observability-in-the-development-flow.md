# 0012. Observability in the development flow

- **Status:** Accepted (2026-12-10)
- **Date:** 2026-12-10
- **Issue:** #167. Amends 0011, decision 2 (who reads the `devops` skill, and the list of review skills); follows its
  decisions 3, 4 and 9.
- **Approval:** proposed by the architect and reviewed by the architect-reviewer (cycle 1, approved with reservations,
  findings F1 to F8, all incorporated). The owner approved it on 2026-12-10, including the source in the `devops`
  skill, the dedicated review skill, the narrow trigger, the ceiling fallback rule, the baseline not re-pinned, the
  proportional `analyst` and `qa` items and the four stack skills naming native features only.

## Context

Observability guidance lives only in step 3 of the `devops` skill, read on infrastructure changes. No role asks what
an ordinary feature must make detectable, and no review checks it. `core/instructions.md` has 270 usable bytes under
its ceiling, with other changes to it pending. A test pins step 3 of the `devops` skill line by line, and a generated
reviewer already uses its role's Knowledge as part of its checklist.

## Decision

1. **Single source.** The observability step of the `devops` skill stays the canonical guidance: its line is kept
   unchanged and gains sub-items (failures detectable and diagnosable, the project's own conventions, application code
   included). Rejected: a new rule (always loaded), a new knowledge skill (a managed item, and the pinned line would
   move), the review skill as the source.
2. **Roles.** `analyst`, `architect`, `dev` and `qa` gain one Knowledge item each that names "the observability step
   of the `devops` skill"; no text names the `devops` agent, so this holds with or without the retirement of that
   agent. The architect's item is a new Knowledge item, since its design line is pinned. The stack skills gain
   stack-specific items that point to the source.
3. **Review.** A hidden `observability-review` skill, one fresh `dev-reviewer` run when the diff adds a service, a
   job, asynchronous processing or an external integration, changes the configuration of logging, metrics, tracing or
   alerting, or the acceptance criteria set an operational requirement. A changed log line or changed error handling
   alone does not trigger it: swallowed errors stay with `change-review`. Its checklist says what to look for in the
   diff and points to the source for the criteria. Rejected: an item in `change-review`, a trigger on every new
   endpoint or error-handling change, trimming pinned text.
4. **Ceiling.** The trigger is one compact line of 217 bytes. When the usable room at activation is below that: the
   196-byte line with the same conditions; below 196, the 156-byte line without the configuration condition, with the
   skill's trigger rewritten in the same commit and the owner told; below 156, activation waits and the hidden
   trigger reference of 0011 (decision 3, "Revisit when") becomes a slice of its own.
5. **Order.** The `dev` Knowledge item lands before or with the trigger, so the Dev is told to instrument before a
   review asks for the signal.
6. **Boundaries.** Stated in the new skill only: personal data in signals to `privacy-review`, secrets and exposure
   to `secure-code-review`, instrumentation cost on a hot path to `performance-review`.
7. **Second AI.** The name is appended last to `DIFF_REVIEW_SKILLS`, in the commit that adds the skill, and to
   `REVIEW_SKILLS` (after `ux-review`, so the pairs of `SAME_REVIEW` hold, kept by a test); `MAX_REVIEWERS` is 7; the
   architecture answer stays `v: 1`.
8. **Baseline.** The always-loaded baseline is not renewed: the list of always-loaded files does not change. Its
   bytes do (the trigger line), which the owner may ask to re-pin.
9. **Slices.** C1 source and C2 stack skills, without hot files; H1 `architect` and `qa`; D1 `analyst` after #125 and
   #127; D2 `dev` after #153; H2 the skill, installed and accepted by a role run; H3 the trigger, the architecture
   answer and the lists, after D2. H2 and H3 are one pull request with two commits when they share a window.

## Consequences

- One more managed skill (Upgrade: rerun the installer) and one more review run on matching diffs.
- 53 usable bytes left under the instructions' ceiling with the 217-byte line.
- Every `architect` and `architect-reviewer` run by another AI also sends the `devops` skill (3726 bytes today).
- Roles outside infrastructure read a skill named `devops` for one step.

## Revisit when

- The observability step outgrows a short block, or roles skip it because of the skill's name (extract a skill).
- The instructions' budget cannot hold the 156-byte line (the hidden trigger reference).
- Records show duplicate findings with the neighbouring review skills, or observability findings raised only by
  `change-review` on diffs the trigger missed (widen the trigger).
