extends RefCounted

## The head faces +Z and its cheek plane ends at Z = 16. Each movable
## part has its own grid origin at the joint in VoxelCharacter.
const SKIN := Color("#FFDFD0")
const SHADE := Color("#F3C5B8")
const NIGHT := Color("#192B57")
const INK := Color("#263E77")
const DEEP := Color("#305196")
const BLUE := Color("#3E68B8")
const SKY := Color("#588BDD")
const POOL := Color("#51BFE6")
const FOAM := Color("#ACF0FA")
const LINEN := Color("#FFFAF3")
const LACE := Color("#C9D5F0")
const GOLD := Color("#F6C872")


# Leave the plane behind the lashes and lip sync at z=16. Below the mouth
# the jaw narrows toward the chin and recedes in profile toward the neck.
static func cheeks(vb: VoxelMeshBuilder) -> void:
	vb.fill_box(-14, 9, -11, 13, 23, 15, SKIN)
	var width := [6, 8, 10, 11, 12, 13, 13, 14, 14]
	for y in width.size():
		var w: int = width[y]
		var front := 15 - maxi(0, 2-y)
		var tone := SHADE if y == 0 else SKIN
		vb.fill_box(-w, y, -5-mini(y, 6), w-1, y, front-2, tone)
		var span := w - 1 - int(y < 4)
		vb.fill_box(-span, y, front-1, span-1, y, front, tone)


static func head(vb: VoxelMeshBuilder) -> void:
	cheeks(vb)
	# Crown. Each course has square facets and stepped bevels at the corners.
	for band in [[21, 27, 18, 17], [28, 32, 17, 16], [33, 35, 15, 14],
			[36, 37, 12, 11], [38, 38, 8, 8]]:
		var w: int = band[2]
		var d: int = band[3]
		var c := BLUE if band[0] >= 33 else DEEP
		vb.fill_box(-w, band[0], -d + 4, w - 1, band[1], d - 5, c)
		vb.fill_box(-w + 2, band[0], -d + 2, w - 3, band[1], d - 3, c)
		vb.fill_box(-w + 4, band[0], -d, w - 5, band[1], d - 1, c)
	vb.fill_box(-15, 2, -16, 14, 21, -10, INK)
	for s in [-1, 1]:
		_pair_box(vb, s, 13, 2, -13, 17, 24, 11, INK)
		_pair_box(vb, s, 14, 8, 10, 16, 23, 15, DEEP)
		_pair_box(vb, s, 14, 2, -14, 15, 23, -10, DEEP)
		_pair_box(vb, s, 11, 1, -11, 15, 5, 10, INK)
		_pair_box(vb, s, 13, -1, -9, 16, 4, 9, DEEP)
		_side_hair(vb, s)
	_fringe(vb)
	_headband(vb)


# x columns are counted out from the centre seam, so both sides have the
# same width even when a part touches its mirror image.
static func _pair_box(vb: VoxelMeshBuilder, s: int, x: int, y: int, z: int,
		x1: int, y1: int, z1: int, color: Color) -> void:
	var offset := -1 if s < 0 else 0
	vb.fill_box(s * x + offset, y, z, s * x1 + offset, y1, z1, color)


# Each knot specifies centre x, height, forward surface z and half-width.
# A shaded edge and interrupted ribbon of light follow the lock as it curves.
static func _lock(vb: VoxelMeshBuilder, knots: Array, base: Color, edge: Color,
		highlight: Color, back := false, tip := false) -> void:
	var outward := -1 if back else 1
	for i in range(1, knots.size()):
		var a: Vector4 = knots[i - 1]
		var b: Vector4 = knots[i]
		for y in range(int(a.y), int(b.y) - 1, -1):
			var p := a.lerp(b, inverse_lerp(a.y, b.y, y))
			var x := roundi(p.x)
			var z := roundi(p.z)
			var r := roundi(p.w)
			var depth := mini(4, r + 2)
			var fade := smoothstep(0.58, 1.0, inverse_lerp(knots[0].y, knots[-1].y, y)) if tip else 0.0
			var main := base.lerp(POOL, fade)
			var border := edge.lerp(BLUE, fade)
			vb.fill_box(x - r, y, z - depth * outward, x + r, y, z - outward, border)
			vb.fill_box(x - r, y, z, x + r, y, z, main)
			if r >= 2:
				vb.set_voxel(x + r, y, z, border)
				vb.set_voxel(x - r + 1, y, z, main.lerp(highlight, 0.32))
			var sheen := 11 - absi(x) / 4 if back else 27 - absi(x) / 6
			if r >= 1 and (y == sheen or y == sheen - 1):
				vb.fill_box(x - 1, y, z, x + int(r >= 4), y, z, highlight)
			if tip and fade > 0.84:
				vb.set_voxel(x, y, z, main.lerp(FOAM, 0.65))


