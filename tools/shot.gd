extends SceneTree
## Plays the real game with a scripted left player and saves a picture of every screen and effect
## to reports/shot/. Run it with .ravdo/ravdo shot.

const OUTPUT := "res://reports/shot"
const MAX_FRAMES := 60 * 300

var _main: Main
var _frames := 0


func _initialize() -> void:
	seed(4)
	DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(OUTPUT))
	_main = (load("res://game/main.tscn") as PackedScene).instantiate() as Main
	root.add_child(_main)
	_capture_all()


func _capture_all() -> void:
	await _wait(60)
	await _save("1-title")
	_press(KEY_ENTER)
	_main.controllers[SimMatch.Player.LEFT] = FollowController.new(SimMatch.Player.LEFT)
	await _wait(100)
	await _save("2-rally")
	await _until(func() -> bool: return _main.current_match.ball_velocity.x > 0.0)
	await _until(func() -> bool: return _main.current_match.ball_velocity.x < 0.0)
	await _wait(3)
	await _save("3-hit")
	await _until(func() -> bool: return _main.current_match.scores != [0, 0])
	await _wait(8)
	await _save("4-point")
	_press(KEY_P)
	await _wait(10)
	await _save("5-paused")
	_press(KEY_P)
	# Skip ahead to match point for both sides, to save time.
	_main.current_match.scores = [2, 2]
	await _until(func() -> bool: return _main.flow.screen == GameFlow.Screen.RESULT)
	await _wait(20)
	await _save("6-result")
	quit()


func _wait(frames: int) -> void:
	for i in frames:
		await process_frame
	_frames += frames


func _until(done: Callable) -> void:
	while not done.call():
		await _wait(1)
		if _frames > MAX_FRAMES:
			push_error("shot: the game never reached the next moment")
			quit(1)
			return


func _save(title: String) -> void:
	await RenderingServer.frame_post_draw
	var path := "%s/%s.png" % [OUTPUT, title]
	root.get_texture().get_image().save_png(path)
	print("saved ", path)


func _press(key: Key) -> void:
	for pressed: bool in [true, false]:
		var event := InputEventKey.new()
		event.keycode = key
		event.physical_keycode = key
		event.pressed = pressed
		root.push_input(event)
