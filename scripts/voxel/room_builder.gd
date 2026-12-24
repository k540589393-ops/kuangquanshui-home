class_name RoomBuilder
extends Node3D

## Builds and dynamically updates the 3D voxel room from a declarative layout Dictionary.
## Supports live per-item mesh updates (e.g. easel painting progress, screen glow, sky color)
## and clickable 3D hitboxes for inspecting real-world bindings.

signal item_clicked(item_id: String)

var current_layout: Dictionary = {}
var use_connected_shell := false
const SuiteShell := preload("res://scripts/voxel/suite_shell.gd")
const ZoneFloor := preload("res://scripts/voxel/zone_floor.gd")
const Veranda := preload("res://scripts/voxel/veranda.gd")
var module_errors: Dictionary = {}
var grid_w: int = 10
var grid_d: int = 10
var active_room_id: String = "main_room"
var active_floor: int = 0
var _floor_nodes: Dictionary = {} # floor_index -> Node3D for cutaway toggling


func set_visible_floor(floor_idx: int) -> void:
	## Floor cutaway: hide upper floors above floor_idx while preserving all room state & timers!
	active_floor = floor_idx
	for f_key in _floor_nodes.keys():
		var fn: Node3D = _floor_nodes[f_key]
		if fn != null:
			fn.visible = (int(f_key) <= active_floor)

var _shell_node: Node3D = null
var _items_container: Node3D = null
var _item_nodes: Dictionary = {}      # item_id -> Node3D (wrapper)
var _item_configs: Dictionary = {}    # item_id -> Dictionary
var _item_states: Dictionary = {}     # item_id -> Dictionary
var _highlight_mesh: MeshInstance3D = null
var _cat_breath_time: float = 0.0
var _cat_pet_active: bool = false
var cat_life_enabled := false
const CatRig := preload("res://scripts/voxel/cat_rig.gd")
var _cat_sleepy_ignore: bool = false
var _cat_state_elapsed: float = 0.0
var _env_objects: Dictionary = {} # object_id -> independent living/stateful object state
var _env_last_observed: Dictionary = {} # object_id -> last state actually observed by character
var _room_environments := {}
var _environment_room := ""
var _kitchen_parts := {}
var _furnishings := {}


func _ready() -> void:
	_items_container = Node3D.new()
	_items_container.name = "Items"
	add_child(_items_container)


func _new_cat_state(object_id: String) -> Dictionary:
	return {
		"object_id": object_id,
		"kind": "living_companion",
		"alertness": "dozing",
		"receptivity": "calm",
		"comfort": 0.6,
		"last_effect": "none",
		"state_version": 1,
		"last_state_change_reason": "initial",
		"last_state_changed_at": Time.get_datetime_string_from_system(),
		"nearby_custom_items": [],
	}


func _init_environment_objects() -> void:
	# Leave companions and observations in their own room while away.
	if _environment_room != active_room_id:
		if _cat_pet_active:
			set_cat_pet_reaction(false) # A doorway always ends physical contact.
		if not _environment_room.is_empty():
			_room_environments[_environment_room] = [_env_objects, _env_last_observed, _cat_state_elapsed]
		_environment_room = active_room_id
		var cached: Array = _room_environments.get(active_room_id, [{}, {}, 0.0])
		_env_objects = cached[0]
		_env_last_observed = cached[1]
		_cat_state_elapsed = cached[2]
	var prev_env := _env_objects.duplicate(true)
	_env_objects.clear()
	var custom_items: Array = []
	for iid in _item_configs.keys():
		var cfg: Dictionary = _item_configs[iid]
		if str(cfg.get("type", "")) == "custom":
			custom_items.append(cfg)

	for iid in _item_configs.keys():
		var cfg: Dictionary = _item_configs[iid]
		var itype := str(cfg.get("type", ""))
		if iid == "sunny_cat" or itype == "sunny_cat":
			var st: Dictionary = prev_env.get(iid, _new_cat_state(iid)).duplicate(true)
			_env_objects[iid] = st
			_recompute_cat_environment_influences(iid, custom_items)
		elif itype == "custom" and cfg.get("observable_state") is Dictionary:
			var declared: Dictionary = (cfg["observable_state"] as Dictionary).duplicate(true)
			var st_c: Dictionary = prev_env.get(iid, {
				"object_id": iid,
				"kind": "custom_stateful",
				"state_version": 1,
				"last_effect": "none",
				"last_state_change_reason": "initial",
				"last_state_changed_at": Time.get_datetime_string_from_system(),
			}).duplicate(true)
			for k in declared.keys():
				if not st_c.has(k):
					st_c[k] = declared[k]
			_env_objects[iid] = st_c


