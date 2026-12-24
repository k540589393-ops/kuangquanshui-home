extends RefCounted
## Presentation rig for the three detailed heads and outfits. Navigation owns
## all world-space displacement. Only the distance actually travelled drives a step.
const CELL := 0.013
const UNIT := 1.373 / 133.0
const HIP := 0.42
const THIGH := CELL * 14
const SHIN := CELL * 10
const SHOE := CELL * 8
const STRIDE := 0.94
const STANCE := 0.218
const PIVOT := Vector3(0,0.55,0)
const HEAD := Vector3(0,0.87,0)
const FREE := ["idle","walk"]
var sleeves: Array[Skeleton3D] = []
var boots: Array[Skeleton3D] = []
var coat: Skeleton3D
var _phase := 0.0
var _pace := 0.0
var _turn := 0.0
var _flutter := 0.0
var _was_free := false
var _previous_head := Quaternion.IDENTITY
var _previous_arms := [Vector3.ZERO,Vector3.ZERO]
var _last_time := -1.0
var _arm_angles := [Vector3.ZERO,Vector3.ZERO]
var _shins := [0.0,0.0]
var _ankles := [Quaternion.IDENTITY,Quaternion.IDENTITY]
var _bodice := Vector3.ZERO
var _hem := Vector3.ZERO


# Keep the original sewn surface. All coincident voxel corners get identical
# weights, so a bent cuff or sock has no open cut, gaps or duplicate caps.
static func _rig(joint: Node3D, upper: Vector3, lower := Vector3.ZERO, skirt := false, long_sleeve := false) -> Skeleton3D:
	var model := joint.get_node("Limb")
	var skin := Skin.new()
	var rig := Skeleton3D.new()
	rig.name = "Joints"
	model.add_child(rig)
	var pivots := [Vector3.ZERO,upper]
	if skirt or not lower.is_zero_approx():
		pivots.append(lower)
	for i in pivots.size():
		var parent := (0 if skirt else 1) if i == 2 else i-1
		rig.add_bone(["Anchor","Flex","End"][i])
		rig.set_bone_parent(i,parent)
		var pos: Vector3 = pivots[i] - pivots[maxi(parent,0)]
		rig.set_bone_rest(i,Transform3D(Basis.IDENTITY,pos))
		rig.set_bone_pose_position(i,pos)
		skin.add_bind(i,Transform3D(Basis.IDENTITY,-pivots[i]))
	for part in model.get_children():
		if not part is MeshInstance3D:
			continue
		var mesh := ArrayMesh.new()
		for surface in part.mesh.get_surface_count():
			var arrays: Array = part.mesh.surface_get_arrays(surface)
			var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
			var bones := PackedInt32Array()
			var weights := PackedFloat32Array()
			bones.resize(vertices.size()*4)
			weights.resize(bones.size())
			for i in vertices.size():
				var k := i*4
				var y := vertices[i].y
				var middle := 1.0-smoothstep(upper.y-0.047,upper.y+0.047,y)
				var end := 0.0
				if long_sleeve:
					middle = 1.0-smoothstep(-0.205,-0.01,y)
				elif skirt:
					middle = smoothstep(0.045,0.24,y)
					end = 1.0-smoothstep(-0.065,0.045,y)
				elif pivots.size() > 2:
					end = 1.0-smoothstep(lower.y-0.024,lower.y+0.024,y)
					middle -= end
				bones[k+1] = 1
				bones[k+2] = 2 if pivots.size() > 2 else 0
				weights[k] = 1.0-middle-end
				weights[k+1] = middle
				weights[k+2] = end
			arrays[Mesh.ARRAY_BONES] = bones
			arrays[Mesh.ARRAY_WEIGHTS] = weights
			mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,arrays)
		part.mesh = mesh
		part.skin = skin
		part.skeleton = NodePath("../Joints")
		part.extra_cull_margin = 0.5
	return rig


func fit(a) -> void:
	sleeves.clear()
	boots.clear()
	for i in 2:
		var side := 2*i-1
		sleeves.append(_rig(a._left_arm if i==0 else a._right_arm,Vector3(side*2*CELL,-10*CELL,0),Vector3.ZERO,false,a._bell_skirt))
		boots.append(_rig(a._left_leg if i==0 else a._right_leg,Vector3.DOWN*THIGH,Vector3.DOWN*(THIGH+SHIN)))
	coat = _rig(a._torso,PIVOT-Vector3.UP*0.43,Vector3.UP*0.106,true)
	_apply_joints()


