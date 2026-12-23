class_name Backdrop
extends Node3D
## Everything behind the field: sky, planet and station. It knows nothing about the match, and
## its seed is separate, so art never changes how the game plays.

## Change this for a different sky, planet and station.
@export var art_seed := 1207:
	set(value):
		art_seed = value
		if is_node_ready():
			_generate()

## Slow turns, in radians per second.
@export var sky_drift := 0.0025
@export var planet_spin := 0.006
@export var station_turn := 0.035

var _time := 0.0

@onready var _environment: Environment = ($WorldEnvironment as WorldEnvironment).environment
@onready var _sun: DirectionalLight3D = $Sun
@onready var _planet: MeshInstance3D = $Planet
@onready var _atmosphere: MeshInstance3D = $Atmosphere
@onready var _orbit: Node3D = $StationOrbit
@onready var _orbit_center := _orbit.position
@onready var _station: Station = $StationOrbit/Station


func _ready() -> void:
	_generate()


func _process(delta: float) -> void:
	_environment.sky_rotation.y += sky_drift * delta
	_planet.rotate_y(planet_spin * delta)
	_station.rotate_y(station_turn * delta)
	_time += delta
	_orbit.position = _orbit_center + Vector3(cos(_time * 0.05), sin(_time * 0.08), 0.0) * 0.35


func _generate() -> void:
	var rng := RandomNumberGenerator.new()
	rng.seed = art_seed
	var sun_direction := _sun.global_basis.z
	_paint(_environment.sky.sky_material, _offset(rng), sun_direction)
	_paint(_planet.material_override, _offset(rng), sun_direction)
	_paint(_atmosphere.material_override, Vector3.ZERO, sun_direction)
	_station.build(rng.randi())


func _offset(rng: RandomNumberGenerator) -> Vector3:
	return Vector3(rng.randf(), rng.randf(), rng.randf()) * 50.0


func _paint(material: Material, seed_offset: Vector3, sun_direction: Vector3) -> void:
	var paint := material as ShaderMaterial
	paint.set_shader_parameter(&"seed_offset", seed_offset)
	paint.set_shader_parameter(&"sun_direction", sun_direction)