static func _fringe(vb: VoxelMeshBuilder) -> void:
	# Keep the eyes free below y=16, including the outermost eyelash.
	_lock(vb, [Vector4(-3, 36, 10, 3), Vector4(-8, 31, 16, 4),
			Vector4(-11, 24, 18, 4), Vector4(-14, 18, 18, 1)], DEEP, INK, SKY)
	_lock(vb, [Vector4(2, 36, 10, 2), Vector4(8, 31, 16, 4),
			Vector4(11, 25, 18, 4), Vector4(14, 17, 18, 1)], DEEP, INK, SKY)
	_lock(vb, [Vector4(-2, 35, 13, 2), Vector4(-5, 30, 18, 4),
			Vector4(-8, 24, 20, 4), Vector4(-11, 20, 20, 2),
			Vector4(-13, 18, 19, 0)], BLUE, DEEP, SKY)
	_lock(vb, [Vector4(1, 35, 13, 2), Vector4(5, 29, 18, 4),
			Vector4(7, 24, 20, 4), Vector4(11, 21, 20, 2),
			Vector4(13, 18, 19, 0)], BLUE, DEEP, SKY)
	_lock(vb, [Vector4(-3, 36, 12, 2), Vector4(-1, 31, 18, 4),
			Vector4(2, 26, 21, 4), Vector4(2, 22, 21, 3),
			Vector4(0, 19, 20, 2), Vector4(-2, 17, 19, 0)], DEEP, INK, SKY)
	vb.fill_box(-2, 27, 21, -1, 28, 21, Color("#79B9ED"))
	vb.set_voxel(2, 25, 21, SKY)
	# A small enamel star and two pearls pin the longer fringe on one side.
	vb.fill_box(12, 21, 18, 16, 21, 19, GOLD)
	vb.fill_box(14, 19, 18, 14, 23, 19, GOLD)
	vb.fill_box(13, 20, 18, 15, 22, 19, GOLD)
	vb.set_voxel(14, 21, 20, LINEN)
	vb.fill_box(16, 23, 17, 16, 23, 19, FOAM)
	vb.fill_box(15, 18, 17, 15, 18, 19, FOAM)


static func _side_hair(vb: VoxelMeshBuilder, s: int) -> void:
	var u := -1 if s < 0 else 0
	# Fans of locks wrap around the sides and underneath the fin clips.
	for d in range(-11, 12):
		var panel := (d + 11) % 7
		var reach := 18 if panel < 2 else 19
		var c := INK if panel == 0 else (BLUE if panel == 4 else DEEP)
		var tip := absi(panel-3) + d/5
		_pair_box(vb, s, 15, tip, d-2, reach-2, 4, d, c)
		_pair_box(vb, s, 16, 5, d-1, reach-1, 10, d, c)
		_pair_box(vb, s, 16, 11, d, reach, 24, d, c)
		_pair_box(vb, s, 16, 25, d, reach-1, 29, d, c.lightened(0.1))
		_pair_box(vb, s, 15, 30, d, 16, 32, d, c)
	_lock(vb, [Vector4(s * 14 + u, 30, 12, 2), Vector4(s * 17 + u, 20, 15, 3),
			Vector4(s * 18 + u, 10, 14, 3), Vector4(s * 17 + u, 3, 12, 3),
			Vector4(s * 15 + u, -2, 10, 2), Vector4(s * 16 + u, -6, 9, 0)],
			INK, NIGHT, BLUE, false, true)
	_lock(vb, [Vector4(s * 12 + u, 30, 15, 1), Vector4(s * 15 + u, 23, 18, 2),
			Vector4(s * 16 + u, 13, 18, 2), Vector4(s * 15 + u, 9, 18, 2),
			Vector4(s * 13 + u, 5, 17, 3), Vector4(s * 11 + u, 1, 16, 2),
			Vector4(s * 12 + u, -2, 15, 1), Vector4(s * 14 + u, -3, 14, 0)],
			BLUE, DEEP, SKY, false, true)


