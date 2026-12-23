---
id: RV-7
title: '[AR-001] Generated space backdrop and orbital station'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 19:57'
labels:
  - P1
  - size-M
  - lane-art
  - playtest-debt
milestone: m-3
dependencies:
  - RV-2
priority: high
type: feature
ordinal: 7000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The game is played in front of a generated starfield, nebula and planet, with a detailed space station in orbit.

## Why (user value)
It sets the look that makes the game worth sharing. The station is the centerpiece the human asked for.

## Scope
Shader and script art with its own seed, slow movement, and enough contrast to leave room for play. The station is built in code from modules, rings and solar panels, with lights. Includes the former RV-8 (AR-002).

## Out of scope
Paddle and ball effects, station interaction, image files, imported 3D models.

## Verification
Smoke run, a shot reviewed by the agent, and check. A human judges the look in HU-002.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 Stars, a nebula and a planet are generated with no image files
- [x] #2 The same art seed gives the same backdrop and station
- [x] #3 The backdrop moves slowly and does not compete with the ball for attention
- [x] #4 It runs at 60 frames per second at 1080p on the development machine, with the measurement recorded
- [x] #5 The shape is clearly recognizable as a space station in a shot
- [x] #6 The station is generated in code with no image or model files
- [x] #7 The station rotates or drifts slowly behind the play field
- [x] #8 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: 1080p window on an Apple M5 Pro, vsync off, 8 seconds of play: mean 2.71 ms per frame, 99th percentile 12.35 ms, worst 20.21 ms (60 fps needs 16.67 ms). Slower graphics chips were not measured. The art tests were written after the art, so there is no RED. A deliberately broken shader makes the shot command fail.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Generated sky, planet and orbital station as a 3D scene behind the field, with a separate art seed.
<!-- SECTION:FINAL_SUMMARY:END -->
