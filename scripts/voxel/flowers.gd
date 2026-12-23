extends RefCounted

# The camera card is a projection of this plant alone, never a screen capture.
const PETALS := {"金盏菊":"#F9A32B","波斯菊":"#F982A5","矢车菊":"#6487E9"}
const LEAF := Color("#34866B")
const MINT := Color("#86C867")
const CREAM := Color("#FFF1D0")
const GLAZE := Color("#43AAA6")


static func colors(seed:String,stage:String) -> Array:
	var row:=["#43AAA6","#FFF1D0","#88563F"]
	if stage!="播种": row.append_array(["#34866B","#86C867"])
	if stage in ["花苞","开花"]: row.append(PETALS[seed])
	if stage=="开花": row.append("#FACC53")
	return row


static func _flower(v:VoxelMeshBuilder,x:int,y:int,z:int,color:Color,open:bool) -> void:
	if not open:
		v.fill_box(x-1,y,z-1,x+1,y+1,z+1,LEAF)
		v.fill_box(x-1,y+2,z,x+1,y+3,z+1,color)
		v.set_voxel(x,y+4,z,color.lightened(.3))
		return
	for a in range(-4,5):
		for b in range(-4,5):
			var r:=a*a+b*b
			if r>17 or (r>10 and (abs(a)==2 or abs(b)==2)): continue
			var depth:=z+int(b/2.0)
			v.fill_box(x+a,y+b,depth-1,x+a,y+b,depth,color.lightened(.27) if r>9 else color)
			if r<4: v.set_voxel(x+a,y+b,depth+1,Color("#FACC53") if r>0 else Color("#A55531"))


static func model(p:Dictionary) -> VoxelMeshBuilder:
	var v:=VoxelMeshBuilder.new(1.0/24.0)
	var phase:=["播种","发芽","长叶","花苞","开花"].find(p.stage)
	var flower:=Color(PETALS[p.seed])
	for x in range(-8,9):
		for z in range(-8,9):
			var r:=x*x+z*z
			if r>68: continue
			v.fill_box(x,0,z,x,1,z,Color("#AF7852"))
			if r<37: v.fill_box(x,2,z,x,6,z,GLAZE.darkened(.12))
			if r<=50:
				v.fill_box(x,5,z,x,9,z,GLAZE)
				v.set_voxel(x,7,z,CREAM if (x+z)%3==0 else GLAZE.lightened(.25))
			if r<63:
				v.fill_box(x,10,z,x,11,z,CREAM)
				if r<42: v.set_voxel(x,11,z,Color("#BE8A5F") if p.dry else Color("#714834"))
	v.fill_box(-5,12,-2,-5,16,-2,Color("#DBA66A"))
	v.fill_box(-7,16,-2,-3,18,-2,CREAM)
	v.fill_box(-6,17,-1,-4,17,-1,flower)
	if phase==0:
		v.fill_box(-1,12,0,1,12,1,Color("#8A5A3C"))
		return v
	var h:int=[0,16,22,30,30][phase]
	v.fill_box(0,12,0,0,h,0,LEAF)
	for i in range(int([2,2,5,7,7][phase])):
		var sign_x:=1 if i%2==0 else -1
		var z:=i%3-1
		var y:=13+i*(1 if phase==1 else 2)
		var span:=4 if phase==1 else (7 if i<4 else 5)
		for j in range(1,span+1):
			var thick:=1 if j>1 and j<span else 0
			var dy:=floori(j*.56)-int(p.dry and j>=span-1)
			v.fill_box(sign_x*j,y+dy,z-thick,sign_x*j,y+dy+thick,z+thick,MINT if i%3!=1 else LEAF)
			if thick: v.set_voxel(sign_x*j,y+dy,z+1,LEAF)
	if phase>=3:
		v.fill_box(0,20,0,6,20,0,LEAF)
		v.fill_box(6,20,0,6,24,0,LEAF)
		v.fill_box(-6,18,1,0,18,1,LEAF)
		v.fill_box(-6,18,1,-6,23,1,LEAF)
		_flower(v,0,30,0,flower,phase==4)
		_flower(v,-6,23,1,flower.lightened(.12),phase==4)
		_flower(v,6,24,0,flower.darkened(.06),phase==4)
	# The bent brass pipe ends over the soil. One blue band per eight hours.
	# A plant-only photo does not include this removable fixture.
	if p.has("drip"):
		var brass := Color("#D39955")
		v.fill_box(-8,1,4,-8,14,4,brass)
		v.fill_box(-8,14,4,-4,14,4,brass)
		v.fill_box(-4,12,4,-4,14,4,brass)
		v.fill_box(-10,15,2,-6,21,6,Color("#CCE9ED"))
		if p.level>0: v.fill_box(-9,15,3,-7,14+p.level,6,Color("#51ACD5"))
		v.fill_box(-9,22,3,-7,22,5,CREAM)
		v.fill_box(-9,10,4,-7,11,6,{"fault":Color("#EF774D"),"installed":CREAM,"enabled":MINT}[p.drip])
	return v


