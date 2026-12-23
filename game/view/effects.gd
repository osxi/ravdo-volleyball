class_name Effects
extends Node2D
## Short bursts of light and sparks that answer simulation events.

const BURST_SECONDS := 0.55
const SPARK_DRAG := 2.6


class Spark:
	var position: Vector2
	var velocity: Vector2


class Burst:
	var center: Vector2
	var color: Color
	var reach: float
	var age := 0.0
	var sparks: Array[Spark] = []


## Bigger moments get a wider ring and more sparks.
const REACH := {
	SimEvent.Kind.WALL_HIT: 34.0,
	SimEvent.Kind.PADDLE_HIT: 80.0,
	SimEvent.Kind.POINT: 260.0,
}
const SPARKS := {
	SimEvent.Kind.WALL_HIT: 6,
	SimEvent.Kind.PADDLE_HIT: 18,
	SimEvent.Kind.POINT: 60,
}

var _bursts: Array[Burst] = []
var _light := Palette.soft_light()
var _rng := RandomNumberGenerator.new()


func _init() -> void:
	material = CanvasItemMaterial.new()
	(material as CanvasItemMaterial).blend_mode = CanvasItemMaterial.BLEND_MODE_ADD


func react(event: SimEvent) -> void:
	if event.kind not in REACH:
		return
	var burst := Burst.new()
	burst.center = event.position
	burst.color = Palette.BALL
	if event.kind != SimEvent.Kind.WALL_HIT:
		burst.color = Palette.PLAYERS[event.side]
	burst.reach = REACH[event.kind]
	for i: int in SPARKS[event.kind]:
		var spark := Spark.new()
		spark.position = event.position
		var speed := burst.reach * _rng.randf_range(1.0, 5.0)
		spark.velocity = Vector2.from_angle(_rng.randf_range(0.0, TAU)) * speed
		burst.sparks.append(spark)
	_bursts.append(burst)


func active_count() -> int:
	return _bursts.size()


func _process(delta: float) -> void:
	for burst in _bursts:
		burst.age += delta
		for spark in burst.sparks:
			spark.position += spark.velocity * delta
			spark.velocity *= exp(-SPARK_DRAG * delta)
	_bursts = _bursts.filter(func(burst: Burst) -> bool: return burst.age < BURST_SECONDS)
	queue_redraw()


func _draw() -> void:
	for burst in _bursts:
		var life := 1.0 - burst.age / BURST_SECONDS
		var spread := 1.0 - life * life * life
		var glow := Vector2.ONE * burst.reach * 2.4
		var glow_color := Color(burst.color, 0.7 * life * life)
		draw_texture_rect(_light, Rect2(burst.center - glow / 2.0, glow), false, glow_color)
		draw_arc(
			burst.center,
			burst.reach * spread,
			0.0,
			TAU,
			64,
			Color(burst.color, 0.8 * life),
			1.0 + 3.0 * life,
			true
		)
		for spark in burst.sparks:
			var tail := spark.position - spark.velocity * 0.03
			draw_line(tail, spark.position, Color(burst.color, life), 2.0, true)
