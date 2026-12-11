# Developing the toolkit

For contributors working **on** this repository. The rules for contributions are in [CONTRIBUTING.md](../CONTRIBUTING.md) and the instructions for coding agents in [AGENTS.md](../AGENTS.md); this page is the reference they point to.

Two kinds of instruction files live here:

- [`core/instructions.md`](../core/instructions.md) is the source of the **installed** global instructions: it is generated into [`dist/claude/CLAUDE.md`](../dist/claude/CLAUDE.md) (linked to `~/.claude/CLAUDE.md`) and [`dist/codex/AGENTS.md`](../dist/codex/AGENTS.md) (linked to `~/.codex/AGENTS.md`).
- [`AGENTS.md`](../AGENTS.md) and [`CLAUDE.md`](../CLAUDE.md) at the repository root contain instructions for **developing this toolkit** and are never installed.

## Prerequisites

Everything the [installer needs](installation.md#prerequisites), plus Python 3.9+ and the development tools pinned in [`requirements-dev.txt`](../requirements-dev.txt): PyYAML (validation and tests), Ruff (Python lint), coverage.py (test coverage) and `shellcheck-py` (the ShellCheck binary, so local runs and CI use the same version). Install them with `python3 -m pip install -r requirements-dev.txt`, inside a virtual environment if your system Python is externally managed.

## Layout

Sources are tool-neutral and live in `core/`; files that only one tool needs live in `targets/<tool>/`; `dist/<tool>/` is generated from both by `scripts/build_targets.py` and committed. Never edit `dist/` by hand: after editing `core/` or `targets/`, run `python3 scripts/build_targets.py` and commit the result with the source change; `--check` reports stale, missing or extra generated files.

The text in `core/` refers to rules, skills and roles by name ("the `testing` rule", "the `web-dev` skill", "the `qa` role"); each target's adapter and agent footer say where that tool finds them (for Claude Code, `~/.claude/rules/<name>.md` and `~/.claude/skills/<name>/SKILL.md`). Agents in `core/agents/` declare `read_only: true` or `false` instead of tool lists; each target maps it to its own permissions.

Installed paths for the `claude` target (forty-nine links):

```
core/
  instructions.md                    team process; generated into dist/claude/CLAUDE.md
  rules/engineering-principles.md    -> ~/.claude/rules/engineering-principles.md
  rules/testing.md                   -> ~/.claude/rules/testing.md
  rules/git-workflow.md              -> ~/.claude/rules/git-workflow.md
  agents/<role>.md                   neutral role definitions (name, description, read_only); generated into dist/claude/agents/
                                        (dev and architect also set review_description and review_skill: their
                                        reviewers, dev-reviewer and architect-reviewer, have no source of their own)
  reviewers/review.md                the review part of every generated reviewer (How to work, Limits, Output)
  skills/work-session/               -> ~/.claude/skills/work-session (with references/)
  skills/verify-changes/             -> ~/.claude/skills/verify-changes (with references/)
  skills/flutter-dev/                -> ~/.claude/skills/flutter-dev (Flutter stack guidance)
  skills/web-dev/                    -> ~/.claude/skills/web-dev (web front-end stack guidance)
  skills/supabase-dev/               -> ~/.claude/skills/supabase-dev (Supabase stack guidance)
  skills/java-spring-dev/            -> ~/.claude/skills/java-spring-dev (Java and Spring Boot stack guidance)
  skills/safe-refactor/              -> ~/.claude/skills/safe-refactor (refactoring without behavior change)
  skills/e2e-testing/                -> ~/.claude/skills/e2e-testing (acceptance and end-to-end tests)
  skills/process-metrics/            -> ~/.claude/skills/process-metrics (with references/; process records on the issue)
  skills/second-ai/                  -> ~/.claude/skills/second-ai (flow of the second validation by another AI)
  skills/delivery/                   -> ~/.claude/skills/delivery (the Dev's delivery invocation; hidden, agents/openai.yaml)
  skills/<role skill>/               -> ~/.claude/skills/<role skill> (the fifteen hidden skills of the roles' knowledge,
                                        each with agents/openai.yaml and no references/: change-review, secure-code-review,
                                        privacy-review, db-review, api-review, performance-review, ux-review,
                                        architecture-review, design-review, product-metrics, visual-identity, devops,
                                        tech-writing, debugging, discovery)
settings/                            -> ~/.local/share/ifdev-agent-team/settings (reads and checks the toolkit settings file,
                                        decision record 0009; shared with codex; see docs/second-ai.md)
second-ai/                           -> ~/.local/share/ifdev-agent-team/second-ai (runtime of the second validation: check, which is
                                        the one of settings/, plan and run, with the sa_*.py engine; an AI's adapter is
                                        sa_adapter_<ai>.py, only sa_adapter_codex.py; decision record 0008; shared with codex)
config.example.md                    defaults copied by install.sh to ~/.config/ifdev-agent-team/config.md when it is absent
                                        (never a link, never overwritten or removed)
targets/
  claude/adapter.md                  Claude-specific note placed first in dist/claude/CLAUDE.md
  claude/agent-footer.md             Claude-specific note appended to every generated agent
  <tool>/agents/<role>.md            optional addendum appended to that writer role's generated agent, before the footer
                                        (dev: following the pull request's checks and the autofix line); never reaches a
                                        paired reviewer
  claude/hooks/agent-notify-hook.sh  -> ~/.claude/hooks/agent-notify-hook.sh (Stop/StopFailure/Notification adapter)
  codex/notify/agent-notify-codex.sh -> ~/.codex/notify/agent-notify-codex.sh (opt-in native `notify` adapter)
dist/                                generated by scripts/build_targets.py, committed, never edited
  claude/CLAUDE.md                   -> ~/.claude/CLAUDE.md
  claude/agents/<role>.md            -> ~/.claude/agents/<role>.md (one per role, fourteen: po, metrics-analyst,
                                        analyst, architect, architect-reviewer, ux, designer, debugger, dev,
                                        dev-reviewer, devops, tech-writer, ux-reviewer, qa; architect-reviewer and
                                        dev-reviewer are generated from their role and core/reviewers/review.md, and
                                        the seven they replaced are retired items)
claude/, codex/                      compatibility links to the paths above, kept for one release (see CHANGELOG)
scripts/
  install.sh, uninstall.sh           link / unlink (or copy / remove) each target's items and merge/remove Claude hooks
  status.sh                          read-only report of the version and of each installed item and hook
  build_targets.py                   generates dist/ from core/ and targets/ (--check reports stale files)
  lib/common.sh                      managed, moved and retired item lists and shared safety helpers
  lib/claude_hooks.py                safe structured merge of the notification hooks into ~/.claude/settings.json
  lib/seed_settings.py               creates ~/.config/ifdev-agent-team/config.md from config.example.md, only when absent
  agent-notify.sh                    -> ~/.claude/hooks/agent-notify.sh (shared cross-agent notifier)
  validate.sh, validate.py           static repository validation
  fast_tests.sh                      runs the fast test tier listed in tests/tiers.txt (see Test tiers)
  context_budget.py                  estimate of the context loaded in every session and of the skills' name + description bytes (needs the dev dependency)
benchmark/                           benchmark harness of ADR 0001 (not installed; see benchmark/README.md)
process-metrics/                     extractor of process-metrics v1 records and local transcripts into CSV files, and the monthly report
                                     of those files in English and Portuguese (not installed; imports the shared modules of ADR 0007
                                     from benchmark/; see docs/process-metrics.md)
docs/                                guides, decision records and project templates
tests/                               isolated automated tests (Python unittest); tiers.txt classifies each module as fast or full
requirements-dev.txt                 pinned development tools: PyYAML, Ruff, coverage.py, shellcheck-py
.shellcheckrc, ruff.toml, .coveragerc  ShellCheck, Ruff and coverage configuration
sonar-project.properties             SonarQube Cloud analysis settings
.github/workflows/validate.yml       CI: lint, validator and fast tests on pull requests, lint on main, and the full
                                     suite with coverage and SonarQube Cloud weekly or on demand
```

Installed paths for the `codex` target (thirty-one links and fourteen copies; the notify adapter and the `settings` and `second-ai` runtimes are shared with `claude`):

```
dist/codex/AGENTS.md                 -> ~/.codex/AGENTS.md (Codex adapter + core/instructions.md + the three rules)
dist/codex/agents/<role>.toml        => ~/.codex/agents/<role>.toml (copied, not linked: Codex does not load a
                                        symlinked agent; one per role, fourteen; checksums in ~/.ifdev-ai-tools/copies)
core/skills/<name>/                  -> ~/.agents/skills/<name> (the twenty-six skills; work-session, delivery and the fifteen role skills have agents/openai.yaml)
scripts/agent-notify.sh              -> ~/.codex/notify/agent-notify.sh (shared notifier)
targets/codex/notify/agent-notify-codex.sh -> ~/.codex/notify/agent-notify-codex.sh (shared with claude)
settings/                            -> ~/.local/share/ifdev-agent-team/settings (shared with claude)
second-ai/                           -> ~/.local/share/ifdev-agent-team/second-ai (shared with claude)
targets/codex/adapter.md, agent-footer.md  Codex-specific notes placed first in AGENTS.md and appended to every agent
```

The authoritative list is `MANAGED_ITEMS` in `scripts/lib/common.sh` (source, destination and owning targets); moved and retired paths are in `MOVED_ITEMS` and `RETIRED_ITEMS`.

## Adding content

- **Rule:** add `core/rules/<name>.md`, reference it from `core/instructions.md` when it should always apply, add it to `MANAGED_ITEMS` in `scripts/lib/common.sh` and to `REQUIRED_FILES` in `scripts/validate.py`, and extend the tests that enumerate managed links.
- **Skill:** add `core/skills/<name>/SKILL.md` with `name: <name>` and a `description` in the frontmatter; register the directory as above. Link the skill directory, never the whole `skills/` directory. Phase-specific procedures may go in `references/*.md` inside the skill directory (plain Markdown, no frontmatter), linked from `SKILL.md`; add mandatory ones to `REQUIRED_FILES`. They are installed with the directory link and checked like any other content.
- **Agent:** add `core/agents/<name>.md` with `name`, `description` and `read_only: true` or `false` (and, for a role with a generated `<name>-reviewer`, `review_description` and `review_skill`, the paired layout and an entry in `PAIRED_REVIEWERS`), run `python3 scripts/build_targets.py` and register the generated `dist/claude/agents/<name>.md` and `dist/codex/agents/<name>.toml` as above. Target-specific text for one writer role goes in `targets/<tool>/agents/<name>.md` (never for a read-only role or a reviewer), and extra Claude tools for one writer role in `CLAUDE_EXTRA_TOOLS` of `scripts/build_targets.py`; the validator refuses either for a read-only role or a reviewer.
- Keep content general: no product names, business domains, stack-specific business rules or machine paths. Those belong in each project's own instructions.
- Adding, moving or retiring a managed item also adds an **Upgrade** note to `CHANGELOG.md` (rerun the installer).

## Validation and tests

```bash
python3 -m pip install -r requirements-dev.txt   # once; pinned development tools
git ls-files -z '*.sh' | xargs -0 shellcheck    # shell lint (.shellcheckrc)
ruff check scripts tests benchmark process-metrics second-ai settings   # Python lint (ruff.toml)
for script in scripts/*.sh scripts/lib/*.sh; do bash -n "$script"; done
python3 scripts/build_targets.py --check
./scripts/validate.sh
python3 -m unittest discover -s tests -v
```

### Test tiers

The tests are split in two tiers, listed in [`tests/tiers.txt`](../tests/tiers.txt) as one `<tier> <module>` line per `tests/test*.py` module (the pattern of `unittest discover`):

- **fast:** chosen by the time each module took in a CI run: the modules that take seconds there (unit tests of `scripts/build_targets.py`, `second-ai/`, `process-metrics/`, `settings/` and `benchmark/`, and the shorter acceptance checks). Run them with `bash scripts/fast_tests.sh` (arguments go to `unittest`, for example `-v`). Their golden tests compare with earlier commits and `origin/main` and skip in a shallow clone, so CI checks out the full history for them too.
- **full:** everything else, run only by the full suite (`python3 -m unittest discover -s tests -v`, which also runs the fast tier): the modules that take long on CI, such as those that copy the repository into fixtures many times (`test_validate`, `test_codex_target`), install into a temporary `HOME` in most tests (`test_install`, `test_settings_install`, `test_status`, `test_upgrade_acceptance`) or run long subprocess-based acceptance scenarios, and the unit modules that are slow on CI (`test_process_metrics_report`, `test_benchmark_isolate`, `test_benchmark_runner`).

`tests/test_test_tiers.py` fails while a module is missing from `tests/tiers.txt` or listed twice, so classify every new module: `fast` when its time on CI keeps the fast tier within the pull request's target of about 3 to 5 minutes for the whole workflow; when in doubt, `full`. The full suite, run locally in a clean clone by each task's QA, is the gate of every task; CI runs only the fast tier on pull requests.

CI (`.github/workflows/validate.yml`) runs by event:

| Event | Jobs |
|---|---|
| `pull_request` | `checks`: ShellCheck, Ruff, Bash syntax, the validator and the fast tier, without coverage (full Git history, 15-minute timeout). A new push to the pull request cancels its previous run. |
| `push` to `main` | `checks` with only ShellCheck and Ruff. |
| `schedule` (Mondays 04:23 UTC) and `workflow_dispatch` | `full`: Bash syntax, the validator and the full suite with coverage, uploading `coverage.xml` as a one-day artifact (60-minute timeout, full Git history); then, for `main` only, `sonar`, the SonarQube Cloud analysis of the sources with that report. |

The full workflow spends about 35 to 45 runner minutes, so start it by hand only when the repository owner wants to spend them (for example before a release): `gh workflow run validate.yml --ref main`, then `gh run watch` to follow it. GitHub disables the schedule of a public repository's workflow after 60 days without repository activity; if that happens, enable the workflow again in the **Actions** tab.

Run the tests with coverage, as the full workflow does, with:

```bash
coverage erase                                  # drop the data of earlier runs
coverage run -m unittest discover -s tests -v   # same tests and skips as the plain run
coverage combine                                # merge the data of measured subprocesses
coverage report                                 # coverage xml -o coverage.xml for Sonar's format
```

Lint and coverage notes:

- **ShellCheck** checks every tracked `*.sh` file. `.shellcheckrc` only lets it follow `source` directives relative to the sourcing script. Intentional exceptions are inline `# shellcheck disable=SCxxxx` comments with their reason (for example `~/` in messages is display text, not a path to expand). Fixes must keep the scripts Bash 3.2 compatible.
- **Ruff** runs `ruff check` with the rules in `ruff.toml` (pycodestyle errors, Pyflakes, import order, bugbear and pyupgrade for Python 3.9). Line length (E501) and `ruff format` are not enforced: the formatter would rewrap most files.
- **Coverage** (`.coveragerc`) measures `scripts/`, `benchmark/`, `process-metrics/`, `second-ai/` and `settings/` with branch coverage and repository-relative paths. It also measures the Python scripts that the tests start as subprocesses (`patch = subprocess`): those inheriting the environment directly, and those started with a minimal environment (`PATH` and `HOME`), which receive only coverage's own `COVERAGE_PROCESS_CONFIG` through `coverage_env()` in `tests/subprocess_coverage.py`, and only under `coverage run`, so a plain test run is unchanged. The validator and installer tests run copies of `scripts/` in temporary fixtures; `[paths]` maps those copies back to `scripts/` when the data is combined. The upgrade tests' clones of other commits and the shell scripts are not measured. No minimum percentage is enforced yet.

### Bash 3.2 and macOS

CI runs only on Linux (`ubuntu-latest`), with a current Bash and GNU utilities, so the Bash 3.2 compatibility of the scripts, the BSD utilities of macOS and its `shasum` (the scripts try `shasum` before `sha256sum`) are not exercised there. Verify them by hand on a Mac before merging a change to `scripts/` that touches the Codex agent copies or their checksums, and say so in the pull request. The tests start the scripts with the first `bash` on `PATH`, so put the system Bash 3.2 first:

```bash
/bin/bash --version | head -n 1                 # GNU bash, version 3.2.x
command -v shasum                               # /usr/bin/shasum
bash32=$(mktemp -d) && ln -s /bin/bash "$bash32/bash"
PATH="$bash32:$PATH" python3 -m unittest discover -s tests -p 'test_codex_target.py' -v   # copies and checksums
PATH="$bash32:$PATH" python3 -m unittest discover -s tests -v                             # the whole suite
```

### SonarQube Cloud

The `sonar` job runs only after the `full` job, so only on the weekly schedule and on manual runs, never on pull requests or pushes to `main`, and only for `main`: a manual run started on another branch runs the full suite but skips `sonar`, so the token never reaches that branch's code. It runs its steps only when the `SONAR_TOKEN` secret exists, so forks and repositories without the secret skip the analysis and stay green. It runs in its own job, after `full`, so the token never shares a runner with the repository's tests and scripts: it only checks out the sources, downloads the coverage report and runs the scanner. `sonar-project.properties` holds the organization and project keys, the analyzed directories (`scripts`, `targets`, `benchmark`, `process-metrics`, `second-ai`, tests in `tests`) and the coverage report path. One-time setup by the repository owner:

1. Sign in at [sonarcloud.io](https://sonarcloud.io) with GitHub, import the repository into the `ifdevtecnologia` organization and check that the organization and project keys it shows match `sonar-project.properties` (fix the file if they differ).
2. In the project's **Administration → Analysis Method**, turn off **Automatic Analysis** before adding the secret: CI analysis and automatic analysis cannot both run, and the CI step fails while automatic analysis is on.
3. Create the lowest-privilege token available: an organization- or project-scoped analysis token when your plan offers one, otherwise a token of a dedicated account that has only the **Execute Analysis** permission on this project (not a personal token of an administrator). Give it an expiry date, add it as the repository secret `SONAR_TOKEN` (**Settings → Secrets and variables → Actions**) and rotate it before it expires or whenever it may have leaked. Never commit it or paste it into files or logs.
4. Start the full workflow once (`gh workflow run validate.yml --ref main`) and check that the analysis and coverage appear in SonarQube Cloud.

`validate.sh` is a bounded static lint. It checks:

- the required file tree and the executable bit of `scripts/install.sh`, `scripts/uninstall.sh`, `scripts/status.sh`, `scripts/validate.sh` and `scripts/agent-notify.sh` (in the working tree and in the Git index);
- skill and agent frontmatter, parsed as real YAML with PyYAML's safe loader (no arbitrary object construction): it must be a mapping without duplicate keys, with non-empty string `name` (matching the directory/file) and `description`, and no duplicate names. Definitions are taken from the full file inventory, so a missing, unreadable or unsafe (for example symlinked) `SKILL.md` or agent file fails;
- broken local Markdown links and references to installed files, resolved through the destinations in `MANAGED_ITEMS` (`~/.claude/rules/testing.md` is mapped to `core/rules/testing.md`, `~/.claude/CLAUDE.md` to `dist/claude/CLAUDE.md`, `~/.agents/skills/web-dev/` to `core/skills/web-dev/`);
- that `dist/` matches what `scripts/build_targets.py` generates now (no stale, missing or extra file), that each neutral agent in `core/agents/` declares a boolean `read_only` and no tool-specific keys (`tools`, `disallowedTools`, `readonly`, `permissionMode`, `hooks`, `mcpServers`), that the read-only roles stay read-only in `core/` and in the generated Claude agents, whose frontmatter holds only `name`, `description`, `tools` and `disallowedTools`, that each generated Codex agent starts with its generated-file comment and (with Python 3.11+ `tomllib`) holds exactly `name`, `description` and `developer_instructions` matching its source, with the read-only notice for read-only roles, that a skill with `disable-model-invocation: true` has `agents/openai.yaml` with `policy.allow_implicit_invocation: false` (and only then), and that the only symlinks in the repository are the listed compatibility links in `claude/` and `codex/`, each with its exact target;
- that the definition of each role another AI may run (`sa_roles.ROLES` of the engine) loads as a role run loads it: the engine's own `sa_roles.load`, loaded from the validator's checkout leaving `sys.path` as it was, runs over the inventoried `core/` files, so a cited skill that is missing, still holds a leftover once neutralized, is over 256 KiB or has an entry named `references` (of any type), or more than 1 MiB in total, is reported with the engine's reason; and that a skill of `core/skills/` named in backticks in that definition appears only as "the `<name>` skill", the only form a role run sends (decision record 0011);
- hardcoded machine-specific home paths and accidental product/domain terms;
- tool-specific text in `core/`: tool home paths (`~/.claude/`, `~/.codex/`, `~/.cursor/`), the `$ARGUMENTS` placeholder, "Skill tool" or "Agent tool" and old toolkit source paths such as `claude/rules/` (tool details go in `targets/<tool>/`);
- sensitive paths in the Git index (reported by path only, even when ignored or deleted from the working tree), credential-like patterns in safe files (reported without the value), symlinks escaping the repository and files below a symlinked parent directory (reported, never read);
- unsafe prescriptions (permission or hook bypasses, destructive commands, privileged execution, protected-branch bypasses) that appear without a prohibition in the same sentence;
- obsolete delivery instructions in the installed `core/`, `targets/` and `dist/` content that contradict `core/rules/git-workflow.md`: requiring approval for every commit, or forbidding pushes even when delivery is authorized. Narrower restrictions are not reported: conditional wording (such as "without authorization" or "unless"), explicit user restrictions and prohibitions limited to force pushes or default/protected branches;
- role addenda (`targets/<tool>/agents/<role>.md`) and extra Claude tools (`CLAUDE_EXTRA_TOOLS`) only for a team role that is neither read-only nor a reviewer, and no tool beyond `Read`, `Glob`, `Grep` and `Bash` in a read-only Claude agent;
- review pairs (decision record 0011, decisions 4 and 5): a source in `core/agents/` that sets `review_description` sets `review_skill` too, as a skill name of `core/skills/` on its own line (plain or quoted, never a block scalar), and has the paired layout (H1, a single identity paragraph without a mode or the estimation pointer, then exactly `## Knowledge`, `## How to work`, `## Limits` and `## Output`); its `<role>-reviewer` has no source of its own and is listed in `PAIRED_REVIEWERS` of `scripts/validate.py` (source roles, required in `core/agents/`, are `SOURCE_ROLES`; generated roles, required and managed in both targets, are `GENERATED_ROLES`); `core/reviewers/review.md` has exactly `## How to work`, `## Limits` and `## Output`, `{review_skill}` once and names the process-metrics instrument only in its estimation pointer, once; the generated reviewer is read-only in both targets, its Codex comment names both sources and its description is the role's `review_description`; and no generated agent keeps a `review_*` key. No source sets a pair yet, so `core/reviewers/` does not exist;
- the process-metrics instrument named in no skill other than its own, in no role addendum and in no file of `core/reviewers/` other than the review part (whose estimation pointer is checked above), so the benchmark isolation finds every mention it removes;
- consistency of the commit emoji/type convention;
- `MANAGED_ITEMS` in `scripts/lib/common.sh`: every source exists, destinations are unique, owning targets are listed in `AVAILABLE_TARGETS` and none replaces `~/.codex/config.toml`; `MOVED_ITEMS` map a managed destination from an old source that survives only through a compatibility link; `RETIRED_ITEMS` sources have no tracked or untracked, non-ignored content left (Git-ignored leftovers such as `__pycache__/` do not count) and their destinations do not collide with a managed one; a destination may repeat in `RETIRED_ITEMS` with different old sources (install.sh and uninstall.sh plan it as one path), but an identical entry may not;
- Bash syntax of every `*.sh` file.

The file inventory comes from `git ls-files --cached --others --exclude-standard`, so it works on a fresh clone and on an uncommitted working tree. Paths that look like secrets are classified by name before anything is opened, checking every path component (so a matching directory covers everything below it): `.env*`, `credential*`, `secret*` and `token*` (also dot-prefixed, such as `.credentials.json`), `auth` and `auth.*` (such as `auth.json`, `auth.yaml`), private keys and key stores (`id_rsa*`, `id_ed25519*`, `*.pem`, `*.key`, `*.p12`, `*.pfx`, `*.ppk`, `*.jks`, `*.keystore`), credential files (`.netrc`, `.git-credentials`, `.pypirc`, `.npmrc`) and cloud/tool credential directories (`.aws`, `.azure`, `.gcloud`, `.kube`, `.docker`, `.oci`, `.ssh`, `.gnupg`, `.config/gcloud`, `.config/gh`). They are never read, hashed or copied, and their index content is never inspected; untracked ones are left untouched.

**Limitations:** the checks are heuristics. The unsafe-prescription and obsolete-delivery checks are sentence-based pattern matches, not semantic analysis: they can miss cleverly phrased instructions or accept a qualifier word used out of context. The credential scan covers common token formats only, and the sensitive-name list can flag harmless names. Passing validation is not a substitute for human semantic and security review.

The tests run the real scripts in subprocesses with a temporary `HOME` and temporary repositories; they never touch your actual home directory.

## Context efficiency

Principle: **load the minimum context required to safely complete the current task.** Safety, testing and Git obligations are never traded for fewer tokens; what changes is when and how much content is read.

### What loads when

According to the official Claude Code documentation ([How Claude remembers your project](https://code.claude.com/docs/en/memory), including [path-specific rules](https://code.claude.com/docs/en/memory#path-specific-rules)):

- `~/.claude/CLAUDE.md` and the `CLAUDE.md` files in the working directory and its ancestor directories load in full at session start, and `@path` imports inside them are expanded eagerly.
- `CLAUDE.md` files in subdirectories below the working directory load on demand, when Claude reads files in those subdirectories.
- Rules in `.claude/rules/` and `~/.claude/rules/` without a `paths` frontmatter field load every session.
- Rules with a `paths` field (a YAML list of glob patterns) load when Claude reads matching files.
- An ordinary Markdown link is not an import; the linked file is read only when opened.

So `core/instructions.md` and the three global rules are **always loaded** (for Codex, all of them are inside `~/.codex/AGENTS.md`); they stay concise and canonical, and installing them does not make them lazy. Skills keep purpose, boundaries, the core workflow and stop/report requirements in `SKILL.md` and move phase-specific procedures to `references/` files reached through ordinary links:

| Entrypoint | Read only when needed |
| --- | --- |
| `core/skills/verify-changes/SKILL.md` | `references/commit-messages.md` (when commit messages are proposed) |
| `core/skills/work-session/SKILL.md` | `references/commit-proposal.md` (when delivery is not authorized) |
| `core/skills/process-metrics/SKILL.md` | `references/records-v1.md` (before writing or checking a record), `references/findings.md` (when findings are reported or checked), `references/estimation.md` (in the estimation step) |

A reference is binding once its phase starts. Reference directories ride on the existing skill directory links, so adding references does not change the managed paths.

Moving skill procedures to `references/` shortened the skill entrypoints; no byte or token saving is claimed for it. For the always-loaded files, use the measured baseline below.

### Always-loaded context baseline

`python3 scripts/context_budget.py` (needs the pinned dev dependency) lists, per target, the files loaded in every session: for `claude`, the generated `dist/claude/CLAUDE.md` and each Markdown file under `core/rules/` (searched recursively) without a non-empty `paths` frontmatter key (rules with `paths` patterns are listed as on demand and not counted); for `codex`, the whole generated `dist/codex/AGENTS.md`, which already holds the rules; then the skills' `name` + `description` bytes, listed and hidden. Tokens are **estimated** as `ceil(bytes / 4)`, a rough average for English Markdown, not a tokenizer count; the real number depends on the model's tokenizer.

Baseline at commit `37d2897` (estimate), on main, before the retirement of the reviewer family of #157:

`claude` target:

| File | Bytes | ~Tokens |
| --- | ---: | ---: |
| `dist/claude/CLAUDE.md` | 17271 | 4318 |
| `core/rules/engineering-principles.md` | 7263 | 1816 |
| `core/rules/git-workflow.md` | 10831 | 2708 |
| `core/rules/testing.md` | 7494 | 1874 |
| **Total** | **42859** | **10715** |

`codex` target:

| File | Bytes | ~Tokens |
| --- | ---: | ---: |
| `dist/codex/AGENTS.md` | 42851 | 10713 |
| **Total** | **42851** | **10713** |

Installed skills, `name` + `description` (both targets):

| Skills | Bytes | ~Tokens |
| --- | ---: | ---: |
| listed (9) | 4294 | 1074 |
| hidden (16) | 4753 | 1189 |
| **total (25)** | **9047** | **2262** |

The script also sums the `name` and `description` of every skill in `core/skills/`, which both targets install: a listed skill's pair is what a tool shows the model in every session, while a hidden skill (`disable-model-invocation: true`) is not listed and its role reads it by path. Hidden role skills therefore add to the total but not to the listed bytes.

No rule is on demand yet. Compare against this baseline before claiming a context saving. The baseline is checked by `tests/test_context_budget_acceptance.py`: adding a rule, giving one `paths` or adding a target changes the always-loaded files and needs a new baseline here, and the skills table is compared with the script at the same commit.

### Scoped project rules

Path scoping belongs in each **project's** rules, since global files cannot know a project's layout; see [Path-scoped rules](customization.md#path-scoped-rules-claude-code) in the customization guide.

### Tests, sessions and output

- [`core/rules/testing.md`](../core/rules/testing.md) classifies impact (documentation, web, database, mobile, contracts and consumers, cross-stack) and gives each check an applicability status (APPLICABLE, NOT APPLICABLE, SKIPPED WITH JUSTIFICATION, BLOCKED) separate from its result. Clearly irrelevant checks do not reduce COMPLETE to PARTIAL; relevant uncertainty does. Mandatory checks and behavior coverage stay mandatory.
- Start a fresh session for each meaningful task; durable knowledge belongs in the repository (instructions, rules, docs), not in long conversation history.
- Allocate checks by phase as in `testing.md`: the implementer runs impacted checks each cycle, the independent reviewer runs targeted checks on intermediate reviews and the complete final gate once ready. Reuse a passed result only within the same run on unchanged inputs.
- Inspect Git metadata (`status`, `--stat`, `--name-status`, staged and unstaged) before reading selected diffs; read every relevant safe new file, and lockfiles, generated files and snapshots only as far as needed.
- Keep durable full logs on disk in a safe directory outside the repository, never containing secrets; the context gets command, working directory, exit status, a short summary and optionally the duration, with failure excerpts expanded as needed.
- Within one run, CLI help/versions, discovered instructions, the repository root, the base branch and project commands may be reused; invalidate them when their source changes. Never keep a persistent cache of permissions, credentials or safety decisions.

## Commits and delivery

Commits follow the emoji Conventional Commits convention and the branch and pull request flow in [core/rules/git-workflow.md](../core/rules/git-workflow.md). Contribution rules are in [CONTRIBUTING.md](../CONTRIBUTING.md).

GitHub CLI authentication is a one-time human step outside the agent: run `gh auth login` in your own terminal and confirm with `gh auth status`. Agents use the existing authentication and never run the login themselves or read its token.
