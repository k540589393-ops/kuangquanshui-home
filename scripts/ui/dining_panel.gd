extends Control
## A private child of the kitchen panel. Only explicit clicks emit guest requests.
## No optimistic inventory changes, inferred consent, or movement commands.
signal order_requested(order: Dictionary)

enum { TABLE, INVITES, MAIL }
const NAV := ["我的餐垫", "邀约", "便签与试吃"]
const DURATIONS := [30, 60, 120, 1440]
const CLOCK := ["30 分钟", "1 小时", "2 小时", "24 小时"]
const STATE := {
	"pending":"待回应", "accepted":"已约好", "declined":"已婉拒",
	"withdrawn":"已撤回", "expired":"已到期", "ended":"已结束",
}
const FEEDBACK := {
	"discard":"这盘已经清理，留下空盘。",
	"invite":"邀请已放好，等她有空再看。", "counter":"新时间已提出，等对方确认。", "accept":"约好了。到餐桌后可自己入座。",
	"decline":"已婉拒这次邀请。", "cancel":"这次约定已取消。", "sit":"已入座。关闭厨房会离席。", "leave":"你已离席。",
	"take":"已接过这一盘。", "return":"已交还这份食物。", "bite":"你吃了半份。", "pack":"已收入你的餐盒。",
	"unpack":"已取出原来那份。", "wash":"你的盘子已洗好。", "note":"你的便签已放好。",
	"card":"试吃卡已经夹好。", "retract":"已收回这张卡。",
}
const ERRORS := {
	"stale_revision":"餐桌有变化，请核对后再操作。", "no_space":"桌上和冰箱都满了，先保留这份。",
	"kitchen_busy":"这份菜正在处理。等她忙完再试，食物还在原处。",
	"not_seated":"请先入座。", "plate_busy":"这盘正在使用，请稍后再试。",
	"invalid_text":"请检查文字，最多 80 字。", "invite_expired":"这次邀请已到期。",
	"invite_busy":"已有一张邀请。", "dish_missing":"这份菜已收起。",
	"taste_required":"尝过这盘后，才能写试吃卡。", "write_failed":"暂时无法保存，这次没有送达。",
}
const TEAL := Color("#146d61")
const MUTED := Color("#506d70")
const CLAY := Color("#91491c")

var _view := {}
var _tab := TABLE
var _duration := 1
var _reading := ""
var _target := ""
var _pending := ""
var _pressed_rev := -1
var _discard_id := ""
var _buttons := {}
var _labels := {}
var _editor := LineEdit.new()
var _paper := RichTextLabel.new()
var _badge := TextureRect.new()
var _icons := {}
var _invite_text := ""
var _note_text := ""


