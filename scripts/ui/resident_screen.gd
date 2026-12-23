extends Control

# This screen belongs to the resident. The owner's existing veil remains independent.
const Store:=preload("res://scripts/integrations/lounge_store.gd")
const PATH:="res://data/.window/state.json"
var home
var store:=Store.new()
var state:={"rev":0,"closed":false,"sign":false,"start":"","spans":[],"decision":""}
var closed:=false
var blocked:=false
var _font:=SystemFont.new()
var _generation:=0


func setup(owner_home) -> void:
	home=owner_home
	set_anchors_and_offsets_preset(Control.PRESET_FULL_RECT)
	mouse_filter=Control.MOUSE_FILTER_STOP
	_font.font_names=PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	var saved=store.load_state(PATH)
	if saved is Dictionary and saved.is_empty():
		hide()
		return
	if _valid(saved): state=saved
	else:
		state.closed=true
		state.rev=-1
	_install(true)


static func _valid(s) -> bool:
	if not s is Dictionary or not s.get("closed") is bool or not s.get("sign") is bool: return false
	if not s.get("start") is String or not s.get("spans") is Array or not s.get("decision") is String: return false
	if typeof(s.get("rev")) not in [TYPE_INT,TYPE_FLOAT] or s.rev<1 or s.rev!=int(s.rev): return false
	for span in s.spans:
		if not span is Array or span.size()!=2 or not span[0] is String or not span[1] is String: return false
		if span[0].length()!=19 or span[1].length()!=19 or span[0]>span[1]: return false
	return s.closed==(s.start.length()==19)


func hidden(stamp:String) -> bool:
	if closed: return true
	if not state.spans.is_empty() and stamp.length()<19: return true
	for period in state.spans:
		if stamp.left(19)>=period[0] and stamp.left(19)<=period[1]: return true
	return false


func context() -> Dictionary:
	return {"rev":state.rev,"closed":closed,"sign":state.sign} if state.rev>=0 else {}


func change(order:Dictionary,decision:String) -> bool:
	if state.rev<0 or decision.is_empty() or decision==state.decision or order.get("rev")!=state.rev: return false
	if not order.get("closed") is bool or not order.get("sign",false) is bool: return false
	if order.closed==closed and (not closed or state.sign==order.get("sign",false)): return false
	var now:=Time.get_datetime_string_from_system()
	var next:=state.duplicate(true)
	next.rev+=1
	next.decision=decision
	next.closed=order.closed
	next.sign=order.closed and order.get("sign",false)
	if order.closed and not closed: next.start=now
	if not order.closed:
		if now<state.start: return false
		next.spans.append([state.start,now])
		next.start=""
	if not store.save(next): return false
	state=next
	_install(false)
	return true


func _install(boot:bool) -> void:
	closed=state.closed
	blocked=true
	_generation+=1
	show()
	queue_redraw()
	get_viewport().gui_release_focus()
	home.audience_panel.resident_cutoff=state.start if closed else state.spans.back()[1]
	home.audience_panel.resident_blocked=closed
	home.audience_panel._clear_cached_state()
	home.audience_panel._headline=""
	home.audience_panel._stamp=-1
	home.audience_panel.hide()
	home.showcase.resident_blocked=closed
	home.showcase.resident_cutoff=Time.get_unix_time_from_system() if not boot else (Time.get_unix_time_from_datetime_string(home.audience_panel.resident_cutoff)-28800)
	home.showcase._hide_card()
	home.activity_view.resident_blocked=closed
	home.activity_view.current=""
	home.activity_view._art_hash=""
	home.activity_view._art_data={}
	home.activity_view._art_texture=null
	home.activity_view.hide()
	home.activity_view.set_expanded(false)
	home.life_sidebar.history.set_private_periods(closed,state.spans)
	home.life_sidebar.hide()
	home.life_bubble.clear()
	if not boot:
		for panel in [home.kitchen_panel,home.appearance_panel,home.lounge_panel,home.workshop_panel,home.art_panel,home.foyer_panel,home.goal_panel,home.company_panel,home.api_panel]:
			if panel.visible: panel.dismiss()
	if not closed: _reveal(_generation)


func _reveal(ticket:int) -> void:
	# Let every covered panel refresh once before revealing the current scene.
	await get_tree().process_frame
	await get_tree().process_frame
	if ticket!=_generation or closed: return
	blocked=false
	hide()


func _input(_event:InputEvent) -> void:
	if blocked: get_viewport().set_input_as_handled()


func _box(x:float,y:float,w:float,h:float,c:String) -> void:
	draw_rect(Rect2(x,y,w,h),Color(c))


func _leaves(x:int,y:int,seed_value:int) -> void:
	var colors:=["#406849","#699055","#93AE57","#BFD06D"]
	for i in 8:
		var dx:=x+((i*13+seed_value)%11)-5
		var dy:=y+((i*7+seed_value)%7)-3-i%4
		_box(dx,dy,4,3,colors[i%4])
		_box(dx+1,dy-1,3,1,colors[mini(3,i%4+1)])
	if seed_value%2==0:
		_box(x+2,y-4,3,3,"#FFF6D1")
		_box(x+3,y-3,1,1,"#E49833")


