extends RefCounted

# The logical feet stay at the reachable interaction cell. Only the presentation
# rig travels over the mattress. The next chosen path owns any departure.
const Art:=preload("res://scripts/voxel/home_pieces.gd")
const Mount:=preload("res://scripts/integrations/exhibit_room.gd")
const DOWN:=2.65
var bed_id:=""
var room
var anchor:=Transform3D.IDENTITY
var duvet:Node3D
var elapsed:=0.
var phase:=0.
var leaving:=false
var contact:=false
var eyelids:=0.
var side:=1.
var initial:=Basis.IDENTITY
var invalid:=false
var waking:=false
var rested:=false


func bound() -> bool:
	return not bed_id.is_empty()


func _base() -> Node3D:
	if not is_instance_valid(room) or not room._item_nodes.has(bed_id): return null
	var wrapper=room._item_nodes[bed_id]
	if not is_instance_valid(wrapper) or not wrapper.is_inside_tree(): return null
	return Mount._base(wrapper)


func begin(a,where,id:String,restored:=false) -> void:
	clear(a)
	room=where
	bed_id=id
	var base:=_base()
	if not base or room.get_item_config(id).get("type")!="bed" or room.get_item_interact_cell(id)!=Vector2i(floori(a.global_position.x),floori(a.global_position.z)):
		clear(a)
		invalid=true
		return
	anchor=base.global_transform
	var local:=base.to_local(a.global_position)
	side=1. if local.x>=1. else -1.
	initial=a.global_basis.orthonormalized()
	elapsed=DOWN+3. if restored else 0.
	phase=DOWN if restored else 0.
	contact=restored
	eyelids=1. if restored else 0.


func clear(a) -> void:
	if is_instance_valid(duvet): duvet.free()
	duvet=null
	if bound() and is_instance_valid(a._body_root):
		a._body_root.transform=Transform3D.IDENTITY
		if a.has_node("ContactShadow"): a.get_node("ContactShadow").show()
		a._contact_offset=Vector3.ZERO
	bed_id=""
	room=null
	phase=0.
	elapsed=0.
	contact=false
	invalid=false
	leaving=false
	eyelids=0.
	waking=false
	rested=false


func _quilt(base:Node3D) -> void:
	duvet=Art.group(base,"SleepQuilt",Vector3.ZERO)
	# Stepped shoulders, stitched hem, and a little white star.
	for x in range(-6,7):
		var y:=.618-.011*float(x*x)
		for row in 6:
			var height:float=y*[.88,.96,1.,.89,.67,.36][row]
			Art.box(duvet,Vector3(.079*x,height*.5,.076+.171*row),Vector3(.08,height,.172),"#6acaca" if row!=4 else "#52b4b9")
		Art.box(duvet,Vector3(.079*x,y*.88,.05),Vector3(.08,.041,.127),"#fff6dd")
		Art.box(duvet,Vector3(.079*x,y*.96,.166),Vector3(.08,.018,.032),"#388e97")
	for i in [-1,1]:
		Art.box(duvet,Vector3(i*.079,.617,.37),Vector3(.08,.017,.075),"#fff7d8")
	Art.box(duvet,Vector3(0,.632,.37),Vector3(.08,.018,.228),"#fff7d8")


func caption() -> Array:
	if invalid: return []
	if leaving: return ["sleep","起身"] if phase>.1 else []
	if waking: return ["sleep","醒来"] if not rested else []
	if elapsed<.88: return ["sofa","坐到床沿"]
	if elapsed<2.2: return ["sleep","躺下来"]
	return ["sleep","休息中"] if elapsed<4.1 else []


func update(a,delta:float) -> void:
	if not bound(): return
	var base:=_base()
	if not base or not base.global_transform.is_equal_approx(anchor) or room.get_item_config(bed_id).get("type")!="bed":
		clear(a)
		invalid=true
		return
	if not is_instance_valid(duvet): _quilt(base)
	elapsed+=delta
	if leaving:
		phase=maxf(0.,phase-delta*1.68)
	elif waking:
		phase=maxf(.96,phase-delta*1.32)
		rested=phase<=.96
	else:
		phase=minf(DOWN,phase+delta)
	var sit:=smoothstep(.02,.96,phase)
	var lay:=smoothstep(.95,2.38,phase)
	var tuck:=smoothstep(1.65,2.58,phase)
	var breath:=sin(elapsed*1.58)*tuck
	var roll:=sin(maxf(0.,elapsed-5.)*.32)*.24*tuck
	contact=lay>.97 and not (leaving or waking)
	eyelids=smoothstep(2.06,2.59,phase)
	var hip:=Vector3.UP*.42
	var stand:Vector3=a.to_global(hip)
	var edge:=Vector3(1.+side*.77,.859,1.47)
	var pillow:=Vector3(1.+side*.404,1.034+breath*.009,1.316)
	var target:=stand.lerp(base.to_global(edge),sit).lerp(base.to_global(pillow),lay)
	target.y+=sin(sit*PI)*.103+sin(lay*PI)*.071
	var faced:=anchor.basis.orthonormalized()
	var seated:=faced*Basis(Vector3.UP,side*PI*.5)
	var asleep:=faced*Basis(Vector3.RIGHT,-1.44)*Basis(Vector3.UP,roll)
	var desired:=initial.slerp(seated,sit).slerp(asleep,lay)
	a._body_root.basis=a.global_basis.orthonormalized().inverse()*desired
	a._body_root.position=a.to_local(target)-a._body_root.basis*hip
	a._left_leg.rotation.x=-1.24*sit*(1.-lay)-.08*lay
	a._right_leg.rotation.x=a._left_leg.rotation.x-.132*sin(lay*PI)
	a._left_arm.rotation=Vector3(-.62*tuck,.18*tuck,.47*sit-.35*tuck)
	a._right_arm.rotation=Vector3(-.37*tuck-.92*sin(tuck*PI),-.11*sit,-.42*sit+.29*tuck)
	a._head_pivot.rotation=Vector3(.13*sit-.20*lay,side*.17*lay+roll,side*.072*sin(lay*PI))
	duvet.position=Vector3(pillow.x,.795,2.17-1.115*tuck)
	duvet.scale=Vector3(1.,maxf(.01,tuck*(1.+breath*.046)),.1+.94*tuck)
	duvet.visible=tuck>.01
	if a.has_node("ContactShadow"): a.get_node("ContactShadow").visible=sit<.12
	if leaving and phase<=0.: clear(a)
