extends Control

## A read-only view. The bench, blueprints and room edits belong to the resident.
signal view_requested(room_id: String)

const Showcase := preload("work_showcase.gd")
const FOLDER := "res://data/works/workshop/"
const INK := Color("#193e4b")
const TEAL := Color("#176860")
const MUTED := Color("#526e76")
const GOLD := Color("#d78c39")
var capture_blocked := false
var _card := Control.new()
var _font := SystemFont.new()
var _house
var objects
var packed := preload("packed_panel.gd").new()
var garden := preload("garden_panel.gd").new()
var household := preload("household_panel.gd").new()
var gallery := preload("gallery_panel.gd").new()
var bookshelf := preload("book_panel.gd").new()
var browser := preload("object_browser.gd").new()
var _designs := []
var _room := "workshop"
var _index := 0
var _plan := {}
var _trial := false
var _toggle: Button
var _prev: Button
var _next: Button
var _version := 0
var _stamp := ""
var _delay := 0.0


func _style(fill: Color, radius := 10) -> StyleBoxFlat:
	var s := StyleBoxFlat.new()
	s.bg_color = fill
	s.set_corner_radius_all(radius)
	return s


func _button(x: int, y: int, w: int, caption: String, action: Callable, primary := false) -> Button:
	var b := Button.new()
	b.text = caption
	b.position = Vector2(x,y)
	b.size = Vector2(w,38)
	b.mouse_default_cursor_shape = CURSOR_POINTING_HAND
	b.add_theme_font_override("font",_font)
	b.add_theme_font_size_override("font_size",16)
	for state in ["normal","hover","pressed","focus"]:
		var color := TEAL if primary else Color("#dcefe8")
		b.add_theme_stylebox_override(state,_style(color.lightened(0.1) if state=="hover" else color))
		b.add_theme_color_override("font_color" if state=="normal" else "font_"+state+"_color", Color.WHITE if primary else INK)
	b.pressed.connect(action)
	_card.add_child(b)
	return b


func _ready() -> void:
	hide()
	set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	mouse_force_pass_scroll_events = false
	_font.font_names = PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	var dim := ColorRect.new()
	dim.color = Color("#10283580")
	dim.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	add_child(dim)
	add_child(_card)
	_card.size = Vector2(860,546)
	_card.draw.connect(_paint)
	_button(662,18,92,"看这间",func(): view_requested.emit(_room),true)
	_button(766,18,72,"关闭",dismiss)
	_prev = _button(40,465,86,"上一件",_turn.bind(-1))
	_next = _button(318,465,86,"下一件",_turn.bind(1))
	_button(456,465,86,"上一间",_room_turn.bind(-1))
	_button(734,465,86,"下一间",_room_turn.bind(1))
	_toggle = _button(713,87,107,"看试摆",_switch_plan)
	_button(534,18,114,"使用家具",browse)
	_button(380,18,141,"收起的家具",_packed)
	_card.add_child(packed)
	packed.setup(self)
	_card.add_child(household)
	household.setup(self)
	_card.add_child(garden)
	garden.setup(self)
	_card.add_child(browser)
	browser.setup(self)
	_card.add_child(bookshelf)
	bookshelf.setup(self)
	_card.add_child(gallery)
	gallery.setup(self)
	resized.connect(_place)


func _place() -> void:
	var factor := clampf(minf((size.x-22)/860,(size.y-60)/546),0.2,1.45)
	_card.scale = Vector2.ONE*factor
	_card.position = ((size-_card.size*factor)*0.5).round()


func _read(path: String) -> Dictionary:
	if not FileAccess.file_exists(path) or DirAccess.open(FOLDER).is_link(path.get_file()):
		return {}
	var f := FileAccess.open(path,FileAccess.READ)
	if f == null or f.get_length() > 4194304:
		return {}
	var value = JSON.parse_string(f.get_as_text())
	return value if value is Dictionary else {}


