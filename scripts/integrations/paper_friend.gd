extends RefCounted

## The only saved "program" is a whitelisted movement and a small radius.
## A rig has at most 256 colored cells. The source canvas is read only.
const Art := preload("atelier.gd")
const LABELS := {"make_friend":"从画里裁出伙伴","pause_friend":"让画中伙伴休息",
	"wake_friend":"唤起画中伙伴","desktop_friend":"带上画中伙伴","home_friend":"留在屋里","retire_friend":"收好画中伙伴"}
const MOVES := ["hop","float","waddle"]
const ANCHORS := ["easel","niche","shelf","display","seat","desk","planter","gallery","test","palette"]
var rig: Node3D
var accent: Node3D
var _id := ""
var _layout := {}
var _nav := RoomGridPathfinder.new()
var _origin := Vector2i.ZERO
var _cell := Vector2i.ZERO
var _goal := Vector2i.ZERO
var _point := Vector3.ZERO
var _age := 0.0
var _trial := 0.0
var _wait := 0.0
var _heading := 0
var _seen := false
var _refresh := 0.0
var _anchor := {}
var _status := ""


static func integer(n,a:int,b:int) -> bool:
	return typeof(n) in [TYPE_INT,TYPE_FLOAT] and n>=a and n<=b and n==int(n)


static func valid(p) -> bool:
	if not p is Dictionary: return false
	if p.is_empty(): return true
	for k in ["id","art","version","anchor"]:
		if not p.get(k) is String or p[k].is_empty() or p[k].length()>128: return false
	if not p.get("awake") is bool or not p.get("desktop") is bool or p.get("motion") not in MOVES or not integer(p.get("radius"),1,4): return false
	if not p.get("cells") is Array or p.cells.size()>256 or p.cells.size()<2: return false
	var used:={}
	var parts:={}
	for c in p.cells:
		if not c is Array or c.size()!=4 or not integer(c[0],0,15) or not integer(c[1],0,15) or not Art._color(c[2]) or not integer(c[3],0,1): return false
		var index:=int(c[1])*16+int(c[0])
		if used.has(index): return false
		used[index]=true
		parts[int(c[3])]=true
	return parts.size()==2


