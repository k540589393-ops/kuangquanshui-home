class_name RoomHUD
extends CanvasLayer

## Minimalist translucent HUD for observing Kuangquanshui's home,
## inspecting real-world item bindings, dragging the Time Rewind timeline,
## and opening local works.

signal ui_size_pressed
signal zone_selected(index: int)
signal snapshot_selected(index: int)
signal return_live_pressed
signal save_snapshot_pressed
signal invite_to_item_pressed(item_id: String)
signal owner_message_submitted(text: String)
signal owner_presence_cycled(mode: String)

var _root_control: Control
var _chrome:Array[Control]=[]
var need_panel := preload("res://scripts/ui/need_panel.gd").new()
var _restore_btn: Button
var _title_label: Label
var _activity_label: Label
var _status_label: Label
var _log_label: Label

var _zone_menu: MenuButton
var work_controls := HBoxContainer.new()

var _inspector_panel: PanelContainer
var _insp_title: Label
var _insp_desc: Label
var _insp_binding: Label
var _insp_invite_btn: Button
var _inspected_item_id: String = ""

var _timeline_slider: HSlider
var _timeline_date_label: Label
var _timeline_summary_label: Label
var _return_live_btn: Button

var _snapshots: Array[Dictionary] = []
var _is_hidden: bool = false
var reading_mode := false
var _conversation := ScrollContainer.new()
var _latest_messages := []
var _latest_projects := []
var _text_size: Button
var _chat_panel: PanelContainer
var _chat_projects_label: Label
var _chat_messages_label: Label
var _chat_input: LineEdit
var _presence_btn: Button
var _presence_mode: String = "available"


func _ready() -> void:
	_build_ui()


