extends Control

# Local studio card. No movement, dialogue injection or changes to the active work.
const ChildProcess := preload("res://scripts/integrations/child_process.gd")
const BASE := "res://data/showcase/"
const SIZE := Vector2(376, 228)
const INK := Color("#214350")
const TEAL := Color("#12766f")
const DIM := Color("#567177")
const PAPER := Color("#fffcf2")
var _life
var _hud
var _clock := 0.0
var _slot := ""
var _last_attempt := -100.0
var _attempts := 0
var _last_shown := ""
var _processed := ""
var _result := ""
var _until := 0.0
var _record: Dictionary = {}
var _archive: Button
var _close: Button
var _toggle: Button
var _enabled := true
var _history: Array[String] = []
var _index := 0
var _previous: Button
var _next: Button


func _button(label: String, pos: Vector2, callback: Callable) -> Button:
	var button := Button.new()
	button.text = label
	button.position = pos
	button.focus_mode = Control.FOCUS_NONE
	button.add_theme_font_size_override("font_size", 13)
	button.pressed.connect(callback)
	add_child(button)
	return button


var resident_cutoff:=0.0
var resident_blocked:=false


func setup(life, hud) -> void:
	_life = life
	_hud = hud
	size = SIZE
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	_enabled = not FileAccess.file_exists(BASE + "paused")
	_archive = hud._make_btn("在制作品")
	_toggle = hud._make_btn("暂停定时展示" if _enabled else "开启定时展示")
	_archive.pressed.connect(_open_archive)
	_toggle.pressed.connect(_switch)
	for button in [_archive,_toggle]:
		button.focus_mode = Control.FOCUS_NONE
		button.hide()
		hud.work_controls.add_child(button)
	_close = _button("×", Vector2(339, 9), _hide_card)
	_previous = _button("‹", Vector2(274, 9), func(): _browse(1))
	_next = _button("›", Vector2(306, 9), func(): _browse(-1))
	_hide_card()
	visible = false


func summary() -> Dictionary:
	if resident_blocked: return {}
	return {"enabled": _enabled, "slot": _slot, "attempts": _attempts,
			"visible": visible and not _record.is_empty(), "last_shown": _last_shown, "result": _result}


func _switch() -> void:
	var path := BASE + "paused"
	if _enabled:
		DirAccess.make_dir_recursive_absolute(ProjectSettings.globalize_path(BASE))
		var file := FileAccess.open(path, FileAccess.WRITE)
		if file == null:
			return
		file.close()
	elif DirAccess.remove_absolute(ProjectSettings.globalize_path(path)) != OK:
		return
	_enabled = not _enabled
	_toggle.text = "暂停定时展示" if _enabled else "开启定时展示"


func _read(path: String) -> Dictionary:
	if FileAccess.file_exists(path):
		var parsed = JSON.parse_string(FileAccess.get_file_as_string(path))
		if parsed is Dictionary:
			return parsed
	return {}


func _open_archive() -> void:
	_history.clear()
	var dir := DirAccess.open(BASE + "archive")
	if dir:
		for file in dir.get_files():
			if file.ends_with(".json"):
				_history.append(file)
	_history.sort()
	_history.reverse()
	_index = 0
	_browse(0)


func _browse(step: int) -> void:
	if _history.is_empty():
		_show_card({"status":"empty"}, true)
		return
	_index = clampi(_index + step, 0, _history.size() - 1)
	_show_card(_read(BASE + "archive/" + _history[_index]), true)


func _hide_card() -> void:
	_record = {}
	_until = 0
	_close.hide()
	_previous.hide()
	_next.hide()
	queue_redraw()


func _show_card(record: Dictionary, browsing: bool) -> void:
	_record = record
	_until = Time.get_unix_time_from_system() + (300 if browsing else 90)
	_close.show()
	_previous.visible = browsing and _index < _history.size() - 1
	_next.visible = browsing and _index > 0
	_archive.hide()
	_toggle.hide()
	queue_redraw()


func _process(delta: float) -> void:
	if resident_blocked:
		hide()
		_archive.hide()
		_toggle.hide()
		return
	_clock -= delta
	if _clock > 0 or _life == null or DisplayServer.get_name() == "headless":
		return
	_clock = 1.0
	var now := Time.get_unix_time_from_system()
	var screen := get_viewport_rect().size
	scale = Vector2.ONE * minf(1.0, screen.x / 480.0)
	position = Vector2(screen.x - SIZE.x * scale.x - 20, 84)
	visible = _life.recording_allowed and not _life.is_paused
	if not visible:
		_archive.hide()
		_toggle.hide()
		_hide_card()
		return
	var interactive: bool = not _hud.is_hud_hidden()
	var available: bool = not _life.is_silent() and _hud._presence_mode == "available"
	if not _record.is_empty() and (now >= _until or not available):
		_hide_card()
	_archive.visible = interactive and _record.is_empty() and available
	_toggle.visible = interactive and _record.is_empty()
	if not _enabled or not available:
		return
	var local := Time.get_datetime_dict_from_system(false)
	var hour := int(local.hour)
	if hour < 10 or hour > 22 or hour % 2 != 0 or int(local.minute) >= 15:
		return
	var key := "%04d-%02d-%02d-%02d" % [local.year, local.month, local.day, hour]
	if key != _slot:
		_slot = key
		_attempts = 0
	if _processed == key:
		return
	var latest := _read(BASE + "latest.json")
	if latest.get("slot", "") == key:
		_result = str(latest.get("status", ""))
		if latest.get("status") == "ready" and float(latest.get("published_at",0))>resident_cutoff and now - float(latest.get("published_at", 0)) < 90:
			if FileAccess.file_exists(BASE + "seen-" + key):
				_processed = key
				_last_shown = key
				return
			if not _record.is_empty():
				return
			_show_card(latest, false)
			_last_shown = key
			var seen := FileAccess.open(BASE + "seen-" + key, FileAccess.WRITE)
			if seen:
				seen.close()
		_processed = key
		return
	if _attempts < 2 and now - _last_attempt > 90:
		_last_attempt = now
		_attempts += 1
		var script := ProjectSettings.globalize_path("res://brain/work_showcase.py")
		ChildProcess.launch(get_tree(), "/usr/bin/python3", PackedStringArray(["-B", script, str(OS.get_process_id())]))


