extends GdUnitTestSuite
## Ball movement and bounces, with the tuning the game ships with.

const LEFT := SimMatch.Player.LEFT
const RIGHT := SimMatch.Player.RIGHT

var _tuning: MatchTuning
var _center: Vector2


func before_test() -> void:
	_tuning = SimFixture.shipped_tuning()
	_center = _tuning.field_size / 2.0


func test_moves_by_velocity_each_tick() -> void:
	var current := SimFixture.rally(_center, Vector2(240.0, 120.0))
	current.step(0.0, 0.0)
	assert_vector(current.ball_position).is_equal_approx(
		_center + Vector2(2.0, 1.0), Vector2.ONE * 0.01
	)


func test_bounces_off_both_walls() -> void:
	for direction: float in [-1.0, 1.0]:
		var current := SimFixture.rally(_center, Vector2(0.0, 600.0 * direction))
		var hit := SimFixture.run_until(current, SimEvent.Kind.WALL_HIT)
		assert_object(hit).is_not_null()
		assert_float(current.ball_velocity.y).is_equal(-600.0 * direction)
		assert_float(current.ball_position.y).is_between(
			_tuning.ball_radius, _tuning.field_size.y - _tuning.ball_radius
		)


func test_bounces_off_both_paddles_and_speeds_up() -> void:
	for side: SimMatch.Player in [LEFT, RIGHT]:
		var toward := -1.0 if side == LEFT else 1.0
		var current := SimFixture.rally(_center, Vector2(500.0 * toward, 0.0))
		var hit := SimFixture.run_until(current, SimEvent.Kind.PADDLE_HIT)
		assert_object(hit).is_not_null()
		assert_int(hit.side).is_equal(side)
		assert_float(signf(current.ball_velocity.x)).is_equal(-toward)
		assert_float(current.ball_velocity.length()).is_equal_approx(
			500.0 * _tuning.ball_speedup, 0.01
		)


func test_contact_point_changes_the_angle() -> void:
	var reach := _tuning.paddle_length / 2.0 + _tuning.ball_radius
	var angles: Array[float] = []
	for offset: float in [-0.95, -0.4, 0.0, 0.4, 0.95]:
		var start := _center + Vector2(0.0, offset * reach)
		var current := SimFixture.rally(start, Vector2(-500.0, 0.0))
		assert_object(SimFixture.run_until(current, SimEvent.Kind.PADDLE_HIT)).is_not_null()
		var angle := rad_to_deg(atan2(current.ball_velocity.y, absf(current.ball_velocity.x)))
		assert_float(angle).is_equal_approx(offset * _tuning.max_bounce_angle, 0.1)
		angles.append(angle)
	var sorted := angles.duplicate()
	sorted.sort()
	assert_array(angles).is_equal(sorted)


func test_speed_never_exceeds_the_maximum() -> void:
	var current := SimFixture.rally(_center, Vector2(-_tuning.ball_max_speed, 0.0))
	assert_object(SimFixture.run_until(current, SimEvent.Kind.PADDLE_HIT)).is_not_null()
	assert_float(current.ball_velocity.length()).is_equal_approx(_tuning.ball_max_speed, 0.01)


func test_never_passes_through_a_paddle_at_maximum_speed() -> void:
	# Many start distances, so the ball meets the paddle at every point within a tick.
	var reach := _tuning.paddle_length / 2.0 + _tuning.ball_radius
	for side: SimMatch.Player in [LEFT, RIGHT]:
		var toward := -1.0 if side == LEFT else 1.0
		for offset: float in [-0.98, 0.0, 0.98]:
			for i in 40:
				var start := _center + Vector2(i * 0.37, offset * reach)
				var velocity := Vector2(toward * _tuning.ball_max_speed, 0.0)
				var current := SimFixture.rally(start, velocity)
				SimFixture.run_until(current, SimEvent.Kind.PADDLE_HIT, 120)
				assert_float(signf(current.ball_velocity.x)).is_equal(-toward)


func test_misses_just_beyond_the_paddle_end() -> void:
	var beyond := _tuning.paddle_length / 2.0 + _tuning.ball_radius + 1.0
	for side: SimMatch.Player in [LEFT, RIGHT]:
		var toward := -1.0 if side == LEFT else 1.0
		var current := SimFixture.rally(
			_center + Vector2(0.0, beyond), Vector2(toward * _tuning.ball_max_speed, 0.0)
		)
		assert_object(SimFixture.run_until(current, SimEvent.Kind.PADDLE_HIT, 120)).is_null()


func test_wall_and_paddle_in_the_same_tick_both_count() -> void:
	var line := SimFixture.new_match().ball_line(LEFT)
	var start := Vector2(line + 6.0, _tuning.ball_radius + 2.0)
	var current := SimFixture.rally(start, Vector2(-800.0, -800.0))
	current.paddles[LEFT].y = _tuning.paddle_length / 2.0
	var kinds: Array[SimEvent.Kind] = []
	for event in current.step(0.0, 0.0):
		kinds.append(event.kind)
	assert_array(kinds).is_equal([SimEvent.Kind.WALL_HIT, SimEvent.Kind.PADDLE_HIT])


func test_a_paddle_cannot_save_a_ball_that_is_already_past_it() -> void:
	var line := SimFixture.new_match().ball_line(LEFT)
	var current := SimFixture.rally(Vector2(line - 5.0, _center.y), Vector2(-200.0, 0.0))
	assert_object(SimFixture.run_until(current, SimEvent.Kind.PADDLE_HIT, 240)).is_null()
