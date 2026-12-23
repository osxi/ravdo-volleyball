class_name Main
extends Node2D
## Connects the parts: asks both controllers for a command, steps the match, updates the view.

@export var tuning: MatchTuning

var current_match: SimMatch

var _controllers: Array[PaddleController] = [
	KeyboardController.new(SimMatch.Player.LEFT),
	FollowController.new(SimMatch.Player.RIGHT),
]

@onready var _view: MatchView = $MatchView


func _ready() -> void:
	start_match(randi())


func start_match(match_seed: int) -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = match_seed
	current_match = SimMatch.new(tuning, rng)
	_view.show_match(current_match)


## The engine calls this once per simulation tick: project.godot sets the rate to match.
func _physics_process(_delta: float) -> void:
	_view.remember()
	current_match.step(
		_controllers[SimMatch.Player.LEFT].command(current_match),
		_controllers[SimMatch.Player.RIGHT].command(current_match)
	)
