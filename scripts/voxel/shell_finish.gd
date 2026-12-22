extends RefCounted
## Each room owns exactly its half of the wall, even at a shared doorway.
## One finish is reused by the floor and every wall facing that room.
const HALF := 0.085
const WHITE := Color("#FFF9E6")
const GOLD := Color("#FFCE61")
const PALETTES := {
	"barn": ["#FFE6C7", "#56352D", "#858087"],
	"alcove": ["#FFE1BB", "#E58648", "#F3C588"],
	"lattice": ["#FFEBCA", "#492933", "#CB925C"],
}

var base := "sea"
var pattern := "plain"
var original := true
var wall := Color("#FFF0D3")
var post := Color("#945942")
var trim := Color("#DE9D67")
var floor_color := Color("#E7B582")
var accent: Color


func _init(spec: Variant, tint: Color) -> void:
	accent = tint
	if spec is Dictionary and spec.is_empty():
		wall = Color("#FFE3BB")
		trim = Color("#AB6136")
		post = Color("#743F2B")
		accent = Color("#93552F")
		floor_color = Color("#D7944F")
	if not spec is Dictionary:
		return
	if PALETTES.has(spec.get("base")):
		base = spec.base
	if spec.get("pattern") in ["stripe", "wave", "star"]:
		pattern = spec.pattern
	var palette: Array = PALETTES.get(base, [])
	var colors = spec.get("colors")
	if colors is Array and colors.size() == 3:
		var valid := true
		for c in colors:
			if not c is String or c.length() != 7 or not c.begins_with("#") or not Color.html_is_valid(c):
				valid = false
		if valid:
			palette = colors
	original = palette.is_empty() and pattern == "plain"
	if palette.is_empty():
		return
	wall = Color(palette[0])
	trim = Color(palette[1])
	floor_color = Color(palette[2])
	accent = trim
	post = trim.darkened(0.20)
	if base == "barn":
		post = trim.lerp(Color("#DB8A44"), 0.57)
	elif base == "alcove":
		post = trim.lerp(wall, 0.42)
	elif base == "lattice":
		post = trim.lerp(Color("#C1763C"), 0.26)


func floor_spec(wet: bool) -> Dictionary:
	if original:
		return {}
	return {"tiled": wet or base == "barn", "color": floor_color, "pattern": pattern,
			"border": trim, "base": base}


func _crown(v, a: float, b: float, side: int) -> void:
	if base == "sea":
		v.face(a, 2.48, 0, b, 2.56, HALF, side, trim)
		v.face(a, 2.56, 0, b, 2.70, HALF, side, accent.darkened(0.10))
	elif base == "alcove":
		v.face(a, 2.48, 0, b, 2.62, 0.12, side, post)
		v.face(a, 2.62, 0, b, 2.70, 0.14, side, trim)
	else:
		v.face(a, 2.48, 0, b, 2.53, 0.12, side, post)
		v.face(a, 2.53, 0, b, 2.65, 0.18, side, trim)
		v.face(a, 2.65, 0, b, 2.70, 0.20, side, trim.darkened(0.30))
		var count := floori((b-a) / 0.38)
		for i in count:
			var x := a + (b-a) * (i+0.5) / count
			v.face(x-0.05, 2.47, 0.12, x+0.05, 2.56, 0.22, side, post)


