extends GdUnitTestSuite


func test_shipped_tuning_loads_with_a_paddle_that_fits() -> void:
	var tuning := load("res://game/tuning.tres") as MatchTuning
	assert_object(tuning).is_not_null()
	assert_float(tuning.paddle_speed).is_greater(0.0)
	assert_float(tuning.paddle_length).is_between(1.0, tuning.field_size.y)
