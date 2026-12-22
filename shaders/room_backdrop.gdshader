shader_type spatial;
render_mode unshaded;

uniform vec2 floor_center = vec2(4.5, 5.1);
uniform vec2 floor_extent = vec2(5.15, 5.1);
uniform float night = 0.0;
uniform bool whole_house = false;
uniform vec4 rooms[9];
varying vec3 wp;

void vertex() {
	wp = (MODEL_MATRIX * vec4(VERTEX, 1.0)).xyz;
}

void fragment() {
	vec2 p = abs(wp.xz - floor_center) - floor_extent;
	float d = length(max(p, vec2(0.0)));
	if (whole_house) {
		d = 1000.0;
		for (int i = 0; i < 9; ++i) {
			vec2 edge = abs(wp.xz - rooms[i].xy) - rooms[i].zw;
			d = min(d, length(max(edge, vec2(0.0))));
		}
	}
	vec3 bg = mix(vec3(0.32, 0.65, 0.78), vec3(0.76, 0.92, 0.87), smoothstep(-0.08, 1.2, SCREEN_UV.y + 0.22 * SCREEN_UV.x));
	vec3 dusk = mix(vec3(.018, .032, .085), vec3(.096,.156,.225), SCREEN_UV.y);
	bg = mix(bg, dusk, night);
	ALBEDO = bg * (1.0 - 0.42 * exp(-d * 1.7) - 0.12 * exp(-d * 0.45));
}
