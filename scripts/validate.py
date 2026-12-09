#!/usr/bin/env python3
"""Bounded static lint for the ifdev-agent-team repository.

Checks the required tree, entry-point executable bits, skill/agent YAML frontmatter (the neutral
schema in core/ and the generated Claude agents), the generated Codex agent TOML files, the pairing
of skills that opt out of implicit use, the skills cited by roles another AI may run, freshness of
the generated dist/ files, the compatibility links, local Markdown links, references to installed global files, machine-specific
paths, tool-specific paths and wording in core/, product/domain content, sensitive paths, credential patterns, unsafe prescriptions,
obsolete delivery instructions, role addenda and extra tools, mentions of the process-metrics instrument
outside its skill, review pairs (paired sources, the review part and their generated reviewers),
commit convention consistency, managed, moved and retired items
and Bash syntax.

This is a heuristic gate, not a comprehensive semantic or security review. Sensitive
paths are classified by name before any file is opened and are never read. Every diagnostic
is redacted, so no output line echoes a recognized credential value.
"""

from __future__ import annotations

import argparse
import importlib.util
import os
import re
import stat
import subprocess
import sys
from pathlib import Path, PurePosixPath

import yaml

import build_targets

try:
    import tomllib
except ModuleNotFoundError:  # Python < 3.11: the Codex agents are then checked by their header only.
    tomllib = None

# Every role with a neutral source in core/agents/ (decision record 0011: source roles).
SOURCE_ROLES = (
    "po",
    "analyst",
    "architect",
    "architecture-reviewer",
    "ux",
    "designer",
    "reviewer",
    "ux-reviewer",
    "security-reviewer",
    "privacy-reviewer",
    "db-reviewer",
    "performance-reviewer",
    "api-reviewer",
    "debugger",
    "dev",
    "devops",
    "tech-writer",
    "metrics-analyst",
    "qa",
)
# The reviewers generated from a paired source (one that sets `review_description` and `review_skill`)
# and core/reviewers/review.md, with no source of their own. Kept equal to the paired sources.
PAIRED_REVIEWERS: tuple[str, ...] = ("architect-reviewer", "dev-reviewer")
# Every role with generated agents in dist/claude/agents/ and dist/codex/agents/, managed in both targets.
GENERATED_ROLES = (*SOURCE_ROLES, *PAIRED_REVIEWERS)
CORE_AGENTS_DIR = "core/agents"
CLAUDE_AGENTS_DIR = "dist/claude/agents"
CODEX_AGENTS_DIR = "dist/codex/agents"

REQUIRED_FILES = (
    "README.md",
    "CONTRIBUTING.md",
    "AGENTS.md",
    "CLAUDE.md",
    ".editorconfig",
    ".gitattributes",
    ".gitignore",
    "requirements-dev.txt",
    "core/instructions.md",
    "core/rules/engineering-principles.md",
    "core/rules/testing.md",
    "core/rules/git-workflow.md",
    *(f"{CORE_AGENTS_DIR}/{role}.md" for role in SOURCE_ROLES),
    build_targets.REVIEW_PART,
    "core/skills/work-session/SKILL.md",
    "core/skills/work-session/agents/openai.yaml",
    "core/skills/work-session/references/commit-proposal.md",
    "core/skills/verify-changes/SKILL.md",
    "core/skills/verify-changes/references/commit-messages.md",
    "core/skills/flutter-dev/SKILL.md",
    "core/skills/web-dev/SKILL.md",
    "core/skills/supabase-dev/SKILL.md",
    "core/skills/safe-refactor/SKILL.md",
    "core/skills/java-spring-dev/SKILL.md",
    "core/skills/e2e-testing/SKILL.md",
    "core/skills/process-metrics/SKILL.md",
    "core/skills/process-metrics/references/records-v1.md",
    "core/skills/process-metrics/references/findings.md",
    "core/skills/process-metrics/references/estimation.md",
    "core/skills/second-ai/SKILL.md",
    "core/skills/delivery/SKILL.md",
    "core/skills/delivery/agents/openai.yaml",
    "core/skills/change-review/SKILL.md",
    "core/skills/change-review/agents/openai.yaml",
    "core/skills/secure-code-review/SKILL.md",
    "core/skills/secure-code-review/agents/openai.yaml",
    "core/skills/privacy-review/SKILL.md",
    "core/skills/privacy-review/agents/openai.yaml",
    "core/skills/db-review/SKILL.md",
    "core/skills/db-review/agents/openai.yaml",
    "core/skills/api-review/SKILL.md",
    "core/skills/api-review/agents/openai.yaml",
    "core/skills/performance-review/SKILL.md",
    "core/skills/performance-review/agents/openai.yaml",
    "core/skills/ux-review/SKILL.md",
    "core/skills/ux-review/agents/openai.yaml",
    "core/skills/architecture-review/SKILL.md",
    "core/skills/architecture-review/agents/openai.yaml",
    "core/skills/design-review/SKILL.md",
    "core/skills/design-review/agents/openai.yaml",
    "core/skills/product-metrics/SKILL.md",
    "core/skills/product-metrics/agents/openai.yaml",
    "core/skills/visual-identity/SKILL.md",
    "core/skills/visual-identity/agents/openai.yaml",
    "core/skills/devops/SKILL.md",
    "core/skills/devops/agents/openai.yaml",
    "core/skills/tech-writing/SKILL.md",
    "core/skills/tech-writing/agents/openai.yaml",
    "core/skills/debugging/SKILL.md",
    "core/skills/debugging/agents/openai.yaml",
    "config.example.md",
    "settings/toolkit_settings.py",
    "settings/ts_schema.py",
    "settings/ts_read.py",
    "settings/ts_parse.py",
    "second-ai/second_ai.py",
    "second-ai/sa_adapter_codex.py",
    "second-ai/sa_adapters.py",
    "second-ai/sa_answer.py",
    "second-ai/sa_change.py",
    "second-ai/sa_gate.py",
    "second-ai/sa_git.py",
    "second-ai/sa_guard.py",
    "second-ai/sa_phases.py",
    "second-ai/sa_process.py",
    "second-ai/sa_project.py",
    "second-ai/sa_prompt.py",
    "second-ai/sa_run.py",
    "second-ai/sa_tests.py",
    "targets/claude/adapter.md",
    "targets/claude/agent-footer.md",
    "targets/claude/agents/dev.md",
    "targets/claude/hooks/agent-notify-hook.sh",
    "targets/codex/adapter.md",
    "targets/codex/agent-footer.md",
    "targets/codex/agents/dev.md",
    "targets/codex/notify/agent-notify-codex.sh",
    "dist/claude/CLAUDE.md",
    *(f"{CLAUDE_AGENTS_DIR}/{role}.md" for role in GENERATED_ROLES),
    "dist/codex/AGENTS.md",
    *(f"{CODEX_AGENTS_DIR}/{role}.toml" for role in GENERATED_ROLES),
    "scripts/install.sh",
    "scripts/uninstall.sh",
    "scripts/status.sh",
    "scripts/validate.sh",
    "scripts/validate.py",
    "scripts/build_targets.py",
    "scripts/lib/common.sh",
    "scripts/lib/claude_hooks.py",
    "scripts/lib/seed_settings.py",
    "scripts/agent-notify.sh",
    "tests/test_install.py",
    "tests/test_validate.py",
    "tests/test_build_targets.py",
    "tests/test_agent_notify.py",
    "tests/test_agent_notify_hook.py",
    "tests/test_claude_hooks.py",
    ".github/workflows/validate.yml",
)

# Tracked links that keep the pre-0004 source paths resolving for one release (decision record
# 0004), as {link: exact relative target}. No other symlink is accepted inside the repository.
COMPAT_LINKS = {
    "claude/CLAUDE.md": "../dist/claude/CLAUDE.md",
    "claude/rules": "../core/rules",
    "claude/skills": "../core/skills",
    "claude/agents": "../dist/claude/agents",
    "claude/hooks": "../targets/claude/hooks",
    "codex/notify": "../targets/codex/notify",
}

