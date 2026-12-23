extends GdUnitTestSuite
## Presses real key events, so the key bindings in project.godot are covered too.


func test_w_s_and_arrow_keys_move_the_paddle() -> void:
	var controller := KeyboardController.new(SimMatch.Player.LEFT)
	var current := SimFixture.new_match()
	var expected := {KEY_W: -1.0, KEY_UP: -1.0, KEY_S: 1.0, KEY_DOWN: 1.0}
	for key: Key in expected:
		_send(key, true)
		assert_float(controller.command(current)).is_equal(expected[key])
		_send(key, false)
		assert_float(controller.command(current)).is_equal(0.0)


func _send(key: Key, pressed: bool) -> void:
	var event := InputEventKey.new()
	event.physical_keycode = key
	event.pressed = pressed
	Input.parse_input_event(event)
	Input.flush_buffered_events()
