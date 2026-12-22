extends Node3D
## Read-only furniture views of the original suite. The active RoomBuilder alone
## owns physics, scripts, observations, interactions and changing object state.

const ROOMS := ["study", "library", "studio", "gallery", "main_room", "workshop",
		"bedroom", "kitchen", "bathroom"]
const SIDES := {"west": Vector2i.LEFT, "east": Vector2i.RIGHT,
		"north": Vector2i.UP, "south": Vector2i.DOWN}
const BUILT_INS := ["computer", "bookshelf", "diary", "easel", "storage_box", "photo_wall",
		"bed", "window", "rug", "souvenir_shelf", "potted_plant", "giant_fish_tank", "sunny_cat", "custom"]
const INDEX := "world_index.json"

var layouts := {}
var origins := {}
var _views := {}
var _style := ""
var _watched := ""
var _stamps := []
var _kitchen_parts := {}
var _furnishings := {}


func _file_name(rid: String) -> String:
	return "room_layout.json" if rid == "main_room" else "rooms/" + rid + ".json"


func _data_dir() -> DirAccess:
	var project := DirAccess.open("res://")
	if project == null or project.is_link("data"):
		return null
	var data := DirAccess.open("res://data")
	if data == null or data.is_link("rooms"):
		return null
	return data


func _files(data: DirAccess, rid: String) -> Array:
	# DataBridge handles the current layout. No file contents are read here.
	var stamps := []
	if data == null:
		return stamps
	var paths := [INDEX]
	for other in ROOMS:
		if other != rid:
			paths.append(_file_name(other))
	var second := int(Time.get_unix_time_from_system())
	for path in paths:
		if data.is_link(path) or not data.file_exists(path):
			stamps.append(null)
			continue
		var full_path := data.get_current_dir().path_join(path)
		var stamp := FileAccess.get_modified_time(full_path)
		# One extra check at the second boundary catches rapid same-size edits.
		stamps.append([stamp, FileAccess.get_size(full_path), stamp == second])
	return stamps


func has_changes() -> bool:
	return not _watched.is_empty() and _stamps != _files(_data_dir(), _watched)


func _read(data: DirAccess, path: String) -> Dictionary:
	if data == null or data.is_link(path):
		return {}
	var file := FileAccess.open(data.get_current_dir().path_join(path), FileAccess.READ)
	var doc := JSON.new()
	if file == null or doc.parse(file.get_as_text()) != OK or not doc.data is Dictionary:
		return {}
	return doc.data


func _whole(array, n: int) -> bool:
	if not array is Array or array.size() != n:
		return false
	for value in array:
		if not (value is int or value is float) or not is_finite(value) or value != floorf(value):
			return false
	return true


func _valid_items(items) -> bool:
	if not items is Array:
		return false
	var ids := {}
	for item in items:
		if not item is Dictionary or not item.get("id") is String or item.id.is_empty() or ids.has(item.id):
			return false
		ids[item.id] = true
		var fp = item.get("footprint", [1, 1])
		if not _whole(item.get("grid"), 2) or not _whole(fp, 2) or fp.min() < 1:
			return false
		for key in ["rotation", "painting_progress", "book_count", "photo_count"]:
			if item.has(key) and (not (item[key] is int or item[key] is float) or not is_finite(item[key])):
				return false
		if not item.get("voxels", []) is Array:
			return false
		for voxel in item.get("voxels", []):
			if (not voxel is Array or voxel.size() < 4 or not _whole(voxel.slice(0, 3), 3)
					or not voxel[3] is String or not Color.html_is_valid(voxel[3])):
				return false
	return true


