extends RefCounted

## Pocket items belong to one person. Locations are furniture identities, never room coordinates.
const Mount:=preload("soft_goods.gd")
const LABELS:={"place_keepsake":"放下随身小物","pack_keepsake":"收回随身小物","use_keepsake":"用一用小物","tidy_keepsake":"整理桌面"}
const NAMES:={"cup":"蓝边水杯","book":"口袋图册","tin":"曲奇罐","tool":"描线笔"}
const ICONS:={"cup":"plate","book":"book","tin":"plate","tool":"paint"}
const USE:={"cup":["喝一口水","把水添满"],"book":["翻一页图册"],"tin":["拿一块曲奇","盖好空罐"],"tool":["拔开笔帽","盖上笔帽"]}
const LIMIT:={"cup":3,"book":8,"tin":4,"tool":1}
const TYPES:=["computer","paint_bench","tool_wall","dining_table","storage_box"]
const PLAYER:="guest_"


static func start(id:String)->Dictionary:
	return {"at":"","slot":0,"level":{"cup":3,"book":1,"tin":4,"tool":0}[id],"uses":0}


static func valid(data)->bool:
	if not data is Dictionary:return false
	var occupied:={}
	for key in data:
		if not key is String:return false
		var id:String=key.trim_prefix(PLAYER)
		var row=data[key]
		if not NAMES.has(id) or not row is Dictionary or not row.get("at") is String:return false
		for k in ["slot","level","uses"]:
			if typeof(row.get(k)) not in [TYPE_INT,TYPE_FLOAT] or row[k]!=int(row[k]) or row[k]<0:return false
		if row.slot>2 or row.level>LIMIT[id] or (row.at=="")!=(row.slot==0):return false
		if row.at!="":
			var spot:String=row.at+":"+str(int(row.slot))
			if occupied.has(spot):return false
			occupied[spot]=true
	return true


static func describe(f:Dictionary,cfg:Dictionary)->void:
	if cfg.type in TYPES or (cfg.type=="custom" and f.role in ["cabinet","table"]):
		f.surface=cfg.type


static func label(id:String,level:int)->String:
	match id:
		"cup":return "剩 %d 口"%level if level else "空杯"
		"book":return "第 %d 页"%level
		"tin":return "剩 %d 块"%level if level else "空罐"
	return "开盖" if level else "合盖"


static func action(id:String,level:int)->String:
	return USE[id][1 if ((id in ["cup","tin"] and level==0) or (id=="tool" and level>0)) else 0]


static func view(state:Dictionary,places:Dictionary)->Dictionary:
	var data=state.get("keepsakes",{})
	if not valid(data):return {}
	var surfaces:={}
	for f in places.values():
		if f.has("surface"):surfaces[f.uid]=[1,2]
	var items:={}
	for key in data:
		var pos:Dictionary=data[key]
		if surfaces.has(pos.at):
			surfaces[pos.at].erase(int(pos.slot))
	for id in NAMES:
		var row:Dictionary=data.get(id,start(id))
		items[id]={"name":NAMES[id],"state":label(id,int(row.level)),"at":row.at,"slot":row.slot,
			"use":action(id,int(row.level)),"uses":row.uses,"unmounted":row.at!="" and not surfaces.has(row.at)}
	return {"items":items,"free":surfaces}


static func change(state:Dictionary,places:Dictionary,f:Dictionary,o:Dictionary,guest:=false)->bool:
	var data=state.get("keepsakes",{})
	if not valid(data) or not f.has("surface"):return false
	var id=o.get("object_id")
	if not id is String or not NAMES.has(id):return false
	var key:String=(PLAYER if guest else "")+id
	var row:Dictionary=data.get(key,start(id))
	var orphan:bool=row.at!="" and not places.get(row.at,{}).has("surface")
	match o.op:
		"place_keepsake":
			if row.at!="" or typeof(o.get("slot")) not in [TYPE_INT,TYPE_FLOAT] or (o.slot!=1 and o.slot!=2):return false
			for p in data.values():
				if p.at==f.uid and p.slot==o.slot:return false
			row.at=f.uid
			row.slot=int(o.slot)
		"pack_keepsake":
			if row.at!=f.uid and not orphan:return false
			row.at=""
			row.slot=0
		"tidy_keepsake":
			if row.at!=f.uid:return false
			for k in data:
				if k.begins_with(PLAYER)==guest and data[k].at==f.uid:
					data[k].at=""
					data[k].slot=0
		"use_keepsake":
			if row.at!=f.uid:return false
			match id:
				"cup":row.level=3 if row.level==0 else int(row.level)-1
				"book":row.level=int(row.level)%8+1
				"tin":
					if row.level==0:return false
					row.level=int(row.level)-1
				"tool":row.level=1-int(row.level)
			row.uses+=1
		_:return false
	data[key]=row
	state.keepsakes=data
	return true


