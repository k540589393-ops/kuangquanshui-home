extends Control

# Top-right live activity page card with clickable zoom-to-enlarge modal!
# Shows her REAL active page (Mac workspace code/web/Blender/preview, pixel canvas, or live 3D closeup).
const INK := Color("#214350")
const TEAL := Color("#157974")
const PAPER := Color("#fffaf0")
const W := 348.0
const H := 256.0
const EW := 720.0
const EH := 520.0

signal expanded_changed(is_expanded: bool)

var actor: VoxelCharacter
var life: AutonomyController
var room: RoomBuilder
var scene: SubViewport
var lens: Camera3D
var enabled := true
var expanded := false
var current := ""
var _frame := 0.0
var _age := 0.0
var _font: Font
var _mono: SystemFont
var _style := StyleBoxFlat.new()
var _btn_style := StyleBoxFlat.new()
var _target_type := ""
var _display_mode := ""
var _card_rect := Rect2()
var _backdrop_btn: Button
var _card_btn: Button


func _make_hit_button(pointer_cursor: bool) -> Button:
	var btn := Button.new()
	btn.flat = true
	btn.focus_mode = Control.FOCUS_NONE
	btn.mouse_filter = Control.MOUSE_FILTER_STOP
	if pointer_cursor:
		btn.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	var empty := StyleBoxEmpty.new()
	for st in [&"normal", &"hover", &"pressed", &"focus", &"disabled"]:
		btn.add_theme_stylebox_override(st, empty)
	return btn


func setup(a: VoxelCharacter, controller: AutonomyController, builder: RoomBuilder) -> void:
	actor = a
	life = controller
	room = builder
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	set_anchors_preset(Control.PRESET_FULL_RECT)
	_font = ThemeDB.fallback_font
	_mono = SystemFont.new()
	_mono.font_names = PackedStringArray(["Menlo", "Monaco", "monospace"])
	_style.bg_color = PAPER
	_style.set_corner_radius_all(18)
	_style.shadow_color = Color(0.09, 0.17, 0.24, 0.20)
	_style.shadow_size = 14
	_style.shadow_offset = Vector2(0, 5)
	_btn_style.bg_color = Color("#e2f3ee")
	_btn_style.set_corner_radius_all(10)
	_backdrop_btn = _make_hit_button(false)
	_backdrop_btn.visible = false
	_backdrop_btn.pressed.connect(func() -> void: set_expanded(false))
	add_child(_backdrop_btn)
	_card_btn = _make_hit_button(true)
	_card_btn.visible = false
	_card_btn.pressed.connect(toggle_expanded)
	add_child(_card_btn)
	scene = SubViewport.new()
	scene.size = Vector2i(768, 432)
	scene.render_target_update_mode = SubViewport.UPDATE_DISABLED
	scene.world_3d = actor.get_world_3d()
	scene.gui_disable_input = true
	add_child(scene)
	lens = Camera3D.new()
	lens.cull_mask = 1
	lens.fov = 35.0
	lens.near = 0.06
	scene.add_child(lens)
	lens.current = true
	life.activity_changed.connect(_start)
	visible = false


func _compute_card_rect(screen: Vector2) -> Rect2:
	if expanded:
		var cw := minf(EW, screen.x - 64.0)
		var ch := minf(EH, screen.y - 80.0)
		return Rect2((screen.x - cw) * 0.5, (screen.y - ch) * 0.5, cw, ch)
	var factor := clampf(minf(screen.x/1150.0,minf(screen.x / 1280.0, screen.y / 800.0) * get_window().content_scale_factor), 0.72, 1.15)
	var cw := roundf(W * factor)
	var ch := roundf(H * factor)
	return Rect2(screen.x - cw - 24.0, 68.0, cw, ch)


func _sync_hit_buttons() -> void:
	if _card_btn == null or _backdrop_btn == null:
		return
	var screen := size
	if screen.x <= 0 or screen.y <= 0:
		screen = get_viewport_rect().size
	_card_rect = _compute_card_rect(screen)
	_card_btn.visible = visible and enabled and not current.is_empty()
	_card_btn.position = _card_rect.position
	_card_btn.size = _card_rect.size
	_backdrop_btn.visible = _card_btn.visible and expanded
	_backdrop_btn.position = Vector2.ZERO
	_backdrop_btn.size = screen


