extends RefCounted

## One generator per changed layer. Geometry uses the animated joints' grid
## (+Z forward), even for the smoothly sculpted head and tail.
const Head := preload("res://scripts/character/whale_head.gd")
const Tail := preload("res://scripts/character/whale_tail.gd")
const Dress := preload("res://scripts/character/whale_outfit.gd")
const Clay := preload("res://scripts/character/whale_clay.gd")
const PIXEL_FACE := "res://shaders/kawaii_anime_face.gdshader"
const CLAY_FACE := "res://shaders/whale_clay_face.gdshader"
const PALETTES := {
	"sea": [Head.BLUE, Head.POOL, Head.GOLD],
	"pixel": [Color("#3762a4"), Color("#55cbd7"), Color("#ffa176")],
	"clay": [Color("#315399"), Color("#57b8d6"), Color("#ef9d54")],
	"apron": [Dress.NAVY, Dress.PEARL, Dress.GOLD],
	"toggle": [Color("#233556"), Color("#fff1dc"), Color("#e4a75a")],
	"cape": [Color("#42687c"), Color("#ffe6c7"), Color("#ffcb73")],
}
var _cell: float
var _style: String
var _pattern: String
var _main: Color
var _second: Color
var _trim: Color
var _custom := false
var _clay: Clay


func _init(cell: float, style: String, design: Dictionary) -> void:
	_cell = cell
	_style = style
	_pattern = design.get("pattern", "plain")
	var colors: Array = PALETTES[style]
	var custom = design.get("colors", [])
	if custom is Array and custom.size() == 3:
		_custom = true
		var dyed := []
		for i in 3:
			dyed.append(Color.from_string(str(custom[i]), colors[i]))
		colors = dyed
	_main = colors[0]
	_second = colors[1]
	_trim = colors[2]
	if _style == "clay":
		_clay = Clay.new(_cell, _main, _second, _trim, _pattern)


# Reuse the original shapes, replacing cloth or hair pigments at brush time.
# This keeps the skin, white frill, eyes, handheld props and lip sync intact.
class Dye extends VoxelMeshBuilder:
	var inks := {}

	func _ink(color: Color) -> Color:
		if color in inks:
			return inks[color]
		if Head.BLUE in inks and color.b > color.r and color != Head.LACE:
			# Interpolated tips and shaded edges painted between the base inks.
			var base: Color = inks[Head.BLUE]
			var mix := inverse_lerp(Head.BLUE.g, Head.POOL.g, color.g)
			if mix < 0.0:
				return base.darkened(clampf(-mix * 0.65, 0.0, 0.58))
			return base.lerp(inks[Head.POOL], minf(1.0, mix)).lightened(maxf(0.0, mix - 1.0))
		return color

	func fill_box(x0: int, y0: int, z0: int, x1: int, y1: int, z1: int, color: Color, emissive := false) -> void:
		super.fill_box(x0, y0, z0, x1, y1, z1, _ink(color), emissive)

	func set_voxel(x: int, y: int, z: int, color: Color, emissive := false) -> void:
		super.set_voxel(x, y, z, _ink(color), emissive)


func _hair_builder() -> VoxelMeshBuilder:
	if not _custom or _style != "sea":
		return VoxelMeshBuilder.new(_cell)
	var vb := Dye.new(_cell)
	vb.inks = {
		Head.BLUE: _main, Head.DEEP: _main.darkened(0.18), Head.INK: _main.darkened(0.35),
		Head.NIGHT: _main.darkened(0.56), Head.SKY: _main.lightened(0.24),
		Head.POOL: _second, Head.FOAM: _second.lightened(0.55), Head.GOLD: _trim,
		Color("#79b9ed"): _second.lightened(0.3),
	}
	# The original hair contains interpolated highlights and gradients.
	for shade: Color in [Head.BLUE, Head.DEEP, Head.INK]:
		vb.inks[shade.lightened(0.1)] = vb.inks[shade].lightened(0.1)
	return vb


