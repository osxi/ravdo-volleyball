# Vision

> Status: **accepted** in the kickoff review on 2026-12-23. This is the design intent; the authoritative plan is the board
> (`.ravdo/ravdo backlog board`). Written during the kickoff (`.ravdo/docs/process/kickoff.md`).

## Purpose

A small, striking desktop game that doubles as an engineering sample. Two glowing lines bounce a
ball back and forth in front of an orbital space station. The first side to three points wins.
The code should be as worth reading as the game is to play.

## Users and their jobs

- **Players** who find it on GitHub want to start it, play a quick match and share it.
- **Developers** want to read, run, test and extend a well-made small Godot project.

## Pillars

1. **Exemplary engineering.** Clear layers, typed code, meaningful tests, short docs.
2. **Simple play.** One rule set, understood within seconds.
3. **Generated space art.** The backdrop, station and effects are drawn by code and shaders,
   with no image files.

## Main journey

1. Open the game and see the station in orbit behind a start prompt.
2. Play as player 1 (left line, keyboard) against the CPU (right line).
3. A missed ball gives the other side a point, then play restarts with a new serve.
4. The first side to three points wins. The result shows, with the choice to play again.

## First usable slice

One complete match against the CPU, from start prompt to result to replay, with generated art.
It runs from the Godot project on a desktop.

A few short generated sound effects are included. Ready-made macOS, Windows and Linux
builds on GitHub Releases come right after this slice, unsigned.

## Non-goals

For the first version: online or two-player modes, power-ups, saved scores or settings, music,
mobile, web and controller support. Accounts, data collection and paid services are out entirely.
