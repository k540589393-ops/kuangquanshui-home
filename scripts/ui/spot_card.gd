extends Control

const INK := Color("#224654")
const TEAL := Color("#126d62")
var invite
var rev := -1
var actions := []
var page := 0
var lines := PackedStringArray()
var pulse:=0
var pin := Vector2.INF
var signature := []
var heading := ""
var status := ""
var font := SystemFont.new()
var paper := StyleBoxFlat.new()
var chip := StyleBoxFlat.new()
var previous := Rect2()
var last_pin := Rect2()


func _ready() -> void:
	hide()
	font.font_names=PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	paper.bg_color=Color("#fffdf5")
	paper.set_corner_radius_all(16)
	paper.shadow_size=6
	paper.shadow_color=Color("#27435730")
	chip.set_corner_radius_all(10)
	RenderingServer.frame_post_draw.connect(_remember)


func _remember() -> void:
	previous=get_global_rect() if is_visible_in_tree() else Rect2()
	last_pin=Rect2(get_global_transform()*pin-Vector2(42,64),Vector2(84,100)) if previous.has_area() and pin.is_finite() else Rect2()


func mask_preview(img: Image) -> void:
	var ratio:=Vector2(img.get_size())/get_viewport_rect().size
	for r in [previous,last_pin]:
		if r.has_area():
			var box:=Rect2i(r.position*ratio,r.size*ratio).grow(6)
			img.fill_rect(box.intersection(Rect2i(Vector2i.ZERO,img.get_size())),Color("#ebf4ef"))


func sync(home) -> void:
	invite=home.spot
	invite.tick()
	var side=home.life_sidebar
	var draft: bool=not invite.draft.is_empty()
	var d: Dictionary=invite.draft if draft else invite.doc
	visible=(side.visible and home._house.active and not home.autonomy.is_silent() and not home.resident_screen.closed
		and not home.doorstep.active() and home.room_builder.active_room_id!="bathroom"
		and (draft or d.state!="closed"))
	if not visible: return
	var room: Dictionary=home._house.neighbors.layouts.get(d.room,{})
	var label: String=room.get("room_name",d.room)
	var state: String="draft" if draft else d.state
	var key:=[invite.doc.rev,d.room,d.cell,d.get("purpose",""),state,invite.error,home.room_builder.active_room_id,home.character._is_walking]
	if key!=signature:
		if rev!=invite.doc.rev: page=0
		rev=invite.doc.rev
		signature=key
		pulse=Time.get_ticks_msec()
		heading="%s   ·   %s  (%d, %d)"%[{"sit":"沙发旁","read":"书柜旁","near":"家具旁"}.get(d.get("purpose",""),"地点邀请"),label,d.cell[0]+1,d.cell[1]+1]
		lines.clear()
		if draft:
			status="现在邀她过来，或留给她稍后考虑"
			actions=[["local","邀她来"],["send","留邀请"],["cancel","取消"]]
		else:
			status=invite.STATES[state]
			if state=="walking":
				var current: Dictionary=home._house.neighbors.layouts.get(home.room_builder.active_room_id,{})
				status=("行走中" if home.character._is_walking else "已接受")+"   ·   "+str(current.get("room_name",""))
			actions=[["withdraw","撤回邀请"]] if invite.pending() else ([] if state=="walking" else [["close","收起"]])
			var content: String=d.get("text","")
			if not d.get("impression","").is_empty():
				if not content.is_empty(): content+="\n"
				content+="想法  ·  "+d.impression
			if not content.is_empty():
				for para in content.split("\n",true):
					var line:=""
					for ch in para:
						if font.get_string_size(line+ch,HORIZONTAL_ALIGNMENT_LEFT,-1,17).x>286:
							lines.append(line)
							line=""
						line+=ch
					lines.append(line)
				if lines.size()>4: actions.append(["more","翻页"])
		if not invite.error.is_empty(): status=invite.error
		queue_redraw()
	var screen:=get_viewport_rect().size
	size=Vector2(320,90+(0 if lines.is_empty() else 26+24*mini(4,lines.size()))+(0 if actions.is_empty() else 44))
	var z:=minf(side.scale.x,minf((screen.x-16)/size.x,(screen.y-30)/size.y))
	scale=Vector2.ONE*z
	var corner: Vector2=side.get_global_rect().position
	if side.live_view!=null and side.live_view.visible: corner=side.live_view.get_global_rect().position
	position=Vector2(screen.x-size.x*z-18,corner.y-12-size.y*z)
	if position.y<90:
		position=Vector2(maxf(6,corner.x-size.x*z-12),clampf(corner.y,12,screen.y-size.y*z-12))
	var next:=Vector2.INF
	if home._house.neighbors.origins.has(d.room) and state not in ["withdrawn","changed","expired","declined"]:
		var center: Vector3=home._house.neighbors.origins[d.room]-home._house.origin+Vector3(d.cell[0]+0.5,0.06,d.cell[1]+0.5)
		if not home._camera.is_position_behind(center):
			next=get_global_transform().affine_inverse()*home._camera.unproject_position(center)
	if next.is_finite() and Time.get_ticks_msec()-pulse<1400:queue_redraw()
	if pin!=next:
		pin=next
		queue_redraw()


