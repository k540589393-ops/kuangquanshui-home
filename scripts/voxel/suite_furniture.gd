extends RefCounted

const Finish := preload("res://scripts/voxel/furniture_finish.gd")

## Static furnishings. A 16-pixel cell keeps each piece to one compact mesh.
const KINDS := [
	"archive_cabinet", "reading_sofa", "paint_bench", "display_case",
	"tool_wall", "wardrobe", "fridge", "linen_rack", "lounge_sofa",
]
const OAK := Color("#AD6B46")
const HONEY := Color("#DC985A")
const MAPLE := Color("#F3C487")
const CREAM := Color("#FFF6E1")
const MILK := Color("#FCFFFF")
const MINT := Color("#99DBC6")
const SEA := Color("#398B89")
const JADE := Color("#66B9A1")
const INK := Color("#29465A")
const STEEL := Color("#7994A1")
const ICE := Color("#C3E5EC")
const BLUE := Color("#467CB9")
const SKY := Color("#6DBFEB")
const GOLD := Color("#FFBE44")
const CORAL := Color("#F37859")
const PAINT := [CORAL, GOLD, JADE, SKY, BLUE, Color("#AE89CA")]


static func build(kind: String, state: Dictionary = {}, style: Dictionary = {}) -> Node3D:
	var v := VoxelMeshBuilder.new(1.0 / 16.0)
	match kind:
		"archive_cabinet": _archive(v)
		"reading_sofa": _sofa(v)
		"lounge_sofa": _lounge_sofa(v)
		"paint_bench": _bench(v, true)
		"display_case": _whale(v)
		"tool_wall": _bench(v, false)
		"wardrobe": _wardrobe(v)
		"fridge": _fridge(v, state)
		"linen_rack": _linen(v)
	var finish:=Finish.new(style)
	var base:=finish.mesh(v, kind.to_pascal_case())
	if kind=="linen_rack":
		for part in base.get_children(): part.scale.z=.2
	if kind=="lounge_sofa":
		var pillow:=cushion()
		base.add_child(pillow)
		base.add_child(blanket())
	if kind=="display_case":
		var statue:=VoxelMeshBuilder.new(1.0/16.0)
		_statue(statue)
		base.add_child(finish.mesh(statue,"WhaleStatue"))
	return base


static func _feet(v: VoxelMeshBuilder, height: int) -> void:
	for x in [2, 27]:
		for z in [2, 11]:
			v.fill_box(x, 0, z, x+2, height, z+2, OAK)


static func _archive(v: VoxelMeshBuilder) -> void:
	_feet(v, 1)
	v.fill_box(1, 2, 2, 30, 16, 11, OAK)
	v.fill_box(0, 17, 1, 31, 18, 13, MAPLE)
	for x in [1, 11, 21]:
		for y in [2, 7, 12]:
			v.fill_box(x, y, 12, x+8, y+3, 12, HONEY if y == 7 else MAPLE)
			v.fill_box(x+2, y+2, 13, x+6, y+2, 13, CREAM)
			v.fill_box(x+3, y+1, 13, x+5, y+1, 13, INK)
	# Indexed binders and two tied-up bundles on top.
	for i in 4:
		var x := 2 + i*3
		v.fill_box(x, 19, 3, x+2, 26-i%2, 9, PAINT[i+1])
		v.fill_box(x+1, 22, 9, x+1, 24, 9, MILK)
		v.set_voxel(x+1, 20, 9, INK)
	for y in [19, 22]:
		v.fill_box(y-2, y, 4, y+7, y+2, 10, CREAM)
		v.fill_box(y-2, y+2, 4, y+7, y+2, 10, GOLD)
		v.fill_box(y+2, y, 4, y+2, y+2, 10, CORAL)


