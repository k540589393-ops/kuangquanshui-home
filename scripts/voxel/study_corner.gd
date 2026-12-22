extends RefCounted

const Finish := preload("res://scripts/voxel/furniture_finish.gd")

## Each item faces +Z, with 20 cells per metre in its own MeshPivot.
const STEP := 0.05
const OAK := Color("#D5A16D")
const EDGE := Color("#AF7048")
const MAPLE := Color("#F1C591")
const MILK := Color("#FFF7E5")
const MINT := Color("#99D9C9")
const TEAL := Color("#327D7C")
const LAGOON := Color("#50ABE4")
const DENIM := Color("#335FA0")
const GOLD := Color("#FFBC42")
const CORAL := Color("#F17A59")
const SPINES := [TEAL, GOLD, CORAL, DENIM, MINT, Color("#A39BCB"), LAGOON, Color("#9DBF5C")]


static func desk(state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(STEP)
	var active := bool(state.get("active", true))
	# Oak writing desk, inset file drawers and a low stool tucked underneath.
	for z in [2, 15]:
		vb.fill_box(2, 0, z, 4, 13, z + 2, EDGE)
	vb.fill_box(29, 0, 3, 37, 13, 16, EDGE)
	for y in [1, 6, 10]:
		vb.fill_box(29, y, 17, 37, y + (3 if y == 1 else 2), 17, MILK)
		vb.fill_box(32, y + 1, 18, 34, y + 1, 18, OAK)
	vb.fill_box(0, 14, 0, 39, 14, 19, OAK)
	vb.fill_box(0, 15, 0, 39, 15, 19, MAPLE)
	for x in [13, 24]:
		for z in [11, 17]:
			vb.fill_box(x, 0, z, x + 1, 6, z + 1, EDGE)
	vb.fill_box(12, 7, 10, 26, 7, 19, TEAL)
	vb.fill_box(12, 8, 10, 26, 9, 19, MINT)
	# Freestanding pegboard with clipped swatches and an overhanging task light.
	for x in [1, 37]:
		vb.fill_box(x, 16, 0, x + 1, 39, 1, EDGE)
	vb.fill_box(3, 25, 1, 36, 39, 1, MINT)
	for x in range(5, 37, 3):
		for y in range(26, 40, 3):
			vb.set_voxel(x, y, 1, TEAL)
	for x in [4, 11]:
		vb.fill_box(x, 31, 2, x + 4, 36, 2, GOLD if x == 4 else MILK)
		vb.set_voxel(x + 2, 36, 3, CORAL)
	vb.fill_box(0, 40, 0, 39, 41, 6, OAK)
	vb.fill_box(1, 40, 6, 38, 40, 6, EDGE)
	vb.fill_box(17, 39, 4, 34, 39, 5, Color("#FFE19F").srgb_to_linear() if active else MILK, active)
	_display(vb, active)
	# Keyboard spans x = 0.6–1.4, z = 0.6–0.8. The mouse starts at its right edge.
	vb.fill_box(12, 16, 12, 27, 16, 15, TEAL)
	vb.fill_box(12, 17, 12, 27, 17, 15, MILK)
	for x in range(13, 27, 2):
		vb.set_voxel(x, 17, 13, MINT)
	vb.fill_box(16, 17, 15, 22, 17, 15, MINT)
	vb.set_voxel(12, 17, 12, CORAL)
	vb.fill_box(27, 17, 12, 27, 17, 15, MINT)
	vb.fill_box(28, 16, 12, 30, 17, 15, MILK)
	vb.set_voxel(29, 17, 13, TEAL)
	# Apricot mug, coffee and handle.
	vb.fill_box(4, 16, 11, 8, 20, 15, CORAL)
	vb.fill_box(4, 20, 11, 8, 20, 15, MILK)
	vb.fill_box(5, 20, 12, 7, 20, 14, Color("#744632"))
	vb.fill_box(2, 17, 13, 3, 19, 13, CORAL)
	vb.remove_voxel(3, 18, 13)
	# Small desktop computer with a power indicator.
	vb.fill_box(32, 16, 5, 38, 18, 11, MILK)
	vb.fill_box(33, 17, 11, 35, 17, 11, TEAL)
	vb.set_voxel(37, 17, 11, LAGOON.srgb_to_linear() if active else MINT, active)
	return Finish.new(style).mesh(vb, "Computer")


static func _display(vb: VoxelMeshBuilder, active: bool) -> void:
	vb.fill_box(15, 16, 5, 24, 16, 10, MILK)
	vb.fill_box(18, 17, 6, 21, 24, 8, Color("#B8CED1"))
	vb.fill_box(8, 19, 9, 31, 33, 11, MILK)
	vb.fill_box(9, 20, 11, 30, 32, 11, Color("#A5BFC9"))
	if not active:
		return
	# Only abstract pixels. The light surface uses linear vertex colours.
	vb.fill_box(9, 20, 11, 30, 32, 11, Color("#25527A").srgb_to_linear(), true)
	vb.fill_box(9, 31, 11, 30, 32, 11, Color("#68C7DB").srgb_to_linear(), true)
	for x in [10, 12, 14]:
		vb.set_voxel(x, 31, 11, MILK.srgb_to_linear(), true)
	vb.fill_box(11, 28, 11, 18, 28, 11, GOLD.srgb_to_linear(), true)
	vb.fill_box(13, 26, 11, 24, 26, 11, MINT.srgb_to_linear(), true)
	vb.fill_box(13, 24, 11, 20, 24, 11, MILK.srgb_to_linear(), true)
	vb.fill_box(11, 22, 11, 15, 22, 11, CORAL.srgb_to_linear(), true)
	vb.set_voxel(17, 22, 11, MILK.srgb_to_linear(), true)


static func bookcase(item_data: Dictionary, state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(STEP)
	var count := clampi(int(item_data.get("book_count", 14)), 0, 33)
	var reading := bool(state.get("active", false))
	vb.fill_box(2, 0, 2, 37, 5, 13, EDGE)
	for x in [2, 20]:
		vb.fill_box(x, 1, 14, x + 16, 5, 14, MINT)
		vb.fill_box(x + 6, 4, 15, x + 10, 4, 15, TEAL)
	vb.fill_box(2, 6, 1, 37, 38, 1, Color("#F4DABC"))
	for x in [1, 37]:
		vb.fill_box(x, 6, 1, x + 1, 38, 14, OAK)
	for y in [6, 17, 28, 39]:
		vb.fill_box(1, y, 1, 38, y + 1, 14, OAK)
		vb.fill_box(1, y + 1, 14, 38, y + 1, 14, MAPLE)
	# Fill from alternate ends so even a modest collection spans all shelves.
	for shelf: int in 3:
		var y := 8 + 11 * shelf
		var books := floori(float(count + 2 - shelf) / 3.0)
		var left := 3 if shelf != 2 else 37 - 3 * books
		for i: int in books:
			var index := 3 * i + shelf
			var x := left + i * 3
			var top := y + 5 + (index * 7) % 4
			var front := 13 if i % 4 == 0 else 12
			var color: Color = SPINES[(index + shelf) % SPINES.size()]
			vb.fill_box(x, y, 5, x + 2, top, front, color)
			vb.fill_box(x + 1, top, 6, x + 1, top, front - 1, MILK)
			vb.fill_box(x, top - 1, front, x + 1, top - 1, front, MILK)
			if index % 2 == 0:
				vb.fill_box(x, y + 1, front, x + 2, y + 1, front, GOLD)
		if books > 0:
			var stop := left - 1 if shelf == 2 else left + books * 3
			vb.fill_box(stop, y, 6, stop, y + 3, 12, EDGE)
		if books <= 7 and shelf == 0:
			vb.fill_box(26, y, 4, 35, y + 5, 12, TEAL)
			vb.fill_box(26, y + 5, 4, 35, y + 5, 12, MINT)
			vb.fill_box(29, y + 2, 12, 32, y + 3, 12, MILK)
	# A shallow pull-out lectern, within the 2 x 1 footprint.
	if reading and count > 0:
		vb.fill_box(7, 18, 15, 23, 18, 19, EDGE)
		vb.fill_box(8, 19, 14, 22, 19, 19, CORAL)
		vb.fill_box(9, 20, 14, 21, 20, 18, MILK.srgb_to_linear(), true)
		vb.fill_box(15, 20, 14, 15, 20, 19, GOLD)
		for x in [9, 20]:
			vb.fill_box(x, 21, 14, x + 1, 21, 18, MILK)
	# Terracotta pot, layered foliage and a trailing vine over the right side.
	vb.fill_box(27, 41, 5, 32, 44, 10, CORAL)
	vb.fill_box(26, 44, 4, 33, 44, 11, EDGE)
	vb.fill_box(25, 45, 4, 34, 46, 12, Color("#489571"))
	vb.fill_box(27, 46, 6, 32, 48, 10, Color("#90C96E"))
	vb.fill_box(29, 47, 9, 31, 48, 11, Color("#CBDF7A"))
	vb.fill_box(33, 43, 10, 35, 45, 15, Color("#489571"))
	vb.fill_box(34, 37, 15, 34, 43, 15, Color("#489571"))
	for y in [37, 41, 45]:
		vb.fill_box(32, y, 15, 33, y + 1, 16, Color("#90C96E"))
	return Finish.new(style).mesh(vb, "Bookshelf")


static func souvenirs(style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(STEP)
	# Open display with a tiny striped lighthouse, then a whale on its own plinth.
	for x in [2, 16]:
		vb.fill_box(x, 0, 3, x + 1, 14, 15, OAK)
	for y in [2, 14]:
		vb.fill_box(1, y, 2, 18, y + 1, 16, MAPLE)
		vb.fill_box(1, y, 16, 18, y, 16, EDGE)
	vb.fill_box(4, 4, 3, 15, 13, 3, TEAL)
	vb.fill_box(5, 4, 6, 14, 4, 13, LAGOON)
	vb.fill_box(8, 5, 8, 11, 10, 11, MILK)
	vb.fill_box(8, 7, 8, 11, 8, 11, CORAL)
	vb.fill_box(7, 10, 7, 12, 10, 12, DENIM)
	vb.fill_box(9, 11, 9, 10, 12, 10, GOLD.srgb_to_linear(), true)
	vb.fill_box(8, 13, 8, 11, 13, 11, CORAL)
	vb.fill_box(3, 16, 4, 16, 16, 14, TEAL)
	vb.fill_box(4, 17, 5, 13, 17, 13, MILK)
	vb.fill_box(3, 18, 4, 14, 23, 14, LAGOON)
	vb.fill_box(4, 24, 5, 13, 24, 13, LAGOON)
	vb.fill_box(5, 25, 6, 12, 25, 12, Color("#83D3F0"))
	vb.fill_box(4, 18, 14, 13, 19, 14, MILK)
	for x in [5, 12]:
		vb.fill_box(x, 21, 14, x, 22, 14, Color("#192F57"))
		vb.fill_box(x, 20, 14, x + 1, 20, 14, Color("#FFAF99"))
	vb.fill_box(8, 20, 14, 9, 20, 14, DENIM)
	vb.fill_box(1, 18, 9, 2, 19, 12, DENIM)
	vb.fill_box(15, 18, 9, 16, 19, 12, DENIM)
	vb.fill_box(15, 19, 5, 17, 21, 7, LAGOON)
	vb.fill_box(17, 22, 4, 17, 23, 8, DENIM)
	for z in [3, 8]:
		vb.fill_box(16, 23, z, 18, 24, z + 1, DENIM)
	# A small forked spout.
	vb.fill_box(8, 26, 8, 9, 28, 9, MINT)
	for x in [6, 10]:
		vb.fill_box(x, 28, 8, x + 1, 29, 9, MINT)
	return Finish.new(style).mesh(vb, "SouvenirShelf")
