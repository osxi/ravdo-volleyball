---
id: RV-9
title: '[AR-003] Glow, trail, hit effects and generated sound'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 20:00'
labels:
  - P1
  - size-M
  - lane-art
  - playtest-debt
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
- [x] #1 The ball and lines stand out from the backdrop in every reviewed shot
- [x] #2 Hits and points trigger a short visible effect
- [x] #3 Effects only read simulation events, and simulation tests pass unchanged
- [x] #4 Line hits, wall hits, points and the match end have distinct sounds
- [x] #5 No audio files are added
- [x] #6 A key mutes and unmutes the sound
- [x] #7 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: RED captured for sounds, mute and effects. Simulation files and tests are unchanged from main. Full scene at 1080p: mean 2.75 ms, 99th percentile 13.87 ms. The agent cannot hear the sounds; tests only check that they differ, play and do not clip.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Glowing lines, trail, bursts, styled text and generated sounds, all driven by simulation events.
<!-- SECTION:FINAL_SUMMARY:END -->