func _apply_joints() -> void:
	for i in 2:
		sleeves[i].set_bone_pose_rotation(1,Quaternion.from_euler(_arm_angles[i]))
		boots[i].set_bone_pose_rotation(1,Quaternion(Vector3.RIGHT,_shins[i]))
		boots[i].set_bone_pose_rotation(2,_ankles[i])
	coat.set_bone_pose_rotation(1,Quaternion.from_euler(_bodice))
	coat.set_bone_pose_rotation(2,Quaternion.from_euler(_hem))


# All contact solvers work from neutral, unmodified shoulder mounts. Their
# existing hand, prop, and contact calculations always run before presentation.
func prepare(a) -> void:
	a._left_arm.position = Vector3(-0.21,0.82,0)
	a._right_arm.position = Vector3(0.21,0.82,0)
	a._head_pivot.position = HEAD
	a._torso.position = Vector3.UP*0.43
	a._left_leg.position = Vector3(-0.085,HIP,0)
	a._right_leg.position = Vector3(0.085,HIP,0)
	a._tail_pivot.position = Vector3(0.02,0.44,-0.13)
	a._tail_fin_pivot.rotation.z = 0.0


# Forward (+Z), ankle height, pitch. While planted, the shoe travels
# back at exactly the speed of the moving root. Match that speed on both
# ends of the swing arc, then roll from the departing toe to the heel.
static func _step(phase: float) -> Vector3:
	var u := fposmod(phase+0.5,1.0)-0.5
	if absf(u) <= STANCE:
		return Vector3(-STRIDE*u,SHOE,0)
	var duration := 1.0-2*STANCE
	var t := (fposmod(u,1.0)-STANCE)/duration
	var advance := STRIDE*(smoothstep(0.0,1.0,t)-t*duration-STANCE)
	var lift := sin(t*PI)
	var pitch := (0.32*cos(t*PI)+0.09)*lift
	var sole := SHOE*cos(pitch)+CELL*(9.0 if pitch>0 else -5.0)*sin(pitch)
	return Vector3(advance,sole+0.065*lift*lift,pitch)


# Solve the two links in the leg's local plane. The boot takes up the
# remaining angle so its sole stays level during the support interval.
func _leg(hip: Node3D, i: int, foot: Vector3, h: float, yaw: float, lateral := 0.0) -> void:
	var down := Vector2(h-foot.y,lateral).length()
	var roll := atan2(-lateral,h-foot.y)
	var cos_knee := (down*down+foot.x*foot.x-THIGH*THIGH-SHIN*SHIN)/(2*THIGH*SHIN)
	var knee := acos(clampf(cos_knee,-1.0,1.0))
	var thigh := -atan2(foot.x,down)-atan2(SHIN*sin(knee),THIGH+SHIN*cos(knee))
	var yaw_basis := Basis(Vector3.UP,yaw)
	hip.position += yaw_basis.x*lateral
	hip.basis = yaw_basis*Basis(Vector3.BACK,roll)*Basis(Vector3.RIGHT,thigh)
	_shins[i] = knee
	_ankles[i] = (Quaternion(Vector3.RIGHT,-thigh-knee)
			* Quaternion(Vector3.BACK,-roll) * Quaternion(Vector3.RIGHT,foot.z))