static func _sofa(v: VoxelMeshBuilder) -> void:
	_feet(v, 2)
	v.fill_box(1, 3, 1, 30, 5, 14, SEA)
	v.fill_box(1, 6, 1, 30, 14, 3, SEA)
	for x in [0, 28]:
		v.fill_box(x, 4, 2, x+3, 10, 14, JADE)
		v.fill_box(x, 11, 3, x+3, 11, 13, MINT)
	for x in [4, 16]:
		v.fill_box(x, 6, 4, x+11, 8, 14, MINT)
		v.fill_box(x, 9, 2, x+11, 15, 5, JADE)
		v.fill_box(x, 16, 2, x+11, 16, 4, MINT)
		v.fill_box(x, 6, 14, x, 8, 14, JADE)
		v.fill_box(x, 9, 5, x, 15, 5, SEA)
	# Embroidered cushion and a striped throw over the seat edge.
	v.fill_box(5, 9, 6, 11, 14, 8, CORAL)
	v.fill_box(7, 11, 8, 9, 12, 8, CREAM)
	v.fill_box(8, 10, 8, 8, 13, 8, CREAM)
	for x in range(19, 27):
		var tint := GOLD if x%4 < 2 else CREAM
		v.fill_box(x, 9, 6, x, 9, 15, tint)
		v.fill_box(x, 3+x%2, 15, x, 8, 15, tint)


static func _lounge_sofa(v: VoxelMeshBuilder) -> void:
	# Three broad cushions on a pale oak frame, facing +Z.
	var piping := Color("#527F76")
	var linen := Color("#74ABA1")
	var foam := Color("#90BEB1")
	for x in [2, 23, 43]:
		for z in [2, 11]:
			v.fill_box(x, 0, z, x+2, 2, z+2, HONEY)
	v.fill_box(1, 2, 1, 46, 3, 14, MAPLE)
	v.fill_box(1, 4, 1, 46, 5, 14, SEA)
	v.fill_box(1, 6, 0, 46, 14, 2, piping)
	for x in [0, 44]:
		v.fill_box(x, 4, 1, x+3, 10, 14, linen)
		v.fill_box(x, 4, 14, x+3, 5, 14, piping)
		v.fill_box(x, 11, 2, x+3, 11, 13, foam)
		v.fill_box(x+1, 12, 3, x+2, 12, 12, foam)
	for x in [4, 17, 31]:
		var end: int = x+13 if x == 17 else x+12
		v.fill_box(x, 6, 3, end, 8, 14, piping)
		v.fill_box(x, 7, 4, end-1, 8, 14, linen)
		v.fill_box(x, 8, 5, end-1, 8, 13, foam)
		v.fill_box(x, 9, 1, end, 15, 4, piping)
		v.fill_box(x, 9, 2, end-1, 15, 5, linen)
		v.fill_box(x+1, 16, 2, end-1, 16, 4, foam)
	# Rounded apricot and gold pillows with cream stitching.
	for x in [5, 35]:
		var tint := CORAL if x == 5 else GOLD
		v.fill_box(x, 10, 6, x+7, 14, 8, tint)
		v.fill_box(x+1, 9, 6, x+6, 15, 8, tint)
		v.fill_box(x+1, 10, 9, x+6, 14, 9, tint.lightened(0.14))
		v.fill_box(x+2, 12, 9, x+5, 12, 9, CREAM)
		v.fill_box(x+3, 11, 9, x+4, 13, 9, CREAM)


static func cushion() -> Node3D:
	var v:=VoxelMeshBuilder.new(1./16.)
	v.fill_box(17,10,6,30,15,8,BLUE)
	v.fill_box(18,9,6,29,16,8,BLUE)
	v.fill_box(18,10,9,29,15,9,SKY)
	v.fill_box(19,11,10,28,14,10,SKY)
	_embroidery(v)
	var pivot:=Node3D.new()
	pivot.name="WhaleCushion"
	pivot.position=Vector3(1.5,.8125,.56)
	pivot.set_meta("whale",true)
	var pillow:=v.build_mesh_node("TwoFaces")
	pillow.position=-pivot.position
	pivot.add_child(pillow)
	return pivot