# Documented as runnable with `./scripts/<name>.sh`, so they must keep the executable bit.
EXECUTABLE_SCRIPTS = ("scripts/install.sh", "scripts/uninstall.sh", "scripts/status.sh", "scripts/validate.sh", "scripts/agent-notify.sh")

MAX_SCAN_BYTES = 1_000_000

# Every path component is checked, so a match on a directory covers everything below it.
SENSITIVE_DIR_NAMES = {".aws", ".azure", ".gcloud", ".kube", ".docker", ".oci", ".ssh", ".gnupg"}
SENSITIVE_CONFIG_DIRS = {"gcloud", "gh"}  # below .config/
SENSITIVE_NAMES = {".netrc", "_netrc", ".git-credentials", ".pypirc", ".npmrc"}
# Matched after stripping leading dots, so `.credentials.json` counts as `credentials.json`.
SENSITIVE_PREFIXES = ("credential", "secret", "token", "id_rsa", "id_dsa", "id_ecdsa", "id_ed25519")
SENSITIVE_SUFFIXES = (".pem", ".key", ".p12", ".pfx", ".ppk", ".jks", ".keystore")

CREDENTIAL_PATTERNS = {
    "AWS access key id": re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b"),
    "GitHub token": re.compile(r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{40,})"),
    "Slack token": re.compile(r"\bxox[abposr]-[A-Za-z0-9-]{10,}"),
    "API secret key": re.compile(r"\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{32,}"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}"),
    "private key block": re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY-----"),
}

HOME_PATH = re.compile(r"(?<![\w.~])/(?:home|Users)/[A-Za-z0-9._-]+|\b[A-Za-z]:\\+Users\\+[A-Za-z0-9._-]+")

# core/ is tool-neutral (decision record 0004): it names rules, skills and roles, and each target's
# adapter and agent footer say where they live. Tool homes, Claude-only placeholders and tool names,
# and the old toolkit source paths belong in targets/<tool>/ instead.
CORE_DIR = "core/"
CORE_TOOL_SPECIFIC = {
    "tool home path": re.compile(r"(?:~|\$HOME|\$\{HOME\})/\.(?:claude|codex|cursor)(?![\w-])"),
    "$ARGUMENTS placeholder": re.compile(r"\$ARGUMENTS\b"),
    "tool name": re.compile(r"\b(?:Skill|Agent) tool\b"),
    "toolkit source path": re.compile(r"(?<![\w./~-])(?:claude|codex)/(?:CLAUDE\.md|rules|skills|agents|hooks|notify)\b"),
}

# Accidental product or business-domain content. The terms are assembled from fragments so
# that this file never contains them literally and needs no exemption from its own check.
_PRODUCT_FRAGMENTS = ("house" + "hold", "la" + "relo", "financ" + "(?:e|ial)", "expen" + "ses?", "domic" + "[ií]lio")
PRODUCT_TERMS = re.compile(r"\b(?:" + "|".join(_PRODUCT_FRAGMENTS) + r")s?\b", re.IGNORECASE)

UNSAFE_PRESCRIPTIONS = {
    "permission bypass": re.compile(
        r"--dangerously-skip-permissions|--dangerously-bypass-approvals-and-sandbox|\bbypassPermissions\b|--yolo\b"
    ),
    "full-access sandbox or approval bypass": re.compile(
        r"\bdanger-full-access\b|\bapproval_policy\s*=\s*\"?never\b|--ask-for-approval\s+never\b"
    ),
    "hook bypass": re.compile(r"--no-verify\b"),
    "force push": re.compile(r"\bgit\s+push\b[^\n.]*\s(?:--force(?:-with-lease)?|-f)\b|\bforce[- ]push"),
    "default branch push": re.compile(
        r"\bpush(?:es|ing)?\s+(?:directly\s+)?to\s+(?:`?main`?|`?master`?|the\s+(?:repository\s+)?default\s+branch)",
        re.IGNORECASE,
    ),
    "sudo": re.compile(r"\bsudo\b"),
    "world-writable permissions": re.compile(r"\bchmod\s+(?:-R\s+)?777\b"),
    "destructive reset/clean": re.compile(r"\bgit\s+reset\s+--hard\b|\bgit\s+clean\b"),
    "recursive forced deletion": re.compile(r"\brm\s+-rf\b"),
    "merge protection bypass": re.compile(r"\bauto-merge\b|\bgh\s+pr\s+merge\b[^\n.]*--admin\b"),
}
# Hyphens are excluded from word boundaries so that flags such as `--no-verify` never
# count as their own prohibition.
NEGATION = re.compile(
    r"(?<![\w-])(?:never|not|no|don't|do not|must not|cannot|forbid(?:s|den)?|prohibit(?:s|ed)?|"
    r"refuse[sd]?|reject(?:s|ed)?|den(?:y|ies|ied)|avoid|nunca|não)(?![\w-])",
    re.IGNORECASE,
)

# Obsolete global delivery rules that contradict core/rules/git-workflow.md: approval for
# every single commit, or a push prohibition that also applies when delivery is authorized.
# Bounded sentence heuristics, not semantic analysis.
PER_COMMIT_APPROVAL = re.compile(
    r"\b(?:every|each|all)\s+commits?\b[^.;]*\b(?:approv|authori[sz])"
    r"|\b(?:approv|authori[sz])\w*\b[^.;]*\b(?:before|for|of|on)\s+(?:every|each|any)\s+commit"
    r"|\bcommit(?:s|ting)?\s+only\s+(?:with|after|upon)\b[^.;]*\b(?:approv|authori[sz])"
    r"|\bcommit\s+somente\s+com\s+aprova|\baprova\w*[^.;]*\bcada\s+commit",
    re.IGNORECASE,
)
PUSH_PROHIBITION = re.compile(
    r"(?<![\w-])(?:never|do\s+not|don't|must\s+not|may\s+not|cannot|nunca)\s+(?:[\w`'-]+\s+){0,2}"
    r"push(?:es|ed|ing)?(?![\w-])|(?<![\w-])no\s+push(?:es|ing)?(?![\w-])",
    re.IGNORECASE,
)
# Narrower restrictions stay allowed: conditional wording, explicit user restrictions and
# prohibitions limited to force pushes or protected/default branches.
_NARROWER_RESTRICTION = r"\bunless\b|\bnot\s+authori[sz]ed\b|\brestrict\w*|\bnarrower\b|\b(?:default|protected|main|master)\b"
PER_COMMIT_EXCEPTIONS = re.compile(
    _NARROWER_RESTRICTION + r"|\bwithout\s+(?:that|such|delivery)\s+authori[sz]ation", re.IGNORECASE
)
PUSH_EXCEPTIONS = re.compile(
    _NARROWER_RESTRICTION + r"|\bforce\b|\bwithout\s+(?:[\w-]+\s+){0,3}(?:authori[sz]ation|approval)", re.IGNORECASE
)
# Installed content: neutral sources, hand-written target files and generated output.
DELIVERY_RULE_SCOPE = ("core/", "targets/", "dist/")

BLOCK_START = re.compile(r"^\s*(?:$|#|[-*+]\s|\d+\.\s|\||```|~~~)")
SENTENCE_END = re.compile(r"(?<=[.!?;])\s+")

# Emoji for each commit type; three of them require the U+FE0F variation selector.
VARIATION_SELECTOR = chr(0xFE0F)
COMMIT_TYPES = {
    "feat": chr(0x2728),
    "fix": chr(0x1F41B),
    "docs": chr(0x1F4DD),
    "refactor": chr(0x267B) + VARIATION_SELECTOR,
    "test": chr(0x2705),
    "chore": chr(0x1F527),
    "perf": chr(0x26A1) + VARIATION_SELECTOR,
    "ci": chr(0x1F477),
    "build": chr(0x1F4E6) + VARIATION_SELECTOR,
}
_EMOJI_BASES = "|".join(sorted({re.escape(e.rstrip(VARIATION_SELECTOR)) for e in COMMIT_TYPES.values()}))
_TYPES = "|".join(COMMIT_TYPES)
_EMOJI = f"((?:{_EMOJI_BASES}){VARIATION_SELECTOR}?)"
COMMIT_SUBJECT = re.compile(rf"{_EMOJI}[ \t]+({_TYPES})(?=[(!:])")
COMMIT_TABLE_ROW = re.compile(rf"^\|\s*{_EMOJI}\s*\|\s*`({_TYPES})`\s*\|", re.MULTILINE)

