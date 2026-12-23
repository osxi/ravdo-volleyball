---
id: RV-15
title: '[HU-003] Approve and publish the first release'
status: To Do
assignee: []
created_date: '2026-12-23 19:26'
labels:
  - P2
  - size-S
  - lane-human
milestone: m-2
dependencies:
  - RV-14
  - RV-11
  - RV-12
  - RV-13
priority: medium
type: human
ordinal: 15000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The human decides whether the repository and first release go public.

## Why (user value)
Publishing is external and hard to undo.

## Scope
Repository location and visibility, release contents, and a final privacy and license review.

## Out of scope
App stores, paid signing.

## Verification
The human reviews the release plan. An agent publishes only after explicit approval.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 The human has approved the repository location, visibility and release contents
- [ ] #2 The GitHub Actions check has passed on the published repository
- [ ] #3 A player can get and start the game from the public page
<!-- AC:END -->
