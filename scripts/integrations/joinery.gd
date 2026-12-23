extends RefCounted

const Art:=preload("atelier.gd")
const Goods:=preload("soft_goods.gd")
const LABELS:={"cut_pad":"裁一片薄垫","fit_pad":"抬脚垫上再松手","pull_pad":"抽走防晃垫","try_window":"预演窗边木台","clear_window":"收起木台预演","save_lane":"私记留空通路","recheck_lane":"重新量这段路","try_case":"比对画箱与桌下空间","push_case":"把画箱推入桌下","pull_case":"把画箱取回桌上","guess_lane":"私记画箱旁的猜测","revise_lane":"核对走过的路"}
const PAD:=["cut_pad","fit_pad","pull_pad"]
const WINDOW:=["try_window","clear_window","save_lane","recheck_lane"]
const BOX:=["try_case","push_case","pull_case","guess_lane","revise_lane"]
const WIDTH:=.32

static func empty() -> Dictionary:
	return {"foot":{"uid":"","cut":false,"under":false,"settled":false},
		"window":{},"notes":{},"case":{"uid":"","at":"桌上","id":"","trial":{},"epoch":0},
		"belief":{},"past":[]}

static func context(home,state:Dictionary) -> Dictionary:
	var d:Dictionary=state.get("joinery",empty()).duplicate(true)
	d.walked={}
	if not d.belief.is_empty() and home.objects.passages.has(d.belief.token):
		d.walked[d.belief.token]=home.objects.passages[d.belief.token].duplicate(true)
	d.destinations=[]
	var places:Dictionary=home.objects.fixtures()
	for f in places.values():
		if f.role=="sill":
			for note in d.notes.values():
				if note.uid!=f.uid: continue
				note.needs_recheck=note.signature!=signature(room(home,f))
				if note.needs_recheck: note.used=false
		if f.role=="palette":
			for item in home._house.neighbors.layouts[f.room_id].items:
				if item.id!=f.item_id and item.get("interact_cell") is Array:
					d.destinations.append(item.id)
	return d

static func room(home,f:Dictionary) -> Dictionary:
	return home._house.neighbors.layouts.get(f.room_id,{})

static func fixture(layout:Dictionary,id:String) -> Dictionary:
	for item in layout.items:
		if item.id==id: return item
	return {}

static func signature(layout:Dictionary) -> String:
	return JSON.stringify([layout.room_id,layout.layout_version,layout.doorways,layout.items]).sha256_text()

static func nav_for(layout:Dictionary) -> RoomGridPathfinder:
	var nav:=RoomGridPathfinder.new()
	nav.rebuild_from_layout(layout)
	return nav

static func _point(a:Array) -> Vector2i:
	return Vector2i(int(a[0]),int(a[1]))

static func _pair(p:Vector2i) -> Array:
	return [p.x,p.y]

static func _free(nav,cells:Array) -> bool:
	for c in cells:
		if not nav.is_walkable(_point(c)): return false
	return not cells.is_empty()

