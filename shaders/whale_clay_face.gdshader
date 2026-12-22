shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, specular_disabled;

// Painted features on the cheek surface, driven by the existing expressions.
uniform float blink_amount = 0.0;
uniform float happy_amount = 0.0;
uniform float sleep_amount = 0.0;
uniform float mouth_open = 0.0;
uniform bool puff_cheeks = false;

const vec3 INK = vec3(0.025, 0.014, 0.045);
const vec3 LIP = vec3(0.33, 0.065, 0.065);

float dot_mask(vec2 p, vec2 radii) {
	float d = length(p / radii);
	float edge = max(fwidth(d) * 0.6, 0.025);
	return 1.0 - smoothstep(1.0 - edge, 1.0 + edge, d);
}

void fragment() {
	vec2 p = (UV - vec2(0.5, 0.5)) * vec2(39.4, 32.4);
	vec2 q = vec2(abs(p.x), p.y);
	bool asleep = sleep_amount > 0.5;
	bool happy = happy_amount > 0.5 && !asleep;
	float blush = dot_mask(q - vec2(10.6, 4.4), vec2(3.4, 1.7));
	vec4 paint = vec4(1.0, 0.29, 0.22, blush * (happy || puff_cheeks ? 0.62 : 0.39));
	vec2 e = q - vec2(7.4, 0.0);
	vec2 brow = e - vec2(0.0, -5.1 + 0.085 * e.x * e.x);
	paint = mix(paint, vec4(INK, 1.0), dot_mask(brow, vec2(2.7, 0.56)));
	if (asleep || happy || blink_amount > 0.5) {
		vec2 lid = e - vec2(0.0, (happy ? -1.0 : 0.5) + (happy ? 0.13 : -0.08) * e.x * e.x);
		paint = mix(paint, vec4(INK, 1.0), dot_mask(lid, vec2(3.5, 0.78)));
	} else {
		e.y += puff_cheeks ? 0.48 : 0.0;
		float lash = dot_mask(e - vec2(2.5, -2.25 + 0.42 * (2.5 - e.x)), vec2(1.8, 0.6));
		paint = mix(paint, vec4(INK, 1.0), max(lash, dot_mask(e, vec2(3.1, 3.92))));
		vec3 blue = mix(vec3(0.032, 0.060, 0.15), vec3(0.10, 0.55, 0.92), smoothstep(0.3, 3.7, e.y));
		paint = mix(paint, vec4(blue, 1.0), dot_mask(e - vec2(0, 0.42), vec2(2.65, 3.1)));
		paint = mix(paint, vec4(INK, 1.0), dot_mask(e - vec2(0, -0.44), vec2(1.7, 2.6)));
		vec2 glint = vec2(sign(p.x) * e.x, e.y);
		float fleck = max(dot_mask(glint + vec2(0.98, 1.51), vec2(0.98)), dot_mask(glint - vec2(1.2, 1.34), vec2(0.5)));
		paint = mix(paint, vec4(1.0), fleck);
	}
	vec2 m = q - vec2(0.0, 6.45);
	if (mouth_open < 0.08 || asleep) {
		float curve = asleep ? 0.0 : (puff_cheeks ? -0.1 : 0.18 - 0.19 * pow(abs(m.x - 0.88), 2.0));
		m.y -= curve;
		paint = mix(paint, vec4(LIP, 1.0), dot_mask(m, vec2(happy ? 3.4 : 2.45, 0.54)));
	} else {
		float h = 0.55 + 1.72 * mouth_open;
		m.y -= 0.45 * h;
		float inside = dot_mask(m, vec2(2.25, h));
		float tongue = dot_mask(m - vec2(0.0, h), vec2(1.95, h * 0.72));
		paint = mix(paint, vec4(mix(LIP, vec3(1.0, 0.33, 0.35), tongue), 1.0), inside);
	}
	ALBEDO = paint.rgb;
	ALPHA = paint.a;
	EMISSION = paint.rgb * 0.16;
	ROUGHNESS = 1.0;
}
