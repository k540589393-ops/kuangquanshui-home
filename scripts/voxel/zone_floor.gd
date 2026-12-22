extends RefCounted
## One opaque floor surface for the whole room. All inlays are flush with
## the boards, so a layout change never leaves rugs blocking a path.
const Zones := preload("res://scripts/voxel/home_zones.gd")
const PX := 24
const BOARDS := ["#CD874A", "#D69255", "#DC9E5D", "#CB8445", "#E0A35F", "#CF8E50"]
# Local (x,z) offset from anchor, half-size and woven trim colors.
const INLAYS := {
	"computer": [Vector2(-0.46, 0.30), Vector2(1.84, 1.27), "#77B8BC", "#356C81", "#F9EBD1"],
	"bookshelf": [Vector2(0.12, 0.44), Vector2(1.42, 1.38), "#F4CB78", "#C27C40", "#FFF0CA"],
	"photo_wall": [Vector2(0.46, 0.12), Vector2(0.83, 1.59), "#FFF0C8", "#CD8063", "#E6B385"],
	"easel": [Vector2(0, 0.20), Vector2(1.30, 1.22), "#EB9874", "#B86351", "#FFE4BB"],
	"bed": [Vector2(0.70, -0.09), Vector2(2.43, 1.47), "#9ACEDD", "#397EA5", "#F1F4E5"],
	"storage_box": [Vector2(0.21, 0.04), Vector2(1.15, 1.15), "#88B99C", "#408478", "#F6ECBC"],
}


static func build(width: int, depth: int, items: Array, finish := {}) -> MeshInstance3D:
	var pixels := Image.create(width * PX, depth * PX, false, Image.FORMAT_RGB8)
	if finish.get("tiled", false):
		_tile(pixels, finish.color)
	else:
		_boards(pixels, width, depth, finish)
	if not finish.is_empty():
		_border(pixels, finish)
	for item in items:
		if item is Dictionary and INLAYS.has(item.get("type")):
			_weave(pixels, item)
	pixels.generate_mipmaps()
	var mat := StandardMaterial3D.new()
	mat.albedo_texture = ImageTexture.create_from_image(pixels)
	mat.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST_WITH_MIPMAPS
	mat.roughness = 0.88
	var plane := PlaneMesh.new()
	plane.size = Vector2(width, depth)
	var floor_mesh := MeshInstance3D.new()
	floor_mesh.name = "InlaidFloor"
	floor_mesh.mesh = plane
	floor_mesh.material_override = mat
	floor_mesh.position = Vector3(width * 0.5, 0.006, depth * 0.5)
	floor_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return floor_mesh


static func _boards(pixels: Image, width: int, depth: int, finish: Dictionary) -> void:
	# Stagger the joints and make grain deterministic without consuming gameplay RNG.
	for row in depth * 3:
		var z := row * 8
		var shift := (row * 17) % 41
		for x in range(-shift, width * PX, 41):
			var idx := posmod(row * 3 + x * 5, BOARDS.size())
			var c := Color(BOARDS[idx])
			if not finish.is_empty():
				var tone: Color = finish.color
				c = tone.darkened((3 - idx)*0.022) if idx < 3 else tone.lightened((idx-3)*0.032)
			pixels.fill_rect(Rect2i(x, z, 41, 8), c)
			pixels.fill_rect(Rect2i(x, z, 41, 1), c.darkened(0.092))
			pixels.fill_rect(Rect2i(x, z, 1, 8), c.darkened(0.095))
			pixels.fill_rect(Rect2i(x + 4 + idx * 2, z + 2, 13, 1), c.lightened(0.115))
			pixels.fill_rect(Rect2i(x + 18 + idx, z + 5, 11, 1), c.darkened(0.042))


