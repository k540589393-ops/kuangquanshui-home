extends RefCounted

const Finish := preload("res://scripts/voxel/furniture_finish.gd")

const Food := preload("res://scripts/voxel/kitchen_voxels.gd")

## Kitchen and bathroom fixtures. One unit is 5 cm. Local +Z faces the
## interaction cell. No model, clock, or life-event writes during rendering.
const OAK := Color("#BB7951")
const MAPLE := Color("#E4AA6C")
const PINE := Color("#F3C589")
const CREAM := Color("#FFF6E2")
const CLOUD := Color("#FCFCFA")
const PEARL := Color("#C8E0DF")
const SEA := Color("#3D8C90")
const MINT := Color("#8FD3BF")
const TILE := Color("#A1DADA")
const STEEL := Color("#829EA7")
const INK := Color("#354F62")
const DUSK := Color("#2F687F")
const GOLD := Color("#FFBF42")
const PUMPKIN := Color("#F18342")
const TOMATO := Color("#E85543")
const PEACH := Color("#F69375")
const STEM := Color("#56965A")
const LEAF := Color("#91C853")
const WATER := Color("#6CCCE6")

const POSES := {
	"stove": "cook", "kitchen_sink": "wash_food", "dining_table": "eat",
	"washbasin": "wash_hands", "shower": "shower",
}
const PRIVATE := ["shower"]


static func build(kind: String, state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(0.05)
	var active := bool(state.get("active", false))
	var kitchen: Dictionary = state.get("kitchen", {})
	match kind:
		"stove": _stove(vb, kitchen)
		"kitchen_sink", "washbasin": _basin(vb, active, kind == "washbasin", kitchen)
		"dining_table": _table(vb, active and kitchen.get("eating", false), kitchen.get("guest", {}))
		"shower": _shower(vb, active)
	var result := Finish.new(style).mesh(vb, kind.to_pascal_case())
	if kind == "washbasin":
		for part in result.get_children(): part.scale.z=.405
	if kind == "stove":
		if kitchen.get("basket", false):
			var basket := VoxelMeshBuilder.new(0.05)
			_basket(basket, kitchen.board)
			result.add_child(basket.build_mesh_node("PrepBasket"))
		for place in ["side", "pot_side"]:
			if not kitchen.get(place, "").is_empty():
				var saucer := VoxelMeshBuilder.new(0.05)
				_side_plate(saucer, kitchen[place])
				var piece := saucer.build_mesh_node("SidePlate" if place == "side" else "PotSide")
				if place == "pot_side":
					piece.position = Vector3(-.90, -.05, -.40)
				result.add_child(piece)
	if kind == "dining_table":
		var dishes: Array = kitchen.get("plates", [])
		var guest: Dictionary = kitchen.get("guest", {})
		if not kitchen.get("corner",{}).is_empty():
			var corner := Food.empty_vessel(kitchen.corner)
			corner.name="CornerBowl"
			corner.scale=Vector3.ONE*.68
			corner.position=Vector3(.18,.85,.82)
			result.add_child(corner)
		if not guest.get("used_bowl",{}).is_empty():
			var used := Food.empty_vessel(guest.used_bowl)
			used.name="GuestBowl"
			used.position=Vector3(1.45,.90,.61)
			result.add_child(used)
		for index in dishes.size():
			var dish := Food.plate(dishes[index], index)
			if index == 1 and _has_mat(guest):
				dish.scale = Vector3.ONE * 0.78
				dish.position = Vector3(0.945, 0.85, 0.32)
			result.add_child(dish)
		if not guest.get("plate", {}).is_empty():
			var extra := Food.plate(guest.plate, 1)
			extra.name = "GuestPlate"
			extra.position.y += 0.05
			result.add_child(extra)
	result.set_meta("in_use", active)
	return result


static func _fixture(room: Node, neighbors: Node, kind: String) -> Node3D:
	for id in room.get_all_item_ids():
		if room.get_item_config(id).get("type") == kind:
			return room._item_nodes[id].get_node("MeshPivot").get_child(0)
	for rid in neighbors.layouts:
		var view := neighbors.get_node_or_null("View_"+str(rid))
		if view != null:
			for wrapper in view.get_children():
				if wrapper.get_meta("kitchen_kind", "") == kind:
					return wrapper.get_child(0)
	return null


# Called only for an accepted guest action, after its new meshes are in
# place. Rendering a view, moving rooms or reloading a save never replays it.
static func play_collab(room: Node, neighbors: Node, action: String, slot := 0) -> void:
	var kind: String = {"deliver":"stove", "wash":"kitchen_sink", "split":"stove", "plate":"dining_table"}.get(action, "")
	if kind.is_empty():
		return
	var fixture := _fixture(room, neighbors, kind)
	if fixture == null or not fixture.is_visible_in_tree():
		return
	match action:
		"deliver": _land(fixture.get_node_or_null("PrepBasket"), false)
		"wash": _drip(fixture)
		"split": _land(fixture.get_node_or_null("SidePlate"), false)
		"plate":
			if slot in [0, 1, 2]:
				_land(fixture.get_node_or_null(["Plate1", "Plate2", "GuestPlate"][slot]), true)


static func _land(piece: Node3D, turn: bool) -> void:
	if piece == null or piece.has_meta("landing"):
		return
	piece.set_meta("landing", true)
	var rest := piece.position
	piece.position += Vector3(0.0, 0.17, 0.0 if turn else 0.08)
	# Neighbor views have disabled processing. Bind to the mesh for cleanup
	# while honoring scene pause independently of the view's process mode.
	var motion := piece.create_tween().set_pause_mode(Tween.TWEEN_PAUSE_STOP)
	motion.tween_property(piece, "position", rest, .32).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	if turn:
		var angle := piece.rotation.y
		piece.rotation.y -= .48
		motion.parallel().tween_property(piece, "rotation:y", angle, .32).set_trans(Tween.TRANS_SINE)
	motion.tween_callback(piece.remove_meta.bind("landing"))


static func _drip(sink: Node3D) -> void:
	if sink.has_node("RinseDrops"):
		return
	var v := VoxelMeshBuilder.new(0.025)
	for i in 4:
		var x := 12 + 5*i
		var y := 39 + i%3*2
		v.fill_box(x, y, 29, x+1, y+1, 30, WATER)
		v.set_voxel(x, y+2, 29, CLOUD)
	var drops := v.build_mesh_node("RinseDrops")
	sink.add_child(drops)
	var fall := drops.create_tween().set_pause_mode(Tween.TWEEN_PAUSE_STOP)
	fall.tween_property(drops, "position:y", -.28, .3).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_IN)
	fall.tween_callback(drops.queue_free)


