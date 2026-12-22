extends RefCounted

## Voxel coordinates relative to the two animated joints. +Z faces forward.
const TIP := Vector3i(27, 5, -22)
const INDIGO := Color("#213C78")
const COBALT := Color("#2E55A2")
const BLUE := Color("#3667BD")
const SURF := Color("#489EE3")
const AQUA := Color("#59CFF0")
const FOAM := Color("#CEF1FF")


# Vertical section of one lobe, from the central notch out to the swept tip.
const LOBE := [
	Vector2i(-2, 4), Vector2i(-2, 6), Vector2i(-1, 7), Vector2i(-1, 8),
	Vector2i(0, 9), Vector2i(0, 9), Vector2i(1, 9), Vector2i(1, 9),
	Vector2i(1, 8), Vector2i(2, 8), Vector2i(3, 8), Vector2i(4, 8),
	Vector2i(5, 9), Vector2i(7, 9), Vector2i(8, 10),
]


static func stock(vb: VoxelMeshBuilder) -> void:
	# Sweep a tapering oval down from the waistband and back up to the flukes.
	for i in range(1 - TIP.z):
		var t := float(i) / -TIP.z
		var cx := roundi(TIP.x * t * t * (2.45 - 1.45 * t))
		var cy := roundi(TIP.y * t) - roundi(25.0 * t * (1.0 - t))
		var rx := roundi(7.0 + 2.0 * sin(t * PI) - 3.0 * t * t)
		var ry := roundi(6.5 - 2.5 * t * t)
		for x in range(-rx, rx):
			var u := (x + 0.5) / rx
			var height := roundi(ry * sqrt(1.0 - u * u))
			for y in range(-height, height):
				var col := BLUE
				var spot := ((i == 11 or i == 12) and (y == 0 or y == 1)) or (i == 15 and y == -1)
				if spot or y < -ry / 3.0:
					col = FOAM
				elif y < 0:
					col = SURF
				elif y >= ry - 1:
					col = INDIGO
				elif y >= ry - 3:
					col = COBALT
				vb.set_voxel(cx + x, cy + y, -i, col)


static func flukes(vb: VoxelMeshBuilder) -> void:
	# Bank the two lobes so both their silhouettes and their backs read in 3D.
	for side: int in [-1, 1]:
		for i in LOBE.size():
			var x := i if side == 1 else -i - 1
			var span: Vector2i = LOBE[i]
			var bank := roundi(i * 0.25) if side == -1 else 0
			for y in range(span.x, span.y + 1):
				var edge := mini(y - span.x, span.y - y)
				var depth := mini(3, mini(edge + 1, LOBE.size() - i))
				var z := -roundi(y * 0.74) + roundi(side * i * 0.32)
				var col := BLUE
				if i >= 13 or ((i == 5 or i == 6) and y == span.y - 1):
					col = FOAM
				elif y >= span.y - 1 and i >= 3:
					col = AQUA
				elif i >= 10 or (y >= span.y - 3 and i >= 3):
					col = SURF
				elif y == span.x:
					col = INDIGO
				elif y <= span.x + 2:
					col = COBALT
				vb.fill_box(x, y + bank, z - depth, x, y + bank, z + depth - 1, col)
