extends RefCounted

const Books := preload("books.gd")
const LABELS := {"lower_book":"往低处放书","pair_books":"把两册书摆在一起","brace_books":"推近书挡","free_books":"退开书挡","pin_corner":"压住纸角","unpin_corner":"移开压纸板","raise_sheet":"抬起夹图臂","lower_sheet":"放低夹图臂","file_copy":"收好桌上副本","unfile_copy":"取回收好的副本"}
const SHELF := ["lower_book","pair_books","brace_books","free_books"]


static func empty() -> Dictionary:
	return {"low":{},"pair":[],"stop":false,"shelf":"","last_pick":{},"arms":{},"pins":{},"archive":{}}


static func _current(data:Dictionary,catalog:Dictionary) -> void:
	for id in data.low.keys():
		if id not in catalog: data.low.erase(id)
	for id in data.pair:
		if id not in catalog:
			data.pair=[]
			data.stop=false
			break


static func _support(d:Dictionary,held:String) -> Dictionary:
	if d.pair.size()!=2 or not d.stop: return {}
	var remain:Array=d.pair.filter(func(id): return id!=held)
	# The spring plate on each side closes only the empty gap.
	return {"editions":remain,"left":1 if held==d.pair[0] else 0,"right":0 if held==d.pair[1] else 1}


static func context(state:Dictionary,library:Dictionary) -> Dictionary:
	var d:Dictionary=state.get("study_aids",empty()).duplicate(true)
	_current(d,library.catalog)
	d.support=_support(d,library.held)
	d.free=[]
	for i in range(1,5):
		if not d.low.values().any(func(n): return int(n)==i): d.free.append(i)
	d.archived=d.archive.keys()
	d.erase("archive")
	for uid in d.arms:
		var copy:Dictionary=d.arms[uid]
		d.arms[uid]={"token":copy.token,"source":copy.source,"held":true,
			"desk_clear":not state.get("folio",{}).get("copies",{}).has(uid)}
	return d


static func _books(d:Dictionary,f:Dictionary,o:Dictionary,lib:Dictionary) -> bool:
	if f.role!="shelf" or d.shelf not in ["",f.uid]: return false
	d.shelf=f.uid
	_current(d,lib.catalog)
	if o.op in ["free_books","brace_books"]:
		var engage:bool=o.op=="brace_books"
		if d.pair.is_empty() or d.stop==engage: return false
		d.stop=engage
		return true
	var id=o.get("edition")
	if not id is String or id not in lib.catalog or id==lib.held: return false
	if o.op=="lower_book":
		var slot=o.get("slot")
		if not Books.valid_page(slot,4) or d.low.values().any(func(n): return int(n)==int(slot)) or id in d.low: return false
		if id in d.pair: return false
		d.low[id]=int(slot)
		return true
	var other=o.get("beside")
	if not other is String or other not in lib.catalog or other in [id,lib.held]: return false
	if d.stop or lib.held in d.pair or [id,other]==d.pair: return false
	d.low.erase(id)
	d.low.erase(other)
	d.pair=[id,other]
	return true


# Reading is still governed by Books.change. Add the physical origin only on actual pickup.
static func pickup(next:Dictionary,f:Dictionary,lib:Dictionary,prior:String) -> bool:
	if not next.has("study_aids") or lib.held==prior or lib.held=="": return true
	var d:Dictionary=next.study_aids
	var id:String=lib.held
	if not d.low.has(id) and id not in d.pair: return true
	if f.uid!=d.shelf: return false
	d.last_pick={"edition":id,"shelf":f.uid,"low_slot":d.low.get(id,0),"pair_index":d.pair.find(id),
		"supported":_support(d,id)}
	return true