static func model(id:String,n:int,guest:bool)->Node3D:
	var v:=VoxelMeshBuilder.new(.019)
	var rim:=Color("#ff8467") if guest else Color("#339ace")
	var ink:=Color("#30516e")
	var milk:=Color("#fff3d9")
	var gold:=Color("#ffbd57")
	var green:=Color("#41beab")
	match id:
		"cup":
			v.fill_box(-3,0,-3,3,7,3,milk)
			v.fill_box(-3,6,-3,3,7,3,rim)
			v.clear_box(-2,2,-2,2,7,2)
			if n:v.fill_box(-2,1,-2,2,n*2,2,Color("#70d8ee"))
			v.fill_box(4,1,-1,6,6,0,rim)
			v.clear_box(4,2,-1,5,5,0)
			v.fill_box(-1,3,4,1,4,4,gold)
		"book":
			v.fill_box(-7,0,-4,7,0,4,rim)
			v.fill_box(-6,1,-4,6,2,3,milk)
			v.fill_box(0,2,-4,0,2,3,ink)
			for z in [-2,0,2]:v.fill_box(-5,3,z,-2,3,z,ink)
			v.fill_box(2,3,-2,5,3,1,[green,gold,rim,ink][n%4])
			v.fill_box(2+n%4,3,2,2+n%4,3,5,Color("#ef6557"))
		"tin":
			v.fill_box(-5,0,-4,5,3,4,rim)
			v.fill_box(-5,2,-4,5,2,4,milk)
			v.clear_box(-4,1,-3,4,3,3)
			for i in n:
				var x: int=-3+(i%2)*5
				var z: int=-3+(i/2)*4
				v.fill_box(x,2,z,x+2,4,z+2,gold)
				v.set_voxel(x+1,4,z+1,Color("#8c563a"))
		"tool":
			v.fill_box(-6,0,-1,4,1,1,gold)
			v.fill_box(-6,0,-1,-4,1,1,ink)
			v.fill_box(5,0,0,6,1,0,ink)
			v.fill_box(3 if not n else -2,0,3 if n else -1,7 if not n else 2,2,5 if n else 1,rim)
	return v.build_mesh_node("LittleItem")


static func point(base:Node3D,kind:String,slot:int)->Vector3:
	var left:=slot==1
	match kind:
		"computer":return Vector3(.24 if left else 1.76,.80,.64 if left else .28)
		"paint_bench","tool_wall":return Vector3(.23 if left else 1.77,.8125,.81)
		"dining_table":return Vector3(.19 if left else 1.81,.85,.64)
	var bounds:=AABB()
	for part in base.get_children():
		if part is MeshInstance3D and part.name in ["MatteMesh","EmissiveMesh"]:
			var box:AABB=part.get_aabb()
			bounds=box if not bounds.has_volume() else bounds.merge(box)
	return bounds.get_center()+Vector3(bounds.size.x*(-.23 if left else .23),bounds.size.y*.5,0)


