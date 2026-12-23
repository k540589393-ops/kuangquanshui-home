class_name VoxelFurnitureLibrary
extends RefCounted

## Builds bright, sunlit MagicaVoxel-style 3D room shell (with open north terrace)
## and all interactive items following the Sea-Salt Mint & Cream Art Bible.
## Each grid cell = 1.0 unit (10x10 voxels at voxel_size = 0.1).

const VOXEL_SIZE := 0.1
const Finish := preload("res://scripts/voxel/furniture_finish.gd")
const SuiteFurniture := preload("res://scripts/voxel/suite_furniture.gd")
const Amenities := preload("res://scripts/voxel/amenities.gd")
const KitchenVoxels := preload("res://scripts/voxel/kitchen_voxels.gd")
const StudyCorner := preload("res://scripts/voxel/study_corner.gd")
const QuietCorner := preload("res://scripts/voxel/quiet_corner.gd")
const SunCorner := preload("res://scripts/voxel/sun_corner.gd")
static var visual_style: String = "upgraded" # "upgraded" (default sea-salt daylight) | "classic" (original fallback)

const THEMES := {
	"cozy_wood": {
		# 原版柔和蜂蜜木（classic 回退基准）
		"floor_a": Color("#D8B88E"),
		"floor_b": Color("#CCA87C"),
		"terrace": Color("#E4D8C1"),
		"wall_main": Color("#F6EFE2"),
		"wall_lower": Color("#EBE0CD"),
		"wall_cap": Color("#C2986B"),
		"wall_outer": Color("#F9F5EC"),
		"base_slab": Color("#DED3C2"),
		"bg_color": Color("#C2DFF0"),
	},
	"cozy_wood_upgraded": {
		# 升级海盐薄荷奶油风（柔和木纹对比避免抢角色和作品，保留层次）
		"floor_a": Color("#E5C29A"),      # 暖蜂蜜松木（柔化对比）
		"floor_b": Color("#D6AE83"),      # 浅暖橡木（不抢主体）
		"terrace": Color("#E4D8C1"),
		"wall_main": Color("#FFF4E2"),    # 暖手刷奶白
		"wall_lower": Color("#85BAAE"),   # 海盐薄荷护墙板
		"wall_cap": Color("#AA6C4A"),     # 胡桃木收口顶边
		"wall_outer": Color("#F9F5EC"),
		"base_slab": Color("#87ADA4"),    # 薄荷灰蓝底座收口
		"bg_color": Color("#C2DFF0"),
	},
	"underwater_cabin": {
		# 明朗地中海海盐蓝（清透浅海，绝不发暗）
		"floor_a": Color("#A9D6E5"),
		"floor_b": Color("#96CBE0"),
		"terrace": Color("#E4F1F6"),
		"wall_main": Color("#F2FAFD"),
		"wall_lower": Color("#C6E6F2"),
		"wall_cap": Color("#4AA3D6"),
		"wall_outer": Color("#E6F4F9"),
		"base_slab": Color("#89C2D9"),
		"bg_color": Color("#CBE8F6"),
	},
	"space_station": {
		# 明朗白色轨道空间站（Apple 极简奶油白 + 晴空蓝光条）
		"floor_a": Color("#E4E9F0"),
		"floor_b": Color("#D8E0EA"),
		"terrace": Color("#CFD8E3"),
		"wall_main": Color("#F6F8FB"),
		"wall_lower": Color("#E2E8F0"),
		"wall_cap": Color("#4AA3D6"),
		"wall_outer": Color("#EDF2F7"),
		"base_slab": Color("#CBD5E1"),
		"bg_color": Color("#DCEAF6"),
	},
}


static func get_theme_bg_color(theme_name: String) -> Color:
	var eff_theme := "cozy_wood_upgraded" if (theme_name == "cozy_wood" and visual_style == "upgraded") else theme_name
	var palette: Dictionary = THEMES.get(eff_theme, THEMES["cozy_wood"])
	return palette.get("bg_color", Color("#D6EAF4"))


