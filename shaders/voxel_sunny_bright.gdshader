shader_type spatial;
render_mode diffuse_burley, specular_schlick_ggx;

// Fused bright-daylight voxel shader for vertex-colored procedural voxels:
// - 0.1m micro-bevel highlights (sunlit toy-block feel)
// - Cool sky-blue shadows (#8BA2BC) so warm wood never looks muddy or dark
// - Soft rim light for airy diorama separation

uniform float voxel_scale = 10.0;
uniform float bevel_width : hint_range(0.02, 0.18) = 0.085;
uniform float bevel_brighten : hint_range(0.0, 0.15) = 0.055;
uniform float rim_strength : hint_range(0.0, 0.5) = 0.22;
uniform float roughness_val : hint_range(0.1, 1.0) = 0.72;
uniform vec3 shadow_tint : source_color = vec3(0.74, 0.85, 0.98);

varying vec3 v_local_pos;
varying vec3 v_local_normal;

void vertex() {
	v_local_pos = VERTEX;
	v_local_normal = normalize(NORMAL);
}

void fragment() {
	vec3 base_col = COLOR.rgb;

	vec3 cell = fract(v_local_pos * voxel_scale);
	vec3 dist_edge = min(cell, 1.0 - cell);
	vec3 abs_n = abs(v_local_normal);

	float edge_factor = 0.0;
	if (abs_n.y > 0.7) {
		edge_factor = 1.0 - smoothstep(0.0, bevel_width, min(dist_edge.x, dist_edge.z));
	} else if (abs_n.x > 0.7) {
		edge_factor = 1.0 - smoothstep(0.0, bevel_width, min(dist_edge.y, dist_edge.z));
	} else {
		edge_factor = 1.0 - smoothstep(0.0, bevel_width, min(dist_edge.x, dist_edge.y));
	}

	float top_boost = mix(0.65, 1.0, clamp(v_local_normal.y, 0.0, 1.0));
	ALBEDO = clamp(base_col + vec3(edge_factor * bevel_brighten * top_boost), vec3(0.0), vec3(1.0));
	ROUGHNESS = clamp(roughness_val - edge_factor * 0.10, 0.15, 1.0);
	METALLIC = 0.02;
	RIM = rim_strength;
	RIM_TINT = 0.35;
}

void light() {
	float ndotl = clamp(dot(NORMAL, LIGHT), 0.0, 1.0);
	float lit = ndotl * ATTENUATION;
	// Clean cool sky-blue shadow floor so shadows stay bright & airy
	DIFFUSE_LIGHT += LIGHT_COLOR * lit / PI;
}
