extends RefCounted

## One finish for a single built-in. No static selections or tint applied to the
## scene: the source palette is translated before voxel occlusion and shading.
const PALETTES := {
	"sea": ["#d99c62", "#69c4be", "#ffa85e"],
	"walnut": ["#884832", "#244c6f", "#efb751"],
	"sherbet": ["#f0b975", "#68d5ba", "#ff814e"],
	"midnight": ["#393657", "#4a4ca3", "#ffd572"],
}
const CREAM := Color("#fff1d7")
const ROLES := [
	# Structural timber, end grain and top veneer.
	["#ad6b46", "#af7048", "#93563d", "#975535", "#bb7951", "#c29a6e", "#996041"],
	["#dc985a", "#d5a16d", "#c68151", "#d59763", "#e4aa6c", "#c9a278", "#d9ba93", "#b0714b"],
	["#f3c487", "#f1c591", "#ecb87a", "#eab57a", "#f3c589", "#d4ae84", "#f4c78e", "#e6c69c"],
	# Deep piping, upholstery and lighter fabric.
	["#398b89", "#327d7c", "#368789", "#28857e", "#3d8c90", "#2f687f", "#2fa5a0", "#568887"],
	["#66b9a1", "#60b7a6", "#68caca", "#49b2c0", "#467cb9", "#8fd3bf", "#66b6b9", "#d97a5c"],
	["#99dbc6", "#99d9c9", "#91d3c0", "#a1dada", "#c6d8d3", "#87d0c5", "#80d8d7", "#a9d6e5", "#6dbfeb", "#c8e0df"],
	# Clasps, trim and throw cushions.
	["#ffbe44", "#ffbc42", "#ffc650", "#ffb747", "#ffbf42", "#ffba43", "#f9bf63", "#e69e43", "#f5c45e"],
	["#f37859", "#f17a59", "#f58970", "#e87850", "#f69375", "#ea9278", "#f0a37e", "#ffb99c"],
]
var base: String
var pattern: String
var wood: Color
var cloth: Color
var accent: Color
var _original: bool


func _init(style: Dictionary) -> void:
	base = style.get("base", "sea")
	if not PALETTES.has(base):
		base = "sea"
	pattern = style.get("pattern", "")
	var colors = style.get("colors", [])
	if not colors is Array or colors.size() != 3:
		colors = []
	_original = base == "sea" and colors.is_empty() and pattern.is_empty()
	if _original:
		return
	var preset: Array = PALETTES[base]
	wood = Color.from_string(str(colors[0]), Color(preset[0])) if colors else Color(preset[0])
	cloth = Color.from_string(str(colors[1]), Color(preset[1])) if colors else Color(preset[1])
	accent = Color.from_string(str(colors[2]), Color(preset[2])) if colors else Color(preset[2])


func mesh(v: VoxelMeshBuilder, kind: String) -> Node3D:
	if _original:
		return v.build_mesh_node(kind)
	var secondary := Color("#90d9ff") if base == "midnight" else CREAM
	var dyes := [wood.darkened(.26), wood, wood.lightened(.2), cloth.darkened(.24), cloth,
			cloth.lerp(secondary, .33), accent, accent.darkened(.09)]
	var mapping := {}
	for i in ROLES.size():
		for source in ROLES[i]:
			mapping[Color(source)] = dyes[i]
	if kind == "GiantFishTank":
		mapping[Color("#faf9f5")] = wood
	for p: Vector3i in v._voxels:
		var cell: Dictionary = v._voxels[p]
		if cell.emissive or not mapping.has(cell.color) or _protected(kind, p):
			continue
		cell.color = mapping[cell.color]
	_shape(v, kind)
	var model := v.build_mesh_node(kind)
	var matte := model.get_node_or_null("MatteMesh") as MeshInstance3D
	if matte and matte.material_override is ShaderMaterial:
		var sheen: float = {"walnut": .46, "sherbet": .66, "midnight": .96}.get(base, .72)
		matte.material_override.set_shader_parameter("roughness_val", sheen)
		matte.material_override.set_shader_parameter("bevel_width", .055 if base == "sherbet" else .12)
	return model


func _protected(kind: String, p: Vector3i) -> bool:
	# Pigments, active food, fridge stock, art and carved whale keep their colors.
	match kind:
		"Easel": return (p.y >= 7 and p.z >= 6) or (p.y == 3 and p.z >= 8)
		"PaintBench": return p.y >= 15 and p.x < 25 or p.y == 13 and p.z > 6 and p.x < 25
		"DisplayCase": return p.y >= 12
		"PhotoWall": return p.x == 2 and p.y >= 20
		"Stove", "KitchenSink": return p.y >= 16 and p.z >= 2
		"DiningTable": return p.y >= 17
		"Fridge": return p.y >= 30 or (p.x >= 6 and p.z == 14) or (
				p.x >= 2 and p.x <= 13 and p.y >= 4 and p.y <= 17 and p.z in [10, 11, 12])
	return false


