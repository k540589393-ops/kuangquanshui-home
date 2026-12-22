class_name RoomGridPathfinder
extends RefCounted

## Dynamic A* grid pathfinder built from room_layout.json.
## Automatically adapts whenever Kuangquanshui moves, adds, or removes furniture.

var astar: AStarGrid2D = AStarGrid2D.new()
var grid_w: int = 10
var grid_d: int = 10


func rebuild_from_layout(layout: Dictionary) -> void:
	var gs: Array = layout.get("grid_size", [10, 10])
	grid_w = int(gs[0])
	grid_d = int(gs[1])

	astar = AStarGrid2D.new()
	astar.region = Rect2i(0, 0, grid_w, grid_d)
	astar.cell_size = Vector2(1.0, 1.0)
	astar.diagonal_mode = AStarGrid2D.DIAGONAL_MODE_ONLY_IF_NO_OBSTACLES
	astar.update()

	var items: Array = layout.get("items", [])
	for item_data in items:
		if not (item_data is Dictionary):
			continue
		if bool(item_data.get("walkable", false)):
			continue
		var item_type: String = str(item_data.get("type", ""))
		# Wall-mounted items do not block floor tiles except their thin edge
		if item_type == "window" or item_type == "photo_wall":
			continue
		var g: Array = item_data.get("grid", [0, 0])
		var fp: Array = item_data.get("footprint", [1, 1])
		var gx: float = float(g[0])
		var gz: float = float(g[1])
		var fw: float = float(fp[0])
		var fd: float = float(fp[1])
		var lx0: float = 0.0
		var lx1: float = fw
		var lz0: float = 0.0
		var lz1: float = fd
		var vox = item_data.get("voxels", [])
		if vox is Array and not (vox as Array).is_empty():
			var has_v := false
			var min_vx := 0.0
			var max_vx := 0.0
			var min_vz := 0.0
			var max_vz := 0.0
			for v in vox:
				if v is Array and (v as Array).size() >= 3:
					var vx := float(v[0])
					var vz := float(v[2])
					if not has_v:
						min_vx = vx; max_vx = vx; min_vz = vz; max_vz = vz; has_v = true
					else:
						min_vx = minf(min_vx, vx); max_vx = maxf(max_vx, vx)
						min_vz = minf(min_vz, vz); max_vz = maxf(max_vz, vz)
			if has_v:
				lx0 = minf(lx0, min_vx * 0.1)
				lx1 = maxf(lx1, (max_vx + 1.0) * 0.1)
				lz0 = minf(lz0, min_vz * 0.1)
				lz1 = maxf(lz1, (max_vz + 1.0) * 0.1)
		var rot_deg: float = float(item_data.get("rotation", 0))
		var cx: float = gx + fw * 0.5
		var cz: float = gz + fd * 0.5
		var px: float = fw * 0.5
		var pz: float = fd * 0.5
		var rad: float = deg_to_rad(rot_deg)
		var cos_r: float = cos(rad)
		var sin_r: float = sin(rad)
		var corners: Array = [[lx0, lz0], [lx1, lz0], [lx0, lz1], [lx1, lz1]]
		var min_x: float = 1e9
		var max_x: float = -1e9
		var min_z: float = 1e9
		var max_z: float = -1e9
		for corner in corners:
			var dx: float = float(corner[0]) - px
			var dz: float = float(corner[1]) - pz
			var wx: float = cx + dx * cos_r + dz * sin_r
			var wz: float = cz - dx * sin_r + dz * cos_r
			min_x = minf(min_x, wx); max_x = maxf(max_x, wx)
			min_z = minf(min_z, wz); max_z = maxf(max_z, wz)
		var x0: int = maxi(0, int(floor(min_x + 0.000001)))
		var x1: int = mini(grid_w, int(ceil(max_x - 0.000001)))
		var z0: int = maxi(0, int(floor(min_z + 0.000001)))
		var z1: int = mini(grid_d, int(ceil(max_z - 0.000001)))
		# Exact rotated OBB test per cell center so 220-deg rotated 1x1 items (e.g. sunny_cat at [6,5])
		# never turn all 8 orthogonal neighbors into solid walls, while 90-deg benches & offset voxels remain exact!
		var marked_any := false
		for x in range(x0, x1):
			for z in range(z0, z1):
				var wdx: float = (float(x) + 0.5) - cx
				var wdz: float = (float(z) + 0.5) - cz
				# Inverse Godot Y-rotation: lx = px + wdx*cos - wdz*sin, lz = pz + wdx*sin + wdz*cos
				var local_x: float = px + wdx * cos_r - wdz * sin_r
				var local_z: float = pz + wdx * sin_r + wdz * cos_r
				if local_x >= lx0 - 0.02 and local_x <= lx1 + 0.02 and local_z >= lz0 - 0.02 and local_z <= lz1 + 0.02:
					astar.set_point_solid(Vector2i(x, z), true)
					marked_any = true
		if not marked_any:
			var c_cell := Vector2i(int(floor(cx)), int(floor(cz)))
			if c_cell.x >= 0 and c_cell.x < grid_w and c_cell.y >= 0 and c_cell.y < grid_d:
				astar.set_point_solid(c_cell, true)


