extends RefCounted

const Art:=preload("res://scripts/voxel/home_pieces.gd")
const Goods:=preload("soft_goods.gd")
const ANCHORS:={"lounge_sofa":"pendant","washbasin":"bath","linen_rack":"rack"}
const LABELS:={
	"rack_open":"展开晾晒架","rack_fold":"合起晾晒架","rack_fit":"装上晾衣杆","rack_store":"收好晾衣杆",
	"rack_hang":"夹好晾晒布","rack_take":"把布收进布篮",
	"bath_insert":"装好足浴内胆","bath_remove":"取下足浴内胆","bath_fill":"往足浴盆添水",
	"bath_empty":"倒掉盆里的水","bath_soak":"坐上小凳泡泡脚",
	"pendant_on":"点亮六边吊灯","pendant_off":"关掉六边吊灯","pendant_panel":"调整拼色灯片"}
const NAMES:={"pendant":"拼色六边吊灯","bath":"足浴盆与小凳","rack":"折叠晾晒架与布篮"}


static func initial(kind:String) -> Dictionary:
	match kind:
		"rack": return {"folded":false,"bars":[true,true,true],"linen":[1,2]}
		"bath": return {"insert":true,"water":false,"uses":0}
		"pendant": return {"lit":false,"panels":["海沫","琥珀","海沫","奶白"]}
	return {}


static func _whole(n) -> bool:
	return typeof(n) in [TYPE_INT,TYPE_FLOAT] and n==int(n)


static func _rack_valid(s:Dictionary) -> bool:
	if s.size()!=3 or not s.get("folded") is bool or not s.get("bars") is Array or not s.get("linen") is Array: return false
	if s.bars.size()!=3 or s.linen.size()!=2 or not s.bars.all(func(x):return x is bool): return false
	if s.folded and s.bars.has(true): return false
	for n in s.linen:
		if not _whole(n) or n<0 or n>3: return false
		if n and (not s.bars[int(n)-1] or s.linen.count(n)!=1): return false
	return true


static func valid(kind:String,s:Dictionary) -> bool:
	match kind:
		"rack": return _rack_valid(s)
		"bath":
			return s.size()==3 and s.get("insert") is bool and s.get("water") is bool and (not s.water or s.insert) \
				and _whole(s.get("uses")) and s.uses>=0
		"pendant":
			return s.size()==2 and s.get("lit") is bool and s.get("panels") is Array and s.panels.size()==4 and s.panels.all(func(t):return Art.COLORS.has(t))
	return false


static func loadable(data) -> bool:
	if not data is Dictionary: return false
	for row in data.values():
		if not row is Dictionary or not row.get("state") is Dictionary or not row.get("kind") is String or not valid(row.kind,row.state): return false
	return true


static func state(data:Dictionary,f:Dictionary) -> Dictionary:
	var row:Dictionary=data.get(f.uid,{})
	if row.is_empty(): return initial(f.extra)
	if row.kind!=f.extra: return {}
	return row.state.duplicate(true)


static func choices(kind:String,s:Dictionary) -> Array:
	var out:=[]
	match kind:
		"rack":
			if s.folded: return [{"op":"rack_open"}]
			if not s.bars.has(true): out.append({"op":"rack_fold"})
			for i in 3:
				var idx:int=s.linen.find(i+1)
				if idx>=0:
					out.append({"op":"rack_take","slot":i+1,"kind":Art.LINEN[idx]})
					continue
				out.append({"op":"rack_store" if s.bars[i] else "rack_fit","slot":i+1})
				if s.bars[i]:
					for j in 2:
						if not s.linen[j]: out.append({"op":"rack_hang","slot":i+1,"kind":Art.LINEN[j]})
		"bath":
			if s.water: return [{"op":"bath_empty"},{"op":"bath_soak"}]
			if s.insert: return [{"op":"bath_fill"},{"op":"bath_remove"}]
			return [{"op":"bath_insert"}]
		"pendant":
			out.append({"op":"pendant_off" if s.lit else "pendant_on"})
			for i in 4:
				for color in Art.COLORS:
					if color!=s.panels[i]: out.append({"op":"pendant_panel","slot":i+1,"color":color})
	return out


static func view(data:Dictionary,places:Dictionary) -> Dictionary:
	var result:={}
	for f in places.values():
		if not f.has("extra"): continue
		var s:=state(data,f)
		if not s.is_empty(): result[f.uid]={"name":NAMES[f.extra],"state":s,"actions":choices(f.extra,s)}
	return result


