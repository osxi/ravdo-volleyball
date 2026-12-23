extends GdUnitTestSuite
## The CPU over many seeded balls and matches. Bounds are loose on purpose: they pin down "good
## but beatable", not one exact tuning.

const LEFT := SimMatch.Player.LEFT
const RIGHT := SimMatch.Player.RIGHT
const BALLS := 200

var _tuning: MatchTuning


func before_test() -> void:
	_tuning = SimFixture.shipped_tuning()


func _cpu(side: SimMatch.Player, seed_value: int) -> CpuController:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_value
	return CpuController.new(side, rng)


## Share of balls the CPU returns, sent from the other paddle at this speed and up to this angle.
func _return_rate(speed: float, max_angle: float) -> float:
	var random := RandomNumberGenerator.new()
	random.seed = 99
	var returned := 0
	for i in BALLS:
		var angle := deg_to_rad(random.randf_range(-max_angle, max_angle))
		var start := Vector2(100.0, random.randf_range(100.0, _tuning.field_size.y - 100.0))
		var current := SimFixture.rally(start, Vector2.from_angle(angle) * speed, _tuning)
		if _returns(current, _cpu(RIGHT, i)):
			returned += 1
	return float(returned) / BALLS


func _returns(current: SimMatch, cpu: CpuController) -> bool:
	while current.state == SimMatch.State.RALLY:
		for event in current.step(0.0, cpu.command(current)):
			if event.kind == SimEvent.Kind.PADDLE_HIT:
				return true
	return false


func test_returns_nearly_all_easy_balls() -> void:
	assert_float(_return_rate(_tuning.ball_start_speed, 10.0)).is_greater_equal(0.95)


func test_misses_some_hard_balls_but_not_all() -> void:
	var rate := _return_rate(_tuning.ball_max_speed, _tuning.max_bounce_angle)
	assert_float(rate).is_between(0.25, 0.85)


func test_never_moves_faster_than_its_limit() -> void:
	var limit := _tuning.cpu_speed * SimMatch.TICK
	var cpu := _cpu(RIGHT, 3)
	var player := FollowController.new(LEFT)
	var current := SimFixture.new_match(3, _tuning)
	var fastest := 0.0
	for i in 5000:
		var before := current.paddles[RIGHT].y
		current.step(player.command(current), cpu.command(current))
		fastest = maxf(fastest, absf(current.paddles[RIGHT].y - before))
	assert_float(fastest).is_between(limit * 0.9, limit * 1.001)


func test_waits_for_its_reaction_time() -> void:
	var start := Vector2(200.0, 100.0)
	var current := SimFixture.rally(start, Vector2(_tuning.ball_start_speed, 0.0), _tuning)
	var cpu := _cpu(RIGHT, 1)
	var ticks := 0
	while cpu.command(current) == 0.0 and ticks < 1000:
		current.step(0.0, 0.0)
		ticks += 1
	assert_float(ticks * SimMatch.TICK).is_equal_approx(_tuning.cpu_reaction_time, 0.02)


func test_limits_come_from_the_tuning() -> void:
	var shipped := _return_rate(_tuning.ball_max_speed, _tuning.max_bounce_angle)
	_tuning.cpu_speed = 60.0
	var slow := _return_rate(_tuning.ball_max_speed, _tuning.max_bounce_angle)
	assert_float(slow).is_less(shipped)
	_tuning.cpu_speed = _tuning.paddle_speed
	_tuning.cpu_reaction_time = 0.0
	_tuning.cpu_aim_error = 0.0
	var perfect := _return_rate(_tuning.ball_max_speed, _tuning.max_bounce_angle)
	assert_float(perfect).is_greater(shipped)


func test_matches_end_and_both_sides_can_win() -> void:
	var wins := [0, 0]
	for i in 40:
		var current := _play(i, _cpu(LEFT, i + 1000), _cpu(RIGHT, i))
		assert_int(current.state).is_equal(SimMatch.State.FINISHED)
		wins[current.winner] += 1
	assert_int(wins[LEFT]).is_greater_equal(8)
	assert_int(wins[RIGHT]).is_greater_equal(8)


func test_a_strong_player_beats_it_in_reasonable_time() -> void:
	var wins := 0
	for i in 20:
		var current := _play(i, FollowController.new(LEFT), _cpu(RIGHT, i))
		assert_int(current.state).is_equal(SimMatch.State.FINISHED)
		if current.winner == LEFT:
			wins += 1
	assert_int(wins).is_greater_equal(14)


## Plays a whole match, or at most ten simulated minutes of it.
func _play(seed_value: int, left: PaddleController, right: PaddleController) -> SimMatch:
	var current := SimFixture.new_match(seed_value, _tuning)
	for i in roundi(600.0 / SimMatch.TICK):
		if current.state == SimMatch.State.FINISHED:
			break
		current.step(left.command(current), right.command(current))
	return current