static func photo(p:Dictionary) -> String:
	var im:=Image.create(176,192,false,Image.FORMAT_RGBA8)
	im.fill(Color("#DDEEE8"))
	im.fill_rect(Rect2i(0,133,176,59),Color("#F6DFC1"))
	for x in [12,130]:
		im.fill_rect(Rect2i(x,0,6,133),Color("#FFFBEB"))
	im.fill_rect(Rect2i(0,112,176,6),Color("#FFFBEB"))
	var voxels:=model(p)._voxels
	var points:=voxels.keys()
	points.sort_custom(func(a,b):return a.x+a.z+a.y < b.x+b.z+b.y)
	for pos in points:
		var color:Color=voxels[pos].color
		var x:int=88+4*pos.x-4*pos.z
		var y:int=164-4*pos.y+2*pos.x+2*pos.z
		# Two vertical faces and the diamond top share exact projected edges.
		for i in range(-4,4):
			var slope:=floori(absf(i+.5)*.5)
			im.fill_rect(Rect2i(x+i,y-4+slope,1,4-2*slope),color.lightened(.18))
			im.fill_rect(Rect2i(x+i,y-slope,1,4),color.darkened(.18) if i>=0 else color)
	return Marshalls.raw_to_base64(im.save_png_to_buffer())


static func sketch_map(photo_row:Dictionary) -> Dictionary:
	var im:=Image.new()
	if im.load_png_from_buffer(Marshalls.base64_to_raw(photo_row.png))!=OK: return {}
	im.resize(22,24,Image.INTERPOLATE_NEAREST)
	var rows:=[]
	for y in im.get_height():
		var line:=""
		for x in im.get_width():
			var c:=im.get_pixel(x,y)
			var mark:="."
			if c.s>.29:
				mark="叶" if c.g>c.r and c.g>c.b else ("盆" if c.b>c.r and y>=15 else ("土" if y>=15 else "花"))
			line+=mark
		rows.append(line)
	return {"width":22,"height":24,"rows":rows}


static func sync(home,pots:Dictionary,fixtures:Dictionary,moved:Dictionary={}) -> void:
	for uid in pots:
		var f:Dictionary=fixtures.get(uid,{})
		if f.get("role")!="planter": continue
		var wrapper:Node3D
		var active:bool=f.room_id==home.room_builder.active_room_id
		if active: wrapper=home.room_builder._item_nodes.get(f.item_id)
		else:
			wrapper=home._house.neighbors.get_node_or_null("View_"+f.room_id+"/Item_"+str(f.item_id).validate_node_name())
		if wrapper==null: continue
		var base:Node3D=wrapper.get_node("MeshPivot").get_child(0) if active else wrapper.get_child(0)
		var p:Dictionary=pots[uid]
		var stamp:String=p.id+p.stage+str(p.dry)+p.get("drip","")+str(p.get("level",0))
		var prior:=wrapper.get_node_or_null("SeedPot")
		if moved.get("home")==uid and moved.at!=uid:
			if prior:
				wrapper.remove_child(prior)
				prior.queue_free()
			continue
		if prior!=null and prior.get_meta("stage")==stamp and base.has_meta("beside_flower"): continue
		if prior!=null:
			wrapper.remove_child(prior)
			prior.queue_free()
		if not base.has_meta("beside_flower"):
			base.scale=Vector3.ONE*.46
			base.position=Vector3(-.53,0,-.40)+(Vector3(.5,0,.5) if active else Vector3.ZERO)
			base.set_meta("beside_flower",true)
		var node:=model(p).build_mesh_node("SeedPot")
		node.position=Vector3(.14,0,.085)
		node.set_meta("stage",stamp)
		wrapper.add_child(node)
