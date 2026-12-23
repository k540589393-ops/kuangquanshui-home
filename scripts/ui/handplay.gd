extends Control

# A visitor's gesture is ephemeral. No scheduler wake, movement, inventory or needs writes.
const LABEL := {"heart":"比心","five":"击掌","more":"等回应","wave":"挥手","flower":"送纸花","game":"猜拳","rock":"石头","scissors":"剪刀","paper":"布",
	"back":"返回","cancel":"撤回","hide":"收起","close":"关闭","again":"再来一次",
	"nod":"点头","glance":"看过来","tilt":"歪头","pass":"这次先不了","accept":"收下纸花"}
const HANDS := ["rock","scissors","paper"]
const INK := Color("#23465a")
const MINT := Color("#11695e")
const PEACH := Color("#ec866b")
var home
var state := "closed"
var rev := 0
var until := 0
var kind := ""
var hand := ""
var title := ""
var lines := []
var actions := []
var spoken:=""
var _drawn:=""
var _dice:=RandomNumberGenerator.new()
var burst := 0
var quick:=false
var answer_hand:=""
var token:Node3D
var previous := Rect2()
var font := SystemFont.new()
var paper := StyleBoxFlat.new()
var chip := StyleBoxFlat.new()


func _ready() -> void:
	_dice.randomize()
	hide()
	font.font_names=PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	paper.bg_color=Color("#fffdf5")
	paper.set_corner_radius_all(18)
	paper.shadow_color=Color("#23374a33")
	paper.shadow_size=6
	chip.set_corner_radius_all(11)
	RenderingServer.frame_post_draw.connect(_remember)


func _remember() -> void:
	previous=get_global_rect() if is_visible_in_tree() else Rect2()


func mask_preview(img: Image) -> void:
	if not previous.has_area(): return
	var ratio:=Vector2(img.get_size())/get_viewport_rect().size
	var box:=Rect2i(previous.position*ratio,previous.size*ratio).grow(10)
	img.fill_rect(box.intersection(Rect2i(Vector2i.ZERO,img.get_size())),Color("#ebf4ef"))


func allowed(redirect:=false) -> bool:
	return (home!=null and home.spot.permitted(redirect) and home.company.mode!="dnd"
		and home._can_view_need_panel(true) and not home.character._private_use
		and not home.character._silent_display and home.room_builder.active_room_id!="bathroom"
		and not home.objects.quiet()
		and not home.resident_screen.closed and not home.resident_screen.blocked)


func _show(stage: String, heading: String, detail: String, choices: Array) -> void:
	_release()
	spoken=""
	state=stage
	title=heading
	lines=[]
	for para in detail.split("\n",false):
		var line:=""
		for ch in para:
			if font.get_string_size(line+ch,HORIZONTAL_ALIGNMENT_LEFT,-1,17).x>292:
				lines.append(line)
				line=""
			line+=ch
		lines.append(line)
	actions=choices
	burst=Time.get_ticks_msec()
	sync(home)
	queue_redraw()


func dismiss_light()->void:
	if state=="menu" or (quick and state=="reply"):
		_release()
		quick=false
		state="closed"
		hide()

func tap()->bool:
	if not allowed():return false
	home.fixture_bubble.close()
	dismiss_light()
	if state!="closed":return open()
	quick=true
	var noticed:bool=home.play_dock.notice("wave")
	_show("menu","挥挥手" if noticed else "和矿泉水打个招呼","",["heart","five","flower","game","more","close"])
	return true


func open() -> bool:
	if not allowed() or not home.life_sidebar.visible: return false
	if state=="closed":
		quick=false
		home.play_dock.notice("touch")
	if state in ["small","waiting"]:
		_wait()
	elif state!="reply":
		_show("menu","和矿泉水打个招呼","轻互动会立即回应，忙时不打断。",["wave","heart","five","flower","game","more","close"])
	return true


func _wait() -> void:
	var status: String="你出了"+LABEL[hand]+" · 已藏好" if kind=="game" else ("你送出了一朵纸花" if kind=="flower" else "你挥了挥手")
	_show("waiting",status,"等她有空再看，15 分钟内有效。",["hide","cancel"])


