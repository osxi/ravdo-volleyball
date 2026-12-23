class_name MatchView
extends Node2D
## Draws a match. It only reads the match, and smooths motion between simulation ticks.

const INK := Color(0.85, 0.95, 1.0)
const SCORE_SIZE := 64

var _match: SimMatch
var _ball_before: Vector2
var _paddles_before: Array[float] = [0.0, 0.0]


func show_match(current: SimMatch) -> void:
	_match = current
	remember()


## Call before each simulation step, so drawing can blend from the old positions to the new ones.
func remember() -> void:
	_ball_before = _match.ball_position
	for side: int in SimMatch.Player.values():
		_paddles_before[side] = _match.paddles[side].y


func _process(_delta: float) -> void:
	queue_redraw()


func _draw() -> void:
	if _match == null:
		return
	var blend := Engine.get_physics_interpolation_fraction()
	var tuning := _match.tuning
	for side: int in SimMatch.Player.values():
		var y := lerpf(_paddles_before[side], _match.paddles[side].y, blend)
		draw_rect(_paddle_rect(side as SimMatch.Player, y), INK)
	draw_circle(_ball_before.lerp(_match.ball_position, blend), tuning.ball_radius, INK)
	_draw_score()


func _paddle_rect(side: SimMatch.Player, y: float) -> Rect2:
	var tuning := _match.tuning
	var inset := tuning.paddle_inset
	var x := inset if side == SimMatch.Player.LEFT else tuning.field_size.x - inset
	var size := Vector2(tuning.paddle_thickness, tuning.paddle_length)
	return Rect2(Vector2(x, y) - size / 2.0, size)


func _draw_score() -> void:
	var text := (
		"%d   %d" % [_match.scores[SimMatch.Player.LEFT], _match.scores[SimMatch.Player.RIGHT]]
	)
	var width := _match.tuning.field_size.x
	draw_string(
		ThemeDB.fallback_font,
		Vector2(0.0, 90.0),
		text,
		HORIZONTAL_ALIGNMENT_CENTER,
		width,
		SCORE_SIZE,
		INK
	)
