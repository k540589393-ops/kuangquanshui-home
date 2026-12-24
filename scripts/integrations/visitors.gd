extends RefCounted

const LABELS := {"greet_guest":"在玄关打招呼","admit_guest":"请进玄关","offer_water":"端来清水",
	"see_off":"在门口道别","take_parcel":"签收明信片包裹"}
const GUESTS := ["橘猫","邮差","邻居"]
const PRINTS := {"春":"樱花渡口","夏":"海风灯塔","秋":"枫叶小径","冬":"初雪车站"}


# Only the current hour exists. No spawn, notifications or writes on a clock tick.
static func view(home,s:Dictionary,w:Dictionary,now:int) -> Dictionary:
	if not home._can_view_need_panel(true) or home.resident_screen.closed or home.company.mode!="available" \
			or home.objects.quiet() or home.autonomy.is_silent() or home.character._current_pose in ["sleep","shower"] \
			or home.room_builder.active_room_id in ["bathroom","bedroom"] or home.doorstep.active() \
			or home.character.desktop_display!=null or not is_instance_valid(home._house.shell.entry): return {}
	var ledger:Dictionary=s.get("visitors",{})
	var result:={"relations":ledger.get("relations",{}).duplicate(true),"cards":ledger.get("cards",{}).duplicate(true)}
	var slot: int=[9,14,18].find(w.hour)
	if slot<0: return result
	var who:String=GUESTS[(w.day.hash()+slot)%3]
	var token:="%s-%02d" % [w.day,w.hour]
	var last:Dictionary=ledger.get("last",{})
	if not last.is_empty():
		if token<last.id or now<last.at: return result
		if token==last.id:
			if last.closed or now-last.at>=1800: return result
			result.guest=last.duplicate()
			return result
		if now-last.at<10800: return result
	result.guest={"id":token,"name":who,"greeted":false,"inside":false,"served":false,"closed":false,"at":now}
	return result


static func change(home,s:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	# The entrance is a structural anchor. Only a greeting point in its own hall can serve it.
	if f.role!="gallery" or f.room_id!="gallery": return false
	var w:Dictionary=home.home_clock.current_sky()
	var visible:=view(home,s,w,int(Time.get_unix_time_from_system()))
	var g:Dictionary=visible.get("guest",{})
	if g.is_empty() or o.get("token")!=g.id: return false
	var rel:Dictionary=visible.relations.get(g.name,{"visits":0,"hosted":0})
	match o.op:
		"greet_guest":
			if g.greeted: return false
			g.greeted=true
			rel.visits+=1
		"admit_guest":
			if not g.greeted or g.inside or g.name=="邮差" or o.get("share")!=true: return false
			g.inside=true
		"offer_water":
			if not g.inside or g.served: return false
			g.served=true
			rel.hosted+=1
		"take_parcel":
			if g.name!="邮差" or visible.cards.has(g.id): return false
			visible.cards[g.id]=PRINTS[w.season]
			g.closed=true
		"see_off": g.closed=true
		_: return false
	visible.relations[g.name]=rel
	s.visitors={"last":g,"relations":visible.relations,"cards":visible.cards}
	return true


static func model(g:Dictionary) -> Node3D:
	var v:=VoxelMeshBuilder.new(.055)
	var ink:=Color("#423655")
	var cream:=Color("#fff0d7")
	var post:bool=g.name=="邮差"
	if not g.inside:
		# A wooden stoop under the visitor, outside the walkable grid.
		v.fill_box(-8,-4,-6,8,-2,8,Color("#935842"))
		v.fill_box(-8,-1,-6,8,-1,8,Color("#d7a16f"))
		v.fill_box(-6,-1,-5,6,-1,6,Color("#397e83"))
		v.fill_box(-6,-1,-4,6,-1,-4,cream)
		v.fill_box(-6,-1,5,6,-1,5,cream)
	if g.name=="橘猫":
		var fur:=Color("#ef9e50")
		v.fill_box(-2,0,-2,2,5,2,fur)
		v.fill_box(-3,5,-2,3,9,2,fur)
		v.fill_box(-1,1,2,1,6,2,cream)
		for i in [-1,1]:
			v.fill_box(i*3,10,0,i*2,11,1,fur)
			v.set_voxel(i*2,7,2,ink)
			v.fill_box(i*2,0,2,i*2,0,3,cream)
		v.fill_box(3,1,-2,5,2,-1,fur)
		v.fill_box(5,2,-2,5,5,-1,fur)
	else:
		var coat:=Color("#40768d" if post else "#db7868")
		for i in [-1,1]:
			v.fill_box(i,0,-1,i*2,4,1,ink)
			v.fill_box(i*4,5,-1,i*4,10,1,coat)
			v.fill_box(i*4,4,0,i*4,5,1,cream)
		v.fill_box(-3,4,-2,3,11,2,coat)
		v.fill_box(-4,12,-3,4,19,3,ink)
		v.fill_box(-3,12,3,3,16,3,cream)
		for i in [-1,1]: v.fill_box(i*2,14,3,i*2,15,3,ink)
		v.fill_box(-4,18,-3,4,20,4,coat)
		v.fill_box(-5,18,2,5,18,5,coat)
		v.fill_box(-2,10,3,2,11,3,Color("#f3c86b"))
		v.fill_box(-4,10,-3,4,11,-3,Color("#f3c86b"))
		v.fill_box(2,7,-3,3,10,-3,Color("#f3c86b"))
		v.fill_box(-1,18,5,1,19,5,cream)
		for i in [-1,1]: v.set_voxel(i*3,13,3,Color("#ed9789"))
		if post:
			v.fill_box(-3,6,3,3,9,6,Color("#c88a58"))
			v.fill_box(0,6,6,0,9,6,cream)
	if g.served:
		v.fill_box(-2,0,5,2,1,8,cream)
		v.fill_box(-1,2,6,1,2,7,Color("#83c9ec"))
	return v.build_mesh_node("Caller")


static func sync(home,s:Dictionary) -> void:
	var parent:Node3D=home._house.shell
	var old:=parent.get_node_or_null("Caller")
	var entry=home._house.shell.entry
	if not is_instance_valid(entry) or not entry.is_inside_tree():
		if old:
			parent.remove_child(old)
			old.queue_free()
		return
	var g:Dictionary=view(home,s,home.home_clock.sky,int(Time.get_unix_time_from_system())).get("guest",{})
	var stamp:="" if g.is_empty() else str(g.id,g.inside,g.served)
	if old and old.get_meta("stamp")==stamp:
		old.position=parent.to_local(entry.to_global(Vector3(.48,-1.16,.38 if g.inside else -.76)))
		return
	if old:
		parent.remove_child(old)
		old.queue_free()
	if g.is_empty(): return
	var node:=model(g)
	parent.add_child(node)
	node.set_meta("stamp",stamp)
	node.global_transform=entry.global_transform.translated_local(Vector3(.48,-1.16,.38 if g.inside else -.76))
	if not g.inside: node.rotate_y(-.36)
