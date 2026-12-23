---
id: RV-7
title: '[AR-001] Generated space backdrop and orbital station'
status: To Do
assignee: []
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 19:45'
labels:
  - P1
  - size-M
  - lane-art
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
- [ ] #1 Stars, a nebula and a planet are generated with no image files
- [ ] #2 The same art seed gives the same backdrop and station
- [ ] #3 The backdrop moves slowly and does not compete with the ball for attention
- [ ] #4 It runs at 60 frames per second at 1080p on the development machine, with the measurement recorded
- [ ] #5 The shape is clearly recognizable as a space station in a shot
- [ ] #6 The station is generated in code with no image or model files
- [ ] #7 The station rotates or drifts slowly behind the play field
- [ ] #8 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->