MARKDOWN_LINK = re.compile(r"\[[^\]\n]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")
GLOBAL_REFERENCE = re.compile(r"~/\.(claude|codex|agents)/([^\s`'\")\]>]+)")
MANAGED_REFERENCE_PREFIXES = {
    "claude": ("CLAUDE.md", "rules/", "agents/", "skills/"),
    "codex": ("AGENTS.md", "agents/", "skills/"),
    "agents": ("skills/",),
}

MANAGED_ITEMS_FILE = "scripts/lib/common.sh"
# Matches a multi-line "<NAME>=(\n...\n)" array or an empty one-line "<NAME>=()".
ITEMS_BLOCK = r"^{name}=\((?:\)|(.*?)^\))"
# Items by field count: MANAGED_ITEMS adds the owning targets to "<source>|<destination>".
ITEM_ENTRY = {
    2: re.compile(r'^\s*"([^"|]+)\|([^"|]+)"\s*$'),
    3: re.compile(r'^\s*"([^"|]+)\|([^"|]+)\|([^"|]+)"\s*$'),
}
AVAILABLE_TARGETS = re.compile(r'^AVAILABLE_TARGETS="([^"]*)"$', re.MULTILINE)
BASE_CODEX_CONFIG = ".codex/config.toml"
# Claude Code lets a personal skill replace a built-in command of the same name ("Resolve skills that share a name" in
# its skills documentation), so a managed skill never takes the name of one (decision record 0011, amendment of #143).
RESERVED_SKILL_NAMES = frozenset({"code-review", "security-review"})
MANAGED_SKILL_DESTINATION = re.compile(r"^\.(?:claude|agents)/skills/([^/]+)$")

NAME_FORMAT = re.compile(r"^[a-z0-9][a-z0-9-]*$")
# Read-only roles of the Analyst -> Dev -> Reviewer -> QA team, including the specialized reviewers
# (QA writes acceptance tests, so it is not one of them): their neutral source must set
# `read_only: true`, and every generated Claude agent of a read-only role must block Write and
# Edit and never list them as allowed tools.
READ_ONLY_ROLES = (
    "analyst",
    "architect",
    "architecture-reviewer",
    "reviewer",
    "ux-reviewer",
    "security-reviewer",
    "privacy-reviewer",
    "db-reviewer",
    "performance-reviewer",
    "api-reviewer",
    "debugger",
)
WRITE_TOOLS = ("Write", "Edit")
# Tool permissions are target-specific: a neutral agent declares `read_only` and each target maps it. A permission mode,
# hooks or MCP servers would widen what an agent may do, so no neutral agent sets them either.
TOOL_SPECIFIC_AGENT_KEYS = ("tools", "disallowedTools", "readonly", "permissionMode", "hooks", "mcpServers")
# The only frontmatter keys of a generated read-only Claude agent: nothing else can widen its tools.
READ_ONLY_AGENT_KEYS = frozenset({"name", "description", "tools", "disallowedTools"})
# A phase's model and effort come from the user's toolkit settings, passed by the main agent at each start of a role
# (decision record 0009, amendment of issue #112): no agent file fixes them. The Codex agents hold only CODEX_AGENT_KEYS.
PHASE_AGENT_KEYS = ("model", "effort")
SKILL_PATH = re.compile(r"^core/skills/([^/]+)/(.+)$")
CORE_AGENT_PATH = re.compile(rf"^{CORE_AGENTS_DIR}/([^/]+)\.md$")
CLAUDE_AGENT_PATH = re.compile(rf"^{CLAUDE_AGENTS_DIR}/([^/]+)\.md$")
CODEX_AGENT_PATH = re.compile(rf"^{CODEX_AGENTS_DIR}/([^/]+)\.toml$")
CODEX_AGENT_KEYS = {"name", "description", "developer_instructions"}
# Codex skips a skill for implicit use when its agents/openai.yaml sets this to false; Claude Code
# reads `disable-model-invocation: true` from SKILL.md. A skill must declare both or neither.
CODEX_SKILL_POLICY = "agents/openai.yaml"
# A role addendum (decision record 0011) adds target-specific text to one writer role's agent, and
# CLAUDE_EXTRA_TOOLS in the generator adds tools to one: read-only roles and reviewers get neither.
ROLE_ADDENDUM_PATH = re.compile(r"^targets/[^/]+/agents/(.+)$")
READ_ONLY_TOOLS = {"Read", "Glob", "Grep", "Bash"}
# The process-metrics instrument is named only in its own skill among the skills, never in a role addendum, and in
# core/reviewers only in the review part's estimation pointer, so the benchmark's isolation (benchmark/bench/isolate.py)
# removes every mention these files bring to an installation (decision record 0011, decision 5).
INSTRUMENT_TOKEN = re.compile(r"process[- ]metrics", re.IGNORECASE)
INSTRUMENT_SKILL_DIR = "core/skills/process-metrics/"
REVIEWERS_DIR = "core/reviewers/"
# The review part names the instrument only in its estimation pointer, once (decision record 0011, decision 5), in the
# form the benchmark's isolation removes (POINTER in benchmark/bench/isolate.py).
REVIEW_POINTER = re.compile(
    r"^When the prompt starts with `issue <repo>#<n> phase=[a-z]+`, (?:[^\n`]|`(?!process-metrics`))*`process-metrics` skill"
    r"[^\n]*\n\n",
    re.M,
)


SAFE_YAML_KEY = re.compile(r"^[A-Za-z][A-Za-z0-9_-]*$")
# PyYAML quotes the offending input (characters, tags, aliases) in its problem strings.
YAML_QUOTED = re.compile(r"'[^'\n]*'|\"[^\"\n]*\"")
MAX_YAML_PROBLEM = 120


def redact(text: str) -> str:
    """Replaces recognized credential values so that no diagnostic can echo them."""
    for label, pattern in CREDENTIAL_PATTERNS.items():
        # The lambda runs inside pattern.sub in this same iteration, so it always sees the current label.
        text = pattern.sub(lambda _: f"[redacted {label}]", text)  # noqa: B023
    return text


class Report:
    def __init__(self) -> None:
        self.errors: list[str] = []

    def add(self, path: str, message: str, line: int | None = None) -> None:
        # Paths, link targets, YAML keys and tool output can all carry input content.
        location = f"{path}:{line}" if line else path
        self.errors.append(redact(f"{location}: {message}"))


class DuplicateKeyError(yaml.constructor.ConstructorError):
    def __init__(self, key: object, mark: yaml.Mark) -> None:
        super().__init__(problem=f"found duplicate key '{key}'", problem_mark=mark)
        self.key = key


class UniqueKeySafeLoader(yaml.SafeLoader):
    """SafeLoader (no arbitrary object construction) that rejects duplicate mapping keys."""


def _construct_unique_mapping(loader: UniqueKeySafeLoader, node: yaml.MappingNode, deep: bool = False) -> dict:
    loader.flatten_mapping(node)
    keys: set = set()
    for key_node, _ in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            if key in keys:
                raise DuplicateKeyError(key, key_node.start_mark)
            keys.add(key)
        except TypeError:
            pass  # unhashable key: construct_mapping reports it
    return loader.construct_mapping(node, deep)


UniqueKeySafeLoader.add_constructor(yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_unique_mapping)


def _is_sensitive_component(part: str) -> bool:
    bare = part.lstrip(".")
    return (
        part in SENSITIVE_DIR_NAMES
        or part in SENSITIVE_NAMES
        or part == ".env"
        or part.startswith(".env.")
        or bare == "auth"
        or bare.startswith("auth.")
        or bare.startswith(SENSITIVE_PREFIXES)
        or part.endswith(SENSITIVE_SUFFIXES)
    )


