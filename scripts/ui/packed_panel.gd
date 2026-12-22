extends Control

const Icons := preload("bubble_icons.gd")
const TEAL := Color("#156C68")
const INK := Color("#1E424E")
const SOFT := Color("#526D74")
var panel
var rows:=[]
var index:=0
var message:=""
var withdraw:Button
var previous:Button
var following:Button
var _delay:=0.0


func _button(x:int,y:int,w:int,title:String,callback:Callable,primary:=false) -> Button:
	var b:Button=panel._button(x,y,w,title,callback,primary)
	b.reparent(self,false)
	return b


func setup(p) -> void:
	panel=p
	size=panel._card.size
	hide()
	_button(727,18,108,"关闭",panel.dismiss)
	_button(577,18,138,"回到家具图册",panel.back)
	previous=_button(44,456,98,"上一件",_turn.bind(-1))
	following=_button(303,456,98,"下一件",_turn.bind(1))
	withdraw=_button(464,387,185,"取回我放的物品",_withdraw,true)


func open() -> void:
	index=0
	message=""
	show()
	_refresh()


func close() -> void:
	hide()
	rows.clear()
	message=""


func _turn(step:int) -> void:
	index=posmod(index+step,maxi(1,rows.size()))
	message=""
	_refresh()


func _withdraw() -> void:
	if not visible or rows.is_empty() or not rows[index].has("offer"): return
	var row:Dictionary=rows[index]
	var ok:bool=panel.objects.withdraw_packed(row.uid,row.offer.id)
	message="已取回" if ok else "这件家具或物品的位置已经改变"
	_refresh()


func _process(delta:float) -> void:
	if not visible: return
	_delay-=delta
	if _delay<=0: _refresh()


func _refresh() -> void:
	_delay=1.0
	if not panel.objects.available():
		panel.dismiss()
		return
	var selected:String=rows[index].uid if not rows.is_empty() else ""
	rows=panel.objects.packed_catalog()
	index=0
	for i in rows.size():
		if rows[i].uid==selected: index=i
	withdraw.visible=not rows.is_empty() and rows[index].has("offer")
	previous.visible=rows.size()>1
	following.visible=rows.size()>1
	queue_redraw()


func _text(x:int,y:int,w:int,t:String,pt:=17,c:=INK,center:=false) -> void:
	draw_string(panel._font,Vector2(x,y),t,HORIZONTAL_ALIGNMENT_CENTER if center else HORIZONTAL_ALIGNMENT_LEFT,w,pt,c)


func _draw() -> void:
	draw_style_box(panel._style(Color("#FFFDF6"),20),Rect2(Vector2.ZERO,size))
	_text(27,48,518,"工具区   /   收起的家具",23)
	if rows.is_empty():
		Icons.draw(self,"box",Vector2(385,172),6)
		_text(65,325,730,"暂时没有收起的家具",21,TEAL,true)
		_text(65,367,730,"家具移回房间后，会从这里移出。",17,SOFT,true)
		return
	var row:Dictionary=rows[index]
	var layout:Dictionary=panel._house.neighbors.layouts[row.room]
	draw_style_box(panel._style(Color("#F3EADB"),16),Rect2(22,76,401,446))
	draw_style_box(panel._style(Color("#E4F3EB"),16),Rect2(441,76,396,446))
	_text(44,120,346,"原位置   /   "+row.location,19,TEAL)
	var size_x:=int(layout.grid_size[0])
	var size_z:=int(layout.grid_size[1])
	var unit:=minf(328.0/size_x,236.0/size_z)
	var start:=Vector2(222,267)-Vector2(size_x,size_z)*unit*.5
	for x in size_x:
		for z in size_z:
			var here:bool=row.grid==Vector2i(x,z)
			var cell:=Rect2(start+Vector2(x,z)*unit,Vector2.ONE*unit).grow(-1.5)
			draw_style_box(panel._style(Color("#E79142") if here else Color("#FFFDF5"),4),cell)
			if here: draw_circle(cell.get_center(),unit*.13,Color.WHITE)
	_text(43,421,359,"橙色标记原来的起点格   (%d, %d)" % [row.grid.x,row.grid.y],16,SOFT,true)
	_text(146,482,154,"%d  /  %d" % [index+1,rows.size()],17,TEAL,true)
	_text(465,123,349,row.kind+"   ·   "+("原有家具" if row.uid.begins_with("fixture_") else row.uid.right(7)),17,TEAL)
	_text(465,165,350,row.name,22)
	_text(465,203,350,"图纸   "+row.design if row.design!="" else "随屋添置",16,SOFT)
	draw_line(Vector2(465,238),Vector2(812,238),Color("#B8D9CC"),2)
	if row.has("offer"):
		_text(465,281,349,"你留在共享格里的物品",19,TEAL)
		_text(465,324,348,row.offer.kind+"   ·   "+row.offer.name,18)
		_text(465,359,348,"她还没取走，你可以收回。",16,SOFT)
	else:
		_text(465,290,349,"家具和里面的东西一起收好。",19,TEAL)
		_text(465,334,349,"这里只显示你尚可取回的物品。",16,SOFT)
	_text(465,484,349,message,16,TEAL)
