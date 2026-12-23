---
id: RV-11
title: '[EN-002] Checks on GitHub Actions'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 20:01'
labels:
  - P2
  - size-S
  - lane-infra
milestone: m-1
dependencies:
  - RV-2
priority: medium
type: chore
ordinal: 11000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
Every push and pull request runs the same check as a developer's machine.

## Why (user value)
Contributors get fast, trusted feedback.

## Scope
One workflow that installs the pinned tools and runs the check and smoke commands, with minimal permissions and pinned actions.

## Out of scope
Release builds, pushing the repository.

## Verification
Validate the workflow locally where possible. A real run waits until the repository is pushed.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The workflow uses the same pinned versions and commands as local development
- [x] #2 Actions are pinned and the token is read-only
- [x] #3 The handoff says whether the workflow has actually run on GitHub
- [x] #4 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: this workflow has NOT run on GitHub, because the repository is not pushed. Checked locally: the YAML parses, the Linux Godot download matches its checksum, the pinned Python exists for the runner, and setup, check and smoke pass in a clean clone on macOS. RV-15 requires a passing run after the push.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
One read-only workflow with pinned actions, Godot checked by SHA-512, and the same three commands as local development.
<!-- SECTION:FINAL_SUMMARY:END -->
