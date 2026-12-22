extends RefCounted

# A clip is a private reference to immutable bytes. Neither taking nor clipping
# a sheet moves the active pointer, which may already belong to another work.
const Surface := preload("res://scripts/voxel/canvas_surface.gd")
const LABELS := {"adjust_easel":"调节画架","clip_draft":"夹起画稿","take_draft":"取回画稿","note_light":"记录窗光"}
const BASE := "res://data/works/canvases"


static func empty() -> Dictionary:
	return {"rack":{},"lights":[],"last_taken":""}


static func _read(id:String) -> Dictionary:
	if id.is_empty() or id.validate_filename()!=id or id.contains("."): return {}
	var dir:=DirAccess.open("res://")
	for part in ["data","works","canvases"]:
		if dir==null or dir.is_link(part) or dir.change_dir(part)!=OK: return {}
	var name:=id+".json"
	if dir.is_link(name) or not dir.file_exists(name): return {}
	var file:=FileAccess.open(BASE.path_join(name),FileAccess.READ)
	if file==null or file.get_length()>8388608: return {}
	var buf:=file.get_buffer(file.get_length())
	var parsed=JSON.parse_string(buf.get_string_from_utf8())
	if not parsed is Dictionary or not parsed.get("artwork_id") is String or not Surface.valid_grid(parsed.get("pixels")): return {}
	var hash:=HashingContext.new()
	hash.start(HashingContext.HASH_SHA256)
	hash.update(buf)
	return {"art":parsed.artwork_id,"version":hash.finish().hex_encode(),"canvas":parsed}


static func _candidate() -> Dictionary:
	var current:=_read("active_canvas")
	if current.is_empty() or current.art.to_lower()=="active_canvas": return {}
	var c:Dictionary=current.canvas
	if c.get("status") not in ["in_progress","paused"] or not c.get("strokes") is Array or c.strokes.is_empty(): return {}
	if _read(current.art).get("version")!=current.version: return {}
	return {"art":current.art,"version":current.version}


static func light(home,f:Dictionary) -> Dictionary:
	if f.role!="easel" or home.appearance_panel.visible: return {}
	var sun:DirectionalLight3D=home._sun_light
	if sun==null or not sun.is_visible_in_tree() or sun.light_energy<=0: return {}
	for item in home._house.neighbors.layouts[f.room_id].items:
		if item.id!=f.item_id: continue
		var station:=JSON.stringify([f.uid,f.room_id,item.grid,item.get("rotation",0)]).sha256_text().left(16)
		# Ignore camera, environment post-processing, exposure and UI filters.
		var tint:="#"+sun.light_color.to_html(false)
		var source:=JSON.stringify([tint,str(sun.global_basis.z)]).sha256_text().left(16)
		return {"station":station,"source":source,"tint":tint,"subject":"白瓷瓶与绿叶"}
	return {}


static func stand(home,data:Dictionary,f:Dictionary) -> Dictionary:
	if f.role!="easel": return {}
	var version:="blank"
	if FileAccess.file_exists(BASE+"/active_canvas.json"):
		var active:=_read("active_canvas")
		if active.is_empty() or active.art==data.rack.get("art") or _read(active.art).get("version")!=active.version: return {}
		version=active.version
	var layout:Dictionary=home._house.neighbors.layouts[f.room_id]
	for it in layout.items:
		if it.id!=f.item_id: continue
		var station:=JSON.stringify([f.room_id,it.id,it.grid,it.get("rotation",0),layout.get("layout_version")]).sha256_text().left(16)
		return {"level":data.get("levels",{}).get(f.uid,"站画"),"station":station,"version":version}
	return {}


static func context(home,data:Dictionary,places:Dictionary) -> Dictionary:
	var windows:={}
	var stands:={}
	for f in places.values():
		if f.role=="easel":
			var now:=stand(home,data,f)
			if not now.is_empty(): stands[f.uid]=now
		var sample:=light(home,f)
		if not sample.is_empty(): windows[f.uid]=sample
	return {"stands":stands,"windows":windows,"lights":data.lights.slice(-6),"rack":data.rack.duplicate(),
		"last_taken":data.last_taken,"easel":_candidate() if data.rack.is_empty() else {}}