func setup(skin) -> void:
	hide()
	mouse_force_pass_scroll_events = false
	_paper.bbcode_enabled = false
	_paper.context_menu_enabled = false
	_paper.selection_enabled = false
	_paper.mouse_force_pass_scroll_events = false
	_paper.add_theme_font_override("normal_font", skin._font)
	_paper.add_theme_font_size_override("normal_font_size", 15)
	_paper.add_theme_color_override("default_color", Color("#5b4231"))
	var sheet: StyleBoxFlat = skin._box(Color("#fff0c9"), Color("#f2d598"), 9)
	sheet.set_content_margin_all(10)
	_paper.add_theme_stylebox_override("normal", sheet)
	add_child(_paper)
	_editor.max_length = 80
	_editor.context_menu_enabled = false
	_editor.emoji_menu_enabled = false
	_editor.add_theme_font_override("font", skin._font)
	_editor.add_theme_font_size_override("font_size", 15)
	_editor.add_theme_color_override("font_color", skin.INK)
	_editor.add_theme_color_override("font_placeholder_color", MUTED)
	_editor.add_theme_color_override("caret_color", TEAL)
	var input: StyleBoxFlat = skin._box(Color.WHITE, Color("#9bbdb4"))
	input.content_margin_left = 9
	input.content_margin_right = 9
	_editor.add_theme_stylebox_override("normal", input)
	_editor.add_theme_stylebox_override("focus", skin._box(Color.TRANSPARENT, TEAL))
	_editor.text_changed.connect(_edited)
	add_child(_editor)
	_badge.expand_mode = TextureRect.EXPAND_IGNORE_SIZE
	_badge.stretch_mode = TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	_badge.texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
	_badge.mouse_filter = MOUSE_FILTER_IGNORE
	add_child(_badge)
	for key in ["empty","half","full","box","clean"]:
		_icons[key] = _icon(key)
	for key in ["heading","detail","owner","hint","status"]:
		var strong: bool = key in ["heading","owner"]
		var l: Label = skin.make_label(15 if strong else 13, TEAL if strong else MUTED, strong)
		if key == "status":
			l.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
			l.add_theme_color_override("font_color", CLAY)
		_labels[key] = l
		add_child(l)
	var buttons := {
		"sit":"我来入座", "leave":"离席", "take":"接过这份", "reject":"这次不接",
		"discard":"清理", "confirm":"确认丢弃", "keep":"保留",
		"bite":"吃半份", "pack":"打包", "unpack":"取出餐盒", "return":"退回", "wash":"洗空盘",
		"invite":"留下邀请", "counter":"另约时间", "accept":"答应", "decline":"婉拒", "cancel":"取消约定",
		"previous":"上一张", "next":"下一张", "retract":"收回我的卡",
		"target":"写便签", "send":"放好", "write":"写试吃卡",
	}
	for name in NAV + CLOCK:
		buttons[name] = name
	for key in buttons:
		var primary: bool = key in ["sit","take","bite","invite","send","accept","unpack","wash"]
		var button: Button = skin.make_button(buttons[key], _click.bind(key), primary)
		button.toggle_mode = key in NAV or key in CLOCK
		button.button_down.connect(_remember_revision)
		_buttons[key] = button
		add_child(button)
	clear()


# The served amount always comes from the host snapshot, including after a restart.
func _icon(kind: String) -> Texture2D:
	var image := Image.create(22,16,false,Image.FORMAT_RGBA8)
	var rim := Color("#315550")
	var cream := Color("#fffbea")
	var mint := Color("#abd7c5")
	if kind == "box":
		image.fill_rect(Rect2i(1,3,20,11),rim)
		image.fill_rect(Rect2i(2,6,18,7),mint)
		image.fill_rect(Rect2i(0,2,22,4),rim)
		image.fill_rect(Rect2i(1,3,20,2),Color("#64bead"))
		image.fill_rect(Rect2i(8,6,6,5),Color("#ffe19c"))
		image.fill_rect(Rect2i(9,8,4,1),Color("#de7050"))
	else:
		for i in 3:
			var ink: Color = [rim, mint, cream][i]
			image.fill_rect(Rect2i(i,5+i,22-2*i,7-2*i),ink)
			image.fill_rect(Rect2i(2+i,3+i,18-2*i,11-2*i),ink)
		if kind in ["full","half"]:
			var palette := [Color("#f1b647"),Color("#f57a55"),Color("#fbd879"),Color("#70ae73")]
			for x in (7 if kind == "full" else 3):
				for y in 3:
					image.fill_rect(Rect2i(4+x*2,5+y*2,2,2),palette[(x+2*y)%4])
		if kind == "clean":
			image.fill_rect(Rect2i(16,0,1,5),TEAL)
			image.fill_rect(Rect2i(14,2,5,1),TEAL)
	return ImageTexture.create_from_image(image)


func clear() -> void:
	_view.clear()
	_tab = TABLE
	_reading = ""
	_target = ""
	_duration = 1
	_pending = ""
	_pressed_rev = -1
	_discard_id = ""
	_invite_text = ""
	_note_text = ""
	_editor.release_focus()
	_editor.text = ""
	_paper.text = ""
	_badge.texture = null
	for label in _labels.values():
		label.text = ""
	_buttons.target.text = ""
	hide()


func update_view(data: Dictionary) -> void:
	if data.is_empty():
		clear()
		return
	if data.get("rev") != _view.get("rev"):
		_discard_id = ""
	_view = data.duplicate(true)
	if not _target.is_empty() and _index("tasted",_target) == -1:
		_target = ""
		_note_text = ""
		if _tab == MAIL:
			_editor.text = ""
	if not _reading.is_empty() and _index("messages",_reading) == -1:
		_reading = ""


