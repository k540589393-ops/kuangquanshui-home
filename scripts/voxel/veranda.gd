extends RefCounted
## Shallow wall accents and planting boxes on the outside of the cutaway.
## Nothing is placed on an interior walkable square.
const Zones := preload("res://scripts/voxel/home_zones.gd")
const OAK := Color("#BB774C")
const NUT := Color("#8B4F38")
const GOLD := Color("#F6B545")
const LINEN := Color("#FFEDC7")
const LEAF := Color("#67AC63")
const DEEP := Color("#287866")
const MINT := Color("#8BD1B4")
const PEACH := Color("#F58163")
const INK := Color("#356087")


static func build(width: int, depth: int, items: Array) -> Node3D:
	var v := VoxelMeshBuilder.new(0.05)
	var w := width * 20
	var d := depth * 20
	# A timber sill, turned down at its ends. The sill and troughs sit on the
	# exposed 25 cm rim of the base, beyond the navigation grid.
	v.fill_box(0, 0, d, w + 4, 0, d + 4, OAK)
	v.fill_box(w, 0, 0, w + 4, 0, d + 4, OAK)
	v.fill_box(0, 1, d, w + 4, 1, d + 3, Color("#E7A567"))
	v.fill_box(w, 1, 0, w + 3, 1, d + 3, Color("#E7A567"))
	for x in range(0, w - 19, 20):
		v.fill_box(x, -4, d + 5, x + 19, -3, d + 5, MINT)
		v.set_voxel(x + 10, -3, d + 5, LINEN)
	for z in range(0, d - 19, 20):
		v.fill_box(w + 5, -4, z, w + 5, -3, z + 19, MINT)
		v.set_voxel(w + 5, -3, z + 10, LINEN)
	if width >= 6 and depth >= 6:
		_flowers(v, 8, d, 33, false)
		_flowers(v, w - 50, d, 37, false)
		_flowers(v, 8, w, 32, true)
		_flowers(v, d - 65, w, 44, true)
		# Star pennants in the corner, with a trailing vine at either end.
		for side in 2:
			var n := mini(85 if side == 0 else 60, (w if side == 0 else d) - 20)
			for i in range(2, n):
				var drop := sin(PI * float(i) / n)
				var h := 48 - roundi(drop * 7.0)
				var x := i if side == 0 else 2
				var z := 2 if side == 0 else i
				v.set_voxel(x, h, z, NUT)
				if i % 10 == 6:
					var flag: Color = [GOLD, MINT, PEACH, INK][(i / 10 + side) % 4]
					for j in 6:
						var span := 2 - j / 2
						var a := span if side == 0 else 0
						var b := span if side == 1 else 0
						v.fill_box(x - a, h - 1 - j, z - b, x + a, h - 1 - j, z + b, flag)
				elif i % 10 == 1:
					v.set_voxel(x, h - 1, z, Color("#FFF3A6").srgb_to_linear(), true)
		_vine(v, 3, 3)
		_vine(v, w - 2, 2)
		_vine(v, 2, d - 2)
		for item in items:
			if not item is Dictionary:
				continue
			var p := Zones.center(item)
			if item.get("type") == "bed" and p.x < 3.0 and p.y > 1 and p.y < depth - 0.6:
				_moon(v, roundi(p.y * 20))
			if item.get("type") == "easel" and width - p.x <= 2.0 and p.y > 1.5 and p.y < depth - 1.5:
				_paint_rail(v, w, roundi(p.y * 20))
	return v.build_mesh_node("Veranda")


static func _flowers(v: VoxelMeshBuilder, start: int, edge: int, length: int, turn: bool) -> void:
	for n in length:
		var x := edge if turn else start + n
		var z := start + n if turn else edge
		var a := 5 if turn else 0
		var b := 0 if turn else 5
		v.fill_box(x, 1, z, x + a, 4, z + b, OAK)
		v.fill_box(x, 5, z, x + a, 5, z + b, LINEN)
		v.fill_box(x, 6, z, x + a, 6, z + b, DEEP)
		x += 3 if turn else 0
		z += 0 if turn else 3
		if n % 3 == 1:
			var y := 7 + n % 4
			v.fill_box(x - 2, 7, z - 2, x + 2, y, z + 2, LEAF if n % 2 else DEEP)
			v.fill_box(x - 1, y + 1, z - 1, x + 1, y + 1, z + 1, Color("#A3C95F"))
		if n % 7 == 3:
			var h := 10 + n % 5
			var col: Color = [PEACH, LINEN, GOLD][n % 3]
			v.fill_box(x, 7, z, x, h, z, LEAF)
			v.fill_box(x - 1, h, z, x + 1, h, z, col)
			v.fill_box(x, h, z - 1, x, h, z + 1, col)
			v.set_voxel(x, h + 1, z, GOLD if col != GOLD else LINEN)


static func _vine(v: VoxelMeshBuilder, x: int, z: int) -> void:
	v.fill_box(x - 4, 50, z - 4, x, 54, z, Color("#D88C58"))
	for j in 3:
		var a := x - j * 2
		var b := z + j - 2
		v.fill_box(a, 53, b, a + 1, 56, b + 1, DEEP)
		for n in range(0, 17 - j * 4, 2):
			var off := 1 if n % 4 else -1
			v.fill_box(a + off - 1, 54 - n, b, a + off + 1, 55 - n, b + 2, LEAF if n % 6 else DEEP)
			v.set_voxel(a + off + 2, 55 - n, b + 2, Color("#B8CE68"))


static func _moon(v: VoxelMeshBuilder, z: int) -> void:
	for j in range(-10, 11):
		for k in range(-10, 11):
			var r := j*j + k*k
			if r > 100:
				continue
			var color := OAK if r > 79 else INK
			if j*j + k*k < 45 and (j - 2)*(j - 2) + (k + 3)*(k + 3) > 29:
				color = GOLD
			v.fill_box(0, 32 + j, z + k, 2, 32 + j, z + k, color)
	for t in [Vector2i(4, -3), Vector2i(2, 4), Vector2i(-4, -6)]:
		v.set_voxel(3, 32 + t.x, z + t.y, LINEN)


static func _paint_rail(v: VoxelMeshBuilder, w: int, z: int) -> void:
	# A rack on the *outside* lip, visible from both the room and the art view.
	for k in [-22, -11, 0, 11, 22]:
		v.fill_box(w + 2, 1, z + k, w + 3, 16, z + k + 1, NUT)
	for h in [5, 13]:
		v.fill_box(w, h, z - 23, w + 4, h + 1, z + 23, OAK)
		v.fill_box(w, h + 1, z - 23, w + 4, h + 1, z + 23, Color("#EFBA7D"))
	for i in 6:
		var col: Color = [INK, MINT, LEAF, GOLD, PEACH, LINEN][i]
		var k := z - 18 + i * 5
		v.fill_box(w, 15, k, w + 3, 18, k + 3, col)
		v.fill_box(w, 19, k, w + 3, 19, k + 3, LINEN)
	for i in 4:
		v.fill_box(w + 1 + i % 2, 15, z + 14 + i, w + 1 + i % 2, 25 - i, z + 14 + i, NUT)
		v.set_voxel(w + 1 + i % 2, 26 - i, z + 14 + i, GOLD)
	v.fill_box(w, 15, z + 12, w + 3, 20, z + 18, DEEP)