func _planter(x:int,y:int,wide:bool) -> void:
	var w:=20 if wide else 12
	_box(x-3,y+1,w+8,2,"#94704C55")
	_box(x,y-11,w,12,"#804D34")
	_box(x+1,y-10,w-2,10,"#C37745")
	for j in range(1,w-2,4): _box(x+j,y-9,3,8,"#DA9254")
	_box(x-1,y-12,w+2,3,"#794632")
	_box(x-1,y-12,w+1,2,"#F8BD78")
	for j in range(1,w-2,5):
		_box(x+j+2,y-16,1,5,"#446145")
		_leaves(x+j+2,y-12-(j%4),j+1)


func _draw() -> void:
	if not blocked: return
	var screen:=get_viewport_rect().size
	draw_rect(Rect2(Vector2.ZERO,screen),Color("#F2D6A1"))
	var u:=minf(screen.x/144.0,screen.y/92.0)
	var origin:=((screen-Vector2(144,92)*u)*.5).round()
	draw_set_transform(origin,0,Vector2.ONE*u)
	var extra:=ceili(screen.x/u)+10
	_box(-extra,68,3*extra,extra,"#E5B97F")
	for i in range(0,18):
		for j in range(-10,15):
			var x:=j*18+9*(i%2)
			_box(x,68+i*6,17.7,5.7,["#F6D6A1","#F3CE95","#EAC58D"][(i+j+12)%3])
	_box(-extra,64,extra*3,5,"#A76340")
	_box(-extra,62,extra*3,2,"#FFEBB9")
	for col in [-6,20,106,132]:
		_box(col,0,5,68,"#9E6542")
		_box(col,0,1,68,"#D59756")
		_box(col+5,1,2,67,"#C79053")
	_box(30,7,84,64,"#AD7147")
	_box(34,8,76,62,"#77452F")
	_box(38,9,68,60,"#503737")
	for j in 11:
		var x:=39+j*6
		_box(x,11,5.9,57,"#D68B50")
		_box(x,12,5.5,55,"#F3BB6E" if j%3 else "#EFA75B")
		_box(x,14,0.5,50,"#FFE29A")
		_box(x+2,16+j*7%20,1,3+j%6,"#E29753")
		_box(x+3,35+j%7,1,2,"#FFD58A")
	_box(39,11,66,5,"#8D492C55")
	_box(39,45,66,22,"#306668")
	_box(39,45,66,1,"#65A19B")
	_box(39,66,66,1,"#234953")
	for j in 11:
		_box(39+j*6,46,0.5,20,"#284E56")
	for j in 5:
		_box(42+12*j,62,6,1,"#E3D7A0")
		_box(48+12*j,61,5,1,"#A2CCB9")
	for r in [[58,55,19,4],[60,53,15,2],[62,51,10,2],[62,59,12,1],[76,54,4,2],[79,52,3,3],[77,51,2,2],[81,50,3,2],[66,48,1,2],[64,47,2,1],[67,47,2,1]]:
		_box(r[0],r[1],r[2],r[3],"#FFF0C0")
	_box(61,55,2,2,"#234654")
	_box(69,57,3,1,"#DE9651")
	_box(98,27,4,13,"#FBD58E")
	_box(98,26,4,13,"#875135")
	_box(99,27,2,11,"#50332E")
	for r in [[26,5,92,6,"#694633"],[23,3,98,4,"#9E5839"],[23,3,98,1,"#F5B367"],
		[32,10,80,2,"#D48C4C"],[29,69,86,5,"#8B5537"],[29,69,86,2,"#FFC884"],
		[25,74,94,5,"#9F684B"],[25,74,94,3,"#FFE0A2"],[21,79,102,3,"#CA955B"]]:
		_box(r[0],r[1],r[2],r[3],r[4])
	for j in 11:
		_leaves(22+j*5,6+j%3,j)
		_leaves(119-j*4,5+j%4,j+1)
	for j in 7:
		_leaves(29+3*(j%2),11+3*j,j)
		if j<4: _leaves(109+2*(j%2),10+3*j,j+5)
	_planter(7,72,true)
	_planter(117,71,false)
	_planter(129,76,false)
	if state.sign and closed:
		draw_line(Vector2(59,26),Vector2(72,19),Color("#87512D"),.65)
		draw_line(Vector2(72,19),Vector2(85,26),Color("#87512D"),.65)
		_box(71,18,2,2,"#734A35")
		_box(55,26,34,13,"#915635")
		_box(55,25,34,12,"#71402C")
		_box(56,26,32,10,"#97603E")
		_box(56,26,32,1,"#BC8251")
		for x in [57,86]: _box(x,30,1,2,"#FFD38C")
		draw_set_transform(Vector2.ZERO)
		draw_string(_font,origin+Vector2(58,33.4)*u,"请稍等",HORIZONTAL_ALIGNMENT_CENTER,28*u,clampi(roundi(5*u),8,84),Color("#FFF4D5"))
