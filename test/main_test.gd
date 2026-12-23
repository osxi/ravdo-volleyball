extends GdUnitTestSuite
## Runs the real main scene without a window.


func test_the_engine_ticks_at_the_simulation_rate() -> void:
	assert_float(1.0 / Engine.physics_ticks_per_second).is_equal_approx(SimMatch.TICK, 0.000001)


func test_an_unattended_match_runs_to_the_end() -> void:
	var main := (load("res://game/main.tscn") as PackedScene).instantiate() as Main
	add_child(main)
	auto_free(main)
	main.start_match(1)
	for i in 60000:
		if main.current_match.state == SimMatch.State.FINISHED:
			break
		main._physics_process(SimMatch.TICK)
	assert_int(main.current_match.state).is_equal(SimMatch.State.FINISHED)
	assert_int(main.current_match.winner).is_equal(SimMatch.Player.RIGHT)