func _shape(v: VoxelMeshBuilder, kind: String) -> void:
	match kind:
		"Rug": _rug(v)
		"LoungeSofa", "ReadingSofa": _sofa(v, kind == "LoungeSofa")
		"PaintBench", "ToolWall": _workbench(v, kind == "PaintBench")
		"PaintTray":
			# Clamp, inlaid side rails and foot caps. The canvas starts at
			# x=2, y=14 at this resolution and ends at x=17, y=29.
			_crown(v, 5, 14, 33, 12)
			for x in [0,18]:
				v.fill_box(x, 13, 11, x+1, 30, 13, wood)
				v.fill_box(x, 13, 14, x+1, 14, 14, accent)
				v.fill_box(x, 29, 14, x+1, 30, 14, accent)
				for y in range(15, 29):
					v.set_voxel(x+1, y, 13, _weave(y, 1))
		"ArchiveCabinet":
			for x in [1, 11, 21]:
				for y in [2, 7, 12]:
					v.fill_box(x+3, y+1, 14, x+5, y+1, 14, accent)
			_trim(v, 0, 31, 17, 14)
		"DisplayCase":
			_trim(v, 0, 31, 9, 14)
			for x in [1, 27]:
				v.fill_box(x, 2, 14, x+3, 8, 14, wood)
				_crown(v, x, x+3, 8, 14)
		"Wardrobe": _crown(v, 1, 30, 33, 11)
		"Bed":
			if v.voxel_size < .1:
				_crown(v, 4, 35, 36, 2)
				for x in range(4,36):
					for z in range(48,53):
						v.set_voxel(x, 16, z, _weave(x, z-48))
		"Computer":
			if v.voxel_size < .1:
				_trim(v, 0, 39, 13, 19)
		"Stove", "KitchenSink", "Washbasin":
			var start := 21 if kind == "Stove" else 1
			_trim(v, start, start+17, 13, 19)
		"LinenRack":
			for x in [2, 8]:
				for y in range(16, 24):
					for i in 5:
						v.set_voxel(x+i, y, 8, _weave(i, y-14))
			_crown(v, 1, 14, 29, 2)


func _weave(u: int, w: int) -> Color:
	var light := cloth.lerp(CREAM, .53)
	var stitch := false
	match pattern:
		"plain": return cloth
		"stripe": stitch = u%5 < 2
		"wave": stitch = (w + absi(u%8 - 4)) % 6 < 2
		"star": stitch = absi(u%7-3) + absi(w%6-2) <= 1
		_:
			match base:
				"walnut": stitch = (u+w)%7 == 0 or (u-w)%7 == 0
				"sherbet": stitch = (u+w)%7 < 3
				"midnight": stitch = absi(u%7-3) + absi(w%6-2) <= 1
				_: stitch = u%5 == 0 or w%4 == 0
	if stitch:
		return accent
	return light if base == "sherbet" or u%8 == 0 and pattern == "stripe" else cloth


# Beaded aprons for dark timber, angled paper folds, or a scalloped felt edge.
func _trim(v: VoxelMeshBuilder, x0: int, x1: int, y: int, z: int) -> void:
	for x in range(x0, x1+1):
		var inset := mini(x-x0, x1-x)
		var depth := 0
		match base:
			"walnut": depth = maxi(0, 3-inset)
			"sherbet": depth = 2 - (inset%3)
			"midnight": depth = 2 if inset%6 in [2,3] else 1
		v.fill_box(x, y-depth, z, x, y, z, wood)
		v.set_voxel(x, y-depth, z, accent if inset < 2 else _weave(x, depth))


func _crown(v: VoxelMeshBuilder, x0: int, x1: int, y: int, z: int) -> void:
	for x in range(x0, x1+1):
		var inset := mini(x-x0, x1-x)
		var height := 0
		match base:
			"walnut": height = mini(3, int(inset/2))
			"sherbet": height = 2 - (inset%3)
			"midnight": height = mini(2, inset) + (1 if inset%6 in [3,4] else 0)
		v.fill_box(x, y, z-1, x, y+height, z+1, wood)
		v.set_voxel(x, y+height, z+1, accent if inset == 0 else _weave(x, height))
		if base == "midnight" and height == 3:
			v.set_voxel(x, y+height, z+1, accent.srgb_to_linear(), true)


