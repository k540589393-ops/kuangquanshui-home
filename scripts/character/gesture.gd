extends RefCounted

# Transient objects belong to the character's existing cleanup path. Never
# transfer ownership or modify a furnishing until its real operation succeeds.
const Art:=preload("res://scripts/voxel/home_pieces.gd")
const Mount:=preload("res://scripts/integrations/exhibit_room.gd")
const CLOSET:=["keep_look","wear_look","drop_look"]
const LINEN:=["take_linen","return_linen","hang_linen"]


static func prop(a,kind:String) -> Node3D:
	if is_instance_valid(a._tray): return a._tray
	var node:=Art.group(a._interact_room,"HandProp",Vector3.ZERO)
	a._tray=node
	match kind:
		"cup":
			Art.box(node,Vector3.ZERO,Vector3(.146,.165,.139),Art.CREAM)
			Art.box(node,Vector3.UP*.083,Vector3(.128,.01,.12),Art.SKY)
			Art.box(node,Vector3.RIGHT*.081,Vector3(.033,.075,.05),Art.JADE)
		"parcel","gift":
			Art.box(node,Vector3.ZERO,Vector3(.262,.165,.2),Art.HONEY if kind=="parcel" else Art.MINT)
			Art.box(node,Vector3.UP*.072,Vector3(.28,.046,.216),Art.MAPLE if kind=="parcel" else Art.JADE)
			Art.box(node,Vector3.ZERO,Vector3(.049,.199,.22),Art.CREAM,"Ribbon")
		"note","cutout","palette":
			Art.box(node,Vector3.ZERO,Vector3(.243,.019,.166),Art.HONEY if kind=="palette" else Art.CREAM)
			for i in 3:
				Art.box(node,Vector3(.069*(i-1),.014,0),Vector3(.047 if kind=="palette" else .015,.013,.056 if kind=="palette" else .104),[Art.SKY,Art.JADE,Art.MAPLE][i])
			if kind=="cutout":
				Art.box(node,Vector3.UP*.05,Vector3(.133,.09,.06),Art.MINT)
				for x:float in [-.036,.036]:
					Art.box(node,Vector3(x,.068,-.032),Vector3.ONE*.016,Art.OAK)
		"coin":
			Art.box(node,Vector3.ZERO,Vector3(.115,.092,.038),Art.HONEY)
			Art.box(node,Vector3.ZERO,Vector3(.087,.117,.038),Art.HONEY)
			Art.box(node,Vector3.ZERO,Vector3(.04,.047,.043),Art.CREAM)
		"valve":
			Art.box(node,Vector3.ZERO,Vector3(.035,.15,.04),Art.HONEY)
			Art.box(node,Vector3.UP*.068,Vector3(.165,.045,.051),Art.JADE)
		"vessel":
			Art.box(node,Vector3.ZERO,Vector3(.28,.12,.225),Art.CREAM)
			Art.box(node,Vector3.UP*.065,Vector3(.32,.03,.269),Art.MINT)
			Art.box(node,Vector3.UP*.08,Vector3(.27,.013,.22),Art.OAK)
		"tab":
			Art.box(node,Vector3.ZERO,Vector3(.061,.018,.129),Art.JADE)
			Art.box(node,Vector3.FORWARD*.056,Vector3(.062,.02,.028),Art.HONEY)
		"cloth":
			Art.box(node,Vector3.ZERO,Vector3(.309,.16,.037),Art.CREAM)
			for y:float in [-.05,.045]:
				Art.box(node,Vector3.UP*y,Vector3(.31,.019,.041),Art.MINT)
		"hanger":
			Art.beam(node,Vector3(-.18,0,0),Vector3.UP*.079,.024,Art.HONEY)
			Art.beam(node,Vector3(.18,0,0),Vector3.UP*.079,.024,Art.HONEY)
			Art.box(node,Vector3.UP*.12,Vector3(.019,.088,.019),Art.OAK)
			Art.box(node,Vector3.DOWN*.096,Vector3(.277,.186,.043),"#b7aada")
			Art.box(node,Vector3.DOWN*.17,Vector3(.283,.028,.05),Art.CREAM)
	return node


