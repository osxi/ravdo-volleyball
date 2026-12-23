---
id: RV-2
title: '[EN-001] Pinned toolchain and green baseline'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 19:44'
labels:
  - P0
  - size-M
  - lane-infra
milestone: m-1
dependencies:
  - RV-1
priority: high
type: chore
ordinal: 2000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
A developer can set up the tools and get a real passing check on a minimal Godot project.

## Why (user value)
Every later task relies on a check that actually runs.

## Scope
Setup command for GdUnit4 (checksum verified) and gdtoolkit; instructions for installing Godot; `project.godot` with an empty main scene; one real simulation test; ignore rules for `.godot/`, `addons/gdUnit4/` and build output; keep Godot from importing `reports/`.

## Out of scope
Gameplay, art, CI. Installing Godot on the human's machine needs their approval.

## Verification
Run setup from a clean clone. Break the test on purpose to prove check fails, then restore it.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 `.ravdo/ravdo setup` installs the pinned GdUnit4 and gdtoolkit versions and verifies the GdUnit4 checksum
- [x] #2 Godot 4.7.2 is confirmed to run the GdUnit4 suite, or the fallback is used and the research note updated
- [x] #3 A deliberately failing test makes check fail
- [x] #4 The smoke command starts the project headless without errors
- [x] #5 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Pinned setup script (GdUnit4 by checksum, gdtoolkit in a project venv). 2. Minimal Godot project and ignore rules. 3. Failing simulation test, then the smallest code to pass. 4. Prove check fails on a broken test; verify from a clean clone.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: setup, check, smoke and shot verified from a clean clone; the game also starts without setup. Bad checksum, failing test, type error, runtime error, bad formatting and a lint violation each fail as intended. Waiting on the human: regex (a gdtoolkit dependency) is Apache-2.0 AND CNRI-Python, and CNRI-Python is not on the license allowlist.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Pinned toolchain, strict checks and a tested paddle baseline. The human allowed regex as a development-only tool (CDR-0001). Results and gaps: CIR-0001.
<!-- SECTION:FINAL_SUMMARY:END -->