func _recompute_cat_environment_influences(cat_id: String, custom_items: Array) -> void:
	if not _env_objects.has(cat_id) or not _item_configs.has(cat_id):
		return
	var cat_cfg: Dictionary = _item_configs[cat_id]
	var cg: Array = cat_cfg.get("grid", [0, 0])
	var cat_v := Vector2(float(cg[0]), float(cg[1]))
	var near_ids: Array = []
	var comfort_bonus: float = 0.0
	for c_cfg in custom_items:
		var cid := str(c_cfg.get("id", ""))
		if cid.is_empty() or cid == cat_id:
			continue
		var g: Array = c_cfg.get("grid", [0, 0])
		var d := cat_v.distance_to(Vector2(float(g[0]), float(g[1])))
		if d <= 2.25:
			near_ids.append(cid)
			comfort_bonus += 0.15
	near_ids.sort()
	var st: Dictionary = _env_objects[cat_id]
	var prev_near: Array = st.get("nearby_custom_items", [])
	var new_comfort := clampf(0.6 + comfort_bonus, 0.0, 1.0)
	if prev_near != near_ids or absf(float(st.get("comfort", 0.6)) - new_comfort) > 0.001:
		st["nearby_custom_items"] = near_ids
		st["comfort"] = snappedf(new_comfort, 0.01)
		st["state_version"] = int(st.get("state_version", 1)) + 1
		st["last_state_change_reason"] = "nearby_custom_object" if not near_ids.is_empty() else "nearby_custom_removed"
		st["last_state_changed_at"] = Time.get_datetime_string_from_system()
		_env_objects[cat_id] = st


func set_environment_object_state(object_id: String, patch: Dictionary, reason: String = "state_update") -> Dictionary:
	if not _env_objects.has(object_id):
		return {}
	return _patch_environment(_env_objects[object_id], patch, reason)


func _patch_environment(st: Dictionary, patch: Dictionary, reason: String) -> Dictionary:
	var changed := false
	for k in patch.keys():
		if st.get(k) != patch[k]:
			st[k] = patch[k]
			changed = true
	if changed:
		st["state_version"] = int(st.get("state_version", 1)) + 1
		st["last_state_change_reason"] = reason
		st["last_state_changed_at"] = Time.get_datetime_string_from_system()
	return st.duplicate(true)


func advance_environment_time(seconds: float) -> void:
	if seconds <= 0.0 or not _env_objects.has("sunny_cat"):
		return
	_cat_state_elapsed = _advance_cat(_env_objects.sunny_cat, _cat_state_elapsed + seconds, _cat_pet_active)


func cat_elapsed() -> float:
	return _cat_state_elapsed if active_room_id == "main_room" else _room_environments.main_room[2]


func restore_cat_cycle(phase: String, elapsed: float) -> void:
	var st := cat_cycle(0.0)
	if st.is_empty() or st.last_effect != "none" or cat_elapsed() > 0.1 or _cat_pet_active:
		return
	st.alertness = phase
	st.receptivity = {"sleeping":"resting_ignore", "dozing":"calm", "awake":"receptive"}[phase]
	if active_room_id == "main_room":
		_cat_state_elapsed = elapsed
	else:
		_room_environments.main_room[2] = elapsed


