extends Node3D
## Visual shell only. Adjoining rooms contribute two faces of one wall.
## Coordinates in this file are relative to the same origin as world_origin.
const Cottage := preload("res://scripts/voxel/cottage.gd")
const Suite := preload("res://scripts/voxel/suite_shell.gd")
const FloorBoards := preload("res://scripts/voxel/zone_floor.gd")
const Finish := preload("res://scripts/voxel/shell_finish.gd")
const HALF := 0.085
const CREAM := Color("#FFF0D3")
const OAK := Color("#DE9D67")
const WOOD := Color("#945942")
const TEAL := Color("#317D79")
const LEAF := Color("#56A668")
const GOLD := Color("#FFCE61")
const WHITE := Color("#FFF9E6")

# Use one quad for a flat board, not thousands of tiny voxels. Keep the same
# face shading and edges as the furniture without a node per tile.
class Blocks:
	var mesh := SurfaceTool.new()
	var count := 0

	func _init() -> void:
		mesh.begin(Mesh.PRIMITIVE_TRIANGLES)

	func box(x: float, y: float, z: float, x2: float, y2: float, z2: float, color: Color, lift := Vector2.ZERO) -> void:
		var corner := Vector3(x, y, z)
		var span := Vector3(x2, y2, z2) - corner
		if span.x <= 0 or span.y <= 0 or span.z <= 0:
			return
		for i in 6:
			var verts: Array = VoxelMeshBuilder.FACE_VERTS[i]
			var shade := float(VoxelMeshBuilder.FACE_SHADE[i])
			var ink := Color(minf(1.0, color.r * shade), minf(1.0, color.g * shade),
					minf(1.0, color.b * shade)).srgb_to_linear()
			var normal := Vector3(VoxelMeshBuilder.DIRS[i])
			if i == 2 or i == 3:
				normal.x = (-lift.y if i == 2 else lift.x) / span.x
			mesh.set_normal(normal.normalized())
			mesh.set_color(ink)
			for v: Vector3 in verts:
				var point := corner + v * span
				if v.x > 0:
					point.y += lift.y if v.y > 0 else lift.x
				mesh.add_vertex(point)
			for j in [0, 3, 2, 0, 2, 1]:
				mesh.add_index(count + j)
			count += 4

	func face(x: float, y: float, z: float, x2: float, y2: float, z2: float, side: int, color: Color, lift := Vector2.ZERO) -> void:
		if side > 0:
			box(x, y, z, x2, y2, z2, color, lift)
		else:
			box(x, y, -z2, x2, y2, -z, color, lift)

	func add_to(parent: Node3D, label: String, material: Material) -> MeshInstance3D:
		var node := MeshInstance3D.new()
		node.name = label
		if count:
			node.mesh = mesh.commit()
			node.material_override = material
		parent.add_child(node)
		return node


var entry: Node3D
var hinge: Node3D
var _leaf: Blocks
var _entry_span := Vector2.ZERO
var _shafts: Array[MeshInstance3D] = []
var _lamps: Array[OmniLight3D] = []
var _night := false
var _night_weight := 0.0
var _fixtures: Array[AABB] = []
var _material := ShaderMaterial.new()
var _walls: Array[Dictionary] = []
var _cut_camera := Vector3.INF
var _cut_target := Vector3.INF
var _cut_overview := false
var _prints := {}
var _finishes := {}


