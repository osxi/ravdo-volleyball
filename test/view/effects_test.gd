extends GdUnitTestSuite

var _effects: Effects


func before_test() -> void:
	_effects = auto_free(Effects.new()) as Effects
	add_child(_effects)


func test_hits_and_points_show_a_short_effect() -> void:
	for kind: SimEvent.Kind in [
		SimEvent.Kind.WALL_HIT, SimEvent.Kind.PADDLE_HIT, SimEvent.Kind.POINT
	]:
		assert_int(_effects.active_count()).is_equal(0)
		_effects.react(SimEvent.new(kind, Vector2(100.0, 100.0)))
		assert_int(_effects.active_count()).is_greater(0)
		_effects._process(1.5)
		assert_int(_effects.active_count()).is_equal(0)
