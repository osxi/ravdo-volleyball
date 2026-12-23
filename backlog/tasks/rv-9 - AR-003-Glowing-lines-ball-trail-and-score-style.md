---
id: RV-9
title: '[AR-003] Glow, trail, hit effects and generated sound'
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
  - RV-3
  - RV-7
priority: high
type: feature
ordinal: 9000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The lines, ball and score look as if they belong in the space scene, and hits and points can be seen and heard.

## Why (user value)
Hits and points should feel satisfying and read clearly.

## Scope
Glow, ball trail, styled score text, and hit and point effects driven by simulation events. Short sounds made in code from the same events, and a mute key. Includes the former RV-10 (AU-001).

## Out of scope
Changing any rule or speed, music, audio files, volume settings.

## Verification
Test that events trigger sounds, smoke run, a shot reviewed by the agent, and check. A human judges look and sound in HU-002.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The ball and lines stand out from the backdrop in every reviewed shot
- [ ] #2 Hits and points trigger a short visible effect
- [ ] #3 Effects only read simulation events, and simulation tests pass unchanged
- [ ] #4 Line hits, wall hits, points and the match end have distinct sounds
- [ ] #5 No audio files are added
- [ ] #6 A key mutes and unmutes the sound
- [ ] #7 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->