static func _tiles(v: VoxelMeshBuilder, width: int, height: int) -> void:
	v.fill_box(0, 0, 0, width - 1, height, 0, PEARL)
	for i in width / 5:
		for j in height / 5:
			v.fill_box(i*5, j*5, 0, i*5+3, j*5+3, 0, TILE if (i+j)%2 else MINT)
	v.fill_box(0, height, 0, width - 1, height, 1, OAK)


static func _cup(v: VoxelMeshBuilder, x: int, y: int, z: int, glaze: Color, lid: Color) -> void:
	v.fill_box(x, y, z, x+3, y+3, z+3, glaze)
	v.fill_box(x+1, y+3, z+1, x+2, y+3, z+2, lid)
	v.fill_box(x+4, y+1, z+1, x+4, y+2, z+2, glaze)


static func _plant(v: VoxelMeshBuilder, x: int, y: int, z: int) -> void:
	v.fill_box(x-1, y, z-1, x+1, y+2, z+1, PEACH)
	v.fill_box(x-2, y+2, z-2, x+2, y+2, z+2, CREAM)
	v.fill_box(x-1, y+3, z-1, x+1, y+6, z+1, STEM)
	v.fill_box(x-3, y+4, z-1, x-1, y+5, z+1, LEAF)
	v.fill_box(x+1, y+5, z-2, x+2, y+6, z, LEAF)
	v.fill_box(x, y+7, z, x+1, y+7, z+1, LEAF)


static func _basket(v: VoxelMeshBuilder, foods: Array) -> void:
	# Low woven front with a handle folded back, clear of the hanging tools.
	v.fill_box(24, 17, 8, 34, 17, 16, OAK)
	for z in [8, 16]:
		v.fill_box(23, 18, z, 35, 18, z, PINE)
		for x in range(24, 35, 2):
			v.set_voxel(x, 18, z, MAPLE)
	for x in [23, 35]:
		v.fill_box(x, 18, 9, x, 19, 15, PINE)
		v.fill_box(x, 19, 9, x, 21, 9, OAK)
		var bend := 24 if x == 23 else 34
		v.fill_box(bend, 21, 9, bend, 22, 9, MAPLE)
	v.fill_box(25, 22, 9, 33, 22, 9, PINE)
	v.fill_box(27, 22, 9, 31, 22, 9, SEA)
	Food.ingredients(v, foods, 29, 18, 12)