func _valid_doors(world: Dictionary, rooms: Dictionary, rects: Dictionary) -> bool:
	# Reconcile each physical opening with the two local sills. Numeric values
	# read from Godot JSON are floats, so validate before converting to cells.
	var endpoints := {}
	for rid in ROOMS:
		var layout: Dictionary = rooms[rid]
		var bounds: Rect2i = rects[rid]
		var nav := RoomGridPathfinder.new()
		nav.rebuild_from_layout(layout)
		var sides := {}
		endpoints[rid] = {}
		for door in layout.doorways:
			if not door is Dictionary or not SIDES.has(door.get("side")) or not _whole(door.get("cell"), 2):
				return false
			var other = door.get("room_id")
			if not rooms.has(other) or endpoints[rid].has(other) or sides.has(door.side):
				return false
			var cell := Vector2i(door.cell[0], door.cell[1])
			var pos := bounds.position + cell
			var adjacent: Vector2i = pos + SIDES[door.side]
			if not nav.is_walkable(cell) or not rects[other].has_point(adjacent):
				return false
			sides[door.side] = true
			endpoints[rid][other] = [cell, pos, adjacent]
	var seen := {}
	var total := 0
	for edge in world.connections:
		if not edge is Dictionary:
			return false
		var a = edge.get("from_room")
		var b = edge.get("to_room")
		if not world.rooms.has(a) or not world.rooms.has(b):
			return false
		if not rooms.has(a) or not rooms.has(b):
			continue # Separate extensions keep their ordinary room loading path.
		if (edge.get("kind") != "door" or edge.get("bidirectional") != true or edge.get("width") != 1
				or not _whole(edge.get("from_cell"), 2) or not _whole(edge.get("to_cell"), 2)
				or not endpoints[a].has(b) or not endpoints[b].has(a) or seen.has([a, b])):
			return false
		var start: Array = endpoints[a][b]
		var end: Array = endpoints[b][a]
		if (start[0] != Vector2i(edge.from_cell[0], edge.from_cell[1])
				or end[0] != Vector2i(edge.to_cell[0], edge.to_cell[1])
				or start[1] != end[2] or start[2] != end[1]):
			return false
		seen[[a, b]] = true
		seen[[b, a]] = true
		total += 1
	if total != 12:
		return false
	var reachable := ["main_room"]
	var index := 0
	while index < reachable.size():
		var rid: String = reachable[index]
		for other in endpoints[rid]:
			if not seen.has([rid, other]):
				return false
			if other not in reachable:
				reachable.append(other)
		index += 1
	return reachable.size() == ROOMS.size()


func _collect(data: DirAccess, world: Dictionary, active_id: String, current: Dictionary) -> bool:
	if (world.get("home_suite") != 1 or world.get("active_room_id") != active_id
			or world.get("active_floor") != 0 or not world.get("rooms") is Dictionary
			or not world.get("connections") is Array):
		return false
	var next := {}
	var positions := {}
	var rects := {}
	for rid in ROOMS:
		var meta = world.rooms.get(rid)
		var path := _file_name(rid)
		if (not meta is Dictionary or meta.get("room_id") != rid or meta.get("layout_file") != path
				or meta.get("origin_source") != "home_suite" or meta.get("floor") != 0
				or not _whole(meta.get("world_origin"), 3) or meta.world_origin[1] != 0):
			return false
		var layout := current.duplicate(true) if rid == active_id else _read(data, path)
		var size = layout.get("grid_size")
		if (layout.get("home_suite") != 1 or layout.get("room_id") != rid
				or not layout.get("room_name") is String or not _whole(size, 2)
				or size != meta.get("grid_size") or size.min() < 4 or size.max() > 14
				or not layout.get("doorways") is Array or not _valid_items(layout.get("items"))):
			return false
		var o: Array = meta.world_origin
		var bounds := Rect2i(o[0], o[2], size[0], size[1])
		for prior in rects.values():
			if bounds.intersects(prior):
				return false
		rects[rid] = bounds
		next[rid] = layout
		positions[rid] = Vector3(o[0], 0, o[2])
	if not _valid_doors(world, next, rects):
		return false
	layouts = next
	origins = positions
	return true


func set_furnishings(styles: Dictionary) -> void:
	var previous := _furnishings
	_furnishings = styles.duplicate(true)
	for rid in _views:
		var style: Dictionary = _furnishings.get(rid, {})
		if previous.get(rid, {}) == style:
			continue
		for wrapper in _views[rid].get_children():
			var item: Dictionary = layouts[rid].items[wrapper.get_meta("item_index")]
			var state := {"active": false}
			if wrapper.has_meta("kitchen_kind"):
				state.kitchen = _kitchen_parts.get(wrapper.get_meta("kitchen_kind"), {})
			VoxelFurnitureLibrary.refinish(wrapper.get_child(0), item, state, style)


func set_kitchen_view(view: Dictionary) -> void:
	var previous := _kitchen_parts
	_kitchen_parts = VoxelFurnitureLibrary.KitchenVoxels.parts(view)
	if previous == _kitchen_parts:
		return
	# Refresh only changed built-ins. Keep the room, transforms, user work
	# and all neighboring meshes intact, even if this view is hidden.
	for rid in _views:
		for wrapper in _views[rid].get_children():
			var kind: String = wrapper.get_meta("kitchen_kind", "")
			if kind.is_empty() or previous.get(kind) == _kitchen_parts.get(kind):
				continue
			var mesh := VoxelFurnitureLibrary.build_item({"type": kind},
				{"active": false, "kitchen": _kitchen_parts.get(kind, {})}, _furnishings.get(rid, {}))
			_replace_model(wrapper, mesh)


