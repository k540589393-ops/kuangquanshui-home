extends Control
## Private guest controls. The host owns presence, invitations and memory.
signal order_requested(order: Dictionary)

const Art := preload("lounge_art.gd")
enum { SEATS, INVITES, ALBUM, SPOTS }
const TABS := ["坐一会儿", "小邀请", "回忆册", "猫脚印"]
const CLOCK := ["30 分钟", "1 小时", "2 小时", "24 小时"]
const MINUTES := [30, 60, 120, 1440]
const STATES := {
	"pending":"待回应", "accepted":"已约好", "declined":"已婉拒",
	"withdrawn":"已撤回", "expired":"已到期", "ended":"已结束",
}
const FEEDBACK := {
	"invite":"邀请已留下。", "counter":"已提出新的时间。", "accept":"约好了，可以去沙发坐坐。",
	"decline":"已婉拒这次邀请。", "cancel":"已取消这次邀约。",
	"sit":"你坐下了，收起客厅时会离座。", "leave":"你离开了沙发。", "sip":"你喝了自己的茶。",
	"pour":"空杯里添好了茶。", "feed":"给猫碗添了一份零食。", "play":"你挥了挥逗猫棒。",
	"note":"你的卡片已夹进回忆册。", "retract":"已收回你的卡片。",
}
const ERRORS := {
	"unavailable":"客厅暂时不可用。", "write_failed":"保存失败，这次没能送达。",
	"stale_revision":"客厅有变化，请核对后再试。", "invalid_action":"这项操作暂时不可用。",
	"invalid_text":"请检查文字，最多 80 字。", "invalid_minutes":"请重新选择邀请时长。",
	"invite_busy":"已有一张邀请。", "invite_expired":"这张邀请已失效。",
	"not_authorized":"只能处理自己的部分。", "already_seated":"你已经坐下了。", "not_seated":"请先坐下。",
	"tea_ready":"两杯茶都满了。", "no_tea":"你的杯子空了。", "snack_full":"猫碗已经满了。",
	"memory_missing":"找不到这段回忆。", "already_done":"这一步已经完成。",
}
const INK := Color("#183f42")
const TEAL := Color("#157364")
const MUTED := Color("#536d69")
const RUST := Color("#964522")
const CREAM := Color("#fffaf0")
const GOLD := Color("#ffda8d")
const EDGE := Color("#dfdfcd")
const MINT := Color("#dff1e6")

var capture_blocked := false
var _view := {}
var _tab := SEATS
var _duration := 1
var _memory_id := ""
var _pressed_rev := -1
var _pending := ""
var _font := SystemFont.new()
var _bold := SystemFont.new()
var _card := Panel.new()
var _labels := {}
var _buttons := {}
var _page := Control.new()
var _shown := {}
var _boxes := {}
var _icons := {}
var _faces := {}
var _paper := RichTextLabel.new()
var _editor := LineEdit.new()


func _box(fill: Color, line: Color, radius := 9) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = fill
	box.border_color = line
	box.set_border_width_all(1)
	box.set_corner_radius_all(radius)
	return box


func _label(key: String, pt: int, ink: Color, bold := false, parent := _page) -> void:
	var label := Label.new()
	label.mouse_filter = MOUSE_FILTER_IGNORE
	label.clip_text = true
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	label.add_theme_color_override("font_color", ink)
	label.add_theme_font_override("font", _bold if bold else _font)
	label.add_theme_font_size_override("font_size", pt)
	parent.add_child(label)
	_labels[key] = label


