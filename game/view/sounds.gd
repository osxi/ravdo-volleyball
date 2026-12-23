class_name Sounds
extends Node
## Short sounds computed when the game starts. Each one is a row of notes that slide in pitch
## and fade out, so there are no audio files.

const RATE := 44100
const VOLUME := 0.6
## Each note: start pitch and end pitch in hertz, then length in seconds.
const NOTES := {
	SimEvent.Kind.WALL_HIT: [[320.0, 260.0, 0.07]],
	SimEvent.Kind.PADDLE_HIT: [[520.0, 780.0, 0.11]],
	SimEvent.Kind.POINT: [[740.0, 700.0, 0.12], [440.0, 330.0, 0.30]],
	SimEvent.Kind.MATCH_END:
	[[392.0, 392.0, 0.14], [523.3, 523.3, 0.14], [659.3, 659.3, 0.14], [784.0, 784.0, 0.60]],
}

## One player per event kind.
var _players: Dictionary[SimEvent.Kind, AudioStreamPlayer] = {}


func _init() -> void:
	for kind: SimEvent.Kind in NOTES:
		var player := AudioStreamPlayer.new()
		player.stream = _render(NOTES[kind] as Array)
		add_child(player)
		_players[kind] = player


func react(event: SimEvent) -> void:
	if event.kind not in _players:
		return
	if event.kind == SimEvent.Kind.MATCH_END:
		_players[SimEvent.Kind.POINT].stop()
	_players[event.kind].play()


func player_for(kind: SimEvent.Kind) -> AudioStreamPlayer:
	return _players.get(kind)


func toggle_mute() -> void:
	AudioServer.set_bus_mute(0, not AudioServer.is_bus_mute(0))


func _render(notes: Array) -> AudioStreamWAV:
	var data := PackedByteArray()
	for note: Array in notes:
		data.append_array(_render_note(note[0] as float, note[1] as float, note[2] as float))
	var sound := AudioStreamWAV.new()
	sound.format = AudioStreamWAV.FORMAT_16_BITS
	sound.mix_rate = RATE
	sound.data = data
	return sound


func _render_note(from_pitch: float, to_pitch: float, seconds: float) -> PackedByteArray:
	var count := roundi(seconds * RATE)
	var data := PackedByteArray()
	data.resize(count * 2)
	var phase := 0.0
	for i in count:
		var progress := float(i) / count
		phase += TAU * lerpf(from_pitch, to_pitch, progress) / RATE
		# Two quieter overtones make it sound like a synth, not a test tone.
		var wave := sin(phase) + 0.35 * sin(phase * 2.0) + 0.15 * sin(phase * 3.0)
		# A quick start and a fade to silence avoid clicks.
		var loudness := minf(i / (0.003 * RATE), 1.0) * pow(1.0 - progress, 2.0)
		data.encode_s16(i * 2, roundi(wave / 1.5 * loudness * VOLUME * 32767.0))
	return data
