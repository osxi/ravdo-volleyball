---
id: RV-15
title: '[HU-003] Approve and publish the first release'
status: To Do
assignee: []
created_date: '2026-12-23T19:26:00Z'
updated_date: '2026-12-23T23:12:48Z'
field_updated_at:
  content: '2026-12-23T23:12:48.279Z'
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
workflow_history:
  - at: '2026-12-23T23:12:48Z'
    checked: {ac: [1]}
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
- [x] #1 The human has approved the repository location, visibility and release contents
- [ ] #2 The GitHub Actions check has passed on the published repository
- [ ] #3 A player can get and start the game from the public page
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: the repository is at osxi/ravdo-volleyball and stays private for now, by the human's decision. Before it goes public: ravdo v0.4.0 is released, and .ravdo/ here is upgraded to it. The human has nothing sensitive in ravdo; the wait is so that people see the improved version. An independent review of all commits found no other blocker. After the upgrade, review the new commits again and ask the human before changing visibility.

2026-12-23: ravdo v0.4.0 is released and .ravdo/ is upgraded to it. Still to do before going public: an independent review of the new commits, a test of the download links, and the human's explicit approval.

2026-12-23: the independent review of the new commits found no blocker, the human approved, and the repository is now public. Secret scanning with push protection, private vulnerability reporting and approval for outside contributors' workflow runs are on. Still to do: a passing check on the public repository, protection for main, and a test of the download links without a login.
<!-- SECTION:NOTES:END -->
