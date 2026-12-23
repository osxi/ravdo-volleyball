---
id: doc-cir-2
title: 'CIR-0002: First playable slice with generated art and sound'
type: other
created_date: '2026-12-23'
---

# CIR-0002: First playable slice with generated art and sound

Status: done 2026-12-23 · Tasks: RV-3, RV-5, RV-6, RV-7, RV-9 · Decisions: ADR-0001 · Commits: 49186b0, 74c7c3a, f8ce733, f93e3d2, and the RV-9 commit that adds this record

**Scope / outcome.** From a fresh start a player can open the game, play the CPU to three points, see
the result and play again. RV-4, RV-8 and RV-10 were merged into RV-3, RV-7 and RV-9 on the way.

**Changes.**
- `game/sim/`: the ball moves from contact to contact within a tick, so it cannot skip a paddle.
- `game/control/`: keyboard and CPU send the same command. The CPU has its own random source.
- `game/flow.gd`: screens, kept apart from the rules.
- `game/view/`: a 3D backdrop behind the 2D court, and effects and sounds driven by events.
- `tools/shot.gd`: a scripted match that captures every screen.

**Verification.**
- `check --full` and `smoke` passed after every task. RED was captured for the rules, CPU, screen flow,
  effects and sounds. The main scene, keyboard and art tests were written with or after the code.
- Deliberate breaks: a runtime error in a view fails `test`; a broken shader fails `shot`.
- 400 seeded balls each: the CPU returned about 98% of easy balls and 71% of the hardest.
- 1080p on an Apple M5 Pro, vsync off, 5 seconds: mean 2.75 ms per frame, 99th percentile 13.87 ms.
- Every captured screen was reviewed by the agent.
- Not verified: how it feels, sounds or looks to a person (RV-14); other operating systems; slower
  graphics chips; screens with a different shape.

**Deviations.** User-facing tasks continued past the playtest-debt threshold because the human asked
for all slices at once. RV-14 records this.

**Discoveries and limits.** `Side` is a built-in Godot enum, so the match uses `Player`. Headless runs
do not compile shaders; only `shot` does.

**Follow-ups.** RV-14.
