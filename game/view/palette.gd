class_name Palette
extends RefCounted
## Colors shared by everything drawn on top of the backdrop.

const BALL := Color(1.0, 0.97, 0.88)
const COURT := Color(0.60, 0.80, 1.0, 0.16)
## Indexed by SimMatch.Player.
const PLAYERS: Array[Color] = [Color(0.30, 0.92, 1.0), Color(1.0, 0.48, 0.30)]


## A soft round light that fades out towards its edge.
static func soft_light() -> GradientTexture2D:
	var fade := Gradient.new()
	fade.offsets = [0.0, 0.25, 1.0]
	fade.colors = [Color.WHITE, Color(1.0, 1.0, 1.0, 0.35), Color(1.0, 1.0, 1.0, 0.0)]
	var texture := GradientTexture2D.new()
	texture.gradient = fade
	texture.fill = GradientTexture2D.FILL_RADIAL
	texture.fill_from = Vector2(0.5, 0.5)
	texture.fill_to = Vector2(1.0, 0.5)
	return texture
