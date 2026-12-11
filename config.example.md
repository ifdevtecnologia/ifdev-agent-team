# Toolkit settings v1
<!-- Your personal settings of the ifdev agent team toolkit. Only you edit this file, by hand. -->
<!-- The guide is docs/second-ai.md in the checkout of the toolkit. -->
<!-- Check it with: python3 -I -S -B ~/.local/share/ifdev-agent-team/settings/toolkit_settings.py check -->
<!-- A line between comment marks is an example: remove the marks and the space after and before them to use it. -->

## AIs
- [ ] Claude
- [ ] Codex
<!-- - [ ] Cursor -->
<!-- - [ ] Antigravity -->

## Phases
<!-- An AI named in a phase must be ticked in ## AIs. With Claude conducting, a Claude phase passes its model (sonnet, opus, haiku or fable) and effort to each role of the phase. With Codex conducting, a Codex phase passes any model of your account's catalog, checked only when a role starts. -->
<!-- The effort auto follows the task's estimate in story points: medium up to 3, high up to 8, xhigh at 13. -->
<!-- - Architecture: Claude, model `opus`, effort `high` -->
<!-- - Review: Claude, model `sonnet`, effort `auto` -->
<!-- - Implementation: Claude -->
<!-- With Claude conducting, a Review or Architecture line that names Codex, such as Review: Codex, effort `auto`, makes Codex run that phase's roles in place of Claude's, in an allowed project. -->

## Second validation
<!-- The AI named here must be ticked in ## AIs. -->
<!-- Testing checks the change against the acceptance criteria in each Testing cycle; with the new-tests line it may also propose new test files, written only once the team's reviewer approves them. -->
<!-- A Testing line ticked before this release now runs in each qa cycle of an allowed project and runs the project's tests, whose output goes to the provider; untick it to keep it off. -->
<!-- A new-tests line ticked before this release now lets it propose new test files in each qa cycle, which the qa agent runs once approved; untick it to keep them out. -->
<!-- - [x] Architecture: Codex, model `codex-model-name`, effort `high` -->
<!-- - [x] Review: Codex, model `codex-model-name`, effort `medium` -->
<!-- - [x] Testing: Codex -->
<!-- - [ ] Testing may write new tests -->

## Limits
- Timeout: 20 minutes

## Projects
<!-- - [x] `/srv/code/app` origin `github.com/example/app` -->
<!-- - [x] `/srv/code/no-remote` origin `none` -->
<!-- - [ ] `/srv/code/client-app` -->

## Process metrics
<!-- - Local directory: `/srv/process-metrics` -->

## Notifications
- Desktop: on
- Sound: on

## Benchmark
<!-- - Runs directory: `/srv/benchmark/runs` -->
<!-- - Tasks directory: `/srv/benchmark/tasks` -->
