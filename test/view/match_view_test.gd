extends GdUnitTestSuite


func test_the_trail_survives_a_pause() -> void:
	var view := auto_free(MatchView.new()) as MatchView
	var current := SimFixture.rally(Vector2(600.0, 300.0), Vector2(500.0, 100.0))
	view.show_match(current)
	for i in 20:
		view.remember()
		current.step(0.0, 0.0)
	view.remember()
	var before := view.trail.duplicate()
	assert_int(before.size()).is_greater(10)
	for i in 100:
		view.remember()
	assert_array(view.trail).is_equal(before)