static func _embroidery(v:VoxelMeshBuilder) -> void:
	# Embroidered blue whale with a white belly and a raised tail.
	v.fill_box(19, 11, 11, 25, 13, 11, BLUE)
	v.fill_box(20, 14, 11, 23, 14, 11, SKY)
	v.fill_box(20, 10, 11, 24, 10, 11, MILK)
	v.fill_box(19, 11, 11, 22, 11, 11, MILK)
	v.set_voxel(20, 12, 11, INK)
	v.fill_box(26, 12, 11, 28, 12, 11, BLUE)
	v.fill_box(28, 13, 11, 28, 14, 11, BLUE)
	v.fill_box(27, 14, 11, 29, 14, 11, BLUE)
	v.set_voxel(27, 15, 11, SKY)
	v.set_voxel(29, 15, 11, SKY)


static func blanket() -> Node3D:
	var v:=VoxelMeshBuilder.new(1./16.)
	# Folded blanket, contrast hem and alternating tassels.
	for x in range(29, 39):
		var stripe := ICE if x in [30, 31, 36, 37] else CREAM
		v.fill_box(x, 9, 10, x, 9, 15, stripe)
		v.fill_box(x, 3+x%2, 15, x, 8, 15, stripe)
		v.set_voxel(x, 5, 15, BLUE)
	return v.build_mesh_node("SeaThrow")


static func _bench(v: VoxelMeshBuilder, art: bool) -> void:
	_feet(v, 11)
	v.fill_box(0, 11, 1, 31, 12, 15, MAPLE)
	v.fill_box(2, 8, 13, 29, 10, 13, CORAL if art else SEA)
	for x in [6, 21]:
		v.fill_box(x, 9, 14, x+4, 9, 14, CREAM)
	if art:
		# Single brass spring clip, clear of the paint jars below.
		v.fill_box(1,13,0,2,32,0,OAK)
		v.fill_box(1,32,0,21,32,0,HONEY)
		v.fill_box(12,30,0,13,32,1,INK)
		v.fill_box(12,29,2,13,31,2,HONEY)
		v.fill_box(12,31,2,13,31,2,CREAM)
		# Paint jars, an oval palette and a cup of brushes.
		v.fill_box(1, 13, 1, 24, 14, 5, OAK)
		for i in 6:
			var x := 1 + i*4
			v.fill_box(x, 15, 2, x+2, 17, 4, PAINT[i])
			v.fill_box(x, 18, 2, x+2, 18, 4, CREAM)
		v.fill_box(5, 13, 7, 21, 13, 14, CREAM)
		v.fill_box(3, 13, 9, 23, 13, 12, CREAM)
		v.clear_box(7, 13, 11, 8, 13, 12)
		for i in 6:
			var p: Vector2i = [Vector2i(5,9), Vector2i(9,8), Vector2i(13,8),
					Vector2i(17,8), Vector2i(20,10), Vector2i(16,12)][i]
			v.fill_box(p.x, 13, p.y, p.x+1, 13, p.y+1, PAINT[i])
		v.fill_box(25, 13, 5, 29, 18, 9, SKY)
		for i in 3:
			v.fill_box(26+i, 19, 6+i, 26+i, 22+i, 6+i, OAK)
			v.fill_box(26+i, 23+i, 6+i, 26+i, 24+i, 6+i, PAINT[i])
		return
	# Freestanding pegboard with a hammer, open-end spanner and drivers.
	v.fill_box(1, 13, 1, 30, 31, 2, SEA)
	v.fill_box(0, 32, 1, 31, 32, 4, OAK)
	for x in range(2, 31, 3):
		for y in range(14, 32, 3):
			v.set_voxel(x, y, 2, INK)
	v.fill_box(6, 18, 3, 7, 27, 4, HONEY)
	v.fill_box(3, 27, 3, 10, 29, 4, ICE)
	v.fill_box(3, 27, 3, 4, 29, 4, STEEL)
	v.fill_box(14, 18, 3, 15, 27, 4, ICE)
	v.fill_box(12, 26, 3, 17, 29, 4, ICE)
	v.clear_box(14, 28, 3, 15, 29, 4)
	for x in [21, 26]:
		v.fill_box(x, 20, 3, x, 26, 3, ICE)
		v.fill_box(x-1, 25, 3, x+1, 29, 4, GOLD if x == 21 else CORAL)
	v.fill_box(16, 13, 6, 29, 18, 13, CORAL)
	v.fill_box(16, 16, 6, 29, 16, 13, INK)
	v.fill_box(21, 15, 13, 24, 17, 13, GOLD)
	v.fill_box(20, 19, 9, 25, 20, 10, INK)
	v.clear_box(21, 19, 9, 24, 19, 10)


