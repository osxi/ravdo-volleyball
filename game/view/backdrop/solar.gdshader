shader_type spatial;
render_mode cull_disabled;
// Solar panel: dark blue cells between thin metal lines.

uniform vec2 cells = vec2(10.0, 4.0);

void fragment() {
	vec2 grid = UV * cells;
	vec2 inside = fract(grid);
	vec2 to_edge = min(inside, 1.0 - inside);
	vec2 width = fwidth(grid) + 0.03;
	float cell = smoothstep(0.0, width.x, to_edge.x) * smoothstep(0.0, width.y, to_edge.y);
	vec3 blue = mix(vec3(0.03, 0.06, 0.20), vec3(0.06, 0.16, 0.42), inside.y);
	ALBEDO = mix(vec3(0.55, 0.50, 0.42), blue, cell);
	EMISSION = blue * cell * 0.35;
	METALLIC = 0.6;
	ROUGHNESS = 0.3;
}
