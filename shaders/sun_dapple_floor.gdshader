shader_type spatial;
render_mode blend_add, depth_draw_never, cull_disabled, unshaded;

// Soft golden sunlit tree-leaf dapples swaying gently across the wooden floor

uniform vec3 sun_tint : source_color = vec3(1.0, 0.96, 0.84);
uniform float intensity : hint_range(0.0, 0.35) = 0.16;
uniform float sway_speed : hint_range(0.05, 1.0) = 0.28;

void fragment() {
	vec2 centered = UV * 2.0 - 1.0;
	float window_mask = smoothstep(1.0, 0.22, length(centered));

	vec2 p1 = UV * 6.5 + vec2(sin(TIME * sway_speed) * 0.18, cos(TIME * sway_speed * 0.7) * 0.12);
	vec2 p2 = UV * 10.5 - vec2(cos(TIME * sway_speed * 0.85) * 0.14, sin(TIME * sway_speed * 0.6) * 0.16);
	float leaf_gap = (sin(p1.x) * cos(p1.y) + sin(p2.x + p2.y) * 0.6) * 0.5 + 0.5;
	float dapple = smoothstep(0.40, 0.86, leaf_gap);

	ALBEDO = sun_tint;
	ALPHA = dapple * window_mask * intensity;
}
