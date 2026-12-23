extends Control

const Garden := preload("res://scripts/integrations/garden.gd")
const TEAL := Color("#196d67")
const INK := Color("#244651")
const SOFT := Color("#56736F")
var panel
var uid:=""
var location:=""
var revision:=-1
var page:=0
var view:={}
var picture:Texture2D
var note:=""
var check_after:=0.0
var supplies:=[]
var turn:=[]
var back_button:Button


func _button(x:int,y:int,w:int,title:String,callback:Callable,filled:=false) -> Button:
	var b:Button=panel._button(x,y,w,title,callback,filled)
	b.reparent(self,false)
	return b


func setup(p) -> void:
	panel=p
	size=p._card.size
	hide()
	texture_filter=CanvasItem.TEXTURE_FILTER_NEAREST
	_button(736,18,96,"关闭",panel.dismiss)
	back_button=_button(612,18,110,"回到起居",_back)
	supplies=[_button(47,389,168,"留一包矢车菊",_leave.bind("矢车菊"),true),
			_button(233,389,168,"留一只蓄水瓶",_leave.bind("蓄水瓶"),true)]
	turn=[_button(469,458,96,"上一张",_turn.bind(-1)),_button(714,458,96,"下一张",_turn.bind(1))]


func _back() -> void:
	for f in panel.objects.fixtures().values():
		if f.role=="linen":
			close()
			panel.browse(f.uid)
			return


func open(id:String) -> void:
	uid=id
	page=0
	note=""
	show()
	_refresh()


func close() -> void:
	hide()
	view.clear()
	uid=""
	picture=null
	revision=-1


func _turn(step:int) -> void:
	page+=step
	_refresh()


func _leave(kind:String) -> void:
	if not visible: return
	var ok:bool=panel.objects.leave_garden(uid,revision,kind)
	note="已经放在花盆旁了。" if ok else "花盆旁的物品有变化，请再看看。"
	_refresh()


func _process(delta:float) -> void:
	if not visible: return
	check_after-=delta
	if panel.objects._state.rev!=revision or check_after<=0: _refresh()


func _refresh() -> void:
	check_after=3.0
	if not panel.objects.available():
		panel.dismiss()
		return
	var registry:Dictionary=panel.objects.fixtures()
	if registry.get(uid,{}).get("role")!="planter":
		panel.dismiss()
		return
	location=registry[uid].location
	back_button.visible=registry.values().any(func(f):return f.role=="linen")
	var state:Dictionary=panel.objects._state
	revision=state.rev
	view=Garden.guest(state.garden,uid,int(Time.get_unix_time_from_system()))
	supplies[0].disabled="矢车菊" in view.seeds
	supplies[1].disabled=view.bottle
	supplies[0].text="已有矢车菊种子" if supplies[0].disabled else "留一包矢车菊"
	supplies[1].text="已有蓄水瓶" if view.bottle else "留一只蓄水瓶"
	page=clampi(page,0,maxi(0,view.photos.size()-1))
	for b in turn: b.visible=view.photos.size()>1
	turn[0].disabled=page==0
	turn[1].disabled=page+1>=view.photos.size()
	picture=null
	if not view.photos.is_empty():
		var im:=Image.new()
		if im.load_png_from_buffer(Marshalls.base64_to_raw(view.photos[page].png))==OK:
			picture=ImageTexture.create_from_image(im)
	queue_redraw()


func _text(x:int,y:int,w:int,t:String,pt:=17,c:=INK,center:=false) -> void:
	draw_string(panel._font,Vector2(x,y),t,HORIZONTAL_ALIGNMENT_CENTER if center else HORIZONTAL_ALIGNMENT_LEFT,w,pt,c)


func _draw() -> void:
	if view.is_empty(): return
	draw_style_box(panel._style(Color("#FFFCF3"),20),Rect2(Vector2.ZERO,size))
	_text(32,49,536,"起居   /   窗台花园",24)
	draw_style_box(panel._style(Color("#E7F3EB"),16),Rect2(22,78,403,445))
	draw_style_box(panel._style(Color("#F4EADA"),16),Rect2(440,78,395,445))
	_text(47,121,350,location+"   ·   花盆",19,TEAL)
	var p:Dictionary=view.plant
	var phase:=-1
	if p.is_empty():
		_text(47,170,355,"原来的绿植",24)
		_text(47,204,355,"她可以在旁边再种一盆花。",17,SOFT)
	else:
		phase=Garden.PHASE.find(p.stage)
		_text(47,170,355,p.seed+"   ·   "+p.stage,24)
		var hours:=ceili(float(p.water)/3600)
		_text(47,204,355,"土壤干了，补水后会继续生长。" if p.dry else "土壤湿润，水分还能维持约 %d 小时。" % hours,16,SOFT)
	for i in 5:
		var color:=TEAL if i<=phase else Color("#ACCBBF")
		draw_style_box(panel._style(color,5),Rect2(48+72*i,233,62,10))
		_text(45+72*i,270,66,Garden.PHASE[i],16,TEAL if i<=phase else SOFT,true)
	var device:Dictionary=panel.objects._state.get("dripper",{})
	if device.get("uid")==uid and device.phase in ["installed","enabled","fault"]:
		var status:String={"installed":"已关闭","enabled":"已开启","fault":"已断开"}[device.phase]
		_text(47,324,356,"滴灌%s · 余水 %d 小时 · 已浇 %d 次"%[status,ceili(device.water/3600.),device.count],16,TEAL)
	else:
		_text(47,324,356,"留给她的园艺用品",19,TEAL)
	_text(47,356,356,"她也可以用家里的清水和基础种子。",16,SOFT)
	_text(47,478,356,note,17,TEAL)
	_text(469,121,330,"她分享的花照",19,TEAL)
	if picture!=null:
		draw_rect(Rect2(505,141,268,264),Color("#FFFEF4"))
		draw_texture_rect(picture,Rect2(529,153,220,240),false)
		var card:Dictionary=view.photos[page]
		var day:=Time.get_datetime_dict_from_unix_time(int(card.at)+int(Time.get_time_zone_from_system().bias)*60)
		_text(464,434,350,"%d 月 %d 日    %s · %s" % [day.month,day.day,card.seed,card.stage],17,INK,true)
		_text(571,483,136,"%d  /  %d" % [page+1,view.photos.size()],16,TEAL,true)
	else:
		for i in range(8):
			var dir:=Vector2.from_angle(i*PI/4)
			draw_circle(Vector2(637,245)+dir*36,20,Color("#F69B87"))
		draw_circle(Vector2(637,245),26,Color("#FFCF6D"))
		_text(457,365,362,"还没有公开的花照",19,INK,true)
		_text(456,398,364,"她可以自己留着，也能放一张在这里。",16,SOFT,true)