func _sync(force := false) -> void:
	var data := DirAccess.open("res://data")
	if not data or data.is_link("works") or data.is_link("works/workshop"):
		dismiss()
		return
	var files := DirAccess.get_files_at(FOLDER) if DirAccess.dir_exists_absolute(FOLDER) else PackedStringArray()
	var trial := FOLDER+".preview.json"
	var signature := str(files) + (FileAccess.get_sha256(trial) if FileAccess.file_exists(trial) else "")
	var layouts: Dictionary = _house.neighbors.layouts
	for rid in _house.ROOMS:
		signature += "|"+str(layouts[rid].layout_version)
	if not force and signature == _stamp:
		return
	_stamp = signature
	_designs.clear()
	for file in files:
		if file.begins_with(".") or not file.ends_with(".json"):
			continue
		var doc := _read(FOLDER+file)
		if doc.has("design_id") and doc.get("voxels") is Array:
			_designs.append(doc)
	_designs.sort_custom(func(a,b): return str(a.get("created","")) > str(b.get("created","")))
	for rid in _house.ROOMS:
		for item in layouts[rid].items:
			if item.get("type") == "custom" and not item.has("workshop_design") and item.get("voxels") is Array:
				_designs.append(item)
	_plan = _read(trial)
	var target = _plan.get("room_id")
	if target not in layouts or _plan.get("layout_digest") != FileAccess.get_sha256("res://data/"+_house.neighbors._file_name(target)) \
			or _plan.get("world_version") != _version or not _plan.get("view") is Dictionary \
			or _plan.view.get("layout_version") != layouts[target].layout_version+1:
		_plan = {}
	_trial = false
	if force and not _plan.is_empty():
		_room = target
	_turn(0)


func _room_turn(by: int) -> void:
	_room = _house.ROOMS[posmod(_house.ROOMS.find(_room)+by,_house.ROOMS.size())]
	_trial = false
	_turn(0)


func _switch_plan() -> void:
	_trial = not _trial
	_turn(0)


func _turn(by: int) -> void:
	_prev.visible = _designs.size()>1
	_next.visible = _prev.visible
	_toggle.visible = _room == _plan.get("room_id","")
	_toggle.text = "看现状" if _trial else "看试摆"
	_index = posmod(_index+by,maxi(_designs.size(),1))
	_card.queue_redraw()


func _text(x: int,y: int,w: int,caption: String,pt := 17,ink := INK,center := false) -> void:
	_card.draw_string(_font,Vector2(x,y),caption,HORIZONTAL_ALIGNMENT_CENTER if center else HORIZONTAL_ALIGNMENT_LEFT,w,pt,ink)


func _paint() -> void:
	if not visible or not _house or not _house.active:
		return
	_card.draw_style_box(_style(Color("#fffdf4"),20),Rect2(0,0,860,546))
	_text(26,46,300,"工具区   /   矿泉水的手作",23)
	_card.draw_style_box(_style(Color("#f4eddf"),15),Rect2(20,73,402,450))
	_card.draw_style_box(_style(Color("#ebf4ef"),15),Rect2(438,73,402,450))
	_text(40,114,280,"家具图册",20,TEAL)
	if _designs.is_empty():
		_text(36,290,370,"还没有手作家具",19,MUTED,true)
	else:
		var doc: Dictionary = _designs[_index]
		Showcase.paint_model(_card,doc.voxels,Vector2(220,251),214.0)
		_text(32,397,378,str(doc.get("name",doc.get("id","手作"))).left(18),20,INK,true)
		var fp = doc.get("footprint",[1,1])
		var count := 0
		for layout in _house.neighbors.layouts.values():
			for item in layout.items:
				if item == doc or item.get("workshop_design","") == doc.get("design_id","-"):
					count += 1
		_text(32,430,378,"%d × %d 格    ·    %d 体素    ·    已摆 %d 件" % [fp[0],fp[1],doc.voxels.size(),count],16,MUTED,true)
		_text(127,491,190,"%d  /  %d" % [_index+1,_designs.size()],17,TEAL,true)
	var room: Dictionary = _plan.view if _trial else _house.neighbors.layouts[_room]
	_text(456,114,249,("试摆  ·  " if _trial else "现状  ·  ")+str(room.room_name).left(9),19,TEAL)
	_map(room)
	_text(450,430,376,"金色 手作家具    ·    绿色 家具    ·    蓝色 门",15,MUTED,true)
	_text(543,491,190,"%d  /  %d" % [_house.ROOMS.find(_room)+1,_house.ROOMS.size()],17,TEAL,true)


