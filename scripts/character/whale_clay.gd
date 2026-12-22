extends RefCounted

## Matte modelling clay. Merge the pressed pieces of each moving part into a
## single indexed surface. The face follows the same ellipsoid as the cheeks.
const SKIN := Color("#ffe0c6")
const IVORY := Color("#fffaea")
const FACE_CENTER := Vector3(0, 15, 4.5)
const FACE_RADII := Vector3(17.9, 15.4, 15)
var _cell: float
var _main: Color
var _tip: Color
var _bow: Color
var _pattern: String
var _st: SurfaceTool
var _surface: Array
var _count := 0


func _init(cell: float, main: Color, tip: Color, bow: Color, pattern: String) -> void:
	_cell = cell
	_main = main
	_tip = tip
	_bow = bow
	_pattern = pattern
	var sphere := SphereMesh.new()
	sphere.radius = 1
	sphere.height = 2
	sphere.radial_segments = 24
	sphere.rings = 14
	_surface = sphere.get_mesh_arrays()


func _start() -> void:
	_count = 0
	_st = SurfaceTool.new()
	_st.begin(Mesh.PRIMITIVE_TRIANGLES)


func _finish() -> Node3D:
	var limb := Node3D.new()
	var mi := MeshInstance3D.new()
	mi.mesh = _st.commit()
	var mat := StandardMaterial3D.new()
	mat.vertex_color_use_as_albedo = true
	mat.roughness = 0.86
	mat.metallic_specular = 0.24
	mi.material_override = mat
	limb.add_child(mi)
	return limb


# Stretch and tilt each piece about its own centre. The inverse scale keeps
# normals perpendicular to the surface of flattened ribbons and fins.
func _orb(at: Vector3, radii: Vector3, color: Color, tilt := 0.0, pitch := 0.0, yaw := 0.0, dipped := false) -> void:
	var rot := Basis.from_euler(Vector3(deg_to_rad(pitch), deg_to_rad(yaw), deg_to_rad(tilt)))
	var verts: PackedVector3Array = _surface[Mesh.ARRAY_VERTEX]
	var start := _count
	_count += verts.size()
	var shade := color.srgb_to_linear()
	var tip := _tip.srgb_to_linear()
	for v in verts:
		_st.set_normal((rot * (v / radii)).normalized())
		_st.set_color(shade.lerp(tip, smoothstep(0.3, 1.0, -v.y)) if dipped else shade)
		_st.add_vertex((at + rot * (v * radii)) * _cell)
	for i in _surface[Mesh.ARRAY_INDEX]:
		_st.add_index(start + i)


func head() -> Node3D:
	_start()
	_orb(FACE_CENTER, FACE_RADII, SKIN)
	_orb(Vector3(0, 20, -4), Vector3(22, 20, 20.5), _main)
	for s: int in [-1, 1]:
		_orb(Vector3(s * 17, 11, -5), Vector3(6, 13, 12), _main.darkened(0.12), -s * 18, 15)
		_orb(Vector3(s * 18, 14, 7), Vector3(5.6, 15, 8), _main, s * 6, 14, 0, true)
		_orb(Vector3(s * 16, 13, 12), Vector3(4.4, 11, 5), _main.lightened(0.05), s * 9, 4, 0, true)
		_orb(Vector3(s * 16, 23, 11), Vector3(4.5, 12, 7.8), _main, s * 28)
		# Peeking ears with a little warm blush and a pearl stud.
		_orb(Vector3(s * 18.8, 12, 11), Vector3(3, 4.1, 2.4), SKIN)
		_orb(Vector3(s * 19, 12.5, 12.6), Vector3(1.8, 2.5, 1), _bow.lightened(0.55))
		_orb(Vector3(s * 19.4, 9, 13), Vector3.ONE * 1.4, IVORY)
	# The fringe opens on one side, dipping just above the brow.
	_orb(Vector3(-8, 26, 14), Vector3(5.6, 13.5, 6), _main, -45, -10)
	_orb(Vector3(9, 27, 14), Vector3(6.7, 12.8, 6.8), _main, 42, -8)
	_orb(Vector3(0, 28, 15.8), Vector3(5.8, 11.5, 5.5), _main.lightened(0.07), 18, -18)
	# A scalloped linen band pressed into the crown.
	for i in range(-5, 6):
		var t := i * 0.237
		_orb(Vector3(20 * sin(t), 20 + 19 * cos(t), 4), Vector3(3.9, 4.1, 5.6), IVORY, -rad_to_deg(t))
		_orb(Vector3(19 * sin(t), 20 + 17.3 * cos(t), 8.4), Vector3(3.2, 1.8, 2.4), _main.darkened(0.2), -rad_to_deg(t))
	# Twin bows, each with its own inset, bead and contrasting embroidery.
	for s: int in [-1, 1]:
		for i: int in [-1, 1]:
			_orb(Vector3(18 * s + 3 * i, 24 + i * s * 2, 13), Vector3(3.3, 4.7, 2.8), _bow, i * 24)
			_orb(Vector3(18 * s + 2.5 * i, 24 + i * s * 2, 15), Vector3(2.1, 1.5, 1), _bow.darkened(0.19), i * 24)
		var bead := Vector3(18 * s, 24, 16)
		_orb(bead, Vector3.ONE * 2.1, IVORY)
		if _pattern == "star":
			for angle in [0, 90]:
				_orb(bead + Vector3.BACK * 1.5, Vector3(3.5, 0.8, 0.6), IVORY, angle)
		elif _pattern == "wave" or _pattern == "stripe":
			for j in range(-5, 6):
				var dy := sin(j) if _pattern == "wave" else 0.0
				_orb(bead + Vector3(j, dy + s * j * 0.6, -0.3), Vector3.ONE * 0.85, _tip)
	return _finish()