func build(layouts: Dictionary, origins: Dictionary, styles := {}) -> void:
	var visible_walls := {}
	for wall in _walls:
		visible_walls[wall.upper.get_parent().name] = wall.upper.visible
	entry = null
	hinge = null
	_entry_span = Vector2.ZERO
	_lamps.clear()
	_shafts.clear()
	_finishes.clear()
	for child in get_children():
		remove_child(child)
		child.queue_free()
	_cut_camera = Vector3.INF
	_walls.clear()
	_fixtures.clear()
	_material.shader = preload("res://shaders/voxel_sunny_bright.gdshader")
	_material.set_shader_parameter("bevel_brighten", 0.016)
	# Cell keys are (axis, fixed coordinate, increasing coordinate). Local +z
	# faces south on an x run, and west on a run rotated to follow +z.
	var edges := {}
	for rid: String in layouts:
		var layout: Dictionary = layouts[rid]
		var origin: Vector3 = origins[rid]
		var x := roundi(origin.x)
		var z := roundi(origin.z)
		var w := int(layout.grid_size[0])
		var d := int(layout.grid_size[1])
		_finishes[rid] = Finish.new(styles.get(rid, {}), Suite.color_of(rid))
		_floor(rid, layout, origin, w, d)
		for item in layout.items:
			if item.get("type") in ["toilet", "rug"]:
				continue
			var fp: Array = item.get("footprint", [1, 1])
			var size := Vector2(fp[0], fp[1])
			var angle := deg_to_rad(float(item.get("rotation", 0)))
			var bounds := size * absf(cos(angle)) + Vector2(size.y, size.x) * absf(sin(angle))
			var loc := Vector2(item.grid[0], item.grid[1]) + (size - bounds) * 0.5
			_fixtures.append(AABB(origin + Vector3(loc.x, 0, loc.y), Vector3(bounds.x, 3, bounds.y)))
		var doors := {}
		for door in layout.get("doorways", []):
			var along := int(door.cell[0 if door.side in ["north", "south"] else 1])
			doors[Vector2i(_side_index(door.side), along)] = str(door.room_id)
		for side in 4:
			var axis := side / 2
			var fixed: int = [z, z + d, x + w, x][side]
			for i in (w if axis == 0 else d):
				var key := Vector3i(axis, fixed, (x if axis == 0 else z) + i)
				if not edges.has(key):
					edges[key] = ["", "", "", ""]
				edges[key][side % 2] = rid
				edges[key][side % 2 + 2] = doors.get(Vector2i(side, i), "")
	for key: Vector3i in edges:
		var pair: Array = edges[key].slice(0, 2)
		var prev := key - Vector3i.BACK
		if edges.has(prev) and edges[prev].slice(0, 2) == pair:
			continue
		var length := 0
		var gaps: Array[int] = []
		var end := key
		while edges.has(end) and edges[end].slice(0, 2) == pair:
			var e: Array = edges[end]
			if not e[0].is_empty() and not e[1].is_empty() and e[2] == e[1] and e[3] == e[0]:
				gaps.append(length)
			length += 1
			end.z += 1
		var left := -_joint(key, edges, edges.has(prev))
		var right := Vector2.ONE * length + _joint(end, edges, edges.has(end))
		_wall(key, length, pair, gaps, left, right)
		var upper: MeshInstance3D = _walls.back().upper
		upper.visible = visible_walls.get(upper.get_parent().name, true)
	# Keep one framed mosaic in each room, on the best clear wall.
	for rid: String in _prints:
		var pick: Dictionary = _prints[rid]
		var frame := Blocks.new()
		_print(frame, pick.x, pick.side, rid)
		frame.add_to(pick.run.get_node("Upper"), "Print_" + rid, _material)
	_prints.clear()
	_fixtures.clear()


# A through wall owns the joint even when the perpendicular wall is cut down.
# At a corner or four-way crossing, give the x run the shared square.
static func _joint(at: Vector3i, edges: Dictionary, through: bool) -> Vector2:
	var cross := Vector3i(1 - at.x, at.z, at.y)
	var across := edges.has(cross) and edges.has(cross - Vector3i.BACK)
	if through and (not across or at.x == 0):
		return Vector2.ZERO
	if across:
		return Vector2(-HALF, -HALF)
	# Extend the exterior footing (y) up to the outer edge of the slab.
	return Vector2(HALF, HALF) if at.x == 0 else Vector2(-HALF, 0)


static func _side_index(side: String) -> int:
	return ["north", "south", "east", "west"].find(side)


func _floor(rid: String, layout: Dictionary, origin: Vector3, w: int, d: int) -> void:
	var unit := Node3D.new()
	unit.name = "Floor_" + rid
	unit.position = origin
	add_child(unit)
	var finish: Finish = _finishes[rid]
	var tint := finish.accent
	var slab := Blocks.new()
	slab.box(0, -0.45, 0, w, -0.22, d, tint.darkened(0.18))
	slab.box(0, -0.22, 0, w, -0.16, d, finish.trim)
	slab.box(0, -0.16, 0, w, 0, d, CREAM)
	var wet := rid in ["bathroom", "kitchen"]
	if wet and finish.original:
		for x in w * 2:
			for z in d * 2:
				var c := tint.lightened(0.68 if (x + z) % 2 else 0.46)
				slab.box(x * 0.5 + 0.008, 0, z * 0.5 + 0.008, x * 0.5 + 0.492,
						0.009, z * 0.5 + 0.492, c)
	else:
		unit.add_child(FloorBoards.build(w, d, layout.items, finish.floor_spec(wet)))
	slab.add_to(unit, "Foundation", _material)
	if finish.original and rid in ["main_room","gallery","bedroom","studio","library"]:
		var sun := MeshInstance3D.new()
		var patch := PlaneMesh.new()
		patch.size = Vector2(w,d)
		sun.mesh = patch
		sun.position = Vector3(w*.5,.014,d*.5)
		var mat := ShaderMaterial.new()
		mat.shader = preload("res://shaders/cottage_sun.gdshader")
		mat.set_shader_parameter("span",patch.size)
		sun.material_override = mat
		sun.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		sun.visible = _night_weight < 1.0
		mat.set_shader_parameter("daylight", 1.0 - _night_weight)
		unit.add_child(sun)
		_shafts.append(sun)


