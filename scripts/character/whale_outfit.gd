extends RefCounted

## 13 mm voxels, +Z forward. Each part is built around its existing joint.

const INK := Color("#172342")
const NAVY := Color("#243660")
const FOLD := Color("#354F84")
const RIBBON := Color("#446CB3")
const OCEAN := Color("#346CBE")
const AQUA := Color("#5ACDF0")
const PEARL := Color("#FFF8F1")
const SILK := Color("#E8E9FA")
const SHADE := Color("#BDCBE7")
const GOLD := Color("#F6C872")
const SKIN := Color("#FFDDCD")

# Sewn into the apron. The flukes and spout have different silhouettes.
const WHALE := [
	"....c...c.......",
	".....ccc........",
	"......c.........",
	".............b.b",
	"...bbbbbb....bbb",
	".bbbbbbbbb....b.",
	"bbibbbbbbbb..bb.",
	"bbbbbbbbbbbbbb..",
	".ccccccccccb....",
	"...bbbbbb.......",
]
const THREAD := {"c": AQUA, "b": OCEAN, "i": INK}


# A bevel on the four vertical edges keeps the flat front and side panels.
static func _panel(vb: VoxelMeshBuilder, cx: int, half_width: int, y0: int, y1: int, z0: int, z1: int, bevel: int, color: Color) -> void:
	for x in range(-half_width, half_width):
		var inset := maxi(0, maxi(x, -x - 1) + 1 + bevel - half_width)
		vb.fill_box(cx + x, y0, z0 + inset, cx + x, y1, z1 - inset, color)


static func torso(vb: VoxelMeshBuilder) -> void:
	_skirt(vb)
	# Bodice, shoulder line and neck.
	_panel(vb, 0, 11, 13, 19, -7, 6, 2, NAVY)
	_panel(vb, 0, 12, 20, 24, -8, 7, 3, NAVY)
	_panel(vb, 0, 14, 25, 28, -8, 7, 4, NAVY)
	_panel(vb, 0, 13, 29, 29, -8, 7, 4, FOLD)
	_panel(vb, 0, 11, 30, 30, -7, 6, 3, FOLD)
	_panel(vb, 0, 8, 31, 31, -6, 5, 2, PEARL)
	_panel(vb, 0, 5, 32, 35, -5, 4, 1, SKIN)
	for y in range(16, 32):
		var z := 9 if y >= 20 else 8
		var w := 5 + floori((y - 16) / 3.0)
		vb.fill_box(-w, y, z - 2, w - 1, y, z - 1, SILK)
		for s in [-1, 1]:
			var edge: int = s * w
			vb.fill_box(edge - 1, y, z - 2, edge + 1, y, z, PEARL)
			if y % 4 < 2:
				vb.fill_box(edge - 1, y, z + 1, edge + 1, y, z + 1, SILK)
	for y in [17, 20]:
		vb.fill_box(-1, y, 8, 0, y, 9, GOLD)
	# The collar bow has folded tails underneath a gold-edged water jewel.
	for s in [-1, 1]:
		var x: int = 6 * s
		vb.fill_box(x - 2, 24, 10, x + 2, 29, 12, NAVY)
		vb.fill_box(x - 1, 23, 10, x + 1, 30, 11, FOLD)
		vb.fill_box(x - 1, 25, 13, x + 1, 28, 13, FOLD)
		vb.fill_box(2 * s, 25, 10, x, 28, 12, RIBBON)
		vb.fill_box(x, 28, 13, x + s, 29, 13, RIBBON)
		for j in 6:
			var dx: int = s * (2 + floori(j * 0.5))
			vb.fill_box(dx - 1, 25 - j, 9, dx + 1, 25 - j, 10, FOLD)
	vb.fill_box(-2, 25, 12, 1, 28, 13, GOLD)
	vb.fill_box(-1, 26, 14, 0, 27, 14, AQUA)
	vb.set_voxel(-1, 27, 14, PEARL)
	# Belt and rear sash, clear of the tail joint.
	_panel(vb, 0, 12, 13, 15, -9, 8, 3, NAVY)
	for x in range(-10,10):
		var y := 12 + absi(x) / 4
		vb.fill_box(x, y, 8, x, y + 2, 9, INK)
		vb.set_voxel(x, y + 2, 10, FOLD)
	vb.fill_box(-2, 12, 10, 1, 15, 10, GOLD)
	vb.fill_box(-1, 13, 11, 0, 14, 11, AQUA)
	vb.set_voxel(-1, 14, 11, PEARL)
	for s in [-1, 1]:
		vb.fill_box(2 * s, 12, -12, 9 * s, 17, -9, SILK)
		vb.fill_box(8 * s, 11, -13, 12 * s, 18, -10, PEARL)
		vb.fill_box(10 * s, 13, -14, 12 * s, 16, -14, SILK)
		vb.fill_box(4 * s, 14, -13, 7 * s, 15, -13, SHADE)
		for j in 11:
			var dx: int = s * (4 + floori(j * 0.6))
			var z := -12 - floori(j * 0.3)
			vb.fill_box(dx - 2, 12 - j, z, dx + 2, 12 - j, z + 3, PEARL if j < 9 else SILK)
	vb.fill_box(-3, 12, -14, 2, 17, -10, PEARL)


