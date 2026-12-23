---
id: RV-4
title: '[GP-002] Points, serves and first to three'
status: To Do
assignee: []
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 19:45'
labels:
  - P0
  - size-S
  - lane-game
milestone: m-3
dependencies:
  - RV-3
priority: high
type: feature
ordinal: 4000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
A missed ball scores for the other side, and the match ends when one side has three points.

## Why (user value)
It turns a rally into a match with a result.

## Scope
Match states (serving, rally, finished), score, seeded serve direction, plain on-screen score, events for points and the match end.

## Out of scope
Win-by-two rules, start and result screens.

## Verification
Failing GdUnit4 tests first, then the full suite and check. Play a match to three.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 A ball leaving either side gives the opposite side exactly one point
- [ ] #2 Each point is followed by a short pause and a new serve
- [ ] #3 The match ends as soon as one side reaches three points and names the winner
- [ ] #4 The score is visible during play
- [ ] #5 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: merged into RV-3 at the human's suggestion. All acceptance criteria moved there.
<!-- SECTION:NOTES:END -->