func is_walkable(cell: Vector2i) -> bool:
	if cell.x < 0 or cell.x >= grid_w or cell.y < 0 or cell.y >= grid_d:
		return false
	return not astar.is_point_solid(cell)


func find_nearest_walkable(cell: Vector2i) -> Vector2i:
	var clamped := Vector2i(clampi(cell.x, 0, grid_w - 1), clampi(cell.y, 0, grid_d - 1))
	if is_walkable(clamped):
		return clamped
	for radius in range(1, maxi(grid_w, grid_d)):
		for dx in range(-radius, radius + 1):
			for dz in range(-radius, radius + 1):
				var candidate := clamped + Vector2i(dx, dz)
				if is_walkable(candidate):
					return candidate
	return Vector2i(grid_w / 2, grid_d / 2)


func get_world_path(from_world: Vector3, to_cell: Vector2i) -> Array[Vector3]:
	var start_cell := find_nearest_walkable(Vector2i(int(floor(from_world.x)), int(floor(from_world.z))))
	var goal_cell := find_nearest_walkable(to_cell)
	var id_path: Array[Vector2i] = astar.get_id_path(start_cell, goal_cell)
	var result: Array[Vector3] = []
	for cell in id_path:
		result.append(Vector3(float(cell.x) + 0.5, 0.0, float(cell.y) + 0.5))
	return result


func pick_random_walkable_cell() -> Vector2i:
	var candidates: Array[Vector2i] = []
	for x in range(grid_w):
		for z in range(grid_d):
			var c := Vector2i(x, z)
			if is_walkable(c):
				candidates.append(c)
	if candidates.is_empty():
		return Vector2i(5, 5)
	return candidates[randi() % candidates.size()]


func find_cross_room_route(world_index: Dictionary, start_room: String, goal_room: String) -> Dictionary:
	## Graph BFS across rooms via bidirectional doors & stairs in world_index["connections"].
	if start_room == goal_room:
		return {"ok": true, "rooms": [start_room], "connections": []}
	var rooms: Dictionary = world_index.get("rooms", {})
	if not rooms.has(start_room) or not rooms.has(goal_room):
		return {"ok": false, "error": "unknown_room"}
	var adj: Dictionary = {}
	for conn in world_index.get("connections", []):
		if not (conn is Dictionary):
			continue
		var a := str(conn.get("from_room", ""))
		var b := str(conn.get("to_room", ""))
		if not adj.has(a):
			adj[a] = []
		adj[a].append({"to": b, "conn": conn})
		if bool(conn.get("bidirectional", true)):
			if not adj.has(b):
				adj[b] = []
			adj[b].append({"to": a, "conn": conn})
	var queue: Array = [{"room": start_room, "rooms": [start_room], "conns": []}]
	var visited := {start_room: true}
	while not queue.is_empty():
		var cur: Dictionary = queue.pop_front()
		var r: String = cur["room"]
		if r == goal_room:
			return {"ok": true, "rooms": cur["rooms"], "connections": cur["conns"]}
		for edge in adj.get(r, []):
			var nxt: String = edge["to"]
			if not visited.has(nxt):
				visited[nxt] = true
				var nr: Array = cur["rooms"].duplicate()
				nr.append(nxt)
				var nc: Array = cur["conns"].duplicate()
				nc.append(edge["conn"])
				queue.append({"room": nxt, "rooms": nr, "conns": nc})
	return {"ok": false, "error": "no_cross_room_path"}