func cat_cycle(seconds: float) -> Dictionary:
	# The visible neighbor and the interactive room share one environmental clock.
	if active_room_id == "main_room":
		advance_environment_time(seconds)
		return _env_objects.get("sunny_cat", {})
	if not _room_environments.has("main_room"):
		_room_environments["main_room"] = [{}, {}, 0.0]
	var cached: Array = _room_environments.main_room
	if not cached[0].has("sunny_cat"):
		cached[0].sunny_cat = _new_cat_state("sunny_cat")
	cached[2] = _advance_cat(cached[0].sunny_cat, cached[2] + seconds, false)
	return cached[0].sunny_cat


func _advance_cat(st: Dictionary, elapsed: float, held: bool) -> float:
	# Natural independent circadian rhythm (~240s per phase): dozing -> sleeping -> awake -> dozing
	while elapsed >= 240.0:
		elapsed -= 240.0
		if held:
			continue
		var cur := str(st.get("alertness", "dozing"))
		var nxt_alert := "sleeping"
		var nxt_rec := "resting_ignore"
		if cur == "sleeping":
			nxt_alert = "awake"
			nxt_rec = "receptive"
		elif cur == "awake":
			nxt_alert = "dozing"
			nxt_rec = "calm"
		_patch_environment(st, {
			"alertness": nxt_alert,
			"receptivity": nxt_rec,
			"last_effect": "natural_rhythm_" + nxt_alert,
		}, "time_cycle")
	return elapsed


func get_environment_object_raw_state(object_id: String) -> Dictionary:
	if _env_objects.has(object_id):
		return (_env_objects[object_id] as Dictionary).duplicate(true)
	return {}


func get_object_observation(object_id: String, character_pos: Vector3, current_item_id: String = "") -> Dictionary:
	if not _item_configs.has(object_id):
		return {"object_id": object_id, "visibility": "unknown", "has_state_sensor": false, "state": "unknown"}
	if not _env_objects.has(object_id):
		return {"object_id": object_id, "visibility": "unknown", "has_state_sensor": false, "state": "unknown"}
	var center := get_item_world_center(object_id)
	if object_id == "sunny_cat" and cat_mesh() != null:
		center = cat_mesh().get_node("Tabby").global_position
	var dist_xz := Vector2(center.x - character_pos.x, center.z - character_pos.z).length()
	var is_visible := (current_item_id == object_id and object_id != "sunny_cat") or (dist_xz <= 3.2)
	if is_visible:
		var live_st: Dictionary = (_env_objects[object_id] as Dictionary).duplicate(true)
		_env_last_observed[object_id] = {
			"state": live_st.duplicate(true),
			"observed_at": Time.get_datetime_string_from_system(),
		}
		return {
			"object_id": object_id,
			"visibility": "observed",
			"observed_now": true,
			"has_state_sensor": true,
			"distance_cells": snappedf(dist_xz, 0.1),
			"state": live_st,
		}
	var cached: Dictionary = _env_last_observed.get(object_id, {})
	return {
		"object_id": object_id,
		"visibility": "unobserved",
		"observed_now": false,
		"has_state_sensor": true,
		"live_state_hidden": true,
		"distance_cells": snappedf(dist_xz, 0.1),
		"state": "unobserved",
		"last_observed_state": cached.get("state", {}) if not cached.is_empty() else {},
		"last_observed_at": str(cached.get("observed_at", "")),
	}


func get_environment_observations(character_pos: Vector3, current_item_id: String = "") -> Dictionary:
	var out: Dictionary = {}
	for oid in _env_objects.keys():
		out[oid] = get_object_observation(oid, character_pos, current_item_id)
	return out


