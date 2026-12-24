extends Control
## Local read-only HUD. No action, scheduling, consent or persistence APIs.

const LABELS := {"satiety": "饱腹", "energy": "精力", "cleanliness": "清洁", "fun": "乐趣", "company": "陪伴"}
const INK := Color("#214350")
const MUTED := Color("#55747e")
const TEAL := Color("#15837a")
const OFF := "未启用"
const PHRASES := {"satiety":["很饿","有些饿","饱足"],"energy":["疲惫","有点累","有精神"],
	"cleanliness":["不适","不太清爽","清爽"],"fun":["兴致低","平常","兴致好"],"company":["偏低","平常","充足"]}
const CELL := Vector2(112, 52)
const COLORS := {"satiety":"#d78130","energy":"#18966c","cleanliness":"#318dcc","fun":"#9065cf","company":"#de6474"}
# Nine-pixel icons for toast, energy, water, a gamepad and a heart.
const ICONS := {
	"satiety": ["..#####..",".#+++++#.","#++..+++#","#+++++++#",".#+++++#.",".#+++++#.",".#+++++#.",".#######.","........."],
	"energy": ["....###..","...##+...","..##+....",".#######.","...####..","...###...","..###....","..##.....",".#......."],
	"cleanliness": ["....#....","...###...","...#+#...","..##+##..",".#+####..",".#+#####.",".#++####.","..#####..","...###..."],
	"fun": [".........","..##.##..",".#######.",".#+##+##.","#+++###+#","##+##+###","###...###","##.....##","........."],
	"company": [".........",".##...##.","####.####","#+#######","#########",".#######.","..#####..","...###...","....#...."],
}

var _values := {}
var _lines: Array[String] = []
var pinned := false
var _wallpaper := false
var _columns := 5
var _margins := Vector2.ZERO
var _unit := 1.0
var _poll := 0.0
var _font := SystemFont.new()
var _card := StyleBoxFlat.new()
var capture_blocked := false


func _ready() -> void:
	hide()
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	_font.font_names = PackedStringArray(["PingFang SC", "Noto Sans CJK SC"])
	_card.bg_color = Color("#fffcf5")
	_card.border_color = Color("#cce6df")
	_card.set_border_width_all(1)
	_card.set_corner_radius_all(16)
	_card.shadow_color = Color(0.09, 0.17, 0.24, 0.13)
	_card.shadow_size = 10
	_card.shadow_offset = Vector2(0, 4)
	get_viewport().size_changed.connect(_arrange)
	visibility_changed.connect(_check_visibility)


func _check_visibility() -> void:
	if not is_visible_in_tree():
		dismiss()


func dismiss() -> void:
	pinned = false
	_values.clear()
	_lines.clear()
	if not visible:
		return
	hide()
	# /capture_preview can still read the previous viewport until a new frame is drawn.
	if not RenderingServer.frame_post_draw.is_connected(_after_draw):
		RenderingServer.frame_post_draw.connect(_after_draw, CONNECT_ONE_SHOT)


func _after_draw() -> void:
	capture_blocked = visible


func consume(point: Vector2) -> bool:
	if pinned or not is_visible_in_tree() or not get_global_rect().has_point(point):
		return false
	var local := get_global_transform().affine_inverse()*point
	if local.y < 42 and local.x > size.x-115:
		dismiss()
	return true


func toggle() -> void:
	if visible:
		dismiss()
	else:
		_refresh()


func pin(wallpaper: bool) -> void:
	dismiss()
	pinned = true
	_wallpaper = wallpaper
	_refresh()


func set_wallpaper(active: bool) -> void:
	_wallpaper = active
	_arrange()


func avoid_cards(margins: Vector2) -> void:
	if _margins != margins:
		_margins = margins
		_arrange()


