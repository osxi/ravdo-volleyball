class_name Station
extends Node3D
## An orbital station assembled from simple meshes: a spine of modules, a turning habitat ring,
## solar wings and blinking lights. The same seed always builds the same station.

const HULL := preload("res://game/view/backdrop/hull.gdshader")
const SOLAR := preload("res://game/view/backdrop/solar.gdshader")
const HULL_COLORS: Array[Color] = [
	Color(0.66, 0.69, 0.74), Color(0.52, 0.56, 0.63), Color(0.72, 0.68, 0.62)
]
const ACCENT := Color(0.85, 0.42, 0.16)
## Radians per second.
const RING_SPIN := 0.12
const BLINK_SECONDS := 2.4

var _rng := RandomNumberGenerator.new()
var _ring: Node3D
var _beacons: Array[MeshInstance3D] = []
var _time := 0.0


func _process(delta: float) -> void:
	_time += delta
	if _ring != null:
		_ring.rotate_x(RING_SPIN * delta)
	for i in _beacons.size():
		var phase := fposmod(_time / BLINK_SECONDS + float(i) / _beacons.size(), 1.0)
		_beacons[i].visible = phase < 0.12


## Builds the station along the X axis, about ten units long. Replaces any earlier one.
func build(art_seed: int) -> void:
	for child in get_children():
		child.free()
	_beacons.clear()
	_rng.seed = art_seed
	_ring = null
	var half_length := _build_spine()
	_build_ring(_rng.randf_range(1.9, 2.3))
	for end: float in [-1.0, 1.0]:
		_build_wing(end * half_length * 0.68)
		_add_beacon(Vector3(end * (half_length + 0.25), 0.0, 0.0), Color(1.0, 0.25, 0.2))
	_build_dish(Vector3(half_length * 0.42, 0.0, 0.0))


## A row of modules of different widths, joined by narrow collars. Returns half its length.
func _build_spine() -> float:
	var lengths: Array[float] = []
	var total := 0.0
	for i in _rng.randi_range(6, 8):
		lengths.append(_rng.randf_range(0.8, 1.5))
		total += lengths[i] + 0.12
	var x := -total / 2.0
	for i in lengths.size():
		var radius := _rng.randf_range(0.30, 0.52)
		var center := Vector3(x + lengths[i] / 2.0, 0.0, 0.0)
		var color := HULL_COLORS[_rng.randi() % HULL_COLORS.size()]
		_add_tube(self, center, radius, lengths[i], _hull(color, Vector2(18.0, 5.0), 0.16))
		var collar := Vector3(x + lengths[i] + 0.06, 0.0, 0.0)
		_add_tube(self, collar, 0.24, 0.14, _hull(ACCENT, Vector2(8.0, 1.0), 0.0))
		_add_equipment(center, radius, lengths[i])
		x += lengths[i] + 0.12
	for end: float in [-1.0, 1.0]:
		var cap := CylinderMesh.new()
		cap.top_radius = 0.10
		cap.bottom_radius = 0.28
		cap.height = 0.35
		var place := Transform3D(
			Basis(Vector3.BACK, -end * PI / 2.0), Vector3(end * (total / 2.0 + 0.1), 0.0, 0.0)
		)
		_add(self, cap, _hull(HULL_COLORS[1], Vector2(10.0, 2.0), 0.0), place)
	return total / 2.0


## Tanks and boxes around a module, so its outline is not a plain tube.
func _add_equipment(center: Vector3, radius: float, length: float) -> void:
	for i in _rng.randi_range(2, 5):
		var box := BoxMesh.new()
		box.size = Vector3(
			_rng.randf_range(0.12, length * 0.5),
			_rng.randf_range(0.08, 0.20),
			_rng.randf_range(0.10, 0.26)
		)
		var turn := Basis(Vector3.RIGHT, _rng.randf_range(0.0, TAU))
		var along := Vector3(_rng.randf_range(-0.3, 0.3) * length, 0.0, 0.0)
		var place := Transform3D(turn, center + along + turn * Vector3(0.0, radius, 0.0))
		_add(self, box, _hull(HULL_COLORS[i % 3], Vector2(3.0, 2.0), 0.0), place)