static func _whale(v: VoxelMeshBuilder) -> void:
	# Blue whale above a ripple plinth, facing left with a lifted fluke.
	v.fill_box(0, 0, 1, 31, 1, 14, OAK)
	v.fill_box(1, 2, 2, 30, 9, 13, CREAM)
	v.fill_box(10, 4, 14, 21, 7, 14, GOLD)
	v.fill_box(12, 5, 14, 19, 6, 14, OAK)
	v.fill_box(0, 10, 1, 31, 11, 14, HONEY)
	v.fill_box(2, 12, 2, 29, 12, 13, SKY)
	for i in 5:
		v.fill_box(3+i*5, 12, 11-i%2, 5+i*5, 12, 11-i%2, ICE)


static func _statue(v:VoxelMeshBuilder) -> void:
	v.fill_box(12, 13, 6, 14, 15, 8, GOLD)
	v.fill_box(4, 16, 4, 18, 23, 11, BLUE)
	v.fill_box(2, 17, 5, 20, 22, 10, BLUE)
	v.fill_box(6, 24, 5, 16, 24, 10, SKY)
	v.fill_box(4, 16, 4, 18, 17, 11, MILK)
	v.fill_box(2, 17, 5, 3, 18, 10, MILK)
	v.fill_box(6, 15, 5, 16, 15, 10, ICE)
	for z in [4, 11]:
		v.fill_box(6, 19, z, 7, 20, z, INK)
		v.set_voxel(6, 20, z, MILK)
		v.fill_box(9, 18, z, 10, 18, z, CORAL)
		v.fill_box(13, 17, z, 17, 19, z, SKY)
		v.fill_box(16, 16, z, 18, 18, z+(-2 if z == 4 else 2), SKY)
	v.fill_box(20, 18, 6, 24, 21, 9, BLUE)
	v.fill_box(24, 20, 6, 26, 23, 9, BLUE)
	v.fill_box(23, 24, 3, 27, 25, 12, BLUE)
	for z in [1, 11]:
		v.fill_box(25, 25, z, 29, 26, z+3, SKY)
	v.fill_box(10, 25, 7, 11, 28, 8, SKY)
	for x in [7, 12]:
		v.fill_box(x, 28, 7, x+2, 29, 8, ICE)
		v.set_voxel(6 if x == 7 else 15, 27, 8, SKY)


static func _wardrobe(v: VoxelMeshBuilder) -> void:
	_feet(v, 1)
	v.fill_box(1, 2, 1, 30, 30, 11, OAK)
	v.fill_box(0, 31, 0, 31, 32, 14, MAPLE)
	for x in [2, 16]:
		v.fill_box(x, 3, 12, x+12, 6, 13, HONEY)
		v.fill_box(x+4, 5, 14, x+8, 5, 14, CREAM)
		v.fill_box(x, 8, 12, x+12, 29, 13, MAPLE)
		v.fill_box(x+1, 9, 13, x+11, 28, 13, BLUE)
		for y in [11, 25]:
			v.fill_box(x+3, y, 13, x+9, y, 13, SKY)
		var handle: int = x+10 if x == 2 else x+2
		v.fill_box(handle, 16, 14, handle, 20, 14, GOLD)
	# Crescent and star inlaid in the two doors.
	v.fill_box(5, 17, 13, 10, 21, 13, CREAM)
	v.fill_box(6, 16, 13, 10, 22, 13, CREAM)
	v.fill_box(8, 17, 13, 10, 21, 13, BLUE)
	v.fill_box(21, 19, 13, 25, 19, 13, CREAM)
	v.fill_box(23, 17, 13, 23, 21, 13, CREAM)
	v.fill_box(22, 18, 13, 24, 20, 13, GOLD)


