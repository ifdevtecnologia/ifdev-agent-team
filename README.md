# ifdev-agent-team

An agent team (process, rules, roles and skills) for coding agents: Claude Code and OpenAI Codex.

One reviewed, versioned set of **global** defaults: a delivery process (Analyze → Plan → Implement → Test → Review → Document), engineering, testing and Git rules, twenty-one senior agents from product owner to QA, and general-purpose and stack skills. The installer links them into your home directory, so every machine and every tool uses the same content. Each project keeps its own instructions on top.

🧩 process · 📏 rules · 👥 roles · 🧰 skills · 🔔 notifications · 🔒 safe, idempotent install

## ✨ What you get

- 🧭 **A team process**: who runs when, from requirements to a pull request a human merges ([`core/instructions.md`](core/instructions.md)).
- 📏 **Three rules**, defined once: [engineering principles](core/rules/engineering-principles.md), [testing](core/rules/testing.md) and the [Git workflow](core/rules/git-workflow.md).
- 👥 **Twenty-one agents**, each started in a fresh context, read-only where it should be ([`core/agents/`](core/agents/)); the reviewers of the `dev` and the `architect` are generated from their role, with the same knowledge.
- 🧰 **Twenty-five skills**: local verification, work sessions, safe refactoring, end-to-end tests, process metrics, the second validation and stack guidance, plus hidden skills that hold the Dev's delivery and each role's review checklists and knowledge.
- 🔔 **Notifications** when an agent finishes, is blocked or needs you.
- 🔒 **A safe installer**: symlinks instead of copies (except the Codex custom agents, which Codex only loads as regular files), backups instead of deletion, a dry run, no elevated privileges.

## 🧭 How the team works

The main agent only orchestrates: it takes blocking questions to you, starts every role and verifies their claims; it changes no file itself. Dashed arrows lead to roles that run only when their criterion applies.

```mermaid
flowchart TD
    request([Request])
    po["po / metrics-analyst"]
    analyst[analyst]
    design["architect / ux / designer"]
    archreview[architect-reviewer]
    debugger[debugger]
    dev["dev (or devops)"]
    writer[tech-writer]
    reviewer["dev-reviewer (change-review)"]
    specialized["one dev-reviewer run per review skill: secure-code-review, api-review, privacy-review, db-review, performance-review; ux-reviewer for interfaces"]
    qa[qa]
    pr["dev delivery: pull request and its checks"]
    merge(["Human review and merge"])

    request -.->|"stories, backlog, metrics"| po
    po -.-> analyst
    request -.->|"needs requirements"| analyst
    analyst -.->|"needs a decision or screens"| design
    design -.->|"whenever the architect runs"| archreview
    archreview -.->|"material findings"| design
    request -.->|"unknown cause"| debugger
    request --> dev
    analyst -.-> dev
    design -.-> dev
    debugger -.-> dev
    dev -.->|"more than a changelog entry"| writer
    dev --> reviewer
    writer -.-> reviewer
    reviewer -.->|"diff meets their trigger"| specialized
    reviewer --> qa
    specialized -.-> qa
    qa --> pr
    pr --> merge
```