func pose(a, delta: float, travelled: float, yaw_delta: float) -> void:
	var free: bool = a._current_pose in FREE
	var walking: bool = a._current_pose == "walk"
	var smoothing := 1.0-exp(-delta*14.0)
	var t: float = a._anim_time
	if walking:
		_phase = fposmod(_phase+travelled/(STRIDE*maxf(0.1,a.scale.x)),1.0)
	_pace = lerpf(_pace,1.0 if walking else 0.0,1.0-exp(-delta*(18.0 if walking else 13.0)))
	var target_turn := clampf(yaw_delta/maxf(delta,0.001)*0.05,-0.52,0.52)
	_turn = lerpf(_turn,target_turn,1.0-exp(-delta*15.0))
	_flutter = lerpf(_flutter,_turn,smoothing*0.43)
	# Do not interpolate from an unrelated pose after a seek or a stopped clock.
	if absf((t-_last_time)-delta) > 0.001:
		_was_free = false
	_last_time = t
	if free:
		_free_pose(a,t,smoothing)
	else:
		# Targeted actions have priority over decorative offsets. Preserve the
		# exact palm, eye and tool transforms used by the contact tests.
		_bodice = Vector3.ZERO
		_hem = Vector3.ZERO
		for i in 2:
			_arm_angles[i] = Vector3.ZERO
			_shins[i] = 0.0
			_ankles[i] = Quaternion.IDENTITY
			var hip: Node3D = a._left_leg if i==0 else a._right_leg
			if a._reading_seat or a.bed_motion.bound() or a.facility_op=="bath_soak" or a.painting_low or a._current_pose in ["lounge_sit","tea_sip","water_sip"]:
				var fold := clampf(-hip.rotation.x,0,1.14)
				_shins[i] = fold*0.88
				_ankles[i] = Quaternion(Vector3.RIGHT,fold*0.12)
				_hem.x = -0.23*fold
			elif a._current_pose in ["watch_cat","pet_cat","cat_play","cat_feed","inspect_low"]:
				# Kneeling at the cushion. Keep the reaching shoulder in place.
				var height: float = HIP+a._body_root.position.y
				var fold := smoothstep(0.035,0.235,HIP-height)
				# The low reach can put the nominal hip below the boot top.
				# Fold the knees out to either side, keeping both soles down.
				var lift := maxf(0.0,0.178-height)
				var side := float(2*i-1)
				hip.position.y += lift
				var tuck := -0.044*fold+side*0.016*fold
				_leg(hip,i,Vector3(tuck,SHOE,0),height+lift,side*fold*0.44)
				_hem.x = -0.26*fold
			elif a._current_pose == "window_gaze" or a._current_pose == "computer_observe":
				_arm_angles[i] = Vector3(-0.28,0,-0.07 if i==1 else 0.07)
		a._tail_pivot.rotation.y = a._tail_pivot.rotation.y - _flutter*0.4
	_was_free = free
	_apply_joints()
	if a._bell_skirt:
		_bell_pose(a,free)


