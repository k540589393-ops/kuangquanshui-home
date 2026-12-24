extends Control

signal view_requested
signal gallery_requested

const Studio := preload("res://scripts/integrations/art_studio.gd")
const INK := Color("#183e4c")
const TEAL := Color("#16685f")
var capture_blocked := false
var _studio
var share := preload("res://scripts/ui/work_invitation_panel.gd").new()
var _snapshot := {}
var _words: Label
var _later: Button
var _decline: Button
var _supply: Button
var _changed := false
var _card := PanelContainer.new()
var _picker := FileDialog.new()
var _topic := LineEdit.new()
var _grid := []
var _paintings := []
var _index := 0
var _cursor := -1
var _delay := 0.0
var _poll := 0.0
var _stamp := ""
var _sample: TextureRect
var _picture: TextureRect
var _title: Label
var _stats: Label
var _hint: Label
var _replay: Button
var _post: Button
var _large := ColorRect.new()
var _detail: TextureRect
var _zoom: Button
var _font := SystemFont.new()


func _style(fill: Color, radius := 10, pad := 8) -> StyleBoxFlat:
	var s := StyleBoxFlat.new()
	s.bg_color = fill
	s.set_corner_radius_all(radius)
	s.set_content_margin_all(pad)
	return s


func _label(parent: Control, caption: String, pt: int, ink := INK) -> Label:
	var label := Label.new()
	label.text = caption
	label.add_theme_font_override("font",_font)
	label.add_theme_font_size_override("font_size",pt)
	label.add_theme_color_override("font_color",ink)
	label.clip_text = true
	label.size_flags_horizontal = SIZE_EXPAND_FILL
	parent.add_child(label)
	return label


func _button(parent: Control, caption: String, action: Callable, primary := false) -> Button:
	var b := Button.new()
	b.text = caption
	b.custom_minimum_size = Vector2(70,36)
	b.add_theme_font_override("font",_font)
	b.add_theme_font_size_override("font_size",16)
	for state in ["normal","hover","pressed","disabled","focus"]:
		var color := TEAL if primary else Color("#dcefe8")
		if state == "hover":
			color = color.lightened(0.12)
		elif state == "disabled":
			color = Color("#bdc9c3")
		b.add_theme_stylebox_override(state,_style(color))
		b.add_theme_color_override("font_color" if state=="normal" else "font_"+state+"_color",Color.WHITE if primary else INK)
	b.pressed.connect(action)
	parent.add_child(b)
	return b


func _row(parent: Control) -> HBoxContainer:
	var row := HBoxContainer.new()
	row.add_theme_constant_override("separation",10)
	parent.add_child(row)
	return row


func _column(parent: Control, fill: Color) -> VBoxContainer:
	var paper := PanelContainer.new()
	paper.add_theme_stylebox_override("panel",_style(fill,14,18))
	paper.size_flags_horizontal = SIZE_EXPAND_FILL
	parent.add_child(paper)
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation",10)
	paper.add_child(col)
	return col