static func reach(a,point:Vector3,blend:float,delta:float,both:=false,span:=.125) -> void:
	var dir:Vector3=a.global_basis.x.normalized()
	var surface:Vector3=a.global_position.lerp(point,blend)
	var low:=clampf(.7-(point.y-a.global_position.y),0.,.26)
	a._step_body_for_contact(surface,.34,-low*blend,delta)
	a._head_pivot.rotation.x=clampf(.82-(point.y-a.global_position.y),-.28,.41)*blend
	if blend<.02: return
	a.fitting=a._interact_room
	a.fitting_target=point+dir*(span if both else 0.)
	a._aim_arm_at_world(a._right_arm,a.fitting_target)
	a._right_arm.rotation*=blend
	if both:
		a._aim_arm_at_world(a._left_arm,point-dir*span)
		a._left_arm.rotation*=blend


static func dressing(a,t:float,delta:float) -> void:
	if not a._interact_room: return
	var op:String=a.facility_op
	var wrapper:Node3D=a._interact_room._item_nodes.get(a._interact_item_id)
	if not wrapper: return
	var base:=Mount._base(wrapper)
	var enter:=smoothstep(.08,1.22,t)*(1.-smoothstep(3.54,4.87,t))
	var sweep:=smoothstep(1.26,3.1,t)
	var point:Vector3
	if op in ["bed_light","quiet_card"]:
		var lamp:=wrapper.get_node_or_null("BedsideLamp")
		if not lamp: return
		var pull:=sin(PI*sweep)
		point=lamp.to_global(Vector3(1.91,1.15-.071*pull,.42) if op=="bed_light" else Vector3(2.03,.74,.21+pull*.22))
		reach(a,point,enter,delta)
		if op=="quiet_card": a._right_arm.rotation.z+=.33*pull
	else:
		var linen:=op in LINEN
		var tool:=prop(a,"cloth" if linen else "hanger")
		var hand:Vector3=a.to_global(Vector3(0,.67,.287))
		var handle:=base.to_global(Vector3(.5,1.23 if op=="hang_linen" else .85,.77) if linen else Vector3(.82,1.05,.962))
		var out:=sweep
		if op in ["take_linen","wear_look"]: out=1.-sweep
		if op=="drop_look": out=1.-absf(sweep-.5)*2.
		point=hand.lerp(handle,out)+Vector3.UP*.115*sin(PI*sweep)
		tool.global_transform=Transform3D(a.global_basis.orthonormalized(),point)
		tool.visible=enter>.28
		tool.scale=Vector3.ONE*maxf(.02,enter)
		reach(a,point,enter,delta,true)
		if op=="wear_look": a._head_pivot.rotation.x+=.19*sweep*enter
	var offset:Vector3=a._body_root.global_position-point
	if t>2.85 and enter>.87 and Vector2(offset.x,offset.z).length()<.62:
		a.facility_contact=true


static func offering(a,t:float,delta:float) -> void:
	var op:String=a.facility_op
	var blend:=smoothstep(0.,1.,t)*(1.-smoothstep(3.8,4.9,t))
	var slide:=smoothstep(1.08,3.38,t)
	if op=="gift_decline":
		a._head_pivot.rotation.y=.28*sin(t*4.6)*blend
		a._right_arm.rotation=Vector3(-1.24,.08,-.6)*blend
		if t>2.75 and blend>.9: a.facility_contact=true
		return
	var cup:=op=="offer_water"
	var parcel:=op=="take_parcel"
	var kind:="cup" if cup else ("parcel" if parcel else "gift")
	var box:=prop(a,kind)
	var moving:=1.-slide if op in ["gift_cancel","gift_accept","take_parcel"] else slide
	var fold:=op in ["gift_craft","gift_wrap"]
	if fold: moving=.38
	var arc:=sin(slide*PI)
	var height:=.61+.095*arc if not fold else .62
	var point:Vector3=a.to_global(Vector3(0,height-.07,.4+.29*moving))
	box.visible=blend>.13
	box.global_transform=Transform3D(a.global_basis.orthonormalized(),point)
	box.scale=Vector3.ONE*maxf(.02,blend)
	if op=="gift_craft": box.scale.y*=.15+.85*slide
	if kind=="gift": box.get_node("Ribbon").visible=op!="gift_craft" and (op!="gift_wrap" or slide>.62)
	reach(a,point,blend,delta,true,.09 if cup else .14)
	if fold:
		a._left_arm.rotation.z+=arc*.32
		a._right_arm.rotation.z-=arc*.32
		box.rotation.y+=slide*PI*.5
	if t>3.12 and blend>.88 and box.visible: a.facility_contact=true


