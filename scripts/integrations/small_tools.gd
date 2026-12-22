extends RefCounted

const Goods:=preload("soft_goods.gd")
const Growth:=preload("garden.gd")
const LABELS:={"swap_cups":"调换两只水杯","rinse_tip":"用洗笔杯涮笔","fresh_rinse":"换洗笔水","take_rule":"取床尾短尺","move_case":"移动床尾尺套","measure_test":"比量试纸上的笔迹","return_rule":"把短尺放回床尾","lift_pot":"双手捧起花盆","place_pot":"放稳花盆","cast_paper":"试一张镂空纸","remove_paper":"收起镂空纸"}
const CUTS:={"小星":["...#...","..###..","#######",".##.##.",".#####.",".##.##.","#.....#"],
	"圆月":["..###..",".#####.","#######","###.###","#######",".#####.","..###.."]}
const SILL:=.75
const STAND:=.20
const SCALE:=.34

static func empty() -> Dictionary:
	return {"cups":{"left":"清水","right":"洗笔","rinse":0,"clean":0,"placed":true},
		"rule":{"at":"左","case_at":"右","last":{},"home":""},
		"pot":{"at":"","home":"","id":"","support":{}},"screen":{"at":"","paper":"","shaded":0}}

static func context(state:Dictionary) -> Dictionary:
	var d:Dictionary=state.get("small_tools",empty()).duplicate(true)
	d.papers=CUTS.keys()
	d.sill=SILL
	d.height=STAND
	return d

static func _measure(state:Dictionary,r:Dictionary,o:Dictionary) -> bool:
	if r.at!="手中": return false
	var box:Dictionary=state.atelier.get("penbox",{})
	var pen:Dictionary=box.get("trial",{})
	if pen.get("id")!=o.get("pen"): pen=box.get("pens",{}).get(o.get("pen"),{})
	var test:Dictionary=pen.get("test",{})
	if test.is_empty() or test.id!=o.get("token") or test.version!=pen.version: return false
	var lo:=Vector2i(16,16)
	var hi:=Vector2i.ZERO
	for key in test.marks:
		var p:=Vector2i(int(key)%16,int(key)/16)
		lo=lo.min(p)
		hi=hi.max(p)
	r.last={"paper":test.id,"version":test.version,"sheet":[16,16],"ink":[hi.x-lo.x+1,hi.y-lo.y+1]}
	return true

static func clearance(plant:Dictionary,height:float) -> Dictionary:
	var node:=Growth.Flowers.model(plant).build_mesh_node("HeightProbe")
	var bounds:AABB=node.get_child(0).get_aabb()
	node.free()
	var top:float=height+bounds.end.y*SCALE
	var width:float=maxf(bounds.size.x,bounds.size.z)*SCALE
	return {"top":top,"width":width,"fits":width<=.5 and height>=0 and top<SILL}