func _preview(parent: Control, extent: int) -> TextureRect:
	var frame := TextureRect.new()
	frame.custom_minimum_size = Vector2.ONE*extent
	frame.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	frame.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	frame.texture_filter = TEXTURE_FILTER_NEAREST
	frame.size_flags_vertical = SIZE_EXPAND_FILL
	parent.add_child(frame)
	return frame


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
	_card.add_theme_stylebox_override("panel",_style(Color("#fffdf4"),20,20))
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation",14)
	_card.add_child(col)
	var header := _row(col)
	_label(header,"画室   /   矿泉水的画册",24)
	_zoom = _button(header,"放大画作",_enlarge)
	_button(header,"照片廊",func(): gallery_requested.emit())
	_button(header,"看画架",func(): view_requested.emit())
	_button(header,"收起",dismiss)
	var requests := _row(col)
	_words = _label(requests,"",17,TEAL)
	_words.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_words.custom_minimum_size.y = 66
	_later = _button(requests,"稍后",_answer.bind("later"))
	_decline = _button(requests,"婉拒",_answer.bind("declined"))
	_supply = _button(requests,"确认提供此图",_answer.bind("provided"),true)
	var pair := _row(col)
	pair.size_flags_vertical = SIZE_EXPAND_FILL
	var left := _column(pair,Color("#ecf5f0"))
	_label(left,"给她留个灵感",21,TEAL)
	_topic.placeholder_text = "题材可留空，也可以只写题材"
	_topic.max_length = 120
	_topic.custom_minimum_size = Vector2(180,42)
	_topic.add_theme_font_override("font",_font)
	_topic.add_theme_font_size_override("font_size",17)
	_topic.add_theme_color_override("font_color",INK)
	_topic.add_theme_color_override("font_placeholder_color",Color("#697f80"))
	_topic.add_theme_color_override("caret_color",TEAL)
	for state in ["normal","focus"]:
		_topic.add_theme_stylebox_override(state,_style(Color.WHITE))
	left.add_child(_topic)
	_sample = _preview(left,168)
	var select := _row(left)
	_button(select,"选参考图",_browse)
	_button(select,"移除图片",func(): _set_grid([]))
	_hint = _label(left,"",15,TEAL)
	var actions := _row(left)
	_post = _button(actions,"放到画架",_pin,true)
	_button(actions,"撤回灵感",_withdraw)
	var right := _column(pair,Color("#f6efdf"))
	_title = _label(right,"作品",21)
	_picture = _preview(right,248)
	_stats = _label(right,"",16)
	var turn := _row(right)
	_button(turn,"上一幅",func(): _turn(-1))
	_replay = _button(turn,"逐笔回放",_play,true)
	_button(turn,"下一幅",func(): _turn(1))
	_label(col,"她可自选横幅、竖幅或方形画布。参考图保留 64 × 64 色块。",16,TEAL)
	_large.color = Color("#0e242fef")
	add_child(_large)
	_large.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	_large.hide()
	_detail = _preview(_large,0)
	_detail.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	_detail.offset_top = 56
	_detail.offset_bottom = -24
	_detail.offset_left = 20
	_detail.offset_right = -20
	var back := _button(_large,"返回画册",_large.hide)
	back.position = Vector2(18,12)
	_picker.access = FileDialog.ACCESS_FILESYSTEM
	_picker.file_mode = FileDialog.FILE_MODE_OPEN_FILE
	_picker.use_native_dialog = true
	_picker.title = "选择一张画室参考图"
	_picker.filters = PackedStringArray(["*.png,*.jpg,*.jpeg,*.webp ; PNG、JPEG、WebP"])
	add_child(_picker)
	_picker.file_selected.connect(import_reference)
	share.setup(self)
	resized.connect(_place)
	_card.minimum_size_changed.connect(_place)


func _place() -> void:
	if not visible:
		return
	var unit := clampf(minf((size.x-24)/840.0,(size.y-104)/650.0),0.2,maxf(1.0,size.y/980))
	var panel: PanelContainer = share if share.visible else _card
	panel.size = Vector2(840,650)
	panel.scale = Vector2.ONE*unit
	panel.position = ((size-panel.size*unit)*0.5).round()


func _browse() -> void:
	if visible:
		_picker.popup_centered_ratio(0.75)


func import_reference(path: String) -> void:
	if not visible or _studio == null or not _studio.available() or _changed or _studio.request_view()!=_snapshot:
		return
	_set_grid([])
	_hint.text = "请选择 12 MB 以内的 PNG、JPEG 或 WebP"
	var image:=load_picture(path)
	if image!=null:
		_set_grid(Studio.sample(image))


static func load_picture(path:String) -> Image:
	if path.get_extension().to_lower() not in ["png","jpg","jpeg","webp"]:
		return null
	var file := FileAccess.open(path,FileAccess.READ)
	if file == null or file.get_length() > 12582912 or file.get_length() < 12:
		return null
	var image := Image.new()
	var data := file.get_buffer(file.get_length())
	# Reject oversized PNG dimensions before expanding compressed pixels.
	if path.get_extension().to_lower() == "png":
		if data.size() < 24:
			return null
		var width := 0
		var height := 0
		for i in 4:
			width = (width<<8) + data[16+i]
			height = (height<<8) + data[20+i]
		if width < 1 or height < 1 or width > 16384 or height > 16384 or width*height > 33554432:
			return null
	var err := ERR_FILE_UNRECOGNIZED
	match path.get_extension().to_lower():
		"png": err = image.load_png_from_buffer(data)
		"jpg","jpeg": err = image.load_jpg_from_buffer(data)
		"webp": err = image.load_webp_from_buffer(data)
	if err == OK and not image.is_empty():
		return image
	return null