static func change(next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	if not f.has("extra") or not o.get("op") is String: return false
	var data:Dictionary=next.get("pieces",{})
	var s:=state(data,f)
	if s.is_empty(): return false
	var valid_order:=false
	for choice in choices(f.extra,s):
		if choice.op!=o.op: continue
		if choice.has("slot") and (typeof(o.get("slot")) not in [TYPE_INT,TYPE_FLOAT] or o.slot!=choice.slot): continue
		if choice.has("kind") and o.get("kind")!=choice.kind: continue
		if choice.has("color") and o.get("color")!=choice.color: continue
		valid_order=true
		break
	if not valid_order: return false
	match o.op:
		"rack_open","rack_fold": s.folded=o.op=="rack_fold"
		"rack_fit","rack_store": s.bars[int(o.slot)-1]=o.op=="rack_fit"
		"rack_hang","rack_take": s.linen[Art.LINEN.find(o.kind)]=int(o.slot) if o.op=="rack_hang" else 0
		"bath_insert","bath_remove": s.insert=o.op=="bath_insert"
		"bath_fill","bath_empty": s.water=o.op=="bath_fill"
		"bath_soak": s.uses+=1
		"pendant_on","pendant_off": s.lit=o.op=="pendant_on"
		"pendant_panel": s.panels[int(o.slot)-1]=o.color
		_: return false
	if not valid(f.extra,s): return false
	data[f.uid]={"kind":f.extra,"state":s}
	next.pieces=data
	return true


static func build(parent:Node3D,kind:String,s:Dictionary) -> Node3D:
	var node:=Art.group(parent,"HomePiece",Vector3.ZERO)
	match kind:
		"rack": Art.rack(node,s)
		"bath": Art.bath(node,s)
		"pendant": Art.pendant(node,s)
	return node


static func sync(home,data:Dictionary,places:Dictionary) -> void:
	for f in places.values():
		if not f.has("extra"): continue
		var s:=state(data,f)
		if s.is_empty(): continue
		for base in Goods._nodes(home,f):
			var node:Node3D=base.get_node_or_null("HomePiece")
			if node and node.get_meta("state")!=s:
				node.free()
				node=null
			if not node:
				node=build(base,f.extra,s)
				node.set_meta("state",s)
				node.set_meta("uid",f.uid)
			if f.extra=="pendant":
				var shade:Node3D=node.get_node("Shade")
				var camera:Camera3D=home._camera
				var actor:Vector3=home.character.global_position+Vector3.UP*.94
				var facing:=camera.global_basis.z
				var offset:=shade.global_position-actor
				var obscured:=offset.dot(facing)>0 and offset.slide(facing).length()<.81
				for child in shade.get_children():
					if child is not Light3D: child.visible=not obscured


static func animate(a,elapsed:float,delta:float) -> void:
	var room=a._interact_room
	if not room: return
	var base:=preload("exhibit_room.gd")._base(room._item_nodes.get(a._interact_item_id))
	if not base: return
	var node:=base.get_node_or_null("HomePiece")
	if not node: return
	var reach:=smoothstep(.1,1.35,elapsed)*(1.-smoothstep(3.5,4.8,elapsed))
	var point:Vector3=node.get_node("Grip").global_position
	var op:String=a.facility_op
	if op.begins_with("rack_"):
		var slot:int=int(a.piece_order.get("slot",1))
		var handle:=Art.bar_position(slot-1) if op not in ["rack_open","rack_fold"] else Vector3(.5,1.115,.61)
		var lift:=smoothstep(1.32,2.94,elapsed)
		if op in ["rack_store","rack_take"]: lift=1.-lift
		if op in ["rack_open","rack_fold"]: lift=1.
		var grip:=Vector3(.5,.22,.93).lerp(handle,lift)
		a._step_body_for_contact(a.global_position.lerp(node.to_global(grip),reach),.389,-.29*(1.-lift)*reach,delta)
		a._head_pivot.rotation.x=(.42-.56*lift)*reach
		var span:=.12 if a.piece_order.has("kind") else .27
		if reach>.1:
			a._aim_arm_at_world(a._left_arm,node.to_global(grip+Vector3.RIGHT*span))
			a.fitting=node
			a.fitting_target=node.to_global(grip+Vector3.LEFT*span)
			a._aim_arm_at_world(a._right_arm,a.fitting_target)
		if elapsed>2.95 and reach>.85 and _near(a,node.to_global(grip),.48): a.facility_contact=true
		return
	if op=="bath_soak":
		a.bath_stool=node.get_node("Stool")
		a.bath_stool.position=Art.STORED.lerp(Art.SEAT,reach)
		var seat:Vector3=node.to_global(Art.SEAT)
		a._step_body_for_contact(a.global_position.lerp(node.to_global(Art.SEAT+Vector3.FORWARD*.055),reach),0,-.146*reach,delta)
		a._head_pivot.rotation.x=(.18+.05*sin(elapsed*3))*reach
		if a.bath_feet.is_empty():
			for leg in [a._left_leg,a._right_leg]:
				if leg.has_node("Limb"): a.bath_feet.append(Art.soaking_foot(leg))
		for i in 2:
			var leg:Node3D=a._left_leg if i==0 else a._right_leg
			leg.rotation.x=(-1.42+.045*sin(elapsed*5+i*PI))*reach
			if i<a.bath_feet.size():
				var limb:Node3D=a.bath_feet[i]
				limb.visible=reach>.43
				leg.get_node("Limb").visible=not limb.visible
				limb.get_node("Knee").rotation.x=.98*reach
				limb.get_node("Knee/Foot").rotation.x=-leg.rotation.x-.98*reach
		a._left_arm.rotation=Vector3(-.65,.16,.19)*reach
		a._right_arm.rotation=Vector3(-.65,-.16,-.19)*reach
		if elapsed>2.55 and reach>.9 and _near(a,seat,.13): a.facility_contact=true
		return
	var bath:=op.begins_with("bath_")
	a._head_pivot.rotation.x=(.43 if bath else -.26)*reach
	a._step_body_for_contact(a.global_position.lerp(point,reach),.29,(-.31 if bath else -.04)*reach,delta)
	if reach>.1:
		var target:=point+Vector3.DOWN*(.057*reach*sin(PI*smoothstep(1.4,3.2,elapsed)))
		a.fitting=node.get_node("Grip")
		a.fitting_target=target
		a._aim_arm_at_world(a._right_arm,target)
		if bath: a._aim_arm_at_world(a._left_arm,target+node.global_basis.x*.12)
		elif op=="pendant_panel": a._left_arm.rotation.x=-1.22*reach
	if elapsed>2.55 and reach>.85 and _near(a,point,.48): a.facility_contact=true


static func _near(a,at:Vector3,radius:float) -> bool:
	var offset:Vector3=a._body_root.global_position-at
	return Vector2(offset.x,offset.z).length()<radius
