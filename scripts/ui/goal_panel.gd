extends "res://scripts/ui/foyer_panel.gd"

## Shares the private paper dialog's controls and scaling, never the mailbox.
const Store := preload("res://scripts/integrations/lounge_store.gd")
const FOLDER := "res://data/.owner_goal/"
const PRESETS := {
	"paint":["画一幅画","画一幅自己喜欢的画，并完成画布。"],
	"design":["设计家具","设计一件自己想用的家具，保存设计稿。"],
	"run":["运行脚本","在自己的工作区运行一个脚本，让它通过运行检查。"]
}
const STATUS := {"open":"等她考虑","working":"进行中","paused":"她想先暂停","declined":"她没有接下","retry":"上一步没成功","review":"等你验收","done":"已完成","cancelled":"已撤回"}
const RESULT := {"paint":"画布已完成","design":"家具设计已保存","run":"脚本运行通过","written":"已写入，尚未运行","draft":"已保存画布进度","preview":"已试摆，尚未摆放","failed":"操作未成功","unverified":"暂无可核实的成果"}
var _store := Store.new()
var _request := {}
var _kind := "custom"
var _last := ""
var _elapsed := 0.0
var _home
var _picks := HBoxContainer.new()
var _withdraw: Button
var _confirm: Button
var _again: Button


func _ready() -> void:
	super()
	var col := _card.get_child(0)
	col.get_child(0).get_child(0).text = "给矿泉水设目标"
	col.get_child(1).text = "她会在下次日常思考时优先考虑。怎么做、是否暂停或拒绝，由她决定。"
	_draft.placeholder_text = "输入一个目标，或点上面的预设。例如，做一个能放画笔的小柜子。"
	col.add_child(_picks)
	col.move_child(_picks,_draft.get_index())
	_picks.add_theme_constant_override("separation",7)
	for key in PRESETS:
		var b := _button(PRESETS[key][0])
		b.size_flags_horizontal = SIZE_EXPAND_FILL
		b.pressed.connect(_choose.bind(key))
		_picks.add_child(b)
	_send.text = "交给她"
	_withdraw = _button("撤回目标")
	_withdraw.pressed.connect(_close_request.bind("cancelled"))
	_confirm = _button("确认完成",true)
	_confirm.pressed.connect(_close_request.bind("done"))
	_send.get_parent().add_child(_withdraw)
	_send.get_parent().add_child(_confirm)
	_again = _button("重新提议")
	_again.pressed.connect(_offer_again)
	_send.get_parent().add_child(_again)


func present(home) -> void:
	_home = home
	capture_blocked = true
	show()
	_refresh()
	_place()
	if _draft.visible:
		_draft.grab_focus()


func _choose(key: String) -> void:
	_draft.text = PRESETS[key][1]
	_draft.grab_focus()
	_draft.set_caret_column(_draft.text.length())
	_kind = key
	_count()


func _count() -> void:
	if not _draft.visible: return
	var text := _draft.text.strip_edges()
	if _kind != "custom" and text != PRESETS[_kind][1]:
		_kind = "custom"
	_hint.text = ("自由输入" if _kind == "custom" else "预设目标") + "   %d / 240" % text.length()
	_send.disabled = text.is_empty() or text.length()>240
	for i in _picks.get_child_count():
		var b := _picks.get_child(i) as Button
		var key: String = PRESETS.keys()[i]
		b.text = ("✓ " if _kind == key else "") + PRESETS[key][0]


func _post() -> void:
	if not visible or not _draft.visible or _send.disabled or _home == null or not _home._can_use_kitchen():
		return
	_count()
	if _send.disabled: return
	var text := " ".join(_draft.text.strip_edges().replace("\t"," ").replace("\r"," ").replace("　"," ").split("\n",false))
	if text.strip_edges().is_empty(): return
	for ch in text:
		var code := ch.unicode_at(0)
		if code < 32 or (code >= 127 and code < 160) or (code>=0x200b and code<=0x200f) or code in [0x2028,0x2029,0xfeff]:
			_hint.text = "请去除隐藏字符再试"
			return
	var uid := Crypto.new().generate_random_bytes(16).hex_encode()
	if uid.length()!=32 or not _store.save({"id":uid,"kind":_kind,"text":text,"state":"open","at":Time.get_datetime_string_from_system()}):
		_hint.text = "未能保存，请重新打开"
		return
	_draft.clear()
	_draft.clear_undo_history()
	_kind = "custom"
	_refresh()


