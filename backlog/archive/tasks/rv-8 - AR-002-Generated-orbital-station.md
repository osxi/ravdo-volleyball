---
id: RV-8
title: '[AR-002] Generated orbital station'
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
  - RV-7
priority: high
type: feature
ordinal: 8000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
A detailed space station orbits behind the play field.

## Why (user value)
It is the centerpiece the human asked for.

## Scope
Station built in code from modules, rings and solar panels, with lights and slow rotation.

## Out of scope
Station interaction, imported 3D models.

## Verification
Smoke run, a shot reviewed by the agent, and check. A human judges the look in HU-002.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The shape is clearly recognizable as a space station in a shot
- [ ] #2 It is generated in code from its own seed with no image or model files
- [ ] #3 It rotates or drifts slowly behind the play field
- [ ] #4 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: merged into RV-7 at the human's suggestion. All acceptance criteria moved there.
<!-- SECTION:NOTES:END -->