# The game hand is chosen before the visitor can press a move. This local
# animation has no decision ID, dialogue, model context or persistent effect.
func play(op:String)->void:
	if not allowed() or op not in actions:return
	home.play_dock.clear_receipt()
	if state in ["menu","round"]:quick=true
	if op=="more":
		quick=false
		_show("deliberate","留给她有空时回应","她可以忽略，也可以自己决定回应。",["wave","flower","game","back"])
		return
	if op in ["back","close","again","hide","cancel"] or state not in ["menu","round"]:
		act(op)
		return
	if op=="game":
		if not home.spot._free(false) or home.spot.doc.state=="walking":
			_show("reply","稍后再玩","她正在忙，没有打断她。",["again","close"])
			return
		_drawn=HANDS[_dice.randi_range(0,2)]
		_show("round","猜拳 · 选一个手势","她已藏好手势，选好就揭晓。",HANDS+["back"])
		return
	if op=="wave":
		var noticed:bool=home.play_dock.notice("wave")
		_show("reply","打个招呼","挥挥手" if noticed else "她正在忙，没有打断她。",["again","close"])
		return
	if not home.spot._free(false) or home.spot.doc.state=="walking":
		_show("reply","稍后再玩","她正在忙，没有打断她。",["again","close"])
		return
	home.character.attention_kind=""
	if op in HANDS and _drawn in HANDS:
		var diff:=posmod(HANDS.find(_drawn)-HANDS.find(op),3)
		_show("reply",["平局","你赢了","她赢了"][diff],"你出%s，她出%s"%[LABEL[op],LABEL[_drawn]],["again","close"])
		answer_hand=_drawn
		_drawn=""
	elif op in ["heart","five","flower"]:
		_show("reply",{"heart":"一起比心","five":"隔空击掌","flower":"一朵小纸花"}[op],"",["again","close"])
		answer_hand="accept" if op=="flower" else op


func act(op: String) -> void:
	if not allowed() or op not in actions: return
	match op:
		"close","cancel","again","back":
			_release()
			state="closed"
			rev+=1
			hide()
			if op in ["again","back"]: open()
		"game":
			_show("choose","猜拳 · 先藏好你的手势","她出拳前看不到你的选择。",HANDS+["back"])
		"hide":
			_show("small","等她回应","",[])
		_:
			rev+=1
			quick=false
			hand=op if op in HANDS else ""
			kind="game" if not hand.is_empty() else op
			until=Time.get_ticks_msec()+900000
			_wait()


func context() -> Dictionary:
	if state not in ["waiting","small"] or Time.get_ticks_msec()>=until or not allowed(): return {}
	return {"rev":rev,"kind":kind}


func answer(order: Dictionary, decision: String) -> bool:
	if home==null: return false
	home.company.sync_mode()
	if decision.is_empty() or context().is_empty() or rev!=order.get("rev"): return false
	var op=order.get("op")
	var text=order.get("text","")
	if not text is String or text.length()>40 or "\n" in text or "\r" in text: return false
	if op not in ["wave","nod","glance","tilt","pass","say"] and not (kind=="flower" and op=="accept") and not (kind=="game" and op in HANDS): return false
	if op=="say" and text.strip_edges().is_empty(): return false
	var heading: String="矿泉水的回应"
	if op in HANDS:
		var diff: int=(HANDS.find(op)-HANDS.find(hand)+3)%3
		heading=["平局","你赢了","她赢了"][diff]
		text="你出%s，她出%s"%[LABEL[hand],LABEL[op]]+("\n"+text if not text.is_empty() else "")
	elif op!="say":
		heading="她的回应 · "+LABEL[op]
	home.character.attention_kind=""
	rev+=1
	_show("reply",heading,text,["again","close"])
	spoken=order.get("text","").strip_edges()
	if op in HANDS or op=="accept":
		answer_hand=op
	if op in ["wave","nod","tilt","glance"] and not home.character.greeting_active() and not home.character._is_walking and home.character._current_pose in ["idle","lounge_sit"] and not home.character.quiet_rest:
		home.character.express_to_observer(op,"","handplay",2.5)
	return true


func sync(main) -> void:
	home=main
	if quick and Time.get_ticks_msec()-burst>(2700 if state=="reply" else 5200):dismiss_light()
	if state in ["small","waiting"] and Time.get_ticks_msec()>=until:
		_show("expired","这次互动已结束","没有收到回应。",["again","close"])
		return
	visible=state!="closed" and home.life_sidebar.visible and allowed()
	if not visible:
		_release()
		return
	if not answer_hand.is_empty(): _gesture.call_deferred()
	var screen:=get_viewport_rect().size
	size=Vector2(154,46) if state=="small" else Vector2(332,106+24*lines.size()+(44 if actions.size()>4 else 0))
	var z:=minf(home.life_sidebar.scale.x,minf((screen.x-20)/size.x,(screen.y-20)/size.y))
	scale=Vector2.ONE*z
	var extent:=size*z
	var end:=screen-extent-Vector2(10,10)
	if home.play_dock.visible: end.y=maxf(10,home.play_dock.position.y-extent.y-88)
	position=Vector2(end.x, end.y)
	var side: Rect2=home.life_sidebar.get_global_rect()
	position.x=10 if home.play_dock.visible else clampf(side.position.x-extent.x-14,10,end.x)
	if home.spot_card.visible and home.spot_card.get_global_rect().intersects(Rect2(position,extent)):
		position.x=10
	if Time.get_ticks_msec()-burst<1200: queue_redraw()


func _button(i: int) -> Rect2:
	var top:=actions.size()>4 and i<4
	var count:=4 if top else (actions.size()-4 if actions.size()>4 else actions.size())
	var w:=(size.x-24)/count
	return Rect2(14+(i%4)*w,size.y-50-(44 if top else 0),w-4,37)