func set_cat_pet_reaction(active: bool, sleepy_ignore: bool = false) -> void:
	_cat_pet_active = active
	if not _env_objects.has("sunny_cat"):
		_cat_sleepy_ignore = sleepy_ignore
		return
	var st: Dictionary = _env_objects["sunny_cat"]
	var is_deep_sleep := str(st.get("alertness", "")) == "sleeping" or str(st.get("receptivity", "")) == "resting_ignore"
	if active:
		if is_deep_sleep or sleepy_ignore:
			_cat_sleepy_ignore = true
			set_environment_object_state("sunny_cat", {
				"last_effect": "cat_remained_asleep",
			}, "pet_ignored_deep_sleep")
		else:
			_cat_sleepy_ignore = false
			set_environment_object_state("sunny_cat", {
				"alertness": "awake",
				"receptivity": "purring",
				"last_effect": "cat_purred_and_nuzzled",
			}, "real_contact_pet")
	else:
		_cat_sleepy_ignore = is_deep_sleep
		if str(st.get("receptivity", "")) == "purring":
			set_environment_object_state("sunny_cat", {
				"receptivity": "receptive",
			}, "pet_ended")


func cat_mesh() -> Node3D:
	if not _item_nodes.has("sunny_cat"):
		return null
	return _item_nodes.sunny_cat.get_node_or_null("MeshPivot/SunnyCat")


func _process(delta: float) -> void:
	# Standalone room previews keep the original rhythm. Main ticks CatLife only when live.
	if cat_life_enabled:
		return
	advance_environment_time(delta)
	var mesh := cat_mesh()
	if mesh != null:
		_cat_breath_time += delta
		var state: Dictionary = _env_objects.get("sunny_cat", {})
		var mode: String = {"sleeping":"sleep", "dozing":"doze"}.get(state.get("alertness"), "idle")
		CatRig.pose(mesh, "purr" if state.get("receptivity") == "purring" else mode, _cat_breath_time, 0.0, 0.0)


func _refresh_shell() -> void:
	var theme_name: String = str(current_layout.get("theme", "cozy_wood"))
	if _shell_node != null:
		remove_child(_shell_node)
		_shell_node.queue_free()
		_shell_node = null
	if use_connected_shell:
		return
	if current_layout.get("home_suite") == 1:
		_shell_node = SuiteShell.build(current_layout, grid_w, grid_d)
		add_child(_shell_node)
		return
	_shell_node = VoxelFurnitureLibrary.build_room_shell(grid_w, grid_d, theme_name, current_layout.get("items", []))
	if VoxelFurnitureLibrary.visual_style == "upgraded" and theme_name == "cozy_wood":
		_shell_node.add_child(ZoneFloor.build(grid_w, grid_d, current_layout.get("items", [])))
		_shell_node.add_child(Veranda.build(grid_w, grid_d, current_layout.get("items", [])))
	add_child(_shell_node)


func refresh_visuals() -> void:
	# Keep all layout, collider, environment, action and user module state in place.
	_refresh_shell()
	for item_id in _item_configs:
		if VoxelFurnitureLibrary.uses_global_style(_item_configs[item_id].get("type", "")):
			update_item_state(item_id, {})


func build_from_layout(layout: Dictionary, preserved_states: Dictionary = {}) -> void:
	# Only a same-room refresh supplies preserved state. A doorway, a changed
	# custom module or a snapshot must always get independent scene nodes.
	var retained := {}
	if (not preserved_states.is_empty() and _environment_room==active_room_id
			and current_layout.get("room_id")==active_room_id and layout.get("room_id")==active_room_id):
		for it in layout.get("items",[]):
			if not it is Dictionary or it.get("type") in ["world_module","toilet"]:continue
			var id:String=it.get("id","")
			if (not id.is_empty() and preserved_states.has(id) and _item_configs.get(id)==it
					and _item_states.get(id)==preserved_states[id] and is_instance_valid(_item_nodes.get(id))
					and not _item_nodes[id].is_queued_for_deletion()):
				retained[_item_nodes[id]]=id
	current_layout = layout.duplicate(true)
	module_errors.clear()
	var gs: Array = layout.get("grid_size", [10, 10])
	grid_w = int(gs[0])
	grid_d = int(gs[1])
	_refresh_shell()

	_item_nodes.clear()
	for child in _items_container.get_children():
		if retained.has(child):
			_item_nodes[retained[child]]=child
			continue
		_items_container.remove_child(child)
		child.queue_free()
	_item_configs.clear()
	_item_states.clear()

	# Spawn all items
	var items: Array = layout.get("items", [])
	for item_data in items:
		if not (item_data is Dictionary):
			continue
		# Keep the raw layout and navigation footprint of legacy saves for
		# consistent readback, without spawning a mesh or accepting actions.
		if item_data.get("type") == "toilet":
			continue
		var item_id: String = str(item_data.get("id", "item_" + str(_item_nodes.size())))
		_item_configs[item_id] = item_data
		var state: Dictionary = preserved_states.get(item_id, {})
		_item_states[item_id] = state
		if not _item_nodes.has(item_id):
			_spawn_item(item_id, item_data, state)
	_init_environment_objects()