func _wall(key: Vector3i, length: int, pair: Array, gaps: Array[int], left: Vector2, right: Vector2) -> void:
	var run := Node3D.new()
	run.name = "Wall_%d_%d_%d" % [key.x, key.y, key.z]
	run.position = Vector3(key.z, 0, key.y) if key.x == 0 else Vector3(key.y, 0, key.z)
	run.rotation.y = 0.0 if key.x == 0 else -PI / 2
	add_child(run)
	var below := Blocks.new()
	var above := Blocks.new()
	var outer := 1 if pair[1] == "" else (-1 if pair[0] == "" else 0)
	var exterior: Finish = _finishes[pair[0] if pair[0] != "" else pair[1]]
	var start := left.x
	if outer:
		var base := -HALF if outer > 0 else 0.0
		below.box(left.y, -0.45, base, right.y, -0.22, base + HALF, exterior.accent.darkened(0.18))
		below.box(left.y, -0.22, base, right.y, 0, base + HALF, exterior.trim)
	for opening in gaps:
		_panel(run, below, above, start, opening - HALF, pair, outer, exterior)
		_portal(below, above, opening, pair)
		start = opening + 1.0 + HALF
	_panel(run, below, above, start, right.x, pair, outer, exterior)
	below.add_to(run, "Sill", _material)
	var upper := above.add_to(run, "Upper", _material)
	for child in run.get_children():
		if child is OmniLight3D or child.name == &"CatShelf":
			child.reparent(upper,false)
	if not _entry_span.is_zero_approx():
		var x := _entry_span.x
		var side := int(_entry_span.y)
		entry = Node3D.new()
		entry.name = "EntryDoor"
		upper.add_child(entry)
		entry.position = Vector3(x,1.19,side*.236)
		entry.rotation.y = PI if side < 0 else 0.0
		hinge = Node3D.new()
		upper.add_child(hinge)
		hinge.position = Vector3(x-.60,0,side*.2)
		hinge.set_meta("swing",-side*1.38)
		_leaf.add_to(hinge,"FrontDoor",_material).position = -hinge.position
		_leaf = null
		_light(upper,Vector3(x+.74,1.99,1.06*side),3.32)
		var mat := Blocks.new()
		mat.face(x-.72,.010,.29,x+.72,.028,1.05,side,WOOD)
		mat.face(x-.68,.028,.33,x+.68,.03,1.01,side,CREAM)
		mat.face(x-.63,.03,.38,x+.63,.033,.96,side,TEAL)
		for i in range(-4,5):
			var u := x+i*.12
			mat.face(u-.038,.033,.56,u+.038,.035,.735,side,CREAM if i%2 else GOLD)
		mat.add_to(run,"EntryMat",_material)
		_entry_span = Vector2.ZERO
	_walls.append({"upper":upper, "rooms":pair, "openings":gaps, "outer":outer,
			"start":run.position, "normal":run.transform.basis.z, "length":length})


func _panel(run: Node3D, low: Blocks, high: Blocks, a: float, b: float, pair: Array, outer: int, exterior: Finish) -> void:
	if b <= a:
		return
	if outer and b - a > 2.0 and exterior.base == "sea":
		_planter(low, a + 0.45, -outer)
	for i in 2:
		var finish: Finish = _finishes.get(pair[i], exterior)
		var side := 1 if i == 0 else -1
		finish.panel(low, high, a, b, side)
		if pair[i] != "":
			_decorate(run, high, a, b, side, pair[i], outer != 0)


func _portal(low: Blocks, high: Blocks, x: int, pair: Array) -> void:
	for i in 2:
		var finish: Finish = _finishes[pair[i]]
		var other: Finish = _finishes[pair[1-i]]
		finish.portal(low, high, x, 1 if i == 0 else -1, other.accent)


