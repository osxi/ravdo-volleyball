class_name PaddleController
extends RefCounted
## Decides how one paddle moves. Extend this to add another kind of player.

var side: SimMatch.Player


func _init(controlled_side: SimMatch.Player) -> void:
	side = controlled_side


## Called once per tick. Returns -1 (full speed up) to 1 (full speed down).
## Read the match, never change it.
func command(_current: SimMatch) -> float:
	return 0.0