func _finish() -> Dictionary:
	return _furnishings.get(current_layout.get("room_id", active_room_id), {})


func set_furnishings(styles: Dictionary) -> void:
	var previous := _finish()
	_furnishings = styles.duplicate(true)
	var style := _finish()
	if previous == style:
		return
	for id in _item_nodes:
		var config: Dictionary = _item_configs[id]
		var pivot: Node3D = _item_nodes[id].get_node("MeshPivot")
		VoxelFurnitureLibrary.refinish(pivot.get_child(0), config, _visual_state(config, _item_states[id]), style)


func set_kitchen_view(view: Dictionary) -> void:
	var previous := _kitchen_parts
	_kitchen_parts = VoxelFurnitureLibrary.KitchenVoxels.parts(view)
	if previous == _kitchen_parts:
		return
	for item_id in _item_configs:
		var kind: String = _item_configs[item_id].get("type", "")
		if previous.get(kind) != _kitchen_parts.get(kind):
			update_item_state(item_id, {})


func _visual_state(item: Dictionary, state: Dictionary) -> Dictionary:
	# Layouts, snapshots and gameplay state must not retain today's meal.
	var kind: String = item.get("type", "")
	if _kitchen_parts.has(kind):
		return {"active": state.get("active", false), "kitchen": _kitchen_parts[kind]}
	return state


func _spawn_item(item_id: String, item_data: Dictionary, state: Dictionary) -> void:
	var wrapper := Node3D.new()
	wrapper.name = "Item_" + item_id

	var grid_arr: Array = item_data.get("grid", [0, 0])
	var fp_arr: Array = item_data.get("footprint", [1, 1])
	var gx: float = float(grid_arr[0])
	var gz: float = float(grid_arr[1])
	var fw: float = float(fp_arr[0])
	var fd: float = float(fp_arr[1])
	var rot_deg: float = float(item_data.get("rotation", 0))

	# Place wrapper at center of its footprint so rotation pivots cleanly in-place
	wrapper.position = Vector3(gx + fw * 0.5, 0.0, gz + fd * 0.5)
	wrapper.rotation_degrees.y = rot_deg

	# Mesh pivot shifted so (0..fw, 0..fd) centers at wrapper origin
	var mesh_pivot := Node3D.new()
	mesh_pivot.name = "MeshPivot"
	mesh_pivot.position = Vector3(-fw * 0.5, 0.0, -fd * 0.5)
	var item_type: String = str(item_data.get("type", ""))
	var voxel_node: Node3D
	if item_type == "world_module":
		voxel_node = _build_world_module_node(item_data, fw, fd)
	else:
		voxel_node = VoxelFurnitureLibrary.build_item(item_data, _visual_state(item_data, state), _finish())
	mesh_pivot.add_child(voxel_node)
	wrapper.add_child(mesh_pivot)

	# Clickable StaticBody3D collider for raycast inspection
	var body := StaticBody3D.new()
	body.name = "ClickCollider"
	body.set_meta("item_id", item_id)
	var col_shape := CollisionShape3D.new()
	var box := BoxShape3D.new()
	var box_h: float = 0.15 if item_type == "rug" else 1.8
	box.size = Vector3(maxf(fw, 0.6), box_h, maxf(fd, 0.6))
	col_shape.shape = box
	col_shape.position = Vector3(0.0, box_h * 0.5, 0.0)
	if item_type=="photo_wall":
		box.size=Vector3(0.2,2.45,fd)
		col_shape.position=Vector3(0.1-fw*0.5,1.225,0.0)
	body.add_child(col_shape)
	wrapper.add_child(body)

	_items_container.add_child(wrapper)
	_item_nodes[item_id] = wrapper