func _text(x: float, y: float, value: String, pt: int, color: Color, width: float) -> void:
	draw_string(ThemeDB.fallback_font, Vector2(x, y), value, HORIZONTAL_ALIGNMENT_LEFT, width, pt, color)


func _draw() -> void:
	if _record.is_empty():
		return
	var bg := StyleBoxFlat.new()
	bg.bg_color = PAPER
	bg.set_corner_radius_all(18)
	bg.shadow_color = Color(0.07, 0.21, 0.25, 0.15)
	bg.shadow_size = 9
	draw_style_box(bg, Rect2(Vector2.ZERO, SIZE))
	draw_circle(Vector2(21, 23), 5, Color("#ef9457"))
	var stamp := str(_record.get("slot", ""))
	var date := stamp.substr(5, 5) + "  " + stamp.right(2) + ":00" if stamp else ""
	_text(34, 29, "矿泉水的在制作品", 15, TEAL, 137)
	_text(172, 29, date, 13, DIM, 99)
	var card: Dictionary = _record.get("card", {})
	if card.is_empty():
		_text(22, 106, "还没有展示过的在制作品", 19, INK, 332)
		_text(22, 138, "每天 10–22 点，每两小时有一次展示机会。", 14, DIM, 340)
		return
	draw_rect(Rect2(16, 46, 112, 112), Color("#e8eee8"))
	if preload("res://scripts/voxel/canvas_surface.gd").valid_grid(card.get("pixels")):
		var art := preload("res://scripts/voxel/canvas_surface.gd").texture(card.pixels)
		draw_texture_rect(art,preload("res://scripts/voxel/canvas_surface.gd").fit(Rect2(16,46,112,112),art),false)
	elif card.has("voxels"):
		_model(card.voxels)
	elif card.has("lengths"):
		draw_rect(Rect2(16, 46, 112, 112), INK)
		for i in range(card.lengths.size()):
			var length := float(card.lengths[i])
			if length > 0:
				draw_rect(Rect2(24, 53 + i*8, 3 + length*1.14, 4), Color("#84dcc2"))
	_text(144, 66, str(card.title), 18, INK, 217)
	_text(144, 92, str(card.kind) + "  ·  " + str(card.detail), 14, TEAL, 221)
	_text(144, 116, str(card.changes), 13, DIM, 218)
	var symbols: Array = card.get("symbols", [])
	var tag := "版本 " + str(card.version).left(8) if symbols.is_empty() else "  ·  ".join(symbols)
	_text(144, 144, tag, 13, DIM, 218)
	draw_line(Vector2(16, 170), Vector2(360, 170), Color("#dae5da"))
	draw_multiline_string(ThemeDB.fallback_font, Vector2(18, 191), str(_record.get("caption", "")),
		HORIZONTAL_ALIGNMENT_LEFT, 340, 15, 2, INK)


func _model(voxels: Array) -> void:
	paint_model(self, voxels, Vector2(72,102), 101.0)


static func paint_model(canvas: Control, voxels: Array, origin: Vector2, extent: float) -> void:
	# Isometric projection of the cached, validated geometry, back to front.
	var points: Array = []
	var bounds := Rect2()
	for v in voxels:
		var center := Vector2(v[0]-v[2], (v[0]+v[2])*0.5-v[1])
		if points.is_empty():
			bounds.position = center
		bounds = bounds.expand(center)
		points.append([v[0]+v[2]+v[1], center, Color.from_string(str(v[3]), Color("#16685f"))])
	points.sort_custom(func(a, b): return a[0] < b[0])
	var unit := extent / (maxf(bounds.size.x, bounds.size.y) + 2)
	for p in points:
		var mid: Vector2 = origin + (p[1]-bounds.get_center())*unit
		var a := mid + Vector2(0, -unit)
		var b := mid + Vector2(unit, -unit/2)
		var c := mid + Vector2(-unit, -unit/2)
		var down := Vector2.DOWN * unit
		canvas.draw_colored_polygon(PackedVector2Array([a, b, mid, c]), p[2].lightened(0.18))
		canvas.draw_colored_polygon(PackedVector2Array([c, mid, mid+down, c+down]), p[2])
		canvas.draw_colored_polygon(PackedVector2Array([mid, b, b+down, mid+down]), p[2].darkened(0.22))