func _button(key: String, title: String, parent := _page) -> void:
	var b := Button.new()
	var primary := key in ["sit","pour","feed","invite","note","accept"]
	var accent := key == "close"
	b.text = title
	b.clip_text = true
	b.toggle_mode = key in TABS or key in CLOCK
	b.focus_mode = FOCUS_NONE
	b.mouse_force_pass_scroll_events = false
	b.add_theme_font_override("font", _bold if primary or key in TABS else _font)
	b.add_theme_font_size_override("font_size", 14)
	b.add_theme_stylebox_override("normal", _box(TEAL, TEAL) if primary else (
		_box(Color("#32605c"),Color("#6b9386")) if accent else _box(CREAM, EDGE)))
	b.add_theme_stylebox_override("hover", _box(INK, INK) if primary or accent else _box(MINT, TEAL))
	b.add_theme_stylebox_override("pressed", _box(GOLD, Color("#eeb366")) if key in TABS else _box(MINT, TEAL))
	b.add_theme_stylebox_override("hover_pressed", b.get_theme_stylebox("pressed"))
	b.add_theme_stylebox_override("disabled", _box(Color("#edece4"), EDGE))
	for suffix in ["","_hover","_pressed","_hover_pressed","_disabled"]:
		var color := CREAM if (primary or accent) and suffix in ["","_hover"] else INK
		b.add_theme_color_override("font%s_color" % suffix, MUTED if suffix == "_disabled" else color)
	b.button_down.connect(_remember_revision)
	b.pressed.connect(_click.bind(key))
	parent.add_child(b)
	_buttons[key] = b


func _ready() -> void:
	hide()
	mouse_filter = MOUSE_FILTER_STOP
	mouse_force_pass_scroll_events = false
	_font.font_names = PackedStringArray(["PingFang SC", "Noto Sans CJK SC"])
	_bold.font_names = _font.font_names
	_bold.font_weight = 650
	var frame := _box(CREAM, Color("#e1ba7d"), 16)
	frame.shadow_color = Color(0.12,0.23,0.21,0.26)
	frame.shadow_size = 10
	frame.shadow_offset = Vector2(0,4)
	_card.add_theme_stylebox_override("panel", frame)
	add_child(_card)
	var header := _box(INK, INK, 16)
	header.corner_radius_bottom_left = 0
	header.corner_radius_bottom_right = 0
	var banner := Panel.new()
	banner.name = "Banner"
	banner.add_theme_stylebox_override("panel", header)
	_card.add_child(banner)
	_card.add_child(_page)
	for key in ["seat","tea","bowl"]:
		var tile := Panel.new()
		tile.add_theme_stylebox_override("panel", _box(MINT,Color("#c5dfd0"),12) if key == "seat" else _box(Color("#fffef9"), EDGE, 12))
		_page.add_child(tile)
		_boxes[key] = tile
	for key in ["cat","seat","tea","bowl","letter","photo"]:
		var pic := TextureRect.new()
		pic.mouse_filter = MOUSE_FILTER_IGNORE
		pic.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
		pic.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
		pic.texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
		pic.texture = Art.texture(key)
		_icons[key] = pic
		if key == "cat":
			_faces = {"cat":pic.texture, "nap":Art.texture("nap")}
			_card.add_child(pic)
		else:
			_page.add_child(pic)
	_label("title",22,CREAM,true,_card)
	_label("cat",14,GOLD,false,_card)
	_label("status",13,RUST,false,_card)
	_labels.title.text = "猫咪客厅"
	_labels.status.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	for key in ["seat","tea","bowl","heading"]:
		_label(key,16,INK,true)
		_label(key+"_detail",13,MUTED)
	_label("prompt",14,TEAL,true)
	_label("count",14,MUTED)
	_labels.count.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_button("close","收起",_card)
	for key in TABS:
		_button(key,key,_card)
	for key in CLOCK:
		_button(key,key)
	var titles := {
		"sit":"安静坐下", "leave":"离开沙发", "pour":"摆两杯茶", "sip":"喝我的茶",
		"feed":"添一份零食", "play":"挥挥逗猫棒", "invite":"留下邀请", "counter":"另约时间",
		"accept":"答应", "decline":"婉拒", "cancel":"取消约定", "previous":"上一页", "next":"下一页",
		"note":"夹入卡片", "retract":"收回我的卡",
	}
	for key in titles:
		_button(key,titles[key])
	_setup_paper()
	get_viewport().size_changed.connect(_arrange)
	visibility_changed.connect(_visibility)