func fit_face(mesh: MeshInstance3D, mat: ShaderMaterial) -> void:
	var shader := CLAY_FACE if _clay else PIXEL_FACE
	mesh.visible = ResourceLoader.exists(shader)
	if not mesh.visible:
		return
	mat.shader = load(shader)
	if _clay:
		mesh.mesh = _clay.face()
		mesh.position = Vector3.ZERO
		return
	var quad := QuadMesh.new()
	quad.size = Vector2(28, 24) * _cell
	mesh.mesh = quad
	mesh.position = Vector3(0, 12, 16.2) * _cell


func head() -> Node3D:
	if _clay:
		return _clay.head()
	var vb := _hair_builder()
	if _style == "pixel":
		_pixel_bob(vb)
	else:
		Head.head(vb)
	if _custom or _pattern != "plain":
		# Folded satin bow on the upper temple, clear of the expression plane.
		for s in [-1, 1]:
			for i in 6:
				var x: int = 15 + s * i
				var w := 1 + i / 2
				vb.fill_box(x, 25 - w, 15, x, 25 + w, 20, _trim)
				vb.set_voxel(x, 25, 20, _trim.darkened(0.26))
		vb.fill_box(14, 24, 20, 16, 26, 21, Head.LINEN)
		if _pattern == "stripe":
			vb.fill_box(10, 25, 21, 20, 25, 21, _second)
		elif _pattern == "star":
			vb.fill_box(12, 25, 22, 18, 25, 22, Head.LINEN)
			vb.fill_box(15, 22, 22, 15, 28, 22, Head.LINEN)
		elif _pattern == "wave":
			for x in range(10, 21):
				var y := 25 + roundi(sin(x))
				vb.set_voxel(x, y, 21, _second)
	return vb.build_mesh_node()


func _pixel_bob(vb: VoxelMeshBuilder) -> void:
	Head.cheeks(vb)
	var ink := _main.darkened(0.54)
	var shade := _main.darkened(0.25)
	var sheen := _main.lightened(0.34)
	for row in [[20, 26, 20, 16], [27, 29, 19, 15], [30, 32, 17, 14],
			[33, 35, 14, 12], [36, 37, 10, 10]]:
		Dress._panel(vb, 0, row[2], row[0], row[1], -row[3], row[3], 4, _main)
	for s: int in [-1, 1]:
		# Turn the last two courses inward toward the nape. Offset adjacent
		# tufts so the blue tips travel around the ear in a shallow wave.
		for i in 7:
			var z := -14 + 4*i
			var w := 20 - absi(i-3)/3 - i%2
			var end := 1 + (i%3) - absi(i-3)
			var dye := shade if i%2 else _main
			Head._pair_box(vb, s, 12, end+6, z, w, 25, z+3, dye)
			Head._pair_box(vb, s, 12, end+4, z, w-1, end+5, z+3, dye)
			Head._pair_box(vb, s, 13, end+2, z, w-2, end+3, z+3, _second)
			Head._pair_box(vb, s, 13, end, z, w-3, end+1, z+3, ink)
		Head._pair_box(vb, s, 14, 6, 11, 18, 25, 17, shade)
		Head._pair_box(vb, s, 14, 6, 17, 17, 22, 18, _main)
		Head._pair_box(vb, s, 13, 8, 18, 14, 19, 18, shade)
		Head._pair_box(vb, s, 12, 4, 11, 17, 7, 17, _main)
		Head._pair_box(vb, s, 11, 2, 11, 16, 3, 16, _second)
		Head._pair_box(vb, s, 11, 0, 10, 15, 1, 15, shade)
		Head._pair_box(vb, s, 12, -1, 10, 14, -1, 14, ink)
		Head._pair_box(vb, s, 16, 7, 18, 17, 9, 18, sheen)
		# Oversized white scallops edged with ink.
		for band in 5:
			var x := band * 4
			var y := 35 - (band * band * 2) / 3
			Head._pair_box(vb, s, x, y - 4, 5, x + 3, y + 5, 12, ink)
			Head._pair_box(vb, s, x, y + 1, 6, x + 3, y + 4, 13, Head.LACE)
			Head._pair_box(vb, s, x, y, 13, x + 2, y + 4, 14, Head.LINEN)
			Head._pair_box(vb, s, x, y - 1, 13, x + 2, y - 1, 14, _second)
	# Short, side-parted bangs keep their two-cell rhythm at the hairline.
	var fringe := [16, 18, 20, 21, 22, 23, 22, 21, 19, 18, 19, 20, 21, 19, 18, 16]
	for i in fringe.size():
		var x := 2*i - 16
		var y: int = fringe[i]
		var top := 31 - absi(x)/4
		var z := 20 - absi(x)/7
		vb.fill_box(x, y, 14, x+1, top, z-1, shade)
		vb.fill_box(x, y+2, z-1, x+1, top-1, z, _main)
		vb.fill_box(x, top, 12, x+1, top+2, z-3, _main)
		if i in [1, 3, 4, 7, 8, 9, 12, 14]:
			vb.fill_box(x, top-5, z, x+1, top-4, z, sheen)