static func change(home,data:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	if o.get("share",false)!=false: return false
	if o.op=="adjust_easel":
		var now:=stand(home,data,f)
		if now.is_empty() or now.version!=o.get("version") or now.station!=o.get("station"): return false
		if o.get("level") not in ["坐画","站画"] or now.level==o.level: return false
		if not data.has("levels"): data.levels={}
		data.levels[f.uid]=o.level
		return true
	if o.op=="note_light":
		var sample:=light(home,f)
		var note=o.get("note","")
		if sample.is_empty() or o.get("source")!=sample.source or o.get("station")!=sample.station: return false
		if o.get("tone") not in ["偏冷","偏暖","中性"] or not note is String or note.length()>100: return false
		for prior in data.lights:
			if prior.station==sample.station and prior.source==sample.source: return false
		if data.lights.size()>=128: return false
		sample.merge({"tone":o.tone,"note":note.strip_edges()})
		data.lights.append(sample)
		return true
	if f.role!="palette": return false
	if o.op=="clip_draft" and data.rack.is_empty():
		var ref:=_candidate()
		if ref.is_empty() or o.get("art")!=ref.art or o.get("version")!=ref.version: return false
		ref.merge({"uid":f.uid,"token":Crypto.new().generate_random_bytes(12).hex_encode()})
		data.rack=ref
		data.last_taken=""
		return true
	var rack:Dictionary=data.rack
	if o.op!="take_draft" or rack.is_empty() or rack.uid!=f.uid or o.get("token")!=rack.token: return false
	if _read(rack.art).get("version")!=rack.version: return false
	data.last_taken=rack.art
	data.rack={}
	return true


static func _paper() -> Node3D:
	# Only the unpainted back faces the room.
	var v:=VoxelMeshBuilder.new(1.0/48)
	v.fill_box(22,59,4,55,90,4,Color("#DFBB89"))
	v.fill_box(23,60,5,54,90,5,Color("#FFF2D6"))
	v.fill_box(25,62,6,28,62,6,Color("#C39E7B"))
	v.fill_box(25,63,6,26,63,6,Color("#C39E7B"))
	return v.build_mesh_node("DryingSheet")


static func sync(home,data:Dictionary,force:bool) -> void:
	var room=home.room_builder
	var neighbors=home._house.neighbors
	for rid in neighbors.layouts:
		for item in neighbors.layouts[rid].items:
			if item.type not in ["paint_bench","easel"]: continue
			var nodes:=[]
			if room.active_room_id==rid and room._item_nodes.has(item.id): nodes.append(room._item_nodes[item.id])
			var view:Node3D=neighbors._views.get(rid)
			if view:
				var n:=view.get_node_or_null("Item_"+item.id.validate_node_name())
				if n: nodes.append(n)
			for node in nodes:
				var pivot:Node3D=node.get_node_or_null("MeshPivot")
				var base:Node3D=pivot.get_child(0) if pivot else node.get_child(0)
				if item.type=="paint_bench":
					var sheet:=base.get_node_or_null("DryingSheet")
					var occupied:bool=data.rack.get("uid")=="fixture_"+item.id
					if occupied and sheet==null: base.add_child(_paper())
					elif sheet: sheet.visible=occupied
				else:
					_sync_easel(base,data.rack,force)
					var low:bool=data.get("levels",{}).get("fixture_"+item.id)=="坐画"
					Surface.shift(base,-0.19 if low else 0.0)


static func _sync_easel(base:Node3D,rack:Dictionary,force:bool) -> void:
	var path:=BASE.path_join("active_canvas.json")
	if not FileAccess.file_exists(path): return
	# Avoid hashing a potentially large canvas four times a second while idle.
	# Explicit saves, clip changes and freshly replaced meshes refresh immediately.
	var stamp:=FileAccess.get_modified_time(path)
	if not force and base.get_meta("sheet_time",-1)==stamp and Time.get_unix_time_from_system()>stamp+2: return
	var active:=_read("active_canvas")
	if active.is_empty(): return
	var key:String=active.version+str(rack.get("token",""))
	base.set_meta("sheet_time",stamp)
	if base.get_meta("sheet_key","")==key: return
	Surface.mount(base,[] if active.art==rack.get("art") else active.canvas.pixels)
	base.set_meta("sheet_key",key)
