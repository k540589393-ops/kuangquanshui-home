extends "res://scripts/ui/foyer_panel.gd"

## Private desktop configuration. No HTTP bridge endpoint, command-line key or chat event.
const Store := preload("res://scripts/integrations/lounge_store.gd")
const Child := preload("res://scripts/integrations/child_process.gd")
var _store := Store.new()
var _dir := OS.get_environment("HOME").path_join(".kqs-home-private")
var _base := LineEdit.new()
var _model := LineEdit.new()
var _key := LineEdit.new()
var _status: Label
var _test: Button
var _restore: Button
var _clearing := false
var _home
var _saved := {}
var _probe := ""
var _deadline := 0
var _poll := 0


func _ready() -> void:
	_draft.free()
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
	_card.add_theme_stylebox_override("panel",_paper(Color("#fffcf2"),Color("#c6e1da"),20))
	var col := VBoxContainer.new()
	col.add_theme_constant_override("separation",10)
	_card.add_child(col)
	var top := HBoxContainer.new()
	col.add_child(top)
	top.add_child(_label("通用 OpenAI 接口",26))
	var close := _button("收起")
	close.pressed.connect(dismiss)
	top.add_child(close)
	_status = _label("",17,Color("#12655d"))
	col.add_child(_status)
	_scroll.size_flags_vertical = SIZE_EXPAND_FILL
	_scroll.horizontal_scroll_mode = ScrollContainer.SCROLL_MODE_DISABLED
	col.add_child(_scroll)
	_list.size_flags_horizontal = SIZE_EXPAND_FILL
	_list.add_theme_constant_override("separation",9)
	_scroll.add_child(_list)
	_list.add_child(_label("兼容 Chat Completions · 支持本机服务",16))
	_field("接口地址",_base,"https://api.example.com/v1",512)
	_field("模型名",_model,"填写服务商提供的模型 ID",128)
	_key.secret = true
	_field("API Key",_key,"本机服务可留空",2048)
	_list.add_child(_label("保存只记录接口配置，不会切换小屋模型。密钥保存在本机用户私有文件中。",16,Color("#785430")))
	_list.add_child(_label("测试连接会向已保存的地址发一条固定样例，可能产生少量费用。不会发送小屋记录或对话。",15,Color("#496d68")))
	_hint = _label("",16)
	col.add_child(_hint)
	var bar := HBoxContainer.new()
	col.add_child(bar)
	_restore = _button("清除配置")
	_restore.pressed.connect(_reset)
	_test = _button("测试连接")
	_test.pressed.connect(_check)
	_send = _button("保存配置",true)
	_send.pressed.connect(_post)
	for btn in [_restore,_test,_send]:
		btn.size_flags_horizontal = SIZE_EXPAND_FILL
		bar.add_child(btn)
	resized.connect(_place)
	_card.minimum_size_changed.connect(_place)


func _field(title:String, input:LineEdit, example:String, limit:int) -> void:
	_list.add_child(_label(title,16,Color("#496d68")))
	input.placeholder_text = example
	input.max_length = limit
	input.custom_minimum_size.y = 42
	input.add_theme_font_override("font",_font)
	input.add_theme_font_size_override("font_size",17)
	for key in ["font_color","caret_color","font_selected_color"]:
		input.add_theme_color_override(key,Color("#21454c"))
	input.add_theme_color_override("font_placeholder_color",Color("#678580"))
	input.add_theme_color_override("selection_color",Color("#bfe4dc"))
	for key in ["normal","focus"]:
		input.add_theme_stylebox_override(key,_paper(Color.WHITE,Color("#218074") if key=="focus" else Color("#b9d4cb"),8))
	_list.add_child(input)
	input.text_changed.connect(func(_s):
		_hint.text = ""
		_clearing = false
		_restore.text = "清除配置")


func present(home) -> void:
	_home = home
	capture_blocked = true
	show()
	_place()
	_refresh()


func _refresh() -> void:
	var cfg = _store.load_state(_dir.path_join("openai.json")) if _dir.is_absolute_path() else null
	var valid: bool = cfg is Dictionary and (cfg.is_empty() or cfg.get("configured") is bool)
	if valid and cfg.get("configured",false):
		valid = cfg.get("key") is String and cfg.get("url") is String and cfg.get("model") is String \
				and cfg.get("project")==_project() and cfg.get("id") is String and _matches("^[0-9a-f]{32}$",cfg.id)
	_saved = cfg if valid else {}
	_status.text = "已保存配置" if _saved.get("configured",false) else "尚未配置"
	_base.text = _saved.get("url","")
	_model.text = _saved.get("model","")
	_key.text = ""
	_key.placeholder_text = "已保存，地址不变时留空沿用" if _saved.get("key","")!="" else "本机服务可留空"
	_restore.disabled = not _saved.get("configured",false)
	_send.disabled = not valid
	_test.disabled = not valid or not _saved.get("configured",false)
	_clearing = false
	_restore.text = "清除配置"
	if not valid:
		_status.text = "配置异常，请检查用户目录"
	_hint.text = "可填基础地址或完整的 /chat/completions 地址" if valid else "未覆盖原配置"


