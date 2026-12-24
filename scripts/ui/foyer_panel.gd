extends Control

## Local mailbox. Submitting a note never calls the chat or invitation paths.
var capture_blocked := false
var _box
var _card := PanelContainer.new()
var _list := VBoxContainer.new()
var _scroll := ScrollContainer.new()
var _draft := TextEdit.new()
var _hint: Label
var _send: Button
var _slip:Label
var _flight:Tween
var _font := SystemFont.new()


func _paper(fill: Color, edge: Color, margin: int) -> StyleBoxFlat:
	var style := StyleBoxFlat.new()
	style.bg_color = fill
	style.border_color = edge
	style.set_border_width_all(1)
	style.set_corner_radius_all(14)
	style.set_content_margin_all(margin)
	return style


func _label(text: String, pt: int, color := Color("#21454c")) -> Label:
	var line := Label.new()
	line.text = text
	line.add_theme_font_override("font",_font)
	line.add_theme_font_size_override("font_size",pt)
	line.add_theme_color_override("font_color",color)
	line.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	line.size_flags_horizontal = SIZE_EXPAND_FILL
	return line


func _button(title: String, primary := false) -> Button:
	var btn := Button.new()
	btn.text = title
	btn.custom_minimum_size = Vector2(82,38)
	for state in ["normal","pressed","hover","disabled"]:
		var fill := Color("#166d68") if primary else Color("#e4f1e9")
		if state == "disabled":
			fill = Color("#95b0ab")
		elif state == "hover":
			fill = fill.lightened(0.12)
		btn.add_theme_stylebox_override(state,_paper(fill,fill,6))
		btn.add_theme_color_override("font_"+state+"_color",Color.WHITE if primary else Color("#174546"))
	btn.add_theme_color_override("font_color",Color.WHITE if primary else Color("#174546"))
	btn.add_theme_font_size_override("font_size",17)
	btn.add_theme_font_override("font",_font)
	return btn


func _ready() -> void:
	hide()
	set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	mouse_filter = MOUSE_FILTER_STOP
	mouse_force_pass_scroll_events = false
	_font.font_names = PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	var dim := ColorRect.new()
	dim.color = Color("#10283574")
	dim.set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	add_child(dim)
	add_child(_card)
	_slip=Label.new()
	_slip.text="  ✉   已投进信箱  "
	_slip.mouse_filter=MOUSE_FILTER_IGNORE
	_slip.add_theme_font_override("font",_font)
	_slip.add_theme_font_size_override("font_size",18)
	_slip.add_theme_color_override("font_color",Color("#19645f"))
	_slip.add_theme_stylebox_override("normal",_paper(Color("#fff2c8"),Color("#dfa66c"),10))
	if _slip:_slip.hide()
	add_child(_slip)
	_card.add_theme_stylebox_override("panel",_paper(Color("#fffcf2"),Color("#c6e1da"),20))
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation",10)
	_card.add_child(col)
	var row := HBoxContainer.new()
	col.add_child(row)
	row.add_child(_label("玄关信箱",26))
	var close := _button("收起")
	close.pressed.connect(dismiss)
	row.add_child(close)
	col.add_child(_label("留一张纸条，不会叫醒她。她到玄关取信后，可以按自己的心意回信。",16,Color("#496d68")))
	_scroll.size_flags_vertical = SIZE_EXPAND_FILL
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_scroll.mouse_force_pass_scroll_events = false
	col.add_child(_scroll)
	_list.size_flags_horizontal = SIZE_EXPAND_FILL
	_list.add_theme_constant_override("separation",10)
	_scroll.add_child(_list)
	_draft.placeholder_text = "想留给她的话…"
	_draft.wrap_mode = TextEdit.LINE_WRAPPING_BOUNDARY
	_draft.custom_minimum_size.y = 92
	_draft.add_theme_font_size_override("font_size",18)
	_draft.add_theme_font_override("font",_font)
	_draft.add_theme_color_override("font_color",Color("#254852"))
	_draft.add_theme_color_override("font_placeholder_color",Color("#668482"))
	_draft.add_theme_color_override("caret_color",Color("#12655d"))
	for state in ["normal","focus"]:
		_draft.add_theme_stylebox_override(state,_paper(Color.WHITE,Color("#92c2b6"),9))
	_draft.text_changed.connect(_count)
	col.add_child(_draft)
	var bottom := HBoxContainer.new()
	col.add_child(bottom)
	_hint = _label("",15)
	bottom.add_child(_hint)
	_send = _button("投进信箱",true)
	_send.pressed.connect(_post)
	bottom.add_child(_send)
	resized.connect(_place)
	_card.minimum_size_changed.connect(_place)


