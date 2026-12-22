extends RefCounted

const Art := preload("atelier.gd")
const LABELS := {"write_tag":"写一行展签","place_tag":"摆上展签","lift_tag":"收回展签","show_relief":"摆上一块浮纹","hide_relief":"收回浮纹","note_place":"记下旧位置","turn_stool":"转动矮凳","sit_stool":"坐下看鲸"}
const TILES := {"wave_v1":"浪花","leaf_v1":"新叶"}


static func empty() -> Dictionary:
	return {"drafts":{},"tags":{},"tiles":{},"past":{},"seats":{}}


static func context(state:Dictionary) -> Dictionary:
	var out:Dictionary=state.get("gallery",empty()).duplicate(true)
	out.samples=TILES
	return out


static func _whale(state:Dictionary,uid:String) -> bool:
	for obj in state.objects.values():
		if obj.at==uid: return false
	return true


static func moved(next:Dictionary,uid:String,id:String,slot:int) -> void:
	if next.has("gallery"): next.gallery.tags.erase(uid)
	next.objects[id].placed={"uid":uid,"slot":slot,"token":Art._id(),"at":Time.get_datetime_string_from_system()}


static func change(home,next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var data:Dictionary=next.get("gallery",empty())
	next.gallery=data
	var uid:String=f.uid
	var token=o.get("token")
	if o.op=="note_place":
		var id=o.get("object_id")
		if not id is String or not next.objects.has(id): return false
		var obj:Dictionary=next.objects[id]
		var old:Dictionary=obj.get("placed",{})
		if old.is_empty() or old.uid!=uid or old.token!=token or data.past.has(token): return false
		if obj.at!=uid or obj.slot!=old.slot or data.past.size()>=128: return false
		data.past[token]={"then":old.duplicate(true),"object_id":id,"former_room":f.room_id,"former_fixture":f.name}
		return true
	if o.op in ["show_relief","hide_relief"]:
		if f.role!="niche" or not token is String or not TILES.has(token): return false
		if o.op=="show_relief":
			if not data.tiles.is_empty() or not o.get("share") is bool or not o.share: return false
			data.tiles[uid]=token
		else:
			if data.tiles.get(uid)!=token: return false
			data.tiles.erase(uid)
		return true
	if f.role!="display" or not f.get("whale",false): return false
	if o.op=="turn_stool" or o.op=="sit_stool":
		return _seat(home,next,f,o)
	if not _whale(next,uid): return false
	if o.op=="write_tag":
		var line=o.get("note")
		if not line is String or line.strip_edges().is_empty() or line.length()>24 or data.drafts.size()>=48: return false
		if line.contains("\n") or line.contains("\r"): return false
		data.drafts[Art._id()]={"uid":uid,"text":line.strip_edges()}
		return true
	if not token is String or data.drafts.get(token,{}).get("uid")!=uid: return false
	if o.op=="place_tag":
		if data.tags.has(uid) or not o.get("share") is bool or not o.share: return false
		data.tags[uid]=token
		return true
	if o.op=="lift_tag" and data.tags.get(uid)==token:
		data.tags.erase(uid)
		return true
	return false

static func _base(wrapper:Node3D) -> Node3D:
	if not wrapper: return null
	var pivot:=wrapper.get_node_or_null("MeshPivot")
	return pivot.get_child(0) if pivot else wrapper.get_child(0)


static func _seat(home,next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var seats:Dictionary=next.gallery.seats
	var before:String=seats.get(f.uid,"屋内")
	var target=o.get("face")
	if o.op=="sit_stool" and before!="鲸鱼": return false
	if o.op=="turn_stool" and (target not in ["鲸鱼","屋内"] or target==before): return false
	if not _whale(next,f.uid): return false
	if not home.character._is_walking and home.character.stool_occupied: return false
	var room=home.room_builder
	if room.active_room_id==f.room_id:
		var base:=_base(room._item_nodes.get(f.item_id))
		if not base or not base.has_node("TurnSeat"): return false
		var stool:Node3D=base.get_node("TurnSeat")
		if not stool.position.is_equal_approx(AXIS) or stool.get_meta("face")!=before: return false
		if not base.get_node("WhaleStatue").visible: return false
	if o.op=="turn_stool": seats[f.uid]=target
	return true


const AXIS := Vector3(.53,0,1.19)
const YAW := 2.55

static func _stool(base:Node3D,face:String) -> void:
	var stool:=base.get_node_or_null("TurnSeat") as Node3D
	if not stool:
		var v:=VoxelMeshBuilder.new(.025)
		for j in 8:
			var n:=int(sqrt(64-j*j))
			for k in [j,-j-1]:
				v.fill_box(-n,0,k,n-1,1,k,Color("#996043"))
				v.fill_box(-n,10,k,n-1,11,k,Color("#D39045"))
				v.fill_box(-n,12,k,n-1,13,k,Color("#47A6A5"))
		v.fill_box(-2,2,-2,1,9,1,Color("#F7BA67"))
		v.fill_box(-5,14,-6,4,15,-5,Color("#307C89"))
		v.fill_box(-1,14,3,0,14,5,Color("#FFF2CB"))
		stool=v.build_mesh_node("TurnSeat")
		stool.position=AXIS
		base.add_child(stool)
	if stool.get_meta("face","")!=face:
		stool.rotation.y=YAW if face=="鲸鱼" else 0.0
		stool.set_meta("face",face)


static func _plate(base:Node3D,line:String) -> void:
	var old:=base.get_node_or_null("WhaleTag")
	if old:
		if old.get_meta("line")==line: return
		base.remove_child(old)
		old.queue_free()
	if line.is_empty(): return
	var card:=Node3D.new()
	card.name="WhaleTag"
	card.set_meta("line",line)
	var v:=VoxelMeshBuilder.new(.025)
	v.fill_box(-22,-4,0,21,3,0,Color("#965336"))
	v.fill_box(-21,-3,1,20,2,1,Color("#FFF0C2"))
	card.add_child(v.build_mesh_node("Card"))
	var text:=Label3D.new()
	text.text=line
	text.modulate=Color("#254158")
	text.font_size=40
	text.pixel_size=minf(.0026,.97/(line.length()*41.0))
	text.outline_size=0
	text.double_sided=false
	text.position.z=.053
	card.add_child(text)
	card.position=Vector3(1,.42,.94)
	base.add_child(card)


# Only the front of the selected tile is built. The other sample never enters the scene.
static func _tile(base:Node3D,token:String,sofa:bool) -> void:
	var old:=base.get_node_or_null("ReliefSlot")
	if old:
		if old.get_meta("tile")==token: return
		base.remove_child(old)
		old.queue_free()
	var v:=VoxelMeshBuilder.new(.028)
	v.fill_box(-11,0,-3,10,1,3,Color("#A36542"))
	v.fill_box(-10,2,-2,9,2,-1,Color("#EFB763"))
	v.fill_box(-10,2,1,9,2,2,Color("#EFB763"))
	if token in TILES:
		v.fill_box(-8,2,-1,7,17,0,Color("#C58449"))
		v.fill_box(-7,3,1,6,16,1,Color("#205971" if token=="wave_v1" else "#20746C"))
		for x in range(-6,6):
			if token=="wave_v1":
				for row in [6,10]:
					var y:int=row+roundi(1.8*sin(x*.55))
					v.fill_box(x,y,2,x,y+1,3,Color("#6FDEED" if row==6 else "#FFECB8"))
				v.fill_box(2,13,2,4,15,2,Color("#FFBE42"))
			else:
				var r:=int(4*(1.-pow(x/6.,2)))
				v.fill_box(x,9+int(x*.5)-r,2,x,9+int(x*.5)+r,2,Color("#8DDAAB"))
				v.set_voxel(x,9+int(x*.5),3,Color("#F5DD7E"))
	var tile:=v.build_mesh_node("ReliefSlot")
	tile.position=Vector3(2.43,1.08,.15) if sofa else Vector3(.5,1.65,.65)
	tile.set_meta("tile",token)
	base.add_child(tile)


static func _mount(base:Node3D,f:Dictionary,data:Dictionary,objects:Dictionary) -> void:
	if not base: return
	if f.role=="niche":
		_tile(base,data.tiles.get(f.uid,""),f.get("sofa",false))
	elif f.get("whale",false):
		_stool(base,data.seats.get(f.uid,"屋内"))
		var token=data.tags.get(f.uid,"")
		var line:String=data.drafts.get(token,{}).get("text","")
		_plate(base,line if _whale(objects,f.uid) else "")


static func sync(home,state:Dictionary,places:Dictionary) -> void:
	var room=home.room_builder
	var data:Dictionary=state.get("gallery",empty())
	for f in places.values():
		if not f.get("whale",false) and f.role!="niche": continue
		if f.room_id==room.active_room_id:
			_mount(_base(room._item_nodes.get(f.item_id)),f,data,state)
		var view:Node3D=home._house.neighbors._views.get(f.room_id)
		if view: _mount(_base(view.get_node_or_null("Item_"+f.item_id.validate_node_name())),f,data,state)
