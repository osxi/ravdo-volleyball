shader_type spatial;
render_mode unshaded;
// Oceans, land, ice, clouds and city lights on the night side.

#include "res://game/view/backdrop/noise.gdshaderinc"

uniform vec3 seed_offset;
// Points from the planet to the sun, in world space.
uniform vec3 sun_direction = vec3(0.0, 1.0, 0.0);
uniform vec3 ocean_color : source_color = vec3(0.02, 0.12, 0.24);
uniform vec3 shore_color : source_color = vec3(0.06, 0.38, 0.44);
uniform vec3 land_color : source_color = vec3(0.24, 0.22, 0.26);
uniform vec3 cloud_color : source_color = vec3(0.42, 0.54, 0.72);

varying vec3 surface;
varying vec3 world_normal;

void vertex() {
	surface = normalize(VERTEX);
	world_normal = normalize(mat3(MODEL_MATRIX) * NORMAL);
}

void fragment() {
	vec3 p = normalize(surface) * 2.6 + seed_offset;
	float height = fbm(p + (fbm(p * 2.0, 3) - 0.5) * 0.9, 7);
	float land = smoothstep(0.52, 0.54, height);
	vec3 color = mix(ocean_color, shore_color, smoothstep(0.42, 0.53, height));
	color = mix(color, mix(land_color, land_color * 2.0, smoothstep(0.54, 0.70, height)), land);

	vec3 swirl = p * vec3(1.6, 3.4, 1.6) + 30.0;
	float clouds = smoothstep(0.50, 0.74, fbm(swirl + fbm(swirl * 1.3, 3) * 1.4, 6));
	color = mix(color, cloud_color, clouds * 0.85);

	float sun = dot(normalize(world_normal), sun_direction);
	float day = smoothstep(-0.12, 0.45, sun);
	vec3 dusk = vec3(0.9, 0.35, 0.22) * smoothstep(0.22, 0.0, abs(sun - 0.02)) * 0.16;

	float towns = smoothstep(0.62, 0.80, value_noise(p * 46.0)) * smoothstep(0.45, 0.65, fbm(p * 6.0, 3));
	vec3 lights = vec3(1.0, 0.66, 0.30) * towns * land * (1.0 - clouds) * (1.0 - day) * 1.3;

	ALBEDO = color * day + color * dusk + lights + color * 0.012;
}