static func reading(a,t:float,hold:float,turn:float) -> void:
	var op:String=a.facility_op
	if not a._interact_room: return
	var arc:=sin(turn*PI)
	if op in ["open_book","shelve","lower_book","pair_books","book_cover","recipe_cover","uncover_book","uncover_recipe"]:
		var lift:=turn if op in ["shelve","book_cover","recipe_cover"] else 1.-turn
		a._left_arm.rotation.x-=.68*lift*hold
		a._right_arm.rotation.x-=.53*lift*hold
		a._head_pivot.rotation.x-=.33*lift*hold
		a._book_prop.rotation.x-=.64*lift*hold
	elif op in ["clip_page","resume_book","pick_color","jot","list_missing","cancel_list","browse_mail","take_letter","read_tray","file_recipe","collect_recipe"]:
		var tab:=op in ["clip_page","resume_book","pick_color"]
		var note:=prop(a,"tab" if tab else "note")
		var travel:=turn if op in ["clip_page","file_recipe"] else 1.-turn
		if op in ["jot","list_missing","cancel_list","read_tray","browse_mail"]: travel=.72
		var seat:Vector3=a._body_root.to_global(Vector3(.035,.62,.495))
		var wrist:Vector3=a.to_global(Vector3(.205,.727,.39))
		note.global_transform=Transform3D(a._book_prop.global_basis.orthonormalized(),wrist.lerp(seat,travel)+Vector3.UP*.055*arc)
		note.scale=Vector3.ONE*maxf(.01,hold)
		note.visible=hold>.23
		a._aim_arm_at_world(a._right_arm,note.global_position)
		a._right_arm.rotation*=hold
		if op in ["jot","list_missing","cancel_list"]:
			a._quill_prop.visible=hold>.25
			a._right_arm.rotation.z+=.23*arc*sin(t*39.)
		a._head_pivot.rotation.y=.24*(1.-travel)*hold
	elif op in ["join_page","seat_read","turn_page"]:
		a._head_pivot.rotation.y=hold*(.18*sin(t*TAU*2.)+.1*arc)
		a._head_pivot.rotation.x+=.06*arc


static func art(a,elapsed:float,blend:float,delta:float) -> void:
	var op:String=a.facility_op
	var paper:=op.ends_with("_friend")
	var palette:=op in ["test_ink","keep_palette","compare_ink"]
	var sample:=prop(a,"cutout" if paper else ("palette" if palette else "note"))
	var part:=smoothstep(1.1,3.1,elapsed)
	var lift:=sin(part*PI)
	if op in ["pause_friend","retire_friend","home_friend","keep_palette"]: part=1.-part
	var point:=Vector3(0,.56+.14*part,.445)
	if palette: point=Vector3(-.064,.54+.035*lift,.465)
	if op in ["desktop_friend","home_friend","reply_art"]: point.z+=.24*part
	if op=="retire_friend": point.y-=.15*(1.-part)
	if op=="wake_friend": point.y+=.052*lift*sin(elapsed*7.)
	sample.global_transform=Transform3D(a.global_basis.orthonormalized(),a.to_global(point))
	sample.rotation.x=.37*blend
	sample.visible=blend>.17
	sample.scale=Vector3.ONE*maxf(.01,blend)
	if op=="make_friend": sample.scale.y*=.17+.83*part
	reach(a,sample.global_position,blend,delta,true,.102)
	if palette:
		a._right_arm.rotation.z+=.26*blend*sin(6.*elapsed)
		a._head_pivot.rotation.y=.24*sin(elapsed*4.)*blend if op=="compare_ink" else .13*blend
	if paper or op=="keep_palette": a._brush_prop.hide()
	if op=="make_friend": a._right_arm.rotation.x+=.13*sin(13.*elapsed)*lift
	if op=="reply_art": a._right_arm.rotation.z+=.14*sin(9.*elapsed)*lift