static func _fridge(v: VoxelMeshBuilder, state: Dictionary) -> void:
	v.fill_box(2, 0, 2, 13, 1, 12, INK)
	v.fill_box(1, 2, 1, 14, 28, 12, SEA)
	v.fill_box(1, 20, 13, 14, 28, 13, MINT)
	v.fill_box(2, 29, 2, 13, 29, 12, MINT)
	v.fill_box(3, 21, 14, 4, 25, 14, CREAM)
	# Ice-box magnets double as a compact indicator for boxed meals.
	var kitchen: Dictionary = state.get("kitchen", {})
	var boxes := int(kitchen.get("boxes", 0))
	if kitchen.get("guest_box", false):
		# The visitor's container has a separate mint lid and yellow clasp.
		v.fill_box(4, 30, 4, 11, 32, 10, CREAM)
		v.fill_box(3, 33, 3, 12, 33, 11, JADE)
		v.fill_box(6, 32, 11, 9, 33, 11, GOLD)
	v.fill_box(6, 21, 14, 13, 27, 14, JADE)
	for i in 12:
		var x := 6 + i%4*2
		var y := 26 - int(i/4)*2
		v.fill_box(x, y, 14, x+1, y, 14, CORAL if i < boxes else SEA)
		v.set_voxel(x, y+1, 14, CREAM if i < boxes else JADE)
	# A recessed rolling door clears the aisle even while fully open.
	var opened := bool(state.get("active", false))
	var stock: Dictionary = kitchen.get("stock", {})
	var palette := preload("res://scripts/voxel/kitchen_voxels.gd").PALETTE
	var kinds := palette.keys()
	v.fill_box(1, 2, 13, 14, 18, 13, MINT)
	v.clear_box(2, 4, 8, 13, 17, 13)
	v.fill_box(2, 4, 7, 13, 17, 7, ICE if opened else INK)
	for i in palette.size():
		var food: String = kinds[i]
		var n := int(stock.get(food, 0))
		var x := 2 + (i%4)*3
		var y := 4 + int(i/4)*5
		if i%4 == 0:
			v.fill_box(2, y, 8, 13, y, 12, MILK if opened else ICE)
		if n > 0:
			var color: Color = palette[food]
			v.fill_box(x, y+1, 10, x+1, y+n, 12, color if opened else color.darkened(.12))
			v.set_voxel(x, y+n, 12, color.lightened(.25))
	if opened:
		v.fill_box(2, 18, 14, 13, 18, 14, CREAM)
		v.fill_box(3, 17, 9, 12, 17, 9, MILK, true)
	else:
		for x in [2, 13]:
			v.fill_box(x, 4, 13, x, 17, 13, MINT)
		v.fill_box(2, 4, 13, 13, 5, 13, MINT)
		v.fill_box(4, 4, 14, 11, 4, 14, CREAM)
		v.fill_box(3, 16, 13, 4, 16, 13, ICE)
		v.fill_box(4, 17, 13, 5, 17, 13, ICE)


static func _linen(v: VoxelMeshBuilder) -> void:
	for x in [1, 13]:
		v.fill_box(x, 0, 2, x+1, 28, 3, OAK)
		v.fill_box(x, 0, 2, x+1, 1, 13, OAK)
	for y in [2, 9, 28]:
		v.fill_box(1, y, 2, 14, y, 12, MAPLE)
	for i in 3:
		v.fill_box(3, 3+i*2, 4, 12, 4+i*2, 11, [SKY, CREAM, MINT][i])
	v.fill_box(1, 25, 4, 14, 25, 7, HONEY)
	for x in [2, 8]:
		v.fill_box(x, 14, 8, x+4, 26, 8, CORAL if x == 2 else SEA)
		v.fill_box(x, 26, 6, x+4, 26, 8, CORAL if x == 2 else SEA)
		for y in [15, 17, 24]:
			v.fill_box(x, y, 8, x+4, y, 8, CREAM)
	for x in [3, 8]:
		v.fill_box(x, 29, 4, x+3, 32, 11, CREAM)
		v.fill_box(x+1, 30, 11, x+2, 31, 11, ICE)
