// Small value-noise helpers shared by the backdrop shaders.

// Adapted from "Hash without Sine" by David Hoskins, MIT: licenses/hash-without-sine.txt
float hash31(vec3 p) {
	p = fract(p * vec3(0.1031, 0.1030, 0.0973));
	p += dot(p, p.yxz + 33.33);
	return fract((p.x + p.y) * p.z);
}

vec3 hash33(vec3 p) {
	return vec3(hash31(p), hash31(p + 19.7), hash31(p + 47.3));
}

float value_noise(vec3 p) {
	vec3 cell = floor(p);
	vec3 f = fract(p);
	f = f * f * (3.0 - 2.0 * f);
	vec2 e = vec2(0.0, 1.0);
	float near = mix(
		mix(hash31(cell), hash31(cell + e.yxx), f.x),
		mix(hash31(cell + e.xyx), hash31(cell + e.yyx), f.x), f.y);
	float far = mix(
		mix(hash31(cell + e.xxy), hash31(cell + e.yxy), f.x),
		mix(hash31(cell + e.xyy), hash31(cell + e.yyy), f.x), f.y);
	return mix(near, far, f.z);
}

// Layered noise from 0 to 1. More octaves add finer detail.
float fbm(vec3 p, int octaves) {
	float total = 0.0;
	float strength = 0.5;
	float sum = 0.0;
	for (int i = 0; i < octaves; i++) {
		total += value_noise(p) * strength;
		sum += strength;
		strength *= 0.5;
		p = p * 2.03 + 17.1;
	}
	return total / sum;
}
