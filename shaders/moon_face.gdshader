shader_type spatial;
render_mode blend_mix, depth_draw_opaque, cull_back, specular_disabled;

// Each head voxel spans 2 × 2 pixels. Mirror about the centre of the face.
uniform float blink_amount : hint_range(0.0, 1.0) = 0.0;
uniform float happy_amount : hint_range(0.0, 1.0) = 0.0;
uniform float sleep_amount : hint_range(0.0, 1.0) = 0.0;
uniform float mouth_open : hint_range(0.0, 1.0) = 0.0;
uniform bool puff_cheeks = false;

const vec4 CLEAR = vec4(0.0);
const vec4 INK = vec4(0.015, 0.008, 0.026, 1.0);
const vec4 LASH = vec4(0.055, 0.021, 0.052, 1.0);
const vec4 IRIS_RIM = vec4(0.029, 0.048, 0.14, 1.0);
const vec4 IRIS = vec4(0.041, 0.067, 0.19, 1.0);
const vec4 BLUE = vec4(0.093, 0.21, 0.46, 1.0);
const vec4 SKY = vec4(0.24, 0.43, 0.74, 1.0);
const vec4 GLINT = vec4(0.83, 0.89, 0.96, 1.0);
const vec4 LIP = vec4(0.33, 0.103, 0.135, 0.84);
const vec4 MOUTH = vec4(0.23, 0.047, 0.079, 1.0);
const vec4 TONGUE = vec4(0.96, 0.29, 0.34, 1.0);

// The lash follows the cheek in small steps. During a blink it passes over
// the iris instead of collapsing the pupil or swapping the eye in one frame.
vec4 open_eye(int x, int y, bool left) {
	int edge = min(x - 7, 22 - x);
	int top = 15 + (edge < 5 ? 1 : 0) + (edge < 2 ? 1 : 0);
	int bottom = 29 - (edge < 5 ? 1 : 0) - (edge < 3 ? 1 : 0) - (edge < 2 ? 2 : 0);
	int lid = int(round(mix(float(top), 24.0 - float(max(0, 2-edge/2)), blink_amount)));
	if (x > 22) {
		return y == lid || (x == 23 && y == lid+1) ? LASH : CLEAR;
	}
	if (y < lid || y > bottom - int(round(2.0 * blink_amount))) {
		return CLEAR;
	}
	if (y <= lid + (edge < 2 ? 1 : 2) + (puff_cheeks ? 1 : 0)) {
		return INK;
	}
	if (x <= 8 || x >= 21) {
		return y <= 21 ? vec4(0.49, 0.55, 0.74, 1.0) : vec4(0.87, 0.89, 0.99, 1.0);
	}
	if (x == 9 || x == 20 || y == bottom) {
		return IRIS_RIM;
	}
	// Both eyes catch the light from the same direction.
	int shine = left ? 29 - x : x;
	if (shine >= 11 && shine <= 13 && y >= 19 && y <= 21) {
		return vec4(0.92, 0.97, 1.0, 1.0);
	}
	if (shine >= 16 && shine <= 17 && y >= 24 && y <= 25) {
		return GLINT;
	}
	if (x >= 13 && x <= 16 && y <= 24) {
		return IRIS_RIM;
	}
	if (y >= 26 && x >= 12 && x <= 17) {
		return puff_cheeks ? vec4(0.63, 0.44, 0.61, 1.0) : SKY;
	}
	return y >= 24 ? BLUE : IRIS;
}


vec4 closed_eye(int x, int y, bool happy) {
	if (x > 23) {
		return CLEAR;
	}
	int edge = min(x - 7, 23 - x);
	int bend = max(0, 3 - edge / 2);
	int lid = happy ? 20 + bend : 24 - min(bend, 2);
	return y >= lid && y <= lid + (edge < 2 ? 1 : 2) ? INK : CLEAR;
}