func _handle_click_at(pos: Vector2) -> void:
	if not visible or not enabled or current.is_empty():
		return
	_sync_hit_buttons()
	if _card_rect.has_point(pos):
		toggle_expanded()
	elif expanded:
		set_expanded(false)


func set_expanded(flag: bool) -> void:
	if expanded == flag:
		_sync_hit_buttons()
		queue_redraw()
		return
	expanded = flag
	_sync_hit_buttons()
	expanded_changed.emit(expanded)
	queue_redraw()


func toggle_expanded() -> void:
	set_expanded(not expanded)


var resident_blocked:=false


func _start(info: Dictionary) -> void:
	if resident_blocked: return
	current = str(info["item_id"])
	_target_type = str(room.get_item_config(current).get("type", ""))
	if current.is_empty() or _target_type in ["shower","linen_rack"]:
		set_expanded(false)
		current = ""
		visible = false
		_sync_hit_buttons()
		return
	_age = 0.0
	_frame = 0.0


func _unhandled_input(event: InputEvent) -> void:
	if visible and expanded and event is InputEventKey and event.pressed and event.keycode == KEY_ESCAPE:
		set_expanded(false)
		get_viewport().set_input_as_handled()


func _process(delta: float) -> void:
	if actor == null:
		return
	if actor._private_use or life.is_paused or life._waiting_for_arrival or life.current_item_id != current or current.is_empty():
		visible = false
		_sync_hit_buttons()
		return
	if not actor.greeting_active():
		_age += delta
	_frame -= delta
	if _frame > 0.0:
		return
	_frame = 1.0 / 15.0
	visible = enabled
	if not enabled:
		_sync_hit_buttons()
		return
	var screen := get_viewport_rect().size
	size = screen
	position = Vector2.ZERO
	scale = Vector2.ONE
	_sync_hit_buttons()
	modulate.a = smoothstep(0.0, 0.35, _age)
	_display_mode = "closeup"
	if _target_type == "easel":
		_display_mode = "canvas"
	elif _target_type == "computer":
		_display_mode = "code"
	else:
		var item := room.get_item_world_center(current)
		var pos := actor.global_position
		var focus := pos.lerp(item, 0.42) + Vector3.UP * 0.67
		var ahead := (item - pos).normalized()
		var side := Vector3(ahead.z, 0, -ahead.x)
		if side.dot(room.get_room_center() - pos) < 0.0:
			side = -side
		var eye := focus + (side * 2.45 + ahead * 0.26 + Vector3.UP * 1.47)
		if _target_type == "window":
			focus = pos.lerp(item, 0.52) + Vector3.UP
			eye = focus + Vector3(2.38, 1.06, 2.15)
		elif _target_type == "bed":
			eye = focus + Vector3(2.35, 2.15, -1.65)
		elif _target_type == "bookshelf":
			eye = focus + Vector3(2.1, 1.55, 1.25)
		elif _target_type == "sunny_cat":
			eye = focus + Vector3(1.67, 1.05, 2.35)
		if actor.greeting_active():
			focus = pos + Vector3.UP * 0.73
			eye = focus + (get_viewport().get_camera_3d().global_position - focus).normalized() * 2.65
		lens.look_at_from_position(eye, focus, Vector3.UP)
		scene.render_target_update_mode = SubViewport.UPDATE_ONCE
	queue_redraw()


func _tool_step() -> String:
	if actor==null or life==null or _target_type!="computer" or life._active_event_id.is_empty(): return ""
	return actor.tool_step if life._active_reached_target and not actor._is_walking else ""


