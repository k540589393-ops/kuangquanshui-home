class_name VoxelMeshBuilder
extends RefCounted

## Fast procedural MagicaVoxel-style mesh builder with neighbor face culling,
## subtle per-face AO tinting, and separate matte / emissive surfaces.

var voxel_size: float = 0.1
var _voxels: Dictionary = {} # Vector3i -> Dictionary { "color": Color, "emissive": bool }

const DIRS: Array[Vector3i] = [
	Vector3i(1, 0, 0),
	Vector3i(-1, 0, 0),
	Vector3i(0, 1, 0),
	Vector3i(0, -1, 0),
	Vector3i(0, 0, 1),
	Vector3i(0, 0, -1),
]

const FACE_SHADE: Array[float] = [
	0.96, # +X
	0.92, # -X
	1.05, # +Y (top highlight)
	0.82, # -Y (bottom)
	1.00, # +Z
	0.90, # -Z
]

# Counter-clockwise outward-facing quad vertices for each direction
const FACE_VERTS: Array = [
	# +X
	[Vector3(1, 0, 1), Vector3(1, 0, 0), Vector3(1, 1, 0), Vector3(1, 1, 1)],
	# -X
	[Vector3(0, 0, 0), Vector3(0, 0, 1), Vector3(0, 1, 1), Vector3(0, 1, 0)],
	# +Y
	[Vector3(0, 1, 1), Vector3(1, 1, 1), Vector3(1, 1, 0), Vector3(0, 1, 0)],
	# -Y
	[Vector3(0, 0, 0), Vector3(1, 0, 0), Vector3(1, 0, 1), Vector3(0, 0, 1)],
	# +Z
	[Vector3(0, 0, 1), Vector3(1, 0, 1), Vector3(1, 1, 1), Vector3(0, 1, 1)],
	# -Z
	[Vector3(1, 0, 0), Vector3(0, 0, 0), Vector3(0, 1, 0), Vector3(1, 1, 0)],
]


func _init(p_voxel_size: float = 0.1) -> void:
	voxel_size = p_voxel_size


func clear() -> void:
	_voxels.clear()


func set_voxel(x: int, y: int, z: int, color: Color, emissive: bool = false) -> void:
	_voxels[Vector3i(x, y, z)] = { "color": color, "emissive": emissive }


func remove_voxel(x: int, y: int, z: int) -> void:
	_voxels.erase(Vector3i(x, y, z))


func fill_box(x0: int, y0: int, z0: int, x1: int, y1: int, z1: int, color: Color, emissive: bool = false) -> void:
	var min_x: int = mini(x0, x1)
	var max_x: int = maxi(x0, x1)
	var min_y: int = mini(y0, y1)
	var max_y: int = maxi(y0, y1)
	var min_z: int = mini(z0, z1)
	var max_z: int = maxi(z0, z1)
	for x in range(min_x, max_x + 1):
		for y in range(min_y, max_y + 1):
			for z in range(min_z, max_z + 1):
				_voxels[Vector3i(x, y, z)] = { "color": color, "emissive": emissive }


func clear_box(x0: int, y0: int, z0: int, x1: int, y1: int, z1: int) -> void:
	var min_x: int = mini(x0, x1)
	var max_x: int = maxi(x0, x1)
	var min_y: int = mini(y0, y1)
	var max_y: int = maxi(y0, y1)
	var min_z: int = mini(z0, z1)
	var max_z: int = maxi(z0, z1)
	for x in range(min_x, max_x + 1):
		for y in range(min_y, max_y + 1):
			for z in range(min_z, max_z + 1):
				_voxels.erase(Vector3i(x, y, z))


