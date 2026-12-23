extends GdUnitTestSuite

const AUDIBLE: Array[SimEvent.Kind] = [
	SimEvent.Kind.WALL_HIT, SimEvent.Kind.PADDLE_HIT, SimEvent.Kind.POINT, SimEvent.Kind.MATCH_END
]

var _sounds: Sounds


func before_test() -> void:
	_sounds = auto_free(Sounds.new()) as Sounds
	add_child(_sounds)


func after_test() -> void:
	AudioServer.set_bus_mute(0, false)


func test_every_event_plays_its_own_sound() -> void:
	var heard: Array[PackedByteArray] = []
	for kind in AUDIBLE:
		var player := _sounds.player_for(kind)
		assert_object(player).is_not_null()
		if player == null:
			return
		assert_bool(player.playing).is_false()
		_sounds.react(SimEvent.new(kind, Vector2.ZERO))
		assert_bool(player.playing).is_true()
		var data := (player.stream as AudioStreamWAV).data
		assert_int(data.size()).is_greater(1000)
		assert_bool(data in heard).is_false()
		heard.append(data)


func test_sounds_are_loud_enough_but_never_clip() -> void:
	for kind in AUDIBLE:
		var player := _sounds.player_for(kind)
		assert_object(player).is_not_null()
		if player == null:
			return
		var data := (player.stream as AudioStreamWAV).data
		var peak := 0
		for i in range(0, data.size(), 2):
			peak = maxi(peak, absi(data.decode_s16(i)))
		assert_int(peak).is_between(6000, 32000)


func test_mute_toggles() -> void:
	_sounds.toggle_mute()
	assert_bool(AudioServer.is_bus_mute(0)).is_true()
	_sounds.toggle_mute()
	assert_bool(AudioServer.is_bus_mute(0)).is_false()