func _arrange() -> void:
	if _values.is_empty():
		return
	var screen := get_viewport_rect().size
	if not pinned:
		var extra := 0 if _lines.is_empty() else 32 + 25 * _lines.size()
		size = Vector2(290 if extra == 0 else 396, 58 + 30 * _values.size() + extra)
		var ratio := minf(1.,minf((screen.x - 12) / size.x, (screen.y - 18) / size.y))
		scale = Vector2.ONE * maxf(.01,ratio)
		var x0 := screen.x-size.x-24 if screen.x>=1100 and not _lines.is_empty() else roundf((screen.x-size.x*scale.x)*.5)
		position = Vector2(x0, minf(36, (screen.y-size.y*scale.y)*.5))
		return
	scale = Vector2.ONE
	var factor := clampf(minf(screen.x / 1280.0, screen.y / 800.0) * get_window().content_scale_factor, 0.9, 2.0)
	var bottom := 108.0
	var left := 12.0
	var right := screen.x - 12.0
	if _wallpaper:
		left += _margins.x
		right -= _margins.y
		bottom = 14.0 * factor
		if DisplayServer.get_name() != "headless":
			var monitor := DisplayServer.window_get_current_screen()
			var full := DisplayServer.screen_get_size(monitor)
			var usable := DisplayServer.screen_get_usable_rect(monitor)
			var origin := DisplayServer.screen_get_position(monitor)
			if full.y > 0 and usable.size.y > 0:
				bottom += maxf(0, origin.y + full.y - usable.end.y) * screen.y / full.y
	elif screen.x >= 660:
		# The chat panel and timeline use fixed pixel margins.
		left = 474 if get_parent().get("reading_mode") == true else 382
	elif screen.y >= 460:
		bottom = 250
	if right - left < 210:
		left = 12
		right = screen.x - 12
		bottom = maxf(bottom, 220)
	var columns := clampi(floori(((right - left) / factor - 8) / CELL.x), 1, _values.size())
	if columns < _values.size() and columns >= 3:
		columns = 3
	var extent := Vector2(CELL.x * columns + 8, CELL.y * ceilf(float(_values.size()) / columns) + 4)
	factor = maxf(0.01, minf(factor, minf((right-left) / extent.x, (screen.y - bottom - 10) / extent.y)))
	if _columns != columns or not is_equal_approx(_unit, factor):
		_columns = columns
		_unit = factor
		queue_redraw()
	size = (extent * _unit).floor()
	var x := clampf((screen.x - size.x) * 0.5, left, right - size.x)
	position = Vector2(x, screen.y - bottom - size.y).round()


func _process(delta: float) -> void:
	if visible:
		_poll -= delta
		if _poll <= 0:
			_refresh()


func _refresh() -> void:
	_poll = 0.5
	var old := _lines.duplicate()
	_lines.clear()
	var values := _read_values()
	if values.is_empty():
		dismiss()
		return
	if visible and _values == values and old == _lines:
		if pinned:
			_arrange()
		return
	_values = values
	capture_blocked = true
	_arrange()
	show()
	queue_redraw()


func _read_file(dir: DirAccess, path: String) -> Dictionary:
	if dir == null or dir.is_link(path) or not dir.file_exists(path):
		return {}
	var f := FileAccess.open(dir.get_current_dir().path_join(path), FileAccess.READ)
	if f == null:
		return {}
	# Avoid logging a parse error containing a fragment of the private journal.
	var doc := JSON.new()
	if doc.parse(f.get_as_text()) != OK or not doc.data is Dictionary:
		return {}
	return doc.data


func _number(value: Variant) -> bool:
	return (value is int or value is float) and is_finite(value)


