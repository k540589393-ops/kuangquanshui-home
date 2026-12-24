extends Control

## Only the public projection of a physical fixture can enter this control.
const Study := preload("res://scripts/integrations/study_folders.gd")
const Icons := preload("bubble_icons.gd")
const INK := Color("#193e4b")
const TEAL := Color("#176860")
const MUTED := Color("#526e76")
const ROLES := {"lamp":"台灯","journal":"日记桌","closet":"衣柜","bedside":"床头","desk":"电脑","archive":"档案柜","cabinet":"收纳柜","display":"展示架","seat":"座椅"}
const GLYPH := {"lamp":"lamp","journal":"book","closet":"box","bedside":"sofa","desk":"code","archive":"book","cabinet":"box","display":"paint","seat":"sofa"}
const MODES := {"find":"查找物品","count":"按条件计数","group":"按种类统计"}
var panel
var objects
var _ids := []
var _uid := ""
var _f := {}
var _versions := []
var _index := 0
const Gifts := preload("res://scripts/integrations/gifts.gd")
var _parcels := false
var _gift := {}
var _gifts: Button
var _accept: Button
var _decline: Button
var _paper: Button
var _goods: Button
var _send: Button
var _box := 0
var _paper_id := 0
var _kind := 0
var _message := ""
var _draft := LineEdit.new()
var _search := LineEdit.new()
var _results := Label.new()
var _go: Button
var _switch: Button
var _version: Button
var _offer: Button
var _remove: Button
var _withdraw_id := ""
var _stamp := ""
var _delay := 0.0


func _btn(x: int, y: int, w: int, title: String, callback: Callable, primary:=false) -> Button:
	var b: Button = panel._button(x,y,w,title,callback,primary)
	b.reparent(self,false)
	return b


func setup(owner_panel) -> void:
	panel=owner_panel
	size=panel._card.size
	hide()
	_btn(736,18,96,"关闭",panel.dismiss)
	_btn(601,18,121,"家具图册",panel.back)
	_go=_btn(456,18,130,"看所在位置",func(): panel.view_requested.emit(_f.room_id))
	_btn(31,466,101,"上一件",_turn.bind(-1))
	_btn(204,466,101,"下一件",_turn.bind(1))
	_switch=_btn(354,393,114,"色卡",_cycle)
	_offer=_btn(684,393,126,"放进抽屉",_submit,true)
	_remove=_btn(354,391,146,"取回我的物品",_withdraw)
	_gifts=_btn(676,91,136,"双向礼物",_toggle_gifts)
	_accept=_btn(354,144,125,"拆开并收下",_gift_op.bind("accept"),true)
	_decline=_btn(492,144,104,"婉拒",_gift_op.bind("decline"))
	_goods=_btn(354,386,134,"",_select_gift.bind(true))
	_paper=_btn(497,386,121,"",_select_gift.bind(false))
	_send=_btn(632,386,174,"",_gift_op.bind("send"),true)
	_version=_btn(690,91,118,"下一版",_next)
	for line in [_draft,_search]:
		line.add_theme_font_override("font",panel._font)
		line.add_theme_font_size_override("font_size",17)
		line.add_theme_stylebox_override("normal",panel._style(Color("#ffffff"),9))
		line.add_theme_color_override("font_color",INK)
		line.add_theme_color_override("font_placeholder_color",MUTED)
		line.add_theme_color_override("caret_color",TEAL)
		line.max_length=32
		add_child(line)
	_search.position=Vector2(354,146)
	_search.size=Vector2(454,40)
	_search.placeholder_text=" 输入名称或位置试用"
	_search.text_changed.connect(func(_s): _update_results())
	var scroll := ScrollContainer.new()
	scroll.horizontal_scroll_mode=ScrollContainer.SCROLL_MODE_DISABLED
	scroll.position=Vector2(354,202)
	scroll.size=Vector2(453,170)
	add_child(scroll)
	scroll.add_child(_results)
	_results.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
	_results.size_flags_horizontal=SIZE_EXPAND_FILL
	_results.add_theme_font_override("font",panel._font)
	_results.add_theme_font_size_override("font_size",17)
	_results.add_theme_color_override("font_color",INK)


func open(uid: String) -> void:
	objects=panel.objects
	if not objects.journal_changed.is_connected(_journal_refresh): objects.journal_changed.connect(_journal_refresh)
	_uid=uid
	_index=0
	_clear()
	show()
	_refresh()


func _journal_refresh() -> void:
	if visible and objects!=null and _f.get("role")=="journal":
		_results.text=""
		_refresh()


func _clear() -> void:
	_parcels=false
	_gift={}
	_message=""
	_search.clear()
	_draft.clear()
	_results.text=""
	_withdraw_id=""


func close() -> void:
	hide()
	_clear()
	_f={}
	_versions=[]
	_ids=[]
	if objects!=null and objects.journal_changed.is_connected(_journal_refresh): objects.journal_changed.disconnect(_journal_refresh)
	objects=null


func _turn(by: int) -> void:
	if _ids.is_empty():
		return
	_uid=_ids[posmod(_ids.find(_uid)+by,_ids.size())]
	_versions=[]
	_index=0
	_clear()
	_refresh()


