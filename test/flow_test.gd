extends GdUnitTestSuite

var _flow: GameFlow
var _seen: Array[GameFlow.Screen]


func before_test() -> void:
	_flow = GameFlow.new()
	_seen = []
	_flow.changed.connect(func(screen: GameFlow.Screen) -> void: _seen.append(screen))


func test_goes_from_title_to_result_and_back_into_play() -> void:
	assert_int(_flow.screen).is_equal(GameFlow.Screen.TITLE)
	_flow.confirm()
	assert_int(_flow.screen).is_equal(GameFlow.Screen.PLAYING)
	_flow.finish()
	assert_int(_flow.screen).is_equal(GameFlow.Screen.RESULT)
	_flow.confirm()
	assert_int(_flow.screen).is_equal(GameFlow.Screen.PLAYING)
	assert_array(_seen).is_equal(
		[GameFlow.Screen.PLAYING, GameFlow.Screen.RESULT, GameFlow.Screen.PLAYING]
	)


func test_pauses_and_resumes_only_during_play() -> void:
	_flow.toggle_pause()
	assert_int(_flow.screen).is_equal(GameFlow.Screen.TITLE)
	_flow.confirm()
	_flow.toggle_pause()
	assert_int(_flow.screen).is_equal(GameFlow.Screen.PAUSED)
	_flow.toggle_pause()
	assert_int(_flow.screen).is_equal(GameFlow.Screen.PLAYING)
	_flow.finish()
	_flow.toggle_pause()
	assert_int(_flow.screen).is_equal(GameFlow.Screen.RESULT)


func test_confirm_resumes_a_paused_match() -> void:
	_flow.confirm()
	_flow.toggle_pause()
	_flow.confirm()
	assert_int(_flow.screen).is_equal(GameFlow.Screen.PLAYING)


func test_confirm_during_play_does_nothing() -> void:
	_flow.confirm()
	_flow.confirm()
	assert_array(_seen).is_equal([GameFlow.Screen.PLAYING])


func test_cannot_quit_by_accident_during_play() -> void:
	assert_bool(_flow.can_quit()).is_true()
	_flow.confirm()
	assert_bool(_flow.can_quit()).is_false()
	_flow.toggle_pause()
	assert_bool(_flow.can_quit()).is_true()