func _setup_paper() -> void:
	_paper.bbcode_enabled = false
	_paper.context_menu_enabled = false
	_paper.selection_enabled = false
	_paper.mouse_force_pass_scroll_events = false
	_paper.add_theme_font_override("normal_font", _font)
	_paper.add_theme_font_size_override("normal_font_size", 15)
	_paper.add_theme_color_override("default_color", Color("#5d432f"))
	var paper := _box(Color("#fff0ce"), Color("#f0d59d"))
	paper.set_content_margin_all(12)
	_paper.add_theme_stylebox_override("normal", paper)
	_page.add_child(_paper)
	_editor.max_length = 80
	_editor.context_menu_enabled = false
	_editor.emoji_menu_enabled = false
	_editor.add_theme_font_override("font", _font)
	_editor.add_theme_font_size_override("font_size", 15)
	_editor.add_theme_color_override("font_color", INK)
	_editor.add_theme_color_override("font_placeholder_color", MUTED)
	_editor.add_theme_color_override("caret_color", TEAL)
	var input := _box(Color.WHITE, Color("#94bcb0"))
	input.content_margin_left = 9
	input.content_margin_right = 9
	_editor.add_theme_stylebox_override("normal",input)
	_editor.add_theme_stylebox_override("focus",_box(Color.TRANSPARENT,TEAL))
	_editor.text_changed.connect(_edited)
	_page.add_child(_editor)


func present(view: Dictionary) -> void:
	if not visible:
		capture_blocked = true
		show()
	update_view(view)


func show_notice() -> void:
	if visible and _view.get("available",false):
		_click(TABS[INVITES])


func update_view(view: Dictionary) -> void:
	if not visible or (_view == view and not _view.is_empty()):
		return
	var last_invite: Dictionary = _view.get("invite",{})
	if _view.get("rev") != view.get("rev") or last_invite != view.get("invite",{}):
		_labels.status.text = ""
	_view = view.duplicate(true)
	# snapshot() already removes private text. Never display private context
	# if a caller passes a resident-side record by mistake.
	for memory in _view.get("memories",[]):
		if memory.has("share"):
			if memory.share != true:
				memory.resident_note = ""
			memory.erase("share")
	if not _view.get("available",false):
		_view = {"available":false}
		_clear_editor()
		_memory_id = ""
		_paper.text = ""
	elif _tab == ALBUM and not _memory_id.is_empty() and _memory_index() == -1:
		_clear_editor()
		_memory_id = ""
		_labels.status.text = ERRORS.memory_missing
	elif _tab == INVITES and last_invite != _view.get("invite",{}):
		_clear_editor()
	_arrange()


func show_result(result: Dictionary) -> void:
	if not visible:
		return
	if result.get("ok") == true:
		_labels.status.text = FEEDBACK.get(_pending,"已保存。")
		if _pending in ["invite","counter","note","retract"]:
			_clear_editor()
	else:
		_labels.status.text = ERRORS.get(result.get("error",""),"没能完成，请稍后再试。")
	_pending = ""
	_arrange()


func _clear_editor() -> void:
	_editor.release_focus()
	_editor.text = ""


func _visibility() -> void:
	if not is_visible_in_tree():
		dismiss()


func dismiss() -> void:
	_view.clear()
	_tab = SEATS
	_pending = ""
	_duration = 1
	_pressed_rev = -1
	_memory_id = ""
	_clear_editor()
	_paper.text = ""
	for key in _labels:
		if key != "title":
			_labels[key].text = ""
	if visible:
		hide()
	# The last rendered frame may still contain a private invitation.
	if capture_blocked and not RenderingServer.frame_post_draw.is_connected(_after_draw):
		RenderingServer.frame_post_draw.connect(_after_draw, CONNECT_ONE_SHOT)


func _after_draw() -> void:
	capture_blocked = visible


func _input(event: InputEvent) -> void:
	if not is_visible_in_tree():
		return
	if event is InputEventKey and event.pressed and event.keycode == KEY_ESCAPE:
		get_viewport().set_input_as_handled()
		dismiss()
	if event is InputEventMouseButton and event.double_click and event.pressed:
		for b in _buttons.values():
			if b.is_visible_in_tree() and b.get_global_rect().has_point(event.position):
				get_viewport().set_input_as_handled()
				return


func _remember_revision() -> void:
	_pressed_rev = int(_view.get("rev",-1))


func _edited(value: String) -> void:
	if _tab == ALBUM:
		_buttons.note.disabled = _pending != "" or value.strip_edges().is_empty()


func _memory_index() -> int:
	var entries: Array = _view.get("memories",[])
	for i in entries.size():
		if entries[i].id == _memory_id:
			return i
	return -1


