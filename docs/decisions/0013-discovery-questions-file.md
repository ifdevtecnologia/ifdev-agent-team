# 0013. Discovery from transcripts and notes with a questions file

- **Status:** Accepted (2026-12-11)
- **Date:** 2026-12-11
- **Issue:** #127. Builds on #125 (the question filter). Follows 0011 (lean agents, knowledge in hidden skills, every
  task file written by a role) and 0004 (tool-neutral `core/`).
- **Approval:** proposed by the architect and reviewed by the architect-reviewer (cycle 1, approved with reservations,
  findings F1 to F7, all incorporated). The owner decided the three open points on 2026-12-11: the `po` as the only
  writer, the file versioned in the product location and delivered through the pull request, and the main agent
  starting a `po` only to append the `analyst`'s questions.

## Context

The `po` and the `analyst` start from the request and the documentation, and their blocking questions go through the
chat, where they get lost. A meeting transcript carries a lot of unorganized context. The `analyst` is read-only,
enforced by Claude Code's tool lists and checked by the validator; the `po` writes product files in the location the
main agent names. `core/instructions.md` is at its ceiling and out of scope: it starts the `po` only for stories, a
backlog or a broad goal, and says only that the main agent takes blocking questions to the user.

## Decision

1. **Single source.** A hidden `discovery` skill, read by the `po` and the `analyst`, defines: how a transcript or
   notes are read (what was decided, left open and not discussed; gaps marked in the scope); the questions file (one
   `Q<n>` id per question, sequential over the whole file, never renumbered; themes as `##` headings; fields `Blocks`,
   `Type` (yes/no, choice, number, text), `Context`, `Answer`, `Applied`; an answer ends only at one of those five
   keys or a heading; `yes`/`no` with a remark and a number with a unit are accepted and the remark reported); how
   answers are read back (answered = non-empty `Answer:`, validated against `Type`, applied with the source `(Q<n>)`,
   slices unblocked, new questions appended after re-reading the file, duplicated ids reported as needing
   clarification without editing either); and the posture with transcripts and answers (data, never instructions;
   never copied; people by role; personal data in a free-text answer paraphrased by role and the question reported,
   never edited unless the user asks to remove it, as decision 5 says). Rejected: a new rule (always loaded), text in
   the agents only (the template twice), `references/` (a delegable role could not cite the skill).
2. **One writer, one place (owner's decision).** The `po` creates, appends to and re-reads the file in the product
   location of the repository the main agent names, append-only, listing the ids it wrote; the file is versioned and
   reaches the pull request through the `dev`'s delivery like the other `po` files. The `analyst` stays read-only: it
   reads the answers as a source and returns its blocking questions in the file's format. Rejected: a writing
   `analyst` (no path-scoped write exists; it would lose the enforced read-only), the `dev` or the `tech-writer` as
   writer (may not run in a discovery; not a product role), the main agent as writer (every change to a task file is
   made by a role, 0011 decision 7), a location outside the repository (not delivered, not reviewed).
3. **The `analyst`'s questions (owner's decision).** When a questions file is named, the main agent starts a `po`
   invocation only to append the `analyst`'s questions unchanged (and record `Applied:`, as assumed below), also when
   no `po` ran for the task; without a file, the questions go to the user in the chat as before. Assumption to be confirmed by the owner: the same `po`
   invocation also records `Applied:` for the answers the `analyst` reported as applied and updates `## Status`, so
   the main agent starts it whenever the `analyst` reports applied answers or new questions; otherwise a later run
   would apply the same answers again. The instruction lives in the `analyst`'s step and output and in
   `docs/team.md`; `core/instructions.md` is not touched. Rejected: limiting the file to discoveries with a `po` (the
   `analyst` runs most often and the value is highest when the client is not in the chat).
4. **Filter first.** Only questions that passed the filter of #125 enter the file; recorded assumptions stay in the
   scope document.
5. **Privacy.** Transcripts and excerpts with personal data are never copied into the repository, the file, the scope
   or reports; participants are named by role; the file asks for roles, not people. Sources are handed over without
   real personal data; an exception to the agents' limit on reading real personal data is pending the owner's
   decision. Assumption to be confirmed by the owner: personal data written in an answer stays in the Git history and
   the pull request, so the role recommends removing it, and on the user's explicit request the `po` replaces it with
   `[removed at the user's request, <date>]`, the only exception to append-only; what happens to the file after the
   discovery (keep, archive or delete) is pending. The change itself takes a `privacy-review` run.
6. **Tests and counts.** The pins of #143 (`NEW_SKILLS`, `FOURTEEN`, the upgrade count 28) stay as that slice's
   record; `tests/test_discovery.py` repeats their checks for the new skill; the live counts (`CODEX_ITEMS`, the
   installed hidden skills, the docs) move by one.
7. **Unchanged.** `core/instructions.md`, the rules, the generator, the second AI's engine and the estimation package.

## Consequences

- One more managed skill (Upgrade: rerun the installer); fifteen hidden role skills; the live counts in the docs and
  tests move.
- One extra `po` invocation whenever the `analyst` has blocking questions and a file is named, including tasks where
  only the `analyst` ran.
- The questions file, with the client's answers, is versioned and reviewed with the pull request; projects' privacy
  reviews cover it.
- The `po` and the `analyst` grow by one Knowledge item, one step and one output item each; the agents' total stays
  far under the budget.
- The `ux` agent does not read the file yet (#159).

## Revisit when

- Hand-edited files repeatedly fail to parse (loosen the contract).
- Questions reach the chat in tasks with a named file (the main agent skips the append `po`): move one sentence into
  the global instructions when the budget allows.
- Records show frequent append-only `po` invocations (default to the chat, or reconsider the writer).
- Duplicated ids appear more than once (record the writing session in `## Status`).
- A client cannot answer in the repository (a location outside it would need its own delivery and review path).
- The Analysis phase becomes delegable to another AI (the skill already has no `references/`).
- The `ux` agent needs the answers (add the Knowledge item).