static func _side_plate(v: VoxelMeshBuilder, food: String) -> void:
	for x in range(-2, 3):
		var r := 1 if absi(x) == 2 else 2
		v.fill_box(34+x, 17, 12-r, 34+x, 18, 12+r, SEA)
		if r == 2:
			v.fill_box(34+x, 18, 11, 34+x, 18, 13, CREAM)
	Food.ingredients(v, [food], 34, 19, 12, true)


static func _stove(v: VoxelMeshBuilder, kitchen: Dictionary) -> void:
	_tiles(v, 40, 35)
	# Butcher block, drawers and a glazed oven.
	v.fill_box(1, 0, 1, 38, 13, 17, OAK)
	v.fill_box(0, 14, 0, 39, 15, 19, PINE)
	v.fill_box(1, 2, 18, 19, 13, 18, SEA)
	v.fill_box(3, 3, 18, 17, 9, 18, INK)
	v.fill_box(5, 4, 18, 15, 5, 18, STEEL)
	v.fill_box(4, 10, 19, 16, 10, 19, CREAM)
	for x in [4, 10, 16]:
		v.fill_box(x-1, 12, 19, x, 13, 19, GOLD)
	for y in [2, 6, 10]:
		v.fill_box(21, y, 18, 38, y+2, 18, MINT)
		v.fill_box(27, y+1, 19, 32, y+1, 19, SEA)
	v.fill_box(2, 16, 5, 17, 16, 18, INK)
	var active := bool(kitchen.get("hot", false))
	var method: String = kitchen.get("method", "")
	var pan: bool = method in ["炒", "煎"] or kitchen.get("burnt", false) == true
	var top := 19 if pan else 21
	var cooking := not method.is_empty() and method != "拌"
	var parked_bowl: bool = method == "拌" and kitchen.get("parked", false)
	var food: Array = kitchen.get("foods", [])
	var soup := GOLD
	if "番茄" in food:
		soup = TOMATO.lightened(0.18)
	if "牛奶" in food:
		soup = CLOUD
	# A pan and an enamel stockpot share one hob. An interrupted batch stays
	# visible but loses both steam and the glow of the heating element.
	for i in range(-5, 6):
		var r := 5 if absi(i) < 4 else 3
		v.fill_box(10+i, 17, 12-r, 10+i, 17, 12+r, PUMPKIN.srgb_to_linear() if active else STEEL, active)
		v.fill_box(10+i, 18, 12-r, 10+i, top, 12+r, INK if pan else TOMATO)
		v.fill_box(10+i, top, 12-r, 10+i, top, 12+r, STEEL if pan else CREAM)
		if absi(i) < 5:
			v.fill_box(10+i, top, 13-r, 10+i, top, 11+r, INK if pan else (soup if cooking else PEACH))
	if pan:
		v.fill_box(2, 19, 11, 5, 19, 12, STEEL)
		v.fill_box(0, 19, 11, 3, 20, 12, OAK)
	else:
		v.fill_box(3, 20, 11, 4, 20, 13, INK)
		v.fill_box(16, 20, 11, 17, 20, 13, INK)
	if parked_bowl:
		# No heat. The paused mixing bowl uses the spare hob while the
		# incoming tray occupies the board.
		Food.ingredients(v, food, 10, top+1, 12, true)
	elif cooking:
		Food.ingredients(v, food, 10, top+1, 12, true)
		if method == "煎":
			for i in 3:
				v.fill_box(7+i*3, top, 8, 7+i*3, top, 15, MAPLE)
	elif pan:
		for i in 7:
			v.set_voxel(7+i, top, 10+i%3, Color("#5F342A"))
	else:
		v.fill_box(7, 22, 9, 13, 22, 15, PEACH)
		v.fill_box(9, 23, 11, 11, 23, 13, INK)
	if active:
		for i in 3:
			var x := 7 + i*3
			v.fill_box(x, top+3+i, 11, x, top+4+i, 11, CLOUD)
			v.set_voxel(x+1, top+5+i, 11, CLOUD)
	# Keep mixed dishes on the wooden board without heating the hob.
	v.fill_box(22, 16, 7, 36, 16, 17, MAPLE)
	v.fill_box(20, 16, 11, 21, 16, 13, MAPLE)
	var side: String = kitchen.get("side", "")
	var center := 29 if side.is_empty() else 26
	if method == "拌" and not parked_bowl:
		for i in range(-5, 6):
			var r := 5 if absi(i) < 4 else 3
			v.fill_box(center+i, 17, 12-r, center+i, 19, 12+r, MINT)
			v.fill_box(center+i, 20, 12-r, center+i, 20, 12+r, CREAM)
		Food.ingredients(v, food, center, 21, 12, true)
	elif not kitchen.get("basket", false):
		Food.ingredients(v, kitchen.get("board", []), center, 17, 12, kitchen.get("cut", false), kitchen.get("cleaned", []))
	v.fill_box(1, 30, 1, 19, 32, 11, CREAM)
	v.fill_box(2, 29, 1, 18, 29, 10, SEA)
	v.fill_box(5, 33, 1, 15, 37, 6, MINT)
	v.fill_box(21, 29, 1, 39, 29, 6, OAK)
	for i in 3:
		_cup(v, 22+i*6, 30, 2, [CREAM, GOLD, PEACH][i], OAK)
	for i in 2:
		var x := 23+i*5
		v.fill_box(x, 23, 2, x, 28, 2, INK)
		v.fill_box(x-1, 20, 2, x+1, 23, 2, MAPLE if i else STEEL)
	_plant(v, 35, 16, 4)