func _click(key: String) -> void:
	if not is_visible_in_tree() or not _buttons[key].is_visible_in_tree() or _buttons[key].disabled:
		return
	if key == "close":
		dismiss()
		return
	if _pending != "" or not _view.get("available",false):
		return
	_labels.status.text = ""
	if key in TABS:
		if _tab != TABS.find(key):
			_clear_editor()
			_memory_id = ""
			_paper.text = ""
			_tab = TABS.find(key)
	elif key in CLOCK:
		_duration = CLOCK.find(key)
	elif _pressed_rev != _view.get("rev"):
		_labels.status.text = ERRORS.stale_revision
	elif key in ["previous","next"]:
		var idx := _memory_index() + (1 if key == "next" else -1)
		_memory_id = _view.memories[idx].id
		_clear_editor()
	else:
		_submit(key)
		return
	_arrange()


func _submit(key: String) -> void:
	var order := {"action":key,"rev":_pressed_rev}
	if key in ["accept","decline","cancel","counter"]:
		order.id = _view.invite.id
	if key in ["invite","counter"]:
		order.minutes = MINUTES[_duration]
		if not _editor.text.strip_edges().is_empty():
			order.text = _editor.text.strip_edges()
	if key in ["note","retract"]:
		order.action = "note"
		order.id = _memory_id
		order.text = "" if key == "retract" else _editor.text.strip_edges()
		if key == "note" and order.text.is_empty():
			return
	_pending = key
	_arrange()
	order_requested.emit(order)


func _time(unix: int) -> String:
	var d := Time.get_datetime_dict_from_unix_time(unix + int(Time.get_time_zone_from_system().bias) * 60)
	return "%02d 月 %02d 日  %02d:%02d" % [d.month, d.day, d.hour, d.minute]


func _place(c: Control, x: float, y: float, w: float, h: float) -> void:
	c.position = Vector2(x,y)
	c.size = Vector2(w,h)
	_shown[c] = true


func _arrange() -> void:
	if not visible:
		return
	_shown.clear()
	var screen := get_viewport_rect().size
	var width := 352.0 if screen.x < 480 else 428.0
	var height := 546.0
	var scale_factor := clampf(minf((screen.x-18)/width, (screen.y-28)/height),0.1,maxf(1.0,screen.y/1140.0))
	_card.size = Vector2(width,height)
	_card.scale = Vector2.ONE * scale_factor
	size = (_card.size * scale_factor).ceil()
	position = ((screen-size)/2).floor()
	if screen.x > 2*size.x+64:
		position.x = floorf(screen.x-size.x-28)
	_place(_card.get_node("Banner"),0,0,width,90)
	_place(_icons.cat,14,12,81,66)
	_place(_labels.title,109,11,width-190,36)
	_place(_buttons.close,width-72,14,56,30)
	_place(_labels.cat,109,48,width-119,27)
	_place(_labels.status,8,502,width-16,32)
	_page.size = _card.size
	var available: bool = _view.get("available",false)
	var cat: String = _view.get("cat",{}).get("label","") if available else ""
	_labels.cat.text = "小橘猫  ·  "+cat if not cat.is_empty() else "小橘猫"
	_icons.cat.texture = _faces.nap if "睡" in cat or "盹" in cat else _faces.cat
	var offer: Dictionary = _view.get("invite",{})
	var incoming: bool = offer.get("author") == "resident" and offer.get("status") == "pending"
	_buttons[TABS[INVITES]].text = "小邀请  •" if incoming else TABS[INVITES]
	for b in _buttons.values():
		b.disabled = b != _buttons.close and (_pending != "" or not available)
	for i in TABS.size():
		var nav: Button = _buttons[TABS[i]]
		nav.set_pressed_no_signal(_tab == i)
		_place(nav,16+i*(width-24)/TABS.size(),104,(width-56)/TABS.size(),35)
	_editor.editable = _pending == "" and available
	if not available:
		_labels.heading.text = ERRORS.unavailable
		_place(_labels.heading,26,164,width-52,40)
	elif _tab == SEATS:
		_seats(width)
	elif _tab == INVITES:
		_invites(width,offer)
	elif _tab==SPOTS:
		_spots(width)
	else:
		_album(width)
	for c in _page.get_children():
		c.visible = _shown.has(c)


