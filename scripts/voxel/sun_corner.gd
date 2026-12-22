extends RefCounted

const Finish := preload("res://scripts/voxel/furniture_finish.gd")

## Movable daylight furniture. All geometry is local to the original item pivots.
const UNIT := 0.05
const CREAM := Color("#FFF3D7")
const OAK := Color("#D59763")
const WALNUT := Color("#975535")
const HONEY := Color("#EAB57A")
const MINT := Color("#60B7A6")
const TEAL := Color("#28857E")
const BRASS := Color("#FFB747")
const CORAL := Color("#E87850")


static func window(state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(UNIT)
	var sky: Color = state.get("sky_color", Color("#9FD8FA"))
	_seascape(vb, sky)

	# The shallow sill and curtain folds leave the wall cell walkable.
	vb.fill_box(0, 15, 0, 39, 15, 3, OAK)
	vb.fill_box(0, 16, 0, 39, 16, 3, HONEY)
	vb.fill_box(0, 43, 0, 39, 43, 2, CREAM)
	vb.fill_box(19, 17, 1, 20, 42, 2, CREAM)
	vb.fill_box(1, 33, 1, 38, 33, 2, CREAM)
	vb.fill_box(19, 26, 3, 20, 27, 3, BRASS)
	vb.fill_box(0, 44, 1, 39, 44, 2, WALNUT)
	var pleats: Array[Color] = [TEAL, MINT, Color("#A3E1CA")]
	for side in 2:
		var edge := 0 if side == 0 else 39
		var step := 1 if side == 0 else -1
		vb.fill_box(edge, 17, 0, edge + step, 42, 1, CREAM)
		vb.fill_box(edge, 44, 1, edge + step, 44, 3, BRASS)
		for y in range(17, 44):
			var width := 3 + int(absf(y - 26) * 0.25)
			for i in width:
				var x := edge + step * i
				var z := 3 if i % 3 == 1 else 2
				var cloth := pleats[i % 3]
				if y in [25, 26]:
					cloth = BRASS if y == 25 else Color("#FFDF88")
				elif y == 18 or (y == 41 and i % 3 == 1):
					cloth = CREAM
				vb.fill_box(x, y, 1, x, y, z, cloth)
		vb.fill_box(edge + step * 3, 24, 3, edge + step * 3, 25, 3, BRASS)
		vb.set_voxel(edge + step * 3, 23, 3, CREAM)
	return Finish.new(style).mesh(vb, "Window")


static func _seascape(vb: VoxelMeshBuilder, sky: Color) -> void:
	# Unlit pixels represent the view outside and follow the room's daylight tint.
	for y in range(17, 43):
		var color := sky.lerp(Color("#4AAAE8"), clampf(float(y - 24) / 24.0, 0.0, 1.0))
		if y < 24:
			color = Color("#36A8CF").lerp(Color("#5FE1D5"), float(23 - y) / 6.0)
		vb.fill_box(1, y, 0, 38, y, 0, color.srgb_to_linear(), true)
	var foam := Color("#FFFFEF").srgb_to_linear()
	vb.fill_box(4, 36, 0, 15, 37, 0, foam, true)
	vb.fill_box(7, 38, 0, 12, 38, 0, foam, true)
	vb.fill_box(8, 39, 0, 10, 39, 0, foam, true)
	vb.fill_box(29, 39, 0, 35, 39, 0, foam, true)
	vb.fill_box(31, 40, 0, 33, 40, 0, foam, true)
	# A wooded headland with a pale sand bar.
	vb.fill_box(1, 22, 0, 16, 22, 0, Color("#FFE5A9").srgb_to_linear(), true)
	vb.fill_box(1, 23, 0, 14, 24, 0, Color("#368C78").srgb_to_linear(), true)
	vb.fill_box(1, 25, 0, 11, 26, 0, Color("#61B673").srgb_to_linear(), true)
	vb.fill_box(1, 27, 0, 7, 28, 0, Color("#8BCC79").srgb_to_linear(), true)
	# Red-roofed lighthouse and a small two-sail dinghy.
	vb.fill_box(9, 26, 0, 11, 30, 0, foam, true)
	vb.fill_box(9, 28, 0, 11, 28, 0, CORAL.srgb_to_linear(), true)
	vb.set_voxel(10, 30, 0, TEAL.srgb_to_linear(), true)
	vb.fill_box(8, 31, 0, 12, 31, 0, CORAL.srgb_to_linear(), true)
	vb.fill_box(9, 32, 0, 11, 32, 0, CORAL.srgb_to_linear(), true)
	vb.fill_box(23, 21, 0, 31, 21, 0, CORAL.srgb_to_linear(), true)
	vb.fill_box(24, 20, 0, 30, 20, 0, WALNUT.srgb_to_linear(), true)
	vb.fill_box(27, 22, 0, 27, 30, 0, WALNUT.srgb_to_linear(), true)
	for i in 7:
		vb.fill_box(26 - int(i * 0.5), 29 - i, 0, 26, 29 - i, 0, foam, true)
		if i >= 2:
			vb.fill_box(28, 29 - i, 0, 27 + int(i * 0.5), 29 - i, 0, Color("#FFDD85").srgb_to_linear(), true)
	vb.fill_box(26, 31, 0, 27, 31, 0, CORAL.srgb_to_linear(), true)
	for wave in [Vector2i(6, 19), Vector2i(12, 20), Vector2i(16, 18), Vector2i(23, 19), Vector2i(31, 18)]:
		vb.fill_box(wave.x, wave.y, 0, wave.x + 2, wave.y, 0, foam, true)


static func planter(style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(UNIT)
	# Tapered glazed pot, saucer and topsoil.
	vb.fill_box(4, 0, 4, 15, 0, 15, WALNUT)
	vb.fill_box(5, 1, 5, 14, 3, 14, CORAL)
	vb.fill_box(4, 4, 4, 15, 8, 15, Color("#F69865"))
	vb.fill_box(4, 6, 4, 15, 6, 15, CREAM)
	vb.fill_box(3, 9, 3, 16, 10, 16, CORAL)
	vb.fill_box(4, 10, 4, 15, 10, 15, Color("#724432"))
	vb.fill_box(9, 11, 9, 10, 25, 10, WALNUT)
	vb.fill_box(6, 16, 9, 9, 17, 10, WALNUT)
	vb.fill_box(5, 17, 9, 6, 20, 10, WALNUT)
	vb.fill_box(11, 20, 9, 15, 21, 10, WALNUT)
	vb.fill_box(9, 22, 11, 10, 23, 15, WALNUT)
	# Staggered leaf clusters leave room for fruit on all four sides.
	for p in [Vector3i(5, 20, 9), Vector3i(10, 22, 5), Vector3i(14, 23, 10),
			Vector3i(9, 24, 14), Vector3i(6, 27, 9), Vector3i(12, 29, 8)]:
		vb.fill_box(p.x - 3, p.y - 2, p.z - 3, p.x + 3, p.y, p.z + 3, Color("#398564"))
		vb.fill_box(p.x - 4, p.y, p.z - 2, p.x + 4, p.y + 2, p.z + 2, Color("#64AE54"))
		vb.fill_box(p.x - 2, p.y, p.z - 4, p.x + 2, p.y + 2, p.z + 4, Color("#79BB55"))
		vb.fill_box(p.x - 2, p.y + 3, p.z - 2, p.x + 2, p.y + 3, p.z + 2, Color("#A4D963"))
	for p in [Vector3i(4, 19, 13), Vector3i(13, 21, 14), Vector3i(17, 21, 8),
			Vector3i(8, 23, 18), Vector3i(14, 28, 12), Vector3i(10, 21, 1), Vector3i(3, 25, 7)]:
		vb.fill_box(p.x - 1, p.y, p.z - 1, p.x + 1, p.y + 1, p.z + 1, Color("#FFDC32"))
		vb.set_voxel(p.x, p.y - 1, p.z, BRASS)
		vb.set_voxel(p.x, p.y + 1, p.z + 1, Color("#FFFF9C"))
	return Finish.new(style).mesh(vb, "PottedPlant")


static func storage(state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(UNIT)
	var active := bool(state.get("active", false))
	# Low, two-sided workbench. The drawer pull meets the original interaction point.
	for x in [2, 26]:
		for z in [3, 10]:
			vb.fill_box(x, 0, z, x + 1, 2, z + 1, WALNUT)
	vb.fill_box(1, 3, 2, 28, 3, 11, OAK)
	vb.fill_box(1, 4, 2, 28, 13, 10, WALNUT)
	for x in [1, 11, 28]:
		vb.fill_box(x, 4, 2, x, 13, 11, OAK)
	vb.fill_box(0, 14, 1, 29, 14, 13, HONEY)
	vb.fill_box(0, 15, 1, 29, 15, 13, Color("#F4C78E"))
	# Wicker baskets and sea-glass drawers on both faces.
	for face in [2, 11]:
		var outer := 1 if face == 2 else 12
		for y in range(4, 11):
			for x in range(2, 11):
				vb.set_voxel(x, y, face, HONEY if (x + y) % 3 else OAK)
		vb.fill_box(2, 11, face, 10, 11, face, OAK)
		vb.fill_box(5, 8, outer, 7, 9, outer, CREAM)
		for y in [4, 9]:
			vb.fill_box(12, y, face, 27, y + 3, face, MINT if y == 9 else TEAL)
			for x in [14, 23]:
				vb.fill_box(x, y + 2, outer, x + 2, y + 2, outer, BRASS)
	# Fabric bolts, folded linen, and two tiny stoneware pots.
	for i in 3:
		var fabric: Color = [CORAL, CREAM, MINT][i]
		var x := 3 + 4 * i
		vb.fill_box(x, 16, 4, x + 2, 21 + i, 6, fabric)
		vb.fill_box(x, 18, 4, x + 2, 18, 6, HONEY)
		vb.set_voxel(x + 1, 21 + i, 5, WALNUT)
		vb.fill_box(6, 16 + i, 8, 14, 16 + i, 12, fabric)
	for x in [19, 25]:
		var z := 9 if x == 19 else 5
		vb.fill_box(x - 2, 16, z - 2, x + 2, 18, z + 2, CREAM if x == 19 else CORAL)
		vb.fill_box(x - 2, 19, z - 1, x + 2, 20, z + 1, TEAL)
		vb.fill_box(x - 1, 19, z - 2, x + 1, 20, z + 2, MINT)
		vb.fill_box(x - 1, 21, z - 1, x + 1, 21, z + 1, Color("#BADE75"))
	# Compact NAS with drive bays and activity lights visible from either side.
	vb.fill_box(30, 0, 3, 38, 0, 13, TEAL)
	vb.fill_box(30, 1, 3, 38, 13, 13, CREAM)
	for face in [3, 13]:
		for x in [31, 34]:
			vb.fill_box(x, 2, face, x + 1, 10, face, Color("#6A858D"))
			vb.fill_box(x, 3, face, x + 1, 3, face, Color("#ACC4BE"))
		vb.set_voxel(37, 10, face, Color("#4AA3D6") if active else Color("#78B86A"), true)
		vb.set_voxel(37, 8, face, Color("#78B86A"), true)
	return Finish.new(style).mesh(vb, "StorageBox")
