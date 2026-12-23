extends Control

# Only render the selected prop. Never display the room or the resident.
const Pieces:=preload("res://scripts/integrations/home_pieces.gd")
const INK:=Color("#193e4b")
const TEAL:=Color("#156b68")
var host
var panel
var uid:=""
var rev:=-1
var title:=""
var hint:=""
var detail:=""
var receipt:=""
var actions:=[]
var slot:=1
var preview:SubViewportContainer


func setup(parent) -> void:
	host=parent
	panel=host.panel
	size=host.size
	hide()


func _clear() -> void:
	for child in get_children():
		child.hide()
		remove_child(child)
		child.queue_free()
	actions.clear()


func close(refresh:=true) -> void:
	hide()
	_clear()
	uid=""
	rev=-1
	if refresh and host.visible and panel.visible: host._refresh()


func open() -> void:
	if not panel.objects.available(): return
	show()
	_select("")


func _select(key:String) -> void:
	uid=key
	slot=1
	receipt=""
	_refresh()


func _button(x:int,y:int,w:int,label:String,callback:Callable,primary:=false) -> Button:
	var button:Button=panel._button(x,y,w,label,callback,primary)
	button.reparent(self,false)
	return button


func _apply(choice:Dictionary,expected:String,revision:int) -> void:
	if not is_visible_in_tree() or uid!=expected or rev!=revision: return
	var ok:bool=panel.objects.guest_piece(uid,rev,choice)
	receipt="已保存  ·  "+Pieces.LABELS[choice.op] if ok else "状态变化或正在使用，未改动"
	_refresh()


func _refresh() -> void:
	_clear()
	var objects=panel.objects
	if not objects.available():
		panel.dismiss()
		return
	var fixtures:Dictionary=objects.fixtures()
	var items:=Pieces.view(objects._state.get("pieces",{}),fixtures)
	if items.is_empty():
		close()
		return
	if not items.has(uid): uid=items.keys()[0]
	rev=int(objects._state.rev)
	var i:=0
	for key in items:
		_button(31+i*203,21,189,items[key].name,_select.bind(key),key==uid).name=fixtures[key].extra
		i+=1
	_button(687,21,140,"返回起居",close)
	var kind:String=fixtures[uid].extra
	var s:Dictionary=items[uid].state
	title=items[uid].name+"  ·  "+fixtures[uid].location
	var y:=192
	match kind:
		"pendant":
			hint="灯已亮" if s.lit else "灯已关"
			detail="选灯片换色，另外两片固定为奶白。"
			for j in 4:
				_button(407+j*104,178,99,str(j+1)+" · "+s.panels[j],_slot.bind(j+1),j+1==slot)
			y=236
		"bath":
			hint=("已备水" if s.water else "空盆") if s.insert else "内胆已取下"
			detail="可以帮她备水，由她自己决定是否泡脚。"
		"rack":
			hint="已折叠" if s.folded else "已展开  ·  装了 %d 根杆"%s.bars.count(true)
			detail="收好两块布，取下三根活动杆，就能折叠。"
	for choice in items[uid].actions:
		if choice.op=="bath_soak" or (choice.op=="pendant_panel" and choice.slot!=slot): continue
		var label:String=Pieces.LABELS[choice.op]
		match choice.op:
			"pendant_panel": label="换成"+choice.color
			"rack_take": label="收起"+choice.kind
			"rack_hang": label="%d 杆 · 挂%s"%[choice.slot,choice.kind]
			"rack_fit","rack_store": label="%s %d 号杆"%["装上" if choice.op=="rack_fit" else "取下",choice.slot]
		var idx:=actions.size()
		var btn:=_button(407+idx%2*210,y+floori(idx/2.0)*48,200,label,_apply.bind(choice,uid,rev),idx==0)
		btn.set_meta("choice",choice)
		actions.append(btn)
	_render(kind,s)
	queue_redraw()


func _slot(index:int) -> void:
	slot=index
	receipt=""
	_refresh()


func _render(kind:String,s:Dictionary) -> void:
	preview=SubViewportContainer.new()
	preview.position=Vector2(33,105)
	preview.size=Vector2(340,366)
	preview.mouse_filter=Control.MOUSE_FILTER_IGNORE
	add_child(preview)
	var viewport:=SubViewport.new()
	viewport.size=Vector2i(340,366)
	viewport.transparent_bg=true
	viewport.own_world_3d=true
	viewport.render_target_update_mode=SubViewport.UPDATE_ONCE
	viewport.msaa_3d=Viewport.MSAA_4X
	preview.add_child(viewport)
	var scene:=Node3D.new()
	viewport.add_child(scene)
	var prop:=Pieces.build(scene,kind,s)
	prop.rotation.y=-.37
	var center:=Vector3(.50,.568,.61)
	if kind=="bath": center.y=.158
	if kind=="pendant":
		center=Vector3(.54,2.19,.45)
		prop.rotation.y=.32-(slot-1)*PI/3
		prop.get_node("Grip").hide()
		prop.get_node("Cord").hide()
	prop.position=-(prop.basis*center)
	var sun:=DirectionalLight3D.new()
	scene.add_child(sun)
	sun.rotation_degrees=Vector3(-42,-30,0)
	var cam:=Camera3D.new()
	scene.add_child(cam)
	cam.projection=Camera3D.PROJECTION_ORTHOGONAL
	cam.size={"bath":1.36,"rack":1.76,"pendant":1.03}[kind]
	cam.position=Vector3(0,3.4 if kind=="bath" else 1.62,5)
	cam.look_at(Vector3.ZERO)


func _draw() -> void:
	draw_style_box(panel._style(Color("#fffdf6"),20),Rect2(Vector2.ZERO,size))
	draw_style_box(panel._style(Color("#fff0db"),18),Rect2(23,81,360,438))
	draw_string(panel._font,Vector2(407,118),title,HORIZONTAL_ALIGNMENT_LEFT,423,21,INK)
	draw_string(panel._font,Vector2(407,152),hint,HORIZONTAL_ALIGNMENT_LEFT,410,18,TEAL)
	draw_string(panel._font,Vector2(407,456),detail,HORIZONTAL_ALIGNMENT_LEFT,415,16,INK)
	draw_string(panel._font,Vector2(407,495),receipt,HORIZONTAL_ALIGNMENT_LEFT,417,17,TEAL)
	draw_string(panel._font,Vector2(32,490),"家具预览",HORIZONTAL_ALIGNMENT_CENTER,340,16,TEAL)
