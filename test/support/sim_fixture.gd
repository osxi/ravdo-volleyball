class_name SimFixture
extends RefCounted
## Shared helpers for simulation tests.


static func shipped_tuning() -> MatchTuning:
	return (load("res://game/tuning.tres") as MatchTuning).duplicate() as MatchTuning


static func new_match(seed_value := 1, tuning := shipped_tuning()) -> SimMatch:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_value
	return SimMatch.new(tuning, rng)


## A match in mid-rally with the ball where the test wants it.
static func rally(position: Vector2, velocity: Vector2, tuning := shipped_tuning()) -> SimMatch:
	var current := new_match(1, tuning)
	current.state = SimMatch.State.RALLY
	current.ball_position = position
	current.ball_velocity = velocity
	return current


## Steps with still paddles until an event of this kind happens. Null if it never does.
static func run_until(current: SimMatch, kind: SimEvent.Kind, max_ticks := 2400) -> SimEvent:
	for i in max_ticks:
		for event in current.step(0.0, 0.0):
			if event.kind == kind:
				return event
	return null
