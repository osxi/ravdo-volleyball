class_name FollowController
extends PaddleController
## Placeholder opponent: keeps its paddle level with the ball.


func command(current: SimMatch) -> float:
	var full_step := current.tuning.paddle_speed * SimMatch.TICK
	return clampf((current.ball_position.y - current.paddles[side].y) / full_step, -1.0, 1.0)