def is_sensitive_path(rel: str) -> bool:
    parts = [part.lower() for part in PurePosixPath(rel).parts]
    if any(a == ".config" and b in SENSITIVE_CONFIG_DIRS for a, b in zip(parts, parts[1:])):
        return True
    return any(_is_sensitive_component(part) for part in parts)


def has_unsafe_parent(root: Path, rel: str) -> bool:
    """True when a parent directory of rel is a symlink or not a directory.

    lstat on the leaf alone would still follow a symlinked parent out of the repository.
    """
    current = root
    for part in PurePosixPath(rel).parts[:-1]:
        current = current / part
        try:
            info = os.lstat(current)
        except FileNotFoundError:
            return False  # a deleted parent leaves nothing to read
        if not stat.S_ISDIR(info.st_mode):
            return True
    return False


def git_paths(root: Path, *args: str) -> list[str]:
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", *args],
        check=True,
        capture_output=True,
    )
    return [p for p in result.stdout.decode("utf-8", "surrogateescape").split("\0") if p]


def line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def read_regular_file(path: Path) -> bytes | None:
    """Reads a regular file without following symlinks or blocking on special files."""
    flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0)
    fd = os.open(path, flags)
    try:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_SCAN_BYTES:
            return None
        chunks = []
        while chunk := os.read(fd, 65536):
            chunks.append(chunk)
        return b"".join(chunks)
    finally:
        os.close(fd)


def inventory(root: Path, report: Report) -> tuple[dict[str, str], list[str]]:
    """Returns safe text files by relative path plus every inventoried path.

    Sensitive paths are classified by name only: never opened, hashed or read from the index.
    """
    tracked = set(git_paths(root, "--cached"))
    candidates = sorted(tracked | set(git_paths(root, "--others", "--exclude-standard")))
    real_root = os.path.realpath(root)
    texts: dict[str, str] = {}
    for rel in candidates:
        if is_sensitive_path(rel):
            if rel in tracked:
                report.add(rel, "sensitive path is tracked in the git index (content not inspected)")
            continue
        if has_unsafe_parent(root, rel):
            report.add(rel, "parent path is a symlink or not a directory (not read)")
            continue
        path = root / rel
        try:
            info = os.lstat(path)
        except FileNotFoundError:
            continue
        if stat.S_ISLNK(info.st_mode):
            resolved = os.path.realpath(path)
            if os.path.commonpath([real_root, resolved]) != real_root:
                report.add(rel, "symlink points outside the repository")
            continue
        if not stat.S_ISREG(info.st_mode):
            continue
        try:
            data = read_regular_file(path)
        except OSError as exc:
            report.add(rel, f"cannot read file safely ({exc.strerror})")
            continue
        if data is None or b"\0" in data:
            continue
        try:
            texts[rel] = data.decode("utf-8")
        except UnicodeDecodeError:
            report.add(rel, "file is not valid UTF-8 text")
    return texts, candidates


def check_required(root: Path, texts: dict[str, str], report: Report) -> None:
    for rel in REQUIRED_FILES:
        path = root / rel
        if path.is_symlink() or not path.is_file():
            report.add(rel, "required file is missing or is not a regular file")
        elif rel not in texts:
            report.add(rel, "required file is ignored, sensitive or unreadable")


def yaml_problem(exc: yaml.YAMLError) -> str:
    """Describes a YAML error without the quoted input or snippet that PyYAML includes."""
    problem = str(getattr(exc, "problem", None) or "parse error").split("\n", 1)[0]
    return YAML_QUOTED.sub("'...'", problem)[:MAX_YAML_PROBLEM]


def parse_frontmatter(rel: str, text: str, report: Report) -> dict | None:
    """Parses the YAML mapping between the leading `---` fences with a duplicate-rejecting SafeLoader."""
    lines = text.split("\n")
    if lines[0].strip() != "---":
        report.add(rel, "missing frontmatter")
        return None
    end = next((i for i, line in enumerate(lines[1:], start=1) if line.strip() == "---"), None)
    if end is None:
        report.add(rel, "unterminated frontmatter")
        return None
    try:
        fields = yaml.load("\n".join(lines[1:end]), Loader=UniqueKeySafeLoader)
    except DuplicateKeyError as exc:
        # +2: marks are zero-based and the YAML starts after the opening fence.
        key = f" '{exc.key}'" if isinstance(exc.key, str) and SAFE_YAML_KEY.match(exc.key) else ""
        report.add(rel, f"duplicate frontmatter key{key}", exc.problem_mark.line + 2)
        return None
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        report.add(rel, f"invalid YAML frontmatter ({yaml_problem(exc)})", mark.line + 2 if mark else None)
        return None
    if not isinstance(fields, dict):
        report.add(rel, "frontmatter must be a YAML mapping")
        return None
    return fields


def check_definition(
    rel: str, expected_name: str, texts: dict[str, str], seen: dict, kind: str, report: Report
) -> dict | None:
    fields = parse_frontmatter(rel, texts[rel], report)
    if fields is None:
        return None
    description = fields.get("description")
    if not isinstance(description, str) or not description.strip():
        report.add(rel, "frontmatter 'description' must be a non-empty string")
    name = fields.get("name")
    if not isinstance(name, str) or not name.strip():
        report.add(rel, "frontmatter 'name' must be a non-empty string")
        return fields
    if not NAME_FORMAT.match(name):
        report.add(rel, "frontmatter requires a lowercase kebab-case name")
    elif name != expected_name:
        report.add(rel, f"name '{name}' must match '{expected_name}'")
    if name in seen.setdefault(kind, {}):
        report.add(rel, f"duplicate {kind} name '{name}' (also in {seen[kind][name]})")
    seen[kind][name] = rel
    return fields


def check_neutral_agent(rel: str, fields: dict, report: Report) -> None:
    """A core agent declares `read_only` and leaves tool permissions to each target."""
    if not isinstance(fields.get("read_only"), bool):
        report.add(rel, "frontmatter 'read_only' must be true or false")
    for key in TOOL_SPECIFIC_AGENT_KEYS:
        if key in fields:
            report.add(rel, f"tool-specific key '{key}' does not belong in a neutral agent (use read_only)")


def check_definitions(texts: dict[str, str], candidates: list[str], report: Report) -> None:
    """Evaluates definitions from the full path inventory, so unreadable or unsafe ones still fail."""
    seen: dict = {}
    skill_dirs: dict[str, bool] = {}
    for rel in candidates:
        match = SKILL_PATH.match(rel)
        if match:
            name = match.group(1)
            skill_dirs[name] = skill_dirs.get(name, False) or match.group(2) == "SKILL.md"
    for name, has_skill in sorted(skill_dirs.items()):
        rel = f"core/skills/{name}/SKILL.md"
        if not has_skill or rel not in texts:
            report.add(f"core/skills/{name}", "skill directory has no readable SKILL.md")
            continue
        check_definition(rel, name, texts, seen, "skill", report)
    for pattern, kind in ((CORE_AGENT_PATH, "core agent"), (CLAUDE_AGENT_PATH, "claude agent")):
        for rel in candidates:
            match = pattern.match(rel)
            if not match:
                continue
            if rel not in texts:
                report.add(rel, "agent definition is missing, unreadable or unsafe")
                continue
            fields = check_definition(rel, match.group(1), texts, seen, kind, report)
            if fields is None:
                continue
            if kind == "core agent":
                check_neutral_agent(rel, fields, report)
            for key in PHASE_AGENT_KEYS:
                if key in fields:
                    report.add(rel, f"agent key '{key}' does not belong in an agent file (the toolkit settings choose it)")


def tool_names(value: object) -> set[str]:
    """Tool lists may be a comma-separated string or a YAML sequence."""
    if isinstance(value, str):
        return {part.strip() for part in value.split(",") if part.strip()}
    if isinstance(value, list):
        return {str(part).strip() for part in value}
    return set()


