extends GdUnitTestSuite


func test_shipped_tuning_describes_a_playable_field() -> void:
	var tuning := load("res://game/tuning.tres") as MatchTuning
	assert_object(tuning).is_not_null()
	assert_float(tuning.paddle_speed).is_greater(0.0)
	assert_float(tuning.paddle_length).is_between(1.0, tuning.field_size.y)
	assert_float(tuning.ball_max_speed).is_greater_equal(tuning.ball_start_speed)
	assert_int(tuning.points_to_win).is_equal(3)
