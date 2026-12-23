extends Control

## The same physical facilities in window, interactive desktop and wallpaper.
signal selected(index: int)

const Icons := preload("bubble_icons.gd")
const SYMBOLS := ["cook","offer","paint","box","code","book","wash"]
const LABELS := ["厨房","玄关","画室","工具区","电脑","书架","起居"]
const CELL := 90
var _font := SystemFont.new()
var _plate := StyleBoxFlat.new()


func _ready() -> void:
	hide()
	mouse_default_cursor_shape = CURSOR_POINTING_HAND
	_font.font_names = PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	_font.font_weight = 600
	_plate.bg_color = Color("#fffdf4")
	_plate.border_color = Color("#9accc4")
	_plate.set_border_width_all(2)
	_plate.set_corner_radius_all(17)
	_plate.shadow_size = 5
	_plate.shadow_color = Color("#19384c27")
	size = Vector2(CELL*(LABELS.size()+1)+8,46)


func sync(show_bar: bool, pinned: bool) -> void:
	visible = show_bar
	if not visible:
		return
	var screen := get_viewport_rect().size
	var factor := clampf(screen.y/900,1.0,1.4)
	scale = Vector2.ONE * minf(factor,screen.x/(size.x+28))
	var y := 48 if pinned else 16
	if screen.x < size.x*scale.x+440:
		y = 146 if pinned else 132
	position = Vector2(screen.x-size.x*scale.x-16,y).round()


func activate(point: Vector2) -> bool:
	if not is_visible_in_tree() or not get_global_rect().has_point(point):
		return false
	var local := get_global_transform().affine_inverse()*point
	var col := floori((local.x-4)/CELL)
	if col >= 0 and col <= LABELS.size() and local.y >= 4 and local.y < size.y-4:
		selected.emit(col)
	return true


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed and event.button_index == MOUSE_BUTTON_LEFT:
		activate(event.global_position)
		accept_event()


func _draw() -> void:
	draw_style_box(_plate,Rect2(Vector2.ZERO,size))
	for i in LABELS.size()+1:
		var x := 4+i*CELL
		if i:
			draw_line(Vector2(x,13),Vector2(x,33),Color("#cce3dc"),1.5)
		Icons.draw(self,"look" if i==7 else SYMBOLS[i],Vector2(x+7,12),1.45)
		draw_string(_font,Vector2(x+31,29),"简洁" if i==7 else LABELS[i],HORIZONTAL_ALIGNMENT_LEFT,-1,17,Color("#184b53"))
