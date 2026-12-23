extends RefCounted

# Private pages and snapshots shared with the guest have separate lifetimes.
const LABELS := {"begin_page":"写下一页","append_page":"续写日记","read_page":"翻看日记",
	"share_page":"分享一页日记","hide_page":"收回日记页","keep_look":"收藏穿搭",
	"wear_look":"换上收藏穿搭","drop_look":"整理衣柜","bed_light":"调整床头灯","quiet_card":"翻转免打扰牌"}
const DIARY := ["begin_page","append_page","read_page","share_page","hide_page"]
const LEVEL := {"关":0.0,"微光":0.38,"阅读":1.35}


static func empty() -> Dictionary:
	return {"pages":{},"opened":{},"display":{},"looks":{},"lamps":{},"quiet_until":0}


static func valid(data) -> bool:
	if not data is Dictionary: return false
	for field in ["pages","opened","display","looks","lamps"]:
		if not data.get(field) is Dictionary: return false
	for p in data.pages.values():
		if not p is Dictionary or not p.has_all(["uid","date","version","text"]): return false
	for p in data.display.values():
		if not p is Dictionary or not p.has_all(["token","date","version","text"]): return false
	for look in data.looks.values():
		if not look is Dictionary or not look.has_all(["uid","name","person","outfit"]): return false
	for value in data.lamps.values():
		if value not in LEVEL: return false
	return typeof(data.get("quiet_until")) in [TYPE_INT,TYPE_FLOAT]


static func pose(op:String) -> String:
	if op in ["begin_page","append_page"]: return "diary_write"
	if op in DIARY: return "diary_read"
	return "inspect_low"


static func quiet(data:Dictionary) -> bool:
	return data.quiet_until>Time.get_unix_time_from_system()


static func context(home,data:Dictionary) -> Dictionary:
	var entries:=[]
	var selected:={}
	var actor=home.character
	var room=home.room_builder
	for token in data.pages:
		var p:Dictionary=data.pages[token]
		var meta:={"token":token,"version":p.version,"date":p.date,"uid":p.uid}
		entries.append(meta)
		if data.opened.get(p.uid)!=token: continue
		var id:String=home.autonomy.current_item_id
		if id.is_empty() or actor._is_walking or "fixture_"+id!=p.uid or room.get_item_config(id).get("type")!="diary": continue
		var cell:Vector2i=room.get_item_interact_cell(id)
		if actor.global_position.distance_to(Vector3(cell.x+0.5,0,cell.y+0.5))<0.12:
			selected=meta.merged({"text":p.text})
	var shared:={}
	for uid in data.display:
		var page:Dictionary=data.display[uid]
		shared[uid]={"token":page.token,"version":page.version}
	return {"pages":entries,"open_page":selected,"shared":shared,"looks":data.looks.duplicate(true),
		"lamps":data.lamps.duplicate(),"quiet":quiet(data),"quiet_until":data.quiet_until}


static func _id() -> String:
	return Crypto.new().generate_random_bytes(8).hex_encode()


static func _journal(data:Dictionary,uid:String,o:Dictionary) -> bool:
	var token=o.get("token","")
	if not token is String: return false
	var p:Dictionary=data.pages.get(token,{})
	if o.op=="hide_page":
		var display:Dictionary=data.display.get(uid,{})
		if display.is_empty() or display.token!=token or o.get("version")!=display.version: return false
		data.display.erase(uid)
		return true
	if o.op!="begin_page" and (p.is_empty() or p.uid!=uid or p.version!=o.get("version")): return false
	if o.op=="share_page":
		if o.get("share")!=true or data.opened.get(uid)!=token: return false
		var copy:=p.merged({"token":token})
		if data.display.get(uid)==copy: return false
		data.display[uid]=copy
		return true
	if o.op in ["begin_page","append_page"]:
		var note=o.get("note")
		if not note is String or note.strip_edges().is_empty() or note.length()>400: return false
		if o.op=="begin_page":
			if data.pages.size()>=96: return false
			token=_id()
			p={"uid":uid,"date":Time.get_datetime_string_from_system(),"version":0,"text":""}
			data.pages[token]=p
		elif data.opened.get(uid)!=token: return false
		if p.text.length()+note.length()+1>2400: return false
		p.text+=("\n" if p.version>0 else "")+note.strip_edges()
		p.version+=1
	data.opened[uid]=token
	return true


