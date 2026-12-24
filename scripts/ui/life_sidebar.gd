extends Control

signal selected(action: String)
const INK := Color("#214553")
const MUTE := Color("#537477")
const TEAL := Color("#117268")
const WIDTH := 300.0
const ROW := 41.0
var _art_request := ""
var _letters: Array = []
const SHORT := {"她的请求":"参考","她的分享":"看画","同桌":"同桌","客厅":"客厅","礼物":"礼物"}
const LONG := {"她的分享":"她的分享   ·   看作品","同桌":"她的邀请   ·   一起吃饭","客厅":"她的邀请   ·   猫咪客厅","礼物":"共享柜   ·   有份礼物"}
const TOOLS := ["外观","光照","需求","气泡","全屋","跟随","通用 OpenAI 接口","安静共处"]
var live_view
var history := preload("history_reader.gd").new()
var _font := SystemFont.new()
var _bold := SystemFont.new()
var _card := StyleBoxFlat.new()
var _chip := StyleBoxFlat.new()
var _poll := 0.0
var _page := 0
var _count := 5
var _tools := false
var _ideas := false
var _shared := []
var _next_read := 0
var _cutoff := ""
var _folded := true
var _flags := []
var _last_rect := Rect2()


func _ready() -> void:
	hide()
	mouse_force_pass_scroll_events = false
	for font in [_font,_bold]:
		font.font_names = PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	_bold.font_weight = 620
	_card.bg_color = Color("#fffdf6fa")
	_card.set_corner_radius_all(18)
	_card.shadow_size = 6
	_card.shadow_color = Color("#19384c20")
	_chip.set_corner_radius_all(10)
	RenderingServer.frame_post_draw.connect(_after_frame)


func _after_frame() -> void:
	_last_rect = get_global_rect() if is_visible_in_tree() else Rect2()
	if live_view!=null and live_view.is_visible_in_tree():
		_last_rect=_last_rect.merge(live_view.get_global_rect())


func mask_preview(image: Image) -> void:
	# The texture may still contain the previous frame during a mode change.
	if _last_rect.has_area():
		var ratio := Vector2(image.get_size()) / get_viewport_rect().size
		var bounds := Rect2i(_last_rect.position*ratio,_last_rect.size*ratio).grow(3)
		image.fill_rect(bounds.intersection(Rect2i(Vector2i.ZERO,image.get_size())),Color("#ebf4ef"))


func _letter_rect(i:int) -> Rect2:
	var step := 280.0/_letters.size()
	return Rect2(12+i*step,52.0 if _folded else size.y-50-ROW,step-4,35)


# Only routing keys survive. No notes, unwrapped contents or private drafts.
func _waiting(kitchen:Dictionary,lounge:Dictionary,now:float) -> Array:
	var result:=[]
	for pair in [["同桌",kitchen.get("dining",{})],["客厅",lounge]]:
		var inv:Dictionary=pair[1].get("invite",{})
		if inv.get("author")=="resident" and inv.get("status")=="pending" and inv.get("until",0)>now:
			result.append(pair[0])
	if kitchen.get("market",{}).get("outgoing",{}).get("state")=="delivered":
		result.append("礼物")
	return result


