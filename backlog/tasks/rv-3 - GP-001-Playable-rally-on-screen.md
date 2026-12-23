---
id: RV-3
title: '[GP-001] Playable rally on screen'
status: To Do
assignee: []
created_date: '2026-12-23 19:26'
labels:
  - P0
  - size-M
  - lane-game
milestone: m-3
dependencies:
  - RV-2
priority: high
type: feature
ordinal: 3000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The player moves a line and bounces a ball against a second line in a plain window.

## Why (user value)
It proves the layers end to end and gives something to play early.

## Scope
Simulation of ball, two paddles, walls and bounce angles at a fixed tick; tuning resource; keyboard controller (W/S and arrow keys); plain drawing. The right line follows the ball directly as a placeholder.

## Out of scope
Scoring, real CPU behavior, art, sound.

## Verification
Failing GdUnit4 tests first, then the full suite and check. Run the app and take a shot.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The left line moves with W/S and the up/down arrow keys and stays inside the field
- [ ] #2 The ball bounces off walls and both lines, and the contact point changes its angle
- [ ] #3 The ball does not pass through a line at its maximum speed (tested)
- [ ] #4 The same seed and commands give the same result (tested)
- [ ] #5 Simulation scripts use no nodes, input, rendering or clock
- [ ] #6 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->