func panel(low, high, a: float, b: float, side: int) -> void:
	_crown(high, a, b, side)
	if base == "sea":
		low.face(a, 0, 0, b, 0.27, HALF, side, wall)
		low.face(a, 0.27, 0, b, 0.33, HALF, side, trim)
		low.face(a, 0.33, 0, b, 0.36, HALF, side, accent.lightened(0.12))
		low.face(a, 0.03, HALF, b, 0.21, 0.10, side, accent)
		high.face(a, 0.36, 0, b, 0.80, HALF, side, accent.lightened(0.46))
		high.face(a, 0.80, 0, b, 0.88, HALF, side, trim)
		high.face(a, 0.88, 0, b, 2.48, HALF, side, wall.lerp(accent, 0.09))
		if original and b-a>.32:
			for x:float in [a,b-.11]:
				high.face(x,.36,HALF,x+.11,2.48,.135,side,post)
				high.face(x+.014,.36,.135,x+.032,2.48,.141,side,trim)
		return
	high.face(a, 0.36, 0, b, 2.48, HALF, side, wall)
	if base == "alcove":
		low.face(a, 0, 0, b, 0.08, 0.13, side, trim)
		low.face(a, 0.08, 0, b, 0.31, 0.12, side, post)
		low.face(a, 0.31, 0, b, 0.36, 0.10, side, wall)
		# A continuous scalloped plaster cornice, with a golden reveal.
		var n := maxi(1, ceili((b-a)/0.16))
		var bays := maxi(1, roundi((b-a)/2.7))
		for i in n:
			var x := lerpf(a, b, float(i)/n)
			var end := lerpf(a, b, float(i+1)/n)
			var h := 2.29 - 0.11*cos(TAU*bays*i/n)
			var rise := 2.29 - 0.11*cos(TAU*bays*(i+1)/n) - h
			high.face(x, h, HALF, end, 2.48, 0.13, side, post, Vector2(rise, 0))
			high.face(x, h-0.04, HALF, end, h, 0.12, side, wall.lightened(0.38), Vector2.ONE*rise)
		return
	low.face(a, 0, 0, b, 0.30, HALF, side, wall.darkened(0.16) if base == "barn" else post)
	low.face(a, 0.30, 0, b, 0.36, 0.125, side, trim)
	if base == "barn":
		# Two courses of staggered grey stone under the timber frame.
		for row in 2:
			var start := a - row * 0.22
			var y := 0.01 + row * 0.15
			for i in ceili((b-start)/0.44):
				var x := start + i * 0.44
				var ash := Color("#78707A").lightened(((i*7 + row*3)%5)*0.04)
				low.face(maxf(x, a), y, HALF, minf(x+0.424, b), y+0.14, 0.11, side, ash)
	else:
		high.face(a, 0.36, HALF, b, 0.64, 0.10, side, post)
		high.face(a, 0.64, HALF, b, 0.70, 0.125, side, trim)
	if b-a <= 0.48:
		return
	for x: float in [a+0.07, b-0.07]:
		high.face(x-0.07, 0.36, HALF, x+0.07, 2.48, 0.155, side, post)
		high.face(x-0.048, 0.36, 0.155, x-0.025, 2.48, 0.16, side, post.lightened(0.16))
		high.face(x-0.07, 0.36, 0.155, x+0.07, 0.49, 0.17, side, trim)
		if b-a > 1.7 and base == "barn":
			var rise := 0.46 if x < (a+b)*0.5 else -0.46
			var y := 1.92 if rise > 0 else 2.38
			var start := x if rise > 0 else x-0.54
			high.face(start, y, HALF, start+0.54, y+0.10, 0.15, side, post, Vector2.ONE*rise)
			high.face(x-0.04, 1.96, 0.16, x+0.04, 2.04, 0.18, side, trim)


