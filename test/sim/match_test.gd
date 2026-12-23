extends GdUnitTestSuite
## Serves, points, the end of a match and repeatability.

const LEFT := SimMatch.Player.LEFT
const RIGHT := SimMatch.Player.RIGHT

var _tuning: MatchTuning
var _center: Vector2


func before_test() -> void:
	_tuning = SimFixture.shipped_tuning()
	_center = _tuning.field_size / 2.0


## A ball about to leave past the given side, out of the paddle's reach.
func _leaving(side: SimMatch.Player, scores: Array[int] = [0, 0]) -> SimMatch:
	var toward := -1.0 if side == LEFT else 1.0
	var current := SimFixture.rally(Vector2(_center.x, 30.0), Vector2(900.0 * toward, 0.0))
	current.scores = scores
	return current


func test_waits_before_the_serve() -> void:
	var current := SimFixture.new_match()
	var ticks := 0
	while current.state == SimMatch.State.SERVING and ticks < 1000:
		assert_vector(current.ball_position).is_equal(_center)
		current.step(0.0, 0.0)
		ticks += 1
	assert_float(ticks * SimMatch.TICK).is_equal_approx(_tuning.serve_delay, 0.02)
	assert_int(current.state).is_equal(SimMatch.State.RALLY)
	assert_float(current.ball_velocity.length()).is_equal_approx(_tuning.ball_start_speed, 0.01)


func test_serves_go_both_ways_and_stay_shallow() -> void:
	var sides := {}
	for seed_value in 40:
		var current := SimFixture.new_match(seed_value)
		var serve := SimFixture.run_until(current, SimEvent.Kind.SERVE)
		assert_object(serve).is_not_null()
		var velocity := current.ball_velocity
		assert_int(serve.side).is_equal(LEFT if velocity.x < 0.0 else RIGHT)
		var angle := rad_to_deg(atan2(absf(velocity.y), absf(velocity.x)))
		assert_float(angle).is_less_equal(_tuning.serve_angle + 0.01)
		sides[serve.side] = true
	assert_int(sides.size()).is_equal(2)


func test_a_ball_leaving_gives_the_other_side_exactly_one_point() -> void:
	for side: SimMatch.Player in [LEFT, RIGHT]:
		var current := _leaving(side)
		var points := 0
		for i in 200:
			for event in current.step(0.0, 0.0):
				if event.kind == SimEvent.Kind.POINT:
					points += 1
					assert_int(event.side).is_equal(1 - side)
			if current.state == SimMatch.State.RALLY and points > 0:
				break
		assert_int(points).is_equal(1)
		assert_int(current.scores[1 - side]).is_equal(1)
		assert_int(current.scores[side]).is_equal(0)


func test_a_point_is_followed_by_a_pause_and_a_new_serve() -> void:
	var current := _leaving(LEFT)
	SimFixture.run_until(current, SimEvent.Kind.POINT)
	assert_int(current.state).is_equal(SimMatch.State.SERVING)
	assert_vector(current.ball_position).is_equal(_center)
	assert_object(SimFixture.run_until(current, SimEvent.Kind.SERVE)).is_not_null()


func test_the_third_point_ends_the_match_and_names_the_winner() -> void:
	for side: SimMatch.Player in [LEFT, RIGHT]:
		var current := _leaving(side, [2, 2])
		var end := SimFixture.run_until(current, SimEvent.Kind.MATCH_END)
		assert_object(end).is_not_null()
		assert_int(end.side).is_equal(1 - side)
		assert_int(current.winner).is_equal(1 - side)
		assert_int(current.state).is_equal(SimMatch.State.FINISHED)


func test_two_points_do_not_end_the_match() -> void:
	var current := _leaving(LEFT, [0, 1])
	assert_object(SimFixture.run_until(current, SimEvent.Kind.POINT)).is_not_null()
	assert_int(current.state).is_equal(SimMatch.State.SERVING)


func test_nothing_happens_after_the_end() -> void:
	var current := _leaving(LEFT, [0, 2])
	SimFixture.run_until(current, SimEvent.Kind.MATCH_END)
	assert_int(current.state).is_equal(SimMatch.State.FINISHED)
	var paddle_before := current.paddles[LEFT].y
	for i in 300:
		assert_array(current.step(1.0, 1.0)).is_empty()
	assert_float(current.paddles[LEFT].y).is_equal(paddle_before)
	assert_array(current.scores).is_equal([0, 3])


func test_same_seed_and_commands_give_the_same_match() -> void:
	var first := _record(7)
	assert_array(_record(7)).is_equal(first)
	assert_array(_record(8)).is_not_equal(first)


func _record(seed_value: int) -> Array[Vector2]:
	var current := SimFixture.new_match(seed_value)
	var track: Array[Vector2] = []
	for i in 3000:
		current.step(sin(i * 0.02), cos(i * 0.03))
		track.append(current.ball_position)
	return track
