extends RefCounted

const Mount := preload("exhibit_room.gd")
const LABELS := {"flip_cushion":"翻转鲸纹抱枕","lift_throw":"取回薄毯","lay_throw":"铺好薄毯","cover_throw":"披上薄毯","take_apron":"取下备用围裙","hang_apron":"挂起围裙","wear_apron":"系上备用围裙","remove_apron":"解下围裙","browse_mail":"在玄关整理信件","take_letter":"在玄关整理信件","read_tray":"在玄关整理信件"}
const MAIL := ["browse_mail","take_letter","read_tray"]


static func initial() -> Dictionary:
	return {"pillow":{"id":"sea_pillow","face":"蓝鲸"},"blanket":{"id":"sea_throw","at":"右"},
		"apron":{"id":"mint_apron","at":"柜内"}}


static func _nodes(home,f:Dictionary) -> Array:
	var room=home.room_builder
	var nodes:=[]
	if f.room_id==room.active_room_id and room._item_nodes.has(f.item_id):
		nodes.append(Mount._base(room._item_nodes[f.item_id]))
	var room_view:Node3D=home._house.neighbors._views.get(f.room_id)
	if room_view:
		var base:=Mount._base(room_view.get_node_or_null("Item_"+f.item_id.validate_node_name()))
		if base: nodes.append(base)
	return nodes


static func _occupied(home,f:Dictionary,side:String) -> bool:
	var nodes:=_nodes(home,f)
	if nodes.is_empty(): return true
	if side=="右" and home.lounge.ledger.snapshot().get("guest_seated",false): return true
	var cat=home.lounge.cat.anchor()
	if not cat: return false
	var x:float={"左":.67,"右":2.24,"中":1.50}[side]
	for base in nodes:
		var local:Vector3=base.to_local(cat.global_position)
		if absf(local.x-x)<.62 and absf(local.z-.58)<.65 and local.y<1.6: return true
	return false


static func context(home,state:Dictionary,places:Dictionary) -> Dictionary:
	var data:Dictionary=state.get("textiles",initial()).duplicate(true)
	for f in places.values():
		if not f.get("sofa",false): continue
		data.occupied={}
		for side in ["左","中","右"]:
			data.occupied[side]=_occupied(home,f,side)
	return data


static func change(home,next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var data:Dictionary=next.get("textiles",initial())
	next.textiles=data
	if o.op.ends_with("apron"):
		if f.role!="closet": return false
		var at:String=data.apron.at
		match o.op:
			"take_apron":
				if at not in ["柜内","挂钩"]: return false
				data.apron.at="手里"
			"wear_apron":
				if at!="手里" or data.blanket.at=="身上": return false
				data.apron.at="身上"
			"remove_apron":
				if at!="身上": return false
				data.apron.at="手里"
			"hang_apron":
				if at!="手里": return false
				data.apron.at="挂钩"
			_: return false
		return true
	if not f.get("sofa",false): return false
	var at:String=data.blanket.at
	match o.op:
		"flip_cushion":
			if o.get("face") not in ["蓝鲸","素蓝"] or o.face==data.pillow.face or _occupied(home,f,"中"): return false
			data.pillow.face=o.face
		"lift_throw":
			if at=="手里" or (at!="身上" and _occupied(home,f,at)): return false
			data.blanket.at="手里"
		"lay_throw":
			if at!="手里" or o.get("side") not in ["左","右"] or _occupied(home,f,o.side): return false
			data.blanket.at=o.side
		"cover_throw":
			if at!="手里" or data.apron.at=="身上": return false
			data.blanket.at="身上"
		_: return false
	return true


static func _apron() -> Node3D:
	var v:=VoxelMeshBuilder.new(.016)
	var jade:=Color("#279D9A")
	var trim:=Color("#FFF2CA")
	for i in range(0,24):
		var w:=8 if i>13 else 13-i/3
		var z:=-i/3
		v.fill_box(-w,i,z,w-1,i,z,trim if i in [0,2,22] else jade)
		if i>=5 and i<=10: v.fill_box(-5,i,z+1,4,i,z+1,trim if i==10 else Color("#F6B466"))
	for x in [-7,6]: v.fill_box(x,23,-7,x+1,28,-7,jade)
	v.fill_box(-7,28,-7,7,29,-7,jade)
	return v.build_mesh_node("SpareApron")


static func _worn(body:Node3D,apron:bool,active:bool) -> void:
	var name:="SpareApron" if apron else "DrapedThrow"
	var node:=body.get_node_or_null(name)
	if not active:
		if node:
			body.remove_child(node)
			node.queue_free()
		return
	if node: return
	if apron:
		node=_apron()
		node.position=Vector3(0,.18,.27)
	else:
		var v:=VoxelMeshBuilder.new(.024)
		for i in 19:
			var z:=10-i/4
			var c:=Color("#94D4ED" if i in [1,2,5,6,16] else "#FFF1C6")
			v.fill_box(-13,i,z,12,i,z,c)
			for side in [-13,12]: v.fill_box(side,i,-5,side,i,z,c)
			if i==0:
				for j in range(-12,13,2): v.set_voxel(j,-1,z,Color("#5485B7"))
		node=v.build_mesh_node(name)
		node.position=Vector3(0,.24,.02)
	body.add_child(node)


static func sync(home,data:Dictionary,places:Dictionary) -> void:
	for f in places.values():
		if not f.get("sofa",false) and f.role!="closet": continue
		for base in _nodes(home,f):
			if f.role=="closet":
				var garment=base.get_node_or_null("SpareApron")
				if data.apron.at=="挂钩" and not garment:
					garment=_apron()
					garment.position=Vector3(1.46,.86,1.15)
					garment.scale=Vector3.ONE*1.55
					var hook:=VoxelMeshBuilder.new(.016)
					hook.fill_box(-1,26,-11,1,27,-5,Color("#995531"))
					hook.fill_box(-1,27,-6,1,29,-5,Color("#FFCD65"))
					garment.add_child(hook.build_mesh_node("Hook"))
					base.add_child(garment)
				elif data.apron.at!="挂钩" and garment:
					base.remove_child(garment)
					garment.queue_free()
				continue
			var pillow:Node3D=base.get_node_or_null("WhaleCushion")
			var whale:bool=data.pillow.face=="蓝鲸"
			if pillow and pillow.get_meta("whale")!=whale:
				pillow.set_meta("whale",whale)
				var dest:=0.0 if whale else PI
				if pillow.has_meta("initialized"):
					var turn:=pillow.create_tween()
					turn.tween_property(pillow,"position:z",.80,.12)
					turn.tween_property(pillow,"rotation:x",dest,.42)
					turn.tween_property(pillow,"position:z",.56,.16)
				else:
					pillow.rotation.x=dest
			if pillow: pillow.set_meta("initialized",true)
			var cloth:Node3D=base.get_node_or_null("SeaThrow")
			if cloth:
				cloth.visible=data.blanket.at in ["左","右"]
				cloth.position.x=-1.43 if data.blanket.at=="左" else 0.
	var body:Node3D=home.character._body_root
	if body:
		_worn(body,true,data.apron.at=="身上")
		_worn(body,false,data.blanket.at=="身上")
