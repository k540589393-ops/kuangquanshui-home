extends RefCounted

# Only the resident's chosen, physical fittings are projected. Never render private slots.
const LABELS := {"open_drawer":"拉开抽屉","close_drawer":"推回抽屉","open_door":"打开柜门",
	"close_door":"关上柜门","switch_on":"点亮台灯","switch_off":"关掉台灯"}
const OPS := {"drawer":["open_drawer","close_drawer"], "door":["open_door","close_door"],
	"lamp":["switch_on","switch_off"]}
const MOVES := ["put","take","shelve_bowl","fetch_bowl"]
const Goods := preload("soft_goods.gd")


static func describe(f:Dictionary,state:Dictionary) -> void:
	var part:String = f.get("part","")
	if not OPS.has(part): return
	var on:bool = state.get("fittings",{}).get(f.uid,false)
	f.controls = [OPS[part][1 if on else 0]]
	if part=="lamp": f.lit=on
	else: f.opened=on


static func change(next:Dictionary,f:Dictionary,op:String) -> bool:
	if op not in f.get("controls",[]): return false
	if not next.has("fittings"): next.fittings={}
	next.fittings[f.uid] = op == OPS[f.part][0]
	return true


static func _block(parent:Node3D, size:Vector3, offset:Vector3, color:String) -> MeshInstance3D:
	var node:=MeshInstance3D.new()
	var mesh:=BoxMesh.new()
	mesh.size=size
	var mat:=StandardMaterial3D.new()
	mat.albedo_color=Color(color)
	mat.roughness=.76
	mesh.material=mat
	node.mesh=mesh
	node.position=offset
	parent.add_child(node)
	return node


static func mount(base:Node3D,f:Dictionary,point:Array) -> Node3D:
	var root:=Node3D.new()
	root.name="Fitting"
	base.add_child(root)
	root.position=Vector3(point[0],point[1],point[2])
	root.rotation.y=atan2(point[3],point[4])
	root.set_meta("part",f.part)
	root.set_meta("uid",f.uid)
	var joint:=Node3D.new()
	joint.name="Joint"
	root.add_child(joint)
	var grip:=Node3D.new()
	grip.name="Grip"
	joint.add_child(grip)
	if f.part=="lamp":
		_block(root,Vector3(.18,.14,.045),Vector3(0,0,.023),"#35546C")
		_block(joint,Vector3(.088,.10,.046),Vector3(0,0,.067),"#F4B959")
		grip.position=Vector3(0,0,.09)
		var light:=OmniLight3D.new()
		light.name="Glow"
		light.position=Vector3(0,.12,.16)
		light.light_color=Color("#FFCE82")
		light.omni_range=2.7
		light.shadow_enabled=false
		root.add_child(light)
		var pane:=_block(root,Vector3(.14,.055,.04),Vector3(0,.115,.05),"#FFE08E")
		pane.name="Beacon"
		var mat:StandardMaterial3D=pane.mesh.material
		mat.emission_enabled=true
		mat.emission=Color("#FFBE54")
		mat.emission_energy_multiplier=2.3
	else:
		var door:bool=f.part=="door"
		var h:=.34 if door else .17
		_block(root,Vector3(.39,h+.04,.025),Vector3(0,0,.015),"#563F39")
		if door: joint.position=Vector3(-.17,0,.035)
		else:
			_block(joint,Vector3(.31,.032,.21),Vector3(0,-.061,-.09),"#B97F59")
			for x in [-.15,.15]:
				_block(joint,Vector3(.022,.11,.21),Vector3(x,0,-.09),"#A36745")
		var center:=Vector3(.17 if door else 0.,0,.023)
		_block(joint,Vector3(.34,h,.041),center,"#CA8552")
		_block(joint,Vector3(.30,h-.04,.014),center+Vector3(0,0,.025),"#EFBC7C")
		grip.position=center+Vector3(.10 if door else 0.,0,.055)
		_block(grip,Vector3(.075,.05,.056),Vector3.ZERO,"#35656D")
		_block(grip,Vector3(.054,.036,.054),Vector3(0,0,.013),"#FFDC87")
	return root


static func set_level(node:Node3D,value:float) -> void:
	var joint:Node3D=node.get_node("Joint")
	match node.get_meta("part"):
		"door": joint.rotation.y=-1.15*value
		"drawer": joint.position.z=.035+.21*value
		"lamp":
			joint.rotation.x=.33-.66*value
			node.get_node("Glow").light_energy=1.42*value
			node.get_node("Beacon").visible=value>.5
	node.set_meta("level",value)


static func sync(home,places:Dictionary) -> void:
	for f in places.values():
		if not f.has("controls"): continue
		var layout:Dictionary=home._house.neighbors.layouts[f.room_id]
		var point:Array=[]
		for it in layout.items:
			if it.id==f.item_id: point=it.get("control_mount",[])
		if point.size()!=5: continue
		for base in Goods._nodes(home,f):
			if not is_instance_valid(base): continue
			var node:Node3D=base.get_node_or_null("Fitting")
			if not node: node=mount(base,f,point)
			if home.character.fitting==node and home.character.facility_op in LABELS: continue
			set_level(node,1. if f.get("opened",f.get("lit",false)) else 0.)


static func animate(a,elapsed:float,delta:float) -> bool:
	var op:String=a.facility_op
	if op not in LABELS and op not in MOVES: return false
	var room=a._interact_room
	var id:String=a._interact_item_id
	var cfg:Dictionary=room.get_item_config(id)
	if not cfg.has("control_mount"): return op in LABELS
	var wrapper:Node3D=room._item_nodes.get(id)
	if not wrapper: return true
	var base:=preload("exhibit_room.gd")._base(wrapper)
	var node:Node3D=base.get_node_or_null("Fitting")
	if not node or node.get_meta("uid")!=cfg.get("piece_id"): return true
	a.fitting=node
	var enter:=smoothstep(.1,1.35,elapsed)*(1.-smoothstep(3.65,4.9,elapsed))
	var progress:=smoothstep(1.5,3.2,elapsed)
	var grip:Node3D=node.get_node("Joint/Grip")
	var target:=grip.global_position
	if op in MOVES:
		var reach:=progress if op in ["put","shelve_bowl"] else 1.-progress
		target=node.to_global(Vector3(0,.095+.11*sin(PI*reach),.32-.16*reach))
		if not is_instance_valid(a._tray):
			a._tray=Node3D.new()
			room.add_child(a._tray)
			a._drawer_part(Vector3(.14,.045,.11),Vector3.ZERO,Color("#7ACACC"))
			a._drawer_part(Vector3(.11,.02,.09),Vector3.UP*.03,Color("#FFDE90"))
		a._tray.global_position=target
		a._tray.visible=enter>.35 and reach<.99
	var dist:float=target.y-a._right_arm.global_position.y
	a._step_body_for_contact(target,.29,clampf(a._body_root.position.y+dist/maxf(.1,a.scale.y),-.24,.08)*enter,delta)
	a._head_pivot.rotation.x=clampf(.8-target.y,-.1,.46)*enter
	a._left_arm.rotation=Vector3(-.62,0,.21)*enter
	a._aim_arm_at_world(a._right_arm,target)
	a.fitting_target=target
	var hand:Vector3=a._right_arm.to_global(Vector3(0,-.26,0))
	if elapsed>=1.24 and elapsed<3.65 and hand.distance_to(target)<.30:
		if op in LABELS:
			var opening:bool=op==OPS[node.get_meta("part")][0]
			set_level(node,progress if opening else 1.-progress)
		if elapsed>=3.2: a.facility_contact=true
	return true