func update_item_state(item_id: String, state_patch: Dictionary) -> void:
	if not _item_nodes.has(item_id) or not _item_configs.has(item_id):
		return
	var state: Dictionary = _item_states.get(item_id, {})
	for k in state_patch.keys():
		state[k] = state_patch[k]
	_item_states[item_id] = state
	if item_id == "sunny_cat" and cat_mesh() != null:
		return # Keep the articulated mesh in place across interaction highlights.

	var wrapper: Node3D = _item_nodes[item_id]
	var mesh_pivot: Node3D = wrapper.get_node_or_null("MeshPivot")
	if mesh_pivot == null:
		return
	var offset:=easel_height(item_id)
	for child in mesh_pivot.get_children():
		# The new SunnyCat must keep its exact name while the old node is queued.
		mesh_pivot.remove_child(child)
		child.queue_free()
	var voxel_node := VoxelFurnitureLibrary.build_item(_item_configs[item_id], _visual_state(_item_configs[item_id], state), _finish())
	mesh_pivot.add_child(voxel_node)
	if offset!=0: preload("canvas_surface.gd").shift(voxel_node,offset)
	if wrapper.has_node("SelectedFrames") and voxel_node.has_node("HousePhotos"):
		voxel_node.get_node("HousePhotos").hide()


func get_item_config(item_id: String) -> Dictionary:
	return _item_configs.get(item_id, {})


func get_item_state(item_id: String) -> Dictionary:
	return _item_states.get(item_id, {})


func get_all_item_ids() -> Array:
	return _item_configs.keys()


func easel_height(id:String) -> float:
	var node:Node=_item_nodes.get(id)
	if not node: return 0.0
	var base:=node.get_node_or_null("MeshPivot/Easel")
	return float(base.get_meta("paper_offset",0.0)) if base else 0.0


func get_item_interact_cell(item_id: String) -> Vector2i:
	if not _item_configs.has(item_id):
		return Vector2i(5, 5)
	var cfg: Dictionary = _item_configs[item_id]
	if cfg.has("interact_cell"):
		var ic: Array = cfg["interact_cell"]
		return Vector2i(int(ic[0]), int(ic[1]))
	var g: Array = cfg.get("grid", [5, 5])
	return Vector2i(int(g[0]), int(g[1]))


func get_item_world_center(item_id: String) -> Vector3:
	if _item_nodes.has(item_id):
		return (_item_nodes[item_id] as Node3D).global_position
	return Vector3(5.0, 0.0, 5.0)