func ear(side: int) -> Node3D:
	if _clay:
		return _clay.ear(side)
	var vb := _hair_builder()
	if _style == "pixel":
		for i in 6:
			var y := -i
			var w := mini(4, 6 - i)
			var x := i * 2
			Head._pair_box(vb, side, x, y - w, 2, x + 1, y + w, 5, _main.darkened(0.54))
			Head._pair_box(vb, side, x, y - w + 1, 5, x + 1, y + w - 1, 6, _trim)
			Head._pair_box(vb, side, x, y - w + 1, 6, x + 1, y, 6, _trim.lightened(0.55))
		Head._pair_box(vb, side, 1, -4, 6, 3, 4, 9, _main)
		Head._pair_box(vb, side, 1, -2, 9, 3, 1, 10, _second)
	else:
		Head.fin(vb, side)
	return vb.build_mesh_node()


func hair() -> Node3D:
	if _clay:
		return _clay.braid()
	var vb := _hair_builder()
	if _style == "sea":
		Head.back_hair(vb)
	else:
		vb.fill_box(-15, -9, 0, 14, 13, 7, _main.darkened(0.38))
		for i in range(-4, 4):
			var y := -8 - absi(i % 3) * 2
			var z := -4 + absi(i) / 2
			var x := i * 4
			vb.fill_box(x, y, z, x + 3, 9, 3, _main.darkened(0.28))
			vb.fill_box(x, y + 3, z - 1, x + 2, 13, z, _main)
			vb.fill_box(x, y + 2, z - 1, x + 2, y + 3, z, _second)
			vb.fill_box(x, 12, z + 1, x + 3, 17, 4, _main)
	return vb.build_mesh_node()


func spout() -> Node3D:
	if _clay:
		return _clay.spout()
	var vb := _hair_builder()
	if _style == "sea":
		Head.spout(vb)
	else:
		vb.fill_box(-1, -2, -1, 1, 5, 1, _main)
		vb.fill_box(-5, 4, -1, 1, 6, 1, _main)
		vb.fill_box(-6, 2, -1, -4, 5, 1, _second)
	return vb.build_mesh_node()


func tail(fluke: bool) -> Node3D:
	if _clay:
		return _clay.tail(fluke)
	var vb := Dye.new(_cell)
	if _custom or _style == "pixel":
		vb.inks = {
			Tail.BLUE: _main, Tail.SURF: _main.lerp(_second, 0.55), Tail.AQUA: _second,
			Tail.COBALT: _main.darkened(0.18), Tail.INDIGO: _main.darkened(0.46),
		}
	if fluke:
		Tail.flukes(vb)
	else:
		Tail.stock(vb)
	return vb.build_mesh_node()


