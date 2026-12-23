---
id: RV-9
title: '[AR-003] Glowing lines, ball trail and score style'
status: To Do
assignee: []
created_date: '2026-12-23 19:26'
labels:
  - P1
  - size-S
  - lane-art
milestone: m-3
dependencies:
  - RV-4
  - RV-7
priority: high
type: feature
ordinal: 9000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The lines, ball and score look as if they belong in the space scene and stay easy to follow.

## Why (user value)
Hits and points should feel satisfying and read clearly.

## Scope
Glow, ball trail, hit and point effects driven by simulation events, styled score text.

## Out of scope
Changing any rule or speed.

## Verification
Smoke run, a shot reviewed by the agent, and check. A human judges the look in HU-002.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The ball and lines stand out from the backdrop in every reviewed shot
- [ ] #2 Hits and points trigger a short visible effect
- [ ] #3 Effects only read simulation events, and simulation tests pass unchanged
- [ ] #4 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->