def quiet_frontmatter(rel: str, texts: dict[str, str]) -> dict | None:
    """Frontmatter whose problems check_definitions already reports."""
    return parse_frontmatter(rel, texts[rel], Report()) if rel in texts else None


def frontmatter_text(text: str) -> str:
    """The raw lines between the leading `---` fences, or "" without a frontmatter (reported elsewhere)."""
    lines = text.split("\n")
    end = next((i for i, line in enumerate(lines[1:], start=1) if line.strip() == "---"), None)
    return "\n".join(lines[1:end]) if lines[0].strip() == "---" and end is not None else ""


def paired_sources(texts: dict[str, str]) -> dict[str, str]:
    """{paired reviewer: its source role} for every core agent that sets a `review_*` key."""
    pairs = {}
    for rel in sorted(texts):
        match = CORE_AGENT_PATH.match(rel)
        fields = quiet_frontmatter(rel, texts) if match else None
        if fields is not None and any(key in fields for key in build_targets.REVIEW_KEYS):
            pairs[match.group(1) + build_targets.REVIEWER_SUFFIX] = match.group(1)
    return pairs


def agent_source(role: str, pairs: dict[str, str]) -> str:
    """The core agent a generated role comes from: its own, or for a paired reviewer its role's."""
    return f"{CORE_AGENTS_DIR}/{pairs.get(role, role)}.md"


def check_read_only_agents(texts: dict[str, str], report: Report) -> None:
    """Read-only roles, paired reviewers included, block the edit tools in the Claude target and have no frontmatter key
    beyond READ_ONLY_AGENT_KEYS."""
    pairs = paired_sources(texts)
    for role in READ_ONLY_ROLES:
        rel = f"{CORE_AGENTS_DIR}/{role}.md"
        fields = quiet_frontmatter(rel, texts)
        if fields is not None and fields.get("read_only") is not True:
            report.add(rel, "read-only role must set 'read_only: true'")
    for rel in sorted(texts):
        match = CLAUDE_AGENT_PATH.match(rel)
        if not match:
            continue
        role = match.group(1)
        source = quiet_frontmatter(f"{CORE_AGENTS_DIR}/{role}.md", texts) or {}
        if role not in READ_ONLY_ROLES and role not in pairs and source.get("read_only") is not True:
            continue
        fields = quiet_frontmatter(rel, texts)
        if fields is None:
            continue
        for key in sorted(str(key) for key in fields if str(key) not in READ_ONLY_AGENT_KEYS):
            shown = f" '{key}'" if SAFE_YAML_KEY.match(key) else ""
            report.add(rel, f"read-only agent must not have the frontmatter key{shown} (only name, description, tools and "
                            "disallowedTools)")
        allowed = tool_names(fields.get("tools"))
        blocked = tool_names(fields.get("disallowedTools"))
        for tool in sorted(allowed - READ_ONLY_TOOLS - set(WRITE_TOOLS)):
            report.add(rel, f"read-only agent must not get the extra tool '{tool}'")
        for tool in WRITE_TOOLS:
            if tool in allowed:
                report.add(rel, f"read-only agent must not allow '{tool}'")
            if tool not in blocked:
                report.add(rel, f"read-only agent must list '{tool}' in disallowedTools")


def is_writer_role(role: str) -> bool:
    return role in SOURCE_ROLES and role not in READ_ONLY_ROLES and not role.endswith("-reviewer")


def check_role_addenda(texts: dict[str, str], candidates: list[str], report: Report) -> None:
    """A role addendum is `targets/<tool>/agents/<role>.md` for a writer role that is not a reviewer (paired
    reviewers included) and whose source does not set `read_only: true`, and only such a role gets extra Claude tools."""
    pairs = paired_sources(texts)
    for rel in candidates:
        match = ROLE_ADDENDUM_PATH.match(rel)
        if not match:
            continue
        name = match.group(1)
        role = name[: -len(".md")] if name.endswith(".md") and "/" not in name else None
        if role is None or (role not in GENERATED_ROLES and role not in pairs):
            report.add(rel, "role addendum must be targets/<tool>/agents/<role>.md for a team role")
        elif not is_writer_role(role) or (quiet_frontmatter(f"{CORE_AGENTS_DIR}/{role}.md", texts) or {}).get("read_only") is True:
            report.add(rel, f"role addendum is not allowed for the read-only or reviewer role '{role}'")
    for role in sorted(build_targets.CLAUDE_EXTRA_TOOLS):
        if not is_writer_role(role):
            report.add("scripts/build_targets.py", f"extra tools are not allowed for '{role}' (only writer roles that are not reviewers)")


def check_instrument_mentions(texts: dict[str, str], report: Report) -> None:
    """The instrument in no other skill, no role addendum and no file of core/reviewers but the review part, whose
    estimation pointer check_review_part checks."""
    for rel, text in sorted(texts.items()):
        in_skill = rel.startswith("core/skills/") and not rel.startswith(INSTRUMENT_SKILL_DIR)
        in_reviewers = rel.startswith(REVIEWERS_DIR) and rel != build_targets.REVIEW_PART
        if not (in_skill or in_reviewers or ROLE_ADDENDUM_PATH.match(rel)):
            continue
        message = ("is named in core/reviewers only in the review part's estimation pointer" if in_reviewers
                   else "is named only in its own skill, never in another skill or a role addendum")
        for match in INSTRUMENT_TOKEN.finditer(text):
            report.add(rel, f"'{match.group(0)}' {message}", line_of(text, match.start()))


def check_codex_agents(texts: dict[str, str], report: Report) -> None:
    """A generated Codex agent starts with the generated-file comment and, when `tomllib` is
    available, holds exactly the string keys Codex reads, its role's name and, for a read-only
    role, the read-only notice (Codex does not enforce read-only custom agents). A paired reviewer's
    comment names both of its sources, its description is its role's `review_description` and it is
    always read-only."""
    pairs = paired_sources(texts)
    for rel in sorted(texts):
        match = CODEX_AGENT_PATH.match(rel)
        if not match:
            continue
        role = match.group(1)
        source = agent_source(role, pairs)
        named = build_targets.CODEX_PAIR_SOURCE.format(source=source) if role in pairs else source
        if not texts[rel].startswith(build_targets.CODEX_AGENT_HEADER.format(source=named)):
            report.add(rel, "Codex agent must start with the generated-file comment")
        if tomllib is None:
            continue
        try:
            fields = tomllib.loads(texts[rel])
        except tomllib.TOMLDecodeError:
            report.add(rel, "Codex agent is not valid TOML")
            continue
        if set(fields) != CODEX_AGENT_KEYS:
            report.add(rel, f"Codex agent keys must be exactly {', '.join(sorted(CODEX_AGENT_KEYS))}")
        for key in sorted(CODEX_AGENT_KEYS & set(fields)):
            if not isinstance(fields[key], str) or not fields[key].strip():
                report.add(rel, f"Codex agent '{key}' must be a non-empty string")
        if fields.get("name") != role:
            report.add(rel, f"Codex agent name must be '{role}'")
        neutral = quiet_frontmatter(source, texts) or {}
        description = neutral.get("review_description" if role in pairs else "description")
        if isinstance(description, str) and fields.get("description") != description.strip():
            report.add(rel, f"Codex agent description must match {source}")
        read_only = role in READ_ONLY_ROLES or role in pairs or neutral.get("read_only") is True
        instructions = fields.get("developer_instructions")
        if read_only and build_targets.CODEX_READ_ONLY_NOTICE not in (instructions if isinstance(instructions, str) else ""):
            report.add(rel, "read-only Codex agent must carry the read-only notice in developer_instructions")