static func _headband(vb: VoxelMeshBuilder) -> void:
	# A curved navy band under folded, scalloped linen.
	for s in [-1, 1]:
		for i in range(20):
			var x: int = i if s > 0 else -1 - i
			var y := 35 - i * i / 30
			var z := 12 - i / 6
			var pleat := i % 5
			var height := 7 if pleat > 0 and pleat < 4 else 5
			vb.fill_box(x, y - 3, z - 5, x, y, z + 1, INK)
			vb.fill_box(x, y + 1, z - 5, x, y + height, z - 1, LACE)
			vb.fill_box(x, y + 1, z, x, y + height, z, LACE if pleat == 4 else LINEN)
			vb.set_voxel(x, y, z + 1, SKY if pleat == 2 else BLUE)
		# Rolled ribbon and gold fastener above each ear.
		_pair_box(vb, s, 17, 24, 8, 21, 28, 12, INK)
		_pair_box(vb, s, 19, 26, 10, 21, 28, 13, SKY)
		_pair_box(vb, s, 17, 23, 12, 19, 25, 14, POOL)
		_pair_box(vb, s, 18, 25, 14, 19, 26, 14, GOLD)
		_pair_box(vb, s, 18, 26, 15, 18, 26, 15, LINEN)


static func back_hair(vb: VoxelMeshBuilder) -> void:
	# The back locks share the existing swinging joint behind the neck.
	vb.fill_box(-13, -10, -1, 12, 13, 4, NIGHT)
	vb.fill_box(-8, -20, -3, 7, -5, 0, INK)
	vb.fill_box(-4, -24, -5, 3, -14, -2, DEEP)
	for s in [-1, 1]:
		var u := -1 if s < 0 else 0
		_lock(vb, [Vector4(s * 11 + u, 18, 1, 2), Vector4(s * 15 + u, 10, 1, 3),
				Vector4(s * 16 + u, -3, 0, 4), Vector4(s * 20 + u, -12, 0, 3),
				Vector4(s * 20 + u, -16, 2, 2), Vector4(s * 16 + u, -20, 3, 0)],
				DEEP, INK, BLUE, true, true)
		_lock(vb, [Vector4(s * 7 + u, 24, 3, 3), Vector4(s * 10 + u, 16, -1, 5),
				Vector4(s * 10 + u, 4, -3, 5), Vector4(s * 10 + u, -8, -4, 5),
				Vector4(s * 14 + u, -16, -4, 4), Vector4(s * 13 + u, -22, -5, 3),
				Vector4(s * 9 + u, -25, -4, 0)], BLUE, DEEP, SKY, true, true)
		_lock(vb, [Vector4(s * 3 + u, 25, 3, 3), Vector4(s * 4 + u, 15, -2, 4),
				Vector4(s * 3 + u, 3, -5, 4), Vector4(s * 5 + u, -13, -6, 5),
				Vector4(s * 3 + u, -22, -8, 3), Vector4(s * 5 + u, -29, -8, 0)],
				DEEP, INK, SKY, true, true)


static func fin(vb: VoxelMeshBuilder, side: int) -> void:
	# Swept fins with a pale underside and a single ice-blue edge.
	for i in range(15):
		var fall := i * i / 32
		var thickness := mini(7, 16 - i)
		var z := 3 - i / 3
		_pair_box(vb, side, i, -fall - 3, z - 4, i, -fall + thickness - 4, z, DEEP)
		_pair_box(vb, side, i, -fall - 3, z - 4, i, -fall - 2, z, LINEN)
		_pair_box(vb, side, i, -fall - 1, z, i, -fall - 1, z, FOAM)
		if i < 12:
			_pair_box(vb, side, i, -fall, z, i, -fall + thickness - 4, z, SKY if i > 6 else BLUE)
	_pair_box(vb, side, 0, -3, 2, 4, 3, 5, INK)
	_pair_box(vb, side, 1, -2, 6, 3, 2, 6, GOLD)
	_pair_box(vb, side, 0, -1, 6, 4, 1, 6, GOLD)
	_pair_box(vb, side, 2, -1, 7, 2, 1, 7, FOAM)
	_pair_box(vb, side, 2, -5, 4, 2, -3, 4, GOLD)
	_pair_box(vb, side, 1, -7, 4, 3, -6, 5, POOL)
	_pair_box(vb, side, 2, -8, 4, 2, -8, 5, SKY)


static func spout(vb: VoxelMeshBuilder) -> void:
	# Two curved jets and small droplets, on the original spring joint.
	vb.fill_box(-1, 0, -1, 0, 5, 1, BLUE)
	vb.fill_box(-1, 2, 1, 0, 5, 1, POOL)
	for s in [-1, 1]:
		for i in range(8):
			var y := 10 - (5 - i) * (5 - i) / 5
			var z := 1 if s < 0 else -1
			_pair_box(vb, s, i, y - 2, z - 1, i, y, z + 1, SKY if i < 3 else POOL)
			_pair_box(vb, s, i, y, z + 1, i, y, z + 1, FOAM)
		_pair_box(vb, s, 7, 5, -s, 8, 7, 1 - s, POOL)
		_pair_box(vb, s, 7, 7, 1 - s, 7, 7, 1 - s, FOAM)