func _draw_tool(rect:Rect2,step:String) -> void:
	var labels := {"verify":["验证通过","当前版本已保存"],"draft":["草稿已保存","尚未验证"],
		"inspect":["查阅工具卡","用途与当前版本"],"reuse":["调用完成","已收到运行结果"],
		"restore":["版本已恢复","已核对工具文件"],"failure":["检查未通过","查看本次反馈"]}
	var scale_ui:=1.45 if expanded else 1.
	var ink:=Color("#ffca8f") if step=="failure" else Color("#a4f0da")
	draw_rect(rect,Color("#193b46"))
	var unit:=3.*scale_ui
	var x:=rect.get_center().x
	var y:=rect.get_center().y
	preload("bubble_icons.gd").draw(self,"book" if step=="inspect" else "code",Vector2(x-8*unit,y-18*scale_ui),unit,int(_age*2.0))
	var font_size:=int(19*scale_ui)
	var title:String=labels[step][0]
	var width:=_font.get_string_size(title,HORIZONTAL_ALIGNMENT_LEFT,-1,font_size).x
	_text(Vector2(x-width*.5,y-32*scale_ui),title,font_size,ink,rect.size.x-12)
	var detail:String=labels[step][1]
	font_size=int(15*scale_ui)
	width=_font.get_string_size(detail,HORIZONTAL_ALIGNMENT_LEFT,-1,font_size).x
	_text(Vector2(x-width*.5,y+54*scale_ui),detail,font_size,Color("#e6f5f6"),rect.size.x-12)


func _displayed_source() -> String:
	if not visible or _display_mode != "code" or not _tool_step().is_empty():
		return ""
	var project := _load_active_project()
	if not str(project.get("code", "")).strip_edges().is_empty():
		return str(project.get("script_path", "")).get_file()
	var snapshot := _load_computer_live()
	if snapshot.get("mode", "") == "code":
		return str(snapshot.get("source", "")).get_file()
	return ""


func summary() -> Dictionary:
	if resident_blocked: return {}
	return {
		"enabled": enabled,
		"visible": visible,
		"expanded": expanded,
		"item": current,
		"mode": _display_mode,
		"elapsed": snappedf(_age, 0.1),
		"code_file": _displayed_source(),
	}


func _text(at: Vector2, text: String, font_size: int, color: Color, limit: float, fixed := false) -> void:
	draw_string(_mono if fixed else _font, at.round(), text, HORIZONTAL_ALIGNMENT_LEFT, limit, font_size, color)


func _concealed(data:Dictionary) -> bool:
	if life==null or life.get_parent()==null: return false
	var screen=life.get_parent().get("resident_screen")
	return screen!=null and screen.hidden(str(data.get("updated_at",data.get("timestamp",""))))


func _load_active_project() -> Dictionary:
	var p := ProjectSettings.globalize_path("res://data/active_project.json")
	if not FileAccess.file_exists(p):
		return {}
	var parsed = JSON.parse_string(FileAccess.get_file_as_string(p))
	return parsed if parsed is Dictionary and not _concealed(parsed) else {}


func _load_computer_live() -> Dictionary:
	var home := OS.get_environment("HOME")
	if home.is_empty():
		return {}
	var p := preload("res://scripts/integrations/workspace_location.gd").root(home).path_join("state/computer_live.json")
	if not FileAccess.file_exists(p):
		return {}
	var parsed = JSON.parse_string(FileAccess.get_file_as_string(p))
	return parsed if parsed is Dictionary and not _concealed(parsed) else {}


var _art_hash := ""
var _art_data := {}
var _art_texture: Texture2D
var _art_palette := []
var _painted := 0


func _load_active_canvas() -> Dictionary:
	var p := ProjectSettings.globalize_path("res://data/works/canvases/active_canvas.json")
	if not FileAccess.file_exists(p):
		return {}
	var stamp := FileAccess.get_sha256(p)
	if stamp != _art_hash:
		var parsed = JSON.parse_string(FileAccess.get_file_as_string(p))
		_art_hash = stamp
		_art_data = parsed if parsed is Dictionary else {}
		_art_texture = null
	if _concealed(_art_data): return {"concealed":true}
	return _art_data


