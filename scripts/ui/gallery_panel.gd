extends Control

const Art := preload("../integrations/atelier.gd")
const INK := Color("#213D49")
const GREEN := Color("#196860")
const LIGHT := Color("#E7F1EB")
var panel
var uid:=""
var view:={}
var textures:=[]
var index:=0
var cursor:=-1
var spot:=Vector2(-1,-1)
var note:=LineEdit.new()
var caption:=Label.new()
var send:Button
var prev:Button
var next:Button
var hint:=""


func _button(x:int,y:int,w:int,label:String,action:Callable,primary:=false) -> Button:
	var b:Button=panel._button(x,y,w,label,action,primary)
	b.reparent(self,false)
	return b


func setup(p) -> void:
	panel=p
	size=p._card.size
	hide()
	_button(742,17,90,"关闭",p.dismiss)
	_button(596,17,132,"看照片墙",_locate)
	prev=_button(620,423,90,"上一条",_turn.bind(-1))
	next=_button(726,423,90,"下一条",_turn.bind(1))
	send=_button(463,478,114,"留在这里",_send,true)
	for c in [note,caption]:
		add_child(c)
		c.add_theme_font_override("font",p._font)
		c.add_theme_font_size_override("font_size",16)
		c.add_theme_color_override("font_color",INK)
	note.position=Vector2(35,478)
	note.size=Vector2(416,38)
	note.add_theme_stylebox_override("normal",p._style(Color.WHITE,9))
	note.add_theme_color_override("font_placeholder_color",Color("#567572"))
	note.add_theme_color_override("caret_color",INK)
	note.placeholder_text=" 先点画面圈出细节，再写一句话"
	note.max_length=80
	var scroller:=ScrollContainer.new()
	add_child(scroller)
	scroller.position=Vector2(622,137)
	scroller.size=Vector2(203,270)
	scroller.horizontal_scroll_mode=ScrollContainer.SCROLL_MODE_DISABLED
	caption.reparent(scroller,false)
	caption.size_flags_horizontal=Control.SIZE_EXPAND_FILL
	caption.custom_minimum_size=Vector2(175,0)
	caption.size=Vector2(197,272)
	caption.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
	caption.clip_text=false
	caption.mouse_filter=MOUSE_FILTER_IGNORE


func _locate() -> void:
	var f:Dictionary=panel.objects.fixtures().get(uid,{})
	if not f.is_empty(): panel.view_requested.emit(f.room_id)


func open(key:String) -> void:
	uid=key
	show()
	refresh()


func close() -> void:
	hide()
	textures.clear()
	view={}
	caption.text=""
	note.clear()
	hint=""


func refresh() -> void:
	if not visible: return
	view=panel.objects.exhibit(uid)
	if view.is_empty():
		panel.dismiss()
		return
	textures.clear()
	for f in view.frames:
		textures.append(ImageTexture.create_from_image(Art.picture(f.png)))
	index=0
	spot=Vector2(-1,-1)
	note.clear()
	hint=""
	_select(0)


func _select(i:int) -> void:
	index=i
	var filled:=not textures.is_empty()
	cursor=view.frames[i].notes.size()-1 if filled else -1
	note.visible=filled
	send.visible=filled
	_turn(0)


func _turn(by:int) -> void:
	caption.get_parent().scroll_vertical=0
	caption.text="暂时没有留言"
	var count:int=0 if textures.is_empty() else view.frames[index].notes.size()
	prev.visible=count>1
	next.visible=count>1
	if count>0:
		cursor=posmod(cursor+by,count)
		var mark:Dictionary=view.frames[index].notes[cursor]
		caption.text="你    %d / %d\n%s"%[cursor+1,count,mark.text]
		if mark.reply!="": caption.text+="\n\n矿泉水\n"+mark.reply
	queue_redraw()


func _rect(i:int) -> Rect2:
	var box:=Rect2(140,92,336,336) if textures.size()==1 else Rect2(43+274*i,128,252,252)
	return preload("res://scripts/voxel/canvas_surface.gd").fit(box,textures[i])


func _gui_input(event:InputEvent) -> void:
	if event is InputEventMouseButton and event.button_index==MOUSE_BUTTON_LEFT and event.pressed:
		for i in textures.size():
			var r:=_rect(i)
			if r.has_point(event.position):
				if index!=i: note.clear()
				spot=(event.position-r.position)/r.size
				hint="圈好了，可写下你喜欢的地方"
				_select(i)
				note.grab_focus()
				accept_event()
				return


func _send() -> void:
	if textures.is_empty() or spot.x<0 or note.text.strip_edges().is_empty():
		hint="请先选画上的位置，并写下留言"
	elif panel.objects.mark_art(uid,view.rev,view.frames[index].id,spot,note.text):
		var old:String=view.frames[index].id
		refresh()
		if not visible: return
		var matched:int=view.frames.find_custom(func(f):return f.id==old)
		if matched<0: return
		_select(matched)
		hint="已留在这一版画上"
	else:
		hint="未保存，展品可能已变更或留言已满"
	queue_redraw()


func _text(x:int,y:int,w:int,s:String,pt:=17,ink:=INK) -> void:
	draw_string(panel._font,Vector2(x,y),s,HORIZONTAL_ALIGNMENT_LEFT,w,pt,ink)


func _draw() -> void:
	draw_style_box(panel._style(Color("#FFF9F0"),20),Rect2(Vector2.ZERO,size))
	_text(31,45,520,"照片廊    /    她的选展",24)
	if textures.is_empty():
		draw_style_box(panel._style(LIGHT,16),Rect2(27,75,806,444))
		draw_rect(Rect2(355,166,150,140),GREEN,false,5)
		draw_circle(Vector2(461,204),15,Color("#E6AD61"))
		draw_polyline(PackedVector2Array([Vector2(371,286),Vector2(410,229),Vector2(463,286),Vector2(486,260)]),GREEN,5)
		_text(350,363,380,"这里还没有展品",22,GREEN)
		_text(275,401,480,"画框由矿泉水自己选挂，原画保留在画册里。",16)
		caption.hide()
		return
	caption.show()
	draw_style_box(panel._style(LIGHT,14),Rect2(600,74,237,452))
	_text(622,112,198,"画上留言"+("  ·  "+("左" if index==0 else "右") if textures.size()==2 else ""),20,GREEN)
	for i in textures.size():
		var r:=_rect(i)
		var f:Dictionary=view.frames[i]
		draw_rect(r.grow(10),Color(Art.RIMS[f.rim]))
		draw_rect(r.grow(5),Color("#FFFEF9"))
		draw_texture_rect(textures[i],r,false)
		var title:String=f.title.replace("\n"," ").left(14)
		_text(int(r.position.x),int(r.end.y)+34,int(r.size.x),title,17,GREEN if i==index else INK)
		if index==i:
			if cursor>=0:
				var m:Dictionary=f.notes[cursor]
				var pt:=r.position+Vector2(m.x,m.y)*r.size
				draw_arc(pt,12,0,TAU,48,Color.WHITE,5,true)
				draw_arc(pt,12,0,TAU,48,GREEN,2,true)
			if spot.x>=0:
				var pt:=r.position+spot*r.size
				draw_arc(pt,15,0,TAU,48,Color.WHITE,6,true)
				draw_arc(pt,15,0,TAU,48,Color("#EC794F"),3,true)
	if hint!="": _text(302,44,280,hint,15,GREEN)
