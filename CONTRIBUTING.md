# Contributing

Fixes, ideas and experiments are welcome. The game is meant to stay small, so please open an issue
before starting on a large feature.

## Make a change

1. Set up as described in [docs/development.md](docs/development.md).
2. For a rule, a controller or the screen flow, write a failing test first. Tests live in `test/`
   and mirror `game/`.
3. Run `.ravdo/ravdo format`, then `.ravdo/ravdo check`. It must end with "All checks passed."
4. For anything you can see, run `.ravdo/ravdo shot` and look at the pictures in `reports/shot/`.
   It opens a window, and it also catches shader errors, which the tests cannot.

## Ground rules

- `game/sim/` holds the rules. It uses no nodes, input, rendering or clock, and gives the same
  match for the same seed and commands.
- Views read the match and react to its events. They never change it.
- Numbers that shape play belong in `game/tuning.tres`.
- Art and sound are generated. Please do not add image, model or audio files to the game.
- New dependencies need an MIT, Apache-2.0 or BSD license and a line in `CREDITS.md`.
- Do not commit screenshots. `docs/images/match.png` is the one exception. When the look changes,
  remake it with `.ravdo/ravdo shot`, then `sh tools/dev.sh frame`; see
  [docs/development.md](docs/development.md#readme-picture).

## How the project is run

Work is planned in `backlog/` and decisions are recorded in `docs/records/`. AI agents work on this
repository too; their rules are in `AGENTS.md`. You do not need any of that to send a change.