func show_result(result: Dictionary) -> void:
	if result.get("ok") == true:
		_labels.status.text = FEEDBACK.get(_pending, "已保存。")
		if _pending in ["invite","counter","note","card"]:
			_editor.text = ""
			_edited("")
			_reading = ""
	else:
		_labels.status.text = ERRORS.get(result.get("error",""), "未能完成，请核对餐桌后再试。")
	_pending = ""


func _index(key: String, id: String) -> int:
	var entries: Array = _view.get(key,[])
	for i in entries.size():
		if entries[i].get("id") == id:
			return i
	return -1


func _message() -> Dictionary:
	var messages: Array = _view.get("messages",[])
	if messages.is_empty():
		return {}
	return messages[_index("messages",_reading)]


func _edited(value: String) -> void:
	if _tab == INVITES:
		_invite_text = value
	elif _tab == MAIL:
		_note_text = value
		_buttons.send.disabled = _pending != "" or value.strip_edges().is_empty()


func _remember_revision() -> void:
	_pressed_rev = int(_view.get("rev",-1))


func _input(event: InputEvent) -> void:
	# One double-click must never eat a second half or confirm a different button
	# which has just appeared where the first one was.
	if is_visible_in_tree() and event is InputEventMouseButton and event.double_click and event.pressed:
		for b in _buttons.values():
			if b.visible and b.get_global_rect().has_point(event.position):
				get_viewport().set_input_as_handled()
				return


func _click(key: String) -> void:
	if not is_visible_in_tree() or _view.is_empty() or _pending != "":
		return
	_labels.status.text = ""
	if key == "discard" and _pressed_rev == _view.get("rev"):
		_discard_id = _view.plate.id
		sync()
		return
	if key == "confirm" and (_discard_id.is_empty() or _discard_id != _view.get("plate",{}).get("id")):
		return
	_discard_id = ""
	if key == "keep":
		sync()
		return
	if key in NAV or key == "write":
		_tab = MAIL if key == "write" else NAV.find(key)
		if key == "write":
			var current: String = _view.get("plate",{}).get("id","")
			_target = current if _index("tasted",current) >= 0 else _view.tasted[-1].id
		_editor.release_focus()
		_editor.text = _invite_text if _tab == INVITES else _note_text
	elif key in CLOCK:
		_duration = CLOCK.find(key)
	elif key in ["previous","next"]:
		var idx := _index("messages",_message().id) + (1 if key == "next" else -1)
		_reading = _view.messages[idx].id
	elif key == "target":
		var idx := _index("tasted",_target)
		if _target.is_empty():
			_target = _view.tasted[-1].id
		else:
			_target = _view.tasted[idx-1].id if idx > 0 else ""
	elif _pressed_rev == _view.get("rev"):
		_submit(key)
		return
	else:
		_labels.status.text = ERRORS.stale_revision
	sync()


func _submit(key: String) -> void:
	var action := key
	var order := {"op":"dining","rev":_pressed_rev}
	if key == "confirm":
		action = "discard"
		order.id = _view.plate.id
		order.confirm = true
	elif key == "reject":
		action = "return"
		order.id = _view.offer.id
	elif key == "take":
		order.id = _view.offer.id
	elif key in ["return","pack","unpack","bite"]:
		order.id = _view.plate.id
	elif key in ["accept","decline","cancel","counter"]:
		order.id = _view.invite.id
	elif key == "retract":
		order.id = _message().id
	elif key == "send":
		order.text = _note_text.strip_edges()
		action = "note"
		if not _target.is_empty():
			order.id = _target
			action = "card"
	if key in ["invite","counter"]:
		order.minutes = DURATIONS[_duration]
		if not _invite_text.strip_edges().is_empty():
			order.text = _invite_text.strip_edges()
	order.action = action
	_pending = action
	order_requested.emit(order)


func _notification(what: int) -> void:
	if what == NOTIFICATION_VISIBILITY_CHANGED and not is_visible_in_tree():
		_discard_id = ""


func _place(c: Control, y: float, h: float, x := 0.0, w := -1.0) -> void:
	c.position = Vector2(x,y)
	c.size = Vector2(size.x-x if w < 0 else w,h)
	c.show()


func _row(names: Array, y: float, h := 36.0) -> void:
	var w := (size.x - (names.size()-1)*6.0) / names.size()
	for i in names.size():
		_place(_buttons[names[i]],y,h,i*(w+6.0),w)


