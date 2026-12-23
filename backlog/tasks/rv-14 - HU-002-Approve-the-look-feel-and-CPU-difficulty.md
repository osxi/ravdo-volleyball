---
id: RV-14
title: '[HU-002] Approve the look, feel and CPU difficulty'
status: Done
assignee: []
created_date: '2026-12-23 19:26'
updated_date: '2026-12-23 20:18'
labels:
  - P1
  - size-S
  - lane-human
milestone: m-2
dependencies:
  - RV-6
  - RV-9
priority: high
type: human
ordinal: 14000
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The human plays several matches and approves the game or lists changes.

## Why (user value)
Tests cannot judge whether the game is fun or looks good. This gate is due because five finished tasks (RV-3, RV-5, RV-6, RV-7, RV-9) carry playtest-debt. What was built and what was not verified: CIR-0002 and CIR-0003 in `docs/records/cir/`.

## Scope
Controls, ball speed, CPU difficulty, art and sound.

## Out of scope
New features.

## Verification
Run `.ravdo/ravdo run` in the project folder and press Enter. Play at least three matches. Write findings in the notes of this task, or tell an agent.

- Controls and ball: move with W/S and the arrow keys. Good: the line reacts at once, bounces feel fair, and hits near the ends send the ball off steeply.
- CPU: try to win. Good: you win some matches and lose some. Its limits are the cpu_ values in `game/tuning.tres`.
- Readability: watch the ball cross the planet and the station. Good: you never lose sight of it.
- Look: watch the title screen for a while. Good: the station, planet and nebula look striking and move slowly.
- Sound: listen to a line hit, a wall hit, a point and the match end, then press M twice. Good: four pleasant, distinct sounds, and M silences and restores them.
- Flow: press P during a rally, resume, finish a match, press Enter to replay. Good: the result names the winner and the replay starts at 0-0.
- Exported app (closes RV-13 criterion 4): run `sh tools/build.sh`, unzip `build/dist/ravdo-volleyball-macos.zip`, open the app and play one match to the result screen.

## Decisions
ADR-0001: `docs/records/adr/0001-stack-and-layers.md`
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 The human has approved or commented on controls, difficulty, art and sound
- [x] #2 Requested changes are filed as tasks
<!-- AC:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
2026-12-23: the human asked the agent to build all of the slices in one go. User-facing slices therefore continue past the playtest-debt threshold, and this task is the gate that covers them. On the same day the human allowed merging related tasks: RV-4 went into RV-3, RV-8 into RV-7 and RV-10 into RV-9.

Also covers RV-13 criterion 4: unzip build/dist/ravdo-volleyball-macos.zip (made by sh tools/build.sh), open the app and play one match to the result screen.

2026-12-23: the human played the game with .ravdo/ravdo run and said it "feels and looks great". No changes requested. This covers RV-3, RV-6 and RV-7. Not mentioned yet: CPU difficulty (RV-5), sound (RV-9) and a match in the exported macOS app (RV-13 criterion 4).

2026-12-23: the human found the CPU "impossibly difficult" and chose to keep it that way, so do not soften the cpu_ values in game/tuning.tres without asking. Sound is "great". The exported macOS app "works fine". No changes requested, so there are no follow-up tasks.
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The human approved the feel, look, sound and CPU difficulty as they are.
<!-- SECTION:FINAL_SUMMARY:END -->
