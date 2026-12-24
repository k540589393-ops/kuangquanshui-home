extends "res://scripts/ui/foyer_panel.gd"

const Company := preload("res://scripts/integrations/quiet_company.gd")
var desk := preload("postcard_desk.gd").new()
var _home
var _states := {}
var _minutes := {}
var _rev := -1
var _elapsed := 0.0
var _summary: Label
var _detail: Label
var _leave: Button


func _ready() -> void:
	super()
	var col := _card.get_child(0)
	col.get_child(0).get_child(0).text = "一起待一会儿"
	col.get_child(1).text = "你可以做自己的事。她会在日常思考时看到邀请，自己决定是否加入。"
	_draft.hide()
	_send.hide()
	_list.add_child(_label("我现在",20))
	var grid := GridContainer.new()
	grid.columns = 3
	grid.add_theme_constant_override("h_separation",8)
	grid.add_theme_constant_override("v_separation",8)
	_list.add_child(grid)
	for key in Company.MODES:
		var b := _button(Company.MODES[key])
		b.size_flags_horizontal = SIZE_EXPAND_FILL
		b.pressed.connect(_choose.bind(key))
		grid.add_child(b)
		_states[key] = b
	_list.add_child(_label("有空时接收邀请气泡。其余状态静音。勿扰还会结束当前共处。",16))
	_list.add_child(HSeparator.new())
	_summary = _label("",21,Color("#156d63"))
	_list.add_child(_summary)
	_detail = _label("",17)
	_list.add_child(_detail)
	var actions := HBoxContainer.new()
	_list.add_child(actions)
	for minutes in [30,60,120]:
		var b := _button("%d 分钟"%minutes,true)
		b.size_flags_horizontal = SIZE_EXPAND_FILL
		b.pressed.connect(_act.bind(minutes))
		actions.add_child(b)
		_minutes[minutes] = b
	_leave = _button("结束共处")
	_leave.pressed.connect(_act.bind(0))
	_list.add_child(_leave)
	_list.add_child(desk)
	desk.build(self)
	desk.hide()
	_list.add_child(_label("按下时长表示你会留在这里。收起面板后仍可各忙各的，离开前可随时结束。无需打开摄像头或共享屏幕。",16))


func present(home) -> void:
	_home = home
	for child in _list.get_children(): child.visible=child!=desk
	var col := _card.get_child(0)
	col.get_child(0).get_child(0).text="一起待一会儿"
	col.get_child(1).text="你可以做自己的事。她会在日常思考时看到邀请，自己决定是否加入。"
	_scroll.scroll_vertical=0
	_hint.text = ""
	_home.company.sync_mode()
	capture_blocked = true
	show()
	_place()
	_refresh()


func play() -> void:
	for child in _list.get_children(): child.visible=child==desk
	var col := _card.get_child(0)
	col.get_child(0).get_child(0).text="贴纸接龙"
	col.get_child(1).text="一起拼张明信片。递给她后，她可以在日常思考时添一枚，也可以不接。"
	desk.start(_home.company.cards)
	_scroll.scroll_vertical=0


func _choose(mode: String) -> void:
	if not visible:
		return
	var result: Dictionary = _home.http_bridge._handle_set_owner_presence({"mode":mode})
	_hint.text = "状态已保存" if result.get("ok") else "未能保存状态"
	_refresh(true)


func _act(minutes: int) -> void:
	if not visible:
		return
	if _home.company.guest(_rev,minutes):
		_hint.text = "邀请已留下，不会打断她" if minutes else "已结束"
	else:
		_hint.text = "状态已变化，请核对后再试"
	_refresh(true)


func _refresh(local_change:=false) -> void:
	if _home==null:
		return
	if desk.visible:
		desk.sync()
		return
	var q = _home.company
	var v: Dictionary = q.view()
	if _rev!=v.rev and not local_change:_hint.text=""
	_rev = v.rev
	for mode in _states:
		_states[mode].text = ("✓ " if mode==v.mode else "")+Company.MODES[mode]
	var active: bool = q.ongoing()
	_summary.text = Company.LABELS[v.state] if v.ready else "共处记录不可用"
	if active:
		_summary.text += "   ·   剩余 %d 分钟"%ceili(v.remaining/60.0)
	_detail.text = "共处 %d 分 %02d 秒   ·   同桌 %d 秒   ·   同坐 %d 秒"%[floori(v.seconds/60.0),v.seconds%60,v.table,v.sofa]
	if not active:
		_detail.text += "\n选择这次想一起待多久"
	for b in _minutes.values():
		b.visible = not active
		b.disabled = not v.ready or v.mode=="dnd"
	_leave.visible = active
	_leave.text = "撤回邀请" if v.state=="waiting" else "结束共处"


func _process(delta: float) -> void:
	if not visible:
		return
	_elapsed -= delta
	if _elapsed<=0:
		_elapsed = 0.5
		_refresh()


func dismiss() -> void:
	if not visible:
		return
	desk.hide()
	_home = null
	_summary.text = ""
	_detail.text = ""
	hide()
	if not RenderingServer.frame_post_draw.is_connected(_after_draw):
		RenderingServer.frame_post_draw.connect(_after_draw,CONNECT_ONE_SHOT)
