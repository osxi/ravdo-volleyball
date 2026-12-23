extends GdUnitTestSuite
## Runs the real main scene without a window and plays it with real key events.

const MAIN_SCENE: PackedScene = preload("res://game/main.tscn")

var _main: Main


func before_test() -> void:
	# Match seeds come from the global random source; fix it so a failure can be repeated.
	seed(1)
	_main = auto_free(MAIN_SCENE.instantiate()) as Main
	add_child(_main)
	# The test decides when a tick happens.
	_main.set_physics_process(false)


func test_the_engine_ticks_at_the_simulation_rate() -> void:
	assert_float(1.0 / Engine.physics_ticks_per_second).is_equal_approx(SimMatch.TICK, 0.000001)


func test_a_player_can_start_finish_and_replay_a_match() -> void:
	assert_str(_heading()).is_equal("RAVDO VOLLEYBALL")
	assert_str(_details()).contains("W / S").contains("ENTER   start")
	_tick(200)
	assert_int(_main.current_match.state).is_equal(SimMatch.State.SERVING)

	_press(KEY_ENTER)
	assert_bool(_message().visible).is_false()
	_play_to_the_end()
	assert_int(_main.flow.screen).is_equal(GameFlow.Screen.RESULT)
	var winner := _main.current_match.winner
	assert_str(_heading()).is_equal(Hud.WINNER_TEXT[winner])
	assert_str(_details()).contains("play again")
	assert_array(_shown_scores()).contains(["3"])

	_press(KEY_ENTER)
	assert_int(_main.flow.screen).is_equal(GameFlow.Screen.PLAYING)
	assert_array(_main.current_match.scores).is_equal([0, 0])
	assert_array(_shown_scores()).is_equal(["0", "0"])


func test_the_title_states_the_points_from_the_tuning() -> void:
	assert_str(_details()).contains("First to 3 points wins")
	var longer := auto_free(MAIN_SCENE.instantiate()) as Main
	longer.tuning = SimFixture.shipped_tuning()
	longer.tuning.points_to_win = 5
	add_child(longer)
	var details := longer.get_node("Hud/%Details") as Label
	assert_str(details.text).contains("First to 5 points wins")


func test_pausing_freezes_the_match() -> void:
	_press(KEY_ENTER)
	_tick(200)
	_press(KEY_ESCAPE)
	var frozen := _main.current_match.ball_position
	_tick(100)
	assert_str(_heading()).is_equal("PAUSED")
	assert_vector(_main.current_match.ball_position).is_equal(frozen)
	_press(KEY_P)
	_tick(1)
	assert_vector(_main.current_match.ball_position).is_not_equal(frozen)


func test_m_mutes_and_unmutes() -> void:
	_press(KEY_M)
	assert_bool(AudioServer.is_bus_mute(0)).is_true()
	_press(KEY_M)
	assert_bool(AudioServer.is_bus_mute(0)).is_false()


func _tick(count: int) -> void:
	for i in count:
		_main._physics_process(SimMatch.TICK)


## Nobody touches the left paddle, so this never takes long.
func _play_to_the_end() -> void:
	for i in 60000:
		if _main.flow.screen != GameFlow.Screen.PLAYING:
			return
		_tick(1)


func _press(key: Key) -> void:
	for pressed: bool in [true, false]:
		var event := InputEventKey.new()
		event.keycode = key
		event.physical_keycode = key
		event.pressed = pressed
		_main.get_viewport().push_input(event)


func _message() -> Control:
	return _main.get_node("Hud/%Message") as Control


func _heading() -> String:
	return (_main.get_node("Hud/%Heading") as Label).text


func _details() -> String:
	return (_main.get_node("Hud/%Details") as Label).text


func _shown_scores() -> Array[String]:
	return [
		(_main.get_node("Hud/%LeftScore") as Label).text,
		(_main.get_node("Hud/%RightScore") as Label).text,
	]
