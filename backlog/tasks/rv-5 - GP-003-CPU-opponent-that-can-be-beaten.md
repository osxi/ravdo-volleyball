---
id: RV-5
title: '[GP-003] CPU opponent that can be beaten'
status: To Do
assignee: []
created_date: '2026-12-23 19:26'
labels:
  - P1
  - size-S
  - lane-game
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
- [ ] #1 The CPU uses only the shared paddle command and never moves faster than its limit
- [ ] #2 Seeded simulations show it returning easy balls and missing some hard ones
- [ ] #3 Its limits can be changed in the tuning resource without code changes
- [ ] #4 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->