func _draw() -> void:
	if not visible or current.is_empty():
		return
	var screen := size
	if screen.x <= 0 or screen.y <= 0:
		return

	_card_rect = _compute_card_rect(screen)
	if expanded:
		# Subtle dim backdrop behind enlarged modal
		draw_rect(Rect2(Vector2.ZERO, screen), Color(0.08, 0.16, 0.22, 0.36))

	var ox := _card_rect.position.x
	var oy := _card_rect.position.y
	var cw := _card_rect.size.x
	var ch := _card_rect.size.y

	draw_style_box(_style, _card_rect)
	draw_circle(Vector2(ox + 20, oy + 24), 4.5, Color("#27a593"))

	var active_proj := _load_active_project()
	var comp_live := _load_computer_live()
	var title := life.current_activity_name
	var tool:=_tool_step()
	if not tool.is_empty():
		title="自制工具库"
	elif _display_mode == "code":
		if not active_proj.is_empty() and not str(active_proj.get("name", "")).is_empty():
			title = "造物 · " + str(active_proj.get("name", ""))
		elif not comp_live.is_empty() and not str(comp_live.get("title", "")).is_empty():
			title = str(comp_live.get("title", ""))
		else:
			title = "Mac 工作区 · 待机"
	elif _display_mode == "canvas":
		title = "画架 · 逐笔像素画"
	_text(Vector2(ox + 32, oy + 30), title, 18 if expanded else 15, INK, cw - 125)

	# Zoom / Collapse button pill in card top-right
	var btn_rect := Rect2(ox + cw - 82, oy + 11, 68, 26)
	draw_style_box(_btn_style, btn_rect)
	_text(Vector2(btn_rect.position.x + 11, btn_rect.position.y + 18), "🗗 还原" if expanded else "🔍 放大", 13, TEAL, 58)

	var content_rect := Rect2(ox + 14, oy + 46, cw - 28, ch - 96)
	if not tool.is_empty():
		_draw_tool(content_rect,tool)
	elif _display_mode == "canvas":
		_draw_canvas(content_rect)
	elif _display_mode == "code":
		_draw_code(content_rect)
	else:
		draw_texture_rect(scene.get_texture(), content_rect, false)

	# Bottom caption + subtle progress bar
	var line := life.current_wish_title
	if line.is_empty():
		line = str(life.current_memory.get("thought", ""))
	if line.is_empty():
		line = str(life._pending_task.get("def", {}).get("bubble", "")).strip_edges()
		if line.contains(" "):
			line = line.get_slice(" ", 1)
	if actor.greeting_active():
		line = str(actor.last_greeting.get("text", ""))
	if not tool.is_empty(): line=actor.TOOL_STEPS[tool][1]
	var max_chars := 46 if expanded else 22
	if line.length() > max_chars:
		line = line.left(max_chars - 1) + "…"
	_text(Vector2(ox + 16, oy + ch - 24), line, 15 if expanded else 13, INK, cw - 32)
	var duration := float(life._pending_task.get("def", {}).get("duration", 10))
	draw_rect(Rect2(ox + 16, oy + ch - 12, cw - 32, 3), Color("#dedfd5"))
	draw_rect(Rect2(ox + 16, oy + ch - 12, (cw - 32) * clampf(_age / maxf(duration, 1.0), 0.0, 1.0), 3), Color("#37a59b"))