func sync(allowed: bool, home) -> void:
	visible = allowed and not home.hud._inspector_panel.is_visible_in_tree()
	var cutoff: String = home.audience_panel.resident_cutoff
	var share_now: bool=(visible and not home.autonomy.is_silent() and not home.audience_panel.privacy_veil
			and not home.resident_screen.blocked and not home.resident_screen.closed
			and not home.character._private_use and home.room_builder.active_room_id!="bathroom")
	if not share_now:
		if live_view!=null: live_view.reset()
		_set_shared([])
		_next_read = 0
	elif Time.get_ticks_msec() >= _next_read or cutoff != _cutoff:
		_next_read = Time.get_ticks_msec()+500
		_cutoff = cutoff
		var feed:Dictionary=home.privacy_veil.read_feed()
		var now:=Time.get_datetime_string_from_system(false,false)
		_set_shared(_public_lines(feed,now,cutoff))
		if live_view!=null: live_view.receive(feed,now,cutoff,_shared)
	if not visible:
		_tools = false
		return
	var screen := get_viewport_rect().size
	var pinned: bool = home._wallpaper_active
	var state: String = home.art_studio.request_view().get("state","")
	_art_request = {"pending":"她的请求   ·   画室参考图","later":"她的请求   ·   稍后回应"}.get(state,"")
	_letters = []
	if share_now and home.company.mode=="available":
		if not _art_request.is_empty(): _letters.append("她的请求")
		if home.invitation.pending(): _letters.append("她的分享")
		if home.autonomy.kitchen != null and home.lounge != null:
			_letters.append_array(_waiting(home.autonomy.kitchen.ledger._state,home.lounge.ledger._state,Time.get_unix_time_from_system()))
	var extra := 0.0 if _tools or _letters.is_empty() else ROW
	var flags := [pinned,home.hud.reading_mode,home.hud.need_panel.pinned,home.life_bubble.enabled,_art_request,_letters]
	var top := 104.0
	if home.activity_view.visible:
		top = maxf(top,home.activity_view._card_rect.end.y+12)
	if home.showcase.is_visible_in_tree() and not home.showcase._record.is_empty():
		top = maxf(top,home.showcase.get_global_rect().end.y+12)
	var bottom := screen.y - (88 if pinned else 108)
	if home.hud.need_panel.pinned:
		bottom = minf(bottom,home.hud.need_panel.position.y-12)
	if home.audience_panel.bottom_margins().y > 0:
		bottom = minf(bottom,screen.y-240*home.audience_panel._ui_scale)
	var factor := clampf(screen.y/920,0.93,1.35)
	if bottom-top < 155:
		# Keep the shortcuts usable even if both the close-up and needs strip are present.
		if bottom-top < 85:
			hide()
			return
		factor = minf(factor,(bottom-top)/144)
	var narrow := screen.x < 840
	if narrow:
		factor = minf(factor,minf(0.8,(screen.x-24)/WIDTH))
	var available := (bottom-top)/factor
	var reserve:=0.0
	if live_view!=null and share_now:
		var controls:=102+ROW*4 if _tools else (52.0 if _folded else 102+ROW)
		reserve=live_view.arrange(home,available-controls-extra)
	var count := clampi(floori((available-reserve-102-extra)/ROW),0,1 if narrow else 5)
	if count != _count or flags != _flags:
		var first:=_page*_count
		_count = count
		_flags = flags
		_page=floori(first/float(_count)) if _count>0 else 0
		_turn(0)
		queue_redraw()
	var rows := 4 if _tools else (0 if _folded else _count)
	if _tools:
		factor = minf(factor,(bottom-top)/(102+ROW*4))
	size = Vector2(WIDTH,extra+(52 if _folded and not _tools else 102+ROW*rows))
	scale = Vector2.ONE*factor
	var y := bottom-size.y*factor if narrow or (_folded and not _tools) else clampf((screen.y-size.y*factor)*0.48,top+reserve*factor,bottom-size.y*factor)
	position = Vector2(screen.x-size.x*factor-(12 if narrow else 22),y).round()


# Only the public, short-lived, decision-bound card, never a private thought
# or text copied from the history / goals / resident notebook.
func _public_lines(feed, now: String, cutoff: String) -> Array:
	if not feed is Dictionary or feed.get("schema_version") != 5 or typeof(feed.get("privacy_veil")) != TYPE_BOOL or feed.privacy_veil:
		return []
	var card = feed.get("mind_card")
	var ident = feed.get("mind_decision_id")
	var expiry = feed.get("mind_expires_at")
	var stamp = feed.get("updated_at")
	if not card is Dictionary or not ident is String or ident.is_empty() or ident != feed.get("decision_id") or ident != card.get("decision_id"):
		return []
	if not stamp is String or not expiry is String or expiry != card.get("expires_at"):
		return []
	if stamp.length()!=19 or expiry.length()!=19 or stamp<=cutoff or stamp>now or now>=expiry:
		return []
	var stamp_sec := Time.get_unix_time_from_datetime_string(stamp)
	var end_sec := Time.get_unix_time_from_datetime_string(expiry)
	if end_sec-stamp_sec > 180 or end_sec <= stamp_sec or Time.get_datetime_string_from_unix_time(end_sec) != expiry:
		return []
	var lines := []
	for pair in [["intent","想法"],["next_plan","打算"],["reflection","回想"]]:
		var text = card.get(pair[0],"")
		if not text is String or text.length()>120 or text.contains("\n") or text.contains("\r"):
			return []
		if text.is_empty(): continue
		var originals=card.get("original",{})
		if not originals is Dictionary: return []
		var original=originals.get(pair[0],text)
		if not original is String or original.length()>480 or original.contains("\r"): return []
		var label: String = pair[1]
		for paragraph in original.split("\n",true):
			var line:=""
			for ch in paragraph:
				if line.length()>=13 or _font.get_string_size(line+ch,HORIZONTAL_ALIGNMENT_LEFT,-1,17).x>220:
					lines.append({"label":label,"text":line})
					label=""
					line=""
				line+=ch
			lines.append({"label":label,"text":line})
			label=""
	return lines


