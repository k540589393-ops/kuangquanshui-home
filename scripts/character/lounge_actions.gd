extends RefCounted
const Props := preload("res://scripts/voxel/lounge_props.gd")
var _cup: Node3D
var _water := false
var _crumb: Node3D


func clear() -> void:
	if is_instance_valid(_cup):
		_cup.hide()
	if is_instance_valid(_crumb):
		_crumb.hide()


func _aim(arm: Node3D, target: Vector3) -> void:
	var direction := (arm.get_parent() as Node3D).to_local(target) - arm.position
	if not direction.is_zero_approx():
		arm.quaternion = Quaternion(Vector3.DOWN,direction.normalized())


func animate(a, delta: float) -> void:
	var room: RoomBuilder = a._interact_room
	var id: String = a._interact_item_id
	if room == null or not room._item_nodes.has(id):
		clear()
		return
	var t: float = a._anim_time - a._counter_started
	if a._current_pose in ["lounge_sit","tea_sip","water_sip"]:
		_sit(a,room._item_nodes[id],t,delta)
	else:
		var play: bool = a._current_pose == "cat_play"
		var point := room.get_item_interaction_point(id,"wand" if play else "dish")
		if point.get("ok",false):
			_mat(a,point.position,play,t,delta)


func _sit(a, sofa: Node3D, t: float, delta: float) -> void:
	var body: Node3D = a._body_root
	var cushion:=-.84
	if a._interact_room.get_item_config(a._interact_item_id).get("type")=="reading_sofa":
		cushion=-.375 if sofa.to_local(a.global_position).x<0 else .375
	var seat := sofa.to_global(Vector3(cushion,0.615,0.226))
	if a.global_position.distance_to(seat) > 1.65:
		clear()
		return
	var weight := minf(delta*8,1)
	a.rotation.y = lerp_angle(a.rotation.y,sofa.global_rotation.y,weight)
	var goal: Vector3 = a.to_local(seat) - Vector3.UP * 0.42
	a._contact_offset = a._contact_offset.lerp(goal,weight)
	body.position = a._contact_offset
	var settle := smoothstep(0,0.54,t)
	a._left_leg.rotation.x = -1.12*settle + 0.04*sin(t*2.5)
	a._right_leg.rotation.x = -1.16*settle
	a._head_pivot.rotation.z = sin(t*1.2)*0.04
	a._left_arm.rotation.x = -0.56
	a._right_arm.rotation.x = -0.60
	if a._current_pose == "lounge_sit":
		if body.to_global(Vector3.UP*0.42).distance_to(seat) < 0.055 and t > 0.65:
			a.household_contact = true
		return
	var water: bool = a._current_pose == "water_sip"
	if not is_instance_valid(_cup) or _cup.get_parent() != body or water != _water:
		if is_instance_valid(_cup):
			_cup.queue_free()
		_water = water
		_cup = Props.cup(false, water)
		body.add_child(_cup)
	_cup.show()
	var lift := smoothstep(1.2,2.7,t) * (1.0-smoothstep(4.4,6.2,t))
	var tip := smoothstep(2.7,3.3,t) * (1.0-smoothstep(4.0,4.4,t))
	_cup.position = Vector3(0.08,0.56,0.20).lerp(Vector3(0,0.826,0.276),lift)
	_cup.rotation.x = -0.39*tip
	a._head_pivot.rotation.x = 0.12*lift - 0.18*tip
	_aim(a._right_arm,_cup.to_global(Vector3(0.10,0.066,0)))
	_aim(a._left_arm,_cup.to_global(Vector3(-0.074,0.037,0)))
	if tip > 0.84 and body.to_global(Vector3.UP*0.42).distance_to(seat) < 0.06:
		a.household_contact = true


func _mat(a, target: Vector3, play: bool, t: float, delta: float) -> void:
	var body: Node3D = a._body_root
	var dir: Vector3 = target - a.global_position
	if Vector2(dir.x,dir.z).length() > 1.42:
		clear()
		return
	a.rotation.y = lerp_angle(a.rotation.y,atan2(dir.x,dir.z),minf(1,delta*9))
	var lean := smoothstep(0,0.54,t)
	var wave := sin(t*4.6)
	a._step_body_for_contact(target,0.175 if play else 0.43,(-0.33 + (wave*0.023 if play else 0.0))*lean,delta)
	a._left_leg.rotation.x = -0.64*lean
	a._right_leg.rotation.x = -0.46*lean
	a._head_pivot.rotation.x = (0.22 if play else 0.42)*lean
	a._head_pivot.rotation.z = 0.06*sin(t*2.4)
	a._left_arm.rotation.x = -0.46
	var handle := target + Vector3.UP*(0.02*wave if play else 0.0)
	_aim(a._right_arm,handle)
	var palm: Vector3 = a._right_arm.to_global(Vector3.DOWN*(0.29 if a._style_mode == "classic" else 0.234))
	if play:
		if t > 0.7 and palm.distance_to(target) < 0.19:
			a.household_contact = true
		return
	if not is_instance_valid(_crumb) or _crumb.get_parent() != body:
		var v := VoxelMeshBuilder.new(0.021)
		v.fill_box(-2,0,-1,1,1,1,Color("#c37740"))
		v.fill_box(-1,2,-1,0,2,0,Color("#efb75e"))
		_crumb = v.build_mesh_node("Biscuit")
		body.add_child(_crumb)
	var arc := smoothstep(3.15,4.7,t)
	_crumb.global_position = palm.lerp(target,arc) + Vector3.UP*(sin(PI*arc)*0.15)
	_crumb.visible = true
	if arc > 0.99 and palm.distance_to(target) < 0.76:
		a.household_contact = true