func portal(low, high, x: float, side: int, destination: Color) -> void:
	for edge: float in [x-HALF, x+1.0]:
		low.face(edge, 0, 0, edge+HALF, 0.44, 0.14, side, post)
		low.face(edge, 0.44, 0, edge+HALF, 0.49, 0.14, side, GOLD)
		high.face(edge, 0.49, 0, edge+HALF, 2.27, 0.14, side, post)
	high.face(x-HALF, 2.27, 0, x+1+HALF, 2.39, 0.14, side, trim)
	high.face(x-HALF, 2.39, 0, x+1+HALF, 2.48, HALF, side, wall)
	_crown(high, x-HALF, x+1+HALF, side)
	if base == "alcove":
		_arch(high, x+0.5, 2.27, 0.55, 0.18, side, wall)
	elif base != "sea":
		high.face(x-0.12, 2.24, 0.14, x+1.12, 2.30, 0.20, side, post)
		high.face(x+0.40, 2.31, 0.14, x+0.60, 2.39, 0.16, side, GOLD)
	if original:
		_arch(high,x+.5,2.28,.55,.16,side,post)
		high.face(x-.09,2.24,.14,x+1.09,2.30,.166,side,post)
		low.face(x,.008,0,x+1,.026,.19,side,trim)
		low.face(x+.08,.026,.07,x+.92,.028,.09,side,GOLD)
		return
	# Keep the destination cue on each side of the original threshold.
	low.face(x, 0.01, 0, x+1, 0.024, 0.44, side, WHITE)
	low.face(x+0.06, 0.024, 0.015, x+0.94, 0.033, 0.39, side, destination)
	for i in range(-2, 3):
		var tip := 0.12 + absi(i)*0.055
		low.face(x+0.46+i*0.08, 0.033, tip, x+0.54+i*0.08, 0.037, tip+0.055, side, WHITE)


# The top and bottom right corners can rise independently. Joins of arch
# segments share endpoints so the moulding stays continuous at steep angles.
func _arch(v, x: float, y: float, rx: float, ry: float, side: int, color: Color) -> void:
	for i in 18:
		var a := PI*i/18
		var b := PI*(i+1)/18
		var h := y+ry*sin(a)
		var rise := ry*(sin(b)-sin(a))
		v.face(x-rx*cos(a), h, 0.14, x-rx*cos(b), h+0.09, 0.20, side, color, Vector2.ONE*rise)


func inset(v, x: float, side: int, frosted: bool, outside: bool) -> void:
	if base == "alcove":
		_niche(v, x, side, outside and not frosted)
		return
	v.face(x-0.86, 0.83, HALF, x+0.86, 2.30, 0.13, side, trim)
	v.face(x-0.80, 0.89, 0.13, x+0.80, 2.24, 0.15, side, post)
	if base == "lattice":
		# Fine double rails surround a warm paper panel, with stepped corners.
		v.face(x-0.76, 0.93, 0.15, x+0.76, 2.20, 0.16, side, Color("#FFF3CD"))
		for k in [-1, 0, 1]:
			var mid: float = x + k*0.50
			for s in [-1.0, 1.0]:
				var dx: float = mid + s*0.218
				v.face(dx-0.018, 0.93, 0.16, dx+0.018, 2.20, 0.19, side, trim)
				for y in [1.06, 2.07]:
					var pin: float = mid + s*0.112
					v.face(pin-0.018, y-0.13, 0.16, pin+0.018, y+0.13, 0.185, side, post)
					v.face(mid-0.20, y-0.016, 0.16, mid+0.20, y+0.016, 0.19, side, trim)
			for y in [1.18, 1.95]:
				v.face(mid-0.20, y-0.018, 0.16, mid+0.20, y+0.018, 0.19, side, trim)
			v.face(mid-0.017, 1.20, 0.16, mid+0.017, 1.93, 0.18, side, post)
	else:
		v.face(x-0.76, 0.93, 0.15, x+0.76, 2.20, 0.16, side, Color("#BEE6EB"))
		if not frosted:
			v.face(x-0.76, 0.93, 0.16, x+0.76, 1.35, 0.17, side, Color("#8ABAC1"))
			v.face(x+0.26, 1.79, 0.16, x+0.48, 2.01, 0.17, side, GOLD)
		for dx in [-0.39, 0, 0.39]:
			v.face(x+dx-0.024, 0.93, 0.16, x+dx+0.024, 2.20, 0.20, side, post)
		v.face(x-0.76, 1.52, 0.16, x+0.76, 1.57, 0.21, side, post)
	v.face(x-0.92, 0.78, 0.13, x+0.92, 0.87, 0.26, side, post)


