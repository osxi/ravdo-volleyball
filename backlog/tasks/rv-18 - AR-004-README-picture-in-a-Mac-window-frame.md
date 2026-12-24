---
id: RV-18
title: '[AR-004] README picture in a Mac window frame'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-24T22:22:55Z'
updated_date: '2026-12-24T22:28:07Z'
field_updated_at:
  status: '2026-12-24T22:28:07.509Z'
  assignee: '2026-12-24T22:24:35.188Z'
  content: '2026-12-24T22:28:07.509Z'
labels:
  - P2
  - size-S
  - lane-art
milestone: m-1
dependencies: []
priority: medium
type: feature
ordinal: 18000
workflow_history:
  - at: '2026-12-24T22:22:55Z'
    status: To Do
  - at: '2026-12-24T22:24:35Z'
    from: To Do
    status: In Progress
  - at: '2026-12-24T22:26:17Z'
    checked: {ac: [1, 2, 3, 4]}
  - at: '2026-12-24T22:28:07Z'
    from: In Progress
    status: Done
    checked: {ac: [5]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The README picture shows the game in a drawn Mac-style window, so a visitor sees at once that it is a desktop game.

## Why (user value)
The picture is the first thing a visitor sees. The human asked for the look of a real Mac window.

## Scope
- A script in `tools/` draws the frame around a picture from `.ravdo/ravdo shot`: a title bar with red, yellow and green buttons, the game's name as the centered title, rounded corners and a soft shadow on a transparent background.
- The game picture inside is the real one: not retouched, and not cropped beyond the rounded corners.
- It uses Godot, which the project already needs. No new dependency, no Apple artwork or fonts, no screen recording.
- Replace `docs/images/match.png`, keep its path, and check the README alt text. Say in the contributor docs how to remake the picture.

## Out of scope
A real screen capture, other pictures, an animated picture, game changes, the title bar of the real game window.

## Verification
Look at the picture on GitHub's light (#ffffff) and dark (#0d1117) backgrounds, at full size and at about 830 px wide. Run `check --full`. The human approves the picture before it is pushed.

## Decisions
ADR-0001 (`docs/records/adr/0001-stack-and-layers.md`) is not affected. `docs/images/match.png` stays the one committed screenshot (CIR-0003).
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The README picture shows the unretouched game picture in a drawn window with three buttons, the title, rounded corners and a shadow
- [x] #2 The corners and shadow look clean on GitHub's light and dark backgrounds
- [x] #3 One documented command remakes the picture from a new shot, with no new dependency
- [x] #4 `check --full` passes
- [x] #5 The human has approved the picture before it is pushed
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Add tools/frame.gd: render the title bar with Godot, then assemble the window, hairline and shadow around an untouched shot.
2. Add 'sh tools/dev.sh frame' as the one command.
3. Review on light and dark backgrounds, compare pixels, replace docs/images/match.png.
4. Update CONTRIBUTING.md, docs/development.md and the README alt text; run check --full and smoke.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
tools/frame.gd draws the window; sh tools/dev.sh frame remakes docs/images/match.png (1354x842, 738849 bytes) from reports/shot/3-hit.png.
Compared with the source shot: 0 different pixels outside the two bottom corners, 121 inside them. The outermost pixels are fully transparent, so the shadow is not cut off.
Looked at it on #ffffff and #0d1117, at full size, 830 px wide and enlarged: no fringes. On #0d1117 the shadow barely shows; the border marks the window's edge.
check --full: All checks passed. smoke: exit 0. A shot run left match.png unchanged.
No failing test was written first; the pixel comparison was a one-time script and is not in the repo.
Open: the human has to approve the picture before it is pushed.

The human approved the picture and asked for the real window title. The title is now the game's name from project.godot, "Ravdo Volleyball"; the picture was remade from the same shot.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The README picture shows the unretouched game picture in a drawn Mac-style window, made by sh tools/dev.sh frame from a shot. The human approved it.
<!-- SECTION:FINAL_SUMMARY:END -->