func _tile(key: String, y: int, w: float, h: int, title: String, detail: String) -> void:
	_place(_boxes[key],16,y,w-32,h)
	_place(_icons[key],30,y+17,40,36)
	_labels[key].text = title
	_labels[key+"_detail"].text = detail
	var end := w-136 if key == "seat" else w-26
	_place(_labels[key],82,y+9,end-82,28)
	_place(_labels[key+"_detail"],82,y+38,end-82,23)


func _seats(w: float) -> void:
	var here: bool = _view.get("guest_seated",false)
	var resident: bool = _view.get("resident_seated",false)
	var mine: bool = _view.get("guest_tea",false)
	var hers: bool = _view.get("resident_tea",false)
	var snacks: int = _view.get("snacks",0)
	_tile("seat",152,w,72,"你坐在沙发上" if here else "你的座位空着",
		"矿泉水也在座" if resident and here else ("矿泉水在座" if resident else "矿泉水未入座"))
	_place(_buttons.leave if here else _buttons.sit,w-126,168,96,40)
	_tile("tea",234,w,126,"茶几上的两只杯子",
		"你 · %s　 矿泉水 · %s" % ["有茶" if mine else "空杯", "有茶" if hers else "空杯"])
	_buttons.pour.text = "给空杯添茶" if mine or hers else "摆两杯茶"
	_buttons.pour.disabled = _pending != "" or (mine and hers)
	_buttons.sip.disabled = _pending != "" or not (mine and here)
	_tile("bowl",370,w,126,"猫碗里有 %d / 3 份零食" % snacks,"吃不吃、玩不玩，都由猫咪决定。")
	_buttons.feed.disabled = _pending != "" or snacks >= 3
	var half := (w-70)/2
	_place(_buttons.pour,30,303,half,41)
	_place(_buttons.sip,40+half,303,half,41)
	_place(_buttons.feed,30,439,half,41)
	_place(_buttons.play,40+half,439,half,41)
	_hint("同坐、她逗猫或添食时，你在座就能留下回忆。" if here else "坐下后能喝茶。收起客厅时会离座。")


func _hint(line: String) -> void:
	if _labels.status.text == "":
		_labels.status.text = line


func _heading(w: float, icon: String, title: String, detail: String) -> void:
	_place(_icons[icon],20,159,48,44)
	_labels.heading.text = title
	_labels.heading_detail.text = detail
	_place(_labels.heading,80,149,w-98,30)
	_place(_labels.heading_detail,80,180,w-98,26)


func _sheet(w: float, text: String, y: int, h: int) -> void:
	if _paper.text != text:
		_paper.text = text
		_paper.scroll_to_line(0)
	_place(_paper,16,y,w-32,h)


func _spots(w:float) -> void:
	var cat:Dictionary=_view.get("cat",{})
	var rows:Array=cat.get("furniture",[])
	var lines:=PackedStringArray()
	_heading(w,"bowl","小橘猫的落脚处","只记实际跳上去的次数。")
	if rows.is_empty():
		lines.append("客厅还没有手作猫窝或跳台。小橘猫可以照常在原来的软垫上休息。")
	for p in rows:
		var note:="　正在用" if p.uid==cat.get("using_piece") else ("" if p.reachable else "　暂不可达")
		lines.append("%s　%s　%d 次%s" % [p.kind,p.name,int(p.uses),note])
	if not cat.get("recent",[]).is_empty():
		lines.append("\n最近的脚印")
		for row in cat.recent:
			var status:="　已离开" if row.has("left") else ""
			lines.append("%s　%s　%s%s" % [_time(int(row.at)),row.kind,row.name,status])
	_sheet(w,"\n".join(lines),215,272)
	_hint("家具搬走后，之前的脚印仍会保留。")


