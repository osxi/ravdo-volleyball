shader_type spatial;
render_mode unshaded, blend_add, cull_front, depth_draw_never;
// A thin halo: a slightly larger sphere seen from inside, brightest at the planet's edge.

uniform vec3 sun_direction = vec3(0.0, 1.0, 0.0);
uniform vec3 tint : source_color = vec3(0.30, 0.68, 1.0);

varying vec3 world_normal;

void vertex() {
	world_normal = normalize(mat3(MODEL_MATRIX) * NORMAL);
}

void fragment() {
	float rim = abs(dot(NORMAL, VIEW));
	float day = smoothstep(-0.35, 0.6, dot(normalize(world_normal), sun_direction));
	ALBEDO = tint * pow(rim * 2.6, 2.4) * day * 1.4;
}