Documentation-only or trivial changes stop at the Reviewer. The full criteria are in [`core/instructions.md`](core/instructions.md#team-analyst--dev--reviewer--qa); [docs/team.md](docs/team.md) explains every role.

## 👥 Roles

✍️ writes files · 👁️ read-only

| | Role | What it does | Access |
|---|---|---|---|
| 🎯 | [`po`](core/agents/po.md) | Epics, user stories, prioritized backlog, release cut | ✍️ product files only |
| 📊 | [`metrics-analyst`](core/agents/metrics-analyst.md) | Success metrics, tracking plans, experiments | ✍️ analytics documents only |
| 🔍 | [`analyst`](core/agents/analyst.md) | Requirements with numbered, testable acceptance criteria | 👁️ |
| 🏛️ | [`architect`](core/agents/architect.md) | Options, decision record draft, contracts, slicing | 👁️ |
| 🧐 | [`architect-reviewer`](dist/claude/agents/architect-reviewer.md) | Independent review of the architect's proposal, with a verdict, generated from the `architect` | 👁️ |
| 🧐 | [`architecture-reviewer`](core/agents/architecture-reviewer.md) | Replaced by the `architect-reviewer` with the `architecture-review` skill; kept installed until a later change retires it | 👁️ |
| 🧭 | [`ux`](core/agents/ux.md) | Flows, screen states, copy, prototypes | ✍️ design files only |
| 🎨 | [`designer`](core/agents/designer.md) | Logos, visual identity, brand assets | ✍️ design files only |
| 🐞 | [`debugger`](core/agents/debugger.md) | Reproduces a bug and finds the root cause | 👁️ |
| 💻 | [`dev`](core/agents/dev.md) | Implements the change with its tests; delivers it and follows its checks | ✍️ |
| ⚙️ | [`devops`](core/agents/devops.md) | CI/CD, infrastructure, observability; verifies locally only | ✍️ |
| 📝 | [`tech-writer`](core/agents/tech-writer.md) | Guides, references, runbooks, release notes | ✍️ documentation only |
| ✅ | [`dev-reviewer`](dist/claude/agents/dev-reviewer.md) | Independent review of every diff, generated from the `dev`, and one run per review skill the diff meets; also QA's tests | 👁️ |
| ✅ | [`reviewer`](core/agents/reviewer.md) | Replaced by the `dev-reviewer` with the `change-review` skill; kept installed until a later change retires it | 👁️ |
| 🖥️ | [`ux-reviewer`](core/agents/ux-reviewer.md) | Interface states, accessibility, copy | 👁️ |
| 🛡️ | [`security-reviewer`](core/agents/security-reviewer.md) | Replaced by the `dev-reviewer` with the `secure-code-review` skill; kept installed until a later change retires it | 👁️ |
| 🔌 | [`api-reviewer`](core/agents/api-reviewer.md) | Replaced by the `dev-reviewer` with the `api-review` skill; kept installed until a later change retires it | 👁️ |
| 🔐 | [`privacy-reviewer`](core/agents/privacy-reviewer.md) | Replaced by the `dev-reviewer` with the `privacy-review` skill; kept installed until a later change retires it | 👁️ |
| 🗄️ | [`db-reviewer`](core/agents/db-reviewer.md) | Replaced by the `dev-reviewer` with the `db-review` skill; kept installed until a later change retires it | 👁️ |
| ⚡ | [`performance-reviewer`](core/agents/performance-reviewer.md) | Replaced by the `dev-reviewer` with the `performance-review` skill; kept installed until a later change retires it | 👁️ |
| 🧪 | [`qa`](core/agents/qa.md) | Verifies against the criteria, writes acceptance tests | ✍️ test files only |

Only the `dev` commits, pushes and opens the pull request, in a separate delivery invocation after review and QA, and follows the pull request's checks with trivial fixes only, as the [Git workflow](core/rules/git-workflow.md) and the [`delivery`](core/skills/delivery/SKILL.md) skill describe. No role deploys.

## 🧰 Skills

| Skill | Use |
|---|---|
| [`verify-changes`](core/skills/verify-changes/SKILL.md) | Pick and run the local checks for the current change |
| [`work-session`](core/skills/work-session/SKILL.md) | A bounded work session with a plan and a resume report |
| [`safe-refactor`](core/skills/safe-refactor/SKILL.md) | Refactor without changing behavior |
| [`e2e-testing`](core/skills/e2e-testing/SKILL.md) | Acceptance and end-to-end tests from acceptance criteria |
| [`process-metrics`](core/skills/process-metrics/SKILL.md) | Process records for the task's issue, in the mode each project chooses ([on, local or off](docs/process-metrics.md)) |
| [`second-ai`](core/skills/second-ai/SKILL.md) | Second review of the change by another AI, where your [toolkit settings](docs/second-ai.md) and the project allow it |
| [`delivery`](core/skills/delivery/SKILL.md) | The Dev's delivery invocation: commits, pull request and its checks (read by the `dev`, never invoked on its own) |
| [`change-review`](core/skills/change-review/SKILL.md), [`secure-code-review`](core/skills/secure-code-review/SKILL.md), [`privacy-review`](core/skills/privacy-review/SKILL.md), [`db-review`](core/skills/db-review/SKILL.md), [`api-review`](core/skills/api-review/SKILL.md), [`performance-review`](core/skills/performance-review/SKILL.md), [`ux-review`](core/skills/ux-review/SKILL.md), [`architecture-review`](core/skills/architecture-review/SKILL.md), [`design-review`](core/skills/design-review/SKILL.md) | Review checklists, triggers and findings, read by the `dev-reviewer` (one run each), the `architect-reviewer` and the `ux-reviewer`, never invoked on their own |
| [`product-metrics`](core/skills/product-metrics/SKILL.md), [`visual-identity`](core/skills/visual-identity/SKILL.md), [`devops`](core/skills/devops/SKILL.md), [`tech-writing`](core/skills/tech-writing/SKILL.md), [`debugging`](core/skills/debugging/SKILL.md) | Role knowledge read by the agents that cite it, never invoked on its own |
| [`web-dev`](core/skills/web-dev/SKILL.md), [`flutter-dev`](core/skills/flutter-dev/SKILL.md), [`supabase-dev`](core/skills/supabase-dev/SKILL.md), [`java-spring-dev`](core/skills/java-spring-dev/SKILL.md) | Stack guidance, read only when a change touches that stack |

## 🔌 Supported tools

| | Claude Code (`--target claude`) | OpenAI Codex (`--target codex`) |
|---|---|---|
| Roles run as | ✅ subagents of the same name | ✅ custom agents started with `spawn_agent` and `fork_turns: "none"` |
| Read-only roles | ✅ enforced (edit tools blocked) | ⚠️ by instruction only; any edit is reported |
| Skills | ✅ `~/.claude/skills/` | ✅ `~/.agents/skills/` |
| Notifications | ✅ `Stop`, `StopFailure` and `Notification` hooks | ⚠️ opt-in `notify` adapter, turn completion only; you add one line to `config.toml`, the installer never edits it |
| Status | ✅ supported | ⚠️ supported; custom agent registration still needs a manual check in a Codex session |

Details: [docs/installation.md](docs/installation.md#targets) and [docs/notifications.md](docs/notifications.md).

## 🏗️ How it's built

Content is written once, tool-neutral, in `core/`. A generator combines it with each tool's adapter in `targets/<tool>/` into `dist/<tool>/`, which is committed and never edited by hand. The installer links the result into your home directory.

```mermaid
flowchart LR
    core["core/ (instructions, rules, agents, skills)"]
    targets["targets/claude, targets/codex (adapters, hooks)"]
    build["scripts/build_targets.py"]
    dist["dist/claude, dist/codex (generated)"]
    install["scripts/install.sh --target"]
    claude["~/.claude"]
    codex["~/.codex and ~/.agents/skills"]

    core --> build
    targets --> build
    build --> dist
    dist --> install
    core -->|"rules and skills"| install
    install -->|"claude"| claude
    install -->|"codex"| codex
```

Layout, generator, validator and tests: [docs/development.md](docs/development.md).

## 🚀 Quick start

Needs Bash, `git` and `python3` (standard library only). The coding tools themselves are installed separately.

```bash
git clone https://github.com/ifdevtecnologia/ifdev-agent-team.git
cd ifdev-agent-team
./scripts/install.sh --target claude --dry-run   # review the plan; changes nothing
./scripts/install.sh --target claude             # or --target codex, or --target all
```

- **Update:** `git pull && ./scripts/install.sh` (a bare run reinstalls the recorded targets and is idempotent).
- **Status:** `./scripts/status.sh` shows the installed version and whether every item and hook is in place, without changing anything.
- **Uninstall:** `./scripts/uninstall.sh --dry-run`, then `./scripts/uninstall.sh` (or `--target codex` for one target).
- **Backups:** anything the installer replaces is moved to `~/.ifdev-ai-tools/backups/`, never deleted; see [manual restoration](docs/installation.md#backups-and-manual-restoration).

Keep the checkout where it is: the links point into it. The installer also creates your personal settings file, `~/.config/ifdev-agent-team/config.md`, when it is absent, and never changes it afterwards ([docs/second-ai.md](docs/second-ai.md)). The Codex custom agents in `~/.codex/agents/` are copies, so after a `git pull` only rerunning `./scripts/install.sh` brings agent changes to Codex. Everything the installer guarantees, upgrade notes and troubleshooting are in [docs/installation.md](docs/installation.md).

## 📚 More

| Document | For |
|---|---|
| [docs/installation.md](docs/installation.md) | Install, upgrade, uninstall, backups, what the toolkit owns |
| [docs/team.md](docs/team.md) | Every role, when it runs and what it never does |
| [docs/notifications.md](docs/notifications.md) | Desktop, sound and bell notifications for Claude Code and Codex |
| [docs/customization.md](docs/customization.md) | Adapting a project: `AGENTS.md`, overrides, project reviewers |
| [docs/process-metrics.md](docs/process-metrics.md) | Process records on issues: choosing the mode, what is collected, deleting records |
| [docs/second-ai.md](docs/second-ai.md) | Toolkit settings: the personal `config.md`, its check and `get`, and the second validation by Codex |
| [docs/development.md](docs/development.md) | Working on this repository: layout, validator, context budget |
| [CONTRIBUTING.md](CONTRIBUTING.md) | Contribution rules |
| [CHANGELOG.md](CHANGELOG.md) | Changes and upgrade notes |
| [docs/decisions/](docs/decisions/) | Decision records |

## License

Licensed under the [Apache License 2.0](LICENSE).
