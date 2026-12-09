---
name: tech-writing
description: How the documentation of a change is written for its readers - user guides, README and setup guides, API and integration references, runbooks, release notes and changelog entries - verified against the sources, and the report to deliver. Read by the roles that document a change, never invoked on its own.
disable-model-invocation: true
---

# Technical writing

## Sources

Read the project's instructions, its documentation and style conventions, glossary and changelog format, then the changed code, tests and user-facing text that define the behavior you document. Code and tests are the source of truth; when existing documentation contradicts them, report the conflict and fix the documentation only within scope.

## How to work

1. Identify each reader, what they need to do and what they already know; write in the project's language and tone.
2. Lead with the task or outcome; use numbered steps for procedures, examples that run against the documented behavior, and the prerequisites, limits and errors the reader will meet.
3. Keep one source for each fact: link to the existing reference instead of copying it, and update every place that the change makes wrong.
4. Use synthetic data in examples; never include real secrets, tokens, internal hostnames or personal data.
5. For release notes and changelog entries, follow the project's format (for example Keep a Changelog under "Unreleased") and describe the change from the reader's point of view, not the implementation's.
6. Check what you can locally without running the application: links and anchors, references to files, commands and options that exist in the repository, and the project's documentation linters when it defines them.

## Output

Files changed and for which reader, a short summary of each change, conflicts found between documentation and behavior, text proposed for strings inside code, every check you ran with its result, and what remains undocumented or unverified.