# Retain the original prop space for targeted reaches. Moving the sleeve
# root while counter-moving the cuff lets the shoulder follow the lowered
# neckline without shifting either the hand or a held object.
func _bell_pose(a, free: bool) -> void:
	var low := clampf(-a._body_root.position.y,0.0,0.39)
	var tuck := clampf((low-0.035)/0.32,0.0,1.0)
	var seat: bool = a._reading_seat or a.bed_motion.bound() or a.facility_op=="bath_soak" or a._current_pose in ["lounge_sit","tea_sip","water_sip"]
	var focus: bool = not free and a._current_pose in ["cook","plate_food","split_food","wash_hands",
		"wash_food","paint","eat","computer_type","computer_mouse","work","pet_cat",
		"cat_play","cat_feed","inspect_low","tea_sip","water_sip"]
	var chest := Basis.from_euler(_bodice)
	# A deep reach was authored for a short fringe. Lift the upper body and
	# draw it back over the knees, leaving the wrist on the original target.
	var reach := smoothstep(0.16,0.36,low) if focus else 0.0
	var lift := Vector3(0,0.187,-0.140)*reach
	a._torso.position += lift
	var head: Node3D = a._head_pivot
	head.position += lift
	head.position += chest*Vector3(0,(74 if a._linen else 64)*UNIT-HEAD.y,0)
	if focus:
		head.position += Vector3(0,0.038,-0.10)
		head.rotation.x *= 0.73-0.27*reach
	if a._bob and free:
		head.rotation.x -= 0.11
	if a._long_hair:
		# Decouple the lower locks from the gaze to keep them behind the arms.
		var hair: Node3D = a._hair_back_pivot
		hair.rotation = Vector3(hair.rotation.x,0.0,hair.rotation.z) - head.rotation * Vector3(0.70,0.56,0.68)
		hair.scale.y = 1.0 - 0.55*tuck - (0.28 if seat else 0.0)
		hair.position.z = -0.04*tuck
	var tail: Node3D = a._tail_pivot
	tail.position += Vector3(-0.02,20*UNIT-0.44+0.29*tuck,-15*UNIT+0.13)
	tail.rotation.y += deg_to_rad(42.0)
	tail.rotation.x -= deg_to_rad(8.0)
	# Gather the fabric from its waistband as she crouches or sits down.
	var gather := 0.78*tuck - lift.y*2.0 if not seat else 0.42
	coat.set_bone_pose_scale(2,Vector3(1.0,1.0-gather,1.0))
	if seat:
		var fold:float=clampf(-a._left_leg.rotation.x,0.,1.) if a.bed_motion.bound() else 1.
		coat.set_bone_pose_rotation(2,Quaternion(Vector3.RIGHT,-.75*fold))
	for i in 2:
		var side := float(2*i-1)
		var arm: Node3D = a._left_arm if i==0 else a._right_arm
		var shift := Vector3.ZERO
		var pivot := sleeves[i].get_bone_rest(1).origin
		if free:
			arm.position += chest*Vector3(-side*0.012,-0.098 if a._linen else -0.198,0.026)
			if a._idle_sub_action == "stretch_yawn":
				arm.position.z += 0.13*smoothstep(0.6,2.3,-arm.rotation.x)
		else:
			var shoulder := Vector3(0.189*side,0.69 if a._linen else 0.59,0.026)+lift
			shift = arm.transform.affine_inverse()*shoulder
			# An unused arm hangs down alongside the apron.
			var no_desk: bool = a._interact_room == null and a._current_pose in ["work","computer_type","computer_mouse"]
			var one_hand: bool = a._current_pose in ["paint","pet_cat","cat_play","cat_feed","computer_mouse"]
			var acting_hand: int = a.mouse_hand if a.desk_contact and a._current_pose=="computer_mouse" else 1
			if not focus or no_desk or (i != acting_hand and one_hand):
				arm.position = shoulder
				shift = Vector3.ZERO
		var wrist:=Vector3.ZERO
		if focus and a.desk_contact and (a._current_pose=="computer_type" or (i==a.mouse_hand and a._current_pose=="computer_mouse")):
			var weight:=smoothstep(.12,.75,a._anim_time-a._counter_started)
			wrist=(arm.to_local(a.tool_targets[i])-Vector3(side*.025,-.259,0)).limit_length(.26)*weight
		elif focus and a._current_pose=="inspect_low" and is_instance_valid(a.fitting):
			if i==1:
				var t:float=a._anim_time-a._counter_started
				var weight:=smoothstep(.15,1.2,t)*(1.-smoothstep(3.65,4.8,t))
				wrist=(arm.to_local(a.fitting_target)-Vector3(side*.025,-.259,0)).limit_length(.28)*weight
		elif focus and a._linen and a._current_pose=="inspect_low" and is_instance_valid(a._tray):
			var elapsed:float=a._anim_time-a._counter_started
			var blend:=smoothstep(0.2,1.3,elapsed)*(1.0-smoothstep(3.85,4.85,elapsed))
			var hand:=Vector3(side*0.025,-0.259,0)
			wrist=(arm.to_local(a.drawer_grip(i==1))-hand).limit_length(0.28)*blend
		sleeves[i].set_bone_pose_position(0,shift)
		sleeves[i].set_bone_pose_position(1,pivot-shift+wrist)