def check_review_pairs(root: Path, texts: dict[str, str], candidates: list[str], report: Report) -> None:
    """Decision record 0011, decisions 4 and 5: a paired source sets both `review_*` keys, names an existing
    `review_skill` and has the paired layout; its reviewer has no source of its own and is listed in
    PAIRED_REVIEWERS; the review part is valid and names the instrument only in its estimation pointer, once; and no
    generated agent keeps a `review_*` key."""
    pairs = paired_sources(texts)
    for reviewer, role in sorted(pairs.items()):
        rel = f"{CORE_AGENTS_DIR}/{role}.md"
        fields = quiet_frontmatter(rel, texts) or {}
        for key in build_targets.REVIEW_KEYS:
            if not isinstance(fields.get(key), str) or not fields[key].strip():
                report.add(rel, f"a paired source must set '{key}' to a non-empty string")
        skill = fields.get("review_skill")
        if isinstance(skill, str) and f"core/skills/{skill}/SKILL.md" not in texts:
            report.add(rel, f"'review_skill' names '{skill}', which is not a skill in core/skills")
        if isinstance(skill, str) and len(build_targets.REVIEW_SKILL_LINE.findall(frontmatter_text(texts[rel]))) != 1:
            report.add(rel, "'review_skill' must be a skill name on its own line, plain or quoted (not a block scalar)")
        try:
            build_targets.paired_knowledge(rel, build_targets.split_agent(rel, texts[rel])[2])
        except build_targets.BuildError as exc:
            report.add(rel, str(exc).removeprefix(f"{rel}: "))
        own = f"{CORE_AGENTS_DIR}/{reviewer}.md"
        if own in candidates or os.path.lexists(root / own):
            report.add(own, f"the paired reviewer of {rel} must not have a source of its own")
        if reviewer not in PAIRED_REVIEWERS:
            report.add("scripts/validate.py", f"paired reviewer '{reviewer}' must be listed in PAIRED_REVIEWERS")
    for reviewer in PAIRED_REVIEWERS:
        if reviewer not in pairs:
            report.add("scripts/validate.py", f"PAIRED_REVIEWERS lists '{reviewer}', which no source in {CORE_AGENTS_DIR} pairs")
    if pairs or build_targets.REVIEW_PART in candidates:
        check_review_part(root, texts, report)
    for rel in sorted(texts):
        if not CLAUDE_AGENT_PATH.match(rel):
            continue
        for key in sorted(key for key in quiet_frontmatter(rel, texts) or {} if str(key).startswith("review_")):
            report.add(rel, f"generated agent must not keep the '{key}' key")


def check_review_part(root: Path, texts: dict[str, str], report: Report) -> None:
    rel = build_targets.REVIEW_PART
    try:
        build_targets.review_part(root)
    except build_targets.BuildError as exc:
        report.add(rel, str(exc).removeprefix(f"{rel}: "))
    if rel not in texts:
        return
    text = texts[rel]
    pointers = list(REVIEW_POINTER.finditer(text))
    if len(pointers) != 1:
        report.add(rel, "the review part must hold the estimation pointer exactly once")
    for match in INSTRUMENT_TOKEN.finditer(text):
        if not any(pointer.start() <= match.start() < pointer.end() for pointer in pointers):
            report.add(rel, f"'{match.group(0)}' is named in the review part only in its estimation pointer",
                       line_of(text, match.start()))


def check_skill_invocation_policy(texts: dict[str, str], candidates: list[str], report: Report) -> None:
    """Claude Code and Codex each have their own opt-out from implicit skill use; a skill that sets
    one must set the other, so it never runs implicitly in one tool only."""
    skills = sorted({match.group(1) for rel in candidates if (match := SKILL_PATH.match(rel))})
    for name in skills:
        fields = quiet_frontmatter(f"core/skills/{name}/SKILL.md", texts) or {}
        manual = fields.get("disable-model-invocation") is True
        rel = f"core/skills/{name}/{CODEX_SKILL_POLICY}"
        if rel not in texts:
            if manual:
                report.add(rel, "skill sets 'disable-model-invocation: true' but has no Codex policy file")
            continue
        try:
            data = yaml.load(texts[rel], Loader=UniqueKeySafeLoader)
        except yaml.YAMLError as exc:
            report.add(rel, f"invalid YAML ({yaml_problem(exc)})")
            continue
        policy = data.get("policy") if isinstance(data, dict) else None
        implicit = policy.get("allow_implicit_invocation") if isinstance(policy, dict) else None
        if not isinstance(implicit, bool):
            report.add(rel, "'policy.allow_implicit_invocation' must be true or false")
        elif implicit == manual:
            report.add(
                rel,
                "'policy.allow_implicit_invocation: false' must pair with 'disable-model-invocation: true' in SKILL.md",
            )