static func sync(home,state:Dictionary,places:Dictionary)->void:
	if not state.has("keepsakes") or not valid(state.keepsakes):return
	var grouped:={}
	for key in state.keepsakes:
		var row:Dictionary=state.keepsakes[key]
		if row.at=="":continue
		if not grouped.has(row.at):grouped[row.at]={}
		grouped[row.at][key]=[int(row.slot),int(row.level)]
	for f in places.values():
		if not f.has("surface"):continue
		var slots:Dictionary=grouped.get(f.uid,{})
		for base in Mount._nodes(home,f):
			if not is_instance_valid(base):continue
			var old=base.get_node_or_null("PersonalItems")
			if old!=null:
				if old.get_meta("drawn")==slots:continue
				base.remove_child(old)
				old.queue_free()
			if slots.is_empty():continue
			var group:=Node3D.new()
			group.name="PersonalItems"
			group.set_meta("drawn",slots)
			base.add_child(group)
			for key in slots:
				var node:=model(key.trim_prefix(PLAYER),slots[key][1],key.begins_with(PLAYER))
				node.name=key
				node.position=point(base,f.surface,slots[key][0])
				group.add_child(node)


static func animate(a,t:float,delta:float)->void:
	var op:String=a.facility_op
	var id:String=a.piece_order.get("object_id","")
	var reach:=smoothstep(.16,1.55,t)*(1.-smoothstep(3.5,4.92,t))
	var lift:=smoothstep(1.4,2.25,t)*(1.-smoothstep(2.85,3.62,t))
	var side:float=-1. if a.piece_order.get("slot")==1 else 1.
	var center:Vector3=a._interact_room.get_item_world_center(a._interact_item_id)
	var near:Vector3=a.global_position.direction_to(Vector3(center.x,a.global_position.y,center.z))
	var place:Vector3=a.global_position+near*.64+Vector3.UP*.81+near.cross(Vector3.UP)*side*.12
	var hand:Vector3=a.global_position+near*.31+Vector3.UP*.85
	var amount:float=smoothstep(.5,2.65,t) if op=="place_keepsake" else 1.-smoothstep(1.25,3.3,t)
	if op=="use_keepsake":
		amount=1.-lift
		if id=="cup":hand.y+=.29*lift
		elif id=="book":hand.y+=.12*lift
		elif id=="tool":hand+=near.cross(Vector3.UP)*.09*sin(10.*t)*lift
	elif op=="tidy_keepsake":
		place+=near.cross(Vector3.UP)*.18*sin(4.*t)
	a._step_body_for_contact(place,.44,-.06*reach,delta)
	a._head_pivot.rotation.x=.34*reach-.18*lift
	a._head_pivot.rotation.y=.09*side*reach
	a._left_arm.rotation=Vector3(-.86-.29*lift,.08,.26)*reach
	a._aim_arm_at_world(a._right_arm,hand.lerp(place,amount)+Vector3.UP*.05*sin(PI*amount))
	a._right_arm.rotation*=reach
	if NAMES.has(id):
		var scene=a.get_tree().current_scene
		if scene and scene.get("objects")!=null:
			if not is_instance_valid(a.pocket_item):
				var row:Dictionary=scene.objects._state.get("keepsakes",{}).get(id,start(id))
				a.pocket_item=model(id,int(row.level),false)
				a.add_child(a.pocket_item)
				if op=="use_keepsake":a.pocket_label=action(id,int(row.level))
				var wrapper=a._interact_room._item_nodes.get(a._interact_item_id)
				var base=Mount.Mount._base(wrapper)
				if base:a.pocket_original=base.get_node_or_null("PersonalItems/"+id)
			var item:Node3D=a.pocket_item
			var dest:Vector3=place
			if is_instance_valid(a.pocket_original):
				a.pocket_original.hide()
				dest=a.pocket_original.global_position
			item.visible=t>.25 and (t<4.35 or op in ["place_keepsake","use_keepsake"])
			item.global_transform=Transform3D(Basis(Vector3.RIGHT,-.64*lift if id=="cup" else -.16*lift),hand.lerp(dest,amount))
			if op=="place_keepsake":
				var base=Mount.Mount._base(a._interact_room._item_nodes.get(a._interact_item_id))
				if base:
					var kind:String=a._interact_room.get_item_config(a._interact_item_id).type
					item.global_position=hand.lerp(base.to_global(point(base,kind,int(a.piece_order.slot))),amount)
	if t>2.75 and reach>.8:a.facility_contact=true