static func skirt_width(fall: int) -> int:
	return 12 + floori(0.27 * fall + 0.012 * fall * fall)


static func _skirt(vb: VoxelMeshBuilder) -> void:
	# Splay the pleats toward the hem. The apron follows the same stepped profile.
	for y in range(-8, 13):
		var fall := 12 - y
		var w := skirt_width(fall)
		var depth := 8 + floori(fall * 0.35)
		var apron := 8 + floori(fall * 0.25)
		for x in range(-w, w):
			var a := maxi(x, -1 - x)
			var pleat := floori(24.0 * a / w) % 6
			var corner := maxi(0, a - w + 10)
			var z := depth - roundi(corner * corner * 0.092)
			var cloth := NAVY
			if pleat < 2:
				z += 1
				cloth = FOLD
			elif pleat == 5:
				cloth = INK
			var hem := -8 + int(pleat in [0, 5]) + int(a >= w - 3)
			if y < hem:
				continue
			if y <= hem + 2:
				cloth = SILK if pleat == 5 else PEARL
			elif y == -4 + int(a >= w - 4):
				cloth = GOLD
			vb.fill_box(x, y, -z, x, y, z - 1, cloth)
			var scallop := -2 + int(a % 5 == 4) + maxi(0, a - 9)
			if y < scallop or a >= apron:
				continue
			# Raised piping on the apron edge and the whale embroidered in its centre.
			var front := depth + 2
			var fabric := PEARL
			if a == apron - 1:
				front += 1
				fabric = SILK if y % 3 == 0 else SHADE
			elif a == apron - 2 or y == scallop:
				fabric = SILK
			vb.fill_box(x, y, z, x, y, front, fabric)
			if y >= 0 and y < WHALE.size() and a < 8:
				var stitch: String = WHALE[WHALE.size() - 1 - y][x + 8]
				if stitch in THREAD:
					vb.set_voxel(x, y, front, THREAD[stitch])
	# A little tied sash at the hip, with two uneven ends on the pleats.
	for i in 11:
		var y := 12 - i
		var x := -10 - i / 3
		var z := 8 + i / 3
		vb.fill_box(x - 1, y, z - 3, x + 1, y, z, RIBBON if i < 9 else FOLD)
		if i < 8:
			vb.fill_box(x - 3, y, z - 4, x - 2, y, z - 1, FOLD)
	vb.fill_box(-14, 12, 4, -10, 15, 8, RIBBON)
	vb.fill_box(-12, 12, 8, -10, 14, 9, GOLD)
	vb.set_voxel(-12, 14, 10, PEARL)


static func arm(vb: VoxelMeshBuilder, side: int, cut := "apron") -> void:
	# The sleeve falls away from the neck, turning in at the elbow. The
	# cuff is always on the forearm, clear of the y = -10 fold.
	var cx := side * 2
	var seam := cx - 4 * side - (1 if side < 0 else 0)
	for y in range(-9, 3):
		var drop := 2 - y
		var center := mini(2, drop / 2) * side
		var width := mini(6, 3 + drop)
		if cut == "cape":
			width += maxi(0, drop - 4) / 3
		else:
			width -= maxi(0, drop - 5) / 3
		var depth := mini(6, 3 + drop)
		if cut == "cape":
			depth = width
		elif y < -5:
			depth = 5
		var fabric := FOLD if drop < 2 else NAVY
		if cut == "cape" and y <= -7:
			fabric = GOLD if y == -7 else PEARL
		elif cut == "apron" and y < -6:
			fabric = GOLD if y == -9 else INK
		_panel(vb, center, width, y, y, -depth, depth - 1, 2, fabric)
		if drop > 1 and drop < 8:
			var pleat := center + side * (1 - drop / 3)
			vb.fill_box(pleat - 1, y, depth - 1, pleat, y, depth, FOLD)
		if cut == "apron" and drop < 5:
			vb.fill_box(seam, y, depth - 2, seam + side, y, depth, PEARL)
	# Tapered wrist and turned cuff.
	_panel(vb, cx, 4, -15, -10, -4, 3, 2, NAVY if cut == "toggle" else SILK)
	if cut == "toggle":
		_panel(vb, cx, 5, -13, -10, -5, 4, 2, FOLD)
		_panel(vb, cx, 5, -14, -13, -5, 4, 2, NAVY)
		vb.fill_box(cx - 2, -13, 5, cx + 1, -13, 5, GOLD)
	else:
		_panel(vb, cx, 5, -15, -14, -5, 4, 2, PEARL)
	vb.fill_box(cx - 1, -12, 4, cx, -11, 4, GOLD)
	# The handle passes through the palm; the thumb is on the inward side.
	_panel(vb, cx, 4, -19, -16, -4, 3, 2, SKIN)
	_panel(vb, cx, 3, -20, -20, -3, 2, 1, SKIN)
	vb.fill_box(seam, -18, 1, seam + side, -16, 3, SKIN)