func _replace_model(wrapper: Node3D, model: Node3D) -> void:
	# Child zero is the model. The lamp, prints and other live attachments
	# must remain siblings, not become the next replacement target.
	var old: Node3D = wrapper.get_child(0)
	model.position = old.position
	wrapper.remove_child(old)
	old.queue_free()
	wrapper.add_child(model)
	wrapper.move_child(model, 0)


func _furnish(rid: String) -> Node3D:
	var view := Node3D.new()
	view.name = "View_" + rid
	view.process_mode = Node.PROCESS_MODE_DISABLED
	for index in layouts[rid].items.size():
		var item: Dictionary = layouts[rid].items[index]
		var kind := str(item.get("type", ""))
		var geometry: Dictionary = item
		if kind == "world_module" and not item.get("voxels", []).is_empty():
			# Only the saved geometry is portable. Never open the module or its assets.
			geometry = {"type": "custom", "voxels": item.voxels}
		elif (kind not in BUILT_INS and kind not in VoxelFurnitureLibrary.SuiteFurniture.KINDS
				and not VoxelFurnitureLibrary.Amenities.POSES.has(kind)):
			continue # No fallback objects, retired fixtures, behavior scripts or external assets.
		var fp = item.get("footprint", [1, 1])
		var pivot := Vector3(fp[0], 0, fp[1]) * 0.5
		var wrapper := Node3D.new()
		wrapper.set_meta("item_index", index)
		wrapper.name = "Item_" + item.id.validate_node_name()
		wrapper.position = Vector3(item.grid[0], 0, item.grid[1]) + pivot
		wrapper.rotation_degrees.y = float(item.get("rotation", 0))
		var state := {"active": false}
		if kind in VoxelFurnitureLibrary.KitchenVoxels.KINDS:
			wrapper.set_meta("kitchen_kind", kind)
			state["kitchen"] = _kitchen_parts.get(kind, {})
		var mesh := VoxelFurnitureLibrary.build_item(geometry, state, _furnishings.get(rid, {}))
		mesh.position -= pivot
		wrapper.add_child(mesh)
		view.add_child(wrapper)
	add_child(view)
	return view


func _restyle(rid: String) -> void:
	# Do not replace kitchen parts, suite furniture, custom works or their
	# runtime attachments when switching between classic and upgraded.
	for wrapper in _views[rid].get_children():
		var item: Dictionary = layouts[rid].items[wrapper.get_meta("item_index")]
		if not VoxelFurnitureLibrary.uses_global_style(item.get("type", "")):
			continue
		var model := VoxelFurnitureLibrary.build_item(item, {"active":false}, _furnishings.get(rid, {}))
		_replace_model(wrapper, model)


func _discard(rid: String) -> void:
	var view: Node3D = _views[rid]
	remove_child(view)
	view.queue_free()
	_views.erase(rid)


func clear() -> void:
	for rid in _views.keys():
		_discard(rid)
	layouts = {}
	origins = {}
	_watched = ""
	_stamps = []


func sync(active_id: String, active_layout: Dictionary, force: bool = false) -> bool:
	if active_id not in ROOMS or active_layout.get("home_suite") != 1:
		clear()
		return false
	var data := _data_dir()
	var stamps := _files(data, active_id)
	var world := _read(data, INDEX)
	if (world.get("active_room_id") in ROOMS and world.active_room_id != active_id
			and _watched == active_id and layouts.has(active_id)):
		# A door transaction can publish the index before the active renderer has
		# received its matching layout. Never switch rooms from the watcher.
		return true
	var previous := layouts
	if not _collect(data, world, active_id, active_layout):
		clear()
		_watched = active_id
		_stamps = stamps
		return false
	_watched = active_id
	_stamps = stamps
	for rid in ROOMS:
		if _views.has(rid):
			if force or previous[rid].items != layouts[rid].items:
				_discard(rid)
			elif _style != VoxelFurnitureLibrary.visual_style:
				_restyle(rid)
		if rid != active_id and not _views.has(rid):
			_views[rid] = _furnish(rid)
		if _views.has(rid):
			_views[rid].position = origins[rid]
			_views[rid].visible = rid != active_id
	_style = VoxelFurnitureLibrary.visual_style
	return true
