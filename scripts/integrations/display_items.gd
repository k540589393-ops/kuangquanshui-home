extends RefCounted

# Only the four material categories are rendered. No user text or private slots.
const INK:=Color("#3B485F")
const OAK:=Color("#B66E42")
const WOOD:=Color("#EDB668")
const PAPER:=Color("#FFF2CA")
const JADE:=Color("#1C968F")
const SEA:=Color("#68D2CB")
const CORAL:=Color("#EF7165")
const SUN:=Color("#FFC348")


static func _mini(v:VoxelMeshBuilder,kind:String,x:int,y:int,z:int) -> void:
	v.fill_box(x-5,y,z-3,x+5,y,z+3,INK)
	v.fill_box(x-5,y+1,z-3,x+5,y+1,z+3,WOOD)
	v.fill_box(x-2,y+1,z+3,x+2,y+1,z+3,PAPER)
	match kind:
		"色卡":
			v.fill_box(x-4,y+2,z,x+4,y+11,z+1,PAPER)
			for j in 4:
				v.fill_box(x-3,y+3+j*2,z+2,x+3,y+4+j*2,z+2,[JADE,SEA,SUN,CORAL][j])
		"书签":
			v.fill_box(x-2,y+2,z,x+2,y+13,z+1,JADE)
			v.fill_box(x-1,y+3,z+2,x+1,y+12,z+2,SEA)
			v.fill_box(x,y+7,z+3,x,y+11,z+3,PAPER)
			v.fill_box(x-1,y+8,z+3,x+1,y+10,z+3,PAPER)
			v.fill_box(x,y+14,z,x+3,y+14,z+1,SUN)
			v.fill_box(x+3,y+11,z,x+3,y+13,z+1,SUN)
			v.fill_box(x+2,y+8,z,x+4,y+10,z+1,CORAL)
		"木料":
			for j in 3:
				var h:=y+2+j*3
				v.fill_box(x-4+j,h,z-2,x+4-j,h+2,z+2,OAK)
				v.fill_box(x-3+j,h+1,z+3,x+3-j,h+2,z+3,WOOD)
			v.fill_box(x-1,y+2,z+4,x,y+11,z+4,JADE)
			v.fill_box(x-1,y+11,z-2,x,y+11,z+3,JADE)
		"便签":
			v.fill_box(x-4,y+2,z,x+4,y+10,z+1,SUN)
			v.fill_box(x-4,y+3,z+2,x+3,y+10,z+2,PAPER)
			v.fill_box(x-1,y+9,z+3,x+1,y+11,z+3,CORAL)
			v.fill_box(x-3,y+7,z+3,x+2,y+7,z+3,JADE)
			v.fill_box(x-3,y+5,z+3,x,y+5,z+3,JADE)


static func mount(wrapper:Node3D,slots:Array) -> void:
	var pivot:=wrapper.get_node_or_null("MeshPivot")
	var root:Node=wrapper if pivot==null else pivot
	if root.get_child_count()==0: return
	var base:Node3D=root.get_child(0)
	var old:=base.get_node_or_null("Exhibits")
	var statue:=base.get_node_or_null("WhaleStatue")
	if statue!=null: statue.visible=slots.is_empty()
	if old!=null:
		if old.get_meta("slots")==slots: return
		base.remove_child(old)
		old.queue_free()
	if slots.is_empty(): return
	var bounds:=AABB()
	for part in base.get_children():
		if part is MeshInstance3D and part.name in ["MatteMesh","EmissiveMesh"]:
			var box:AABB=part.get_aabb()
			bounds=box if not bounds.has_volume() else bounds.merge(box)
	if not bounds.has_volume(): return
	var columns:=mini(slots.size(),4)
	var unit:=minf(.045,minf(bounds.size.x/(columns*13.0),bounds.size.z/20.0))
	var v:=VoxelMeshBuilder.new(unit)
	for i in slots.size():
		if slots[i]=="": continue
		var back:=i>=4
		var x:=int(round((float(i%4)-(columns-1)*.5)*13))
		var z:=-5 if back else (5 if slots.size()>4 else 0)
		if back: v.fill_box(x-5,0,z-3,x+5,8,z+3,JADE)
		_mini(v,slots[i],x,9 if back else 0,z)
	var rack:=v.build_mesh_node("Exhibits")
	rack.position=Vector3(bounds.get_center().x-unit*.5,bounds.end.y,bounds.get_center().z-unit*.5)
	rack.set_meta("slots",slots)
	base.add_child(rack)


static func sync(home,objects:Dictionary,places:Dictionary) -> void:
	var room=home.room_builder
	for f in places.values():
		if f.role!="display": continue
		var kinds:=[]
		for p in objects.values():
			if p.at!=f.uid or p.slot<1 or p.slot>f.slots: continue
			if kinds.is_empty():
				kinds.resize(f.slots)
				kinds.fill("")
			kinds[int(p.slot)-1]=p.kind
		if f.room_id==room.active_room_id and room._item_nodes.has(f.item_id):
			mount(room._item_nodes[f.item_id],kinds)
		var view:Node3D=home._house.neighbors._views.get(f.room_id)
		if view!=null:
			var node:=view.get_node_or_null("Item_"+f.item_id.validate_node_name())
			if node: mount(node,kinds)