func _free_pose(a, t: float, follow: float) -> void:
	var speed := _pace
	var slow := 1.0-speed
	var breath := sin(t*2.28+0.18*sin(t*0.96))
	var sway := sin(t*1.28+0.3)
	var swing := sin(_phase*TAU)
	var transfer := cos(_phase*TAU)
	var stretch := 0.0
	var shy := 0.0
	var bounce := 0.0
	var quiet := slow
	if a._current_pose == "idle":
		var p := clampf(a._idle_sub_elapsed/maxf(0.5,a._idle_sub_duration),0,1)
		var env := smoothstep(0,0.16,p)*(1.0-smoothstep(0.84,1,p))
		if a._idle_sub_action == "hands_clasp_shy":
			shy = env
		if a._idle_sub_action == "stretch_yawn":
			stretch = pow(maxf(0,sin(p*PI)),1.3)
		if a._idle_sub_action == "happy_hum_bounce":
			bounce = env
		if a._idle_sub_action != "breathe_sway":
			quiet *= 1.0-0.82*env
	var root: Node3D = a._body_root
	var lean := root.rotation
	root.rotation = Vector3(0,lean.y,0)
	var weight := slow*(0.008+0.018*sway-0.012*shy)-speed*0.023*transfer
	var shift := Vector3(weight,slow*(0.009*breath+0.019*stretch),0)
	var feet := [Vector3(0.045,SHOE,0).lerp(_step(_phase),speed),
			Vector3(-0.023,SHOE,0).lerp(_step(_phase+0.5),speed)]
	var h := 0.405-0.009*shy-0.020*bounce*pow(cos(t*5.2),2.0)-0.019*speed
	for foot: Vector3 in feet:
		var reach := THIGH+SHIN-0.003
		h = minf(h,foot.y+sqrt(maxf(0.0,reach*reach-foot.x*foot.x)))
	root.position.y = h-HIP
	for i in 2:
		var hip: Node3D = a._left_leg if i==0 else a._right_leg
		var side := float(2*i-1)
		var yaw := side*(0.125*slow+0.028*speed)-lean.y
		_leg(hip,i,feet[i],h,yaw,weight*0.56)
	# The chest and shoulder line turn against the leading hip. Breathing
	# raises the sternum; body weight stays on the floor throughout.
	_bodice = Vector3(lean.x+0.024+0.019*breath+0.082*speed+0.047*shy,
			slow*(-0.092+0.071*sway)-0.145*swing*speed+0.46*_turn,
			lean.z*0.82-weight*0.96-0.11*_turn)
	var chest := Basis.from_euler(_bodice)
	a._torso.position += shift
	var arms := [a._left_arm,a._right_arm]
	for i in 2:
		var arm: Node3D = arms[i]
		var side := float(2*i-1)
		var leading := side*swing
		var mount := Vector3(side*(0.207-0.023*shy),0.793+side*0.011*slow,0.006+0.034*shy)
		arm.position = PIVOT + chest*(mount-PIVOT)+shift
		var elbow := Vector3(-0.38-0.073*side-0.052*breath,0,-side*0.21)
		var rest := arm.rotation
		rest.x += (0.124+0.041*side+0.02*breath)*quiet
		rest.z += side*(0.31 if a._linen else 0.135)*quiet
		rest.y = -side*0.07
		if i == 0:
			# A relaxed asymmetric stance. Let one wrist drift a little
			# forward while the opposite elbow hangs under the shoulder.
			var fold := quiet*(0.5+0.5*sin(1.28*t-0.32))
			rest.x -= (0.39 if a._linen else 0.22)*fold
			rest.z += 0.058*fold
			elbow.x -= 0.55*fold
			elbow.z += 0.35*fold
		if shy>0:
			rest.z += -side*0.122*shy
			elbow = elbow.lerp(Vector3(-0.32,side*0.16,-side*1.13),shy)
		if stretch>0:
			rest.z += side*0.18*stretch
			elbow = elbow.lerp(Vector3(-0.39,0,-side*0.35),stretch)
		var stride := Vector3(0.14+0.52*leading,0.05*side,side*0.18)
		rest = rest.lerp(stride,speed)
		rest += _bodice*0.66
		elbow = elbow.lerp(Vector3(-0.72+0.21*leading,0.0,-side*0.19),speed)
		_arm_angles[i] = elbow
		# Authored pitches pass vertical when stretching. Interpolate the
		# unwrapped angles so a raised arm cannot flip to the opposite elbow.
		if _was_free:
			rest = _previous_arms[i].lerp(rest,minf(1.0,follow*1.44))
		arm.rotation = rest
		_previous_arms[i] = rest
	var head: Node3D = a._head_pivot
	head.position = PIVOT + chest*(HEAD-PIVOT)+shift+Vector3(0,0.006*breath,0.013)
	head.rotation += Vector3(-0.033*quiet+0.022*breath+0.026*speed,
			0.10*slow*sin(t*0.91-0.24)*quiet+_turn*0.93+0.029*swing*speed,
			(0.022+0.032*sway)*quiet*slow+0.04*transfer*speed-0.09*_turn)
	if _was_free:
		head.quaternion = _previous_head.slerp(head.quaternion,minf(1.0,follow*1.66))
	_previous_head = head.quaternion
	var hem_goal := Vector3(0.015*breath-0.11*speed-0.065*shy,
			0.16*speed*swing-_flutter*0.21,weight*1.6+0.05*transfer*speed)
	_hem = _hem.lerp(hem_goal,follow*0.74)
	a._tail_pivot.position.x += weight
	a._tail_pivot.rotation.y += _flutter*0.9+speed*0.10*sin(_phase*TAU-0.94)
	a._tail_fin_pivot.rotation.z = -0.10*sway-0.20*_flutter
	a._hair_back_pivot.rotation.z += 0.23*_flutter-0.02*breath
	a._hair_back_pivot.rotation.x += 0.12*speed