static func _basin(v: VoxelMeshBuilder, active: bool, bathroom: bool, kitchen: Dictionary) -> void:
	_tiles(v, 20, 38 if bathroom else 35)
	v.fill_box(1, 0, 1, 18, 13, 17, SEA if bathroom else OAK)
	for x in [1, 10]:
		v.fill_box(x, 2, 18, x+7, 12, 18, PEARL if bathroom else MINT)
		v.fill_box(7 if x==1 else 11, 10, 19, 7 if x==1 else 11, 11, 19, GOLD)
	v.fill_box(0, 14, 1, 19, 15, 19, CREAM)
	v.fill_box(3, 14, 7, 16, 15, 17, PEARL)
	v.clear_box(4, 15, 8, 15, 15, 16)
	v.fill_box(4, 14, 8, 15, 14, 16, WATER if active else STEEL)
	v.fill_box(9, 16, 4, 10, 24, 5, STEEL)
	v.fill_box(9, 23, 5, 10, 24, 14, STEEL)
	v.fill_box(9, 22, 13, 10, 22, 14, INK)
	if active:
		v.fill_box(9, 15, 13, 10, 21, 14, WATER)
		v.fill_box(10, 16, 14, 10, 20, 14, Color("#CDF8FF"))
		for i in 5:
			v.set_voxel(6+i*2, 15+i%2, 14+i%3, CLOUD)
	if bathroom:
		v.fill_box(2, 21, 1, 17, 36, 2, SEA)
		v.fill_box(3, 22, 2, 16, 35, 2, Color("#95CBE3"))
		for k in 7:
			v.fill_box(4+k, 26+k, 2, 5+k, 26+k, 2, CLOUD)
			v.set_voxel(9+k, 24+k, 2, CREAM)
		_cup(v, 1, 16, 2, PEACH, SEA)
		v.fill_box(2, 20, 3, 2, 24, 3, GOLD)
		v.set_voxel(3, 24, 3, CLOUD)
	else:
		v.fill_box(1, 27, 1, 18, 27, 7, OAK)
		_plant(v, 5, 28, 4)
		v.fill_box(11, 28, 2, 16, 31, 6, CREAM)
		v.fill_box(12, 32, 3, 15, 32, 5, MAPLE)
		var foods: Array = kitchen.get("foods", [])
		Food.ingredients(v, foods, 10, 15, 12)
		# One bead for each ingredient still in the sink.
		for i in foods.size():
			var x := 6 + (i % 2) * 8
			var y := 17 + i
			var z := 16 - i
			v.fill_box(x, y, z, x, y+1, z, WATER)
			v.set_voxel(x, y, z+1, Color("#CDF8FF"))
	v.fill_box(15, 16, 2, 17, 19, 5, GOLD)
	v.fill_box(16, 20, 3, 16, 21, 4, CLOUD)
	v.fill_box(14, 21, 3, 16, 21, 4, CLOUD)


static func _has_mat(guest: Dictionary) -> bool:
	return guest.get("seated", false) or guest.get("dirty", false) or not guest.get("plate", {}).is_empty()