func _offer_again() -> void:
	if not visible or not _again.visible or not _store.current(): return
	var progress = _progress(_request.id)
	if not progress is Dictionary or progress.get("state") not in ["paused","review"]: return
	_again.hide()
	_confirm.hide()
	_withdraw.hide()
	_draft.show()
	_send.show()
	_picks.show()
	_draft.text = _request.text
	_kind = _request.kind
	_count()
	_draft.grab_focus()


func _close_request(state: String) -> void:
	if not visible or _home == null or not _home._can_use_kitchen() or _request.get("state")!="open":
		return
	if state == "done" and not _confirm.visible: return
	var updated := _request.duplicate()
	updated.state = state
	if not _store.save(updated):
		_hint.text = "目标有变化，请重新打开"
		return
	_refresh()


func _progress(uid: String):
	var path := FOLDER+"progress.json"
	var dir := DirAccess.open(FOLDER)
	if dir == null or dir.is_link("progress.json"):
		return null
	if not FileAccess.file_exists(path):
		return {}
	var file := FileAccess.open(path,FileAccess.READ)
	if not file or file.get_length()>4096:
		return null
	var data = JSON.parse_string(file.get_as_text())
	if not data is Dictionary or not data.get("id") is String:
		return null
	if uid != data.id:
		return {}
	if not data.get("state") in ["working","paused","declined","retry","review","done"] or not data.get("message") is String or not data.get("at") is String or not RESULT.has(data.get("result")):
		return null
	return data


func _refresh() -> void:
	for child in _list.get_children():
		_list.remove_child(child)
		child.queue_free()
	_request = {}
	if not visible:
		return
	var doc = _store.load_state(FOLDER+"request.json")
	var valid: bool = doc is Dictionary
	if valid and not doc.is_empty():
		valid = doc.get("state") in ["open","done","cancelled"] and doc.get("text") is String \
				and doc.get("id") is String and doc.get("kind") in ["paint","design","run","custom"]
	var prog = _progress(doc.get("id","")) if valid else null
	valid = valid and prog is Dictionary
	var state := ""
	if valid:
		_request = doc
		state = doc.get("state","")
		if state == "open":
			state = prog.get("state","open")
	_last = JSON.stringify(prog)
	var editing: bool = valid and state in ["","done","declined","cancelled"]
	_picks.visible = editing
	_draft.visible = editing
	_send.visible = editing
	_withdraw.visible = valid and not editing
	_confirm.visible = state == "review"
	_again.visible = state in ["paused","review"]
	_again.text = "修改目标" if state=="review" else "重新提议"
	_scroll.scroll_vertical = 0
	_hint.text = ""
	if not valid:
		_list.add_child(_label("目标记录无法读取，已保留原文件。",18))
		return
	if editing:
		_count()
	if state.is_empty():
		_list.add_child(_label("还没有目标",21))
		_list.add_child(_label("一次设一个。预设按实际结果完成，改写预设后由你验收。",16))
		return
	_list.add_child(_label(STATUS[state]+"   ·   "+str(doc.get("at","")).replace("T"," ").left(16),17,Color("#12655d")))
	_list.add_child(_label(doc.text,20))
	if not prog.is_empty():
		var fact: String = RESULT.get(prog.get("result"),"")
		if int(prog.get("steps",0))>0:
			_list.add_child(_label("已记录 %d 步进展" % int(prog.steps),16,Color("#12655d")))
		_list.add_child(_label("最近一步   "+str(prog.get("at","")).substr(11,5)+"   "+fact,16,Color("#806344")))
		if prog.message != "":
			_list.add_child(_label("矿泉水   "+prog.message,17))
	if not editing:
		_hint.text = "" if state == "review" else "撤回保留已有成果"


func _process(delta: float) -> void:
	if not visible or _request.get("state")!="open" or _draft.visible:
		return
	_elapsed += delta
	if _elapsed >= 2.0:
		_elapsed = 0.0
		if _store.current() and JSON.stringify(_progress(_request.id)) != _last:
			_refresh()


func dismiss() -> void:
	if not visible: return
	_home = null
	_kind = "custom"
	_draft.clear()
	_draft.clear_undo_history()
	_draft.release_focus()
	hide()
	_refresh()
	if not RenderingServer.frame_post_draw.is_connected(_after_draw):
		RenderingServer.frame_post_draw.connect(_after_draw,CONNECT_ONE_SHOT)