func _read_values() -> Dictionary:
	var project := DirAccess.open("res://")
	if project == null or project.is_link("data"):
		return {}
	var root := DirAccess.open("res://data")
	var policy := _read_file(root, "needs_policy.json")
	if not policy.get("enabled") is bool or not policy.enabled:
		return {}
	var allowed = policy.get("allowed", LABELS.keys())
	var revision = policy.get("revision", 1)
	if (not allowed is Array or allowed.is_empty() or not _number(revision)
			or revision < 1 or revision != floorf(revision) or root.is_link(".needs")):
		return {}
	for key in allowed:
		if not key is String or not LABELS.has(key):
			return {}
	# Match the canonical policy saved by studio.needs, independent of input order.
	var canonical := LABELS.keys().filter(func(key): return key in allowed)
	var mode=policy.get("mode","optional")
	if mode not in ["optional","living"]: return {}
	var state := _read_file(DirAccess.open("res://data/.needs"), "living.json" if mode=="living" else "state.json")
	var saved = state.get("policy")
	if (not _number(state.get("version")) or state.version != 1
			or not state.get("isolated") is bool or state.isolated
			or not saved is Dictionary or saved.get("mode","optional")!=mode or not _number(saved.get("revision")) or saved.revision != revision
			or not saved.get("allowed") is Array or saved.allowed != canonical
			or not state.get("enabled") is Array or not state.get("values") is Dictionary):
		return {}
	for key in state.enabled:
		if not key is String or key not in canonical:
			return {}
	var result := {}
	for key in canonical:
		if key not in state.enabled:
			if pinned:
				result[key] = OFF
			continue
		var value = state.values.get(key)
		if mode=="optional" and key in ["fun", "company"] and not state.values.has(key):
			result[key] = null
		elif _number(value) and value >= 0 and value <= 100:
			result[key] = roundi(value)
		else:
			return {}
	if not pinned and mode == "living":
		_detail(state)
	return result


func _num(row: Dictionary, key: String) -> String:
	var v = row.get(key)
	return str(roundi(v)) if _number(v) and v >= 0 and v < 100000 else "—"


func _dict(row: Dictionary, key: String) -> Dictionary:
	return row[key] if row.get(key) is Dictionary else {}


func _detail(state: Dictionary) -> void:
	var readings := _dict(state,"readings")
	var events := _dict(state,"experience")
	if "satiety" in state.enabled:
		var food := _dict(readings,"satiety")
		var groups := PackedStringArray()
		if food.get("food_groups") is Array:
			for g in ["主食","蛋白","果蔬","甜点","简餐"]:
				if g in food.food_groups: groups.append(g)
		_lines.append("水分  %s     近期饮食  %s" % [_num(food,"water"),"、".join(groups) if groups.size() else "暂无记录"])
		if food.has("meal_minutes_ago"):
			_lines.append("距上次进食  %s 分钟" % _num(food,"meal_minutes_ago"))
	if "energy" in state.enabled:
		var energy := _dict(readings,"energy")
		_lines.append("困意  %s     疲劳  %s     最近休息  %s 分钟" % [_num(energy,"sleepiness"),_num(energy,"strain"),_num(energy,"rest_minutes")])
		if energy.has("bed_minutes"):
			_lines.append("其中在床上  %s 分钟     精力恢复  %s / 小时" % [_num(energy,"bed_minutes"),_num(energy,"recovery_per_hour")])
	if "cleanliness" in state.enabled:
		var clean := _dict(readings,"cleanliness")
		var env := _dict(state,"environment")
		_lines.append("手部  %s     衣物  %s     舒适  %s" % [_num(clean,"hands"),_num(clean,"clothes"),_num(env,"comfort")])
		if env.get("light") in ["灯光","日光","柔光","昏暗"] and env.get("sound") in ["雨声","安静","操作声"]:
			_lines.append("上次所在房间   %s℃  ·  %s  ·  %s  ·  桌上 %s 件" % [_num(env,"warmth"),env.light,env.sound,_num(env,"occupied")])
		if _number(env.get("free_percent")):
			_lines.append("桌面可用位置  %s%%" % _num(env,"free_percent"))
	if "fun" in state.enabled:
		var fun := _dict(events,"fun")
		var growth := _dict(_dict(_dict(state,"details"),"fun"),"growth")
		_lines.append("近一天活动  %s 类     最近同类连续  %s 次" % [_num(fun,"variety"),_num(fun,"repeated")])
		if not growth.is_empty():
			_lines.append("自记兴趣  %s 项     练习记录  %s 类" % [_num(growth,"interests"),_num(growth,"skills")])
	if "company" in state.enabled:
		var social := _dict(events,"company")
		_lines.append("近一天共同经历  %s 次     独处不扣分" % _num(social,"count"))