static func _table(v: VoxelMeshBuilder, active: bool, guest: Dictionary) -> void:
	for x in [2,35]:
		for z in [2,15]:
			v.fill_box(x, 0, z, x+2, 13, z+2, OAK)
	v.fill_box(0, 13, 1, 39, 14, 19, MAPLE)
	v.fill_box(0, 15, 1, 39, 15, 19, PINE)
	v.fill_box(1, 16, 5, 38, 16, 16, CREAM)
	for x in range(1,38,4):
		v.fill_box(x, 16, 5, x+1, 16, 16, PEACH)
	for z in [6, 11, 15]:
		v.fill_box(1, 16, z, 38, 16, z, Color("#EA9278"))
	for x in [10, 29]:
		v.fill_box(x+6, 17, 11, x+6, 17, 16, STEEL)
		_cup(v, x-4, 16, 1, SEA if x == 10 else PEACH, OAK)
	if _has_mat(guest):
		v.fill_box(23, 17, 6, 37, 17, 18, SEA)
		v.fill_box(24, 17, 7, 36, 17, 17, MINT)
		for x in range(24, 37, 3):
			v.set_voxel(x, 17, 18, CREAM)
		if guest.get("seated",false):
			v.fill_box(35, 18, 9, 35, 18, 15, GOLD)
		if guest.get("dirty",false) and guest.get("used_bowl",{}).is_empty():
			v.fill_box(26, 18, 9, 31, 18, 14, CLOUD)
			v.fill_box(27, 18, 10, 30, 18, 13, PEARL)
			v.set_voxel(28, 19, 11, PUMPKIN)
			v.set_voxel(30, 19, 12, TOMATO)
	else:
		_plant(v, 20, 17, 8)
	if active:
		v.clear_box(16, 17, 11, 16, 17, 16)
		v.fill_box(13, 18, 14, 15, 18, 17, STEEL)


static func _shower(v: VoxelMeshBuilder, active: bool) -> void:
	_tiles(v, 20, 41)
	v.fill_box(0, 0, 0, 19, 1, 19, PEARL)
	v.fill_box(2, 1, 2, 17, 1, 17, WATER if active else STEEL)
	v.fill_box(8, 1, 8, 11, 1, 11, INK)
	v.fill_box(9, 19, 1, 10, 37, 2, STEEL)
	v.fill_box(9, 36, 2, 10, 37, 10, STEEL)
	v.fill_box(6, 35, 7, 13, 35, 12, CLOUD)
	v.fill_box(7, 34, 8, 12, 34, 11, STEEL)
	v.fill_box(7, 18, 1, 12, 20, 3, CREAM)
	v.fill_box(2, 15, 1, 5, 15, 5, SEA)
	for x in [2,4]:
		v.fill_box(x, 16, 2, x+1, 20, 3, GOLD if x == 2 else PEACH)
		v.set_voxel(x, 21, 3, CREAM)
	if active:
		for i in 5:
			for y in range(3+i, 34, 3):
				v.set_voxel(6+i*2, y, 9+i%3, WATER)
	_screen(v, active)


static func _screen(v: VoxelMeshBuilder, active: bool) -> void:
	# The camera can orbit, so the occupied stall is opaque on *every* side.
	for x in [0,19]:
		v.fill_box(x, 1, 0, x, 41, 1, CREAM)
		v.fill_box(x, 1, 18, x, 41, 19, CREAM)
		v.fill_box(x, 40, 0, x, 41, 19, OAK)
		v.fill_box(x, 2, 2, x, 39, 17, TILE if active else PEARL)
		for z in [4, 10, 16]:
			v.fill_box(x, 2, z, x, 39, z, MINT)
	v.fill_box(0, 40, 18, 19, 41, 19, OAK)
	if active:
		v.fill_box(0, 41, 0, 19, 41, 19, CREAM)
	for x in range(1,19):
		if not active and x > 4:
			continue
		var z := 18 if x % 4 < 2 else 19
		v.fill_box(x, 2, 18, x, 39, z, DUSK if z == 18 else MINT)
		for y in [6, 7, 32]:
			v.set_voxel(x, y, z, CREAM)
		v.set_voxel(x, 39, z, GOLD)
	if active:
		v.fill_box(7, 23, 19, 12, 27, 19, CREAM)
		v.fill_box(8, 24, 19, 11, 26, 19, TOMATO)