static func change(home,next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	if f.role!="easel": return false
	var p:Dictionary=next.get("friend",{})
	if o.op=="make_friend":
		if not p.is_empty() or o.get("share")!=true or o.get("motion") not in MOVES or not integer(o.get("radius"),1,4): return false
		var anchor:Dictionary=home.objects.fixtures().get(o.get("destination"),{})
		if anchor.get("role") not in ANCHORS or anchor.room_id in ["bedroom","bathroom"]: return false
		if not o.get("part") is Array or o.part.size()!=4: return false
		for n in o.part:
			if not integer(n,0,15): return false
		var r:=Rect2i(int(o.part[0]),int(o.part[1]),int(o.part[2]-o.part[0]+1),int(o.part[3]-o.part[1]+1))
		if not r.has_area(): return false
		var works:Array=home.art_studio.paintings(true).filter(func(w):return w.id==o.get("art"))
		if works.size()!=1 or Art._version(works[0])!=o.get("version"): return false
		var img:=Art._image(works[0].grid)
		img.resize(16,16,Image.INTERPOLATE_NEAREST)
		var cells:=[]
		for y in 16:
			for x in 16:
				var c:=img.get_pixel(x,y)
				if c.a>.5: cells.append([x,y,"#"+c.to_html(false),int(r.has_point(Vector2i(x,y)))])
		p={"id":Art._id(),"art":o.art,"version":o.version,"cells":cells,"anchor":anchor.uid,
			"motion":o.motion,"radius":o.radius,"awake":true,"desktop":false}
		if not valid(p): return false
		next.friend=p
		return true
	if p.is_empty() or o.get("token")!=p.id: return false
	match o.op:
		"pause_friend":
			if not p.awake: return false
			p.awake=false
			p.desktop=false
		"wake_friend":
			if p.awake: return false
			p.awake=true
		"desktop_friend":
			if not p.awake or p.desktop or o.get("share")!=true or not home.objects.friend.tried(p.id): return false
			p.desktop=true
		"home_friend":
			if not p.desktop: return false
			p.desktop=false
		"retire_friend":
			if p.awake: return false
			next.erase("friend")
		_: return false
	return true


func tried(id:String) -> bool:
	return id==_id and _trial>=2 and is_instance_valid(rig)


func view(p:Dictionary) -> Dictionary:
	var v:=p.duplicate()
	v.erase("cells")
	if not v.is_empty():
		v.tried=tried(p.id)
		v.status=_status
		v.met_cat=_seen
	return v


func clear() -> void:
	if is_instance_valid(rig):
		rig.hide()
		rig.queue_free()
	rig=null
	_layout={}
	_status=""
	_seen=false
	_refresh=0
	_id=""
	_age=0
	_trial=0


func _build(home,p:Dictionary) -> void:
	clear()
	_id=p.id
	rig=Node3D.new()
	rig.name="PaperFriend"
	home.add_child(rig)
	var body:=VoxelMeshBuilder.new(.028)
	var part:=VoxelMeshBuilder.new(.028)
	var pivot:=Vector3.ZERO
	var n:=0
	for c in p.cells:
		var x:=int(c[0])-8
		var y:=15-int(c[1])
		if c[3]==1:
			part.set_voxel(x,y,0,Color(c[2]))
			pivot+=Vector3(x+.5,y+.5,0)*.028
			n+=1
		else:
			body.fill_box(x,y,-1,x,y,0,Color(c[2]))
	rig.add_child(body.build_mesh_node("PaperBody"))
	accent=Node3D.new()
	rig.add_child(accent)
	accent.position=pivot/n
	var leaf:=part.build_mesh_node("PaperJoint")
	accent.add_child(leaf)
	leaf.position=-accent.position


static func _center(c:Vector2i) -> Vector3:
	return Vector3(c.x+.5,0,c.y+.5)


func _bind(layout:Dictionary,anchor:Dictionary) -> bool:
	if _layout==layout: return true
	_nav.rebuild_from_layout(layout)
	var matches:Array=layout.items.filter(func(i):return i.id==anchor.item_id)
	if matches.size()!=1: return false
	var grid:Array=matches[0].get("interact_grid",matches[0].grid)
	_origin=_nav.find_nearest_walkable(Vector2i(grid[0],grid[1]))
	if not _nav.is_walkable(_origin): return false
	_layout=layout.duplicate(true)
	_cell=_origin
	_goal=_cell
	_point=_center(_cell)
	_wait=0
	return true


static func pos_safe(point:Vector3,obstacles:Array) -> bool:
	return not obstacles.any(func(pos):return pos.distance_to(point)<.4)


func _walk(p:Dictionary,delta:float,obstacles:Array) -> void:
	_wait-=delta
	if _point==_center(_goal) and _wait<=0:
		_cell=_goal
		for i in 4:
			var dir:Vector2i=[Vector2i.RIGHT,Vector2i.DOWN,Vector2i.LEFT,Vector2i.UP][(_heading+i)%4]
			var next:=_cell+dir
			if not _nav.is_walkable(next) or Vector2(next).distance_to(_origin)>p.radius: continue
			if obstacles.any(func(pos):return pos.distance_to(_center(next))<.67): continue
			_goal=next
			_heading=(_heading+i+1)%4
			break
		_wait=.45
	var step:=_point.move_toward(_center(_goal),minf(.1,delta)*.73)
	if obstacles.any(func(pos):return pos.distance_to(step)<.51):
		_goal=_cell
		return
	_point=step


func tick(home,p:Dictionary,delta:float) -> void:
	if not p.get("awake",false):
		if rig!=null: clear()
		return
	if not home._can_view_need_panel(true) or not home._house.active or home.resident_screen.closed:
		if is_instance_valid(rig): rig.hide()
		return
	if _id!=p.id or not is_instance_valid(rig): _build(home,p)
	_age+=minf(.1,delta)
	var wave:=sin(_age*5)
	accent.rotation.z=wave*.26
	rig.rotation.z=.09*wave if p.motion=="waddle" else 0.
	var lift:=.07+.045*wave if p.motion=="float" else (.115*absf(wave) if p.motion=="hop" else .017)
	var window=home.character.desktop_display
	if p.desktop and is_instance_valid(window):
		if rig.get_parent()!=window: rig.reparent(window,false)
		rig.position=Vector3(.48,.06+lift,.25)
		rig.scale=Vector3.ONE*.78
		rig.rotation.y=0
		rig.show()
		_status="desktop"
		return
	if rig.get_parent()!=home: rig.reparent(home,false)
	rig.scale=Vector3.ONE
	_refresh-=delta
	if _refresh<=0:
		_refresh=.25
		_anchor=home.objects.fixtures().get(p.anchor,{})
		if _anchor.get("role") not in ANCHORS or _anchor.room_id in ["bathroom","bedroom"] \
				or not _bind(home._house.neighbors.layouts[_anchor.room_id],_anchor): _anchor={}
	if _anchor.is_empty() or not home._house.neighbors.origins.has(_anchor.room_id):
		_status="no_safe_place"
		rig.hide()
		return
	var offset:Vector3=home._house.neighbors.origins[_anchor.room_id]-home._house.origin
	var obstacles:Array=[(home.character.global_position-offset)*Vector3(1,0,1)]
	var cat=home.lounge.cat.anchor() if home.lounge!=null else null
	var near:=false
	if cat!=null:
		var pos:Vector3=(cat.global_position-offset)*Vector3(1,0,1)
		obstacles.append(pos)
		near=pos.distance_to(_point)<1.35
	if near and pos_safe(_point,obstacles):
		_seen=true
		_status="near_cat"
		accent.rotation.z=sin(_age*11)*.45
	else:
		_status="home"
		_walk(p,delta,obstacles)
	rig.position=offset+_point+Vector3.UP*lift
	rig.rotation.y=.15 if _goal.x>=_cell.x else -.35
	rig.visible=pos_safe(_point,obstacles)
	if rig.visible: _trial+=minf(.1,delta)