static func build_room_shell(grid_w: int, grid_d: int, theme_name: String = "cozy_wood", items: Array = []) -> Node3D:
	var eff_theme := "cozy_wood_upgraded" if (theme_name == "cozy_wood" and visual_style == "upgraded") else theme_name
	var palette: Dictionary = THEMES.get(eff_theme, THEMES["cozy_wood"])
	var root := Node3D.new()
	root.name = "RoomShell"

	# Coarse 0.25-unit voxels for crisp diorama shell & sunlit north terrace
	var vb := VoxelMeshBuilder.new(0.25)
	var vx_w: int = grid_w * 4
	var vx_d: int = grid_d * 4
	var wall_h: int = 11 # Slightly lower cutaway wall (2.75m) for airy picture-book feel
	var terrace_depth: int = 7 # Open sunny north terrace extending outside!

	# 1. Clean cream diorama plinth + honey oak plank floor
	for x in range(-2, vx_w + 1):
		for z in range(-2, vx_d + 1):
			vb.set_voxel(x, -2, z, palette["base_slab"])
			if x < 0 or z < 0 or x >= vx_w or z >= vx_d:
				vb.set_voxel(x, -1, z, palette["wall_outer"])
			else:
				var plank: int = ((x / 2) + (z / 4)) % 2
				var col: Color = palette["floor_a"] if plank == 0 else palette["floor_b"]
				vb.set_voxel(x, -1, z, col)

	# 2. Open sunlit North terrace outside the window wall (z = -2-terrace_depth .. -3)
	var terrace_start := mini(16, maxi(0, vx_w - 10))
	for x in range(terrace_start, vx_w + 1):
		for z in range(-2 - terrace_depth, -2):
			vb.set_voxel(x, -2, z, palette["base_slab"])
			var tile_col: Color = palette["terrace"] if ((x + z) % 2 == 0) else palette["wall_outer"]
			vb.set_voxel(x, -1, z, tile_col)
			# Low airy wooden terrace railing along outer edge
			if z == -2 - terrace_depth or x == terrace_start or x == vx_w:
				if (x + z) % 2 == 0:
					vb.set_voxel(x, 0, z, palette["wall_cap"])
					vb.set_voxel(x, 1, z, palette["wall_cap"])
				vb.set_voxel(x, 2, z, palette["wall_outer"])

	# Small sunlit 3-tier green bush on terrace corner
	if vx_w - terrace_start >= 8:
		var bush := terrace_start + 5
		vb.fill_box(bush - 1, 0, -6, bush + 1, 1, -5, Color("#D97A5C"))
		vb.fill_box(bush - 2, 2, -6, bush + 2, 3, -5, Color("#4E8C57"))
		vb.fill_box(bush - 1, 4, -6, bush + 1, 4, -5, Color("#78B86A"))
		vb.set_voxel(bush, 5, -5, Color("#A7D489"))

	# Only leave an opening behind an actual north-facing window.
	var openings := {}
	var window_x := 0.0
	for item in items:
		if not item is Dictionary or item.get("type") != "window":
			continue
		var cell: Array = item.get("grid", [0, 0])
		if int(cell[1]) == 0 and is_zero_approx(wrapf(float(item.get("rotation", 0)), -180, 180)):
			var start := int(cell[0]) * 4
			if openings.is_empty():
				window_x = float(cell[0]) + 1.0
			for i in 8:
				openings[start + i] = true
	for x in range(-2, vx_w + 1):
		for y in range(0, wall_h):
			var is_window_cutout := openings.has(x) and y >= 3 and y <= 8
			if is_window_cutout:
				continue
			var col: Color = palette["wall_lower"] if y < 3 else palette["wall_main"]
			if y == wall_h - 1:
				col = palette["wall_cap"] # two-tone cutaway cap trim
			vb.set_voxel(x, y, -1, col)
			vb.set_voxel(x, y, -2, palette["wall_outer"] if y < wall_h - 1 else palette["wall_cap"])

	# 4. Back-West wall (x = -2..-1) with two-tone cutaway cap trim
	for z in range(-1, vx_d + 1):
		for y in range(0, wall_h):
			var col: Color = palette["wall_lower"] if y < 3 else palette["wall_main"]
			if y == wall_h - 1:
				col = palette["wall_cap"]
			vb.set_voxel(-1, y, z, col)
			vb.set_voxel(-2, y, z, palette["wall_outer"] if y < wall_h - 1 else palette["wall_cap"])

	# Clean bright sky-blue accent line for Space Station theme
	if theme_name == "space_station":
		for x in range(0, vx_w):
			vb.set_voxel(x, 2, -1, Color("#4AA3D6"), true)
		for z in range(0, vx_d):
			vb.set_voxel(-1, 2, z, Color("#4AA3D6"), true)

	root.add_child(vb.build_mesh_node("ShellVoxels", false))
	if visual_style == "upgraded" and theme_name == "cozy_wood":
		var trim := VoxelMeshBuilder.new(0.05)
		for side in 2:
			for n in (grid_d if side == 0 else grid_w) * 20:
				var v := 1 if n % 12 == 0 else 0
				for y in 15:
					var tone := Color("#EAD1A9") if y == 14 else (Color("#508B86") if y < 2 else Color("#B0D9C2"))
					if y == 14 or y < 2 or v > 0:
						for h in (2 if y == 14 else 1):
							trim.set_voxel(h if side == 0 else n, y, n if side == 0 else h, tone)
				trim.set_voxel(0 if side == 0 else n, 48, n if side == 0 else 0, Color("#ECC59C"))
				trim.set_voxel(0 if side == 0 else n, 49, n if side == 0 else 0, Color("#D28B53"))
		root.add_child(trim.build_mesh_node("Joinery"))

	# 5. Swaying sunlit tree-leaf dapple patch on the wooden floor near the window!
	if openings.is_empty():
		return root
	var patch := minf(4.6, mini(grid_w, grid_d))
	var patch_x := clampf(window_x - 2.2, patch * 0.5, grid_w - patch * 0.5)
	var patch_z := minf(2.8, grid_d - patch * 0.5)
	var dapple_shader: Shader = load("res://shaders/sun_dapple_floor.gdshader")
	if dapple_shader != null:
		var dapple_mesh := MeshInstance3D.new()
		dapple_mesh.name = "SunDappleFloor"
		var quad := PlaneMesh.new()
		quad.size = Vector2(patch, patch)
		dapple_mesh.mesh = quad
		dapple_mesh.position = Vector3(patch_x, 0.015, patch_z)
		var dmat := ShaderMaterial.new()
		dmat.shader = dapple_shader
		dmat.set_shader_parameter("sun_tint", Color("#FFF8DF"))
		dmat.set_shader_parameter("intensity", 0.22)
		dmat.set_shader_parameter("sway_speed", 0.32)
		dapple_mesh.material_override = dmat
		dapple_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		root.add_child(dapple_mesh)

	# 6. Gentle sunlit dust motes floating slowly inside the window sunbeam (near-zero GPU cost)
	var motes := CPUParticles3D.new()
	motes.name = "SunlitDustMotes"
	motes.position = Vector3(patch_x, 1.35, patch_z)
	motes.amount = 14
	motes.lifetime = 6.5
	motes.preprocess = 3.0
	motes.emission_shape = CPUParticles3D.EMISSION_SHAPE_BOX
	motes.emission_box_extents = Vector3(patch * 0.48, 0.9, patch * 0.44)
	motes.direction = Vector3(-0.3, 0.25, 0.4)
	motes.spread = 45.0
	motes.gravity = Vector3(0.0, 0.015, 0.0)
	motes.initial_velocity_min = 0.04
	motes.initial_velocity_max = 0.11
	motes.scale_amount_min = 0.6
	motes.scale_amount_max = 1.25
	var mote_mesh := QuadMesh.new()
	mote_mesh.size = Vector2(0.045, 0.045)
	var mote_mat := StandardMaterial3D.new()
	mote_mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mote_mat.billboard_mode = BaseMaterial3D.BILLBOARD_ENABLED
	mote_mat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	mote_mat.albedo_color = Color(1.0, 0.97, 0.84, 0.55)
	mote_mesh.material = mote_mat
	motes.mesh = mote_mesh
	root.add_child(motes)

	return root


