class_name CpuController
extends PaddleController
## Computer player. For every ball coming its way it waits for its reaction time, works out where
## the ball will arrive, and aims there with a random mistake. Its limits live in the tuning.

var _rng: RandomNumberGenerator
var _tracking := false
var _wait := 0.0
var _mistake := 0.0


func _init(controlled_side: SimMatch.Player, rng: RandomNumberGenerator) -> void:
	super(controlled_side)
	_rng = rng


func command(current: SimMatch) -> float:
	var toward := -1.0 if side == SimMatch.Player.LEFT else 1.0
	if current.ball_velocity.x * toward <= 0.0:
		_tracking = false
		return _move_to(current, current.tuning.field_size.y / 2.0)
	if not _tracking:
		_start_tracking(current)
	if _wait > 0.0:
		_wait -= SimMatch.TICK
		return 0.0
	return _move_to(current, _arrival_height(current) + _mistake)


func _start_tracking(current: SimMatch) -> void:
	var tuning := current.tuning
	_tracking = true
	_wait = tuning.cpu_reaction_time
	var pace := current.ball_velocity.length() / tuning.ball_start_speed
	_mistake = _rng.randfn(0.0, tuning.cpu_aim_error * pace)


## Where the ball will cross this paddle's line, counting bounces off the walls.
func _arrival_height(current: SimMatch) -> float:
	var time := (current.ball_line(side) - current.ball_position.x) / current.ball_velocity.x
	var straight := current.ball_position.y + current.ball_velocity.y * time
	var radius := current.tuning.ball_radius
	return pingpong(straight - radius, current.tuning.field_size.y - 2.0 * radius) + radius


func _move_to(current: SimMatch, target: float) -> float:
	var tuning := current.tuning
	var full_step := tuning.paddle_speed * SimMatch.TICK
	var limit := minf(tuning.cpu_speed / tuning.paddle_speed, 1.0)
	return clampf((target - current.paddles[side].y) / full_step, -limit, limit)