func ear(s: int) -> Node3D:
	_start()
	_orb(Vector3(4.7 * s, -1, 0), Vector3(8.8, 3.5, 4.8), _main, -s * 20, 0, 20 * s)
	_orb(Vector3(5.6 * s, -2.5, 1), Vector3(7.8, 2.4, 4.2), _tip, -s * 20, 0, 20 * s)
	_orb(Vector3(7.7 * s, -1.5, 2.8), Vector3.ONE * 1.2, IVORY)
	return _finish()


func braid() -> Node3D:
	_start()
	for i in 4:
		var w := 7.7 - 1.05 * i
		for s: int in [-1, 1]:
			var at := Vector3(s * w * 0.5, 1 - i * 6.0 + s * 1.3, -2.5 - i * 1.2)
			_orb(at, Vector3(w, w * 1.3, w), _main.darkened(0.05 * i), -s * 39)
	_orb(Vector3(0, -21, -6), Vector3(5.5, 2.5, 5), _bow)
	_orb(Vector3(2, -26, -6), Vector3(4.8, 7.2, 4.8), _main, 18, 0, 0, true)
	return _finish()


func spout() -> Node3D:
	_start()
	for s: int in [-1, 1]:
		_orb(Vector3(2 * s, 4, 0), Vector3(1.8, 5.4, 1.7), _main, -42 * s)
		_orb(Vector3(6 * s, 7, 0), Vector3(1.9, 3.2, 1.7), _tip, 64 * s)
		_orb(Vector3(9 * s, 2, 0), Vector3.ONE * 1.5, _tip)
	return _finish()


func tail(fluke: bool) -> Node3D:
	_start()
	if fluke:
		for s: int in [-1, 1]:
			_orb(Vector3(s * 6, 4.5, -3), Vector3(10, 5.4, 3), _main, 31 * s, -32, 0)
			_orb(Vector3(s * 9, 7, -4), Vector3(7.5, 3.2, 2.7), _tip, 37 * s, -32, 0)
	else:
		_orb(Vector3(6, -2, -8), Vector3(14, 6.5, 7.2), _main, -9, 0, 37)
		_orb(Vector3(18, -1, -18), Vector3(13, 6.5, 6), _main, 13, 0, 29)
		_orb(Vector3(24, 2, -21), Vector3(9, 4.4, 5), _main, 37, 0, 14)
		_orb(Vector3(19, 0, -12.3), Vector3.ONE * 1.65, IVORY)
		_orb(Vector3(23, 2, -14.2), Vector3.ONE * 1.1, IVORY)
	return _finish()


func face() -> ArrayMesh:
	# Wrap a UV patch over the cheeks. Offset follows the surface normal so
	# the eyelashes stay attached in profile as well as in the front view.
	_start()
	for row in 25:
		for col in 33:
			var uv := Vector2(col / 32.0, row / 24.0)
			var lon := (uv.x - 0.5) * 2.2
			var lat := (0.46 - uv.y) * 2.1
			var p := Vector3(sin(lon) * cos(lat), sin(lat), cos(lon) * cos(lat))
			var n := (p / FACE_RADII).normalized()
			_st.set_uv(uv)
			_st.set_normal(n)
			_st.add_vertex((FACE_CENTER + FACE_RADII * p + n * 0.22) * _cell)
			if col > 0 and row > 0:
				var i := row * 33 + col
				for index in [i - 34, i - 33, i, i - 34, i, i - 1]:
					_st.add_index(index)
	return _st.commit()