func _place() -> void:
	if not visible:
		return
	var area := Rect2(Vector2.ZERO,size)
	if DisplayServer.get_name() != "headless" and get_window().borderless:
		var monitor := DisplayServer.window_get_current_screen()
		var full := DisplayServer.screen_get_size(monitor)
		var rect := DisplayServer.screen_get_usable_rect(monitor)
		if full.x > 0 and full.y > 0 and rect.has_area():
			var ratio := size / Vector2(full)
			area = Rect2(Vector2(rect.position - DisplayServer.screen_get_position(monitor))*ratio,Vector2(rect.size)*ratio)
	var factor := clampf(minf((area.size.x-16)/460.0,(area.size.y-28)/520.0),0.3,maxf(1.0,area.size.y/980))
	_card.scale = Vector2.ONE*factor
	_card.size = Vector2(minf(604,(area.size.x-16)/factor),minf(652,(area.size.y-28)/factor))
	_card.position = (area.position+(area.size-_card.size*factor)*0.5).round()


func present(box) -> void:
	_box = box
	_box.changed.connect(_refresh)
	capture_blocked = true
	show()
	_place()
	_refresh()
	_count()
	_draft.grab_focus()


func _count() -> void:
	var n := _draft.text.length()
	_hint.text = "%d / 400" % n
	_send.disabled = n > 400 or _draft.text.strip_edges().is_empty()


func _post() -> void:
	if not visible or _send.disabled or _box == null:
		return
	if not _box.post(_draft.text):
		_hint.text = "没能保存，纸条还在输入框里"
		return
	_draft.clear()
	_count()
	_hint.text = "已投递，等她来取"
	if _flight:_flight.kill()
	_slip.scale=_card.scale
	_slip.reset_size()
	var extent:=_slip.size*_slip.scale
	var start:=_send.get_global_rect().end-extent
	var end:=_scroll.get_global_rect().get_center()-extent*.5
	_slip.position=start
	_slip.modulate.a=1.
	_slip.show()
	_flight=create_tween()
	_flight.tween_property(_slip,"position",end,.44).set_trans(Tween.TRANS_QUAD).set_ease(Tween.EASE_OUT)
	_flight.tween_interval(.55)
	_flight.tween_property(_slip,"modulate:a",0.,.28)
	_flight.tween_callback(_slip.hide)


var _refresh_id := 0

func _refresh() -> void:
	_refresh_id+=1
	var revision:=_refresh_id
	var scroll:=_scroll.scroll_vertical
	var anchor:=""
	var offset:=0.
	for node in _list.get_children():
		if scroll>0 and anchor=="" and node.position.y+node.size.y>scroll:
			anchor=node.get_meta("letter","")
			offset=scroll-node.position.y
	for node in _list.get_children():
		_list.remove_child(node)
		node.queue_free()
	if not visible or _box == null:
		return
	var letters: Array = _box.guest()
	if letters.is_empty():
		_list.add_child(_label("信箱里还没有纸条。",18))
	letters.sort_custom(func(a,b): return a.at > b.at)
	for note in letters:
		var envelope := PanelContainer.new()
		envelope.add_theme_stylebox_override("panel",_paper(Color("#f4f3e7"),Color("#e8dfca"),12))
		envelope.set_meta("letter",note.id)
		_list.add_child(envelope)
		var content := VBoxContainer.new()
		envelope.add_child(content)
		var flags := "未读" if note.seen == "" else ("已读" if note.reply == "" else "已回信")
		content.add_child(_label(note.at.replace("T"," ").left(16)+"   ·   "+flags,15,Color("#806344")))
		content.add_child(_label(note.text,18))
		if note.reply != "":
			content.add_child(_label("矿泉水的回信   ·   "+note.answered.replace("T"," ").left(16),15,Color("#236862")))
			content.add_child(_label(note.reply,18,Color("#105f5d")))
	if scroll<=0:return
	await get_tree().process_frame
	await get_tree().process_frame
	if not visible or revision!=_refresh_id:return
	for node in _list.get_children():
		if anchor!="" and node.get_meta("letter","")==anchor:
			scroll=roundi(node.position.y+offset)
			break
	_scroll.scroll_vertical=scroll


func dismiss() -> void:
	if not visible:
		return
	if _slip:_slip.hide()
	if _flight:_flight.kill()
	_box.changed.disconnect(_refresh)
	_box = null
	_draft.clear()
	_draft.clear_undo_history()
	_draft.release_focus()
	hide()
	_refresh()
	if not RenderingServer.frame_post_draw.is_connected(_after_draw):
		RenderingServer.frame_post_draw.connect(_after_draw,CONNECT_ONE_SHOT)


func _after_draw() -> void:
	capture_blocked = visible


func _input(event: InputEvent) -> void:
	if visible and event is InputEventKey and event.pressed and event.keycode == KEY_ESCAPE:
		get_viewport().set_input_as_handled()
		dismiss()