func _button(i: int) -> Rect2:
	var w:=(size.x-28)/actions.size()
	return Rect2(12+i*w,size.y-48,w-4,36)


func activate(point: Vector2) -> bool:
	if not is_visible_in_tree() or not get_global_rect().has_point(point): return false
	var p:=get_global_transform().affine_inverse()*point
	for i in actions.size():
		if not _button(i).has_point(p): continue
		var op: String=actions[i][0]
		if op=="more":
			page=(page+1)%ceili(lines.size()/4.0)
			queue_redraw()
		else:
			invite.act(op,rev)
			sync(invite.home)
		break
	return true


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.button_index==MOUSE_BUTTON_LEFT and event.pressed:
		if activate(event.global_position): accept_event()


func _draw() -> void:
	if pin.is_finite():
		var p:=(Time.get_ticks_msec()-pulse)/1350.0
		if p<1:draw_arc(pin,14+24*p,0,TAU,48,Color(TEAL,1-p),3,true)
		draw_circle(pin,15,Color("#ffedaf99"))
		draw_arc(pin,15,0,TAU,36,TEAL,2,true)
		draw_line(pin,pin-Vector2(0,24),TEAL,3,true)
		draw_circle(pin-Vector2(0,25),9,TEAL)
		draw_circle(pin-Vector2(0,25),4,Color("#ffda86"))
	draw_style_box(paper,Rect2(Vector2.ZERO,size))
	draw_string(font,Vector2(16,30),heading,HORIZONTAL_ALIGNMENT_LEFT,288,18,TEAL)
	draw_string(font,Vector2(16,61),status,HORIZONTAL_ALIGNMENT_LEFT,288,16,INK)
	if not lines.is_empty():
		var subtitle:="她的回应" if lines.size()<=4 else "她的回应   %d / %d"%[page+1,ceili(lines.size()/4.0)]
		draw_string(font,Vector2(16,89),subtitle,HORIZONTAL_ALIGNMENT_LEFT,286,15,TEAL)
		for i in mini(4,lines.size()-4*page):
			draw_string(font,Vector2(16,114+24*i),lines[4*page+i],HORIZONTAL_ALIGNMENT_LEFT,288,17,INK)
	for i in actions.size():
		var r:=_button(i)
		var primary: bool=actions[i][0]=="local"
		chip.bg_color=TEAL if primary else Color("#def0e9")
		draw_style_box(chip,r)
		draw_string(font,r.position+Vector2(0,24),actions[i][1],HORIZONTAL_ALIGNMENT_CENTER,r.size.x,17,Color.WHITE if primary else TEAL)