func _show_paper(text: String, y: float, h: float) -> void:
	if _paper.text != text:
		_paper.text = text
		_paper.scroll_to_line(0)
	_place(_paper,y,h)


func sync() -> void:
	# Retain focus and in-progress Chinese composition across inventory refreshes.
	for child in get_children():
		if child != _editor:
			child.hide()
	for button in _buttons.values():
		button.disabled = not _pending.is_empty()
	_editor.visible = _tab != TABLE and not _view.is_empty()
	_editor.editable = _pending.is_empty()
	_place(_labels.status,size.y-24,24)
	if _view.is_empty():
		_labels.status.text = "餐桌暂不可用。"
		return
	_row(NAV,0,33)
	for i in NAV.size():
		_buttons[NAV[i]].set_pressed_no_signal(i == _tab)
	match _tab:
		TABLE:
			_table()
		INVITES:
			_invites()
		MAIL:
			_mail()


func _table() -> void:
	var seated: bool = _view.get("guest_seated") == true
	var present: bool = _view.get("resident_seated") == true
	var last: Dictionary = _view.get("last",{})
	_labels.heading.text = ("你已入座" if seated else "你尚未入座") + (" · 她在桌边" if present else "")
	if _view.get("shared") == true:
		_labels.heading.text = "一起吃饭" if _view.get("meal") == true else "一起坐坐"
	_labels.detail.text = "关闭厨房会离席。" if seated else "坐下不打扰她。"
	if not seated and last.get("shared") == true:
		_labels.detail.text = "上次 · 一起吃饭" if last.get("meal") == true else "上次 · 一起坐坐"
	_place(_labels.heading,43,23,0,size.x-106)
	_place(_labels.detail,66,22,0,size.x-106)
	_place(_buttons.leave if seated else _buttons.sit,46,38,size.x-100)
	var offer: Dictionary = _view.get("offer",{})
	var plate: Dictionary = _view.get("plate",{})
	var dirty: bool = _view.get("dirty") == true
	var extra := size.y-394
	if not offer.is_empty():
		var caption := "她留给你的 · %s（%s）" % [offer.name,_amount(offer)]
		if not str(offer.get("note","")).is_empty():
			caption += "\n" + str(offer.note)
		_show_paper(caption,96,72+extra)
		_row(["take","reject"],176+extra,34)
		_buttons.take.disabled = _pending != "" or dirty or not plate.is_empty()
	else:
		var caption := "暂时没有新递来的菜。\n你可以先留张邀约或便签，也可以在这里坐一会儿。"
		if not plate.is_empty():
			caption = "%s · %s\n只会改变你这一盘的份量。" % [plate.name,_amount(plate)]
			for msg in _view.get("messages",[]):
				if msg.get("kind") == "note" and msg.get("dish_id") == plate.id and msg.get("author") == "resident":
					caption = "矿泉水的随餐便签 · %s\n%s" % [plate.name,msg.text]
		elif dirty:
			caption = "你的盘子见底了。\n空盘可以洗好放回碗架。"
		_show_paper(caption,96,114+extra)
	var icon := "empty"
	_labels.owner.text = "我的餐垫"
	_labels.hint.text = "还没有盘子"
	var actions := []
	if not plate.is_empty():
		var packed: bool = plate.get("packed") == true
		icon = "box" if packed else ("half" if plate.halves == 1 else "full")
		_labels.owner.text = _amount(plate) + " · " + str(plate.name)
		_labels.hint.text = "我的餐盒" if packed else ("我的盘子" if seated else "入座后可吃半份")
		actions = ["unpack","return"] if packed else ["bite","pack","return"]
		_buttons.bite.disabled = not seated or _pending != ""
		if _discard_id.is_empty():
			_place(_buttons.discard,238+extra,33,size.x-64)
		else:
			_labels.hint.text = "确认清理？剩下的食物无法找回。"
			actions = ["keep","confirm"]
	elif dirty:
		_labels.hint.text = "先洗好手里的空盘，再接菜。"
		actions.append("wash")
	else:
		icon = "clean"
	if _discard_id.is_empty() and not _view.get("tasted",[]).is_empty():
		actions.append("write")
	_badge.texture = _icons[icon]
	_place(_badge,226+extra,58,0,82)
	var right := 70 if not plate.is_empty() and _discard_id.is_empty() else 0
	_place(_labels.owner,229+extra,26,90,size.x-90-right)
	_place(_labels.hint,255+extra,24,90,size.x-90-right)
	if not actions.is_empty():
		_row(actions,size.y-80,40)