## The habitat ring turns around the spine on its spokes.
func _build_ring(radius: float) -> void:
	_ring = Node3D.new()
	add_child(_ring)
	for spacing: float in [-0.28, 0.28]:
		var rim := TorusMesh.new()
		rim.outer_radius = radius + 0.07
		rim.inner_radius = radius - 0.07
		rim.rings = 96
		var place := Transform3D(Basis(Vector3.BACK, PI / 2.0), Vector3(spacing, 0.0, 0.0))
		_add(_ring, rim, _hull(ACCENT, Vector2(48.0, 2.0), 0.0), place)
	var band := CylinderMesh.new()
	band.top_radius = radius
	band.bottom_radius = radius
	band.height = 0.5
	band.cap_top = false
	band.cap_bottom = false
	band.radial_segments = 96
	var skin := _hull(HULL_COLORS[0], Vector2(72.0, 6.0), 0.42)
	_add(_ring, band, skin, Transform3D(Basis(Vector3.BACK, PI / 2.0), Vector3.ZERO))
	var inner := band.duplicate() as CylinderMesh
	inner.top_radius = radius - 0.06
	inner.bottom_radius = radius - 0.06
	inner.flip_faces = true
	var lining := _hull(HULL_COLORS[1], Vector2(48.0, 6.0), 0.30)
	_add(_ring, inner, lining, Transform3D(Basis(Vector3.BACK, PI / 2.0), Vector3.ZERO))
	var spokes := _rng.randi_range(4, 6)
	for i in spokes:
		var turn := Basis(Vector3.RIGHT, TAU * i / spokes)
		var spoke := CylinderMesh.new()
		spoke.top_radius = 0.07
		spoke.bottom_radius = 0.11
		spoke.height = radius - 0.3
		var place := Transform3D(turn, turn * Vector3(0.0, radius / 2.0 + 0.15, 0.0))
		_add(_ring, spoke, _hull(HULL_COLORS[2], Vector2(6.0, 8.0), 0.12), place)


## A mast across the spine with rows of solar panels above and below it.
func _build_wing(x: float) -> void:
	var rows := _rng.randi_range(3, 4)
	var reach := 0.9 + rows * 0.78
	var mast := BoxMesh.new()
	mast.size = Vector3(0.08, reach * 2.0, 0.08)
	_add(
		self,
		mast,
		_hull(HULL_COLORS[1], Vector2(2.0, 24.0), 0.0),
		Transform3D(Basis(), Vector3(x, 0.0, 0.0))
	)
	var tilt := Basis(Vector3.UP, _rng.randf_range(-0.5, 0.5))
	for direction: float in [-1.0, 1.0]:
		for row in rows:
			for half: float in [-1.0, 1.0]:
				var panel := QuadMesh.new()
				panel.size = Vector2(0.95, 0.68)
				var offset := tilt * Vector3(half * 0.54, 0.0, 0.0)
				var height := direction * (1.15 + row * 0.78)
				var place := Transform3D(tilt, Vector3(x, height, 0.0) + offset)
				_add(self, panel, _solar(), place)
		_add_beacon(Vector3(x, direction * (reach + 0.08), 0.0), Color(0.5, 0.9, 1.0))


func _build_dish(at: Vector3) -> void:
	var mast := CylinderMesh.new()
	mast.top_radius = 0.03
	mast.bottom_radius = 0.05
	mast.height = 1.0
	var lean := Basis(Vector3.RIGHT, 0.7)
	_add(
		self,
		mast,
		_hull(HULL_COLORS[1], Vector2(3.0, 6.0), 0.0),
		Transform3D(lean, at + lean * Vector3(0.0, 0.8, 0.0))
	)
	var dish := CylinderMesh.new()
	dish.top_radius = 0.42
	dish.bottom_radius = 0.06
	dish.height = 0.18
	_add(
		self,
		dish,
		_hull(HULL_COLORS[2], Vector2(12.0, 2.0), 0.0),
		Transform3D(lean, at + lean * Vector3(0.0, 1.35, 0.0))
	)


func _add_tube(
	parent: Node3D, center: Vector3, radius: float, length: float, skin: Material
) -> void:
	var tube := CylinderMesh.new()
	tube.top_radius = radius
	tube.bottom_radius = radius
	tube.height = length
	tube.radial_segments = 32
	_add(parent, tube, skin, Transform3D(Basis(Vector3.BACK, PI / 2.0), center))


func _add_beacon(at: Vector3, color: Color) -> void:
	var bulb := SphereMesh.new()
	bulb.radius = 0.06
	bulb.height = 0.12
	var glow := StandardMaterial3D.new()
	glow.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	glow.albedo_color = color * 4.0
	_beacons.append(_add(self, bulb, glow, Transform3D(Basis(), at)))


func _add(parent: Node3D, mesh: Mesh, skin: Material, place: Transform3D) -> MeshInstance3D:
	var part := MeshInstance3D.new()
	part.mesh = mesh
	part.material_override = skin
	part.transform = place
	parent.add_child(part)
	return part


func _hull(color: Color, plates: Vector2, window_share: float) -> ShaderMaterial:
	var skin := ShaderMaterial.new()
	skin.shader = HULL
	skin.set_shader_parameter(&"hull_color", color)
	skin.set_shader_parameter(&"plates", plates)
	skin.set_shader_parameter(&"window_share", window_share)
	skin.set_shader_parameter(&"part_seed", _rng.randf_range(0.0, 100.0))
	return skin


func _solar() -> ShaderMaterial:
	var skin := ShaderMaterial.new()
	skin.shader = SOLAR
	return skin
