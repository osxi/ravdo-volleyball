shader_type spatial;
// Station hull: plating lines, slight color differences between plates, and lit windows.

#include "res://game/view/backdrop/noise.gdshaderinc"

uniform vec3 hull_color : source_color = vec3(0.62, 0.65, 0.70);
// Plates around and along the part.
uniform vec2 plates = vec2(12.0, 4.0);
// Share of plates that have a lit window.
uniform float window_share = 0.0;
uniform float part_seed = 0.0;

void fragment() {
	vec2 grid = UV * plates;
	vec2 cell = floor(grid);
	vec2 inside = fract(grid);
	float shade = hash31(vec3(cell, part_seed));

	vec2 to_edge = min(inside, 1.0 - inside);
	vec2 width = fwidth(grid) * 0.8 + 0.02;
	float plate = smoothstep(0.0, width.x, to_edge.x) * smoothstep(0.0, width.y, to_edge.y);
	ALBEDO = hull_color * mix(0.72, 1.05, shade) * mix(0.45, 1.0, plate);
	METALLIC = 0.35;
	ROUGHNESS = mix(0.45, 0.75, shade);

	float lit = step(1.0 - window_share, hash31(vec3(cell, part_seed + 9.0)));
	vec2 pane = smoothstep(vec2(0.22, 0.30), vec2(0.30, 0.38), inside)
			* smoothstep(vec2(0.22, 0.30), vec2(0.30, 0.38), 1.0 - inside);
	vec3 warm = mix(vec3(1.0, 0.55, 0.18), vec3(0.45, 0.80, 1.0), step(0.85, shade));
	EMISSION = warm * lit * pane.x * pane.y * 2.6;
}