# Only swap the decorative surfaces. The active plate, lifting basket, guest
# blanket, cat, user scripts, wrapper and click shapes must keep their identity.
static func refinish(target: Node3D, item: Dictionary, state: Dictionary, style: Dictionary) -> void:
	var kind: String = item.get("type", "")
	if (kind not in SuiteFurniture.KINDS and not Amenities.POSES.has(kind)
			and kind not in ["computer", "bookshelf", "diary", "easel", "storage_box", "photo_wall",
				"bed", "window", "rug", "souvenir_shelf", "potted_plant", "giant_fish_tank"]):
		return
	var fresh := build_item(item, state, style)
	_swap_surfaces(target, fresh)
	if fresh.has_node("HousePhotos") and target.has_node("HousePhotos"):
		_swap_surfaces(target.get_node("HousePhotos"),fresh.get_node("HousePhotos"))
	if fresh.has_node("PaintTray") and target.has_node("PaintTray"):
		_swap_surfaces(target.get_node("PaintTray"), fresh.get_node("PaintTray"))
	fresh.free()


static func _swap_surfaces(target: Node3D, fresh: Node3D) -> void:
	for part in ["MatteMesh", "EmissiveMesh"]:
		var old := target.get_node_or_null(part) as MeshInstance3D
		var next := fresh.get_node_or_null(part) as MeshInstance3D
		if next == null:
			if old != null:
				old.free()
		elif old == null:
			fresh.remove_child(next)
			target.add_child(next)
		else:
			old.mesh = next.mesh
			old.material_override = next.material_override


static func uses_global_style(kind: String) -> bool:
	return kind in ["computer", "bookshelf", "souvenir_shelf", "bed", "diary", "photo_wall",
			"window", "potted_plant", "storage_box", "easel", "rug"]