func _draw_canvas(rect: Rect2) -> void:
	var real_canvas := _load_active_canvas()
	if real_canvas.get("concealed",false):
		_art_texture=null
		draw_rect(rect,PAPER)
		return
	if life!=null and life.kitchen.objects!=null and real_canvas.get("artwork_id")==life.kitchen.objects.clipped():
		_art_texture=null
		draw_rect(rect,PAPER)
		draw_string(_font,rect.position+Vector2(20,42),"画稿已夹起",HORIZONTAL_ALIGNMENT_LEFT,-1,18,INK)
		return
	var st := room.get_item_state(current)
	var cfg := room.get_item_config(current)
	var grid: Array = real_canvas.get("pixels", st.get("pixel_grid", cfg.get("pixel_grid", [])))
	var strokes: Array = real_canvas.get("strokes", [])
	var next_idx := int(real_canvas.get("next_stroke_index", strokes.size() + 1))
	var status_str := str(real_canvas.get("status", "in_progress"))
	var studio := preload("res://scripts/voxel/canvas_surface.gd")
	if _art_texture == null or real_canvas.is_empty():
		if not studio.valid_grid(grid):
			grid = []
		_art_texture = studio.texture(grid)
		_art_palette.clear()
		_painted = 0
		for row in grid:
			for c in row:
				if c != "":
					_painted += 1
					if _art_palette.size() < 8 and not Color(c) in _art_palette:
						_art_palette.append(Color(c))
	draw_rect(rect, Color("#ece7da"))
	var side := _art_texture.get_width()
	var extent := minf(rect.size.y-16,rect.size.x*0.52)
	var origin := rect.position+Vector2(16,(rect.size.y-extent)*0.5)
	draw_texture_rect(_art_texture,preload("res://scripts/voxel/canvas_surface.gd").fit(Rect2(origin,Vector2.ONE*extent),_art_texture),false)
	var ix := origin.x+extent+20
	var status_cn := "创作中" if status_str == "in_progress" else ("已暂停" if status_str == "paused" else "已完成")
	_text(Vector2(ix, rect.position.y + 38), "第 %d 笔 · %s" % [strokes.size(), status_cn], 18 if expanded else 14, TEAL, rect.end.x - ix - 12)
	_text(Vector2(ix, rect.position.y + (76 if expanded else 66)), "%d / %d" % [_painted,side*_art_texture.get_height()], 26 if expanded else 19, INK, rect.end.x - ix - 12, true)
	_text(Vector2(ix, rect.position.y + (108 if expanded else 90)), "下一笔 #%d" % next_idx, 15 if expanded else 12, INK, rect.end.x - ix - 12, true)
	var sw := 14.0 if expanded else 9.0
	var step := 36.0 if expanded else 26.0
	for i in range(_art_palette.size()):
		draw_circle(Vector2(ix + sw + (i % 4) * step, rect.position.y + (152 if expanded else 116) + floori(i / 4.0) * (step - 4)), sw, _art_palette[i])


func _draw_code(rect: Rect2) -> void:
	draw_rect(rect, Color("#193443"))
	var max_lines := 17 if expanded else 5
	var fsize := 14 if expanded else 12
	var lh := 20.0 if expanded else 18.0
	var active_proj := _load_active_project()
	var real_code := str(active_proj.get("code", "")).strip_edges()
	if not real_code.is_empty():
		var lines := real_code.split("\n")
		for idx in range(mini(max_lines, lines.size())):
			var y := rect.position.y + 22.0 + idx * lh
			_text(Vector2(rect.position.x + 10, y), str(idx + 1), fsize - 1, Color("#93b4ba"), 26, true)
			_text(Vector2(rect.position.x + 36, y), lines[idx], fsize, Color("#b5f5db"), rect.size.x - 46, true)
		draw_line(Vector2(rect.position.x + 12, rect.end.y - 34), Vector2(rect.end.x - 12, rect.end.y - 34), Color("#41606c"))
		var stage := str(active_proj.get("stage", "coding"))
		var vcnt := int(active_proj.get("voxel_count", 0))
		var status_line := "阶段:%s · %d 体素 · %s" % [stage, vcnt, str(active_proj.get("proposal", ""))]
		_text(Vector2(rect.position.x + 12, rect.end.y - 12), status_line, fsize, Color("#ffce87"), rect.size.x - 24)
		return
	var comp_live := _load_computer_live()
	var live_lines: Array = comp_live.get("lines", [])
	if not live_lines.is_empty():
		for idx in range(mini(max_lines, live_lines.size())):
			var y := rect.position.y + 22.0 + idx * lh
			_text(Vector2(rect.position.x + 10, y), str(idx + 1), fsize - 1, Color("#93b4ba"), 26, true)
			_text(Vector2(rect.position.x + 36, y), str(live_lines[idx]), fsize, Color("#b5f5db"), rect.size.x - 46, true)
		draw_line(Vector2(rect.position.x + 12, rect.end.y - 34), Vector2(rect.end.x - 12, rect.end.y - 34), Color("#41606c"))
		var st_line := "%s · %s" % [str(comp_live.get("status", "")), str(comp_live.get("source", ""))]
		_text(Vector2(rect.position.x + 12, rect.end.y - 12), st_line, fsize, Color("#ffce87"), rect.size.x - 24)
		return
	_text(Vector2(rect.position.x + 16, rect.position.y + 64), "Mac 工作区空闲中（无进行中的浏览或代码任务）", fsize, Color("#93b4ba"), rect.size.x - 32)