static func _tile(image: Image, tone: Color) -> void:
	image.fill(tone.lightened(0.36))
	for z in range(0, image.get_height(), 12):
		for x in range(0, image.get_width(), 12):
			var c := tone if (x+z)%24 == 0 else tone.darkened(0.08)
			image.fill_rect(Rect2i(x, z, 11, 11), c)
			image.fill_rect(Rect2i(x+1, z, 9, 1), c.lightened(0.09))


static func _border(image: Image, finish: Dictionary) -> void:
	# Frieze in the floor itself: visible even when both upper walls are cut.
	var size := image.get_size()
	var line: Color = finish.border
	var inlay: Color = finish.color.lerp(Color("#FFF2CB"), 0.80)
	var pattern: String = finish.pattern
	if pattern == "plain" and finish.base != "lattice":
		return
	for edge in 4:
		var length := size.x if edge % 2 == 0 else size.y
		for along in range(4, length-4):
			for across in range(4, 12):
				if across > mini(along, length-1-along):
					continue
				var pos := Vector2i(along, across) if edge%2 == 0 else Vector2i(across, along)
				if edge >= 2:
					pos = size - Vector2i.ONE - pos
				var x := absi(along%16-8)
				var y := absi(across-8)
				if across == 4 or across == 11:
					image.set_pixelv(pos, line)
				elif pattern == "plain":
					continue
				elif ((pattern == "stripe" and (along+across)%7 < 3)
						or (pattern == "wave" and absi(x+across-12) <= 1)
						or (pattern == "star" and x*y <= 1 and x+y <= 3)):
					image.set_pixelv(pos, inlay)
				else:
					image.set_pixelv(pos, line.lerp(finish.color, 0.35))


static func _weave(image: Image, item: Dictionary) -> void:
	var kind: String = item.type
	var spec: Array = INLAYS[kind]
	var yaw := deg_to_rad(float(item.get("rotation", 0)))
	var pos := (Zones.center(item) + (spec[0] as Vector2).rotated(-yaw)) * PX
	var half_size: Vector2 = spec[1] * PX
	var radius := ceili(half_size.length())
	var base := Color(spec[2])
	var edge := Color(spec[3])
	var trim := Color(spec[4])
	for x in range(maxi(0, floori(pos.x) - radius), mini(image.get_width(), ceili(pos.x) + radius)):
		for y in range(maxi(0, floori(pos.y) - radius), mini(image.get_height(), ceili(pos.y) + radius)):
			var p := (Vector2(x + 0.5, y + 0.5) - pos).rotated(yaw)
			var gap := half_size - p.abs()
			var d := minf(gap.x, gap.y)
			if kind == "bookshelf":
				d = half_size.y - p.length()
			elif kind == "easel":
				d = minf(d, (gap.x + gap.y - 10.0) * 0.707)
			else:
				d = minf(d, gap.x + gap.y - 4)
			if d < 0:
				continue
			var a := roundi(p.x + half_size.x)
			var b := roundi(p.y + half_size.y)
			var color := base
			if d < 1.3:
				color = edge
			elif d < 3.3 or (d >= 5 and d < 6):
				color = trim
			elif d < 5:
				color = edge if (a + b) % 5 < 2 else base
			elif kind == "bed":
				if a % 11 < 2:
					color = base.lerp(trim, 0.48)
				if b % 11 < 2:
					color = color.lerp(trim, 0.40)
			elif kind == "computer":
				if (a + int(b / 7) * 4) % 10 < 2 and b % 7 < 2:
					color = base.lerp(trim, 0.50)
			elif kind == "photo_wall":
				if absi(a % 12 - 6) + absi(b % 12 - 6) in [4, 5]:
					color = trim
			elif kind == "storage_box":
				if (a + b) % 9 < 2:
					color = base.lerp(trim, 0.35)
			elif kind == "bookshelf":
				if int(d) % 5 == 1:
					color = base.lerp(edge, 0.27)
			elif kind == "easel":
				if (a / 7 + b / 7) % 2 == 0:
					color = base.lerp(trim, 0.28)
			image.set_pixel(x, y, color)
