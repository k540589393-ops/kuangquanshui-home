extends RefCounted

const Art := preload("atelier.gd")
const Sketch := preload("sketch.gd")
const LABELS := {"flip_save":"翻看保存回执","shut_save":"合上回执板","desk_copy":"摊开资料与副本","erase_detail":"修改草图副本","keep_first":"留下原画","finish_day":"今天就到这里"}

static func _ref(o:Dictionary) -> Dictionary:
	var id=o.get("art")
	var version=o.get("version")
	if not id is String or id.length()>128 or id.is_empty() or id.to_lower()=="active_canvas": return {}
	if not version is String or version.length()!=64 or not version.is_valid_hex_number(false): return {}
	return {"art":id,"version":version}


static func _saved(ref:Dictionary) -> Dictionary:
	if ref.is_empty(): return {}
	var read:=Sketch._read(ref.art)
	if read.is_empty() or read.art!=ref.art or read.version!=ref.version: return {}
	if not read.canvas.get("strokes") is Array: return {}
	return read.canvas


static func _source(next:Dictionary,o:Dictionary) -> Dictionary:
	var folder=o.get("folder")
	var draft=o.get("draft")
	if not folder is String or not next.folders.has(folder): return {}
	var docs:Array=next.folders[folder].drafts
	if typeof(draft) not in [TYPE_INT,TYPE_FLOAT] or draft!=int(draft) or draft<1 or draft>docs.size(): return {}
	var entry:Dictionary=docs[int(draft)-1]
	return {"folder":folder,"draft":draft,"excerpt":entry.note,"written":entry.at}


static func _copy(next:Dictionary,data:Dictionary,uid:String,o:Dictionary,ref:Dictionary) -> bool:
	var copy:Dictionary=data.copies.get(uid,{})
	if o.op=="desk_copy":
		var doc:=_source(next,o)
		var original:=_saved(ref)
		if doc.is_empty() or original.is_empty() or Art._inks(original.pixels).is_empty(): return false
		if not copy.is_empty() and o.get("token")!=copy.token: return false
		data.copies[uid]={"token":Art._id(),"source":ref,"document":doc,"edited":false,
			"png":Art._png(Art._image(original.pixels)),"width":original.pixels[0].size(),"height":original.pixels.size()}
		return true
	if copy.is_empty() or copy.token!=o.get("token") or _saved(copy.source).is_empty(): return false
	if _source(next,copy.document)!=copy.document: return false
	var rect=o.get("region")
	if not rect is Array or rect.size()!=4: return false
	for n in rect:
		if typeof(n) not in [TYPE_INT,TYPE_FLOAT] or n<0 or n>maxi(copy.width,copy.get("height",copy.width)) or int(n)!=n: return false
	var area:=Rect2i(rect[0],rect[1],rect[2],rect[3])
	if not area.has_area() or area.end.x>copy.width or area.end.y>copy.get("height",copy.width): return false
	var img:=Art.picture(copy.png)
	if img==null or img.get_region(area).is_invisible(): return false
	img.fill_rect(area,Color.TRANSPARENT)
	copy.png=Art._png(img)
	copy.edited=true
	copy.token=Art._id()
	copy.uncertain=rect
	return true


static func change(_home,next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	if f.role not in ["desk","easel"] or o.get("share",false)!=false: return false
	var data:Dictionary=next.get("folio",{"receipts":{},"copies":{},"kept":{},"days":{}})
	next.folio=data
	var ref:=_ref(o)
	if o.op=="finish_day":
		var day:=Time.get_date_string_from_system()
		if data.days.has(day): return false
		if o.has("art") or o.has("version"):
			var c:=_saved(ref)
			if not str(c.get("updated_at","")).begins_with(day+"T") or Art._inks(c.pixels).is_empty(): return false
		data.days[day]={"uid":f.uid,"attached":ref}
		return true
	if o.op=="keep_first":
		var current:=_saved(ref)
		var first:Dictionary=current.get("inspired_by",{})
		if first.is_empty() or o.get("source")!=first.art or o.get("token")!=first.version: return false
		if first.art==ref.art or _saved(first).is_empty() or data.kept.has(ref.version): return false
		data.kept[ref.version]={"first":first,"later":ref}
		return true
	if f.role!="desk": return false
	if o.op=="flip_save":
		if ref.is_empty() or data.receipts.has(f.uid): return false
		data.receipts[f.uid]={"query":ref,"result":"未知" if _saved(ref).is_empty() else "已保存",
			"at":Time.get_datetime_string_from_system(),"token":Art._id()}
		return true
	if o.op=="shut_save":
		if not data.receipts.has(f.uid) or data.receipts[f.uid].token!=o.get("token"): return false
		data.receipts.erase(f.uid)
		return true
	return _copy(next,data,f.uid,o,ref)


static func context(state:Dictionary) -> Dictionary:
	var data:Dictionary=state.get("folio",{}).duplicate(true)
	if data.is_empty(): return {}
	data.today=data.days.get(Time.get_date_string_from_system(),{})
	data.erase("days")
	for copy in data.copies.values():
		var image:=Art.picture(copy.png)
		if image!=null: copy.preview=Art._mini(image)
		copy.erase("png")
	return data


# A hinged card on the desk, never a popup. Only the result is visible.
static func _mount(wrapper:Node3D,receipt:Dictionary) -> void:
	if not wrapper: return
	var pivot:=wrapper.get_node_or_null("MeshPivot")
	var base:=pivot.get_child(0) if pivot else wrapper.get_child(0)
	var old:=base.get_node_or_null("SaveFlap")
	if old:
		if old.get_meta("token")==receipt.get("token"): return
		base.remove_child(old)
		old.queue_free()
	if receipt.is_empty(): return
	var flap:=Node3D.new()
	flap.name="SaveFlap"
	flap.set_meta("token",receipt.token)
	flap.position=Vector3(1.76,.807,.86)
	var card:=MeshInstance3D.new()
	card.mesh=BoxMesh.new()
	card.mesh.size=Vector3(.4,.185,.025)
	var mat:=StandardMaterial3D.new()
	mat.albedo_color=Color("#236761" if receipt.result=="已保存" else "#865033")
	card.material_override=mat
	card.position.y=.0925
	flap.add_child(card)
	var text:=Label3D.new()
	text.text=receipt.result
	text.font_size=36
	text.pixel_size=.0028
	text.outline_size=0
	text.position=Vector3(0,.0925,.016)
	flap.add_child(text)
	base.add_child(flap)
	flap.rotation.x=PI*.5
	flap.create_tween().tween_property(flap,"rotation:x",-.25,.38)


static func sync(home,state:Dictionary,places:Dictionary) -> void:
	var room=home.room_builder
	for f in places.values():
		if f.role!="desk": continue
		var receipt:Dictionary=state.folio.receipts.get(f.uid,{})
		if not receipt.is_empty() and home.resident_screen.hidden(receipt.at): receipt={}
		if f.room_id==room.active_room_id: _mount(room._item_nodes.get(f.item_id),receipt)
		var view:Node3D=home._house.neighbors._views.get(f.room_id)
		if view: _mount(view.get_node_or_null("Item_"+f.item_id.validate_node_name()),receipt)
