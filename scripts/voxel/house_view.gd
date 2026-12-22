extends Node3D
## All rendering is relative to the occupied room. Nothing here grants access
## to a remote item, moves the resident or changes the saved room graph.
const Neighbors := preload("res://scripts/voxel/house_neighbors.gd")
const Shell := preload("res://scripts/voxel/connected_shell.gd")
const ROOMS := Neighbors.ROOMS
const FOLLOW := "@follow"
const FULL_YAW := 23.0
const FULL_PITCH := -52.0

var neighbors := Neighbors.new()
var shell: Shell
var active := false
var origin := Vector3.ZERO
var _architecture := {}
var _structure: Array = []
var _bounds := AABB()
var _corners := PackedVector3Array()
var _timer := 0.0


func _ready() -> void:
	neighbors.name = "OtherRooms"
	add_child(neighbors)


func _clear() -> void:
	if shell != null:
		shell.hide()
		shell.queue_free()
		shell = null
	_structure.clear()
	_corners.clear()
	origin = Vector3.ZERO
	position = Vector3.ZERO
	active = false
	hide()


func changed(delta: float) -> bool:
	_timer -= delta
	if _timer > 0.0:
		return false
	_timer = 2.0
	return neighbors.has_changes()


func sync(rid: String, layout: Dictionary, live: bool, force := false) -> bool:
	if not live or layout.get("home_suite") != 1:
		neighbors.clear()
		_clear()
		return false
	# Keep watching a malformed or missing neighbor so a repaired suite
	# reconnects without reloading the active room or interrupting an action.
	if not neighbors.sync(rid, layout, force) or not neighbors.origins.has(rid):
		_clear()
		return false
	active = true
	origin = neighbors.origins[rid]
	position = -origin
	# Avoid rebuilding the entire house for each threshold, canvas stroke or light change.
	var structure := []
	for key in ROOMS:
		var room: Dictionary = neighbors.layouts[key]
		var footprints := []
		for item in room.items:
			footprints.append([item.get("type"), item.get("grid"), item.get("footprint"), item.get("rotation")])
		structure.append([neighbors.origins[key], room.grid_size, room.get("doorways", []), footprints])
	if structure != _structure or force:
		_structure = structure.duplicate(true)
		if shell != null:
			shell.hide()
			shell.queue_free()
		shell = Shell.new()
		shell.name = "HouseShell"
		add_child(shell)
		shell.build(neighbors.layouts, neighbors.origins, _architecture)
		_corners.clear()
		for key in ROOMS:
			var box := room_box(key)
			_bounds = box if _corners.is_empty() else _bounds.merge(box)
			for i in 8:
				_corners.append(box.get_endpoint(i))
	show()
	_timer = 2.0
	return true


# Repaint only the shell. Keep the current cut, elevation, neighbors and live room.
func set_architecture(styles: Dictionary) -> void:
	if _architecture == styles:
		return
	_architecture = styles.duplicate(true)
	if active and shell != null:
		shell.build(neighbors.layouts, neighbors.origins, _architecture)


func room_box(rid: String) -> AABB:
	var size: Array = neighbors.layouts[rid].grid_size
	var base: Vector3 = neighbors.origins[rid]
	return AABB(base - Vector3(0.15, 0.5, 0.15), Vector3(size[0]+0.3, 3.4, size[1]+0.3))


func center() -> Vector3:
	return _bounds.get_center() - origin


func floor_at(ray_origin: Vector3, direction: Vector3) -> String:
	# Test the floor mathematically so distant rooms never need physics bodies.
	var hit = Plane(Vector3.UP, 0.0).intersects_ray(ray_origin + origin, direction)
	if active and hit != null:
		for rid in ROOMS:
			var corner: Vector3 = neighbors.origins[rid]
			var size: Array = neighbors.layouts[rid].grid_size
			var floor_rect := Rect2(corner.x, corner.z, size[0], size[1])
			if floor_rect.has_point(Vector2(hit.x, hit.z)):
				return rid
	return ""


func rectangles() -> PackedVector4Array:
	var result := PackedVector4Array()
	for key in ROOMS:
		var box := room_box(key)
		var mid := box.get_center() - origin
		result.append(Vector4(mid.x, mid.z, box.size.x/2, box.size.z/2))
	return result


func views() -> Array[Dictionary]:
	var items: Array[Dictionary] = [{"item_id":FOLLOW, "title":"跟随矿泉水    F"}]
	for key in ROOMS:
		var room: Dictionary = neighbors.layouts[key]
		var title := str(room.get("room_name", key))
		if key == "bathroom" and title == "卫生间":
			title = "洗浴间"
		items.append({"item_id":"@room/" + key, "room_id":key, "title":title})
	if shell != null and shell.entry != null:
		items.append({"item_id":"@entry","title":"玄关 · 入户门    G"})
	return items


func fit(yaw: float, pitch: float, aspect: float, fov: float, rid := "") -> float:
	# Work backwards from the actual horizontal and vertical perspective limits.
	# Project each room independently so empty corners of the plan do not waste space.
	var inverse := Basis.from_euler(Vector3(deg_to_rad(pitch), deg_to_rad(yaw), 0)).inverse()
	var vertical := tan(deg_to_rad(fov/2.0)) * 0.89
	var horizontal := vertical * maxf(0.15, aspect)
	var box := _bounds if rid.is_empty() else room_box(rid)
	var distance := 12.0
	for i in (_corners.size() if rid.is_empty() else 8):
		var pt := _corners[i] if rid.is_empty() else box.get_endpoint(i)
		var local := inverse * (pt - box.get_center())
		distance = maxf(distance, local.z + maxf(absf(local.x)/horizontal, absf(local.y)/vertical))
	return distance


func cutaway(camera: Camera3D, target: Vector3, overview: bool) -> void:
	if active:
		shell.update_cutaway(camera.global_position + origin, target + origin, overview)
