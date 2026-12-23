---
id: doc-cir-1
title: 'CIR-0001: Toolchain and green baseline'
type: other
created_date: '2026-12-23'
---

# CIR-0001: Toolchain and green baseline

Status: done 2026-12-23 · Tasks: RV-2 · Decisions: ADR-0001, CDR-0001 · Commits: 5495273, ab1f88d

**Scope / outcome.** A developer can set up pinned tools and get a real check on a small Godot project.

**Changes.** `tools/dev.sh` wraps ravdo's Godot preset: pinned downloads, a fresh import and stricter
failures. Added `project.godot`, an empty main scene, the tuning resource and a tested paddle.

**Verification.**
- From a clean clone, `setup`, `check --jobs 4`, `smoke` and `shot` passed. Without setup, the game
  still started headless.
- A wrong assertion, a type error, a missing scene, a runtime error, bad formatting, a bad variable
  name and a wrong GdUnit4 checksum each failed as intended.
- RED was captured for the first paddle test only. The tuning test was written after the code.
- Not verified: Windows, Linux, GitHub Actions.

**Deviations.** None.

**Discoveries and limits.** GdUnit4 stops at the first failure without `--continue`. Godot can report
an error and still exit 0, so the script also reads its output.

**Follow-ups.** RV-3, RV-11.