vec4 mouth(int x, int y, bool happy, bool asleep) {
	if (asleep) {
		return x < 3 && y == 34 ? LIP : CLEAR;
	}
	if (mouth_open < 0.08) {
		if (puff_cheeks) {
			// The short creases at the ends give the cheeks a little volume.
			if ((x == 5 && (y == 32 || y == 35)) || (x == 4 && (y == 33 || y == 34))) {
				return LIP;
			}
			return x < 4 && y == (x == 0 ? 33 : 34) ? LIP : CLEAR;
		}
		if (!happy) {return (x<=2 && y==(x<2?34:33)) ? vec4(0.37,0.12,0.095,0.84) : CLEAR;}
		int corner = 5;
		int row = x == 0 || x == corner ? 33 : 34;
		return x <= corner && (y == row || (y == row + 1 && (happy || x < corner))) ? LIP : CLEAR;
	}
	// Match the three lip-sync levels without stretching the mouth to the chin.
	int level = mouth_open < 0.35 ? 0 : (mouth_open < 0.68 ? 1 : 2);
	int bottom = 35 + level * 2;
	int width = 3 + level;
	if (x > width || y < 33 || y > bottom) {
		return CLEAR;
	}
	if (x == width) {
		return y < bottom - level && (level == 0 || y > 33) ? LIP : CLEAR;
	}
	if (x == width - 1 && y == bottom && level > 0) {
		return CLEAR;
	}
	return y >= bottom - min(level, 1) ? TONGUE : MOUTH;
}

vec4 face_pixel(vec2 p) {
	int x = int(floor(abs(p.x)));
	int y = int(floor(p.y)) - 2;
	bool asleep = sleep_amount > 0.5;
	bool happy = happy_amount > 0.5 && !asleep;
	if (x >= 8 && x <= 18 && y >= 10 && y <= 12) {
		int brow = (x < 10 || x >= 17) ? 11 : 10;
		if (y == brow || (y == brow + 1 && x > 10 && x < 14)) {
			return vec4(0.092, 0.075, 0.125, 0.71);
		}
	}
	if (x >= 7 && x <= 25 && y >= 15 && y <= 28) {
		if (asleep || happy || blink_amount >= 0.85) {
			return closed_eye(x, y, happy);
		}
		return open_eye(x, y, p.x < 0.0);
	}
	if (x >= 12 && x <= 22 && y >= 29 && y <= 32) {
		int d = abs(x-17);
		if (d > 3 && (y == 29 || y == 32)) {
			return CLEAR;
		}
		float blush = d < 4 && (y == 30 || y == 31) ? 0.36 : 0.19;
		return vec4(1.0, 0.22, 0.27, blush + (happy || puff_cheeks ? 0.14 : 0.0));
	}
	if (x <= 6 && y >= 32 && y <= 39) {
		return mouth(x, y, happy, asleep);
	}
	return CLEAR;
}

void fragment() {
	vec2 p = (UV - vec2(0.5, 0.0)) * vec2(56.0, 48.0);
	// Only filter when zoomed out. Average premultiplied samples to keep
	// the outline from turning black where it meets transparent skin.
	vec2 dx = dFdx(p);
	vec2 dy = dFdy(p);
	vec4 col;
	if (max(length(dx), length(dy)) <= 0.5) {
		col = face_pixel(p);
	} else {
		vec4 acc = vec4(0.0);
		for (int j = -1; j <= 1; j++) {
			for (int i = -1; i <= 1; i++) {
				vec4 c = face_pixel(p + (float(i) * dx + float(j) * dy) / 3.0);
				acc += vec4(c.rgb * c.a, c.a);
			}
		}
		col = vec4(acc.rgb / max(acc.a, 0.0001), acc.a / 9.0);
	}
	ALBEDO = col.rgb;
	ALPHA = col.a;
	EMISSION = col.rgb * 0.24;
	ROUGHNESS = 1.0;
}
