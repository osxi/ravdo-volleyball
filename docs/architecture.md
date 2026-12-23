# Architecture

The rules know nothing about the screen. Everything else depends on the rules, never the other way
around. [ADR-0001](records/adr/0001-stack-and-layers.md) explains why.

| Folder | What it does | May use |
| --- | --- | --- |
| `game/sim/` | Ball, paddles, score, match state | Tuning values |
| `game/control/` | Decides how each paddle moves | The match, read only; keyboard input; the CPU's own random source |
| `game/view/` | Court, effects, text, sound, backdrop | The match and its events, read only; the current screen |
| `game/flow.gd` | Title, playing, paused, result | Nothing |
| `game/main.gd` | Creates the parts and runs the ticks | All of the above |

## One tick

Godot calls `Main._physics_process` 120 times per second. Each call does this:

1. Ask both controllers for a command, from -1 (full speed up) to 1 (full speed down).
2. Call `SimMatch.step(left, right)`. It advances the match by exactly 1/120 second and returns a
   list of `SimEvent`: serve, wall hit, paddle hit, point, match end.
3. Hand each event to the views, which draw a burst, play a sound or update the score.

`MatchView` draws between the last two ticks, so motion stays smooth at any refresh rate.

## Details worth knowing

- **Fast balls.** `SimMatch` moves the ball from one contact to the next inside a tick, so it cannot
  jump over a paddle at any speed.
- **Repeatable matches.** The match draws its serves from one seeded random source. The CPU has its
  own source, so the same seed and commands always replay the same match.
- **Art seed.** `Backdrop` has a separate seed. Changing the scenery never changes a match.
- **Backdrop.** The sky, planet and station are a small 3D scene. The court is 2D and drawn on top.
- **Sounds.** `Sounds` computes its waveforms once, when the game starts.

## Example: add another controller

A controller extends `PaddleController` and returns a command. This one copies the other side's
paddle. Save it as `game/control/mirror_controller.gd`:

```gdscript
class_name MirrorController
extends PaddleController
## Copies the height of the opponent's paddle.


func command(current: SimMatch) -> float:
	var target := current.paddles[SimMatch.opponent(side)].y
	var full_step := current.tuning.paddle_speed * SimMatch.TICK
	return clampf((target - current.paddles[side].y) / full_step, -1.0, 1.0)
```

Then give it a side in `Main.start_match`:

```gdscript
controllers = [
	KeyboardController.new(SimMatch.Player.LEFT),
	MirrorController.new(SimMatch.Player.RIGHT),
]
```

Nothing else changes. To test a controller without a window, step a match with it, as
`test/control/cpu_controller_test.gd` does.
