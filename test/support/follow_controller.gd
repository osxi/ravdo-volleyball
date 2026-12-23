class_name FollowController
extends PaddleController
## A strong scripted player for tests: keeps its paddle level with the ball at full speed.


func command(current: SimMatch) -> float:
	var full_step := current.tuning.paddle_speed * SimMatch.TICK
	return clampf((current.ball_position.y - current.paddles[side].y) / full_step, -1.0, 1.0)