func _amount(dish: Dictionary) -> String:
	return "半份" if dish.halves == 1 else "一份"


func _author(author: String) -> String:
	return "矿泉水" if author == "resident" else ("你" if author == "guest" else "原有")


func _invites() -> void:
	var invite: Dictionary = _view.get("invite",{})
	var actions := ["invite"]
	var editing := true
	_labels.heading.text = "留一张餐桌邀请"
	var content := "可以一起吃饭，也可以只陪着坐坐。\n邀请到期会自己收起，不会催促对方。"
	if not invite.is_empty():
		var until := int(invite.until)
		var offset := int(Time.get_time_zone_from_system().bias) * 60
		var local := Time.get_datetime_dict_from_unix_time(until + offset)
		var status: String = invite.status
		_labels.heading.text = "%s的邀请 · %s" % [_author(invite.author), STATE.get(status,"")]
		content = "有效至 %02d 月 %02d 日 %02d:%02d" % [local.month,local.day,local.hour,local.minute]
		if status != "expired" and not str(invite.get("note","")).is_empty():
			content += "\n" + str(invite.note)
		if status == "pending" and invite.author == "resident":
			actions = ["accept","counter","decline"]
		elif status == "accepted":
			actions = ["counter","cancel"]
			_buttons.cancel.text = "取消约定"
		elif status == "pending":
			actions = ["cancel"]
			editing = false
			_buttons.cancel.text = "收回邀请"
	_place(_labels.heading,43,24)
	_show_paper(content,73,size.y-270)
	_editor.visible = editing
	if editing:
		_labels.hint.text = "改约有效期 · 待对方确认" if "counter" in actions else "邀请有效期"
		_place(_labels.hint,size.y-192,24)
		_row(CLOCK,size.y-165,32)
		for i in CLOCK.size():
			_buttons[CLOCK[i]].set_pressed_no_signal(i == _duration)
		_editor.placeholder_text = "改约时附一句话（可选，80 字内）" if "counter" in actions else "写下想约的时间或留言（可选，80 字内）"
		_place(_editor,size.y-124,36)
	_row(actions,size.y-80,40)


func _mail() -> void:
	var message := _message()
	var messages: Array = _view.get("messages",[])
	var idx := _index("messages",_reading)
	if idx == -1:
		idx = messages.size()-1
	var text := "这里可以放一张署名便签。\n尝过她递来的菜以后，还能给那盘菜写一张试吃卡。"
	_labels.heading.text = "还没有便签"
	if not message.is_empty():
		var category := "试吃卡" if message.kind == "card" else "便签"
		_labels.heading.text = "%s的%s　%d / %d" % [_author(message.author),category,idx+1,messages.size()]
		var dish := str(message.get("dish_name",""))
		text = (dish + "\n" if not dish.is_empty() else "") + str(message.text)
	_place(_labels.heading,42,25)
	_show_paper(text,72,size.y-280)
	var browse := ["previous","next"]
	if message.get("author") == "guest":
		browse.append("retract")
	_row(browse,size.y-201,32)
	_buttons.previous.disabled = idx <= 0 or _pending != ""
	_buttons.next.disabled = idx >= messages.size()-1 or _pending != ""
	var tasted: Array = _view.get("tasted",[])
	var item := _index("tasted",_target)
	_buttons.target.text = "写便签 · 尝过菜后可写试吃卡" if tasted.is_empty() else "写便签 · 点此切换为试吃卡"
	if item >= 0:
		_buttons.target.text = "试吃卡 %d · %s　↻" % [item+1,tasted[item].name]
	_buttons.target.disabled = tasted.is_empty() or _pending != ""
	_place(_buttons.target,size.y-160,32)
	_editor.placeholder_text = "写给矿泉水（80 字内）"
	_place(_editor,size.y-120,36)
	_buttons.send.text = "夹好我的试吃卡" if item >= 0 else "放好我的便签"
	_buttons.send.disabled = _note_text.strip_edges().is_empty() or _pending != ""
	_place(_buttons.send,size.y-76,38)