func _set_grid(grid: Array) -> void:
	_grid = grid
	_sample.texture = Studio.Surface.texture(grid)
	_hint.text = "选好后点上方「确认提供此图」" if _supply.visible else "选好后点下方按钮保存"


func _enlarge() -> void:
	if not _paintings.is_empty():
		_detail.texture = _picture.texture
		_large.show()


func _refresh_request() -> void:
	_snapshot = _studio.request_view()
	_changed = false
	var state: String = _snapshot.get("state","empty")
	var waiting: bool = state in Studio.WAITING
	var card: Dictionary = _studio.guest()
	var occupied := not card.is_empty()
	_later.visible = state=="pending"
	_decline.visible = waiting
	_supply.visible = waiting and not occupied
	_post.visible = not waiting
	_post.disabled = waiting or card.has("request_id")
	_words.text = {"removed":"你已收回参考图","declined":"你已婉拒这次请求","provided":"参考图已放好，由她自己决定是否使用",
			"withdrawn":"她已撤回请求","closed":"她已结束请求"}.get(state,"她的请求   ·   暂无")
	if waiting:
		_words.text = ("稍后回应" if state=="later" else "她的请求") + "   ·   " + _snapshot.text
		_hint.text = "画架已有灵感，请先撤回原卡再回应" if occupied else "选好参考图后点上方「确认提供此图」"


func _answer(choice: String) -> void:
	if not visible or _studio==null or _changed:
		return
	if choice=="provided" and _grid.is_empty():
		_hint.text = "请先在下方选择参考图"
		return
	if not _studio.answer(_snapshot,choice,_topic.text,_grid):
		_hint.text = "未提交，请重新打开画室核对状态"
		return
	_refresh_request()
	if choice=="provided":
		_post.text = "已关联请求"
	_hint.text = "已保存，不会打断她"


func _pin() -> void:
	if visible and _studio != null and not _changed and not _post.disabled and _studio.request_view()==_snapshot:
		if _studio.save_card(_topic.text,_grid):
			_hint.text = "已放好，没有叫她过来"
			_post.text = "替换灵感"
			_refresh_request()
		else:
			_hint.text = "未保存，请检查题材或参考图"


func _withdraw() -> void:
	if visible and _studio != null and _studio.save_card("",[],true):
		_topic.clear()
		_set_grid([])
		_post.text = "放到画架"
		_hint.text = "已撤回，画作不受影响"
		_refresh_request()


func _turn(offset: int) -> void:
	_cursor = -1
	_replay.text = "逐笔回放"
	_replay.disabled = true
	_zoom.disabled = _paintings.is_empty()
	if _paintings.is_empty():
		_title.text = "还没有画作"
		_picture.texture = Studio.Surface.texture([])
		_stats.text = "等她自己落笔"
		return
	_index = posmod(_index+offset,_paintings.size())
	var art: Dictionary = _paintings[_index]
	_title.text = "%d / %d   %s" % [_index+1,_paintings.size(),art.title]
	_picture.texture = Studio.Surface.texture(art.grid)
	_replay.disabled = art.strokes.is_empty()
	var status: String = {"completed":"已完成","paused":"暂存"}.get(art.status,"创作中")
	_stats.text = "%s   ·   %d 笔   ·   %d × %d" % [status,art.strokes.size(),art.grid[0].size(),art.grid.size()]


func _play() -> void:
	if _cursor >= 0:
		_turn(0)
		return
	if _paintings.is_empty():
		return
	_cursor = 0
	_delay = 0
	_picture.texture = Studio.Surface.texture([],_paintings[_index].grid.size(),1.,_paintings[_index].grid[0].size())
	_replay.text = "看原画"