func _build_ui() -> void:
	_root_control = Control.new()
	_root_control.set_anchors_preset(Control.PRESET_FULL_RECT)
	_root_control.mouse_filter = Control.MOUSE_FILTER_IGNORE
	add_child(_root_control)

	# 1. Top-Left Status Card
	var tl_panel := _make_glass_panel()
	tl_panel.position = Vector2(18, 18)
	tl_panel.custom_minimum_size = Vector2(320, 0)
	_root_control.add_child(tl_panel)

	var tl_box := VBoxContainer.new()
	tl_box.add_theme_constant_override("separation", 6)
	tl_panel.add_child(tl_box)

	_title_label = Label.new()
	_title_label.text = "💧 矿泉水的家 · 实时观察"
	_title_label.add_theme_font_size_override("font_size", 16)
	_title_label.add_theme_color_override("font_color", Color("#264653"))
	tl_box.add_child(_title_label)

	_activity_label = Label.new()
	_activity_label.text = "当前状态：正在适应阳光小屋..."
	_activity_label.add_theme_font_size_override("font_size", 13)
	_activity_label.add_theme_color_override("font_color", Color("#2B7A9B"))
	tl_box.add_child(_activity_label)

	_status_label = Label.new()
	_status_label.text = "Mac: 在线 | Mem0(NAS): 预留 | NAS: 预留"
	_status_label.add_theme_font_size_override("font_size", 11)
	_status_label.add_theme_color_override("font_color", Color("#5C6F82"))
	tl_box.add_child(_status_label)

	_log_label = Label.new()
	_log_label.text = ""
	_log_label.add_theme_font_size_override("font_size", 11)
	_log_label.add_theme_color_override("font_color", Color("#4A5D70"))
	_log_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	tl_box.add_child(_log_label)

	# Camera navigation lives with the timeline controls.
	_zone_menu = MenuButton.new()
	_zone_menu.text = "小屋分区 ▾"
	_zone_menu.tooltip_text = "只移动观察镜头，不打扰矿泉水"
	_zone_menu.add_theme_font_size_override("font_size", 13)
	_zone_menu.add_theme_color_override("font_color", Color("#205C61"))
	_zone_menu.add_theme_color_override("font_hover_color", Color("#21505A"))
	_zone_menu.get_popup().id_pressed.connect(func(idx: int) -> void: zone_selected.emit(idx))

	# 3. Right-side Object Inspector Drawer (hidden until an item is clicked)
	_inspector_panel = _make_glass_panel()
	_inspector_panel.set_anchors_preset(Control.PRESET_CENTER_RIGHT)
	_inspector_panel.offset_left = -330
	_inspector_panel.offset_top = -150
	_inspector_panel.offset_right = -18
	_inspector_panel.offset_bottom = 150
	_inspector_panel.visible = false
	_root_control.add_child(_inspector_panel)

	var insp_box := VBoxContainer.new()
	insp_box.add_theme_constant_override("separation", 8)
	_inspector_panel.add_child(insp_box)

	var insp_header := HBoxContainer.new()
	insp_box.add_child(insp_header)

	_insp_title = Label.new()
	_insp_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_insp_title.add_theme_font_size_override("font_size", 15)
	_insp_title.add_theme_color_override("font_color", Color("#264653"))
	insp_header.add_child(_insp_title)

	var close_insp := _make_btn("✕")
	close_insp.pressed.connect(func() -> void: _inspector_panel.visible = false)
	insp_header.add_child(close_insp)

	# 4. Bottom-Left Bidirectional Chat & Long-Term Project Drawer
	_chat_panel = _make_glass_panel()
	_chat_panel.set_anchors_preset(Control.PRESET_BOTTOM_LEFT)
	_chat_panel.offset_left = 18
	_chat_panel.offset_top = -258
	_chat_panel.offset_right = 370
	_chat_panel.offset_bottom = -96
	_root_control.add_child(_chat_panel)

	var chat_box := VBoxContainer.new()
	chat_box.add_theme_constant_override("separation", 5)
	_chat_panel.add_child(chat_box)

	var chat_hdr := HBoxContainer.new()
	chat_box.add_child(chat_hdr)

	var chat_title := Label.new()
	chat_title.text = "💬 和矿泉水聊聊"
	chat_title.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	chat_title.add_theme_font_size_override("font_size", 13)
	chat_title.add_theme_color_override("font_color", Color("#264653"))
	chat_hdr.add_child(chat_title)
	_text_size = _make_btn("UI＋")
	_text_size.pressed.connect(func() -> void: ui_size_pressed.emit())
	chat_hdr.add_child(_text_size)

	_presence_btn = _make_btn("🟢 可交流")
	_presence_btn.pressed.connect(_on_presence_btn_pressed)
	chat_hdr.add_child(_presence_btn)

	_chat_projects_label = Label.new()
	_chat_projects_label.text = "长期项目：暂无进行中项目"
	_chat_projects_label.add_theme_font_size_override("font_size", 12)
	_chat_projects_label.add_theme_color_override("font_color", Color("#2B7A9B"))
	_chat_projects_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_conversation.size_flags_vertical = Control.SIZE_EXPAND_FILL
	_conversation.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	_conversation.mouse_force_pass_scroll_events = false
	chat_box.add_child(_conversation)
	var lines := VBoxContainer.new()
	lines.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_conversation.add_child(lines)
	lines.add_child(_chat_projects_label)

	_chat_messages_label = Label.new()
	_chat_messages_label.text = "（切到标准窗口或桌面交互模式即可在下方输入回复）"
	_chat_messages_label.add_theme_font_size_override("font_size", 13)
	_chat_messages_label.add_theme_color_override("font_color", Color("#3D5060"))
	_chat_messages_label.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	lines.add_child(_chat_messages_label)

	var input_row := HBoxContainer.new()
	input_row.add_theme_constant_override("separation", 6)
	chat_box.add_child(input_row)

	_chat_input = LineEdit.new()
	_chat_input.placeholder_text = "回复她、闲聊、或商量新想法..."
	_chat_input.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_chat_input.text_submitted.connect(func(_t: String) -> void: _submit_chat_input())
	input_row.add_child(_chat_input)

	var send_btn := _make_btn("发送")
	send_btn.pressed.connect(_submit_chat_input)
	input_row.add_child(send_btn)

	_insp_desc = Label.new()
	_insp_desc.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_insp_desc.add_theme_font_size_override("font_size", 12)
	_insp_desc.add_theme_color_override("font_color", Color("#3D5060"))
	insp_box.add_child(_insp_desc)

	_insp_binding = Label.new()
	_insp_binding.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
	_insp_binding.add_theme_font_size_override("font_size", 11)
	_insp_binding.add_theme_color_override("font_color", Color("#2B7A9B"))
	insp_box.add_child(_insp_binding)

	_insp_invite_btn = _make_btn("留张参观邀请（1 小时）")
	_insp_invite_btn.pressed.connect(func() -> void:
		if not _inspected_item_id.is_empty():
			invite_to_item_pressed.emit(_inspected_item_id)
	)
	insp_box.add_child(_insp_invite_btn)

	# 4. Bottom Time Rewind Timeline Bar
	var bot_panel := _make_glass_panel()
	bot_panel.set_anchors_preset(Control.PRESET_BOTTOM_WIDE)
	bot_panel.offset_left = 18
	bot_panel.offset_right = -18
	bot_panel.offset_top = -96
	bot_panel.offset_bottom = -18
	_root_control.add_child(bot_panel)
	_chrome.assign([tl_panel,_chat_panel,bot_panel])

	var bot_vbox := VBoxContainer.new()
	bot_vbox.add_theme_constant_override("separation", 6)
	bot_panel.add_child(bot_vbox)

	var bot_top := HBoxContainer.new()
	bot_top.add_theme_constant_override("separation", 10)
	bot_vbox.add_child(bot_top)

	_timeline_date_label = Label.new()
	_timeline_date_label.text = "⏳ 时间回溯：实时状态"
	_timeline_date_label.add_theme_font_size_override("font_size", 13)
	_timeline_date_label.add_theme_color_override("font_color", Color("#C47347"))
	bot_top.add_child(_timeline_date_label)

	_timeline_summary_label = Label.new()
	_timeline_summary_label.clip_text = true
	_timeline_summary_label.size_flags_horizontal = Control.SIZE_EXPAND_FILL
	_timeline_summary_label.text = "拖动时间轴查看房间从空荡荡到堆满回忆的变化 · 左键点击任意物品查看背后数据 · 右键拖动旋转视角"
	_timeline_summary_label.add_theme_font_size_override("font_size", 11)
	_timeline_summary_label.add_theme_color_override("font_color", Color("#4A5D70"))
	bot_top.add_child(_timeline_summary_label)

	_return_live_btn = _make_btn("🔴 回到实时")
	_return_live_btn.visible = false
	_return_live_btn.pressed.connect(func() -> void: return_live_pressed.emit())
	bot_top.add_child(_return_live_btn)
	bot_top.add_child(work_controls)
	bot_top.add_child(_zone_menu)

	var save_btn := _make_btn("📸 保存今日快照")
	save_btn.pressed.connect(func() -> void: save_snapshot_pressed.emit())
	bot_top.add_child(save_btn)

	_timeline_slider = HSlider.new()
	_timeline_slider.min_value = 0
	_timeline_slider.max_value = 3
	_timeline_slider.step = 1
	_timeline_slider.value = 3
	_timeline_slider.value_changed.connect(_on_slider_changed)
	bot_vbox.add_child(_timeline_slider)

	# 5. Subtle floating Restore HUD button (visible only when HUD is hidden for wallpaper mode)
	_restore_btn = _make_btn("💧 显示控制栏 (H)")
	_restore_btn.set_anchors_preset(Control.PRESET_TOP_RIGHT)
	_restore_btn.offset_left = -148
	_restore_btn.offset_top = 14
	_restore_btn.offset_right = -14
	_restore_btn.offset_bottom = 44
	_restore_btn.visible = false
	_restore_btn.pressed.connect(toggle_hud_visibility)
	add_child(_restore_btn)
	# The explicitly pinned strip can remain visible above a click-through wallpaper.
	add_child(need_panel)


