---
id: RV-16
title: '[EN-005] Download link for the latest build'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-23 20:22'
updated_date: '2026-12-23 20:31'
labels:
  - P1
  - size-S
  - lane-infra
milestone: m-4
dependencies:
  - RV-13
priority: high
type: feature
ordinal: 16000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
A visitor can download the newest working build from the README.

## Why (user value)
Playing should not require installing Godot.

## Scope
After a successful check of main, the workflow builds the game and replaces the macOS file on a `latest-build` release. The README links to it.

## Out of scope
Windows and Linux downloads until someone has tried them, signing, versioned releases.

## Verification
Push, watch the workflow, download the file through the link and verify it.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The README links to macOS, Windows and Linux files that need no GitHub account once the repository is public
- [x] #2 Only a successful check of main replaces the files
- [x] #3 Only the publishing job can write to the repository
- [x] #4 The published files were downloaded through the links, and the macOS signature verified
- [x] #5 The Linux build starts on GitHub before it is published
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: the human asked to include the Windows and Linux builds. This replaces the scope note that left them out. The README says nobody has tried them yet.

2026-12-23: the published files were downloaded with the owner's GitHub login and match the links in the README; the macOS signature verified and that app started headless. The links have not been tried without a login, because the repository is private. An independent review found no blocker in the publishing job; its advice to upload before moving the tag and to skip outdated runs was followed. Nobody has tried the Windows build.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
Every successful check of main replaces the three downloads linked from the README.
<!-- SECTION:FINAL_SUMMARY:END -->