func _workbench(v: VoxelMeshBuilder, art: bool) -> void:
	_trim(v, 2, 29, 10, 15)
	for x in [6, 21]:
		v.fill_box(x, 9, 14, x+4, 9, 15, accent)
	for x in [2, 27]:
		v.fill_box(x, 1, 11, x+2, 1, 13, accent)
	if not art:
		_crown(v, 0, 31, 33, 3)
		return
	# Leave the palette and the six pigments visible. Build a freestanding
	# bridge over the jars with two tassels, a folding shade or a row of lamps.
	for x in [0, 24]:
		v.fill_box(x, 13, 1, x+1, 24, 2, wood)
		v.fill_box(x, 20, 3, x+1, 22, 3, accent)
	v.fill_box(0, 23, 0, 25, 24, 3, wood)
	_crown(v, 0, 25, 25, 2)
	if base == "sherbet":
		for x in 26:
			var drop := 1 + absi(x%6 - 3)
			var shade := accent if x%6 < 3 else CREAM
			v.fill_box(x, 24, 3, x, 24, 5, shade)
			v.fill_box(x, 24-drop, 5, x, 23, 5, shade)
	else:
		for x in [5, 12, 20]:
			v.fill_box(x, 21, 2, x, 22, 2, accent)
			v.fill_box(x-1, 20, 1, x+1, 21, 3, cloth)
			v.fill_box(x, 19, 2, x, 20, 3, CREAM.srgb_to_linear(), base == "midnight")
	v.fill_box(1, 4, 2, 30, 4, 10, wood)
	for i in 4:
		var x := 5+i*5
		v.fill_box(x, 5, 4, x+3, 6, 9, cloth if i%2 else CREAM)
		v.fill_box(x, 7, 4, x+3, 7, 9, accent)


func _sofa(v: VoxelMeshBuilder, lounge: bool) -> void:
	var width := 48 if lounge else 32
	var light := cloth.lerp(CREAM, .24)
	var seam := cloth.darkened(.26)
	var midnight := base == "midnight"
	# Seat remains at y=9/16 m. Keep z=10..14 clear for the two seated poses
	# and the oak tray. The arm rolls end inside the old footprint.
	v.clear_box(0, 2, 0, width-1, 17, 15)
	v.fill_box(1, 2, 1, width-2, 4, 14, wood)
	v.fill_box(1, 5, 1, width-2, 5, 14, seam)
	v.fill_box(1, 6, 0, width-2, 14, 2, seam)
	for x in range(1, width-1):
		v.set_voxel(x, 3, 14, accent if x%6 == 2 else wood.lightened(.2))
	for x in [0, width-4]:
		v.fill_box(x, 4, 1, x+3, 10, 14, wood if base == "walnut" else seam)
		v.fill_box(x, 10, 2, x+3, 11, 13, light)
		if base == "sherbet":
			for z in range(3, 12):
				var top := 12 + int((12-z)/4)
				v.fill_box(x, 11, z, x+3, top, z, CREAM)
				v.set_voxel(x+1, top, z, accent)
		else:
			v.fill_box(x+1, 12, 3, x+2, 12, 12, light)
			v.fill_box(x+1, 5, 14, x+2, 9, 14, accent)
			v.fill_box(x+1, 6, 14, x+2, 8, 14, wood)
	var panels := [4,17,31,44] if lounge else [4,16,28]
	for i in panels.size()-1:
		var start: int = panels[i]
		var end: int = panels[i+1]-1
		v.fill_box(start, 6, 3, end, 8, 14, seam)
		v.fill_box(start, 7, 4, end-1, 8, 14, cloth)
		v.fill_box(start+1, 8, 5, end-1, 8, 13, light)
		for x in range(start, end+1):
			var edge := mini(x-start, end-x)
			var h := 15 + mini(edge, 1)
			if base == "walnut":
				h += 1 if i == 1 and lounge else 0
				v.fill_box(x, h+1, 1, x, h+1, 3, wood)
				v.set_voxel(x, h+1, 4, accent)
			elif base == "sherbet":
				h += 1 if edge > 2 else 0
			elif midnight:
				h += mini(3, int(edge/2))
			v.fill_box(x, 9, 1, x, h, 4, seam)
			if edge > 0:
				v.fill_box(x, 10, 5, x, h-1, 5, cloth)
				v.fill_box(x, h, 2, x, h, 4, light)
			if edge in [3, 5] and base == "walnut":
				v.set_voxel(x, 13 if edge == 3 else 11, 5, accent)
			if x%5 == 0 and midnight:
				v.set_voxel(x, h-1, 5, CREAM.srgb_to_linear(), true)
	for start in ([5, width-13] if lounge else [5]):
		var cover := accent if start == 5 else cloth.lerp(CREAM, .64)
		for i in 8:
			var crop := maxi(0, 2-mini(i, 7-i))
			v.fill_box(start+i, 9+crop, 6, start+i, 16-crop, 8, cover)
			for y in range(10+crop, 16-crop):
				var stitch := (absi(i-3) + absi(y-12) == 2 if base == "walnut"
						else (i + y == 16 if base == "sherbet" else i == 3 or y == 12))
				v.set_voxel(start+i, y, 9, CREAM if stitch else cover.lightened(.1))
	if lounge:
		for x in range(18, 30):
			for y in range(10, 16):
				v.set_voxel(x, y, 5, _weave(x-18, y-10))
		if midnight and pattern != "plain":
			for x in range(-3,4):
				for y in range(-3,4):
					if x*x+y*y <= 11 and (x-2)*(x-2)+(y-1)*(y-1) > 8:
						v.set_voxel(23+x, 14+y, 5, accent.srgb_to_linear(), true)
	for i in 9:
		var x := width-18+i
		for z in range(10 if lounge else 6, 16):
			v.set_voxel(x, 9, z, _weave(i, z-6))
		for y in range(4,9):
			v.set_voxel(x, y, 15, CREAM if y == 5 else _weave(i, 18-y))
		if i%2 == 0:
			v.set_voxel(x, 3, 15, accent)