func _make_glass_panel() -> PanelContainer:
	var panel := PanelContainer.new()
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.98, 0.97, 0.94, 0.88)
	sb.border_color = Color(0.75, 0.85, 0.91, 0.85)
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(14)
	sb.shadow_color = Color(0.45, 0.58, 0.72, 0.16)
	sb.shadow_size = 8
	sb.content_margin_left = 14
	sb.content_margin_right = 14
	sb.content_margin_top = 9
	sb.content_margin_bottom = 9
	panel.add_theme_stylebox_override("panel", sb)
	return panel


func _make_btn(text: String) -> Button:
	var b := Button.new()
	b.text = text
	b.add_theme_font_size_override("font_size", 12)
	b.add_theme_color_override("font_color", Color("#264653"))
	b.add_theme_color_override("font_hover_color", Color("#1D3557"))
	b.add_theme_color_override("font_pressed_color", Color("#1D3557"))
	var sb := StyleBoxFlat.new()
	sb.bg_color = Color(0.92, 0.96, 0.98, 0.94)
	sb.border_color = Color(0.66, 0.82, 0.90, 0.90)
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(9)
	sb.content_margin_left = 10
	sb.content_margin_right = 10
	sb.content_margin_top = 5
	sb.content_margin_bottom = 5
	b.add_theme_stylebox_override("normal", sb)
	var sb_hover := sb.duplicate()
	sb_hover.bg_color = Color(0.84, 0.93, 0.98, 1.0)
	b.add_theme_stylebox_override("hover", sb_hover)
	var sb_pressed := sb.duplicate()
	sb_pressed.bg_color = Color(0.76, 0.89, 0.96, 1.0)
	b.add_theme_stylebox_override("pressed", sb_pressed)
	return b


