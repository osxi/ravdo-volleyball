---
id: RV-13
title: '[EN-004] Desktop builds for macOS, Windows and Linux'
status: To Do
assignee: []
created_date: '2026-12-23 19:26'
labels:
  - P2
  - size-M
  - lane-infra
milestone: m-4
dependencies:
  - RV-6
priority: medium
type: chore
ordinal: 13000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
A player can run the game without installing Godot.

## Why (user value)
Ready-made builds make the game easy to share.

## Scope
Export settings and one build command for three systems, with Godot's required license notices included.

## Out of scope
Code signing, app stores, publishing.

## Verification
Build all three, start the macOS build, and state which systems were not tested.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`

## Open questions
- [x] Should the first release include unsigned ready-made builds, or source only? Answer: unsigned builds.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [ ] #1 One command produces builds for macOS, Windows and Linux in an ignored folder
- [ ] #2 Development tools and tests are not in the builds
- [ ] #3 The required third-party license notices ship with the builds
- [ ] #4 The macOS build starts and plays a match, and untested systems are listed
- [ ] #5 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->