func _set_shared(lines: Array) -> void:
	if lines == _shared: return
	_shared = lines
	if _ideas: _page = 0
	queue_redraw()


func _total() -> int:
	return _shared.size() if _ideas else history.rows.size()


func _process(delta: float) -> void:
	if not visible or _folded or _tools or _ideas:
		return
	_poll -= delta
	if _poll <= 0:
		_poll = 1.5
		# Follow fresh events on page one. When someone is reading an
		# older page, keep the first visible receipt in the viewport.
		var index:=_page*_count
		var anchor:Dictionary=history.rows[index] if index>0 and index<history.rows.size() else {}
		if history.refresh():
			if not anchor.is_empty():
				for i in history.rows.size():
					var row:Dictionary=history.rows[i]
					if row.stamp==anchor.stamp and row.text==anchor.text and row.place==anchor.place:
						_page=floori(i/float(_count))
						break
			_turn(0)
			queue_redraw()


func _turn(direction: int) -> void:
	var last := floori(maxi(0,_total()-1)/float(maxi(_count,1)))
	_page = clampi(_page+direction,0,last)
	queue_redraw()


func activate(point: Vector2) -> bool:
	if live_view!=null and live_view.activate(point): return true
	if not is_visible_in_tree() or not get_global_rect().has_point(point):
		return false
	var p := get_global_transform().affine_inverse()*point
	if not _tools and not _letters.is_empty() and (p.y>=52 if _folded else (p.y>=size.y-50-ROW and p.y<size.y-50)):
		for i in _letters.size():
			if _letter_rect(i).has_point(p):
				selected.emit(_letters[i])
				break
	elif _folded and not _tools and p.x>=55 and p.x<102:
		selected.emit("目标")
	elif _folded and not _tools and p.x < 102:
		_folded = false
		_poll = 0
	elif (_folded and not _tools) or p.y >= size.y-50:
		var index := clampi(floori((p.x-10)/70),0,3)
		if _folded and not _tools:
			index = clampi(floori((p.x-102)/48),0,3)
		if index==2:
			selected.emit("贴纸")
		elif index == 3:
			_tools = not _tools
			_poll = 0
		else:
			selected.emit(["mode","size"][index])
	elif p.y <= 50:
		if _tools:
			_tools = false
		elif p.x>=137 and p.x<198 and not _folded:
			selected.emit("目标")
		elif p.x < 137 and not _folded:
			_ideas = p.x >= 68
			_page = 0
			_poll = 0
		elif p.x >= 255 or _folded:
			_folded = not _folded
			_poll = 0
		else:
			_turn(-1 if p.x < 226 else 1)
	elif _tools:
		var idx := 2*floori((p.y-51)/ROW)+int(p.x>=150)
		if idx >= 0 and idx < TOOLS.size():
			selected.emit("固定需求" if idx==2 and p.x<80 else TOOLS[idx])
	queue_redraw()
	return true


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.pressed:
		if event.button_index == MOUSE_BUTTON_LEFT:
			activate(event.global_position)
		elif event.button_index in [MOUSE_BUTTON_WHEEL_DOWN,MOUSE_BUTTON_WHEEL_UP] and not _tools and not _folded:
			_turn(1 if event.button_index == MOUSE_BUTTON_WHEEL_DOWN else -1)
		accept_event()


func _text(x: float,y: float,caption: String,pt := 16,ink := INK,strong := false) -> void:
	draw_string(_bold if strong else _font,Vector2(x,y),caption,HORIZONTAL_ALIGNMENT_LEFT,-1,pt,ink)