# Rest the planter on brackets, outside the navigable grid.
func _planter(v: Blocks, x: float, side: int) -> void:
	for dx in [0.12, 0.92]:
		v.face(x+dx, -0.18, HALF, x+dx+0.14, 0.02, 0.35, side, WOOD)
	v.face(x, 0.02, HALF, x+1.2, 0.24, 0.36, side, OAK)
	v.face(x, 0.24, HALF, x+1.2, 0.31, 0.36, side, WHITE)
	for i in 7:
		var p := x + 0.12 + 0.16*i
		var y := 0.38 + 0.04 * (i % 3)
		v.face(p-0.08, 0.31, 0.13, p+0.08, y, 0.33, side, LEAF if i%2 else TEAL)
		if i%2:
			var flower: Color = [Color("#FA806F"), GOLD, WHITE][i%3]
			v.face(p-0.065, y, 0.16, p+0.065, y+0.09, 0.30, side, flower)
			v.face(p-0.035, y+0.09, 0.20, p+0.035, y+0.125, 0.26, side, GOLD)


func _decorate(run: Node3D, high: Blocks, a: float, b: float, side: int, rid: String, outside: bool) -> void:
	# Never put a window behind a tall cabinet, or hang anything over an opening.
	var spans: Array[Vector2] = [Vector2(a+0.18, b-0.18)]
	for box in _fixtures:
		var local: AABB = run.transform.inverse() * box
		if minf(side*local.position.z, side*local.end.z) > 0.38 or maxf(side*local.position.z, side*local.end.z) <= 0:
			continue
		var open: Array[Vector2] = []
		for s in spans:
			if local.position.x - 0.08 > s.x:
				open.append(Vector2(s.x, minf(s.y, local.position.x - 0.08)))
			if local.end.x + 0.08 < s.y:
				open.append(Vector2(maxf(s.x, local.end.x + 0.08), s.y))
		spans = open
	var available := Vector2.ZERO
	for s in spans:
		if s.y - s.x > available.y - available.x:
			available = s
	var width := available.y - available.x
	var x := (available.x + available.y) * 0.5
	var finish: Finish = _finishes[rid]
	# The west exterior of the original photo gallery is the front hall.
	# Use only free wall spans, never cut a hole in a navigable connection.
	if rid == "gallery" and outside and run.transform.basis.z.x * side > .99:
		for span in spans:
			if span.y-span.x >= 1.61:
				x = span.x+.81
				_entry_span = Vector2(x,side)
				_leaf = Blocks.new()
				Cottage.entry(high,side,x,_leaf)
				if span.y-x>1.17:
					Cottage.lantern(high,side,x+.99)
				return
	if finish.original and rid=="main_room" and run.transform.basis.z.z*side>.99 and width>1.05:
		if width >= 2.1 and a < .1:
			var shelf := Blocks.new()
			Cottage.shelf(shelf,side,0)
			var ledge := shelf.add_to(run, "CatShelf", _material)
			ledge.position.x = x
			ledge.scale.x = minf(1.0,width/2.92)
			_light(run,Vector3(x,2.05,1.39*side),4.2)
		else:
			Cottage.lantern(high,side,x)
			_light(run, Vector3(x,1.88,1.12*side), 4.8)
			if width > 2.48:
				Cottage.vine(high,side,x+.82)
				Cottage.vine(high,side,x-.82)
		return
	var window := width > 1.94 and (outside or finish.base in ["lattice", "alcove"])
	if window:
		if finish.base == "sea":
			_window(high, x, side, rid == "bathroom")
			if rid != "bathroom": Cottage.curtains(high,side,x)
		else:
			finish.inset(high, x, side, rid == "bathroom", outside)
	elif finish.base == "barn" and width > 3.3:
		finish.swatches(high, x-1.26, side)
	if width > (4.25 if window else 1.15):
		# Prefer the walls visible from the default southeast camera angle.
		var facing := run.transform.basis.z.dot(Vector3(0.7, 0, 1)) * side
		var score := minf(width, 4.0) + facing * 2.0 - (1.5 if window else 0.0)
		if not _prints.has(rid) or score > _prints[rid].score:
			_prints[rid] = {"score":score, "run":run, "side":side, "x":x + (1.54 if window else 0.0)}
	# Stagger tiny potted vines at the top of long sections.
	if width > 3.1 and finish.base == "sea":
		x = available.x + 0.25
		high.face(x-0.12, 2.30, HALF, x+0.12, 2.52, 0.26, side, WOOD)
		for i in range(-1,2):
			var px := x + 0.09*i
			for n in (4 + i * 2):
				var y := 2.59 - n*0.10
				var shift := 0.02 if n%2 else -0.02
				high.face(px-0.06+shift, y-0.10, 0.26, px+0.06+shift, y, 0.35, side, LEAF if n%2 else TEAL)


