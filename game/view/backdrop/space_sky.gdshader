shader_type sky;
render_mode use_half_res_pass;
// Nebula and stars. The soft nebula is drawn at half resolution, the sharp stars at full.

#include "res://game/view/backdrop/noise.gdshaderinc"

uniform vec3 seed_offset;
uniform vec3 color_a : source_color = vec3(0.16, 0.10, 0.42);
uniform vec3 color_b : source_color = vec3(0.62, 0.16, 0.42);
uniform vec3 color_c : source_color = vec3(0.10, 0.42, 0.52);

vec3 nebula(vec3 direction) {
	vec3 p = direction * 3.2 + seed_offset;
	vec3 warp = vec3(fbm(p + 3.1, 4), fbm(p + 11.7, 4), fbm(p + 23.9, 4)) - 0.5;
	float density = fbm(p + warp * 3.2, 7);
	float cloud = smoothstep(0.36, 0.78, density);
	// Thin bright threads where the noise crosses its middle value.
	float threads = pow(1.0 - abs(fbm(p * 1.6 + warp * 4.0 + 7.0, 6) * 2.0 - 1.0), 9.0);
	float dust = smoothstep(0.44, 0.70, fbm(p * 1.9 - warp * 2.2 + 40.0, 6));
	vec3 color = mix(color_a, color_b, smoothstep(0.42, 0.60, fbm(p * 0.9 + warp + 60.0, 3)));
	color = mix(color, color_c, smoothstep(0.52, 0.66, fbm(p * 0.8 - warp + 80.0, 3)));
	vec3 deep_space = vec3(0.004, 0.005, 0.014);
	vec3 gas = color * cloud * (0.55 + threads * 1.5) + color * color * cloud * cloud * 1.2;
	return deep_space + gas * (1.0 - dust * 0.85);
}

// One star at most per grid cell. Higher density gives more, smaller-looking gaps.
vec3 stars(vec3 direction, float density, float size) {
	vec3 cell = floor(direction * density);
	vec3 random = hash33(cell + floor(seed_offset * 10.0));
	if (random.x > 0.10) {
		return vec3(0.0);
	}
	vec3 center = normalize(cell + 0.5 + (random - 0.5) * 0.4);
	float distance_to_star = length(direction - center);
	float brightness = pow(random.y, 9.0) * 3.2 + 0.10;
	float twinkle = 0.85 + 0.15 * sin(TIME * (0.6 + random.z * 1.8) + random.z * 40.0);
	vec3 tint = mix(vec3(1.0, 0.82, 0.68), vec3(0.70, 0.84, 1.0), random.z);
	return tint * brightness * twinkle * smoothstep(size, 0.0, distance_to_star);
}

void sky() {
	if (AT_CUBEMAP_PASS) {
		// Nothing in the scene reflects the sky, so skip the work.
		COLOR = vec3(0.01, 0.01, 0.03);
	} else if (AT_HALF_RES_PASS) {
		COLOR = nebula(EYEDIR);
	} else {
		COLOR = HALF_RES_COLOR.rgb;
		COLOR += stars(EYEDIR, 26.0, 0.0030) + stars(EYEDIR, 75.0, 0.0015) * 0.6;
	}
}