func _button(rect: Rect2,title: String,active := false) -> void:
	_chip.bg_color = Color("#c2f2e4") if active else Color("#eaf3ed")
	draw_style_box(_chip,rect)
	draw_string(_bold,rect.position+Vector2(0,rect.size.y*0.5+6),title,HORIZONTAL_ALIGNMENT_CENTER,rect.size.x,16,TEAL)


func _draw() -> void:
	if _flags.is_empty():
		return
	draw_style_box(_card,Rect2(Vector2.ZERO,size))
	if not _tools:
		for i in _letters.size():
			var key:String=_letters[i]
			_button(_letter_rect(i),SHORT[key] if _letters.size()>1 else LONG.get(key,_art_request),true)
	if _folded and not _tools:
		_text(11,32,"记录",16,INK,true)
		_button(Rect2(54,9,45,34),"目标")
		if not _shared.is_empty(): draw_circle(Vector2(47,18),4,TEAL)
		var captions := ["交互" if _flags[0] else "壁纸","UI－" if _flags[1] else "UI＋","贴纸","设置"]
		for i in 4:
			_button(Rect2(102+i*48,9,45,34),captions[i],i==2)
		return
	if _tools:
		_text(20,33,"小屋设置",19,INK,true)
	else:
		_button(Rect2(9,9,56,34),"记录",not _ideas)
		_button(Rect2(69,9,62,34),"想法",_ideas)
		_button(Rect2(136,9,58,34),"目标")
		if not _ideas and not _shared.is_empty(): draw_circle(Vector2(125,17),3,TEAL)
	if not _tools and not _folded and _count > 0:
		for i in 2:
			var x := 211+30*i
			var sign_x := 2 if i==0 else -2
			var ok := _page>0 if i==0 else (_page+1)*_count < _total()
			draw_polyline(PackedVector2Array([Vector2(x+sign_x,21),Vector2(x-sign_x,26),Vector2(x+sign_x,31)]),TEAL if ok else Color("#b5c7c4"),2.5,true)
	_text(257,31,"返回" if _tools else ("展开" if _folded else "收起"),15,TEAL,true)
	if _tools:
		for i in TOOLS.size():
			if i==2:
				_button(Rect2(13,53+ROW,64,35),"固定",_flags[2])
				_button(Rect2(83,53+ROW,64,35),"需求",false)
				continue
			_button(Rect2(13+(i%2)*140,53+floori(i/2.0)*ROW,134,35),"通用 API" if i==6 else TOOLS[i],(i==2 and _flags[2]) or (i==3 and _flags[3]))
	elif not _folded and _ideas and _count>0:
		if _shared.is_empty():
			_text(18,83,"她现在没有公开的想法",16,MUTE)
		for i in _count:
			var idx := _page*_count+i
			if idx>=_shared.size(): break
			var line: Dictionary = _shared[idx]
			var y := 52+i*ROW
			_text(16,y+26,line.label,15,TEAL,true)
			_text(64,y+26,line.text,16,INK)
	elif not _folded and _count>0:
		if history.rows.is_empty():
			_text(18,83,"还没有可显示的活动",16,MUTE)
		for i in _count:
			var idx := _page*_count+i
			if idx >= history.rows.size():
				break
			var row: Dictionary = history.rows[idx]
			var y := 52+i*ROW
			draw_line(Vector2(16,y),Vector2(284,y),Color("#e0ebe6"))
			var same_day: bool = row.stamp.left(10) == Time.get_date_string_from_system()
			if not same_day:
				_text(16,y+15,row.stamp.substr(5,5),12,MUTE)
			_text(16,y+(26 if same_day else 33),row.stamp.substr(11,5),15,MUTE)
			var label: String = row.text + (" ×%d" % row.count if row.count>1 else "")
			_text(74,y+26,label,15 if label.length()>8 else 16,INK,true)
			_text(284-_font.get_string_size(row.place,HORIZONTAL_ALIGNMENT_LEFT,-1,14).x,y+26,row.place,14,Color("#9b5528") if row.work else TEAL)
	var titles := ["交互" if _flags[0] else "壁纸","UI－" if _flags[1] else "UI＋","贴纸","记录" if _tools else "设置"]
	for i in 4:
		_button(Rect2(11+i*70,size.y-44,67,34),titles[i],i==2 or (i==3 and _tools))