static func _move(state:Dictionary,d:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var p:Dictionary=d.pot
	var uid:String=p.home if p.home!="" else f.uid
	var plant:Dictionary=state.garden.pots.get(uid,{})
	if plant.is_empty() or plant.id!=o.get("plant") or f.role not in ["planter","sill"]: return false
	if o.op=="lift_pot":
		if p.at=="手中" or p.at not in ["",f.uid] or (p.at=="" and f.role!="planter"): return false
		p.home=uid
		p.id=plant.id
		p.at="手中"
		p.support={}
		return true
	if p.at!="手中" or p.id!=plant.id: return false
	if f.role=="sill":
		var view:=Growth.state(plant,int(Time.get_unix_time_from_system()))
		p.support=clearance(view,STAND)
		if not p.support.fits: return false
	elif f.uid!=uid: return false
	p.at=f.uid
	return true

static func garden_change(state:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var p:Dictionary=state.get("small_tools",empty()).pot
	if o.op in ["plant_seed","water_plant","plant_photo"] and p.home!="":
		if f.uid!=p.at or (o.op=="plant_seed" and p.at!=p.home): return false
		f=f.duplicate()
		f.role="planter"
		f.uid=p.home
	if not Growth.change(state.garden,f,o,int(Time.get_unix_time_from_system())): return false
	if o.op=="plant_seed" and p.home==f.uid: p.id=state.garden.pots[f.uid].id
	return true

static func change(_home,next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var d:Dictionary=next.get("small_tools",empty())
	next.small_tools=d
	var c:Dictionary=d.cups
	var r:Dictionary=d.rule
	var s:Dictionary=d.screen
	if o.op in ["lift_pot","place_pot"]: return _move(next,d,f,o)
	if o.op in ["cast_paper","remove_paper"]:
		if not f.sofa or s.at not in ["",f.uid]: return false
		var paper=o.get("paper")
		if o.op=="cast_paper":
			if s.paper!="" or not paper in CUTS: return false
			s.paper=paper
			s.at=f.uid
		else:
			if s.paper=="" or paper!=s.paper: return false
			s.paper=""
		s.shaded=projection(s.paper).size()
		return true
	if o.op in ["swap_cups","rinse_tip","fresh_rinse"]:
		if f.role!="basin": return false
		if o.op=="swap_cups":
			var left:String=c.left
			c.left=c.right
			c.right=left
			c.placed=c.left=="清水"
		else:
			var side=o.get("side")
			if side not in ["左","右"] or (c.left if side=="左" else c.right)!="洗笔": return false
			if o.op=="fresh_rinse":
				if c.rinse==0: return false
				c.rinse=0
			else:
				if c.rinse>=4: return false
				c.rinse+=1
		return true
	if o.op=="measure_test": return f.role=="palette" and _measure(next,r,o)
	if f.role!="bedside" or r.home not in ["",f.uid]: return false
	r.home=f.uid
	if o.op=="take_rule":
		if r.at=="手中": return false
		r.at="手中"
		return true
	var side=o.get("side")
	if side not in ["左","右"] or side in [r.at,r.case_at]: return false
	if o.op=="move_case": r.case_at=side
	elif o.op=="return_rule" and r.at=="手中": r.at=side
	else: return false
	return true

# Trace rays from a single point source through the perforated sheet onto the screen.
const LAMP:=Vector3(7,8,23)
const PAPER_Z:=11
static func projection(paper:String) -> Array:
	var out:=[]
	if paper=="": return out
	for x in 28:
		for y in 21:
			var hit:=LAMP.lerp(Vector3(x,y,0),1.-float(PAPER_Z)/LAMP.z)
			if _opaque(paper,roundi(hit.x),roundi(hit.y)): out.append(Vector2i(x,y))
	return out

static func _opaque(paper:String,x:int,y:int) -> bool:
	return x>=10 and x<=16 and y>=6 and y<=12 and CUTS[paper][12-y][x-10]=="#"


const OAK:=Color("#AE6941")
const CREAM:=Color("#FFECC0")
const JADE:=Color("#299790")
const INK:=Color("#42496C")
const GOLD:=Color("#FFBE53")

static func _screen(paper:String) -> Node3D:
	var v:=VoxelMeshBuilder.new(.032)
	v.fill_box(-1,-1,-1,28,21,-1,OAK)
	v.fill_box(0,0,0,27,20,0,CREAM)
	for p in projection(paper): v.set_voxel(p.x,p.y,0,INK)
	for x in [0,27]: v.fill_box(x,-8,-1,x,0,0,OAK)
	v.fill_box(-1,-2,0,28,-1,24,OAK)
	v.fill_box(6,0,22,8,6,24,JADE)
	v.fill_box(5,7,21,9,9,24,GOLD)
	v.set_voxel(7,8,24,Color.WHITE,true)
	if paper!="":
		for x in range(10,17):
			for y in range(6,13):
				if _opaque(paper,x,y): v.set_voxel(x,y,PAPER_Z,JADE)
		v.fill_box(13,0,PAPER_Z,13,6,PAPER_Z,OAK)
	var node:=v.build_mesh_node("PaperCorner")
	node.position=Vector3(1.92,1.13,.045)
	return node

static func _cups(c:Dictionary) -> Node3D:
	var v:=VoxelMeshBuilder.new(.0125)
	for i in 2:
		var x:=2+i*64
		var clean:bool=(c.left if i==0 else c.right)=="清水"
		var color:=JADE if clean else Color("#C5725C")
		v.fill_box(x,64,30,x+11,78,41,color)
		v.fill_box(x+1,78,31,x+10,78,40,Color("#89DFF3").lerp(INK,0 if clean else .25*c.rinse))
		if clean:
			for y in 7:
				var w:=mini(y,6-y)
				v.fill_box(x+5-w,68+y,42,x+5+w,68+y,42,CREAM)
		else:
			for y in 8: v.fill_box(x+2+y,67+y,42,x+3+y,67+y,42,CREAM)
			v.fill_box(x+1,66,42,x+4,69,42,GOLD)
		v.fill_box(x,64,43,x+11,64,47,JADE if i==0 else Color("#C5725C"))
		if not c.placed:
			v.fill_box(x+5,65,46,x+6,70,46,GOLD)
			v.fill_box(x+5,62,46,x+6,63,46,GOLD)
	return v.build_mesh_node("PaintCups")

static func _tick(v:VoxelMeshBuilder,x:int,y:int,z:int) -> void:
	v.fill_box(x,y,z,x+25,y+3,z,GOLD)
	for i in 13: v.fill_box(x+2*i,y,z+1,x+2*i,y+(2 if i%4==0 else 1),z+1,INK)

static func _bed(r:Dictionary) -> Node3D:
	var v:=VoxelMeshBuilder.new(.02)
	for i in 2:
		var side:String=["左","右"][i]
		var x:=14+i*42
		v.fill_box(x-1,21,145,x+26,22,148,OAK)
		if side==r.at: _tick(v,x,23,147)
		if side==r.case_at: v.fill_box(x,23,146,x+25,27,148,JADE)
	return v.build_mesh_node("BedRule")

static func _stand() -> Node3D:
	var v:=VoxelMeshBuilder.new(.025)
	for x in [-7,7]:
		for z in [-7,7]:
			v.fill_box(x,0,z,x+1,5,z+1,OAK)
			for i in 4:
				var a:int=x+signi(x)*(i-1)
				v.fill_box(a,i+2,z,a+1,i+3,z+1,GOLD)
	v.fill_box(-10,6,-10,10,7,10,OAK)
	var node:=v.build_mesh_node("TwigStand")
	node.position=Vector3(1.5,0,.58)
	return node

static func _refresh(base:Node3D,key:String,stamp:String,build:Callable) -> void:
	var old:=base.get_node_or_null(key)
	if old:
		if old.get_meta("stamp")==stamp: return
		base.remove_child(old)
		old.queue_free()
	if stamp!="":
		var node:Node3D=build.call()
		node.name=key
		node.set_meta("stamp",stamp)
		base.add_child(node)

static func _hand_rule() -> Node3D:
	var v:=VoxelMeshBuilder.new(.018)
	_tick(v,-13,0,0)
	var node:=v.build_mesh_node("HandRule")
	node.position=Vector3(.21,.67,.37)
	node.rotation.z=.30
	return node

static func sync(home,state:Dictionary,places:Dictionary) -> void:
	var d:Dictionary=state.get("small_tools",empty())
	var plant:Dictionary=Growth.state(state.garden.pots.get(d.pot.home,{}),int(Time.get_unix_time_from_system()))
	var stamp:String="" if plant.is_empty() else plant.id+plant.stage+str(plant.dry)
	var body:Node3D=home.character._body_root
	if body:
		_refresh(body,"HandRule","r" if d.rule.at=="手中" else "",_hand_rule)
		_refresh(body,"HeldFlower",stamp if d.pot.at=="手中" else "",func():
			var n:=Growth.Flowers.model(plant).build_mesh_node("HeldFlower")
			n.scale=Vector3.ONE*.54
			n.position=Vector3(0,.57,.45)
			return n)
	for f in places.values():
		if f.role not in ["bedside","basin","sill"] and not f.sofa: continue
		for base in Goods._nodes(home,f):
			if f.role=="bedside":
				_refresh(base,"BedRule",d.rule.at+d.rule.case_at,_bed.bind(d.rule))
			if f.role=="basin":
				_refresh(base,"PaintCups",str(d.cups),_cups.bind(d.cups))
			if f.sofa and d.screen.at==f.uid:
				_refresh(base,"PaperCorner","lamp"+d.screen.paper,_screen.bind(d.screen.paper))
			if f.role=="sill":
				_refresh(base,"TwigStand","stand",_stand)
				_refresh(base,"WindowPot",stamp if f.uid==d.pot.at else "",func():
					var n:=Growth.Flowers.model(plant).build_mesh_node("WindowPot")
					n.position=Vector3(1.5,STAND,.58)
					n.scale=Vector3.ONE*SCALE
					return n)
