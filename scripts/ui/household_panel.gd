extends Control

# Guest view. No actor, private inventory, countdown, or interior camera.
const Icons := preload("bubble_icons.gd")
const Linen := preload("res://scripts/integrations/linen.gd")
const TEAL := Color("#156b68")
const INK := Color("#193e4b")
const MUTED := Color("#536d74")
var panel
var uid:=""
var revision:=-1
var receipt:=""
var supplies:=[]
var entries:={}
var rooms:={}
var _zones:={}
var station:=""
var devices:=preload("piece_panel.gd").new()


func _button(x:int,y:int,w:int,label:String,callback:Callable,primary:=false) -> Button:
	var b:Button=panel._button(x,y,w,label,callback,primary)
	b.reparent(self,false)
	return b


func setup(p) -> void:
	panel=p
	size=panel._card.size
	hide()
	_button(736,18,96,"关闭",panel.dismiss)
	var i:=0
	for kind in Linen.TOWELS+Linen.WASH:
		supplies.append(_button(462+(i%2)*179,277+floori(i/2.0)*56,164,"放一份  "+kind,_leave.bind(kind),i>=2))
		i+=1
	for role in ["journal","closet","bedside"]:
		var x:=34+entries.size()*130
		entries[role]=_button(x,458,121,{"journal":"日记桌","closet":"衣柜","bedside":"床头灯"}[role],_browse.bind(role))
	entries.planter=_button(334,18,158,"窗台花园",_browse.bind("planter"),true)
	_button(516,18,198,"下一只用品篮",_cycle).name="NextBasket"
	_button(191,18,126,"生活家具",devices.open,true).name="Furniture"
	add_child(devices)
	devices.setup(self)


func open(id:String) -> void:
	uid=id
	receipt=""
	show()
	_refresh()


func close() -> void:
	devices.close(false)
	hide()
	rooms.clear()
	_zones.clear()
	station=""
	uid=""
	revision=-1
	receipt=""


func _browse(role:String) -> void:
	for f in panel.objects.fixtures().values():
		if f.role==role:
			close()
			panel.browse(f.uid)
			return


func _cycle() -> void:
	var fixtures:Dictionary=panel.objects.fixtures()
	var ids:=fixtures.keys().filter(func(k):return fixtures[k].role=="linen")
	if ids.size()>1: open(ids[posmod(ids.find(uid)+1,ids.size())])


func _leave(kind:String) -> void:
	if not visible or not panel.objects.available(): return
	var ok:bool=panel.objects.leave_supply(uid,revision,kind)
	receipt="已放好一份"+kind if ok else "篮子已满或物品有变化，未放入"
	_refresh()


func _refresh() -> void:
	if not panel.objects.available():
		panel.dismiss()
		return
	var registry:Dictionary=panel.objects.fixtures()
	if registry.get(uid,{}).get("role")!="linen":
		panel.dismiss()
		return
	station=registry[uid].room_id
	revision=panel.objects._state.rev
	for role in entries:
		entries[role].disabled=not registry.values().any(func(f):return f.role==role)
	get_node("NextBasket").visible=registry.values().filter(func(f):return f.role=="linen").size()>1
	rooms={}
	for rid in panel._house.neighbors.layouts:
		var layout:Dictionary=panel._house.neighbors.layouts[rid]
		var origin:Vector3=panel._house.neighbors.origins[rid]
		var title:String="洗浴间" if rid=="bathroom" and layout.room_name=="卫生间" else layout.room_name
		rooms[rid]={"name":title,"rect":Rect2(origin.x,origin.z,layout.grid_size[0],layout.grid_size[1])}
	queue_redraw()


func _text(x:int,y:int,w:int,t:String,pt:=17,c:=INK,center:=false) -> void:
	draw_string(panel._font,Vector2(x,y),t,HORIZONTAL_ALIGNMENT_CENTER if center else HORIZONTAL_ALIGNMENT_LEFT,w,pt,c)


func _gui_input(event:InputEvent) -> void:
	if event is InputEventMouseButton and event.button_index==MOUSE_BUTTON_LEFT and event.pressed:
		for rid in _zones:
			if not _zones[rid].has_point(event.position): continue
			accept_event()
			if rid==station or rid=="bathroom":
				receipt="洗浴用品只在门外补给"
				queue_redraw()
			else: panel.view_requested.emit(rid)
			return


func _draw() -> void:
	if rooms.is_empty(): return
	draw_style_box(panel._style(Color("#fffdf6"),20),Rect2(Vector2.ZERO,size))
	_text(30,48,152,"起居用品篮",23)
	draw_style_box(panel._style(Color("#f3ecde"),16),Rect2(22,78,402,445))
	draw_style_box(panel._style(Color("#e8f3ee"),16),Rect2(441,78,395,445))
	_text(42,117,178,"小屋平面图",19,TEAL)
	_text(212,117,202,"点房间查看位置",16,MUTED)
	var bounds:Rect2=rooms.values()[0].rect
	for row in rooms.values(): bounds=bounds.merge(row.rect)
	var unit:=minf(362.0/bounds.size.x,298.0/bounds.size.y)
	var start:=Vector2(223,284)-bounds.get_center()*unit
	for rid in rooms:
		var r:Rect2=rooms[rid].rect
		var rect:=Rect2(start+r.position*unit,r.size*unit).grow(-2)
		_zones[rid]=rect
		var here:bool=rid==station
		draw_style_box(panel._style(TEAL if here else Color("#fffdf8"),7),rect)
		var label:String="手作间" if rooms[rid].name=="手作收纳室" else rooms[rid].name
		var pt:=clampi(int((rect.size.x-4)/maxi(1,label.length())),11,16)
		_text(int(rect.position.x),int(rect.get_center().y)+6,int(rect.size.x),label,pt,Color.WHITE if here else INK,true)
	Icons.draw(self,"wash",Vector2(465,107),3.4)
	_text(536,128,288,rooms[station].name+"门外",21,TEAL)
	_text(536,157,260,"只放用品，不移动镜头",16,MUTED)
	_text(464,209,356,"给她放一份干毛巾或洗护用品。",18)
	_text(464,240,356,"她可以随时取用，也可以继续用基础款。",16,MUTED)
	_text(464,431,360,receipt,17,TEAL)
	_text(464,490,352,"篮子不显示她的选择或使用记录。",16,MUTED)
