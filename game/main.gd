class_name Main
extends Node2D
## Connects the parts: asks both controllers for a command, steps the match, updates the view.

@export var tuning: MatchTuning

var current_match: SimMatch

## Indexed by SimMatch.Player. Swap an entry to change who plays that side.
var _controllers: Array[PaddleController] = []

@onready var _view: MatchView = $MatchView


func _ready() -> void:
	start_match(randi())


func start_match(match_seed: int) -> void:
	current_match = SimMatch.new(tuning, _random(match_seed))
	# The CPU has its own random source, so its choices never change the serves.
	_controllers = [
		KeyboardController.new(SimMatch.Player.LEFT),
		CpuController.new(SimMatch.Player.RIGHT, _random(hash([match_seed, "cpu"]))),
	]
	_view.show_match(current_match)


## The engine calls this once per simulation tick: project.godot sets the rate to match.
func _physics_process(_delta: float) -> void:
	_view.remember()
	current_match.step(
		_controllers[SimMatch.Player.LEFT].command(current_match),
		_controllers[SimMatch.Player.RIGHT].command(current_match)
	)


func _random(seed_value: int) -> RandomNumberGenerator:
	var rng := RandomNumberGenerator.new()
	rng.seed = seed_value
	return rng