func build_mesh_node(node_name: String = "VoxelMesh", center_xz: bool = false) -> Node3D:
	var root := Node3D.new()
	root.name = node_name
	if _voxels.is_empty():
		return root

	var offset := Vector3.ZERO
	if center_xz:
		var min_x := 100000
		var max_x := -100000
		var min_z := 100000
		var max_z := -100000
		for pos: Vector3i in _voxels.keys():
			min_x = mini(min_x, pos.x)
			max_x = maxi(max_x, pos.x)
			min_z = mini(min_z, pos.z)
			max_z = maxi(max_z, pos.z)
		offset.x = -float(min_x + max_x + 1) * 0.5 * voxel_size
		offset.z = -float(min_z + max_z + 1) * 0.5 * voxel_size

	var st_matte := SurfaceTool.new()
	st_matte.begin(Mesh.PRIMITIVE_TRIANGLES)

	var st_emit := SurfaceTool.new()
	st_emit.begin(Mesh.PRIMITIVE_TRIANGLES)

	# Sparse masks stay proportional to exposed cells, even for far-apart custom voxels.
	# Keep both sides of the original matte / emitter boundary.
	var faces := [{}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}, {}]
	for pos: Vector3i in _voxels:
		var data: Dictionary = _voxels[pos]
		var emit: bool = data.emissive
		var layer := 6 if emit else 0
		for i in 6:
			var neighbor = _voxels.get(pos + DIRS[i])
			if neighbor != null and neighbor.emissive == emit:
				continue
			faces[layer + i][pos] = data.color
	var matte_count := 0
	var emit_count := 0
	for i in 6:
		matte_count = _quads(st_matte, faces[i], i, false, offset, matte_count)
		emit_count = _quads(st_emit, faces[i+6], i, true, offset, emit_count)

	if matte_count > 0:
		var matte_mi := MeshInstance3D.new()
		matte_mi.name = "MatteMesh"
		matte_mi.mesh = st_matte.commit()
		var shader: Shader = load("res://shaders/voxel_sunny_bright.gdshader")
		if shader != null:
			var smat := ShaderMaterial.new()
			smat.shader = shader
			smat.set_shader_parameter("voxel_scale", 1.0 / maxf(voxel_size, 0.01))
			smat.set_shader_parameter("bevel_width", 0.085)
			smat.set_shader_parameter("bevel_brighten", 0.018)
			smat.set_shader_parameter("rim_strength", 0.22)
			smat.set_shader_parameter("roughness_val", 0.72)
			smat.set_shader_parameter("shadow_tint", Color("#8BA2BC"))
			matte_mi.material_override = smat
		else:
			var mat := StandardMaterial3D.new()
			mat.vertex_color_use_as_albedo = true
			mat.roughness = 0.72
			mat.metallic = 0.02
			matte_mi.material_override = mat
		matte_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_ON
		root.add_child(matte_mi)

	if emit_count > 0:
		var emit_mi := MeshInstance3D.new()
		emit_mi.name = "EmissiveMesh"
		emit_mi.mesh = st_emit.commit()
		var emat := StandardMaterial3D.new()
		emat.vertex_color_use_as_albedo = true
		emat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
		emit_mi.material_override = emat
		emit_mi.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		root.add_child(emit_mi)

	return root

# Expand within a plane only. The shader derives the fine bevel grid from local
# position, so a large rectangle retains the individual block edges.
func _quads(st: SurfaceTool, mask: Dictionary, side: int, emit: bool, offset: Vector3, count: int) -> int:
	if mask.is_empty():
		return count
	var u := Vector3i.BACK if side < 2 else Vector3i.RIGHT
	var v := Vector3i.BACK if side in [2, 3] else Vector3i.UP
	var shade := 1.0 if emit else FACE_SHADE[side]
	var verts: Array = FACE_VERTS[side]
	st.set_normal(Vector3(DIRS[side]))
	for p: Vector3i in mask.keys():
		if not mask.has(p):
			continue
		var ink: Color = mask[p]
		var width := 1
		var height := 1
		while mask.get(p + u * width) == ink:
			width += 1
		while true:
			var row := p + v * height
			var x := 0
			while x < width and mask.get(row + u * x) == ink:
				x += 1
			if x != width:
				break
			height += 1
		for y in height:
			var row := p + v * y
			for x in width:
				mask.erase(row + u * x)
		var col := Color(clampf(ink.r * shade, 0, 1), clampf(ink.g * shade, 0, 1),
				clampf(ink.b * shade, 0, 1), ink.a)
		st.set_color(col if emit else col.srgb_to_linear())
		var span := Vector3(Vector3i.ONE + u * (width - 1) + v * (height - 1))
		for corner: Vector3 in verts:
			st.add_vertex((Vector3(p) + corner * span) * voxel_size + offset)
		for index in [0, 3, 2, 0, 2, 1]:
			st.add_index(count + index)
		count += 4
	return count
