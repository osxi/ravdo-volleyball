---
id: RV-3
title: '[GP-001] Playable match: rally, points, first to three'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 19:47'
labels:
  - P0
  - size-M
  - lane-game
  - playtest-debt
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
The player moves a line, bounces a ball against a second line in a plain window, and the first side to three points wins.

## Why (user value)
It proves the layers end to end and gives a real match to play early.

## Scope
Simulation of ball, two paddles, walls and bounce angles at a fixed tick; match states (serving, rally, finished), score and seeded serves; events for hits, points and the match end; tuning resource; keyboard controller (W/S and arrow keys); plain drawing and score. The right line follows the ball directly as a placeholder. Includes the former RV-4 (GP-002).

## Out of scope
Win-by-two rules, real CPU behavior, start and result screens, art, sound.

## Verification
Failing GdUnit4 tests first, then the full suite and check. Run the app and take a shot.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The left line moves with W/S and the up/down arrow keys and stays inside the field
- [x] #2 The ball bounces off walls and both lines, and the contact point changes its angle
- [x] #3 The ball does not pass through a line at its maximum speed (tested)
- [x] #4 The same seed and commands give the same result (tested)
- [x] #5 Simulation scripts use no nodes, input, rendering or clock
- [x] #6 A ball leaving either side gives the opposite side exactly one point
- [x] #7 Each point is followed by a short pause and a new serve
- [x] #8 The match ends as soon as one side reaches three points and names the winner
- [x] #9 The score is visible during play
- [x] #10 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Ball, bounces and scoring in game/sim, tests first. 2. Controllers in game/control. 3. Plain view and main scene. 4. Scene test, shot, check.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: RED captured (13 failing behavior tests against stubs), then GREEN. The scene test plays a full match headless. How it feels to play is covered by RV-14.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
A full match to three points runs in a plain window: swept collision, seeded serves, events, shared paddle command.
<!-- SECTION:FINAL_SUMMARY:END -->