func _niche(v, x: float, side: int, seaward: bool) -> void:
	var shade := Color("#A9D7E6") if seaward else trim.lerp(post, 0.5)
	v.face(x-0.78, 0.69, HALF, x+0.78, 1.67, 0.135, side, shade)
	for i in 18:
		var a := PI*i/18
		var b := PI*(i+1)/18
		v.face(x-0.78*cos(a), 1.65, HALF, x-0.78*cos(b), 1.67+0.50*sin(a), 0.135,
				side, shade, Vector2(0, 0.50*(sin(b)-sin(a))))
	_arch(v, x, 1.67, 0.78, 0.50, side, wall.lightened(0.36))
	for dx in [-0.78, 0.78]:
		v.face(x+dx-0.045, 0.69, HALF, x+dx+0.045, 1.71, 0.20, side, wall.lightened(0.36))
	v.face(x-0.88, 0.62, HALF, x+0.88, 0.72, 0.26, side, post)
	if seaward:
		# Arch towards the water on the outside, a lit recess on shared walls.
		v.face(x-0.74, 0.72, 0.135, x+0.74, 1.15, 0.14, side, Color("#72B8C8"))
		v.face(x-0.74, 1.15, 0.135, x+0.74, 1.24, 0.14, side, Color("#8CCFD6"))
		v.face(x+0.15, 1.49, 0.135, x+0.43, 1.77, 0.14, side, GOLD)
		v.face(x-0.53, 1.61, 0.135, x-0.05, 1.68, 0.14, side, WHITE)
		v.face(x-0.44, 1.68, 0.135, x-0.24, 1.74, 0.14, side, WHITE)
		v.face(x+0.06, 1.01, 0.14, x+0.38, 1.04, 0.15, side, WHITE)
		v.face(x+0.25, 0.92, 0.14, x+0.42, 0.95, 0.15, side, WHITE)
		return
	# Suspended frosted lantern and two miniature ceramic bottles.
	var brass := Color("#AB6238")
	v.face(x-0.018, 1.72, 0.14, x+0.018, 2.17, 0.17, side, brass)
	v.face(x-0.09, 1.76, 0.14, x+0.09, 1.81, 0.24, side, brass)
	v.face(x-0.14, 1.53, 0.14, x+0.14, 1.76, 0.24, side, Color("#FFF4AC"))
	v.face(x-0.10, 1.49, 0.14, x+0.10, 1.79, 0.25, side, WHITE)
	for i in 2:
		var mid := x + (-0.46 + 0.26*i) * (1 if x < 2.4 else -1)
		var y := 0.91 + 0.15*i
		var ink := Color("#497B89") if i else WHITE
		v.face(mid-0.10, 0.72, 0.14, mid+0.10, y, 0.23, side, ink)
		v.face(mid-0.055, y, 0.15, mid+0.055, y+0.10, 0.22, side, ink)


# A pair of little suspended color studies for long interior barn walls.
func swatches(v, x: float, side: int) -> void:
	for i in 2:
		var mid := x + 0.36*i
		var y := 1.64 + i*0.12
		var ink := Color("#539AB7") if i else Color("#D96849")
		v.face(mid-0.012, y+0.40, 0.15, mid+0.012, 2.50, 0.17, side, trim)
		v.face(mid-0.16, y, 0.14, mid+0.16, y+0.40, 0.18, side, WHITE)
		v.face(mid-0.12, y+0.06, 0.18, mid+0.12, y+0.30, 0.19, side, ink)
		v.face(mid-0.12, y+0.06, 0.19, mid+0.12, y+0.15, 0.20, side, GOLD, Vector2(0, 0.14))
		v.face(mid-0.035, y+0.35, 0.18, mid+0.035, y+0.45, 0.20, side, post)
