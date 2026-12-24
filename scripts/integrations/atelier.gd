extends RefCounted

# Only a chosen frame crosses from the working table to a wall.
const LABELS := {"test_ink":"在试纸上试笔","keep_palette":"收好色板","compare_ink":"并排对照配色",
	"frame_art":"装裱画稿","hang_art":"挂上画框","remove_art":"收回画框","reply_art":"给观展留言回信"}
const RIMS := {"oak":"#965D3E","mint":"#327974","night":"#364468"}


static func empty() -> Dictionary:
	return {"paper":{},"palettes":[],"pair":{},"frames":{},"walls":{}}


static func _id() -> String:
	return Crypto.new().generate_random_bytes(8).hex_encode()


static func _color(c) -> bool:
	if not c is String or c.length()!=7 or not c.begins_with("#"): return false
	for ch in c.substr(1).to_upper():
		if not "0123456789ABCDEF".contains(ch): return false
	return true


static func _png(img:Image) -> String:
	return Marshalls.raw_to_base64(img.save_png_to_buffer())


static func picture(encoded:String) -> Image:
	var img:=Image.new()
	if img.load_png_from_buffer(Marshalls.base64_to_raw(encoded))!=OK: return null
	return img


static func _image(grid:Array, ink:Dictionary={}) -> Image:
	var img:=Image.create(grid[0].size(),grid.size(),false,Image.FORMAT_RGBA8)
	img.fill(Color.TRANSPARENT)
	for y in grid.size():
		for x in grid[0].size():
			var c:String=grid[y][x].to_upper()
			if not c.is_empty(): img.set_pixel(x,y,Color(ink.get(c,c)))
	return img


static func _inks(grid:Array) -> Array:
	var counts:={}
	for row in grid:
		for c in row:
			if c!="":
				var key:String=c.to_upper()
				counts[key]=counts.get(key,0)+1
	var colors:=counts.keys()
	colors.sort_custom(func(a,b):return counts[a]>counts[b])
	return colors.slice(0,24)


static func _version(src:Dictionary) -> String:
	return JSON.stringify([src.id,src.title,src.grid,src.updated,src.strokes.size()]).sha256_text().left(24)


static func _mini(img:Image) -> Array:
	img.resize(10,10,Image.INTERPOLATE_LANCZOS)
	var rows:=[]
	for y in 10:
		var line:=PackedStringArray()
		for x in 10:
			var c:=img.get_pixel(x,y)
			line.append(c.to_html(false) if c.a>0.1 else "-")
		rows.append(" ".join(line))
	return rows


static func context(data:Dictionary,works:Array) -> Dictionary:
	var out:={"works":[],"paper":[],"palettes":data.palettes.duplicate(true),"frames":[],"walls":data.walls.duplicate(true)}
	for src in works.slice(0,16):
		var ink:=_inks(src.grid)
		if not ink.is_empty():
			out.works.append({"art":src.id,"title":src.title,"version":_version(src),"ink":ink})
	for uid in data.paper:
		out.paper.append({"uid":uid,"samples":data.paper[uid].samples.duplicate(true),"preview":_mini(picture(data.paper[uid].png))})
	if not data.pair.is_empty():
		var p:Dictionary=data.pair
		out.pair={"token":p.token,"art":p.art,"version":p.version,"a":p.a,"b":p.b,
			"preview_a":_mini(picture(p.png_a)),"preview_b":_mini(picture(p.png_b))}
	for key in data.frames:
		var f:Dictionary=data.frames[key]
		out.frames.append({"frame":key,"title":f.title,"art":f.art,"version":f.version,"rim":f.rim,
			"choice":f.choice,"marks":f.marks.slice(-6)})
	return out


static func _swaps(ink:Array, swaps) -> bool:
	if not swaps is Dictionary or swaps.is_empty() or swaps.size()>8: return false
	for c in swaps:
		if c not in ink or not _color(swaps[c]) or c==swaps[c].to_upper(): return false
	return true