func _draw() -> void:
	draw_style_box(_card, Rect2(Vector2.ZERO, size))
	if pinned:
		_draw_strip()
		return
	draw_string(_font, Vector2(18, 28), "生活状态", HORIZONTAL_ALIGNMENT_LEFT, -1, 16, INK)
	draw_string(_font, Vector2(size.x-180, 27), "仅本机  ·  N 收起  ×", HORIZONTAL_ALIGNMENT_RIGHT, 162, 12, MUTED)
	var y := 58
	for key in _values:
		draw_string(_font, Vector2(18, y), LABELS[key], HORIZONTAL_ALIGNMENT_LEFT, -1, 14, INK)
		var value = _values[key]
		var label := "未自评" if value == null else "%s  %d" % [PHRASES[key][0 if value<30 else 1 if value<60 else 2],value]
		draw_string(_font, Vector2(size.x-110, y), label, HORIZONTAL_ALIGNMENT_RIGHT, 94, 13, MUTED)
		if value != null:
			draw_line(Vector2(68, y - 5), Vector2(size.x-118, y - 5), Color("#dcece9"), 6, true)
			if value > 0:
				draw_line(Vector2(68, y - 5), Vector2(68 + (size.x-186) * value / 100., y - 5), Color(COLORS[key]), 6, true)
		y += 30
	if not _lines.is_empty():
		draw_line(Vector2(18,y-12), Vector2(size.x-18,y-12), Color("#cce6df"), 1)
		draw_string(_font, Vector2(18,y+8), "生活细节   ·   本机模拟估算", HORIZONTAL_ALIGNMENT_LEFT, -1, 14, TEAL)
		for line in _lines:
			y += 25
			draw_string(_font,Vector2(18,y+8),line,HORIZONTAL_ALIGNMENT_LEFT,size.x-36,15,INK)


func _block(at: Vector2, span: Vector2, color: Color) -> void:
	var corner := (at * _unit).round()
	draw_rect(Rect2(corner, ((at + span) * _unit).round() - corner), color)


func _draw_strip() -> void:
	var i := 0
	for key in _values:
		var row := floori(float(i) / _columns)
		var column := i % _columns
		var count := mini(_columns, _values.size() - row * _columns)
		var offset := Vector2(4 + CELL.x * (column + 0.5 * (_columns - count)), 2 + CELL.y * row)
		var value = _values[key]
		var ink := Color(COLORS[key])
		var label := str(value) if value != null else "未自评"
		var rated := value is int
		if column != 0:
			_block(offset + Vector2(0, 10), Vector2(1, 32), Color("#deebe8"))
		var icon: Array = ICONS[key]
		for y in icon.size():
			for x in icon[y].length():
				var ch: String = icon[y][x]
				if ch != ".":
					var color := ink if ch == "#" else ink.lightened(0.67)
					_block(offset + Vector2(9 + x*2, 10 + y*2), Vector2(2, 2), color)
		draw_string(_font, ((offset + Vector2(32, 24)) * _unit).round(), LABELS[key],
				HORIZONTAL_ALIGNMENT_LEFT, -1, maxi(1, roundi(14 * _unit)), INK)
		draw_string(_font, ((offset + Vector2(62, 24)) * _unit).round(), label,
				HORIZONTAL_ALIGNMENT_RIGHT, 41 * _unit, maxi(1, roundi((16 if rated else 12) * _unit)), INK if rated else MUTED)
		var start := offset + Vector2(10, 35)
		if rated:
			_block(start, Vector2(92, 6), ink.lightened(0.82))
			if value > 0:
				_block(start, Vector2(maxf(1, roundf(value * 0.92)), 6), ink)
		else:
			for j in 10:
				_block(start + Vector2(j*9.5, 1), Vector2(6, 4), Color("#ccdbd9"))
		i += 1
