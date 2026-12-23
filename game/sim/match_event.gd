class_name SimEvent
extends RefCounted
## Something that happened during one tick. Views and sounds react to events; rules never do.

enum Kind { SERVE, WALL_HIT, PADDLE_HIT, POINT, MATCH_END }

var kind: Kind
## Where the ball was.
var position: Vector2
## SERVE: the side served to. PADDLE_HIT: the hitter. POINT and MATCH_END: the side that won it.
## WALL_HIT: not used.
var side: SimMatch.Player


func _init(event_kind: Kind, at: Vector2, event_side := SimMatch.Player.LEFT) -> void:
	kind = event_kind
	position = at
	side = event_side
