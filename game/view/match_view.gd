class_name MatchView
extends Node2D
## Draws the court, the glowing lines and the ball with its trail. It only reads the match, and
## smooths motion between simulation ticks.

## Ticks of ball movement kept for the trail.
const TRAIL_LENGTH := 42
const FLASH_SECONDS := 0.25
const COURT_DASH := 14.0

## Recent ball positions, newest first.
var trail: Array[Vector2] = []

var _match: SimMatch
var _ball_before: Vector2
var _paddles_before: Array[float] = [0.0, 0.0]
var _trail_color := Palette.BALL
## Seconds of brightness left after each player's last hit.
var _flash: Array[float] = [0.0, 0.0]
var _light := Palette.soft_light()
var _line_style := StyleBoxFlat.new()


func _init() -> void:
	_line_style.set_corner_radius_all(6)
	_line_style.anti_aliasing_size = 1.0


func show_match(current: SimMatch) -> void:
	_match = current
	_start_trail()
	remember()


## Call before each simulation step, so drawing can blend from the old positions to the new ones.
func remember() -> void:
	_ball_before = _match.ball_position
	for side: int in SimMatch.Player.values():
		_paddles_before[side] = _match.paddles[side].y
	# A ball at rest (paused, or waiting for the serve) must not fill its own trail.
	if trail.is_empty() or trail[0] != _match.ball_position:
		trail.push_front(_match.ball_position)
	if trail.size() > TRAIL_LENGTH:
		trail.pop_back()


func react(event: SimEvent) -> void:
	match event.kind:
		SimEvent.Kind.PADDLE_HIT:
			_flash[event.side] = FLASH_SECONDS
			_trail_color = Palette.PLAYERS[event.side]
		SimEvent.Kind.POINT:
			_start_trail()


## Forgets the trail, so the ball does not streak across the court when it is put back.
func _start_trail() -> void:
	trail.clear()
	_trail_color = Palette.BALL
	_ball_before = _match.ball_position


func _process(delta: float) -> void:
	for side in _flash.size():
		_flash[side] = maxf(_flash[side] - delta, 0.0)
	queue_redraw()


func _draw() -> void:
	if _match == null:
		return
	var blend := Engine.get_physics_interpolation_fraction()
	_draw_court()
	for side: int in SimMatch.Player.values():
		var y := lerpf(_paddles_before[side], _match.paddles[side].y, blend)
		_draw_paddle(side as SimMatch.Player, y)
	var ball := _ball_before.lerp(_match.ball_position, blend)
	_draw_trail(ball)
	_draw_ball(ball)


func _draw_court() -> void:
	var size := _match.tuning.field_size
	var middle := size.x / 2.0
	draw_dashed_line(Vector2(middle, 0.0), Vector2(middle, size.y), Palette.COURT, 3.0, COURT_DASH)
	for y: float in [1.5, size.y - 1.5]:
		draw_line(Vector2(0.0, y), Vector2(size.x, y), Palette.COURT * 1.6, 3.0)


func _draw_paddle(side: SimMatch.Player, y: float) -> void:
	var tuning := _match.tuning
	var inset := tuning.paddle_inset
	var x := inset if side == SimMatch.Player.LEFT else tuning.field_size.x - inset
	var size := Vector2(tuning.paddle_thickness, tuning.paddle_length)
	var flash := _flash[side] / FLASH_SECONDS
	var color := Palette.PLAYERS[side]
	_line_style.bg_color = color.lerp(Color.WHITE, 0.55 + 0.45 * flash)
	_line_style.shadow_color = Color(color, 0.45 + 0.35 * flash)
	_line_style.shadow_size = roundi(18.0 + 16.0 * flash)
	draw_style_box(_line_style, Rect2(Vector2(x, y) - size / 2.0, size))


func _draw_trail(ball: Vector2) -> void:
	var radius := _match.tuning.ball_radius
	var newer := ball
	for i in trail.size():
		var fade := 1.0 - float(i) / TRAIL_LENGTH
		var color := Color(_trail_color, 0.55 * fade * fade)
		draw_line(newer, trail[i], color, 2.0 * radius * lerpf(0.15, 0.9, fade))
		newer = trail[i]


func _draw_ball(ball: Vector2) -> void:
	var radius := _match.tuning.ball_radius
	var halo := Vector2.ONE * radius * 9.0
	draw_texture_rect(_light, Rect2(ball - halo / 2.0, halo), false, Color(_trail_color, 0.8))
	# A dark rim keeps the ball readable over bright parts of the backdrop.
	draw_circle(ball, radius + 2.0, Color(0.0, 0.0, 0.05, 0.55), true, -1.0, true)
	draw_circle(ball, radius, Palette.BALL, true, -1.0, true)
