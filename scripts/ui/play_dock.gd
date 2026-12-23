extends Control
## Visitor-only shortcuts. Keep home/controller state and speech out of tap feedback.
const Icons = preload("bubble_icons.gd")
const LABELS := ["招手","逗猫","添茶","书架","送花","换装","更多","留邀请"]
const SYMBOLS := ["wave","wand","tea","book","flower","dress","table","invite"]
const CELL := 76
var simple := true
var home
var font:=SystemFont.new()
var plate:=StyleBoxFlat.new()
var highlight:=StyleBoxFlat.new()
var armed_until:=0
var flash:=0
var active:=-1
var message:=""
var tooltip:=Label.new()
var previous:=Rect2()

func _ready()->void:
	hide()
	font.font_names=PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	font.font_weight=650
	for style in [plate,highlight]:
		style.bg_color=Color("#fffaf0")
		style.set_corner_radius_all(19)
	plate.set_border_width_all(2)
	plate.border_color=Color("#4b7784")
	plate.shadow_color=Color("#22435d3d")
	plate.shadow_size=6
	highlight.bg_color=Color("#ffde99")
	mouse_default_cursor_shape=CURSOR_POINTING_HAND
	size=Vector2(CELL*LABELS.size()+12,76)
	tooltip.add_theme_font_override("font",font)
	tooltip.add_theme_font_size_override("font_size",16)
	tooltip.add_theme_color_override("font_color",Color("#174e59"))
	tooltip.add_theme_stylebox_override("normal",plate)
	tooltip.horizontal_alignment=HORIZONTAL_ALIGNMENT_CENTER
	tooltip.vertical_alignment=VERTICAL_ALIGNMENT_CENTER
	tooltip.mouse_filter=MOUSE_FILTER_IGNORE
	tooltip.hide()
	add_child(tooltip)
	RenderingServer.frame_post_draw.connect(_remember)

func _remember()->void:
	previous=tooltip.get_global_rect() if tooltip.is_visible_in_tree() else Rect2()

func mask_preview(image:Image)->void:
	if not previous.has_area(): return
	var ratio:=Vector2(image.get_size())/get_viewport_rect().size
	image.fill_rect(Rect2i(previous.position*ratio,previous.size*ratio).grow(9).intersection(Rect2i(Vector2i.ZERO,image.get_size())),Color("#ebf4ef"))

func sync(main,allowed:bool)->void:
	home=main
	if not home.character.attention_kind.is_empty() and (not allowed or not _can_notice()):
		home.character.attention_kind=""
	var screen:=get_viewport_rect().size
	visible=allowed and home._house.active and home.life_sidebar.visible and screen.x>=720 and screen.y>=430 and home.audience_panel.bottom_margins().x==0 and simple
	if not visible or home.autonomy.is_silent() or home.room_builder.active_room_id=="bathroom" or home.resident_screen.closed or home.doorstep.active():
		tooltip.hide()
		flash=0
		armed_until=0
		active=-1
	if not visible:return
	var side:Rect2=home.life_sidebar.get_global_rect()
	var f:=minf(clampf(screen.y/900.,1.,1.35),(side.position.x-38.)/size.x)
	scale=Vector2.ONE*f
	var bottom:=screen.y-(88 if home._wallpaper_active else 28)
	if home.hud.need_panel.pinned: bottom=minf(bottom,home.hud.need_panel.position.y-12)
	position=Vector2(maxf(12,minf((screen.x-size.x*f)*.5,side.position.x-size.x*f-18)),bottom-size.y*f).round()
	if armed_until>0 and Time.get_ticks_msec()>armed_until:
		disarm()
	if flash>0 and Time.get_ticks_msec()>flash:
		tooltip.hide()
		flash=0
		active=-1
		queue_redraw()

func receipt(line:String)->void:
	if not visible:return
	message=line
	tooltip.text=line
	var width:=minf(size.x,36+font.get_string_size(line,HORIZONTAL_ALIGNMENT_LEFT,-1,16).x)
	tooltip.size=Vector2(width,42)
	tooltip.position=Vector2(315+(size.x-315-width)/2,-58) if width<=size.x-315 else Vector2((size.x-width)/2,-114)
	tooltip.show()
	flash=Time.get_ticks_msec()+2450
	queue_redraw()