static func leg(vb: VoxelMeshBuilder, side: int) -> void:
	# A knitted knee and tapered calf, with a bevelled toe and a short
	# heel. The contact length remains 32 voxels at both sole and heel.
	_panel(vb, 0, 4, -13, -1, -4, 3, 2, SILK)
	_panel(vb, 0, 4, -20, -14, -5, 3, 2, SILK)
	_panel(vb, 0, 3, -26, -21, -4, 2, 1, SILK)
	vb.fill_box(-2, -20, 3, 0, -12, 3, PEARL)
	_panel(vb, 0, 4, -24, -22, -5, 3, 2, PEARL)
	_panel(vb, 0, 4, -32, -32, -5, -2, 1, INK)
	_panel(vb, 0, 5, -32, -32, 1, 8, 2, INK)
	_panel(vb, 0, 5, -31, -31, -5, 8, 2, NAVY)
	_panel(vb, 0, 5, -30, -29, -5, 8, 3, NAVY)
	_panel(vb, 0, 4, -28, -28, -5, 7, 2, FOLD)
	_panel(vb, 0, 4, -27, -26, -5, 5, 2, NAVY)
	_panel(vb, 0, 4, -25, -25, -5, 3, 2, FOLD)
	vb.fill_box(-2, -28, 4, 1, -27, 6, PEARL)
	vb.fill_box(-2, -29, 8, 1, -29, 8, FOLD)
	for x in range(-4, 4):
		var y := -27 + (x * side + 4) / 3
		vb.fill_box(x, y, 3, x, y, 6 - int(absi(x) >= 3), FOLD)
	var buckle := 2 if side > 0 else -4
	vb.fill_box(buckle, -26, 3, buckle + 1, -25, 5, GOLD)


static func brush(vb: VoxelMeshBuilder) -> void:
	vb.fill_box(-1, -14, -1, 0, 1, 0, Color("#9C582F"))
	vb.fill_box(-1, -13, 0, -1, 0, 0, Color("#DC9967"))
	vb.fill_box(-1, -14, -1, 0, -14, 0, GOLD)
	vb.fill_box(-2, -18, -2, 1, -15, 1, SHADE)
	vb.fill_box(-2, -16, 1, 1, -16, 1, PEARL)


static func book(vb: VoxelMeshBuilder) -> void:
	# A raised spine, two page blocks, gold corner caps and a ribbon marker.
	vb.fill_box(-1, -1, -5, 0, 1, 6, NAVY)
	for s in [-1, 1]:
		vb.fill_box(s, 0, -5, 8 * s, 0, 6, OCEAN)
		vb.fill_box(s, 1, -4, 7 * s, 2, 5, PEARL)
		vb.fill_box(2 * s, 3, -4, 5 * s, 3, 5, SILK)
		for z in [-5, 6]:
			vb.fill_box(7 * s, 0, z, 8 * s, 0, z, GOLD)
		for line in [-2, 0, 2]:
			vb.fill_box(2 * s, 3, line, 5 * s, 3, line, SHADE)
	vb.fill_box(1, 2, -3, 1, 2, 7, AQUA)
	vb.set_voxel(1, 2, 8, GOLD)


static func pen(vb: VoxelMeshBuilder) -> void:
	vb.fill_box(-1, -1, -2, 0, 0, 9, NAVY)
	vb.fill_box(-1, 0, -1, 0, 0, 3, AQUA)
	vb.fill_box(-1, -1, 8, 0, 0, 8, GOLD)
	vb.fill_box(0, -1, 10, 0, -1, 11, GOLD)