func get_item_interaction_point(item_id: String, point_name: String = "default", extra: Dictionary = {}) -> Dictionary:
	## Resolves a furniture item's local interaction point into world-space position & outward normal.
	## Automatically respects MeshPivot offset, arbitrary rotation (e.g. easel 270°, cat 220°),
	## live furniture movement, mesh rebuilds, and custom-declared `interact_points`.
	if not _item_nodes.has(item_id) or not _item_configs.has(item_id):
		return {"ok": false, "position": Vector3(5.0, 0.8, 5.0), "normal": Vector3.FORWARD}
	var wrapper: Node3D = _item_nodes[item_id]
	var mesh_pivot: Node3D = wrapper.get_node_or_null("MeshPivot")
	var basis_xform: Transform3D = mesh_pivot.global_transform if mesh_pivot != null else wrapper.global_transform
	var cfg: Dictionary = _item_configs[item_id]
	var item_type: String = str(cfg.get("type", ""))
	var vs: float = VoxelFurnitureLibrary.VOXEL_SIZE
	var local_pos := Vector3(0.5, 0.75, 0.5)
	var local_normal := Vector3(0.0, 0.0, 1.0)

	# 1. Custom furniture / self-made world_module declared interact_points take priority
	var custom_pts = cfg.get("interact_points", {})
	if custom_pts is Dictionary and custom_pts.has(point_name) and custom_pts[point_name] is Array and custom_pts[point_name].size() >= 3:
		var arr: Array = custom_pts[point_name]
		local_pos = Vector3(float(arr[0]), float(arr[1]), float(arr[2]))
	else:
		match item_type:
			"stove":
				local_pos = Vector3(1.32,0.98,0.82) if point_name == "board" else Vector3(0.50,1.07,0.84)
			"fridge":
				local_pos = Vector3(0.50,0.79,0.93)
			"kitchen_sink", "washbasin":
				local_pos = Vector3(0.50,0.91,0.82)
			"dining_table":
				local_pos = Vector3(0.50,0.95,0.73)
			"easel":
				if point_name == "canvas_cell":
					var pixels = get_item_state(item_id).get("pixel_grid", cfg.get("pixel_grid", []))
					var has_pixels:bool = pixels is Array and not pixels.is_empty() and pixels[0] is Array and not pixels[0].is_empty()
					var w:int=pixels[0].size() if has_pixels else 8
					var h:int=pixels.size() if has_pixels else 8
					var step := 8.0 / maxi(w,h)
					var col := clampf(float(extra.get("col",(w-1)*.5)),0.,w-1)
					var row := clampf(float(extra.get("row",(h-1)*.5)),0.,h-1)
					local_pos = Vector3(5.+(col+.5-w*.5)*step, 11.-(row+.5-h*.5)*step, 8.05) * vs
				else:
					local_pos = Vector3(5.0 * vs, 11.0 * vs, 8.05 * vs)
				if point_name=="height_latch": local_pos=Vector3(.825,.665,.92)
				local_pos.y+=easel_height(item_id)
				local_normal = Vector3(0.0, 0.0, 1.0)
			"sunny_cat":
				var cat := cat_mesh()
				if cat == null:
					return {"ok": false}
				if point_name in ["dish", "wand"]:
					var prop: Node3D = cat.get_node("CatCushion/Dish" if point_name == "dish" else "CatCushion/Wand")
					return {"ok": true, "position": prop.to_global(Vector3.UP * (0.1 if point_name == "dish" else 0.0)), "normal": Vector3.UP}
				var head := point_name == "pet_head"
				var part: Node3D = cat.get_node("CatHead" if head else "CatBody")
				var surface := Vector3(0.0, 5.95, 0.0) if head else Vector3(-1.0, 11.0, 0.0)
				return {"ok": true, "position": part.to_global(surface * CatRig.VS), "normal": Vector3.UP}
			"computer":
				if point_name == "mouse":
					local_pos = Vector3(1.6 if VoxelFurnitureLibrary.visual_style=="classic" else 1.475, .90, .70)
				elif point_name == "screen":
					local_pos = Vector3(1.,1.35,.40) if VoxelFurnitureLibrary.visual_style=="classic" else Vector3(1.,1.325,.60)
				else:
					# Exact keyboard center in _build_computer: AABB(0.6..1.4, 0.8..0.9, 0.6..0.8)
					local_pos = Vector3(1., .90, .70)
				local_normal = Vector3(0.0, 0.0, 1.0)
			"bookshelf":
				local_pos = Vector3(7.5 * vs, 11.0 * vs, 6.5 * vs)
			"diary":
				local_pos = Vector3(5.0 * vs, 7.8 * vs, 5.0 * vs)
			"window":
				local_pos = Vector3(10.0 * vs, 13.5 * vs, 2.0 * vs)
			"storage_box":
				local_pos = Vector3(7.5 * vs, 5.5 * vs, 6.0 * vs)
			"souvenir_shelf":
				local_pos = Vector3(5.0 * vs, 10.5 * vs, 5.0 * vs)
			"photo_wall":
				local_pos = Vector3(10.0 * vs, 14.0 * vs, 2.0 * vs)
			_:
				var fp: Array = cfg.get("footprint", [1, 1])
				local_pos = Vector3(float(fp[0]) * 0.5, 0.78, float(fp[1]) * 0.5)

	var world_pos: Vector3 = basis_xform * local_pos
	var world_normal: Vector3 = (basis_xform.basis * local_normal).normalized()
	return {
		"ok": true,
		"item_id": item_id,
		"point_name": point_name,
		"position": world_pos,
		"normal": world_normal,
	}