func _cloth_builder() -> VoxelMeshBuilder:
	if _style == "apron" and not _custom:
		return VoxelMeshBuilder.new(_cell)
	var vb := Dye.new(_cell)
	vb.inks = {
		Dress.NAVY: _main, Dress.INK: _main.darkened(0.34),
		Dress.FOLD: _main.lightened(0.12), Dress.RIBBON: _main.lightened(0.21),
		Dress.PEARL: _second, Dress.SILK: _second.darkened(0.06),
		Dress.SHADE: _second.darkened(0.18), Dress.GOLD: _trim,
	}
	return vb


func torso() -> Node3D:
	var vb := _cloth_builder()
	if _style == "apron":
		Dress.torso(vb)
	else:
		_skirt(vb)
		Dress._panel(vb, 0, 5, 30, 35, -5, 4, 1, Dress.SKIN)
		if _style == "toggle":
			_jacket(vb)
		else:
			_mantle(vb)
	if _style == "apron" and _pattern != "plain":
		# Sew on the front hem beneath the whale rather than covering it.
		for x in range(-12, 12):
			var row := -4
			if _pattern == "wave":
				row += 1 if posmod(x, 6) < 3 else -1
			var a := maxi(x, -1-x)
			var z := 8 + floori((12 - row) * 0.35)
			var drop := 12 - row
			var w := Dress.skirt_width(drop)
			var pleat := floori(24.0 * a / w) % 6
			z += int(pleat < 2)
			var bright := _pattern != "star" or posmod(x, 6) in [0, 1]
			vb.fill_box(x, row, z - 2, x, row, z, _trim if bright else _main)
			if _pattern == "star" and bright:
				vb.fill_box(x, row - 1, z, x, row + 1, z, _trim)
	return vb.build_mesh_node()


func _skirt(vb: VoxelMeshBuilder) -> void:
	# The coat continues below its pockets. The starlit overskirt flares
	# farther, with a pale double scallop reflected on its reverse.
	var coat := _style == "toggle"
	for y in range(-8, 14):
		var fall := 13 - y
		var w := 13 + floori(fall * (0.16 if coat else 0.22) + fall * fall * 0.012)
		var d := 9 + floori(fall * (0.22 if coat else 0.30))
		for x in range(-w, w):
			var a := maxi(x, -x - 1)
			var corner := maxi(0, a - w + 8)
			var fold := floori(float(a) * 18.0 / w) % 6
			var z := d - roundi(corner * corner * 0.11)
			var hem := -8 + int(fold == 0) + maxi(0, a - w + 3)
			if y < hem:
				continue
			var cloth := Dress.NAVY
			if coat:
				var split := maxi(2, 5 - y / 2)
				if a < split:
					z -= 2
					cloth = Dress.SILK if (a / 3) % 2 == 0 else Dress.PEARL
				elif a == split or a == split + 1:
					cloth = Dress.FOLD if a == split + 1 else Dress.INK
				elif a == 15 or y == -5:
					cloth = Dress.INK
				if y < hem + 3:
					cloth = Dress.PEARL if fold > 1 else Dress.SILK
					z -= 1
			else:
				if fold == 0 and a > 6:
					z -= 1
					cloth = Dress.INK
				elif fold == 2 and a > 6:
					cloth = Dress.FOLD
				if y < hem + 3 or (y == hem + 3 and a % 5 < 3):
					cloth = Dress.PEARL if y > hem + 1 else Dress.SILK
			var seam := (-3 if coat else -2) + maxi(0, a - w + 3)
			if _pattern == "wave" or (_pattern == "plain" and not coat):
				seam += roundi(sin(0.5 * a))
			if y == seam and (not coat or a >= 7):
				cloth = Dress.GOLD if _pattern != "star" or a % 5 < 2 else Dress.FOLD
			if _pattern == "stripe" and y == seam + 2 and (not coat or a >= 7):
				cloth = Dress.PEARL
			if _pattern == "wave" and y == seam - 1 and (not coat or a >= 7):
				cloth = Dress.FOLD
			if _pattern == "star" and a % 5 == 1 and absi(y - seam) == 1 and (not coat or a >= 7):
				cloth = Dress.GOLD
			vb.fill_box(x, y, -z, x, y, z, cloth)
			if coat:
				# Two inset pockets with angled flaps and small brass rivets.
				if a >= 6 and a <= 13 and y >= 1 and y <= 8 - (a - 6) / 3:
					var flap := y >= 7 - (a - 6) / 3
					vb.fill_box(x, y, z, x, y, z + 1, Dress.FOLD if flap else Dress.INK)
					if a in [9, 10] and y == 6:
						vb.set_voxel(x, y, z + 2, Dress.GOLD)
			else:
				# One large moon and groups of embroidered four-point stars.
				var u := x + 1
				var v := y - 6
				var moon := u*u + v*v <= 30 and (u-2)*(u-2) + (v-1)*(v-1) >= 22
				var stars := _star(x - 6, y - 8, 2) or _star(x - 11, y - 3, 2)
				stars = stars or _star(x + 10, y - 5, 2) or _star(x + 15, y - 1, 1)
				if moon or stars:
					vb.set_voxel(x, y, z + 1, Dress.GOLD if moon else Dress.PEARL)
				if _star(a - 4, y - 7, 3) or _star(a - 11, y - 3, 2):
					vb.set_voxel(x, y, -z - 1, Dress.GOLD)