func _cycle() -> void:
	_kind=(_kind+1)%objects.TYPES.size()
	_switch.text=objects.TYPES[_kind]


func _next() -> void:
	_index=(_index+1)%maxi(_versions.size(),1)
	_clear()
	_refresh()


func _submit() -> void:
	var arg: String = objects.TYPES[_kind] if _switch.visible else _versions[_index].id
	var ok: bool = objects.guest(_uid,"offer" if _switch.visible else "feedback",arg,_draft.text.strip_edges())
	if ok:
		_draft.clear()
		_message="物品已放好，可以在取用前收回" if _switch.visible else "反馈已留在这一版"
	else:
		_message="未保存，请检查内容和当前版本"
	_refresh()


func _withdraw() -> void:
	_message="已取回" if objects.guest(_uid,"withdraw",_withdraw_id,"") else "物品已变化"
	_refresh()


func _process(delta: float) -> void:
	if not visible:
		return
	_delay-=delta
	if _delay<=0:
		_delay=0.8
		if not objects.available():
			panel.dismiss()
		elif _stamp!=_signature():
			_refresh()


func _signature() -> String:
	return str(objects._state.rev)+str(objects.quiet())+str(objects.fixtures())+str(objects.visible_items())+str(objects.gift_view(_uid))


func show_parcel(uid:String) -> void:
	if visible and _uid==uid and _gifts.visible and not _parcels:
		_toggle_gifts()


func _toggle_gifts() -> void:
	_parcels=not _parcels
	_draft.clear()
	_message=""
	_refresh()


func _select_gift(goods:bool) -> void:
	if goods: _box=(_box+1)%Gifts.PLAYER.size()
	else: _paper_id=(_paper_id+1)%Gifts.PAPER.size()
	_refresh()


func _gift_op(op:String) -> void:
	if not _parcels or _gift.is_empty(): return
	var outgoing:=op=="send"
	var target:Dictionary=_gift.sent if outgoing else _gift.incoming
	if outgoing and not target.is_empty(): op="withdraw"
	var ok:=Gifts.guest(objects,_uid,op,target.get("id",""),Gifts.PLAYER[_box],Gifts.PAPER[_paper_id],_draft.text)
	if ok: _draft.clear()
	_message={"send":"已送达，等她自己决定。","accept":"已收下。","decline":"已婉拒。","withdraw":"已收回。"}[op] if ok else "礼物已变化或留言不合适，请再看看。"
	_refresh()


func _render_gifts() -> void:
	_gift=objects.gift_view(_uid)
	for b in [_switch,_offer,_remove,_draft]: b.hide()
	if _gift.is_empty():
		_results.text="暂时无法查看礼物"
		return
	var lines:=PackedStringArray()
	if not _gift.incoming.is_empty():
		_accept.show()
		_decline.show()
		lines.append("她送来一份%s包装的礼物。"%_gift.incoming.wrap)
	var sent:bool=not _gift.sent.is_empty()
	_send.show()
	_send.text="收回礼物" if sent else "送给她"
	if sent:
		lines.append("已送达 · "+_gift.sent.kind+"，她可以稍后决定。")
	else:
		_goods.show()
		_paper.show()
		_goods.text=Gifts.PLAYER[_box]
		_paper.text=Gifts.PAPER[_paper_id]+"包装"
		_draft.position=Vector2(354,435)
		_draft.size=Vector2(452,38)
		_draft.max_length=60
		_draft.placeholder_text=" 可附一句话，收下后才会看到"
		_draft.show()
	if lines.is_empty(): lines.append("这里可以互送小礼物，不用回礼。")
	for i in range(_gift.receipts.size()-1,-1,-1):
		var r:Dictionary=_gift.receipts[i]
		var line: String=("她送的" if r.direction=="outgoing" else "你送的")+" · "+{"accepted":"已收下","declined":"已婉拒","withdrawn":"已撤回"}[r.state]
		if r.state=="accepted":
			line+="  "+r.kind
			if r.has("shared_material"): line+="  · 用你送的"+r.shared_material+"做的"
			if not r.note.is_empty(): line+="  「"+r.note+"」"
		lines.append(line)
	_results.text="\n\n".join(lines)