func get_room_center() -> Vector3:
	return Vector3(float(grid_w) * 0.5, 0.6, float(grid_d) * 0.5)


func _build_world_module_node(item_data: Dictionary, fw: float, fd: float) -> Node3D:
	var root_node := Node3D.new()
	root_node.name = "WorldModuleRoot"
	root_node.position = Vector3(fw * 0.5, 0.0, fd * 0.5)
	var mod: Dictionary = item_data.get("module", {})
	var mesh_targets: Array[MeshInstance3D] = []

	var iid := str(item_data.get("id", ""))
	if item_data.has("voxels"):
		var geometry := VoxelFurnitureLibrary.build_item({"type": "custom", "voxels": item_data["voxels"]})
		geometry.position = -root_node.position
		root_node.add_child(geometry)
		for child in geometry.get_children():
			if child is MeshInstance3D and child.mesh != null:
				mesh_targets.append(child)

	# 1. Load GLB model if present
	var glb_path: String = str(mod.get("glb_path", ""))
	if glb_path != "" and FileAccess.file_exists(glb_path):
		var doc := GLTFDocument.new()
		var gltf_state := GLTFState.new()
		if doc.append_from_file(glb_path, gltf_state) == OK:
			var glb_scene: Node = doc.generate_scene(gltf_state)
			if glb_scene != null:
				root_node.add_child(glb_scene)
				var stack: Array[Node] = [glb_scene]
				while stack.size() > 0:
					var n: Node = stack.pop_back()
					if n is MeshInstance3D and n.mesh != null:
						mesh_targets.append(n)
					for c in n.get_children():
						stack.append(c)

	# 2. Fallback display mesh for shader-only or script-only world modules
	if mesh_targets.is_empty() and (glb_path != "" or item_data.has("voxels")):
		module_errors[iid] = "geometry_unavailable"
		return root_node
	if mesh_targets.is_empty():
		var mi := MeshInstance3D.new()
		var sm := SphereMesh.new()
		sm.radius = minf(fw, fd) * 0.32
		sm.height = sm.radius * 2.0
		mi.mesh = sm
		mi.position = Vector3(0.0, sm.radius + 0.05, 0.0)
		root_node.add_child(mi)
		mesh_targets.append(mi)

	# 3. Apply custom Shader material if present
	var shader_path: String = str(mod.get("shader_path", ""))
	if shader_path != "":
		module_errors[iid] = "shader_unavailable"
	if shader_path != "" and FileAccess.file_exists(shader_path):
		var stxt: String = FileAccess.get_file_as_string(shader_path)
		if stxt.find("shader_type") != -1:
			var sh := Shader.new()
			sh.code = stxt
			var mat := ShaderMaterial.new()
			mat.shader = sh
			for mi in mesh_targets:
				mi.material_override = mat
			module_errors.erase(iid)

	# 4. Attach verified GDScript behavior module if present (sandboxed in dev_lab before deployment)
	var script_path: String = str(mod.get("script_path", ""))
	if script_path != "" and not module_errors.has(iid):
		module_errors[iid] = "behavior_unavailable"
	if script_path != "" and FileAccess.file_exists(script_path):
		var gd_src: String = FileAccess.get_file_as_string(script_path)
		if gd_src.find("OS.execute") == -1 and gd_src.find("FileAccess") == -1 and gd_src.find("DirAccess") == -1:
			var gd := GDScript.new()
			gd.source_code = gd_src
			if gd.reload() == OK:
				var inst = gd.new()
				if inst is Node:
					inst.name = "ModuleBehavior"
					root_node.add_child(inst)
					if module_errors.get(iid) == "behavior_unavailable":
						module_errors.erase(iid)

	return root_node
