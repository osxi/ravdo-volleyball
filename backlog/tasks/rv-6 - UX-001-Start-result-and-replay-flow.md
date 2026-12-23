---
id: RV-6
title: '[UX-001] Start, result and replay flow'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 19:52'
labels:
  - P0
  - size-S
  - lane-game
  - playtest-debt
milestone: m-3
dependencies:
  - RV-3
  - RV-5
priority: high
type: feature
ordinal: 6000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
A player can go from opening the game to a finished match and play again without help.

## Why (user value)
This completes the first usable slice.

## Scope
Start prompt with controls, result message, replay, pause, and quit.

## Out of scope
Settings, saved scores, controller support.

## Verification
Tests for the state changes, a full manual match, shots of each screen, and check.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The opening screen shows the controls and how to start
- [x] #2 The result screen names the winner and offers a replay
- [x] #3 A replay starts at 0-0 without restarting the app
- [x] #4 The player can pause and quit from the keyboard
- [x] #5 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: RED captured for the flow (5 of 5 tests failed on the stub). The scene test was written with the wiring, so it has no RED. A scripted player finished a match in a real window and every screen was reviewed; no person has played it yet.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Title, pause, result and replay from the keyboard. .ravdo/ravdo shot now captures every screen.
<!-- SECTION:FINAL_SUMMARY:END -->
