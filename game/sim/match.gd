class_name SimMatch
extends RefCounted
## The whole match: rules, score and moving parts. Same seed and same commands, same match.

enum Player { LEFT, RIGHT }
enum State { SERVING, RALLY, FINISHED }

## Seconds simulated by one step. The rules only ever advance in steps of this size.
const TICK := 1.0 / 120.0
## More than a ball can make in one tick on any sensible field; stops an endless loop on others.
const MAX_BOUNCES_PER_TICK := 8
## Rounding slack, in field units, when a ball stops exactly on a paddle's line.
const LINE_SLACK := 0.01

var tuning: MatchTuning
var state := State.SERVING
var ball_position: Vector2
var ball_velocity: Vector2
## Paddles and scores are indexed by Player.
var paddles: Array[SimPaddle] = []
var scores: Array[int] = [0, 0]
## Only meaningful once the match is FINISHED.
var winner := Player.LEFT

var _rng: RandomNumberGenerator
var _serve_wait: float
var _missed := false


func _init(match_tuning: MatchTuning, rng: RandomNumberGenerator) -> void:
	tuning = match_tuning
	_rng = rng
	paddles = [SimPaddle.new(tuning), SimPaddle.new(tuning)]
	_prepare_serve()


## Advances by one TICK. Returns what happened, in order.
func step(left_command: float, right_command: float) -> Array[SimEvent]:
	var events: Array[SimEvent] = []
	if state == State.FINISHED:
		return events
	paddles[Player.LEFT].step(left_command, TICK)
	paddles[Player.RIGHT].step(right_command, TICK)
	if state == State.SERVING:
		_serve_wait -= TICK
		if _serve_wait <= 0.0:
			_serve(events)
	else:
		_move_ball(events)
		_score_if_out(events)
	return events


## Where the ball's center is when it touches the front of this player's paddle.
func ball_line(side: Player) -> float:
	var from_edge := tuning.paddle_inset + tuning.paddle_thickness / 2.0 + tuning.ball_radius
	return from_edge if side == Player.LEFT else tuning.field_size.x - from_edge


static func opponent(side: Player) -> Player:
	return Player.RIGHT if side == Player.LEFT else Player.LEFT


func _prepare_serve() -> void:
	state = State.SERVING
	_serve_wait = tuning.serve_delay
	ball_position = tuning.field_size / 2.0
	ball_velocity = Vector2.ZERO


func _serve(events: Array[SimEvent]) -> void:
	var side := Player.LEFT if _rng.randf() < 0.5 else Player.RIGHT
	var angle := deg_to_rad(_rng.randf_range(-tuning.serve_angle, tuning.serve_angle))
	_send_ball(side, angle, tuning.ball_start_speed)
	_missed = false
	state = State.RALLY
	events.append(SimEvent.new(SimEvent.Kind.SERVE, ball_position, side))


func _send_ball(toward: Player, angle: float, speed: float) -> void:
	var direction := -1.0 if toward == Player.LEFT else 1.0
	ball_velocity = Vector2(cos(angle) * direction, sin(angle)) * speed


## Moves the ball from contact to contact, so a fast ball cannot skip over a paddle.
func _move_ball(events: Array[SimEvent]) -> void:
	var time_left := TICK
	for i in MAX_BOUNCES_PER_TICK:
		var wall_time := _time_to_wall()
		var line_time := _time_to_line()
		var time := minf(time_left, minf(wall_time, line_time))
		ball_position += ball_velocity * time
		time_left -= time
		if time_left <= 0.0:
			return
		if wall_time <= line_time:
			_bounce_off_wall(events)
		else:
			_meet_paddle(events)


func _time_to_wall() -> float:
	if ball_velocity.y == 0.0:
		return INF
	var top := tuning.ball_radius
	var wall := top if ball_velocity.y < 0.0 else tuning.field_size.y - top
	return maxf((wall - ball_position.y) / ball_velocity.y, 0.0)


## Time until the ball reaches the paddle ahead of it. INF once it is past.
func _time_to_line() -> float:
	if _missed or ball_velocity.x == 0.0:
		return INF
	var distance := (ball_line(_receiver()) - ball_position.x) * signf(ball_velocity.x)
	if distance < -LINE_SLACK:
		return INF
	return maxf(distance, 0.0) / absf(ball_velocity.x)


func _receiver() -> Player:
	return Player.LEFT if ball_velocity.x < 0.0 else Player.RIGHT


func _bounce_off_wall(events: Array[SimEvent]) -> void:
	var top := tuning.ball_radius
	ball_position.y = top if ball_velocity.y < 0.0 else tuning.field_size.y - top
	ball_velocity.y = -ball_velocity.y
	events.append(SimEvent.new(SimEvent.Kind.WALL_HIT, ball_position))


func _meet_paddle(events: Array[SimEvent]) -> void:
	var side := _receiver()
	var reach := tuning.paddle_length / 2.0 + tuning.ball_radius
	var offset := (ball_position.y - paddles[side].y) / reach
	if absf(offset) > 1.0:
		_missed = true
		return
	ball_position.x = ball_line(side)
	var speed := minf(ball_velocity.length() * tuning.ball_speedup, tuning.ball_max_speed)
	_send_ball(opponent(side), offset * deg_to_rad(tuning.max_bounce_angle), speed)
	events.append(SimEvent.new(SimEvent.Kind.PADDLE_HIT, ball_position, side))


func _score_if_out(events: Array[SimEvent]) -> void:
	var margin := tuning.ball_radius
	if ball_position.x >= -margin and ball_position.x <= tuning.field_size.x + margin:
		return
	var side := Player.RIGHT if ball_position.x < 0.0 else Player.LEFT
	scores[side] += 1
	events.append(SimEvent.new(SimEvent.Kind.POINT, ball_position, side))
	if scores[side] < tuning.points_to_win:
		_prepare_serve()
		return
	state = State.FINISHED
	winner = side
	events.append(SimEvent.new(SimEvent.Kind.MATCH_END, ball_position, side))
