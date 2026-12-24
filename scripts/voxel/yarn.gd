extends RefCounted

# A lightweight floor toy. Only physical contact moves it, never the cat's route.
const OUT:=Vector2(-100,-100)
var position:=OUT
var start:=OUT
var age:=9.
var turns:=0
var mesh:Node3D


func restore(cat,doc:Dictionary)->void:
	var data=doc.get("yarn",{})
	if data is Dictionary and typeof(data.get("x")) in [TYPE_INT,TYPE_FLOAT] and typeof(data.get("z")) in [TYPE_INT,TYPE_FLOAT]:
		var p:=Vector2(data.x,data.z)
		if p.is_finite() and cat._nav.is_walkable(cat._cell(p)) and cat._cell(p)!=cat._home:
			position=p
			if typeof(data.get("turns")) in [TYPE_INT,TYPE_FLOAT]:turns=clampi(int(data.turns),0,999999)
	reseat(cat)


func reseat(cat)->void:
	if position!=OUT and cat._nav.is_walkable(cat._cell(position)) and cat._cell(position)!=cat._home:return
	position=OUT
	for offset in [Vector2i.RIGHT,Vector2i.DOWN,Vector2i.LEFT,Vector2i.UP]:
		var c:Vector2i=cat._home+offset
		if cat._nav.is_walkable(c):
			position=cat._center(c)-Vector2(offset)*.23
			break
	age=9.


func save(doc:Dictionary)->void:
	if position!=OUT:doc.yarn={"x":position.x,"z":position.y,"turns":turns}


func touch(cat,dir:Vector2)->bool:
	if position==OUT or age<1.25 or cat._pos.distance_to(position)>.42 or not cat._save_ok:return false
	if dir.dot(position-cat._pos)<0:return false
	for a in [.43,-.43,1.43,-1.43]:
		var goal:=position
		var step:=dir.rotated(a if turns%2==0 else -a)*.065
		for j in 14:
			var p:=goal+step
			var c:Vector2i=cat._cell(p)
			if not cat._nav.is_walkable(c) or c==cat._home or cat._occupied(c):break
			goal=p
		if position.distance_to(goal)<.26:continue
		start=position
		position=goal
		age=0
		turns=mini(999999,turns+1)
		return true
	return false


func present(cat)->void:
	if position==OUT:
		if is_instance_valid(mesh):mesh.visible=false
		return
	if not is_instance_valid(mesh) or mesh.get_parent()!=cat._mesh:
		if is_instance_valid(mesh):mesh.queue_free()
		var v:=VoxelMeshBuilder.new(.021)
		for x in range(-5,6):
			for y in range(-5,6):
				for z in range(-5,6):
					if x*x+y*y+z*z<=28:
						var shade:=Color("#ff9976") if (x+y*2+z+24)%5>1 else Color("#d9525b")
						if absi(x-z)==2:shade=Color("#ffe7ad")
						v.set_voxel(x,y,z,shade)
		mesh=v.build_mesh_node("YarnBall")
		cat._mesh.add_child(mesh)
	mesh.visible=true
	var t:=clampf(age/.66,0.,1.)
	var p:=start.lerp(position,1.-pow(1.-t,3.))
	var h:=.12+.045*sin(PI*t)
	if cat._rug.has_point(p):h+=.024 if VoxelFurnitureLibrary.visual_style=="upgraded" else .10
	mesh.global_transform=cat._source.global_transform*Transform3D(Basis(Vector3.FORWARD,turns*.7-5.*(1.-t)),Vector3(p.x,h,p.y))
