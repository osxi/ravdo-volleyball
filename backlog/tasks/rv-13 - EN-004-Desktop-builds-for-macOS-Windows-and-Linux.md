---
id: RV-13
title: '[EN-004] Desktop builds for macOS, Windows and Linux'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 20:18'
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
- [x] #1 One command produces builds for macOS, Windows and Linux in an ignored folder
- [x] #2 Development tools and tests are not in the builds
- [x] #3 The required third-party license notices ship with the builds
- [x] #4 The macOS build starts and plays a match, and untested systems are listed
- [x] #5 `.ravdo/ravdo check --jobs 4` prints All checks passed.
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: sh tools/build.sh makes all three zips in about 15 seconds once the templates are downloaded. The exported macOS app starts and draws the title screen (recorded frames), and its signature verifies as ad hoc. A full match was played from the exported game pack, but run by the regular Godot binary: macOS did not deliver a synthetic Enter key to the app. Criterion 4 stays open until a person plays the macOS app, which RV-14 now includes. Windows and Linux builds have never been started.

2026-12-23: the human was asked to play a match in the exported macOS app and reported that it works fine. The Windows and Linux builds have still never been started.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
One command builds zips for macOS, Windows and Linux with license notices. Only the macOS build has been tried.
<!-- SECTION:FINAL_SUMMARY:END -->