static func _trial(data:Dictionary,uid:String,order:Dictionary) -> bool:
	var color=order.get("color")
	if not _color(color): return false
	var sheet:Dictionary=data.paper.get(uid,{"samples":[]})
	var img:Image
	if sheet.samples.is_empty():
		img=Image.create(96,96,false,Image.FORMAT_RGBA8)
		img.fill(Color("#FFFAEB"))
	else:
		img=picture(sheet.png)
	if sheet.samples.size()>=6:
		img.blit_rect(img.get_region(Rect2i(0,16,96,80)),Rect2i(0,0,96,80),Vector2i.ZERO)
		img.fill_rect(Rect2i(0,80,96,16),Color("#FFFAEB"))
		sheet.samples.pop_front()
	for x in range(7,88):
		var y:int=sheet.samples.size()*16+8+roundi(3*sin(x*0.093))
		var w:=1+int(2*sin(PI*(x-7)/81.0))
		img.fill_rect(Rect2i(x,y-w,1,w*2+1),Color(color))
	sheet.samples.append(color.to_upper())
	sheet.png=_png(img)
	data.paper[uid]=sheet
	return true


static func _at_table(data:Dictionary,order:Dictionary,works:Array) -> bool:
	if order.op=="keep_palette":
		var colors=order.get("colors")
		if not colors is Array or colors.is_empty() or colors.size()>8 or data.palettes.size()>=24: return false
		var palette:=[]
		for c in colors:
			if not _color(c) or c.to_upper() in palette: return false
			palette.append(c.to_upper())
		if palette in data.palettes: return false
		data.palettes.append(palette)
		return true
	var art=order.get("art")
	var version=order.get("version")
	var choice=order.get("choice")
	var png:String
	var title:String
	if order.op=="frame_art" and choice in ["a","b"]:
		var p:Dictionary=data.pair
		if p.is_empty() or p.token!=order.get("token") or p.art!=art or p.version!=version: return false
		png=p["png_"+choice]
		title=p.title
	else:
		var sources:=works.filter(func(src):return src.id==art)
		if sources.size()!=1 or _version(sources[0])!=version: return false
		var src:Dictionary=sources[0]
		var ink:=_inks(src.grid)
		if ink.is_empty(): return false
		if order.op=="compare_ink":
			if not _swaps(ink,order.get("a")) or not _swaps(ink,order.get("b")): return false
			var a:=_png(_image(src.grid,order.a))
			var b:=_png(_image(src.grid,order.b))
			if a==b: return false
			data.pair={"token":_id(),"art":art,"version":version,"title":src.title,
				"a":order.a,"b":order.b,"png_a":a,"png_b":b}
			return true
		if choice!="original": return false
		png=_png(_image(src.grid))
		title=src.title
	if data.frames.size()>=32 or order.get("rim") not in RIMS: return false
	for f in data.frames.values():
		if f.png==png and f.rim==order.rim and f.art==art and f.version==version: return false
	data.frames[_id()]={"art":art,"version":version,"choice":choice,"rim":order.rim,"title":title,
		"png":png,"marks":[]}
	return true


static func _wall(data:Dictionary,uid:String,order:Dictionary) -> bool:
	var id=order.get("frame")
	if not id is String or not data.frames.has(id): return false
	var wall:Dictionary=data.walls.get(uid,{})
	var frames:Dictionary=data.frames
	if order.op=="hang_art":
		if not order.get("share") is bool or not order.share: return false
		var pair=order.get("beside","")
		if not pair is String: return false
		if pair!="" and (pair==id or not frames.has(pair) or frames[pair].art!=frames[id].art): return false
		if wall.get("frame")==id and wall.get("beside")==pair: return false
		data.walls[uid]={"frame":id,"beside":pair}
		return true
	if wall.is_empty(): return false
	if order.op=="remove_art" and wall.frame==id:
		data.walls.erase(uid)
		return true
	if order.op!="reply_art" or id not in [wall.frame,wall.beside]: return false
	var msg=order.get("response")
	if not order.get("share") is bool or not order.share or not msg is String or msg.strip_edges().is_empty() or msg.length()>100: return false
	for mark in frames[id].marks:
		if mark.token==order.get("token") and mark.reply=="":
			mark.reply=msg.strip_edges()
			return true
	return false