func _project() -> String:
	return ProjectSettings.globalize_path("res://").trim_suffix("/")


func _matches(pattern:String, text:String) -> bool:
	var regex := RegEx.new()
	return regex.compile(pattern)==OK and regex.search(text)!=null


func _profile() -> Dictionary:
	if not visible or _home == null or not _home._can_use_kitchen(): return {}
	var url := _base.text.strip_edges().trim_suffix("/")
	var model := _model.text.strip_edges()
	var key := _key.text.strip_edges()
	if not _matches(r"^https?://([A-Za-z0-9._-]+|\[::1\])(:[1-9][0-9]{0,4})?(/[A-Za-z0-9._~/-]*)?$",url) or ".." in url.split("/"):
		_hint.text = "请检查地址，不能带密钥、参数或账号"
		return {}
	var authority := url.get_slice("/",2)
	if authority.contains(":") and not authority.ends_with("]") and authority.rsplit(":",true,1)[1].to_int()>65535:
		_hint.text = "端口应在 1 到 65535 之间"
		return {}
	if url.begins_with("http://") and not _matches(r"^(localhost|127\.0\.0\.1|\[::1\])(:[0-9]+)?$",authority):
		_hint.text = "远程接口请使用 HTTPS"
		return {}
	if not _matches("^[A-Za-z0-9_./:@+-]{1,128}$",model):
		_hint.text = "请填写有效的模型名"
		return {}
	if key.is_empty() and url==_saved.get("url",""):
		key = _saved.get("key","")
	if not key.is_empty() and (not _matches("^[!-~]+$",key) or key==model or key==url):
		_hint.text = "请检查密钥"
		return {}
	if key.is_empty() and _saved.get("key","")!="":
		_hint.text = "已更换地址，请重新输入密钥"
		return {}
	return {"configured":true,"project":_project(),"id":Crypto.new().generate_random_bytes(16).hex_encode(),"url":url,"key":key,"model":model}


func _post() -> void:
	if _send.disabled: return
	var cfg := _profile()
	if cfg.is_empty(): return
	if not _store.save(cfg):
		_hint.text = "未能保存，请重新打开设置"
		return
	_refresh()
	_hint.text = "已保存在本机，小屋模型保持不变"


func _reset() -> void:
	if not visible or _restore.disabled or not _home._can_use_kitchen(): return
	if not _clearing:
		_clearing = true
		_restore.text = "确认清除"
		_hint.text = "再点一次会删除接口地址、模型名和密钥"
		return
	if _store.save({"configured":false}):
		_refresh()
		_hint.text = "已清除配置"
	else:
		_hint.text = "配置已变化，请重新打开"


func _check() -> void:
	if _test.disabled: return
	var cfg := _profile()
	if cfg.is_empty(): return
	if not _store.current() or cfg.url!=_saved.get("url") or cfg.model!=_saved.get("model") or cfg.key!=_saved.get("key"):
		_hint.text = "请先保存修改，再测试连接"
		return
	_probe = Crypto.new().generate_random_bytes(16).hex_encode()
	_clearing = false
	_restore.text = "清除配置"
	for field in [_base,_model,_key]:
		field.editable = false
	_deadline = Time.get_ticks_msec()+17000
	_hint.text = "正在测试已保存的接口…"
	_test.disabled = true
	_send.disabled = true
	_restore.disabled = true
	var script := ProjectSettings.globalize_path("res://brain/studio/custom_api.py")
	if Child.launch(get_tree(),"/usr/bin/python3",PackedStringArray(["-B",script,_saved.id,_probe]))<=0:
		_finish("启动测试失败")


func _process(_delta:float) -> void:
	if _probe.is_empty() or Time.get_ticks_msec()<_poll: return
	_poll = Time.get_ticks_msec()+300
	if Time.get_ticks_msec()>_deadline:
		_finish("连接超时")
		return
	var path := _dir.path_join("test-"+_probe+".json")
	if not FileAccess.file_exists(path): return
	var result = JSON.parse_string(FileAccess.get_file_as_string(path))
	if result is Dictionary and result.get("id")==_probe:
		DirAccess.remove_absolute(path)
		var tips := {"ok":"连接成功，已收到模型回复","auth":"密钥或权限有误","rate_limit":"服务限流，请稍后重试",
				"timeout":"连接超时","http_error":"请检查地址和模型名","format_error":"回复格式不兼容",
				"config":"请检查配置文件权限或重新保存"}
		_finish(tips.get(result.get("status"),"连接失败，请检查设置"))


func _finish(msg:String) -> void:
	for field in [_base,_model,_key]:
		field.editable = true
	_hint.text = msg
	_probe = ""
	_test.disabled = false
	_send.disabled = false
	_restore.disabled = not _saved.get("configured",false)


func dismiss() -> void:
	if not visible: return
	if not _probe.is_empty(): _finish("")
	_home = null
	_saved.clear()
	for field in [_key,_base,_model]:
		field.text = ""
		field.release_focus()
	_status.text = ""
	_hint.text = ""
	hide()
	if not RenderingServer.frame_post_draw.is_connected(_after_draw):
		RenderingServer.frame_post_draw.connect(_after_draw,CONNECT_ONE_SHOT)