static func build_item(item_data: Dictionary, state: Dictionary = {}, style: Dictionary = {}) -> Node3D:
	var item_type: String = str(item_data.get("type", "storage_box"))
	if Amenities.POSES.has(item_type):
		return Amenities.build(item_type, state, style)
	if item_type in SuiteFurniture.KINDS:
		return SuiteFurniture.build(item_type, state, style)
	if visual_style == "upgraded":
		match item_type:
			"computer": return StudyCorner.desk(state, style)
			"bookshelf": return StudyCorner.bookcase(item_data, state, style)
			"souvenir_shelf": return StudyCorner.souvenirs(style)
			"bed": return QuietCorner.bed(state, style)
			"diary": return QuietCorner.diary(state, style)
			"photo_wall": return QuietCorner.gallery(item_data, style)
			"window": return SunCorner.window(state, style)
			"potted_plant": return SunCorner.planter(style)
			"storage_box": return SunCorner.storage(state, style)
	match item_type:
		"computer":
			return _build_computer(state, style)
		"bookshelf":
			return _build_bookshelf(item_data, state, style)
		"diary":
			return _build_diary(state, style)
		"easel":
			return _build_easel(item_data, state, style)
		"storage_box":
			return _build_storage_box(state, style)
		"photo_wall":
			return _build_photo_wall(item_data, style)
		"bed":
			return _build_bed(state, style)
		"window":
			return _build_window(state, style)
		"rug":
			return _build_rug({"base":style.rug} if style.has("rug") else style)
		"souvenir_shelf":
			return _build_souvenir_shelf(style)
		"potted_plant":
			return _build_potted_plant(style)
		"giant_fish_tank":
			return _build_giant_fish_tank(style)
		"sunny_cat":
			return _build_sunny_cat()
		"custom":
			return _build_custom_voxels(item_data)
		_:
			return _build_storage_box(state)