func compact(active:bool)->void:
	for panel in _chrome:
		if panel.visible==active: panel.visible=not active


func is_hud_hidden() -> bool:
	return _is_hidden


func toggle_hud_visibility(wallpaper_transition := false) -> void:
	_is_hidden = not _is_hidden
	if _is_hidden and not (wallpaper_transition and need_panel.pinned):
		need_panel.dismiss()
	_root_control.visible = not _is_hidden
	need_panel.set_wallpaper(_is_hidden)
	_restore_btn.visible = false # Controlled cleanly from macOS top Menu Bar icon in wallpaper mode


func set_activity(label: String, recent_logs: Array[String]) -> void:
	_activity_label.text = "当前状态：" + label
	var lines := ""
	for i in range(mini(recent_logs.size(), 3)):
		lines += recent_logs[i] + ("\n" if i < mini(recent_logs.size(), 3) - 1 else "")
	_log_label.text = lines


func set_integration_status(summary: Dictionary) -> void:
	var mac_ok := bool(summary.get("mac", {}).get("connected", false))
	var mem_ok := bool(summary.get("mem0", {}).get("connected", false))
	var nas_ok := bool(summary.get("nas", {}).get("connected", false))
	_status_label.text = "Mac: %s  |  Mem0(NAS): %s  |  NAS: %s" % [
		"● 在线" if mac_ok else "○ 离线",
		"● 已同步" if mem_ok else "○ 未同步",
		"● 已挂载" if nas_ok else "○ 未挂载",
	]


func set_room_title(layout: Dictionary) -> void:
	var label := "实时观察"
	if layout.get("home_suite") == 1:
		label = str(layout.get("room_name", "小屋"))
		if layout.get("room_id") == "bathroom" and label == "卫生间":
			label = "洗浴间"
		var destinations := PackedStringArray()
		for door in layout.get("doorways", []):
			var title := str(door.get("name", ""))
			destinations.append("洗浴间" if door.get("room_id") == "bathroom" and title == "卫生间" else title)
		_title_label.tooltip_text = "房门通往 " + "、".join(destinations)
		_title_label.mouse_filter = Control.MOUSE_FILTER_PASS
	else:
		_title_label.tooltip_text = ""
	_title_label.text = "💧 矿泉水的家 · " + label


func set_zone_views(views: Array[Dictionary]) -> void:
	var menu := _zone_menu.get_popup()
	menu.clear()
	var connected: bool = not views.is_empty() and views[0].get("item_id") == "@follow"
	_zone_menu.text = "观察视角 ▾" if connected else "小屋分区 ▾"
	menu.add_item("全屋俯瞰    V" if connected else "全屋视角", 0)
	for i in views.size():
		menu.add_item(views[i].title, i + 1)
	_zone_menu.visible = not views.is_empty()


func set_snapshots(snaps: Array[Dictionary], is_live: bool = true) -> void:
	_snapshots = snaps
	if _snapshots.is_empty():
		_timeline_slider.max_value = 0
		return
	_timeline_slider.set_block_signals(true)
	_timeline_slider.min_value = 0
	_timeline_slider.max_value = _snapshots.size() - 1
	_timeline_slider.value = _snapshots.size() - 1
	_timeline_slider.set_block_signals(false)
	if is_live:
		_timeline_date_label.text = "⏳ 时间回溯：实时状态 (%d 个快照)" % _snapshots.size()
		_return_live_btn.visible = false


func show_snapshot_info(snap: Dictionary, is_live: bool) -> void:
	var d := str(snap.get("date", ""))
	var rname := str(snap.get("room_name", ""))
	var summary := str(snap.get("diary_summary", ""))
	if is_live:
		_timeline_date_label.text = "⏳ 时间回溯：实时状态 (%s)" % d
		_timeline_summary_label.text = "拖动时间轴可查看房间每天的演变 · 点击物品查看绑定的 Mac/Mem0/NAS 数据"
		_return_live_btn.visible = false
	else:
		_timeline_date_label.text = "⏳ 回溯中：%s · %s" % [d, rname]
		_timeline_summary_label.text = summary
		_return_live_btn.visible = true


func show_item_inspector(item_id: String, cfg: Dictionary, binding_text: String) -> void:
	_inspected_item_id = item_id
	_insp_title.text = str(cfg.get("name", item_id))
	_insp_desc.text = str(cfg.get("description", ""))
	_insp_binding.text = binding_text
	_inspector_panel.visible = true