func _process(delta: float) -> void:
	if not visible or share.visible:
		return
	if not _changed and _studio.request_view()!=_snapshot:
		_changed = true
		_words.text = "请求已变化，请重新打开画室核对"
		_later.hide()
		_decline.hide()
		_supply.hide()
		_post.disabled = true
	if _large.visible:
		_detail.texture = _picture.texture
	if _cursor < 0:
		_poll -= delta
		if _poll <= 0:
			_poll = 1.0
			var path := Studio.CANVASES.path_join("active_canvas.json")
			var stamp := FileAccess.get_sha256(path) if FileAccess.file_exists(path) else ""
			if _stamp != stamp:
				_stamp = stamp
				var selected:String = "" if _paintings.is_empty() else _paintings[_index].id
				var fresh:Array = _studio.paintings()
				var found:=fresh.find_custom(func(p): return p.id==selected)
				if _large.visible and found>=0:
					_stamp = "pinned"
					return
				if found<0:
					_large.hide()
					_detail.texture=null
				_paintings = fresh
				_index = maxi(0,found)
				_turn(0)
		return
	_delay -= delta
	if _delay > 0:
		return
	var strokes: Array = _paintings[_index].strokes
	if _cursor >= strokes.size():
		_turn(0)
		return
	var img := _picture.texture.get_image()
	var stroke = strokes[_cursor]
	if stroke is Dictionary:
		var spans = stroke.get("runs",stroke.get("cells",[]))
		var col := Color("#fffcf5")
		if stroke.get("op") != "erase":
			col = Color.from_string(str(stroke.get("color","")),col)
		if spans is Array:
			for cell in spans:
				if not cell is Array or cell.size() < 2 or typeof(cell[0]) not in [TYPE_INT,TYPE_FLOAT] or typeof(cell[1]) not in [TYPE_INT,TYPE_FLOAT]:
					continue
				var x := int(cell[0])
				var y := int(cell[1])
				var w := int(cell[2]) if cell.size() == 3 and typeof(cell[2]) in [TYPE_INT,TYPE_FLOAT] else 1
				if x >= 0 and y >= 0 and y < img.get_height() and w > 0 and w <= img.get_width()-x:
					img.fill_rect(Rect2i(x,y,w,1),col)
	_picture.texture.update(img)
	_cursor += 1
	_stats.text = "笔触回放   ·   %d / %d" % [_cursor,strokes.size()]
	_delay = clampf(9.0/strokes.size(),0.05,0.55)


func refresh_sheets() -> void:
	if not visible or _studio==null: return
	_large.hide()
	_detail.texture=null
	_paintings=_studio.paintings()
	_index=0
	_turn(0)


func present_share() -> void:
	_card.hide()
	capture_blocked = true
	show()
	_place()


func present(studio) -> void:
	_card.show()
	_studio = studio
	_studio.dismiss_notice()
	var card: Dictionary = studio.guest()
	_topic.text = card.get("topic","")
	_set_grid(card.get("grid",[]))
	_post.text = "放到画架" if card.is_empty() else "替换灵感"
	_hint.text = "可选题材或图片" if card.is_empty() else "画架旁已有一张灵感卡"
	_refresh_request()
	_paintings = studio.paintings()
	_index = 0
	_turn(0)
	_poll = 1.0
	var path := Studio.CANVASES.path_join("active_canvas.json")
	_stamp = FileAccess.get_sha256(path) if FileAccess.file_exists(path) else ""
	capture_blocked = true
	show()
	_place()


func dismiss() -> void:
	if not visible:
		return
	share.reset()
	_picker.hide()
	_topic.clear()
	_topic.release_focus()
	_grid = []
	_sample.texture = null
	_large.hide()
	_detail.texture = null
	_picture.texture = null
	_paintings.clear()
	_title.text = ""
	_stats.text = ""
	_cursor = -1
	_studio = null
	_words.text = ""
	_snapshot = {}
	hide()
	if not RenderingServer.frame_post_draw.is_connected(_after_draw):
		RenderingServer.frame_post_draw.connect(_after_draw,CONNECT_ONE_SHOT)


func _after_draw() -> void:
	capture_blocked = visible


func _input(event: InputEvent) -> void:
	if visible and event is InputEventKey and event.pressed and event.keycode == KEY_ESCAPE and not _picker.visible:
		get_viewport().set_input_as_handled()
		if _large.visible:
			_large.hide()
		else:
			dismiss()