static func change(data:Dictionary,f:Dictionary,order:Dictionary,works:Array) -> bool:
	match order.op:
		"test_ink": return f.role=="test" and _trial(data,f.uid,order)
		"compare_ink","keep_palette","frame_art": return f.role=="palette" and _at_table(data,order,works)
		"hang_art","remove_art","reply_art": return f.role=="gallery" and _wall(data,f.uid,order)
	return false


static func annotate(data:Dictionary,uid:String,id:String,pos:Vector2,text:String) -> bool:
	var wall:Dictionary=data.walls.get(uid,{})
	if wall.is_empty() or id=="" or id not in [wall.frame,wall.beside]: return false
	if not pos.is_finite() or pos!=pos.clamp(Vector2.ZERO,Vector2.ONE) or text.strip_edges().is_empty() or text.length()>80: return false
	var marks:Array=data.frames[id].marks
	if marks.size()>=32: return false
	marks.append({"x":pos.x,"y":pos.y,"text":text.strip_edges(),"token":_id(),"reply":""})
	return true


static func public_frames(data:Dictionary,uid:String) -> Array:
	var wall:Dictionary=data.walls.get(uid,{})
	var result:=[]
	if not wall.is_empty():
		for id in [wall.frame,wall.beside]:
			if id=="": continue
			var f:Dictionary=data.frames[id]
			var notes:=[]
			for mark in f.marks:
				notes.append({"x":mark.x,"y":mark.y,"text":mark.text,"reply":mark.reply})
			result.append({"id":id,"png":f.png,"rim":f.rim,"title":f.title,"notes":notes})
	return result


static func _mount(wrapper:Node3D,frames:Array,rev:int,offset:Vector3) -> void:
	var pivot:=wrapper.get_node_or_null("MeshPivot")
	var base:=pivot.get_child(0) if pivot!=null else wrapper.get_child(0)
	var photos:=base.get_node_or_null("HousePhotos") as Node3D
	if photos!=null: photos.visible=frames.is_empty()
	var old:=wrapper.get_node_or_null("SelectedFrames")
	if old!=null:
		if old.get_meta("revision")==rev and not frames.is_empty(): return
		wrapper.remove_child(old)
		old.queue_free()
	if frames.is_empty(): return
	var display:=Node3D.new()
	display.name="SelectedFrames"
	display.set_meta("revision",rev)
	display.position=-offset
	for i in frames.size():
		var f:Dictionary=frames[i]
		var img:=picture(f.png)
		if img==null: continue
		var factor:=128./maxi(img.get_width(),img.get_height())
		img.resize(maxi(1,roundi(img.get_width()*factor)),maxi(1,roundi(img.get_height()*factor)),Image.INTERPOLATE_NEAREST)
		var mat:=Image.create(152,152,false,Image.FORMAT_RGBA8)
		mat.fill(Color(RIMS[f.rim]))
		mat.fill_rect(Rect2i(5,5,142,142),Color("#FFFCF5"))
		mat.blend_rect(img,Rect2i(Vector2i.ZERO,img.get_size()),(Vector2i(152,152)-img.get_size())/2)
		var art:=Sprite3D.new()
		art.texture=ImageTexture.create_from_image(mat)
		art.pixel_size=0.70/152.0
		art.position=Vector3(0.199,1.67,1.5 if frames.size()==1 else 2.10-1.2*i)
		art.rotation_degrees.y=90
		art.texture_filter=BaseMaterial3D.TEXTURE_FILTER_NEAREST
		art.double_sided=false
		display.add_child(art)
	wrapper.add_child(display)


static func sync(home,data:Dictionary,rev:int) -> void:
	var house=home._house
	var room=home.room_builder
	for rid in house.neighbors.layouts:
		for item in house.neighbors.layouts[rid].items:
			if item.type!="photo_wall": continue
			var uid:String="fixture_"+item.id
			var frames:=public_frames(data,uid)
			var fp:Array=item.get("footprint",[1,1])
			var offset:=Vector3(fp[0],0,fp[1])*0.5
			if room.active_room_id==rid and room._item_nodes.has(item.id):
				_mount(room._item_nodes[item.id],frames,rev,offset)
			var view:Node3D=house.neighbors._views.get(rid)
			if view!=null:
				var node:=view.get_node_or_null("Item_"+item.id.validate_node_name())
				if node: _mount(node,frames,rev,offset)