def load_engine_roles():
    """second-ai/sa_roles.py of the validator's checkout, the engine's own definition of the roles another AI may run,
    loaded under a private name; sys.path is extended only while it imports. None when it cannot be loaded, whatever
    the error its import raises."""
    checkout = Path(__file__).resolve().parent.parent
    saved = sys.path[:]
    sys.path[:0] = [str(checkout / "second-ai"), str(checkout / "settings")]
    try:
        spec = importlib.util.spec_from_file_location("validate_sa_roles", checkout / "second-ai" / "sa_roles.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except Exception:
        return None
    finally:
        sys.path[:] = saved
    return module


def check_delegated_skills(root: Path, texts: dict[str, str], candidates: list[str], report: Report) -> None:
    """Each role another AI may run loads as a role run loads it (decision record 0011): the engine's own load, over
    the inventoried core/ files, reports a missing or untrusted skill, a leftover after neutralization, a file or total
    over the limits and a cited skill with an entry named references (whose other files a role run never sends). A skill named in
    backticks anywhere else than in the form "the `<name>` skill" would silently not be sent. A generated reviewer is
    composed from its role's source, which is reported, with each review skill a run may take."""
    roles = load_engine_roles()
    if roles is None:
        report.add("second-ai/sa_roles.py", "the roles another AI may run cannot be loaded")
        return
    skills = {match.group(1) for rel in candidates if (match := SKILL_PATH.match(rel))}
    pairs = paired_sources(texts)
    for role in sorted(roles.ROLES):
        rel = agent_source(role, pairs)
        if rel not in texts:
            continue
        problems: dict[str, None] = {}
        for skill in roles.review_skills(role):
            with_references: list[str] = []
            read = core_reader(root, texts, candidates, with_references)
            problems.update(dict.fromkeys(delegated_role_problems(roles, role, skill, read, with_references, skills)))
        for message in problems:
            report.add(rel, message)


def delegated_role_problems(roles, role: str, skill: str | None, read, with_references: list[str], skills: set[str]):
    """The problems of one load of check_delegated_skills: <role>, with <skill> for a generated reviewer."""
    try:
        definition = roles.load(role, read, skill)
    except roles.Unusable as error:
        if not with_references:
            run = f" with the '{skill}' skill" if skill else ""
            return [f"a role another AI may run must have a definition a role run can use{run} ({error})"]
        return [f"a role another AI may run must not cite the '{name}' skill, which has references/" for name in with_references]
    uncited = roles.CITED_SKILL.sub("", definition.text)
    return [f"a role another AI may run must name the '{name}' skill only as \"the `{name}` skill\""
            for name in sorted(set(re.findall(r"`([a-z-]+)`", uncited)) & skills)]


def core_reader(root: Path, texts: dict[str, str], candidates: list[str], with_references: list[str]):
    """A reader of the engine's role definitions (sa_roles.Reader) over the inventoried core/ files, which refuses,
    and adds to <with_references>, a skill with an entry named references of any type (a file, a directory, empty
    or not, or a link), as the engine's reader does."""
    def read(directory: str, name: str) -> bytes:
        if directory == "skills":
            references = f"core/skills/{name}/references"
            inventoried = any(candidate == references or candidate.startswith(f"{references}/") for candidate in candidates)
            if inventoried or os.path.lexists(root / references):
                with_references.append(name)
                raise PermissionError("a skill with references")
            rel = f"core/skills/{name}/SKILL.md"
        else:
            rel = f"core/{directory}/{name}.md"
        if rel not in texts:
            raise FileNotFoundError(rel)
        return texts[rel].encode("utf-8")

    return read


def markdown_prose_blocks(text: str):
    """Yields (line, text) paragraphs; list items, headings, table rows and fences start new ones."""
    start, buffer = 0, []
    for number, line in enumerate(text.split("\n"), start=1):
        if BLOCK_START.match(line) and buffer:
            yield start, " ".join(buffer)
            buffer = []
        if line.strip():
            if not buffer:
                start = number
            buffer.append(line.strip())
    if buffer:
        yield start, " ".join(buffer)


def prose_sentences(text: str):
    """Yields (line of the enclosing block, sentence) for Markdown prose."""
    for line, block in markdown_prose_blocks(text):
        normalized = re.sub(r"\b(e\.g|i\.e|etc)\.", r"\1", block)
        for sentence in SENTENCE_END.split(normalized):
            yield line, sentence


def check_unsafe_prescriptions(rel: str, text: str, report: Report) -> None:
    for line, sentence in prose_sentences(text):
        if NEGATION.search(sentence):
            continue
        for label, pattern in UNSAFE_PRESCRIPTIONS.items():
            if pattern.search(sentence):
                report.add(rel, f"unsafe prescription without a prohibition ({label})", line)


def check_obsolete_delivery_rules(rel: str, text: str, report: Report) -> None:
    for line, sentence in prose_sentences(text):
        if PER_COMMIT_APPROVAL.search(sentence) and not PER_COMMIT_EXCEPTIONS.search(sentence):
            report.add(rel, "obsolete delivery instruction (per-commit approval); see core/rules/git-workflow.md", line)
        if PUSH_PROHIBITION.search(sentence) and not PUSH_EXCEPTIONS.search(sentence):
            report.add(rel, "obsolete delivery instruction (unconditional push prohibition); see core/rules/git-workflow.md", line)


def check_commit_convention(rel: str, text: str, report: Report) -> None:
    for match in COMMIT_SUBJECT.finditer(text):
        emoji, commit_type = match.groups()
        if COMMIT_TYPES[commit_type] != emoji:
            report.add(rel, f"commit emoji does not match type '{commit_type}'", line_of(text, match.start()))


def check_commit_table(texts: dict[str, str], report: Report) -> None:
    rel = "core/rules/git-workflow.md"
    if rel not in texts:
        return
    rows = {t: e for e, t in COMMIT_TABLE_ROW.findall(texts[rel])}
    if rows != COMMIT_TYPES:
        report.add(rel, "commit type table must list exactly the nine emoji/type pairs")


def has_managed_source(root: Path, destination: str, managed: list[tuple[str, ...]]) -> bool:
    """True when the installed path <destination> (relative to HOME) is, or lies inside, a managed
    item whose source exists, or is a directory that holds managed items."""
    for source, item_destination, *_ in managed:
        if destination == item_destination:
            return (root / source).exists()
        if destination.startswith(item_destination + "/"):
            return (root / source / destination[len(item_destination) + 1 :]).exists()
    return any(item_destination.startswith(destination + "/") for _, item_destination, *_ in managed)


def check_links(root: Path, rel: str, text: str, managed: list[tuple[str, ...]], report: Report) -> None:
    real_root = os.path.realpath(root)
    in_fence = False
    for number, line in enumerate(text.split("\n"), start=1):
        if line.lstrip().startswith(("```", "~~~")):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        for match in MARKDOWN_LINK.finditer(line):
            target = match.group(1).split("#", 1)[0]
            if not target or re.match(r"^[a-z][a-z0-9+.-]*:", target, re.IGNORECASE):
                continue
            resolved = os.path.realpath(root / PurePosixPath(rel).parent / target)
            if os.path.commonpath([real_root, resolved]) != real_root or not os.path.exists(resolved):
                report.add(rel, f"broken local link '{match.group(1)}'", number)
        for match in GLOBAL_REFERENCE.finditer(line):
            tool, reference = match.group(1), match.group(2).rstrip(".,;:")
            if "..." in reference or any(c in reference for c in "<*{$"):
                continue
            if not reference.startswith(MANAGED_REFERENCE_PREFIXES[tool]):
                continue
            if not has_managed_source(root, f".{tool}/{reference.rstrip('/')}", managed):
                report.add(rel, f"reference ~/.{tool}/{reference} has no managed source", number)


def check_tool_neutral(rel: str, text: str, report: Report) -> None:
    for label, pattern in CORE_TOOL_SPECIFIC.items():
        for match in pattern.finditer(text):
            report.add(
                rel,
                f"tool-specific {label} '{match.group(0)}' in core/ (refer by name; tool details go in targets/)",
                line_of(text, match.start()),
            )


def check_text(root: Path, rel: str, text: str, managed: list[tuple[str, ...]], report: Report) -> None:
    for label, pattern in CREDENTIAL_PATTERNS.items():
        for match in pattern.finditer(text):
            report.add(rel, f"possible credential ({label}); value not shown", line_of(text, match.start()))
    for match in HOME_PATH.finditer(text):
        report.add(rel, "hardcoded machine-specific home path", line_of(text, match.start()))
    for match in PRODUCT_TERMS.finditer(text):
        report.add(rel, f"product/domain-specific term '{match.group(0)}'", line_of(text, match.start()))
    if rel.startswith(CORE_DIR):
        check_tool_neutral(rel, text, report)
    if rel.endswith(".md"):
        check_unsafe_prescriptions(rel, text, report)
        if rel.startswith(DELIVERY_RULE_SCOPE):
            check_obsolete_delivery_rules(rel, text, report)
        check_commit_convention(rel, text, report)
        check_links(root, rel, text, managed, report)


def parse_item_array(texts: dict[str, str], name: str, report: Report, fields: int = 2) -> list[tuple[str, ...]]:
    """Parses a "<source>|<destination>" Bash array such as RETIRED_ITEMS or MOVED_ITEMS, or,
    with fields=3, MANAGED_ITEMS with its owning targets."""
    text = texts.get(MANAGED_ITEMS_FILE)
    pattern = re.compile(ITEMS_BLOCK.format(name=name), re.MULTILINE | re.DOTALL)
    match = pattern.search(text) if text is not None else None
    if match is None:
        report.add(MANAGED_ITEMS_FILE, f"{name} array not found")
        return []
    if match.group(1) is None:
        return []
    items = []
    for offset, line in enumerate(match.group(1).split("\n")):
        if not line.strip() or line.strip().startswith("#"):
            continue
        entry = ITEM_ENTRY[fields].match(line)
        if entry is None:
            report.add(MANAGED_ITEMS_FILE, f"malformed {name} entry", line_of(text, match.start(1)) + offset)
            continue
        items.append(entry.groups())
    return items


def has_inventoried_content(source: str, candidates: list[str]) -> bool:
    """True when the inventory holds the file itself or anything below the directory."""
    prefix = source.rstrip("/") + "/"
    return any(rel == source or rel.startswith(prefix) for rel in candidates)


def check_retired_items(
    root: Path, candidates: list[str], texts: dict[str, str], managed_destinations: set[str], report: Report
) -> None:
    """A retired source must be gone (otherwise it is still managed) and its destination must
    not collide with a managed one (install would link it and uninstall would fight over it).

    "Gone" means absent from the inventory: Git-ignored leftovers such as `__pycache__/` stay
    on disk after the tracked files are removed and are not toolkit content. Below a
    compatibility link the inventory lists the link's target instead, so the path itself counts.

    A destination may repeat with different old sources (install.sh groups them by destination),
    but an identical entry would be planned twice."""
    seen: set[tuple[str, ...]] = set()
    for source, destination in parse_item_array(texts, "RETIRED_ITEMS", report):
        if (source, destination) in seen:
            report.add(MANAGED_ITEMS_FILE, f"retired entry '{source}|{destination}' is listed more than once")
        seen.add((source, destination))
        through_link = reached_through_compat_link(source) and os.path.lexists(root / source)
        if through_link or has_inventoried_content(source, candidates):
            report.add(MANAGED_ITEMS_FILE, f"retired source '{source}' still exists in the checkout")
        if destination in managed_destinations:
            report.add(MANAGED_ITEMS_FILE, f"retired destination '{destination}' collides with a managed destination")


def available_targets(texts: dict[str, str], report: Report) -> set[str]:
    match = AVAILABLE_TARGETS.search(texts.get(MANAGED_ITEMS_FILE) or "")
    if match is None:
        report.add(MANAGED_ITEMS_FILE, "AVAILABLE_TARGETS not found")
        return set()
    return set(match.group(1).split())


def reached_through_compat_link(rel: str) -> bool:
    return any(rel == link or rel.startswith(link + "/") for link in COMPAT_LINKS)


def check_moved_items(root: Path, texts: dict[str, str], managed: dict[str, str], report: Report) -> None:
    """A moved item's destination must still be managed, from a different source, and its old
    source may survive only through a compatibility link (otherwise it is still a real source)
    that resolves to the new source, so a machine that only pulls keeps loading the same file."""
    for source, destination in parse_item_array(texts, "MOVED_ITEMS", report):
        if destination not in managed:
            report.add(MANAGED_ITEMS_FILE, f"moved destination '{destination}' is not a managed destination")
        elif managed[destination] == source:
            report.add(MANAGED_ITEMS_FILE, f"moved source '{source}' is still the managed source of '{destination}'")
        if not os.path.lexists(root / source):
            continue
        if not reached_through_compat_link(source):
            report.add(MANAGED_ITEMS_FILE, f"moved source '{source}' still exists outside the compatibility links")
        elif destination in managed and os.path.realpath(root / source) != os.path.realpath(root / managed[destination]):
            report.add(MANAGED_ITEMS_FILE, f"moved source '{source}' does not resolve to the managed source of '{destination}'")


def check_compat_links(root: Path, candidates: list[str], report: Report) -> None:
    for rel, target in sorted(COMPAT_LINKS.items()):
        path = root / rel
        if not path.is_symlink() or os.readlink(path) != target:
            report.add(rel, f"compatibility link must be a symlink to '{target}'")
        elif not path.exists():
            report.add(rel, "compatibility link is dangling")
    for rel in candidates:
        if rel not in COMPAT_LINKS and not has_unsafe_parent(root, rel) and (root / rel).is_symlink():
            report.add(rel, "symlink is not a listed compatibility link")


def check_managed_items(root: Path, texts: dict[str, str], candidates: list[str], items: list, report: Report) -> None:
    targets = available_targets(texts, report)
    destinations: set[str] = set()
    for source, destination, owners in items:
        unknown = sorted(set(owners.split(",")) - targets)
        if unknown:
            report.add(MANAGED_ITEMS_FILE, f"managed item '{destination}' has unsupported targets: {', '.join(unknown)}")
        path = root / source
        if path.is_symlink() or not (path.is_file() or path.is_dir()) or has_unsafe_parent(root, source):
            report.add(MANAGED_ITEMS_FILE, f"managed source '{source}' is missing or unsafe")
        elif path.is_dir() and not has_inventoried_content(source, candidates):
            report.add(MANAGED_ITEMS_FILE, f"managed source directory '{source}' has no tracked content")
        if destination in destinations:
            report.add(MANAGED_ITEMS_FILE, f"duplicate managed destination '{destination}'")
        destinations.add(destination)
        if destination == BASE_CODEX_CONFIG:
            report.add(MANAGED_ITEMS_FILE, "managed items must never replace the base Codex config")
        skill = MANAGED_SKILL_DESTINATION.match(destination)
        if skill and skill.group(1) in RESERVED_SKILL_NAMES:
            report.add(MANAGED_ITEMS_FILE, f"managed skill '{skill.group(1)}' would replace a Claude Code built-in command")
    check_retired_items(root, candidates, texts, destinations, report)
    check_moved_items(root, texts, {destination: source for source, destination, _ in items}, report)
    check_managed_agents(set(items), report)


def check_managed_agents(managed: set[tuple[str, str, str]], report: Report) -> None:
    """A required or read-only role whose generated agent is outside MANAGED_ITEMS, for its target,
    would never be installed."""
    for role in sorted({*GENERATED_ROLES, *READ_ONLY_ROLES}):
        for rel, expected, target in (
            (f"{CLAUDE_AGENTS_DIR}/{role}.md", f".claude/agents/{role}.md", "claude"),
            (f"{CODEX_AGENTS_DIR}/{role}.toml", f".codex/agents/{role}.toml", "codex"),
        ):
            if (rel, expected, target) not in managed:
                report.add(MANAGED_ITEMS_FILE, f"agent '{rel}' must be managed as '{expected}' for the {target} target")


def check_generated(root: Path, report: Report) -> None:
    """dist/ must match what scripts/build_targets.py generates now."""
    try:
        found = build_targets.problems(root)
    except build_targets.BuildError as exc:
        report.add("dist", f"cannot generate the target files: {exc}")
        return
    except (OSError, ValueError) as exc:
        report.add("dist", f"cannot generate the target files ({type(exc).__name__})")
        return
    for rel, message in found:
        report.add(rel, f"{message}; run python3 scripts/build_targets.py")


def check_bash_syntax(root: Path, texts: dict[str, str], report: Report) -> None:
    for rel in sorted(texts):
        if not rel.endswith(".sh"):
            continue
        result = subprocess.run(["bash", "-n", str(root / rel)], capture_output=True)
        if result.returncode != 0:
            detail = result.stderr.decode("utf-8", "replace").strip().splitlines()
            report.add(rel, f"bash syntax error: {detail[0] if detail else 'unknown'}")


def check_executable_scripts(root: Path, report: Report) -> None:
    result = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-s", "-z", "--", *EXECUTABLE_SCRIPTS],
        check=True,
        capture_output=True,
    )
    # Entries are "<mode> <object> <stage>\t<path>".
    index_modes = {}
    for entry in result.stdout.decode("utf-8", "surrogateescape").split("\0"):
        if "\t" in entry:
            meta, rel = entry.split("\t", 1)
            index_modes[rel] = meta.split(" ", 1)[0]
    for rel in EXECUTABLE_SCRIPTS:
        try:
            info = os.lstat(root / rel)
        except FileNotFoundError:
            continue  # reported by check_required
        if stat.S_ISREG(info.st_mode) and not info.st_mode & stat.S_IXUSR:
            report.add(rel, "entry-point script must be executable (chmod +x)")
        if index_modes.get(rel, "100755") != "100755":
            report.add(rel, "entry-point script is tracked without the executable bit")