func _invites(w: float, offer: Dictionary) -> void:
	var status: String = offer.get("status","")
	var active := status in ["pending","accepted"]
	var mine: bool = offer.get("author") == "guest"
	var can_counter: bool = active and (status == "accepted" or not mine)
	var title := "来客厅坐坐吗？"
	var detail := "给矿泉水留一张小邀请"
	var text := "选好邀请保留多久，也可以写一句话。她看见后，可以答应、改约或婉拒。"
	if not offer.is_empty():
		title = ("你的邀请" if mine else "矿泉水的邀请") + "  ·  " + STATES.get(status,"")
		detail = ("保留至 " if active else "原定至 ") + _time(offer.until)
		text = offer.get("note","")
		if text.is_empty():
			text = "这张邀请没有附言。" if active else "可以随时留下新邀请。"
	_heading(w,"letter",title,detail)
	_sheet(w,text,215,95 if not active or can_counter else 191)
	if not active or can_counter:
		_labels.prompt.text = "邀请保留多久？" if not active else "想改约？选个新的时长"
		_place(_labels.prompt,18,317,w-36,25)
		for i in CLOCK.size():
			var b: Button = _buttons[CLOCK[i]]
			b.set_pressed_no_signal(i == _duration)
			var step := (w-26)/4
			_place(b,16+i*step,349,step-6,34)
		_editor.placeholder_text = "改约附言（可选，最多 80 字）" if can_counter else "给矿泉水的附言（可选，最多 80 字）"
		_place(_editor,16,394,w-32,41)
	if not active:
		_place(_buttons.invite,16,451,w-32,43)
	elif status == "pending" and not mine:
		var step := (w-24)/3
		_place(_buttons.accept,16,451,step-8,43)
		_place(_buttons.decline,16+step,451,step-8,43)
		_place(_buttons.counter,16+step*2,451,step-8,43)
	else:
		_buttons.cancel.text = "撤回邀请" if status == "pending" else "取消约定"
		_place(_buttons.cancel,16,451,(w-42)/2 if can_counter else w-32,43)
		if can_counter:
			_place(_buttons.counter,(w+10)/2,451,(w-42)/2,43)
	_hint("约好后，双方仍需自己入座。")


func _album(w: float) -> void:
	var entries: Array = _view.get("memories",[])
	if entries.is_empty():
		_heading(w,"photo","还没有共同回忆","在客厅一起度过的片段会留在这里。")
		_sheet(w,"你坐下后，两个人一起坐一会儿，或是她去猫垫边挥逗猫棒、添零食，都会留下回忆。\n\n有了共同经历，就能在这里给对方留卡片。",215,175)
		return
	if _memory_id.is_empty():
		_memory_id = entries[-1].id
	var i := _memory_index()
	var memory: Dictionary = entries[i]
	var actor: String = {"guest":"你","resident":"矿泉水"}.get(memory.get("author",""),"")
	var title: String = {
		"tea":actor+"喝了茶", "feed":actor+"给猫碗添了零食", "play":actor+"挥了挥逗猫棒",
	}.get(memory.kind,"一起坐在沙发上")
	_heading(w,"photo",title,_time(memory.at))
	var mine: String = memory.get("guest_note","")
	var hers: String = memory.get("resident_note","")
	var lines: PackedStringArray = []
	if not hers.is_empty():
		lines.append("矿泉水的卡片\n"+hers)
	if not mine.is_empty():
		lines.append("你的卡片\n"+mine)
	_sheet(w,"\n\n".join(lines) if not lines.is_empty() else "这页还没有卡片。",215,126)
	_place(_buttons.previous,16,351,86,33)
	_place(_buttons.next,w-102,351,86,33)
	_labels.count.text = "%d  /  %d" % [i+1,entries.size()]
	_place(_labels.count,104,351,w-208,33)
	_buttons.previous.disabled = _pending != "" or i == 0
	_buttons.next.disabled = _pending != "" or i == entries.size()-1
	_editor.placeholder_text = "写给矿泉水的卡片（最多 80 字）" if mine.is_empty() else "重新写一张（最多 80 字）"
	_place(_editor,16,394,w-32,41)
	_buttons.note.text = "夹入卡片" if mine.is_empty() else "替换我的卡"
	_place(_buttons.note,16,451,w-32 if mine.is_empty() else (w-42)/2,43)
	if not mine.is_empty():
		_place(_buttons.retract,(w+10)/2,451,(w-42)/2,43)
	_edited(_editor.text)
	_hint("这里只展示你们各自分享的卡片。")
