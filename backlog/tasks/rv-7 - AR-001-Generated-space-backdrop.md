---
id: RV-7
title: '[AR-001] Generated space backdrop'
status: To Do
assignee: []
created_date: '2026-12-23 19:26'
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
The game is played in front of a generated starfield, nebula and planet.

## Why (user value)
It sets the look that makes the game worth sharing.

## Scope
Shader and script art with its own seed, slow movement, and enough contrast to leave room for play.

## Out of scope
The station, paddle and ball effects, image files.

## Verification
Smoke run, a shot reviewed by the agent, and check. A human judges the look in HU-002.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Stars, a nebula and a planet are generated with no image files
- [ ] #2 The same art seed gives the same backdrop
- [ ] #3 The backdrop moves slowly and does not compete with the ball for attention
- [ ] #4 It runs at 60 frames per second at 1080p on the development machine, with the measurement recorded
- [ ] #5 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->