func _map(room: Dictionary) -> void:
	var dims := Vector2(room.grid_size[0],room.grid_size[1])
	var unit := minf(346/dims.x,252/dims.y)
	var origin := Vector2(639,269)-dims*unit*0.5
	for x in int(dims.x):
		for z in int(dims.y):
			_tile(origin,unit,Vector2(x,z),Color("#fdfef8"))
	for item in room.items:
		if item.get("type") in ["window","photo_wall","toilet"] or not item.has("grid"):
			continue
		var fp = item.get("footprint",[1,1])
		var center := Vector2(item.grid[0]+fp[0]*0.5,item.grid[1]+fp[1]*0.5)
		var angle := deg_to_rad(float(item.get("rotation",0)))
		var hand: bool = item.get("type") == "custom" or item.has("workshop_design")
		for x in int(fp[0]):
			for z in int(fp[1]):
				var offset := Vector2(x+0.5-fp[0]*0.5,z+0.5-fp[1]*0.5)
				var point := (center+offset.rotated(-angle)).floor()
				if Rect2(Vector2.ZERO,dims).has_point(point):
					_tile(origin,unit,point,GOLD if hand else Color("#69a397"))
	for door in room.get("doors",room.get("doorways",[])):
		var cell = door.cell if door is Dictionary else door
		_tile(origin,unit,Vector2(cell[0],cell[1]),Color("#68aee0"))


func _tile(origin: Vector2, unit: float, cell: Vector2, fill: Color) -> void:
	_card.draw_style_box(_style(fill,4),Rect2(origin+cell*unit,Vector2.ONE*unit).grow(-1.5))


func _packed() -> void:
	if objects==null or not objects.available(): return
	for child in _card.get_children(): child.hide()
	packed.open()


func browse(uid: String = "") -> void:
	if objects == null or not objects.available():
		return
	var fixtures: Dictionary = objects.fixtures()
	if fixtures.is_empty():
		return
	if uid.is_empty():
		for key in fixtures:
			if fixtures[key].role=="cabinet" and fixtures[key].shared:
				uid=key
				break
		if uid.is_empty():
			uid=fixtures.keys()[0]
	for child in _card.get_children():
		child.hide()
	if fixtures.get(uid,{}).get("role")=="planter":
		garden.open(uid)
	elif fixtures.get(uid,{}).get("role")=="linen":
		household.open(uid)
	elif fixtures.get(uid,{}).get("role")=="gallery":
		gallery.open(uid)
	elif fixtures.get(uid,{}).get("role")=="shelf":
		bookshelf.open(uid)
	else:
		browser.open(uid)


func back() -> void:
	packed.close()
	garden.close()
	household.close()
	browser.close()
	bookshelf.close()
	gallery.close()
	for child in _card.get_children():
		if child!=packed and child!=garden and child!=household and child!=browser and child!=bookshelf and child!=gallery:
			child.show()
	_turn(0)


func present(house, version: int) -> void:
	_house = house
	_version = version
	_room = _house.ROOMS[0]
	for rid in _house.neighbors.layouts:
		for item in _house.neighbors.layouts[rid].items:
			if item.type=="tool_wall":
				_room=rid
	_index = 0
	capture_blocked = true
	show()
	_sync(true)
	_place()


func dismiss() -> void:
	if not visible:
		return
	if packed.visible or garden.visible or household.visible or browser.visible or bookshelf.visible or gallery.visible:
		back()
	hide()
	_house = null
	_designs.clear()
	_plan = {}
	if not RenderingServer.frame_post_draw.is_connected(_after_draw):
		RenderingServer.frame_post_draw.connect(_after_draw,CONNECT_ONE_SHOT)


func _after_draw() -> void:
	capture_blocked = visible


func _process(delta: float) -> void:
	if visible and not packed.visible and not garden.visible and not household.visible and not browser.visible and not bookshelf.visible and not gallery.visible and _house.active:
		_delay -= delta
		if _delay <= 0:
			_delay = 2.0
			_sync()


func _input(event: InputEvent) -> void:
	if visible and event is InputEventKey and event.pressed and event.keycode in [KEY_ESCAPE,KEY_T]:
		if event.keycode==KEY_T and (get_viewport().gui_get_focus_owner() is LineEdit or get_viewport().gui_get_focus_owner() is TextEdit):
			return
		get_viewport().set_input_as_handled()
		dismiss()