func _star(x: int, y: int, reach: int) -> bool:
	return (x == 0 and absi(y) <= reach) or (y == 0 and absi(x) < reach)


func _jacket(vb: VoxelMeshBuilder) -> void:
	# Slightly flared hem with split vents and two inset side pockets.
	for y in range(9, 32):
		var w := 12 + maxi(0, 18 - y) / 4 + maxi(0, y - 20) / 3 - maxi(0, y - 27) * 2
		var z := 9 + maxi(0, 16 - y) / 3
		Dress._panel(vb, 0, w, y, y, -z, z - 1, 4, Dress.INK if y == 9 else Dress.NAVY)
		var opening := maxi(1, maxi(13 - y, y - 23))
		vb.fill_box(-opening, y, z - 2, opening - 1, y, z, Dress.SILK if y >= 24 else Dress.INK)
		for s: int in [-1, 1]:
			Head._pair_box(vb, s, opening, y, z - 1, opening + 1, y, z, Dress.FOLD)
			if y >= 24:
				Head._pair_box(vb, s, opening + 1, y, z, opening + 3, y, z + 1, Dress.PEARL)
			if y >= 12 and y <= 15:
				Head._pair_box(vb, s, y - 5, y, z - 1, y - 3, y, z, Dress.FOLD)
	# An overlapping knit collar, turned over the left lapel.
	for x in range(-11, 11):
		var y := 25 + absi(x + 2) / 3
		var z := 13 - maxi(0, absi(x) - 6)
		vb.fill_box(x, y, z - 5, x, y + 3, z, Dress.SILK)
		vb.fill_box(x, y + 1, z, x, y + 2, z + 1, Dress.PEARL)
	for i in 9:
		var x := -7 - i / 3
		vb.fill_box(x - 1, 27 - i, 7, x + 1, 27 - i, 11, Dress.SILK)
		vb.fill_box(x, 27 - i, 12, x + 1, 27 - i, 12, Dress.GOLD if i == 7 else Dress.PEARL)
	for y in [14, 19, 24]:
		var z := 10
		vb.fill_box(-6, y - 1, z - 2, 5, y, z, Dress.INK)
		for s: int in [-1, 1]:
			Head._pair_box(vb, s, 4, y, z, 5, y, z + 1, Dress.GOLD)
			Head._pair_box(vb, s, 6, y - 1, z, 6, y + 1, z, Dress.GOLD)
		vb.fill_box(-4, y - 1, z, 3, y, z + 1, _trim.darkened(0.3))
		vb.fill_box(-3, y, z + 1, 2, y, z + 2, Dress.GOLD)
		vb.set_voxel(-3, y, z + 2, _trim.lightened(0.6))


