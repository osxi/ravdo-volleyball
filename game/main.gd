class_name Main
extends Node2D
## Connects the parts: asks both controllers for a command, steps the match, tells the views.

@export var tuning: MatchTuning

var flow := GameFlow.new()
var current_match: SimMatch
## Indexed by SimMatch.Player. Swap an entry to change who plays that side.
var controllers: Array[PaddleController] = []

@onready var _view: MatchView = $MatchView
@onready var _effects: Effects = $Effects
@onready var _sounds: Sounds = $Sounds
@onready var _hud: Hud = $Hud


func _ready() -> void:
	flow.match_requested.connect(func() -> void: start_match(randi()))
	flow.changed.connect(_show_screen)
	_hud.points_to_win = tuning.points_to_win
	start_match(randi())
	_show_screen(flow.screen)


func start_match(match_seed: int) -> void:
	current_match = SimMatch.new(tuning, _random(match_seed))
	# The CPU has its own random source, so its choices never change the serves.
	controllers = [
		KeyboardController.new(SimMatch.Player.LEFT),
		CpuController.new(SimMatch.Player.RIGHT, _random(hash([match_seed, "cpu"]))),
	]
	_view.show_match(current_match)
	_hud.show_score(current_match.scores)


## The engine calls this once per simulation tick: project.godot sets the rate to match.
func _physics_process(_delta: float) -> void:
	_view.remember()
	if flow.screen != GameFlow.Screen.PLAYING:
		return
	var events := current_match.step(
		controllers[SimMatch.Player.LEFT].command(current_match),
		controllers[SimMatch.Player.RIGHT].command(current_match)
	)
	for event in events:
		_handle(event)


func _unhandled_input(event: InputEvent) -> void:
	if event.is_action_pressed(&"confirm"):
		flow.confirm()
	elif event.is_action_pressed(&"pause"):
		flow.toggle_pause()
	elif event.is_action_pressed(&"mute"):
		_sounds.toggle_mute()
	elif event.is_action_pressed(&"quit") and flow.can_quit():
		get_tree().quit()


func _handle(event: SimEvent) -> void:
	_view.react(event)
	_effects.react(event)
	_sounds.react(event)
	match event.kind:
		SimEvent.Kind.POINT:
			_hud.show_score(current_match.scores)
		SimEvent.Kind.MATCH_END:
			flow.finish()


func _show_screen(screen: GameFlow.Screen) -> void:
	_view.visible = screen != GameFlow.Screen.TITLE
	_hud.show_screen(screen, current_match.winner)


func _random(seed_value: int) -> RandomNumberGenerator:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_value
	return rng
