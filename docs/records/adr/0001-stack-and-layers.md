---
id: decision-adr-1
title: 'ADR-0001: Stack and layers'
date: '2026-12-23'
status: accepted
---

# ADR-0001: Stack and layers

Status: accepted

**Context.** The project is a small public game and engineering sample. In the kickoff the human
chose a desktop Godot game under the MIT license, asked for the highest engineering quality, and
asked for a quick, simple MVP. The tools and layers below were proposed by the agent.

**Decision.**

*Stack.* Godot 4.7.2 with typed GDScript, GdUnit4 6.2.3 for tests, and gdtoolkit 4.8.0 for lint
and formatting. All are MIT. RV-2 confirms that these versions work together; Godot 4.7.1 is the
fallback. Evidence: `docs/research/2026-12-23-godot-toolchain-versions.md`.

*Development tools are fetched, not committed.* A setup command downloads GdUnit4 at the pinned
version, verifies its checksum, and puts it in the git-ignored `addons/gdUnit4/`. gdtoolkit is
installed at its pinned version. Playing the game needs only Godot.

*Layers.* Dependencies point one way, towards the simulation.

| Layer | Responsibility | May depend on |
| --- | --- | --- |
| Simulation (`game/sim/`) | Ball, paddles, bounces, score, match state | Tuning data only |
| Controllers (`game/control/`) | Turn keyboard input or CPU choices into paddle commands | Simulation state (read) |
| Presentation (`game/view/`) | Scenes, shaders, generated art, sound, interface text | Simulation state and events (read) |
| Main scene (`game/main.*`) | Creates the parts and advances the simulation at a fixed tick | All of the above |

- The simulation is plain scripts: no nodes, input, rendering or clock. It takes one command per
  paddle per tick, and one seeded random source is passed in.
- Player and CPU use the same command, so either side can be replaced without touching the rules.
- Art has its own seed, so visual changes never affect a match.
- Tuning values (speeds, sizes, CPU limits, points to win) live in a Godot resource file.

*Storage.* None. Nothing is saved between runs.

*Checks.* Simulation and CPU logic get headless unit tests. Scenes get a headless smoke run. A
human judges look and feel from screenshots and play.

**Alternatives.**

- *Browser game in TypeScript:* playable from a link, but the human chose desktop Godot.
- *Godot 4.8:* newest, but no GdUnit4 release lists support for it yet.
- *Godot's physics engine for the ball:* less code, but harder to test and to make repeatable.
- *C# in Godot:* stronger typing, but needs the .NET build and raises the barrier to contribute.
- *Committing GdUnit4:* works offline after cloning, but adds a large third-party tree to a small
  sample, and each file needs a license registry entry.

**Consequences.** Rules can be tested without a window, and a match can be replayed from its seed
and commands. The project has to write its own simple collision code. The first setup needs network
access. Moving to Godot 4.8 waits for a compatible GdUnit4 release.

**Links.** RV-1, RV-2

**Acceptance.** Accepted by the human on 2026-12-23 in the kickoff review, recorded in RV-1. This includes
GdUnit4 and gdtoolkit as development tools. Follow-up: RV-2.