func activate(point: Vector2) -> bool:
	if not is_visible_in_tree() or not get_global_rect().has_point(point): return false
	if state=="small": return open()
	var p:=get_global_transform().affine_inverse()*point
	for i in actions.size():
		if _button(i).has_point(p):
			play(actions[i])
			break
	return true


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.button_index==MOUSE_BUTTON_LEFT and event.pressed:
		if event.double_click or activate(event.global_position): accept_event()


func _release() -> void:
	if is_instance_valid(token):
		token.hide()
		token.queue_free()
	token=null
	answer_hand=""


func _gesture() -> void:
	if answer_hand.is_empty(): return
	var a=home.character
	var t:float=(Time.get_ticks_msec()-burst)*.001
	if not is_visible_in_tree() or not allowed() or t>=2.25 or state!="reply" or a._current_pose not in ["idle","lounge_sit","inspect_low","window_gaze","computer_observe"] or a.quiet_rest or a.greeting_active() or a._is_walking:
		_release()
		return
	var art=preload("res://scripts/voxel/home_pieces.gd")
	if answer_hand in ["heart","five"]:
		var weight:=smoothstep(0,.3,t)*(1.-smoothstep(1.66,2.24,t))
		if answer_hand=="five":
			a._right_arm.rotation=a._right_arm.rotation.lerp(Vector3(-1.55-.50*sin(PI*clampf((t-.24)/.62,0,1)),0,.54),weight)
			a._head_pivot.rotation.z=.1*weight
		else:
			a._right_arm.rotation=a._right_arm.rotation.lerp(Vector3(-1.39,0,-.53),weight)
			a._left_arm.rotation=a._left_arm.rotation.lerp(Vector3(-1.39,0,.53),weight)
			a._head_pivot.rotation.z=-.14*weight
			if not is_instance_valid(token):
				token=art.group(a._body_root,"Heart",Vector3(0,.72,.41))
				var pixels:=["0110110","1111111","1111111","0111110","0011100","0001000"]
				for y in pixels.size():
					for x in 7:
						if pixels[y][x]=="1":
							art.box(token,Vector3(x-3,2-y,0)*.032,Vector3(.033,.033,.038),"#ffe8dd" if x==1 and y==1 else "#fe7295")
			token.scale=Vector3.ONE*maxf(.001,weight*(1+.08*sin(t*10)))
		return
	var flower:=answer_hand=="accept"
	if not is_instance_valid(token):
		token=art.group(a._right_arm,"Reply",Vector3(0,-.274,0))
		if flower:
			art.box(token,Vector3.ZERO,Vector3(.014,.24,.016),art.JADE)
			for i in 5:
				var q:=i*TAU/5
				art.box(token,Vector3(.048*sin(q),-.119+.048*cos(q),0),Vector3(.051,.051,.03),"#ff997e")
			art.box(token,Vector3(0,-.119,.018),Vector3(.058,.058,.033),art.HONEY)
		else:
			art.box(token,Vector3.ZERO,Vector3(.12,.092,.087),"#ffdec9")
			var count:=4 if answer_hand=="paper" else (2 if answer_hand=="scissors" else 0)
			for i in count:
				var dx:float=(i-(count-1)*.5)*(.062 if count==2 else .032)
				var digit:=art.box(token,Vector3(dx,-.075,0),Vector3(.027,.086,.044),"#ffdec9")
				digit.rotation.z=dx*9.
	var mix:=smoothstep(0.,.32,t)*(1.-smoothstep(1.76,2.25,t))
	var reveal:=smoothstep(.48,.8,t)
	token.scale=Vector3.ONE*maxf(.001,reveal*mix)
	a._right_arm.rotation=Vector3(-1.34-.72*reveal+.2*sin(15*t)*(1.-reveal),0,-.44)*mix
	if flower: a._left_arm.rotation=Vector3(-1.31,.03,-.18)*mix
	a._head_pivot.rotation.x=.145*mix


func _draw() -> void:
	draw_style_box(paper,Rect2(Vector2.ZERO,size))
	var progress:=clampf((Time.get_ticks_msec()-burst)/1100.0,0,1)
	var c:=Vector2(27,23)
	var radius:=8.0+sin(progress*PI)*4
	for i in 5:
		var angle:=i*TAU/5+progress*PI*0.8
		draw_circle(c+Vector2.from_angle(angle)*radius,5,PEACH if i%2==0 else Color("#f9b68c"),true,-1,true)
	draw_circle(c,5,Color("#f8d77d"),true,-1,true)
	draw_string(font,Vector2(49,30),title,HORIZONTAL_ALIGNMENT_LEFT,size.x-54,18,MINT)
	if state=="small": return
	for i in lines.size():
		draw_string(font,Vector2(18,58+24*i),lines[i],HORIZONTAL_ALIGNMENT_LEFT,295,17,INK)
	for i in actions.size():
		var r:=_button(i)
		var primary: bool=actions[i] not in ["back","close","cancel"]
		chip.bg_color=MINT if primary else Color("#e4f1eb")
		draw_style_box(chip,r)
		draw_string(font,r.position+Vector2(0,25),LABEL[actions[i]],HORIZONTAL_ALIGNMENT_CENTER,r.size.x,17,Color.WHITE if primary else MINT)