func _rug(v: VoxelMeshBuilder) -> void:
	# The silhouette changes, but the original height and rug/cat path stay put.
	v.clear()
	var dark := cloth.darkened(.29)
	var light := cloth.lerp(CREAM, .52)
	for x in 30:
		for z in 30:
			var u := mini(x,29-x)
			var w := mini(z,29-z)
			var edge := mini(u,w)
			var a := x-14.5
			var b := z-14.5
			var r := sqrt(a*a + b*b)
			var c := _weave(x,z) if not pattern.is_empty() else cloth
			match base:
				"walnut":
					if edge == 0:
						if u > 2 and x%2 == 0:
							v.set_voxel(x,0,z,accent)
						continue
					if edge == 1 or edge == 4:
						c = accent
					elif edge < 4:
						c = CREAM if (x+z)%4 == 0 else dark
					elif pattern.is_empty():
						var d := absf(a)+absf(b)
						if d == 9 or d == 6 or d < 2:
							c = accent
						elif d < 6:
							c = dark
						elif u == 7 and w in [6,7,8] or w == 7 and u in [6,8]:
							c = light
				"sherbet":
					if edge == 0 or u+w < 8:
						continue
					if edge == 1 or u+w == 8:
						c = accent
					elif edge == 2 or u+w == 9:
						c = CREAM
					elif pattern.is_empty():
						# A tangerine with a pair of folded leaves on a gingham ground.
						if (int(x/3)+int(z/3))%2 == 0:
							c = light
						var fruit := a*a + (b-1.5)*(b-1.5)
						if fruit < 54:
							c = CREAM
						if fruit < 40:
							c = accent.darkened(.12) if a+b > 6 else accent
						if x in [11,12] and z in [13,14] or x == 10 and z == 15:
							c = CREAM
						if x in [14,15] and z in [8,9,10]:
							c = wood.darkened(.35)
						if (x in [10,11,12,13] and z in [7,8] or x in [12,13] and z == 9
								or x in [16,17,18] and z in [6,7] or x in [16,17] and z == 8):
							c = dark
				"midnight":
					var rim := 14.3 + .65*cos(12.0*atan2(a,b)) - r
					if rim < 0:
						continue
					if rim < 1.2:
						c = light
					elif rim < 2.3:
						c = dark
					elif pattern.is_empty():
						if r < 7 and (a-3.5)*(a-3.5)+(b+2.5)*(b+2.5)>37:
							c = accent if r < 6 else accent.lerp(CREAM,.48)
						for star in [Vector2i(8,8), Vector2i(22,19), Vector2i(16,6), Vector2i(18,12), Vector2i(6,16), Vector2i(11,24)]:
							if absi(x-star.x)+absi(z-star.y) <= 1:
								c = CREAM if x == star.x and z == star.y else light
				_:
					if edge == 0 or u+w < 4:
						continue
					if edge in [1,3]:
						c = accent
					elif edge == 2:
						c = CREAM
					elif pattern.is_empty() and r < 6.1 + 1.1*cos(8.0*atan2(a,b)):
						c = CREAM if r > 3 else accent
			v.set_voxel(x,0,z,c)
