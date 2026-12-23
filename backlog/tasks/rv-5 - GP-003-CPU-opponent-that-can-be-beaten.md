---
id: RV-5
title: '[GP-003] CPU opponent that can be beaten'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 19:49'
labels:
  - P1
  - size-S
  - lane-game
  - playtest-debt
milestone: m-3
dependencies:
  - RV-3
priority: high
type: feature
ordinal: 5000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The right line plays by itself, returns most balls and still makes mistakes.

## Why (user value)
The game is only fun if both sides can win.

## Scope
CPU controller that sends the same command as the player, with limits on speed, reaction time and aim held in the tuning resource.

## Out of scope
Difficulty levels, learning behavior.

## Verification
Failing GdUnit4 tests first, then the full suite and check. Simulate many seeded rallies headless.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The CPU uses only the shared paddle command and never moves faster than its limit
- [x] #2 Seeded simulations show it returning easy balls and missing some hard ones
- [x] #3 Its limits can be changed in the tuning resource without code changes
- [x] #4 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: RED captured (6 of 7 CPU tests failed on the stub), then GREEN. With the shipped limits the CPU returned about 98% of easy balls and 71% of the hardest over 400 seeded balls each. Matches between two CPUs last about 80 seconds. Whether that is fun is for RV-14.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
CPU controller with reaction time, speed limit and aim error from the tuning resource, using its own random source.
<!-- SECTION:FINAL_SUMMARY:END -->
