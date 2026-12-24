---
id: RV-17
title: '[EN-006] Upgrade ravdo to v0.6.0'
status: Done
assignee:
  - '@claude'
created_date: '2026-12-24T22:08:38Z'
updated_date: '2026-12-24T22:22:32Z'
field_updated_at:
  status: '2026-12-24T22:22:32.546Z'
  assignee: '2026-12-24T22:15:56.447Z'
  content: '2026-12-24T22:22:32.546Z'
labels:
  - P2
  - size-S
  - lane-infra
milestone: m-1
dependencies: []
references:
  - https://github.com/osxi/ravdo/releases/tag/v0.6.0
priority: medium
type: chore
ordinal: 17000
workflow_history:
  - at: '2026-12-24T22:08:38Z'
    status: To Do
  - at: '2026-12-24T22:15:56Z'
    from: To Do
    status: In Progress
  - at: '2026-12-24T22:18:50Z'
    checked: {ac: [1, 2, 3, 4]}
  - at: '2026-12-24T22:22:32Z'
    from: In Progress
    status: Done
    checked: {ac: [5]}
---

## Description

<!-- SECTION:DESCRIPTION:BEGIN -->
## Objective
The project runs on ravdo v0.6.0 (now v0.5.1), and the checks, the game and the downloads still work.

## Why (user value)
Contributors get faster commands and checks that say what they did not check. The project can also stop tracking ravdo's own files (183 today), which hide the game code in this engineering sample.

## Scope
- Run `.ravdo/ravdo upgrade --check`, `.ravdo/ravdo upgrade --to v0.6.0`, then `.ravdo/ravdo doctor`. The project is already on v0.5.1. No `ravdo.toml` key changed and no migration is needed.
- Expected in the upgrade: git stops tracking the record links in `backlog/decisions/` and `backlog/docs/` (they stay on disk).
- Since v0.5.1 `doctor` exits 1 when a preset tool or the GdUnit4 addon is missing. Run `.ravdo/ravdo setup` first in a new clone.
- Update the ravdo version in `CREDITS.md`, and regenerate the records index if `records check` asks for it.
- Once the upgrade is committed and checked, run `.ravdo/ravdo framework pin` as its own commit. Correct the `.ravdo/` row in `CREDITS.md`, and say in `docs/development.md` that the first ravdo command in a new clone needs the network. `tools/dev.sh` uses a path in `.ravdo/`, so it must be started through `.ravdo/ravdo`, as CI does today.

## Out of scope
A private workflow repository, a CI cache for the pinned files, rewriting git history, game changes.

## Verification
`doctor`, `check --full`, `smoke` and `shot` (look at the pictures). After the pin, also run `setup` and `check --full` in a fresh clone with `RAVDO_CACHE` set to an empty folder. Pushing is public and replaces the downloads: ask the human first, then watch both CI jobs.

## Decisions
None needed for the upgrade. ADR-0001 (`docs/records/adr/0001-stack-and-layers.md`) is not affected.

## Open questions
- [x] Also run `framework pin`, so that git tracks three ravdo files in place of about 180? Recommended: yes, it keeps the public repository about the game. The cost: the first ravdo command for a version on a machine, and each CI job that runs ravdo, fetches it from GitHub; an upgrade diff shows a checksum, not code. Git history does not get smaller. `framework commit` undoes it. Answer (2026-12-24, the human): yes, include the pin.
<!-- SECTION:DESCRIPTION:END -->

## Acceptance Criteria
<!-- AC:BEGIN -->
- [x] #1 `.ravdo/ravdo version` reports 0.6.0 and `doctor` reports no problems
- [x] #2 `check --full`, `smoke` and `shot` pass after the upgrade, and the pictures look the same as before
- [x] #3 `CREDITS.md` names ravdo 0.6.0
- [x] #4 Git tracks only ravdo's three pin files in `.ravdo/`, and setup and the full check pass in a fresh clone with an empty ravdo cache
- [x] #5 After an approved push, the check and publish-build jobs pass on main and the three README downloads still work
<!-- AC:END -->

## Implementation Plan

<!-- SECTION:PLAN:BEGIN -->
1. Upgrade to v0.6.0; run doctor, check --full, smoke and shot; compare pictures.
2. Update the version in CREDITS.md.
3. Pin the framework in its own commit and verify the pin against the release.
4. Correct CREDITS.md and docs/development.md for the pin.
5. Test a fresh clone with an empty ravdo cache.
<!-- SECTION:PLAN:END -->

## Implementation Notes

<!-- SECTION:NOTES:BEGIN -->
- `version` is 0.6.0 and `doctor` ends with "doctor: clean". It still notes that the worker sandbox is tested on Linux only; that setting was left alone.
- `check --full` ended with "All checks passed." and `smoke` and `shot` exited 0, both after the upgrade and after the pin. `shot` still prints its known warning about 2 leaked ObjectDB instances.
- Pictures before and after: title and rally are byte-identical. In the hit, point, paused and result pictures only the spark directions differ; `game/view/effects.gd` draws them from an unseeded random source.
- The record links left git and stay on disk. The records index needed no change.
- The pin has a version and a sha256 and no commit. The checksum and `.ravdo/ravdo` match a separate clone of the v0.6.0 release. Git tracks three files in `.ravdo/`.
- In a fresh clone with an empty `RAVDO_CACHE`, `setup` fetched ravdo, then `check --full` and `smoke` passed (macOS).
- `tools/build.sh` built all three zips in a clone where no ravdo command had run, so the publish-build job needs nothing else from `.ravdo/`. The workflow file is unchanged.
- Open: criterion 5 (push, both CI jobs, the README downloads).
<!-- SECTION:NOTES:END -->

## Final Summary

<!-- SECTION:FINAL_SUMMARY:BEGIN -->
The project is on ravdo 0.6.0 with a pinned framework: git tracks three files in .ravdo/ in place of 183. On 4b466b0 both CI jobs passed, with ravdo fetched from GitHub in the check job. The three README downloads work without a login and match GitHub's checksums. The Windows build has still never been started.
<!-- SECTION:FINAL_SUMMARY:END -->
