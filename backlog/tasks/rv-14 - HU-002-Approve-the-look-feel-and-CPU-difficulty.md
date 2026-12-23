---
id: RV-14
title: '[HU-002] Approve the look, feel and CPU difficulty'
status: To Do
assignee: []
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 20:04'
labels:
  - P1
  - size-S
  - lane-human
milestone: m-2
dependencies:
  - RV-6
  - RV-9
priority: high
type: human
ordinal: 14000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The human plays several matches and approves the game or lists changes.

## Why (user value)
Tests cannot judge whether the game is fun or looks good.

## Scope
Controls, ball speed, CPU difficulty, art and sound.

## Out of scope
New features.

## Verification
Play at least three matches from a fresh start.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The human has approved or commented on controls, difficulty, art and sound
- [ ] #2 Requested changes are filed as tasks
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: the human asked the agent to build all of the slices in one go. User-facing slices therefore continue past the playtest-debt threshold, and this task is the gate that covers them. On the same day the human allowed merging related tasks: RV-4 went into RV-3, RV-8 into RV-7 and RV-10 into RV-9.

Also covers RV-13 criterion 4: unzip build/dist/ravdo-volleyball-macos.zip (made by sh tools/build.sh), open the app and play one match to the result screen.
<!-- SECTION:NOTES:END -->