func _mantle(vb: VoxelMeshBuilder) -> void:
	# The yoke and two front panels are attached at the shoulders. Separate
	# sleeve caps ride on the arms so utensils remain unobstructed when lifted.
	Dress._panel(vb, 0, 11, 13, 30, -8, 8, 2, Dress.SILK)
	for y in range(11, 32):
		var fall := 31 - y
		var w := 9 + mini(7, fall) + fall / 10
		var depth := 9 + fall / 5
		var gap := 1 + (fall * fall) / 55
		for x in range(w):
			var hem := 12 + maxi(0, 13 - x) / 2 + maxi(0, x - 13)
			var z := depth - maxi(0, x - w + 6)
			for s: int in [-1, 1]:
				var edge := 11 + x / 5
				var lining := Dress.PEARL if y <= edge else (Dress.GOLD if y == edge + 1 else Dress.NAVY)
				Head._pair_box(vb, s, x, y, -z, x, y, -z + 4, lining)
				if y < hem or x < gap:
					continue
				var tone := Dress.NAVY
				if x <= gap + 1 or y <= hem + 1:
					tone = Dress.PEARL
				elif x == gap + 2 or y == hem + 2:
					tone = Dress.GOLD
				elif x >= w - 4:
					tone = Dress.FOLD
				Head._pair_box(vb, s, x, y, -z + 3, x, y, z, tone)
	for s: int in [-1, 1]:
		for v in range(-4, 5):
			for u in range(-4, 5):
				# Gold crescents opening towards the centre seam.
				if u*u + v*v > 16 or (u+2)*(u+2) + (v-1)*(v-1) < 12:
					continue
				var y := 21 + v
				var z := 9 + (31 - y) / 5
				Head._pair_box(vb, s, 8 + u, y, z - 3, 8 + u, y, z + 1, Dress.GOLD)
		Head._pair_box(vb, s, 4, 28, 9, 10, 31, 11, Dress.FOLD)
	# Diamond brooch and a short strand of linked stars.
	for k in range(-3, 4):
		var span := 3 - absi(k)
		vb.fill_box(-span, 27 + k, 8, span, 27 + k, 12, Dress.GOLD)
	vb.fill_box(-1, 26, 13, 1, 28, 13, Dress.PEARL)
	vb.set_voxel(0, 27, 14, Dress.FOLD)
	for k in 6:
		vb.fill_box(0, 19 + k, 8, 0, 19 + k, 10, Dress.GOLD if k % 2 == 0 else Dress.SHADE)
	vb.fill_box(-1, 19, 11, 1, 19, 11, Dress.GOLD)


func arm(side: int) -> Node3D:
	var vb := _cloth_builder()
	Dress.arm(vb, side, _style)
	var cx := side * 2
	if _pattern != "plain":
		for x in range(-3, 3):
			var height := 1 if _pattern == "wave" and x >= 0 else 0
			var z := 5 if _style == "toggle" else 4
			if _pattern == "star" and x in [-1, 0]:
				vb.fill_box(cx + x, -13, z - 2, cx + x, -10, z, _trim)
			else:
				vb.fill_box(cx + x, -12 + height, z - 2, cx + x, -12 + height, z, _trim)
	return vb.build_mesh_node()


func leg(side: int) -> Node3D:
	var vb := _cloth_builder()
	Dress.leg(vb, side)
	if _style == "toggle":
		Dress._panel(vb, 0, 4, -26, -19, -5, 4, 2, Dress.NAVY)
		Dress._panel(vb, 0, 5, -21, -19, -5, 4, 2, Dress.FOLD)
		for x in range(-4, 4):
			var y := -22 + (x * side + 4) / 3
			vb.fill_box(x, y, 3, x, y, 5, Dress.GOLD)
		vb.fill_box(3 * side, -22, 4, 3 * side, -20, 5, Dress.PEARL)
	return vb.build_mesh_node()