static func _build_computer(state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var wood := Color("#D4AE84")         # light honey walnut
	var wood_leg := Color("#C29A6E")
	var cream_silver := Color("#F2F4F7")
	var mint_chair := Color("#C6D8D3")   # sea-salt mint!
	var active: bool = bool(state.get("active", true))

	# Desk legs & bright light-oak desktop (20x10 voxels)
	vb.fill_box(1, 0, 1, 2, 6, 2, wood_leg)
	vb.fill_box(17, 0, 1, 18, 6, 2, wood_leg)
	vb.fill_box(1, 0, 7, 2, 6, 8, wood_leg)
	vb.fill_box(17, 0, 7, 18, 6, 8, wood_leg)
	vb.fill_box(0, 7, 0, 19, 7, 9, wood)

	# Mac Mini / Studio on right
	vb.fill_box(14, 8, 2, 17, 9, 5, cream_silver)
	vb.set_voxel(15, 8, 5, Color("#4AA3D6") if active else Color("#A9C6D9"), active)

	# Sleek iMac / Studio Display
	vb.fill_box(8, 8, 2, 11, 8, 4, cream_silver)
	vb.fill_box(9, 9, 2, 10, 11, 2, cream_silver)
	vb.fill_box(4, 10, 2, 15, 16, 3, Color("#FAF9F5"))
	vb.fill_box(4, 10, 2, 15, 16, 2, cream_silver)

	# Bright daytime sky-blue screen (never dark/cyberpunk!)
	var screen_bg := Color("#D8F1FC") if active else Color("#C8D9E6")
	vb.fill_box(5, 11, 3, 14, 15, 3, screen_bg, active)
	if active:
		vb.fill_box(6, 14, 3, 12, 14, 3, Color("#4AA3D6"), true)
		vb.fill_box(6, 13, 3, 10, 13, 3, Color("#F0A37E"), true)
		vb.fill_box(6, 12, 3, 13, 12, 3, Color("#78B86A"), true)

	# Keyboard, mouse & apricot ceramic mug with tiny warm steam puff
	vb.fill_box(6, 8, 6, 13, 8, 7, Color("#FAF9F5"))
	vb.fill_box(15, 8, 6, 16, 8, 7, Color("#FAF9F5"))
	vb.fill_box(2, 8, 5, 3, 9, 6, Color("#F0A37E"))
	if active:
		vb.set_voxel(2, 11, 5, Color("#FFFDF7"), true)
		vb.set_voxel(3, 12, 5, Color("#FFFDF7"), true)

	# Sea-salt mint desk chair
	vb.fill_box(7, 0, 9, 12, 0, 9, wood_leg)
	vb.fill_box(9, 1, 9, 10, 3, 9, wood_leg)
	vb.fill_box(7, 4, 8, 12, 4, 9, mint_chair)

	return Finish.new(style).mesh(vb, "Computer")


static func _build_bookshelf(item_data: Dictionary, state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var wood := Color("#C9A278")
	var wood_in := Color("#EFE7D8") # bright cream interior backing!
	var reading: bool = bool(state.get("active", false))
	var book_count: int = int(item_data.get("book_count", 14))

	vb.fill_box(0, 0, 0, 19, 18, 1, wood_in)
	vb.fill_box(0, 0, 0, 1, 18, 7, wood)
	vb.fill_box(18, 0, 0, 19, 18, 7, wood)
	for sy in [0, 5, 10, 15, 18]:
		vb.fill_box(1, sy, 1, 18, sy, 7, wood)

	# Cheerful pastel book palette
	var book_colors: Array[Color] = [
		Color("#F0A37E"), Color("#4AA3D6"), Color("#78B86A"),
		Color("#F5C45E"), Color("#C6D8D3"), Color("#E67E6E"),
		Color("#A9C6D9"), Color("#FAF9F5"),
	]
	var shelves := [1, 6, 11]
	var placed := 0
	for s_idx in range(shelves.size()):
		var sy: int = shelves[s_idx]
		var x := 2
		while x <= 16 and placed < book_count:
			var bh: int = 3 + ((placed * 7) % 2)
			var col: Color = book_colors[placed % book_colors.size()]
			vb.fill_box(x, sy, 2, x + 1, sy + bh - 1, 6, col)
			x += 2 + (placed % 2)
			placed += 1

	# Tiny trailing pothos plant on top of bookcase (3-tier green!)
	vb.fill_box(13, 19, 2, 16, 20, 5, Color("#D97A5C"))
	vb.fill_box(12, 21, 2, 17, 22, 6, Color("#4E8C57"))
	vb.fill_box(13, 22, 3, 16, 23, 5, Color("#78B86A"))
	vb.set_voxel(15, 23, 4, Color("#A7D489"))
	vb.set_voxel(17, 20, 6, Color("#78B86A"))
	vb.set_voxel(17, 19, 6, Color("#A7D489"))

	# Open glowing cream book when she's reading!
	if reading:
		vb.fill_box(6, 5, 8, 13, 5, 9, wood)
		vb.fill_box(7, 6, 8, 9, 6, 9, Color("#FFFDF7"), true)
		vb.fill_box(10, 6, 8, 12, 6, 9, Color("#FFF8E8"), true)

	return Finish.new(style).mesh(vb, "Bookshelf")


static func _build_diary(state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var cabinet := Color("#C6D8D3") # sea-salt mint nightstand
	var top_wood := Color("#D9BA93")
	var active: bool = bool(state.get("active", false))

	vb.fill_box(1, 0, 1, 8, 5, 8, cabinet)
	vb.fill_box(1, 6, 1, 8, 6, 8, top_wood)
	vb.set_voxel(4, 2, 9, Color("#F5C45E"))
	vb.set_voxel(4, 4, 9, Color("#F5C45E"))

	# Hardcover Mem0 Diary (sky blue + warm cream pages)
	vb.fill_box(2, 7, 3, 6, 7, 7, Color("#4AA3D6"))
	vb.fill_box(3, 8, 4, 5, 8, 6, Color("#FFFDF7"), active)
	vb.set_voxel(4, 8, 7, Color("#F0A37E")) # peach ribbon

	# Cute mushroom cream desk lamp
	vb.fill_box(7, 7, 2, 8, 9, 3, Color("#FAF9F5"))
	var shade_col := Color("#FFF2C2") if active else Color("#F5C45E")
	vb.fill_box(6, 10, 1, 8, 12, 3, shade_col, active)

	return Finish.new(style).mesh(vb, "Diary")


static func _build_easel(item_data: Dictionary, state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var wood := Color("#C9A278")
	var progress: float = float(state.get("painting_progress", item_data.get("painting_progress", 0.65)))
	progress = clampf(progress, 0.0, 1.0)

	# The legs stay on the floor. Paper, rail and top clamp move together.
	var legs:=VoxelMeshBuilder.new(VOXEL_SIZE)
	# Light beech wood tripod
	legs.fill_box(2, 0, 7, 2, 13, 7, wood)
	legs.fill_box(7, 0, 7, 7, 13, 7, wood)
	legs.fill_box(4, 0, 2, 5, 14, 3, wood)
	vb.fill_box(1, 6, 6, 8, 6, 8, wood)

	# Warm cream canvas
	vb.fill_box(1, 7, 6, 8, 15, 6, Color("#EFE9DC"))
	vb.fill_box(1, 7, 7, 8, 15, 7, Color("#FAF9F5"))

	# A missing grid means a blank canvas. Do not substitute a demonstration picture.
	var custom_pixels = state.get("pixel_grid", item_data.get("pixel_grid", []))

	if custom_pixels is Array and custom_pixels.size() == 8:
		var total_px := 64
		var vis_px := int(round(progress * float(total_px)))
		var p_idx := 0
		for row_i in range(8):
			var y: int = 14 - row_i
			var row_arr = custom_pixels[row_i]
			if row_arr is Array:
				for col_i in range(mini(row_arr.size(), 8)):
					if p_idx < vis_px:
						var hex_str := str(row_arr[col_i])
						if not hex_str.is_empty():
							vb.set_voxel(1 + col_i, y, 7, Color(hex_str), false)
					p_idx += 1

	# Paint palette stool
	legs.fill_box(8, 0, 8, 9, 2, 9, Color("#E6C69C"))
	legs.set_voxel(8, 3, 8, Color("#E67E6E"))
	legs.set_voxel(9, 3, 8, Color("#4AA3D6"))
	legs.set_voxel(8, 3, 9, Color("#F5C45E"))

	var easel := Finish.new(style).mesh(vb, "Easel")
	easel.add_child(Finish.new(style).mesh(legs,"Tripod"))
	var clips:=VoxelMeshBuilder.new(.025)
	clips.fill_box(16,63,23,23,65,32,Color("#704C3D"))
	clips.fill_box(17,63,33,22,64,33,Color("#DCA03F"))
	clips.fill_box(31,24,34,34,28,35,Color("#97714D"))
	clips.fill_box(32,25,36,33,27,36,Color("#F6C15D"))
	easel.add_child(Finish.new(style).mesh(clips,"HeightLatch"))
	# A fixed porcelain still life and an unprinted observation card.
	var vase:=VoxelMeshBuilder.new(0.014)
	vase.fill_box(0,0,32,7,21,39,wood)
	vase.fill_box(0,21,32,8,22,39,Color("#EDC895"))
	vase.fill_box(1,23,33,7,30,38,Color("#E9F6F1"))
	vase.fill_box(2,31,34,6,32,37,Color("#FFFFF5"))
	vase.fill_box(3,33,35,5,35,36,Color("#B5D6CF"))
	vase.fill_box(2,36,34,6,36,37,Color("#FFFFF5"))
	vase.fill_box(4,37,35,4,46,35,Color("#53866D"))
	for i in 4:
		vase.fill_box(5+i,40+i,35,7+i,41+i,36,Color("#58A176"))
		vase.fill_box(2-i,44+i,35,3-i,45+i,36,Color("#8BB36A"))
	vase.fill_box(0,13,39,8,19,39,Color("#FFF2D6"))
	vase.fill_box(3,19,40,5,20,40,Color("#D97956"))
	vase.fill_box(1,15,40,3,16,40,Color("#87BCCB"))
	vase.fill_box(5,15,40,7,16,40,Color("#E1AC5C"))
	var card:=vase.build_mesh_node("WindowCard")
	card.position=Vector3(0.012,0,0.42)
	easel.add_child(card)
	# One unlit print preserves the author's colors independently of furniture dyes.
	var studio := preload("res://scripts/voxel/canvas_surface.gd")
	if custom_pixels is Array and custom_pixels.size() == studio.CANVAS and studio.valid_grid(custom_pixels):
		studio.mount(easel,custom_pixels,progress)
	if visual_style == "upgraded":
		# The frame and storage tray are behind the existing, artwork.
		var rack := VoxelMeshBuilder.new(0.05)
		var walnut := Color("#996041")
		for x in [2, 16]:
			rack.fill_box(x, 0, 9, x + 1, 30, 10, walnut)
		rack.fill_box(2, 28, 10, 17, 29, 11, walnut)
		rack.fill_box(7, 31, 10, 12, 32, 14, walnut)
		rack.fill_box(8, 32, 12, 11, 32, 15, Color("#E69E43"))
		rack.fill_box(1, 13, 6, 18, 13, 11, walnut)
		for i in 6:
			var paint: Color = [Color("#EE7056"), Color("#FFB73B"), Color("#78BB5F"),
					Color("#56CAAF"), Color("#5682C6"), Color("#B080BC")][i]
			rack.fill_box(2 + i*2, 14, 7, 3 + i*2, 15, 8, paint)
		rack.fill_box(14, 14, 7, 17, 18, 10, Color("#568887"))
		for j in 3:
			rack.fill_box(14+j, 19, 8, 14+j, 22+j, 8, walnut)
			rack.set_voxel(14+j, 23+j, 8, Color("#FFBE64"))
		easel.add_child(Finish.new(style).mesh(rack, "PaintTray"))
	return easel


static func _build_storage_box(state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var crate := Color("#D9BA93")
	var trim := Color("#C29A6E")
	var metal := Color("#FAF9F5")
	var active: bool = bool(state.get("active", false))

	vb.fill_box(1, 0, 1, 14, 7, 8, crate)
	vb.fill_box(1, 0, 1, 14, 0, 8, trim)
	vb.fill_box(1, 7, 1, 14, 7, 8, trim)
	vb.fill_box(6, 5, 8, 9, 6, 9, metal)

	# Clean white/mint home NAS mini-tower!
	vb.fill_box(15, 0, 2, 19, 6, 7, Color("#FAF9F5"))
	vb.fill_box(15, 0, 2, 19, 0, 7, Color("#C6D8D3"))
	vb.set_voxel(16, 5, 7, Color("#4AA3D6") if active else Color("#78B86A"), true)
	vb.set_voxel(17, 5, 7, Color("#78B86A"), true)

	return Finish.new(style).mesh(vb, "StorageBox")


static func _build_photo_wall(item_data: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var prints:=VoxelMeshBuilder.new(VOXEL_SIZE)
	var count: int = mini(int(item_data.get("photo_count", 4)), 4)
	var frame_col := Color("#C9A278")

	var frames := [
		[11, 3, 6, 5, Color("#8CC5F2"), Color("#F5C45E")],
		[10, 11, 7, 6, Color("#C6D8D3"), Color("#F0A37E")],
		[12, 20, 6, 5, Color("#A7D489"), Color("#4AA3D6")],
		[5, 14, 5, 4, Color("#F4ECCD"), Color("#E67E6E")],
	]
	for i in range(count):
		var f: Array = frames[i]
		var fy: int = f[0]
		var fz: int = f[1]
		var fw: int = f[2]
		var fh: int = f[3]
		var c1: Color = f[4]
		var c2: Color = f[5]
		prints.fill_box(0, fy, fz, 0, fy + fh, fz + fw, frame_col)
		prints.fill_box(1, fy + 1, fz + 1, 1, fy + fh - 1, fz + fw - 1, c1)
		prints.fill_box(1, fy + 1, fz + 2, 1, fy + 2, fz + fw - 2, c2)

	vb.fill_box(0,5,11,1,9,18,Color("#db6956"))
	vb.fill_box(1,8,12,1,8,17,Color("#24394a"))
	vb.fill_box(1,6,13,1,7,16,Color("#fff6d8"))
	vb.fill_box(0,4,9,1,4,20,frame_col)
	var wall:=Finish.new(style).mesh(vb, "PhotoWall")
	if count>0: wall.add_child(Finish.new(style).mesh(prints,"HousePhotos"))
	return wall


static func _build_bed(state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var wood := Color("#C9A278")
	var sheet := Color("#FAF9F5")
	var duvet := Color("#A9D6E5")      # airy mineral-water pastel blue!
	var duvet_fold := Color("#D6EAF4")
	var pillow_a := Color("#FAF9F5")
	var pillow_b := Color("#F0A37E")   # warm apricot accent pillow!
	var sleeping: bool = bool(state.get("active", false))

	vb.fill_box(1, 0, 1, 18, 3, 28, wood)
	vb.fill_box(1, 4, 1, 18, 10, 2, wood)
	vb.fill_box(2, 4, 3, 17, 5, 27, sheet)

	vb.fill_box(3, 6, 3, 9, 7, 7, pillow_a)
	vb.fill_box(11, 6, 3, 16, 7, 7, pillow_b)

	vb.fill_box(2, 6, 9, 17, 7, 27, duvet)
	vb.fill_box(2, 6, 9, 17, 7, 11, duvet_fold)

	if sleeping:
		vb.fill_box(8, 9, 2, 11, 9, 2, Color("#FFF4CC"), true)

	# Cute pair of mineral-water blue slippers beside the bed
	vb.fill_box(19, 0, 12, 19, 0, 14, Color("#7BC8F6"))
	vb.fill_box(19, 0, 16, 19, 0, 18, Color("#7BC8F6"))

	if visual_style == "upgraded":
		for x in range(2, 18):
			for z in range(12, 28):
				var col := Color("#49B2C0")
				if x % 5 == 0 or z % 5 == 0:
					col = Color("#80D8D7")
				if x % 5 == 0 and z % 5 == 0:
					col = Color("#FFFAE3")
				vb.set_voxel(x, 7, z, col)
		vb.fill_box(2, 7, 25, 17, 7, 26, Color("#F9BF63"))

	return Finish.new(style).mesh(vb, "Bed")


static func _build_window(state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var frame := Color("#FAF9F5")
	var curtain := Color("#F7F4EC") # sheer warm cream curtains
	var sky_color: Color = state.get("sky_color", Color("#9FD8FA"))

	# Clean bright window frame + sunlit sky glass
	vb.fill_box(1, 7, 0, 18, 21, 1, frame)
	vb.fill_box(2, 8, 1, 17, 20, 1, sky_color, true)
	vb.fill_box(9, 8, 1, 10, 20, 1, frame)
	vb.fill_box(2, 14, 1, 17, 14, 1, frame)
	vb.fill_box(0, 6, 1, 2, 21, 2, curtain)
	vb.fill_box(17, 6, 1, 19, 21, 2, curtain)

	if visual_style == "upgraded":
		for x in range(2, 18):
			var h := 9 + roundi(sin(float(x) * 0.62) * 2.0) + 2
			for y in range(8, 21):
				if y == 14 or x == 9 or x == 10:
					continue
				var col := Color("#61BCEA") if y > h else Color("#6BC698")
				if y < 10:
					col = Color("#388A75")
				if (y == 17 and x in [4, 5, 6, 7, 12, 13, 14]) or (x in [5, 6] and y == 18):
					col = Color("#FFFEED")
				vb.set_voxel(x, y, 1, col.srgb_to_linear(), true)
		vb.fill_box(-1, 6, 0, 20, 6, 4, Color("#B0714B"))
		vb.fill_box(-1, 22, 1, 20, 22, 2, Color("#B0714B"))
		for k in 2:
			for y in range(7, 22):
				for i in (4 if y > 18 else (2 if y > 11 and y < 15 else 3)):
					vb.set_voxel(i if k == 0 else 19 - i, y, 3 if i % 2 == 0 else 2, Color("#FFBA43") if y == 12 else (Color("#2FA5A0") if i % 2 == 0 else Color("#87D0C5")))

	return Finish.new(style).mesh(vb, "Window")


static func _build_rug(style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	# Cream-ivory & sea-salt mint cozy woven rug (30x30)
	vb.fill_box(1, 0, 1, 28, 0, 28, Color("#F4EFE4"))
	vb.fill_box(3, 0, 3, 26, 0, 26, Color("#C6D8D3"))
	vb.fill_box(6, 0, 6, 23, 0, 23, Color("#FAF9F5"))
	vb.fill_box(11, 0, 11, 18, 0, 18, Color("#F5C45E"))
	if visual_style == "upgraded":
		for x in range(30):
			for z in range(30):
				var i := mini(x, 29 - x)
				var j := mini(z, 29 - z)
				var dist := mini(i, j)
				if i+j<4: continue
				var color := Color("#377B7B") if (x+2*z)%5 else Color("#408684")
				if dist == 0:
					if (i+j)%2 == 0: continue
					color = Color("#FFE6B2")
				elif dist == 1 or i+j==4:
					color = Color("#FCE5B7")
				elif dist == 2:
					color = Color("#C49052") if (i+j)%4==1 else Color("#F6D599")
				elif (i == 6 and j in [5,6,7]) or (i in [5,7] and j == 6):
					color = Color("#FFEEB7")
				elif dist>3 and (11*x+7*z)%31==0:
					color = Color("#9FC4AC")
				# A small woven whale, with a spout and cream belly.
				if x>=7 and x<23 and z>=9 and z<20:
					var mark: String = ["....cc.cc.......",".....c.c........","......c.........","....bbbb....b..b","..bbbbbbbb..bbbb",".bbbbbbbbbb..bb.","bbbbbbbbbbbbbb..","bbbcbbbbbbbbbb..","bbb.bbbbbbbb....",".cccccccccc.....","...cccccc......."][z-9][x-7]
					if mark == "b": color = Color("#1F4967")
					if mark == "c": color = Color("#FFE9BE")
					if x==10 and z==17: color=Color("#14243B")
				vb.set_voxel(x, 0, z, color)
	var rug := Finish.new(style).mesh(vb, "Rug")
	if visual_style == "upgraded":
		rug.scale.y = 0.24
	return rug


static func _build_souvenir_shelf(style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var wood := Color("#C9A278")
	vb.fill_box(1, 0, 1, 8, 7, 8, wood)
	vb.fill_box(2, 8, 2, 7, 8, 7, Color("#FAF9F5"))
	vb.fill_box(4, 9, 4, 5, 12, 5, Color("#F5C45E"))
	vb.fill_box(3, 12, 4, 6, 13, 5, Color("#FFE082"), true)
	return Finish.new(style).mesh(vb, "SouvenirShelf")


static func _build_potted_plant(style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	# Red-terracotta pot + strict 3-tier green foliage (#4E8C57 / #78B86A / #A7D489)
	vb.fill_box(2, 0, 2, 7, 4, 7, Color("#D97A5C"))
	vb.fill_box(3, 4, 3, 6, 4, 6, Color("#8D6E63"))
	vb.fill_box(4, 5, 4, 5, 9, 5, Color("#4E8C57"))
	vb.fill_box(2, 7, 3, 7, 10, 6, Color("#4E8C57"))
	vb.fill_box(3, 10, 2, 6, 12, 7, Color("#78B86A"))
	vb.fill_box(3, 12, 3, 5, 13, 5, Color("#A7D489"))
	return Finish.new(style).mesh(vb, "PottedPlant")


static func _build_sunny_cat() -> Node3D:
	return preload("res://scripts/voxel/cat_rig.gd").build()


static func _build_giant_fish_tank(style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var stand := Color("#FAF9F5")
	var water := Color("#6EC8E8")
	var glow_water := Color("#A8E3F7")
	var sand := Color("#F4E4C1")

	vb.fill_box(1, 0, 1, 18, 4, 28, stand)
	vb.fill_box(2, 5, 2, 17, 5, 27, sand)
	vb.fill_box(2, 6, 2, 17, 14, 27, water, true)
	vb.fill_box(3, 13, 3, 16, 14, 26, glow_water, true)
	vb.fill_box(1, 15, 1, 18, 15, 28, stand)
	vb.fill_box(2, 6, 8, 2, 11, 9, Color("#78B86A"), true)
	vb.fill_box(2, 6, 20, 2, 12, 21, Color("#A7D489"), true)
	vb.fill_box(17, 9, 12, 17, 10, 14, Color("#F0A37E"), true)
	vb.fill_box(17, 11, 21, 17, 11, 23, Color("#F5C45E"), true)

	return Finish.new(style).mesh(vb, "GiantFishTank")


static func _build_custom_voxels(item_data: Dictionary) -> Node3D:
	var vb := VoxelMeshBuilder.new(VOXEL_SIZE)
	var voxels: Array = item_data.get("voxels", [])
	for entry in voxels:
		if entry is Array and entry.size() >= 4:
			var x := int(entry[0])
			var y := int(entry[1])
			var z := int(entry[2])
			var col := Color(str(entry[3]))
			var emit: bool = entry.size() >= 5 and bool(entry[4])
			vb.set_voxel(x, y, z, col, emit)
	return vb.build_mesh_node("CustomVoxelItem")
