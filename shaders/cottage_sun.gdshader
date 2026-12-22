shader_type spatial;
render_mode blend_add, depth_draw_never, unshaded, cull_back;

uniform float daylight = 1.0;
uniform vec2 span = vec2(10., 7.);

void fragment() {
	vec2 p = (UV - vec2(.62,.55))*span;
	vec2 q = vec2(p.x+.51*p.y,p.y-.27*p.x);
	vec2 g = abs(fract(q / vec2(.89,1.14))-.5);
	vec2 pane = 1.-smoothstep(vec2(.416),vec2(.49),g);
	float soft = 1.-smoothstep(.60,1.,length(q/vec2(3.23,2.6)));
	float leaves = sin(p.x*10.1+p.y*2.)*sin(p.y*8.-p.x*2.6)+.5*sin(p.x*18.+p.y*14.);
	ALBEDO = vec3(1.,.69,.26);
	ALPHA = daylight * soft * (.027+.235*pane.x*pane.y*(.42+.58*smoothstep(-.51,.64,leaves)));
}