# A trial is an overlay. It cannot install furniture or write a room layout.
static func _window(home,d:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	if f.role!="sill": return false
	var layout:=room(home,f)
	var item:=fixture(layout,f.item_id)
	var key:=signature(layout)
	var nav:=nav_for(layout)
	var prev:Dictionary=d.window
	if o.op=="clear_window":
		if prev.get("uid")!=f.uid or o.get("token")!=prev.token: return false
		d.window={}
		return true
	if o.op=="save_lane":
		if prev.get("uid")!=f.uid or o.get("token")!=prev.token or key!=prev.signature or not prev.blocks_lane or not _free(nav,prev.lane): return false
		if d.notes.size()>=32 or d.notes.has(prev.token): return false
		d.notes[prev.token]={"uid":f.uid,"signature":key,"lane":prev.lane,"used":false,"old":prev.size,"checks":[]}
		return true
	var note:Dictionary=d.notes.get(o.get("reminder"),{})
	if o.op=="recheck_lane":
		if note.get("uid")!=f.uid or not _free(nav,note.lane) or note.signature==key: return false
		note.signature=key
		note.used=false
		return true
	var size=o.get("size")
	if not size is Array or size.size()!=3: return false
	for i in 3:
		if not preload("books.gd").valid_page(size[i],[40,40,36][i]): return false
	var length:=int(size[0])
	var height:=int(size[1])
	var depth:=int(size[2])
	var pos:=_point(item.grid)
	var cells:=[]
	var lane:=[]
	var occupied:=[]
	var rot:=int(item.get("rotation",0))
	if rot%90!=0: return false
	var front:=Vector2i(roundi(sin(deg_to_rad(rot))),roundi(cos(deg_to_rad(rot))))
	var along:=Vector2i(front.y,-front.x)
	var start:=_point(item.interact_cell)
	if rot==0 and start.x!=pos.x: return false
	for i in 2:
		var p:=start+along*i
		lane.append(_pair(p))
		for j in 2:
			if length<=20*i or depth<=20*j: continue
			var at:=p+front*(j-1)
			cells.append(_pair(at))
			if not nav.is_walkable(at) or (j==0 and i==1): occupied.append(_pair(at))
	var blocked:=false
	for cell in cells:
		if cell in lane: blocked=true
	var used:=false
	if o.has("reminder"):
		if note.get("uid")!=f.uid or note.signature!=key or JSON.stringify(note.lane)!=JSON.stringify(lane) or not _free(nav,note.lane): return false
		var clear:=true
		for c in cells:
			if c in lane: clear=false
		used=clear and JSON.stringify(size)!=JSON.stringify(note.old) and occupied.is_empty()
		note.used=used
		note.checks.append({"size":size,"clear":clear,"used":used,"signature":key})
		if note.checks.size()>32: note.checks.pop_front()
	var shade:=obstruction(size)
	var same:bool=prev.get("uid")==f.uid and prev.signature==key
	d.window={"uid":f.uid,"signature":key,"token":Art._id(),"size":size,"cells":cells,"lane":lane,
		"blocks_lane":blocked,"occupied":occupied,"shade":shade,"used":used,"installed":false,
		"less":same and shade<prev.shade,"previous":prev.shade if same else -1}
	return true

# The clear opening is between the bench legs. Drawer bottoms are eight voxels up.
static func fit(size:Array,entry:bool,depth:int=15) -> Dictionary:
	var w:=int(size[0])
	var h:=int(size[1])
	var z:=int(size[2])
	var opening:=w<=22 and h<=8
	var inside:=z<=depth
	var path:=entry and opening
	for step in range(16,0,-1):
		var box:=AABB(Vector3(5,0,step),Vector3(w,h,z))
		for x in [2,27]:
			for leg in [2,11]:
				if box.intersects(AABB(Vector3(x,0,leg),Vector3(3,12,3))): path=false
		if box.intersects(AABB(Vector3(2,8,13),Vector3(28,3,1))): path=false
	var support:=w>0 and z>0 and inside and opening
	return {"opening":opening,"inside":inside,"path":path,"support":support,"fits":path and support}

static func _case(home,d:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	if f.role!="palette": return false
	var c:Dictionary=d.case
	if c.uid not in ["",f.uid]: return false
	var layout:=room(home,f)
	var item:=fixture(layout,f.item_id)
	var nav:=nav_for(layout)
	var approach:=_point(item.interact_cell)
	var entry:=nav.is_walkable(approach)
	var front:=Vector2i(roundi(sin(deg_to_rad(int(item.get("rotation",0))))),roundi(cos(deg_to_rad(int(item.get("rotation",0))))))
	var across:=Vector2i(front.y,-front.x)
	var adjacent:=approach+across
	var origin:=_point(item.grid)
	if front.y==1 and approach.x>origin.x: adjacent=approach-across
	if front.y==-1 and approach.x==origin.x: adjacent=approach-across
	if not nav.is_walkable(adjacent): entry=false
	for door in layout.doorways:
		if _point(door.cell) in [approach,adjacent]: entry=false
	for other in layout.items:
		if other.id!=item.id and other.get("interact_cell") is Array and _point(other.interact_cell) in [approach,adjacent]: entry=false
	var key:=signature(layout)
	if o.op=="try_case":
		if c.at!="桌上": return false
		var size=o.get("size")
		if not size is Array or size.size()!=3: return false
		for n in size:
			if not preload("books.gd").valid_page(n,28): return false
		c.trial=fit(size,entry)
		c.trial.merge({"size":size,"signature":key,"token":Art._id()})
		c.uid=f.uid
		return true
	if o.op=="push_case":
		if c.at!="桌上" or c.trial.is_empty() or o.get("token")!=c.trial.token: return false
		if c.trial.signature!=key or not c.trial.fits or not fit(c.trial.size,entry).fits: return false
		c.id=c.trial.token
		c.at="桌下"
		c.epoch+=1
		return true
	if c.at!="桌下" or c.id!=o.get("token"): return false
	if o.op=="pull_case":
		if not entry: return false
		c.at="桌上"
		c.epoch+=1
		return true
	return _belief(home,layout,d,item,o)

static func _route(nav,start:Array,end:Array) -> Array:
	if not _free(nav,[start,end]): return []
	var cells:=[]
	for cell in nav.astar.get_id_path(_point(start),_point(end)): cells.append(_pair(cell))
	return cells

static func _same_route(first:Array,second:Array) -> bool:
	if first.size()!=second.size() or first.is_empty(): return false
	for i in first.size():
		if _point(first[i])!=_point(second[i]): return false
	return true

static func _stamp(home,layout:Dictionary,c:Dictionary) -> String:
	var world:Dictionary=home.data_bridge._read_json("res://data/world_index.json")
	# Ignore transform round-off from a room transition, not a change of outfit or size.
	var body_scale:Vector3=home.character.scale.snapped(Vector3.ONE*.00001)
	return JSON.stringify([signature(layout),world.get("world_version"),world.get("connections"),
		c.uid,c.id,c.at,int(c.epoch),c.trial.size.map(func(n): return int(n)),home.character._style_mode,body_scale,WIDTH,
		home.pathfinder.astar.cell_size,home.pathfinder.astar.diagonal_mode,"cell-center-no-corner-cut"]).sha256_text()

static func _belief(home,layout:Dictionary,d:Dictionary,item:Dictionary,o:Dictionary) -> bool:
	var b:Dictionary=d.belief
	if o.op=="guess_lane":
		var dest=o.get("destination")
		if not dest is String or dest==item.id: return false
		var end=fixture(layout,dest).get("interact_cell")
		if not end is Array: return false
		var path:=_route(nav_for(layout),item.interact_cell,end)
		if path.size()<2 or d.past.size()>=64: return false
		if not b.is_empty(): d.past.append(b)
		d.belief={"token":Art._id(),"kind":"猜测","at":layout.room_id,"box":d.case.id,"dest":dest,
			"from":item.interact_cell,"to":end,"route":path,"stamp":_stamp(home,layout,d.case),"verdict":"可能挡路"}
		return true
	if b.get("kind")!="猜测" or b.token!=o.get("guess") or b.box!=d.case.id: return false
	var proof:Dictionary=home.objects.passages.get(b.token,{})
	if proof.is_empty() or proof.stamp!=_stamp(home,layout,d.case) or not _same_route(proof.route,b.route): return false
	b.verdict="原来没挡" if proof.stamp==b.get("stamp","") else "现在能过，以前不确定"
	b.kind="已核对"
	b.proof=proof
	return true

# Called only after an actual cell centre was reached, never by planning or camera movement.
static func arrival(home,state:Dictionary,trace:Dictionary,proofs:Dictionary) -> void:
	var d:Dictionary=state.get("joinery",{})
	var b:Dictionary=d.get("belief",{})
	if b.get("kind")!="猜测" or home.room_builder.active_room_id!=b.at: return
	var a=home.character
	var life=home.autonomy
	var pos:Vector3=a.global_position
	var cell:=[floori(pos.x),floori(pos.z)]
	var layout:Dictionary=home.room_builder.current_layout
	if (life.active_decision_source!="autonomous_studio" or not life._pending_task.get("record",false)
			or not life.recording_allowed or life.is_paused or a._private_use
			or not Vector2(pos.x,pos.z).is_equal_approx(Vector2(cell[0]+.5,cell[1]+.5))):
		trace.clear()
		return
	var nav:=nav_for(layout)
	var live=home.pathfinder
	if nav.grid_w!=live.grid_w or nav.grid_d!=live.grid_d: return
	for x in nav.grid_w:
		for z in nav.grid_d:
			if nav.is_walkable(Vector2i(x,z))!=live.is_walkable(Vector2i(x,z)):
				trace.clear()
				return
	var stamp:=_stamp(home,layout,d.case)
	var route:=_route(live,b.from,b.to)
	if not _same_route(route,b.route) or b.box!=d.case.id or d.case.at!="桌下": return
	if a._path_idx==0:
		trace.clear()
		if _point(cell)!=_point(b.from) or a._path.size()!=route.size(): return
		trace.merge({"key":b.token,"stamp":stamp,"step":0,"decision":life.active_decision_id})
	if trace.get("key")!=b.token or trace.stamp!=stamp or trace.decision!=life.active_decision_id or trace.step!=a._path_idx or trace.step>=route.size() or cell!=route[trace.step]:
		trace.clear()
		return
	trace.step+=1
	if trace.step==route.size():
		proofs.clear()
		proofs[b.token]={"stamp":stamp,"route":route,"at":Time.get_datetime_string_from_system()}
		trace.clear()

static func change(home,next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var d:Dictionary=next.get("joinery",empty())
	next.joinery=d
	if o.op in WINDOW: return _window(home,d,f,o)
	if o.op in BOX: return _case(home,d,f,o)
	var p:Dictionary=d.foot
	if f.role!="test" or p.uid not in ["",f.uid]: return false
	if o.op=="cut_pad":
		if p.cut: return false
		p.merge({"uid":f.uid,"id":Art._id(),"cut":true},true)
		return true
	if not p.cut or o.get("token")!=p.id or p.under==(o.op=="fit_pad"): return false
	p.under=o.op=="fit_pad"
	p.settled=false
	return true

static func final_readback(home,next:Dictionary,order:Dictionary) -> bool:
	if order.op not in ["fit_pad","pull_pad","push_case","pull_case"]: return true
	var trial:Dictionary=home.character.joinery_result
	if trial.get("op")!=order.op or trial.get("samples",0)<4: return false
	if order.op in ["push_case","pull_case"]:
		if not trial.get("arrived",false): return false
		next.joinery.case.readback=trial.duplicate()
	else:
		next.joinery.foot.settled=trial.level
		next.joinery.foot.readback=trial.duplicate()
	return true

const OAK:=Color("#AD6236")
const JADE:=Color("#318B91")
const GOLD:=Color("#FFBC4F")
const MAPLE:=Color("#E9AE69")

static func _platform(size:Array,tint:Color) -> VoxelMeshBuilder:
	var v:=VoxelMeshBuilder.new(.05)
	var w:=int(size[0])
	var h:=int(size[1])
	var z:=int(size[2])
	for x in [0,w-1]:
		for i in [0,z-1]: v.fill_box(x,0,i,x,h-1,i,tint)
	for i in [0,z-1]: v.fill_box(0,h-1,i,w-1,h-1,i,tint)
	for x in range(0,w,3): v.fill_box(x,h-1,0,x,h-1,z-1,MAPLE)
	return v

# Orthogonal projection of the actual bars, excluding curtain folds and window frame.
static func obstruction(size:Array) -> int:
	var seen:={}
	for cell in _platform(size,JADE)._voxels:
		var x:int=cell.x
		var y:int=cell.y
		var width:=3+int(absf(y-26)*.25)
		if x<width or x>=40-width or y<17 or y>=43 or x in [19,20] or y==33: continue
		if x in [3,36] and y in [23,24,25]: continue
		seen[Vector2i(x,y)]=true
	return seen.size()

static func _ghost(d:Dictionary) -> Node3D:
	var tint:=Color("#EF866B") if d.blocks_lane or not d.occupied.is_empty() else Color("#5DCCB4")
	var node:=_platform(d.size,tint).build_mesh_node("PlatformPreview")
	for part in node.get_children(): part.transparency=.42
	return node

static func _crate(c:Dictionary) -> Node3D:
	var v:=VoxelMeshBuilder.new(.0625)
	var s:Array=c.trial.size
	var w:=int(s[0])-1
	var h:=int(s[1])-1
	var z:=int(s[2])-1
	v.fill_box(0,0,0,w,h,z,OAK)
	v.fill_box(0,h,0,w,h,z,MAPLE)
	for x in [0,w]: v.fill_box(x,0,z,x,h,z,JADE)
	v.set_voxel(w/2,h/2,z,GOLD)
	var node:=v.build_mesh_node("PaintCase")
	node.position=Vector3(5,0,1)/16. if c.at=="桌下" else Vector3(6,15,1)/16.
	node.scale=Vector3.ONE
	node.set_meta("size",s)
	return node

# A short right foot leaves a gap one voxel high. Rotation is about the left foot.
static func _stand(p:Dictionary) -> Node3D:
	var v:=VoxelMeshBuilder.new(.025)
	v.fill_box(-1,0,-3,1,5,3,OAK)
	v.fill_box(9,1,-3,11,5,3,OAK)
	v.fill_box(-2,5,-4,12,6,4,JADE)
	v.fill_box(2,7,-2,7,9,2,MAPLE)
	v.fill_box(3,10,-1,6,10,1,GOLD)
	var group:=Node3D.new()
	group.position=Vector3(.29,.8125,.70)
	var stand:=v.build_mesh_node("Foot")
	group.add_child(stand)
	stand.rotation.z=0. if p.under else -atan(.1)
	var shim:=VoxelMeshBuilder.new(.025)
	shim.fill_box(8,0,-3,12,0,3,Color("#FF7657"))
	var pad:=shim.build_mesh_node("Pad")
	group.add_child(pad)
	pad.position.x=0. if p.under else .22
	return group

static func sync(home,state:Dictionary,places:Dictionary) -> void:
	if not state.has("joinery"): return
	var d:Dictionary=state.joinery
	for f in places.values():
		if f.role not in ["sill","palette","test"]: continue
		for base in Goods._nodes(home,f):
			if home.character.facility_op not in ["push_case","pull_case","fit_pad","pull_pad"]:
				for name in ["PaintCase","ShimStand"]:
					var moving:Node=base.get_node_or_null(name)
					if moving and moving.has_meta("moving"): moving.set_meta("stamp","interrupted")
			if f.role=="sill":
				var visible:bool=d.window.get("uid")==f.uid and d.window.signature==signature(room(home,f))
				preload("small_tools.gd")._refresh(base,"PlatformPreview",d.window.token if visible else "",_ghost.bind(d.window))
			if f.role=="palette":
				var visible:bool=d.case.uid==f.uid and d.case.trial.fits and (d.case.at=="桌下" or d.case.trial.signature==signature(room(home,f)))
				preload("small_tools.gd")._refresh(base,"PaintCase",str(d.case) if visible else "",_crate.bind(d.case))
			if f.role=="test" and d.foot.uid==f.uid:
				preload("small_tools.gd")._refresh(base,"ShimStand",str(d.foot),_stand.bind(d.foot))

static func animate(a,elapsed:float,delta:float) -> void:
	var op:String=a.facility_op
	var hold:=smoothstep(.15,1.,elapsed)*(1.-smoothstep(3.7,4.9,elapsed))
	var sweep:=smoothstep(1.,2.5,elapsed)
	if op in ["pull_case","pull_pad","clear_window"]: sweep=1.-sweep
	a._head_pivot.rotation.x=.36*hold
	a._body_root.position.y=(-.26 if op in ["push_case","pull_case"] else -.08)*hold
	a._left_arm.rotation=Vector3(-1.01-.32*sweep,.1,.31)*hold
	a._right_arm.rotation=Vector3(-.89-.56*sweep,-.1,-.4+.33*sweep)*hold
	if elapsed>3.58 and hold>.82: a.facility_contact=true
	if op not in ["push_case","pull_case","fit_pad","pull_pad"]: return
	var wrapper:Node3D=a._interact_room._item_nodes.get(a._interact_item_id)
	if wrapper==null: return
	var base:Node3D=preload("exhibit_room.gd")._base(wrapper)
	var r:Dictionary=a.joinery_result
	if r.is_empty():
		r.merge({"op":op,"samples":0,"level":true,"speed":0.,"arrived":false})
	if op in BOX:
		var crate:=base.get_node_or_null("PaintCase") as Node3D
		if not crate: return
		crate.set_meta("moving",true)
		var t:=smoothstep(.34,3.1,elapsed)
		if op=="pull_case": t=1.-t
		var below:=Vector3(5,0,1)/16.
		var above:=Vector3(6,15,1)/16.
		var edge:=Vector3(5,15,17)/16.
		var start:=Vector3(5,0,17)/16.
		crate.position=above.lerp(edge,clampf(t*3.,0.,1.)) if t<.33334 else (edge.lerp(start,(t-.33334)*3.) if t<.66667 else start.lerp(below,(t-.66667)*3.00003))
		crate.scale=Vector3.ONE
		if elapsed>3.2:
			r.samples+=1
			r.arrived=crate.position.distance_to(below if op=="push_case" else above)<.001
		return
	var stand:=base.get_node_or_null("ShimStand/Foot") as Node3D
	var pad:=base.get_node_or_null("ShimStand/Pad") as Node3D
	if not stand or not pad: return
	stand.get_parent().set_meta("moving",true)
	if elapsed<2.65:
		var lift:=smoothstep(.25,.97,elapsed)
		stand.rotation.z=lerpf(-atan(.1) if op=="fit_pad" else 0.,.24,lift)
		pad.position.x=.22*(1.-sweep)
		return
	# Semi-implicit gravity with a dissipative stop at the actual support height.
	var support:=.025 if absf(pad.position.x)<.012 else 0.
	var floor_angle:=-atan((.025-support)/.25)
	var remaining:=minf(.12,delta)
	while remaining>0:
		var dt:=minf(.008,remaining)
		r.speed-=20.*cos(stand.rotation.z)*dt
		stand.rotation.z+=r.speed*dt
		if stand.rotation.z<floor_angle:
			stand.rotation.z=floor_angle
			r.speed=-r.speed*.17 if absf(r.speed)>.38 else 0.
		remaining-=dt
	if elapsed>3.55:
		r.samples+=1
		r.angle=stand.rotation.z
		r.level=r.level and absf(r.angle)<.002 and absf(r.speed)<.01