func show_invitation_state(enabled: bool, pending: bool, label := "") -> void:
	_insp_invite_btn.visible = enabled
	_insp_invite_btn.text = label if not label.is_empty() else (
			"撤回这张邀请" if pending else "留张参观邀请（1 小时）")


func _on_slider_changed(val: float) -> void:
	var idx := int(round(val))
	if idx >= 0 and idx < _snapshots.size():
		snapshot_selected.emit(idx)


func _submit_chat_input() -> void:
	if _chat_input == null:
		return
	var txt := _chat_input.text.strip_edges()
	if txt.is_empty():
		return
	_chat_input.text = ""
	_chat_input.placeholder_text = "回复她、闲聊、或商量新想法..."
	owner_message_submitted.emit(txt)


func chat_launch_failed(text: String) -> void:
	_chat_input.text = text
	_chat_input.placeholder_text = "未能启动对话，请重新发送"
	_chat_input.grab_focus()
	_chat_input.caret_column = text.length()
	_chat_messages_label.text += "\n〔发送失败，原文已放回输入框〕"


func _on_presence_btn_pressed() -> void:
	match _presence_mode:
		"available":
			_presence_mode = "busy"
		"busy":
			_presence_mode = "dnd"
		_:
			_presence_mode = "available"
	_update_presence_button()
	owner_presence_cycled.emit(_presence_mode)


func _update_presence_button() -> void:
	if _presence_btn == null:
		return
	match _presence_mode:
		"busy":
			_presence_btn.text = "🟡 忙碌"
		"dnd":
			_presence_btn.text = "🔕 勿扰"
		_:
			_presence_btn.text = "🟢 可交流" if _presence_mode=="available" else preload("res://scripts/integrations/quiet_company.gd").MODES.get(_presence_mode,"忙碌")


func set_reading_mode(active: bool) -> void:
	reading_mode = active
	_text_size.text = "UI－" if active else "UI＋"
	_chat_panel.offset_top = -342 if active else -258
	_chat_panel.offset_right = 462 if active else 370
	_chat_projects_label.add_theme_font_size_override("font_size",16 if active else 12)
	_chat_messages_label.add_theme_font_size_override("font_size",17 if active else 13)
	_chat_input.add_theme_font_size_override("font_size",17 if active else 14)
	set_dialogue_state(_latest_messages,_latest_projects,_presence_mode)


const CHAT_STATUS := {
	"processing":"消息已保存，等待回应",
	"silent":"她看过了，这次没有回复",
	"timeout":"模型超时，消息已保留",
	"invalid":"模型返回异常，消息已保留",
	"unavailable":"模型暂不可用，消息已保留",
	"cooling":"主模型限流，消息已保留，尚未送达",
	"failed":"对话处理失败，消息已保留",
	"project_failed":"项目保存失败，未能完成对话",
	"reply_failed":"回复保存失败，消息已保留",
	"unconfirmed":"未收到处理结果，消息已保留",
}


func set_dialogue_state(messages: Array, projects: Array, presence_mode: String = "available") -> void:
	_latest_messages = messages
	_latest_projects = projects
	_presence_mode = presence_mode
	_update_presence_button()
	if _chat_projects_label != null:
		var active_names: Array[String] = []
		for p in projects:
			if p is Dictionary and not (str(p.get("status", "")) in ["completed", "cancelled"]):
				active_names.append("%s(%s)" % [str(p.get("title", p.get("project_id", ""))), str(p.get("status", ""))])
		if active_names.is_empty():
			_chat_projects_label.text = "长期项目：暂无进行中项目"
		else:
			_chat_projects_label.text = "长期项目：" + " · ".join(active_names if reading_mode else active_names.slice(0, 2))
	if _chat_messages_label != null:
		if messages.is_empty():
			_chat_messages_label.text = "（尚无对话 · 可随时在下方输入）"
		else:
			var lines: Array[String] = []
			var start_i := maxi(0, messages.size() - (30 if reading_mode else 4))
			for i in range(start_i, messages.size()):
				var m = messages[i]
				if m is Dictionary:
					var who := "🧑你" if str(m.get("sender", "")) == "owner" else "💧矿泉水"
					lines.append("%s: %s" % [who, str(m.get("text", "")) if reading_mode else str(m.get("text", "")).left(42)])
					var status := str(m.get("chat_delivery",""))
					if m.get("sender") == "owner" and CHAT_STATUS.has(status):
						lines.append("   〔%s〕" % CHAT_STATUS[status])
			var transcript := "\n".join(lines)
			if _chat_messages_label.text != transcript:
				_chat_messages_label.text = transcript
				_conversation.set_deferred("scroll_vertical",1000000)