func _print(v: Blocks, x: float, side: int, rid: String) -> void:
	var print_rows: Array = Suite.PRINTS.get(rid, Suite.PRINTS.main_room)
	var finish: Finish = _finishes[rid]
	v.face(x-0.50, 1.17, HALF, x+0.50, 2.17, 0.14, side, finish.post)
	v.face(x-0.44, 1.23, 0.14, x+0.44, 2.11, 0.16, side, WHITE)
	v.face(x-0.38, 1.29, 0.16, x+0.38, 2.05, 0.18, side, finish.accent.darkened(0.28))
	for i in print_rows.size():
		for j in print_rows[i].length():
			var dot: String = print_rows[i][j]
			if dot != ".":
				var px: float = x - 0.315 + j*0.07
				var py := 1.915 - i*0.07
				v.face(px, py, 0.18, px+0.07, py+0.07, 0.191, side, GOLD if dot == "+" else WHITE)


func _window(v: Blocks, x: float, side: int, frosted: bool) -> void:
	v.face(x-0.86, 0.91, HALF, x+0.86, 2.32, 0.14, side, WOOD)
	v.face(x-0.79, 0.98, 0.14, x+0.79, 2.25, 0.17, side, CREAM)
	v.face(x-0.74, 1.03, 0.17, x+0.74, 2.20, 0.19, side, Color("#B7E7EC") if frosted else Color("#81D1EE"))
	if not frosted:
		v.face(x-0.74, 1.03, 0.19, x+0.74, 1.31, 0.20, side, Color("#58A9D4"))
		v.face(x+0.30, 1.75, 0.19, x+0.53, 1.98, 0.20, side, GOLD)
		v.face(x-0.57, 1.74, 0.19, x-0.21, 1.81, 0.20, side, WHITE)
		v.face(x-0.50, 1.81, 0.19, x-0.32, 1.88, 0.20, side, WHITE)
	v.face(x-0.035, 1.03, 0.19, x+0.035, 2.20, 0.22, side, CREAM)
	v.face(x-0.74, 1.50, 0.19, x+0.74, 1.55, 0.22, side, CREAM)
	v.face(x-0.93, 0.91, 0.14, x+0.93, 1.02, 0.26, side, OAK)


func _light(parent: Node3D, where: Vector3, radius: float) -> void:
	var lamp := OmniLight3D.new()
	lamp.position = where
	lamp.omni_range = radius
	lamp.omni_attenuation = 1.45
	lamp.light_color = Color("#FFC37C")
	lamp.light_energy = lerpf(.19,1.25,_night_weight)
	parent.add_child(lamp)
	_lamps.append(lamp)


func set_evening(on: bool, weight: float) -> void:
	if _night == on and _night_weight == weight: return
	_night = on
	_night_weight = weight
	for patch in _shafts:
		patch.visible = weight < 1.0
		patch.material_override.set_shader_parameter("daylight", 1.0 - weight)
	for lamp in _lamps:
		lamp.light_energy = lerpf(.19,1.25,weight)


func hit_entry(camera: Camera3D, point: Vector2) -> bool:
	if entry == null or not entry.is_visible_in_tree(): return false
	var ray := entry.global_basis.inverse() * camera.project_ray_normal(point)
	if ray.z >= -.001: return false
	var start := entry.to_local(camera.project_ray_origin(point))
	if start.z < 0: return false
	var p := start - ray * (start.z / ray.z)
	return absf(p.x) <= .76 and absf(p.y) <= 1.17


func update_cutaway(camera_pos: Vector3, target_pos: Vector3, overview: bool) -> void:
	if camera_pos == _cut_camera and target_pos == _cut_target and overview == _cut_overview:
		return
	_cut_camera = camera_pos
	_cut_target = target_pos
	_cut_overview = overview
	var toward := (camera_pos - target_pos).normalized()
	for wall in _walls:
		var normal: Vector3 = wall.normal
		var side := normal.dot(toward)
		var keep: bool = wall.outer * side > 0.025
		var distance := normal.dot(target_pos - wall.start)
		if wall.outer == 0 and not overview:
			keep = absf(distance) > 0.9 and distance * side > 0
		elif keep and distance * side < 0:
			# A projecting room on the stepped facade can still be in front.
			var hit := target_pos - toward * (distance / side)
			var along := Vector3.UP.cross(normal).dot(hit - wall.start)
			if hit.y < 3.0 and along >= -0.5 and along <= wall.length + 0.5:
				keep = false
		wall.upper.visible = keep
