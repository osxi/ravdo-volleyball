---
id: RV-18
title: '[AR-004] README picture in a Mac window frame'
status: To Do
assignee: []
created_date: '2026-12-24T22:22:55Z'
labels:
  - P2
  - size-S
  - lane-art
milestone: m-1
dependencies: []
priority: medium
type: feature
ordinal: 18000
workflow_history:
  - at: '2026-12-24T22:22:55Z'
    status: To Do
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The README picture shows the game in a drawn Mac-style window, so a visitor sees at once that it is a desktop game.

## Why (user value)
The picture is the first thing a visitor sees. The human asked for the look of a real Mac window.

## Scope
- A script in `tools/` draws the frame around a picture from `.ravdo/ravdo shot`: a title bar with red, yellow and green buttons, the centered title "ravdo-volleyball", rounded corners and a soft shadow on a transparent background.
- The game picture inside is the real one: not retouched, and not cropped beyond the rounded corners.
- It uses Godot, which the project already needs. No new dependency, no Apple artwork or fonts, no screen recording.
- Replace `docs/images/match.png`, keep its path, and check the README alt text. Say in the contributor docs how to remake the picture.

## Out of scope
A real screen capture, other pictures, an animated picture, game changes, the title bar of the real game window.

## Verification
Look at the picture on GitHub's light (#ffffff) and dark (#0d1117) backgrounds, at full size and at about 830 px wide. Run `check --full`. The human approves the picture before it is pushed.

## Decisions
ADR-0001 (`docs/records/adr/0001-stack-and-layers.md`) is not affected. `docs/images/match.png` stays the one committed screenshot (CIR-0003).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The README picture shows the unretouched game picture in a drawn window with three buttons, the title, rounded corners and a shadow
- [ ] #2 The corners and shadow look clean on GitHub's light and dark backgrounds
- [ ] #3 One documented command remakes the picture from a new shot, with no new dependency
- [ ] #4 `check --full` passes
- [ ] #5 The human has approved the picture before it is pushed
<!-- AC:END -->