static func counter(a,t:float,delta:float,enter:float) -> void:
	var op:String=a.facility_op
	var slide:=smoothstep(1.22,3.36,t)
	var arc:=sin(PI*slide)
	var coin:=op in ["shop_save","shop_take","shop_claim","shop_buy"]
	var vessel:=op in ["shelve_bowl","fetch_bowl"]
	var writing:=op in ["shop_note","shop_cross","craft"]
	var kind:="coin" if coin else ("vessel" if vessel else "note")
	if op in ["shop_display","shop_store","show"]: kind="parcel"
	if op=="resize": kind="tab"
	var held:=prop(a,kind)
	var out:=1.-slide if op in ["shop_take","shop_claim","shop_accept","shop_store","fetch_bowl"] else slide
	if writing or op=="resize": out=.53
	var target:Vector3=a._interact_room.get_item_world_center(a._interact_item_id)
	var direction:Vector3=((target-a.global_position)*Vector3(1,0,1)).limit_length(.82)
	var point:Vector3=a.global_position.lerp(a.global_position+direction,.47+.53*out)
	point.y+=.61+.099*arc
	if op=="resize": point+=a.global_basis.x.normalized()*(slide-.5)*.35
	held.global_transform=Transform3D(a.global_basis.orthonormalized(),point)
	held.visible=enter>.16
	held.scale=Vector3.ONE*maxf(.012,enter)
	if coin: held.rotation.y+=arc*PI
	if op=="craft": held.scale.x*=.44+.56*slide
	reach(a,point,enter,delta,not coin and op!="resize",.13)
	if writing:
		a._right_arm.rotation.z+=(.35*(slide-.5) if op=="shop_cross" else .18*sin(10.*t))*enter
		a._quill_prop.visible=op!="craft" and enter>.3
	if t>3.15 and enter>.85 and held.visible: a.facility_contact=true


static func irrigate(a,t:float,delta:float,enter:float) -> void:
	var op:String=a.facility_op
	var item:Node3D=a._interact_room._item_nodes.get(a._interact_item_id)
	if not item: return
	var pot:=item.get_node_or_null("SeedPot")
	var valve:Vector3=pot.to_global(Vector3(-8,11,5)/24.) if pot else item.to_global(Vector3(0,.54,.12))
	var part:=smoothstep(1.,3.3,t)
	var arc:=sin(PI*part)
	var point:=valve
	var inspect:=op=="verify_drip"
	if op=="fill_drip":
		point+=Vector3.UP*.55
		var cup:=prop(a,"cup")
		cup.global_transform=Transform3D(a.global_basis.orthonormalized(),point+a.global_basis.x.normalized()*.095)
		cup.rotation.z+=arc*1.14
		cup.visible=enter>.2
	elif op in ["install_drip","remove_drip","trial_drip"]:
		var part_node:=prop(a,"valve")
		var out:=1.-part if op=="remove_drip" else part
		point=a.to_global(Vector3(.13,.68,.32)).lerp(valve,out)+Vector3.UP*.144*arc
		part_node.global_transform=Transform3D(a.global_basis.orthonormalized(),point)
		part_node.visible=enter>.19
	elif inspect:
		point+=Vector3.UP*.18
	reach(a,point,enter,delta,op in ["install_drip","repair_drip","remove_drip"],.067)
	if inspect:
		a._head_pivot.rotation.z=.29*arc
		a._right_arm.rotation*=.45
	elif op=="repair_drip":
		a._right_arm.rotation.z+=.25*sin(11.*t)*arc
	elif op in ["enable_drip","stop_drip"]:
		a._right_arm.rotation.z+=(.42 if op=="enable_drip" else -.42)*part*enter
	if t>3.1 and enter>.87: a.facility_contact=true


# The sleeve has extra follow-through. Position the spine after that pass so
# neither a page turn nor a lifted wrist puts the book through the face.
static func align_pages(a) -> void:
	var t:float=clampf((a._anim_time-a._counter_started)/5.,0.,1.)
	var slide:=smoothstep(.34,.64,t)
	var op:String=a.facility_op
	var lift:=slide if op=="shelve" else (1.-slide if op in ["open_book","lower_book"] else 0.)
	var hold:=smoothstep(0.,.2,t)*(1.-smoothstep(.84,1.,t))
	var center:=Vector3(0,.48+.077*hold+.115*lift,.39+.103*hold+.09*lift)
	var size:=1.33*maxf(.025,hold)
	if op.ends_with("books"): size*=.1
	if op in preload("res://scripts/integrations/soft_goods.gd").MAIL: size*=.68
	a._book_prop.global_transform=a._body_root.global_transform*Transform3D(Basis(Vector3.RIGHT,-.46-.13*lift).scaled(Vector3.ONE*size),center)
	if is_instance_valid(a._tray) and op in ["clip_page","resume_book","pick_color"]:
		var travel:=slide if op=="clip_page" else 1.-slide
		var destination:Vector3=a._book_prop.to_global(Vector3(.048,.063,.047))
		a._tray.global_position=a._body_root.to_global(Vector3(.19,.67,.42)).lerp(destination,travel)
		a._tray.global_basis=a._book_prop.global_basis