def validate(root: Path) -> Report:
    report = Report()
    texts, candidates = inventory(root, report)
    check_required(root, texts, report)
    check_executable_scripts(root, report)
    check_definitions(texts, candidates, report)
    check_read_only_agents(texts, report)
    check_codex_agents(texts, report)
    check_role_addenda(texts, candidates, report)
    check_review_pairs(root, texts, candidates, report)
    check_instrument_mentions(texts, report)
    check_skill_invocation_policy(texts, candidates, report)
    check_delegated_skills(root, texts, candidates, report)
    check_commit_table(texts, report)
    check_generated(root, report)
    check_compat_links(root, candidates, report)
    managed = parse_item_array(texts, "MANAGED_ITEMS", report, fields=3)
    check_managed_items(root, texts, candidates, managed, report)
    for rel, text in sorted(texts.items()):
        check_text(root, rel, text, managed, report)
    check_bash_syntax(root, texts, report)
    return report


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args(argv)
    root = args.root.resolve()
    try:
        subprocess.run(["git", "-C", str(root), "rev-parse", "--is-inside-work-tree"], check=True, capture_output=True)
    except (OSError, subprocess.CalledProcessError):
        print(redact(f"error: not a git working tree: {root}"), file=sys.stderr)
        return 2
    report = validate(root)
    for message in report.errors:
        print(f"ERROR {message}")
    if report.errors:
        print(f"validate: FAILED ({len(report.errors)} problem(s))")
        return 1
    print("validate: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