func clear_receipt()->void:
	flash=0
	active=-1
	tooltip.hide()
	armed_until=0
	queue_redraw()


func disarm()->bool:
	var armed:=Time.get_ticks_msec()<armed_until
	armed_until=0
	queue_redraw()
	if active==7:
		flash=0
		tooltip.hide()
	return visible and armed

func _can_notice()->bool:
	var decision:Dictionary=home.autonomy.get_active_decision_summary()
	return (home.handplay.allowed() and home.life_sidebar.visible and home.company.mode=="available"
		and home.autonomy._active_event_id.is_empty() and (not decision.locked or decision.status in ["completed","no_op"])
		and not home.autonomy._waiting_for_arrival and home.handplay.answer_hand.is_empty()
		and not home.spot.moving() and not home.spot.furniture.active() and home.spot.doc.state!="walking" and not home.privacy_veil.active
		and not home._public_view and not home.doorstep.active())


func notice(kind:String,point:=Vector3.ZERO)->bool:
	if home==null or not _can_notice():return false
	return home.character.notice_touch(kind,point if kind=="floor" else home._camera.global_position)


func choose(index:int)->void:
	if not visible or index<0 or index>=LABELS.size():return
	if disarm() and index==7:return
	home.fixture_bubble.close()
	home.handplay.dismiss_light()
	if index==6:
		simple=false
		home._sync_desktop_toolbar()
		return
	if index==5:
		home._toggle_appearance(true)
		return
	home.company.sync_mode()
	if not home.handplay.allowed():
		receipt("当前不方便互动 · 未送出")
		return
	active=index
	match index:
		0:
			var seen:=notice("wave")
			receipt("你挥了挥手" if seen else "你挥了挥手 · 没有打断她")
		4:
			var hands=home.handplay
			if hands.state not in ["closed","menu"]:
				hands.open()
				receipt("请先查看上一条互动")
				return
			if hands.open():
				hands.play("flower")
				if hands.answer_hand=="accept":receipt("你送了一朵纸花")
		1,2:
			if not home.lounge.available():
				receipt("客厅暂不可用")
				return
			var result:Dictionary=home.lounge.guest({"action":"play" if index==1 else "pour","rev":home.lounge.ledger.snapshot().rev})
			if result.get("ok"):
				receipt("你挥了挥逗猫棒" if index==1 else "你给茶杯添了茶")
			else:receipt("两杯茶都满了" if result.get("error")=="tea_ready" else "客厅状态已变化，请重试")
		3:home.spot.by_shelf()
		7:
			armed_until=Time.get_ticks_msec()+10000
			receipt("选空地留给她稍后考虑 · 再点取消")
			flash=armed_until

func activate(point:Vector2)->bool:
	if not is_visible_in_tree() or not get_global_rect().has_point(point):return false
	var p:=get_global_transform().affine_inverse()*point
	choose(floori((p.x-6)/CELL))
	return true

func _gui_input(event:InputEvent)->void:
	if event is InputEventMouseButton and event.button_index==MOUSE_BUTTON_LEFT and event.pressed:
		if not event.double_click:activate(event.global_position)
		accept_event()

func _draw()->void:
	draw_style_box(plate,Rect2(Vector2.ZERO,size))
	for i in LABELS.size():
		var x:=6+i*CELL
		if i==active and flash>0:draw_style_box(highlight,Rect2(x+2,5,CELL-4,65))
		if i>0:draw_line(Vector2(x,21),Vector2(x,56),Color("#e7d7b9"),1.5)
		Icons.draw(self,SYMBOLS[i],Vector2(x+22,10),2.)
		draw_string(font,Vector2(x,61),"取消" if i==7 and armed_until>0 else LABELS[i],HORIZONTAL_ALIGNMENT_CENTER,CELL,17,Color("#554539"))
