class_name KeyboardController
extends PaddleController
## Moves a paddle with the "move_up" and "move_down" actions (W/S and the arrow keys).


func command(_current: SimMatch) -> float:
	return Input.get_axis(&"move_up", &"move_down")