static func change(home,data:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	if o.op!="share_page" and o.get("share",false)!=false: return false
	if o.op in DIARY:
		return f.role=="journal" and _journal(data,f.uid,o)
	if o.op=="bed_light":
		if f.role!="bedside" or not o.get("level") in LEVEL or data.lamps.get(f.uid,"关")==o.level: return false
		data.lamps[f.uid]=o.level
		return true
	if o.op=="quiet_card":
		var minutes=o.get("minutes")
		if f.role!="bedside" or typeof(minutes) not in [TYPE_FLOAT,TYPE_INT]: return false
		if minutes!=int(minutes) or int(minutes) not in [0,15,30,60,120]: return false
		if o.minutes==0 and not quiet(data): return false
		data.quiet_until=int(Time.get_unix_time_from_system())+int(o.minutes)*60 if o.minutes>0 else 0
		return true
	if f.role!="closet" or home.appearance_panel.visible or not home.appearance.available(): return false
	var looks:Dictionary=data.looks
	if o.op=="keep_look":
		var state:Dictionary=home.appearance.snapshot()
		var title=o.get("name")
		if not title is String or title.strip_edges().is_empty() or title.length()>20 or looks.size()>=24: return false
		if o.get("style_rev")!=state.rev: return false
		for entry in looks.values():
			if entry.uid==f.uid and entry.person==state.person and entry.outfit==state.outfit and entry.get("pieces",home.appearance.DEFAULTS)==state.pieces: return false
		looks[_id()]={"name":title.strip_edges(),"uid":f.uid,"person":state.person,"outfit":state.outfit,"pieces":state.pieces.duplicate()}
		return true
	if o.op=="drop_look" and looks.get(o.get("token"),{}).get("uid")==f.uid:
		looks.erase(o.token)
		return true
	return false


# Only the appearance store is written when wearing a look. Its revision
# prevents an old request from overriding a later choice or guest edit.
static func wear(home,data:Dictionary,f:Dictionary,o:Dictionary) -> Dictionary:
	if f.role!="closet" or home.appearance_panel.visible or not home._can_offer_appearance(): return {}
	var entry:Dictionary=data.looks.get(o.get("token"),{})
	if entry.get("uid")!=f.uid or not home.appearance.available(): return {}
	var state:Dictionary=home.appearance.snapshot()
	if state.rev!=o.get("style_rev") or (state.person==entry.person and state.outfit==entry.outfit and state.pieces==entry.get("pieces",home.appearance.DEFAULTS)): return {}
	var order:={"action":"apply","rev":state.rev,"changes":{"person":entry.person,"outfit":entry.outfit}}
	var pieces=entry.get("pieces",home.appearance.DEFAULTS)
	if not pieces is Dictionary or pieces.size()!=home.appearance.PIECES.size(): return {}
	for key in home.appearance.PIECES:
		if not home.appearance.PIECES[key].has(pieces.get(key)): return {}
		order.changes[key]=pieces[key]
	if not home.appearance.submit("resident",order,true).get("ok"): return {}
	return {"wear":order}


static func _lamp() -> Node3D:
	var v:=VoxelMeshBuilder.new(0.025)
	v.fill_box(66,38,8,77,39,18,Color("#865138"))
	v.fill_box(71,40,12,72,51,13,Color("#D48A41"))
	v.fill_box(65,52,7,78,54,18,Color("#DE9858"))
	v.fill_box(66,55,8,77,58,17,Color("#FFDA93"))
	v.fill_box(68,59,9,75,60,16,Color("#F5B872"))
	v.fill_box(76,47,16,76,51,16,Color("#8B6439"))
	v.fill_box(75,45,15,77,46,17,Color("#AE5543"))
	var node:=v.build_mesh_node("BedsideLamp")
	var bulb:=OmniLight3D.new()
	bulb.name="Bulb"
	bulb.position=Vector3(1.78,1.28,0.55)
	bulb.light_color=Color("#FFBF76")
	bulb.omni_range=2.4
	node.add_child(bulb)
	var sign:=VoxelMeshBuilder.new(0.025)
	sign.fill_box(78,24,7,79,36,20,Color("#37546B"))
	sign.fill_box(80,27,11,80,33,16,Color("#FFDD9E"))
	sign.fill_box(80,29,10,80,33,14,Color("#37546B"))
	node.add_child(sign.build_mesh_node("Moon"))
	return node


static func sync(home,data:Dictionary) -> void:
	var room=home.room_builder
	var neighbors=home._house.neighbors
	for rid in neighbors.layouts:
		for item in neighbors.layouts[rid].items:
			if item.type!="bed": continue
			var nodes:=[]
			if room.active_room_id==rid and room._item_nodes.has(item.id): nodes.append(room._item_nodes[item.id])
			var view:Node3D=neighbors._views.get(rid)
			if view:
				var n:=view.get_node_or_null("Item_"+item.id.validate_node_name())
				if n: nodes.append(n)
			for node in nodes:
				var lamp:Node3D=node.get_node_or_null("BedsideLamp")
				if lamp==null:
					lamp=_lamp()
					lamp.position=Vector3(-1,0,-1.5)
					node.add_child(lamp)
				var energy:float=LEVEL[data.lamps.get("fixture_"+item.id,"关")]
				lamp.get_node("Bulb").light_energy=energy
				lamp.get_node("Bulb").visible=energy>0
				lamp.get_node("Moon").visible=quiet(data)
