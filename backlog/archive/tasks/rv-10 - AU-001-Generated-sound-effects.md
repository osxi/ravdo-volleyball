---
id: RV-10
title: '[AU-001] Generated sound effects'
status: To Do
assignee: []
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 19:45'
labels:
  - P2
  - size-S
  - lane-art
milestone: m-3
dependencies: []
priority: medium
type: feature
ordinal: 10000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
Hits, points and the match end each have a short sound made in code.

## Why (user value)
Sound makes a simple game feel responsive.

## Scope
Generated effects triggered by simulation events, and a mute key.

## Out of scope
Music, audio files, volume settings.

## Verification
Test that events trigger sounds, plus check. A human judges the sound in HU-002.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 Line hits, wall hits, points and the match end have distinct sounds
- [ ] #2 No audio files are added
- [ ] #3 A key mutes and unmutes the sound
- [ ] #4 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: merged into RV-9 at the human's suggestion. All acceptance criteria moved there.
<!-- SECTION:NOTES:END -->