static func change(home,next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var d:Dictionary=next.get("study_aids",empty())
	next.study_aids=d
	if o.op in SHELF: return _books(d,f,o,home.objects._printed_library())
	if f.role!="desk" or not next.has("folio"): return false
	var copies:Dictionary=next.folio.copies
	var uid:String=f.uid
	var token=o.get("token")
	if not token is String or token.is_empty(): return false
	if o.op=="unfile_copy":
		if copies.has(uid) or not d.archive.has(token): return false
		copies[uid]=d.archive[token]
		d.archive.erase(token)
		return true
	if o.op=="lower_sheet":
		if copies.has(uid) or d.arms.get(uid,{}).get("token")!=token: return false
		copies[uid]=d.arms[uid]
		d.arms.erase(uid)
		return true
	var copy:Dictionary=copies.get(uid,{})
	if copy.get("token")!=token or copy.png.is_empty(): return false
	if o.op=="unpin_corner":
		if d.pins.get(uid)!=token: return false
		d.pins.erase(uid)
		return true
	if d.pins.has(uid): return false
	match o.op:
		"pin_corner": d.pins[uid]=token
		"raise_sheet":
			if d.arms.has(uid): return false
			d.arms[uid]=copy
			copies.erase(uid)
		"file_copy":
			if d.archive.size()>=24: return false
			d.archive[token]=copy
			copies.erase(uid)
		_: return false
	return true


# Foreground rails hold the actual editions. The background spines are scenery.
static func _rail(data:Dictionary,lib:Dictionary) -> Node3D:
	var d:=data.duplicate(true)
	_current(d,lib.catalog)
	var v:=VoxelMeshBuilder.new(.025)
	for y in [15,59]:
		v.fill_box(6,y-1,28,74,y,38,Color("#B67545"))
	var ids:Array=lib.catalog.keys()
	ids.sort()
	for i in ids.size():
		var id:String=ids[i]
		if lib.held==id or (i>=13 and id not in d.pair and id not in d.low): continue
		var x:=7+5*(i%13)
		var y:=60+16*(i/13)
		if id in d.pair:
			x=54+5*d.pair.find(id)
			y=16
		elif d.low.has(id):
			x=10+9*(int(d.low[id])-1)
			y=16
		var color:=Color.from_hsv(float(abs(id.hash())%360)/360.,.54,.86)
		v.fill_box(x,y,30,x+4,y+13,37,color)
		v.fill_box(x+1,y+13,30,x+3,y+13,36,Color("#FFF0D1"))
		v.fill_box(x,y+9,37,x+4,y+10,37,Color("#FFF3BE"))
		v.set_voxel(x+2,y+3,37,Color("#FFC35A"))
	var support:=_support(d,lib.held)
	if not d.pair.is_empty():
		var left:=53+int(support.get("left",0))*5 if d.stop else 48
		var right:=59+int(support.get("right",1))*5 if d.stop else 69
		for pos in [left,right]:
			v.fill_box(pos,16,29,pos,25,38,Color("#276C77"))
			var step:=4 if pos==right else -4
			v.fill_box(mini(pos,pos+step),16,29,maxi(pos,pos+step),17,38,Color("#66C6AE"))
			v.set_voxel(pos,22,38,Color("#FEB445"))
	var rail:=v.build_mesh_node("EditionRail")
	rail.set_meta("brace",support)
	return rail


static func _desk(d:Dictionary,uid:String,copy:Dictionary) -> Node3D:
	var v:=VoxelMeshBuilder.new(.0125)
	var mint:=Color("#318389")
	var oak:=Color("#8E5239")
	var paper:=Color("#FFF4D7")
	var raised:bool=d.arms.has(uid)
	if not copy.is_empty():
		# A blank back is visible to the guest. The clipping only moves the lifted corner.
		v.fill_box(118,65,66,145,65,78,paper)
		v.fill_box(118,65,79,139,65,79,paper)
		for j in 6:
			var height:int=65 if d.pins.has(uid) else 65+j/2
			v.fill_box(140+j,height,78-j,140+j,height,79,paper)
		if d.pins.has(uid):
			v.fill_box(136,66,74,146,67,79,oak)
			v.fill_box(138,68,75,144,68,78,mint)
	if raised:
		v.fill_box(151,64,51,154,109,54,oak)
		v.fill_box(130,106,52,154,109,55,mint)
		v.fill_box(130,105,55,133,108,65,mint)
		v.fill_box(119,87,64,144,104,64,paper)
		v.fill_box(128,102,63,135,106,65,oak)
		v.fill_box(130,103,66,133,105,66,Color("#FFC650"))
	var holder:=v.build_mesh_node("PrivateSheets")
	holder.set_meta("raised",raised)
	holder.set_meta("pinned",d.pins.has(uid))
	holder.set_meta("clear",copy.is_empty())
	return holder


static func sync(home,state:Dictionary,places:Dictionary) -> void:
	var d:Dictionary=state.get("study_aids",empty())
	var lib:Dictionary=state.library
	if not state.prints.cards.is_empty():
		lib={"catalog":state.library.catalog.duplicate(),"held":state.library.held}
		for card in state.prints.cards.values(): lib.catalog[card.edition]={}
	var folders:Dictionary=state.get("folio",{}).get("copies",{})
	for f in places.values():
		if f.role not in ["shelf","desk"]: continue
		var shelf:bool=f.role=="shelf"
		var key:="EditionRail" if shelf else "PrivateSheets"
		var copy:Dictionary=folders.get(f.uid,{})
		var stamp:=JSON.stringify([state.rev,lib.held,lib.catalog.keys()]) if shelf else str(state.rev)
		var needed:bool=d.shelf in ["",f.uid] if shelf else (d.arms.has(f.uid) or not copy.is_empty())
		for base in preload("soft_goods.gd")._nodes(home,f):
			var old:Node=base.get_node_or_null(key)
			if old:
				if old.get_meta("stamp")==stamp and needed: continue
				base.remove_child(old)
				old.queue_free()
			if needed:
				var node:=_rail(d,lib) if shelf else _desk(d,f.uid,copy)
				node.set_meta("stamp",stamp)
				base.add_child(node)
