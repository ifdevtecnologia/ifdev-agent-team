# 0008. Personal AI settings and a second validation by another AI

- **Status:** Accepted (2026-12-01)
- **Amended by:** 0009 (settings file, code location and consent).
- **Amended by:** the amendment of 2026-12-05 (issue #124, accepted by the owner on 2026-12-05): the second
  validation of Architecture, a review of each architecture proposal (decisions 4, 9 and 12).
- **Amended by:** the amendment of 2026-12-05 (issue #111, accepted by the owner on 2026-12-05): the second
  validation of Testing, a check of the change against its acceptance criteria in each Testing cycle (decisions
  3, 4, 5, 9, 10 and 12), and the tests it proposes when `Testing may write new tests` is ticked.
- **Related:** 0009, amendment of 2026-12-06 (issue #112): `plan` also says how the conducting AI applies each
  phase's model and effort to its roles; the second validation itself is unchanged.
- **Amended by:** 0010 (issue #113, accepted by the owner on 2026-12-07): role runs read role definitions at run
  time, a second validation by the AI that runs the phase's roles is `phase_ai`, and records of role runs.
- **Amended by:** 0011 (issue #142, accepted on 2026-12-07 under the owner's overnight authorization): role
  definitions sent to another AI include the skills they cite, and review pairs.
- **Related:** [0010](0010-phase-in-another-ai.md), Review and Architecture phases run by another AI.
- **Date:** 2026-12-01
- **Issue:** #101 (parent story). Builds on 0004 (neutral core), 0006 (on-demand skill) and 0007 (flat standard-library modules).
- **Approval:** the owner approved this decision on 2026-12-01, after changing the proposal: the second AI works on the real repository, read-only, instead of a filtered copy. Starting its process in a scratch directory (decision 5) is the architect's reading of that answer.
- **Evaluated against:** Claude Code 2.1.314 and Codex CLI 0.167.2 (help and version output only; no model call).
- **Labels:** **[V]** verified locally; **[A]** assumption; **[U]** unknown until the owner's checks.

## Context

The owner wants a personal, tool-independent choice of AI, model and effort per phase, and a second
validation by another provider's AI in Review and Testing. It complements the roles, never replaces
one and never blocks the delivery. Personal models cannot live in agent files: those are versioned
links or copies owned by checksum [V]. Changes are reviewed before the commit, so a checkout of
`HEAD` would miss them, and the second AI must also see new files.

## Options considered

Where the code lives:

- **A. Skill text only, the agent composes the CLI command:** no code, but its safety cannot be tested.
- **B. Code inside the neutral skill:** tool-specific code in `core/`.
- **C. Engine in `core/`, adapters in `targets/`, generated into each skill:** extends the generator
  and duplicates code; the path to take if plugin distribution (0005) resumes.
- **D. A top-level `second-ai/` runtime, one shared managed item, plus a neutral skill (chosen).**

What the second AI sees:

- **A filtered copy outside the repository** (first proposal): hides ignored files and limits what is
  handed over, but the AI sees less than the conducting tool. Replaced by the owner.
- **A Git worktree:** misses uncommitted work and writes to the repository.
- **The real repository with write access:** the AI could change any file.
- **The real repository, read-only (chosen by the owner):** the access the conducting tool has, with
  ignored files and the project's instructions.

## Decision

1. **File.** `$HOME/.config/ifdev-agent-team/ai.md`, strict Markdown with checkboxes, title
   `# AI settings v1`. The installer never creates, changes or removes it, and no project
   setting or environment variable overrides it, except that `HOME` selects the home directory, and
   `check` says when it is not the user's own. Any problem is reported by line, without the value, and nothing
   is applied in part. It has no field for secrets.
2. **Phases.** Analysis, Architecture, Design, Implementation, Review and Testing may name an AI, a
   model and an effort, as separate fields. An omitted phase is run by the principal AI, the one
   conducting the session. An assignment that is not implemented is reported as "not supported yet"
   and is never run by the principal without the user's answer; without an answer the phase is not run.
3. **Runtime.** `second-ai/`, Python 3.9+ standard library, flat modules, installed once for both
   targets at `$HOME/.local/share/ifdev-agent-team/second-ai`. A registry lists the known AIs with
   their capabilities and efforts, and each adapter is one module. Commands: `check` (starts no AI),
   `plan` (state of each phase, consent, starts no AI) and `run`. The neutral, on-demand skill
   `second-ai` holds the flow, and one sentence in `core/instructions.md` points to it.

   **Amendment (2026-12-05, issue #111).** A fourth command, `apply --conductor <ai> --repo <dir> --staged <dir>
   --accept <file>`, writes into the project only the proposed tests the team's reviewer approved
   (decision 10). It applies the gates of `run` up to the project's consent (listed in the guide),
   with the Testing line and `Testing may write new tests` both ticked, and removes the staging directory afterwards, applied or refused, when it
   recognizes it. The status of this record stays Accepted.
4. **Change.** The runtime sends by standard input the objective, the criteria, the base commit, the
   list of changed files and the diff of tracked and new, non-ignored files. A large diff is replaced
   by the list, explicitly. A digest identifies the change. No sensitive-path filter applies; the AI
   is told not to open or quote credentials or real personal data, as every role is.

   **Amendment (2026-12-05, issue #124).** The engine also reviews an architecture proposal, with the
   same engine, adapter, gates, scratch directory and repository comparison, and its own kind:
   `run --kind architecture --brief <file> --proposal <file>`, without `--base`. Decision 4 now
   applies per kind. For an architecture proposal the runtime sends by standard input only the
   brief (objective, criteria, decision to make and scope), the proposal (UTF-8, at most 256 KiB,
   not empty), the absolute path of the repository and the commit `HEAD` points to (or that there is
   none yet), the brief and the proposal in blocks with a random code of the run; no list of files,
   no diff, and no file the proposal cites. The AI reads the working tree itself, uncommitted changes
   included; the digest identifies only `HEAD` and the proposal. For both kinds, the prompt tells the
   AI to read only inside the repository and to report, without opening it, a path outside it that
   the data names (in `open_questions`, or in a review's summary); that is an instruction, and the
   adapter's read scope still applies. The role of an architecture review is a summary of the
   `architecture-reviewer`'s assessment points, verdicts and severities kept inside the engine, which
   does not read agent files at run time; a test keeps it equal to the agent's file. Every gate of a
   review applies in the same order, the repository's own clean or process filters included
   (`unsafe_filters`), although no `git diff` runs: one sequence of gates and one meaning of `plan`
   for both kinds, at the cost of a needless refusal in a repository that defines such a filter.
   `change_too_large` cannot occur. Each kind has its own line in the settings (0009), decides only
   for itself, and is evaluated separately by `plan`; the same project line allows both. The status
   of this record stays Accepted.

   **Amendment (2026-12-05, issue #111).** A third kind, `run --kind testing --base <commit> --brief <file> --criteria
   <file>`, checks the change against its acceptance criteria in each Testing cycle. It sends what a
   review sends (the list, the diff and the new non-ignored files since the base), with a brief of
   only the objective and the criteria from a JSON file of 1 to 50 `{"id", "text"}` objects (at most
   256 KiB, identifiers unique also when the case is ignored, texts without hidden characters), each
   on its own line in a block with a random code of the run. `--criteria` belongs only to this kind,
   and `--proposal` and `--previous` are refused with it: each cycle starts afresh. Its role is a
   summary of the `qa` role kept inside the engine, whose categories of scenarios a test keeps equal
   to the role's file. The same gates apply in the same order, and the same project line allows every
   kind (owner Q3: ticking Testing is the opt-in, and projects already allowed are not asked again).
   The status of this record stays Accepted.
5. **Access.** The AI reads the real repository, ignored files included, through a read-only sandbox.
   Its process starts in an empty private scratch directory, so the project's tool configuration,
   hooks and servers are not loaded automatically [A] and its instruction files are read as project
   conventions. It gets an allowlisted environment, an empty HOME and a dedicated tool home with its
   own login, made by the owner, without global instructions. In Testing only the scratch directory is
   writable, so checks that need temporary files can run; if the owner's check shows the project would
   be writable, Testing uses the fully read-only mode.

   **Amendment (2026-12-05, issue #111).** The checks H9 and H10 of 2026-12-05 (codex-cli 0.167.2, Linux, run by the
   main agent at the owner's request) showed that `codex sandbox` has no writing profile, and that
   `codex exec -s workspace-write` with `sandbox_workspace_write.exclude_slash_tmp=true` and
   `sandbox_workspace_write.exclude_tmpdir_env_var=true` lets the commands write only in the working
   directory: not in the project, its `.git`, its ignored files, `/tmp`, `$TMPDIR`, the dedicated home
   or a directory beside the working directory, and without network; without those keys `/tmp` is
   writable, a repository there included. So each kind asks the engine for a sandbox: a review and an
   architecture review `read_only`, a verification `scratch_write`. Each adapter declares its
   sandboxes and the platforms where each was verified (Codex: `scratch_write` on Linux only, owner
   Q5); elsewhere a verification runs `read_only` (fallback A, changed in one table), and an adapter
   without a sandbox for the kind is `no_adapter`. One scratch layout serves every kind: the working
   directory `work`, holding `HOME` (`work/home`) and `TMPDIR` (`work/tmp`), and the answer file's
   directory `out` beside it, out of the commands' reach; a review and an architecture review change
   only those paths. With `scratch_write`, a repository below the scratch base, `/tmp` or the
   session's `$TMPDIR` is `unsafe_location`, and an instruction file the AI loads (`AGENTS.md`,
   `AGENTS.override.md`, `.agents`, `.codex`) found in `work` or `work/home` at the end of the run, or
   a `work/home` or `work/tmp` that is no longer a real directory of the user, discards the result
   (`instructions_written`): detected, not prevented, and nothing persists across runs.
   The status of this record stays Accepted.
6. **Reads outside the project** are blocked when the owner's checks prove that the CLI can do it [U].
   Until then, and if it cannot, the consent text says that the other files of the user may be read.
   The owner runs the isolation checks before the first real adapter is switched on.

   **Amendment (2026-12-04, issue #110).** At the owner's request, the main agent ran the isolation
   checks instead of the owner, on 2026-12-04 with codex-cli 0.167.2, in a synthetic project, with an
   empty HOME and the dedicated home `~/.local/state/ifdev-agent-team/codex-home`, where the owner
   logged in himself. `codex exec -s read-only` denied writes to the project, its `.git`, its ignored
   files and outside it, and the network of the commands; reads outside the project were allowed, and
   no setting tried (`deny_read` included) restricted them. The Codex adapter therefore declares
   `read_scope` `user_files`, and the consent text says that the other files of the user may be read.
   The checks also showed that the JSON events do not name the model (it is reported as not
   confirmed), that Codex's internal subagents cannot be switched off, that `codex login status`
   checks only the local login file, and that Codex creates its own directories in its home with
   mode 0775, so only the home itself (0700, the user's) and the names the owner could add there
   (instructions, configuration, hooks, rules, agents) are checked. The status of this record stays
   Accepted.
7. **Consent.** Default deny, matched by the main worktree path and the origin. In an unlisted project
   the user is asked once per session, and a line is added only on the user's own yes. The question
   names ignored files such as `.env`, local databases and logs. The exact line `second-ai: off` in
   the project's instructions always wins, and a session restriction wins over the file.
8. **Detection.** HEAD, branch, refs, index, stash, Git configuration and hooks, and tracked and
   untracked content are compared before and after; a difference discards the result and nothing is
   reverted. Ignored files are compared by metadata, and changes are reported by count without
   discarding, because the primary roles change caches at the same time.

   **Amendment (2026-12-04).** Tracked and untracked non-ignored files, and the Git files of this
   decision, are compared by file metadata (type and mode, size, modification and change times,
   inode), not by content, so the comparison reads no file and stays fast in large repositories.
   Any change to such a file is still detected, because every write changes the change time; in
   exchange, a file that is only touched also discards the result, and a file system with coarse
   change times (FAT, some network file systems) can miss a write made in the same tick. An ignored
   directory is one entry, and a new or changed `.gitignore` or `.gitattributes` among the ignored
   entries discards the result. The configuration and hooks of submodules and the configuration of
   linked worktrees are compared too. The status of this record stays Accepted.
9. **Answer.** Bounded JSON validated by the runtime, with control characters removed and credential
   patterns redacted. The main agent lists each problem once, checks findings raised only by the
   second AI and decides. A model mismatch discards the result; an unreported model is stated as not
   confirmed, and nothing is swapped.

   **Amendment (2026-12-05, issue #124).** The schema is closed per kind. A review's answer is
   unchanged. An architecture review's answer has exactly `completed`, `summary`, `verdict`
   (`approved`, `approved_with_reservations` or `redo`), `findings` (at most 30, each with a severity
   `critical`, `high`, `medium` or `low`, an excerpt of the proposal or null, a relative file or
   null, a title, an explanation and a suggestion), `specialized_reviewers` (at most 6, each named
   once among the six specialized reviewers, with a reason) and `open_questions` (at most 10, each
   with a reason), with the same bounds, cleaning, redaction and refusal of a record marker. Earlier
   findings (`--previous`) use the schema of their kind, up to 2 MiB for a review and 3 MiB for an
   architecture review. The result keeps `"v": 1`: it only gains the `architecture` kind, and a
   review's result is unchanged and has no verdict. No check ties the verdict to the findings. The
   status of this record stays Accepted.

   **Amendment (2026-12-05, issue #111).** A verification's answer has exactly `completed`, `summary`, `criteria`
   (exactly one entry per criterion, with a `state` `met`, `not_met`, `blocked` or `not_verifiable`,
   a `basis` `executed` or `read` and an evidence of at most 2000 characters; no check ties the state
   to the basis), `findings` (as in a review) and `suggested_tests` (at most 30, each for 1 to 50
   distinct criteria of the list, with a relative file or null, a title and a description): the
   channel for helpers, fixtures and anything else as text (owner Q4). A missing, repeated or unknown
   identifier, a key outside the schema, a record marker or an oversized answer is `bad_output`; an
   answer without findings, suggested tests and proposed tests needs `"completed": true` and a summary.
   With `Testing may write new tests` ticked, the answer also has a `tests` key (relative path,
   criteria and content; it may be empty); without it, a `tests` key is `bad_output`. Each schema has
   its own bound: 1 MiB for the other kinds, 3 MiB for a verification, a practical bound for one
   state per criterion besides the findings and the proposed tests. The result keeps `"v": 1`; it gains the `testing` kind and,
   for every kind, a `sandbox` key; a verification has no verdict. The status of this record stays
   Accepted.
10. **Tests.** The second AI never writes in the project. New test files return as data and enter only
    after the answer and the repository comparison pass, only in the project's existing test
    locations, rejected as a set on any violation, and are reviewed before anyone runs them. Testing
    runs in sequence: second AI, review of its tests, `qa`.

    **Amendment (2026-12-05, issue #111).** The verification runs once in every Testing cycle (owner Q7), only when the
    `qa` agent runs, after the reviewers have no material findings left and before the `qa` agent, which
    waits for it to return, up to the time limit; the working tree does not change until it returns. The `qa`
    agent gets its suggested tests as suggestions and the applied tests labelled as written by
    the second AI and reviewed, never its states or findings (owner Q2); the main agent compares the
    states with the `qa` agent's results per criterion afterwards and decides each divergence. With
    `Testing may write new tests` ticked, proposed tests return as answer data and
    pass a mechanical location rule only after a valid answer and an unchanged repository: new files
    of a known test naming family, next to a tracked test of the same family at the base, never
    helpers, fixtures, `conftest` or configuration, bounded in number and size and free of hidden
    characters, credential patterns and e-mail addresses outside the reserved example domains (owner
    decision of 2026-12-06). One violation refuses the whole set with a closed reason, and
    an accepted set is staged outside the repository; the second AI never writes in the project. The
    team's reviewer, an AI agent, reviews the staged files before any run and approves or rejects each,
    never editing one (owner Q6: its approval is enough; the owner sees the tests in the pull request);
    `apply` (decision 3) checks that the staged files did not change, reruns the rule against the
    current tree and writes only the approved files, never creating a directory, all or nothing. A
    staging directory that no `apply` removed is reported in a result's `leftover_staged`, apart from
    the scratch directories. The status of this record stays Accepted.
11. **Recursion.** An environment mark refuses nested calls, the empty HOME hides the file and the
    runtime, and the prompt forbids team roles, other AIs, records and publishing.
12. **Not run.** Every reason is explicit and from a closed list. "Not run" never counts as approval,
    is not a check of the `testing` rule, and COMPLETE stays possible with the notice.

    **Amendment (2026-12-05, issue #124).** The owner asked for a verdict in the review of an
    architecture proposal, so the rule that no result has an approval field becomes: no field
    approves anything. The `verdict` is the second AI's non-binding opinion, carried as data; the
    engine never branches on it and the status stays `done` or `not_run`. A `done` with `approved`,
    or with no findings, approves nothing; only the owner decides, and a "not run" never counts. The
    status of this record stays Accepted.

    **Amendment (2026-12-05, issue #111).** A state of a criterion is the second AI's opinion, as data: it never replaces
    a result or a check of the `qa` agent, `blocked` and `not_verifiable` are reported as such and are
    not failures, and a verification that did not run is a notice, like any "not run". The status of
    this record stays Accepted.
13. **Records.** No new process metrics record. The text of the skill and the always-loaded sentence
    do not mention the instrument, because the benchmark isolation refuses unknown mentions [V].

## Consequences and risks

- What the second AI reads, ignored files included, goes to its provider. Not opening secrets is by
  instruction, and an injected instruction could still make it read and send a project file.
- If reads outside the project cannot be blocked, its commands may read SSH keys, other projects and
  its own login file.
- Changes in the repository are detected after the fact; prevention depends on the CLI's sandbox [U].
  Edits by the user or a fetch during a run also discard the result.
- The authorship of the consent, the independence of the brief, the second AI's internal subagents and
  a model swap its tool does not report cannot be verified by the runtime.
- Checks that write in the project, or need tools under the user's home, are reported as blocked.
- One extra login, a new top-level directory, managed items and one always-loaded sentence (size
  measured when it is added), which benchmark conditions B and C also receive.
- Codex has no cost limit in its help [V]; only the timeout applies (configurable, 20 minutes by
  default).
- A branch that edits the runtime runs its own version, like every linked item of the toolkit.
- Since the amendment of issue #111, project code runs in the second AI's sandbox in each Testing cycle:
  it may read what the AI can read (`user_files` for Codex), and what it prints goes to the provider; an
  untrusted repository (a third party's pull request) is a reason to untick Testing. Projects allowed
  before that amendment get Testing without a new question (owner Q3). Many suites stay blocked (read-only
  project, allowlisted environment, no network); a process that leaves the AI's process group may
  survive a timeout, and the scratch directory has no disk quota. Each Testing cycle waits for the run,
  up to the time limit, and uses the account's quota. A codex CLI update may change what the `exclude`
  keys mean, so checks H9 and H10 are rerun for each new version, together with whether Codex's own process
  reads or writes the `HOME`, the `TMPDIR` or the working directory, or runs `git` there, after the first
  command; a new platform needs its own check.
- With proposed tests, the files are written by the second AI, may repeat what it read, and are committed and
  pushed with the change; the rule refuses only credential-like content and e-mail addresses outside the reserved
  domains in them, not all personal data, and the reviewer is told to reject real-looking personal data. An
  injected test file may try to fool the reviewer, and once
  approved the `qa` agent runs it with full privileges before any human sees it (owner Q6).

## Implementation

Sub-issues of #101: (1) this record and the file with `check`; (2) the engine with a synthetic adapter,
without a real AI; (3) review by Codex, after the owner's isolation checks; (4) tests by Codex. Later:
model per phase, another AI per phase (with its own decision record), Codex conducting, Cursor and
Antigravity, and metrics fields. Tests use a fake CLI only.

## Revisit when

The isolation checks fail or a CLI update changes them, plugin distribution resumes, a third adapter
arrives, a phase is to be executed by another AI, or a private file appears in a finding.
