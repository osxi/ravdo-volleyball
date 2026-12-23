class_name SimPaddle
extends RefCounted
## One paddle: a vertical line that moves up and down inside the field.

## Center of the paddle, in field units from the top.
var y: float

var _tuning: MatchTuning


func _init(tuning: MatchTuning) -> void:
	_tuning = tuning
	y = tuning.field_size.y / 2.0


## Moves for one tick. The command runs from -1 (full speed up) to 1 (full speed down).
func step(command: float, delta: float) -> void:
	var half := _tuning.paddle_length / 2.0
	var target := y + clampf(command, -1.0, 1.0) * _tuning.paddle_speed * delta
	y = clampf(target, half, _tuning.field_size.y - half)
