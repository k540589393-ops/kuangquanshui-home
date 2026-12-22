extends Control
## Local camera and light controls. Never issue activities or write appearance.
signal selected(choice: String)
const CELL := 78
var _font := SystemFont.new()
var _plate := StyleBoxFlat.new()
var _active := StyleBoxFlat.new()
var _labels := ["跟随","门厅","全屋","夜景","左转","右转"]
var _current := ""


func _ready() -> void:
	hide()
	_font.font_names = PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	_font.font_weight = 600
	_plate.bg_color = Color("#fff9ebf5")
	_plate.set_corner_radius_all(21)
	_plate.shadow_size = 6
	_plate.shadow_color = Color("#33211c32")
	_active.bg_color = Color("#24425c")
	_active.set_corner_radius_all(17)
	mouse_default_cursor_shape = CURSOR_POINTING_HAND
	size = Vector2(CELL*_labels.size()+8,48)


func sync(allowed: bool, home) -> void:
	var screen := get_viewport_rect().size
	visible = allowed and home._house.active and home.life_sidebar.visible and screen.x >= 720 and screen.y >= 430 and home.audience_panel.bottom_margins().x == 0
	if not visible: return
	var mode := str(home._zone_anchor)
	var label := "日景" if home._house.shell._night else "夜景"
	if mode != _current or label != _labels[3]:
		_current = mode
		_labels[3] = label
		queue_redraw()
	scale = Vector2.ONE * minf(clampf(screen.y/900.,1.,1.4),(home.life_sidebar.position.x-42.)/size.x)
	position = Vector2(22,home.life_sidebar.get_global_rect().end.y-size.y*scale.y).round()


func activate(point: Vector2) -> bool:
	if not is_visible_in_tree() or not get_global_rect().has_point(point): return false
	var local := get_global_transform().affine_inverse()*point
	var col := floori((local.x-4.)/CELL)
	if col in range(_labels.size()): selected.emit(_labels[col])
	return true


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed and event.button_index==MOUSE_BUTTON_LEFT:
		activate(event.global_position)
		accept_event()


func _draw() -> void:
	draw_style_box(_plate,Rect2(Vector2.ZERO,size))
	var which := ["@follow","@entry",""].find(_current)
	for i in _labels.size():
		var x := 4+CELL*i
		if i == which:
			draw_style_box(_active,Rect2(x,4,CELL,40))
		elif i > 0 and which != i-1:
			draw_line(Vector2(x,15),Vector2(x,33),Color("#dad2bd"),1.5)
		draw_string(_font,Vector2(x,30),_labels[i],HORIZONTAL_ALIGNMENT_CENTER,CELL,17,Color("#fff8e6") if i==which else Color("#28445c"))
