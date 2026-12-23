extends GdUnitTestSuite

const TICK := 0.1

var _tuning: MatchTuning
var _paddle: SimPaddle


func before_test() -> void:
	_tuning = MatchTuning.new()
	_tuning.field_size = Vector2(800.0, 400.0)
	_tuning.paddle_length = 100.0
	_tuning.paddle_speed = 200.0
	_paddle = SimPaddle.new(_tuning)


func test_starts_centered() -> void:
	assert_float(_paddle.y).is_equal(200.0)


func test_moves_by_speed_times_command() -> void:
	_paddle.step(1.0, TICK)
	assert_float(_paddle.y).is_equal_approx(220.0, 0.001)
	_paddle.step(-0.5, TICK)
	assert_float(_paddle.y).is_equal_approx(210.0, 0.001)


func test_command_cannot_exceed_full_speed() -> void:
	_paddle.step(5.0, TICK)
	assert_float(_paddle.y).is_equal_approx(220.0, 0.001)


func test_stays_inside_the_field() -> void:
	for i in 50:
		_paddle.step(1.0, TICK)
	assert_float(_paddle.y).is_equal(350.0)
	for i in 50:
		_paddle.step(-1.0, TICK)
	assert_float(_paddle.y).is_equal(50.0)
