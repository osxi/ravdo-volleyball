extends GdUnitTestSuite
## The art itself is judged by eye. These tests cover what the look depends on.

const ART_EXTENSIONS: Array[String] = [
	"png", "jpg", "jpeg", "webp", "svg", "exr", "hdr", "glb", "gltf", "obj", "fbx", "blend"
]


func _describe(art_seed: int) -> String:
	var backdrop := (
		auto_free((load("res://game/view/backdrop/backdrop.tscn") as PackedScene).instantiate())
		as Backdrop
	)
	backdrop.art_seed = art_seed
	add_child(backdrop)
	var lines: Array[String] = []
	var environment := (backdrop.get_node("WorldEnvironment") as WorldEnvironment).environment
	var planet := backdrop.get_node("Planet") as MeshInstance3D
	for paint: ShaderMaterial in [environment.sky.sky_material, planet.material_override]:
		lines.append(str(paint.get_shader_parameter(&"seed_offset")))
	var station := backdrop.get_node("StationOrbit/Station")
	for part: MeshInstance3D in station.find_children("*", "MeshInstance3D", true, false):
		var paint := part.material_override as ShaderMaterial
		var skin: Variant = paint.get_shader_parameter(&"part_seed") if paint != null else null
		lines.append(
			"%s %s %s %s" % [part.transform, part.mesh.get_aabb(), skin, part.mesh.get_class()]
		)
	return "\n".join(lines)


func test_same_art_seed_gives_the_same_backdrop() -> void:
	var first := _describe(5)
	assert_int(first.count("Mesh")).is_greater(40)
	assert_str(_describe(5)).is_equal(first)
	assert_str(_describe(6)).is_not_equal(first)


func test_the_game_has_no_image_or_model_files() -> void:
	assert_array(_art_files("res://game")).is_empty()


func _art_files(folder: String) -> Array[String]:
	var found: Array[String] = []
	for file in DirAccess.get_files_at(folder):
		if file.get_extension().to_lower() in ART_EXTENSIONS:
			found.append(folder.path_join(file))
	for child in DirAccess.get_directories_at(folder):
		found.append_array(_art_files(folder.path_join(child)))
	return found