func _refresh() -> void:
	var registry: Dictionary = objects.fixtures()
	_ids=registry.keys().filter(func(k): return registry[k].role in ROLES)
	if not _uid in registry:
		panel.back()
		return
	_stamp=_signature()
	_f=registry[_uid]
	var study: bool = _f.role in ["desk","archive"]
	var selected: String = "" if _versions.is_empty() else _versions[_index].id
	_versions=Study.public_versions(objects._state.folders) if study else []
	_index=0
	if not selected.is_empty():
		for i in _versions.size():
			if _versions[i].id==selected:
				_index=i
				break
		if _versions.is_empty() or _versions[_index].id!=selected:
			_clear()
			_message="原版本已收回，请重新选择"
	var trial := not _versions.is_empty()
	_search.visible=trial
	_version.visible=_versions.size()>1
	var shared: bool = _f.role=="cabinet" and _f.shared
	_gifts.visible=shared
	_parcels=_parcels and shared
	_gifts.text="返回共享格" if _parcels else "双向礼物"
	for b in [_accept,_decline,_paper,_goods,_send]: b.hide()
	_withdraw_id=""
	var lines := PackedStringArray()
	for row in objects.visible_items():
		if row.uid==_uid:
			lines.append("第 %d 格     %s     %s" % [row.slot,row.kind,row.name])
			if row.withdraw:
				_withdraw_id=row.id
	_remove.visible=not _withdraw_id.is_empty()
	_switch.visible=shared and lines.is_empty()
	_offer.visible=trial or _switch.visible
	_offer.text="留下反馈" if trial else "放入共享格"
	_draft.visible=_offer.visible
	_draft.position=Vector2(354 if trial else 479,392)
	_draft.size=Vector2(317 if trial else 192,40)
	_draft.max_length=60 if _parcels else (100 if trial else 32)
	_draft.placeholder_text=" 给这一版的反馈" if trial else " 物品名称"
	_results.text="\n".join(lines)
	if _parcels:
		_render_gifts()
		queue_redraw()
		return
	if trial:
		_update_results()
	elif study:
		_results.text="她还没有公开工具。\n项目夹和草稿默认由她自己保管。"
	elif _f.role=="journal":
		var page:Dictionary=objects.shared_page(_uid)
		_results.text="桌上还没有她分享的日记页。" if page.is_empty() else "%s   ·   第 %d 版\n\n%s" % [str(page.date).replace("T","  "),page.version,page.text]
	elif _f.role=="closet":
		_results.text="她可以在这里收好喜欢的搭配，或换回以前的一套。\n\n收藏夹由她自己保管。"
	elif _f.role=="bedside":
		_results.text="床头灯    "+str(objects._state.bedside.lamps.get(_uid,"关"))+"\n\n"+("免打扰中。可以在玄关给她留一封信。" if objects.quiet() else "她可以在这里翻转免打扰牌。")
	elif _f.role=="lamp":
		_results.text="台灯亮着" if _f.get("lit",false) else "台灯关着"
	elif _f.role=="seat":
		_results.text="她可以自己决定什么时候在这里坐一会儿。"
	elif _f.role=="display" and lines.is_empty():
		_results.text="这里还没有展品。"
	elif shared and lines.is_empty():
		_results.text="第一格可共享，目前空着。她也能用这个柜子收餐具。\n你可以留下一张色卡、一枚书签或一份材料。"
	elif not shared and _f.role=="cabinet":
		_results.text="这件家具没有开放共享格。"
	if _f.has("opened"):
		_results.text+=("\n\n抽屉" if _f.part=="drawer" else "\n\n柜门")+("已打开" if _f.opened else "已关好")
	queue_redraw()


func _update_results() -> void:
	if not _versions.is_empty():
		_results.text=Study.run(_versions[_index],objects.visible_items(),_search.text.strip_edges())


func _text(x: int, y: int, w: int, caption: String, pt:=17, ink:=INK, center:=false) -> void:
	draw_string(panel._font,Vector2(x,y),caption,HORIZONTAL_ALIGNMENT_CENTER if center else HORIZONTAL_ALIGNMENT_LEFT,w,pt,ink)


func _draw() -> void:
	if _f.is_empty():
		return
	draw_style_box(panel._style(Color("#fffdf4"),20),Rect2(Vector2.ZERO,size))
	draw_style_box(panel._style(Color("#f4eddf"),15),Rect2(20,73,296,450))
	draw_style_box(panel._style(Color("#ebf4ef"),15),Rect2(330,73,510,450))
	var study: bool = _f.role in ["desk","archive"]
	_text(26,46,410,"电脑书房   /   公开作品" if study else "家具   /   一起使用",23)
	_text(42,116,245,"家中物件     %d / %d" % [_ids.find(_uid)+1,_ids.size()],17,MUTED)
	Icons.draw(self,GLYPH[_f.role],Vector2(99,161),9.0)
	_text(30,350,275,_f.name,22,TEAL,true)
	_text(30,387,275,_f.location+"   ·   "+ROLES[_f.role],16,MUTED,true)
	if _versions.is_empty():
		var label: String = "她的项目夹" if study else {"lamp":"灯光状态","journal":"她分享的一页","closet":"衣柜里的搭配","bedside":"床边的灯和挂牌","cabinet":"收纳与共享","display":"展品","seat":"小坐"}.get(_f.role,"")
		_text(354,122,400,label,21,TEAL)
		if _f.role=="cabinet" and _f.shared and not _parcels:
			_text(354,162,450,"小店   食材 2 币    木料 4 币    装饰 6 至 8 币",16,MUTED)
	else:
		var v: Dictionary=_versions[_index]
		_text(354,119,322,"%s  ·  v%s" % [v.title,v.id.get_slice(".",1)],19,TEAL)
		_text(354,471,443,"%s   ·   共享物品   ·   %d 条反馈" % [MODES[v.mode],v.count],15,MUTED)
	_text(354,502,450,_message,16,TEAL)
