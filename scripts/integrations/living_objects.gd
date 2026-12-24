extends RefCounted

signal wall_changed
signal public_sources_changed
signal journal_changed
const Exhibits := preload("display_items.gd")
const Still := preload("still_life.gd")
const Packed := preload("packed_items.gd")
const Ware := preload("tableware.gd")
const Friend := preload("paper_friend.gd")
var friend := Friend.new()
const Market := preload("market.gd")
const Dripper := preload("dripper.gd")
var _next_drip := 0
const Anniversaries := preload("anniversaries.gd")
const Visitors := preload("visitors.gd")
const Outside := preload("outside.gd")
const Garden := preload("garden.gd")
const Linen := preload("linen.gd")
const Bedside := preload("bedside.gd")

# The piece owns its slots. Room IDs only identify where to walk.
const Sketch := preload("sketch.gd")
const Prints := preload("prints.gd")
const Penbox := preload("penbox.gd")
const Folio := preload("folio.gd")
const ExhibitRoom := preload("exhibit_room.gd")
const Pieces := preload("home_pieces.gd")
const Textiles := preload("soft_goods.gd")
const StudyAids := preload("study_aids.gd")
const SmallTools := preload("small_tools.gd")
const Controls := preload("furniture_controls.gd")
const Joinery := preload("joinery.gd")
const Atelier := preload("atelier.gd")
const Books := preload("books.gd")
const Study := preload("study_folders.gd")
const Store := preload("lounge_store.gd")
const PATH := "res://data/.objects/state.json"
const BUILTINS := {"washbasin":"basin","window":"sill","lounge_sofa":"niche","souvenir_shelf":"niche","potted_plant":"planter","linen_rack":"linen","diary":"journal","bed":"bedside","wardrobe":"closet","easel":"easel","fridge":"cookbook","paint_bench":"palette","photo_wall":"gallery","tool_wall":"test",
	"dining_table":"table","storage_box":"cabinet","display_case":"display","reading_sofa":"seat",
	"bookshelf":"shelf","computer":"desk","archive_cabinet":"archive"}
const LABELS := {"unlink_source":"移除成果引用","preview":"试用工具","resize":"调整分格","put":"放入物品","take":"取出物品","show":"布置展架","sit":"坐一会儿",
	"craft":"制作小物","file":"整理项目夹","publish":"发布工具","retire":"收回展示","review":"查看反馈"}
const POSES := {"unlink_source":"computer_type","preview":"computer_observe","resize":"inspect_low","put":"inspect_low","take":"inspect_low","show":"inspect_low","sit":"inspect_low",
	"craft":"inspect_low","file":"computer_type","publish":"computer_type","retire":"computer_mouse","review":"computer_observe"}
const TYPES := ["色卡","书签","木料","便签"]
var _store := Store.new()
var _state := {}
var _home
var _ready := false
var passages:={}
var trace:={}
var _wall_delay := 0.0


func setup(home) -> void:
	_home = home
	home.character.walked_center.connect(func():
		if _ready and _state.has("joinery"): Joinery.arrival(_home,_state,trace,passages))
	var raw = _store.load_state(PATH)
	if not raw is Dictionary:
		return
	if raw.is_empty():
		raw = {"version":1,"rev":0,"objects":{},"folders":{},"used":{}}
	if raw.get("version") != 1 or not raw.get("objects") is Dictionary or not raw.get("folders") is Dictionary or not raw.get("used") is Dictionary or not raw.has("rev"):
		return
	if not Pieces.loadable(raw.get("pieces",{})): return
	if not raw.get("fittings",{}) is Dictionary: return
	for value in raw.get("fittings",{}).values():
		if not value is bool: return
	if not raw.has("library"):
		raw.library=Books.empty()
	if not raw.has("atelier"):
		raw.atelier=Atelier.empty()
	if not raw.has("prints"):
		raw.prints=Prints.empty()
	if not raw.has("sketch"):
		raw.sketch=Sketch.empty()
	if not raw.sketch is Dictionary or not raw.sketch.get("rack") is Dictionary or not raw.sketch.get("lights") is Array or not raw.sketch.get("last_taken") is String: return
	if not raw.sketch.get("levels",{}) is Dictionary: return
	for level in raw.sketch.get("levels",{}).values():
		if level not in ["站画","坐画"]: return
	var rack:Dictionary=raw.sketch.rack
	if not rack.is_empty():
		for field in ["art","version","uid","token"]:
			if not rack.get(field) is String or rack[field].is_empty(): return
	for row in raw.sketch.lights:
		if not row is Dictionary or not row.has_all(["source","station","tone"]): return
	if not raw.has("bedside"): raw.bedside=Bedside.empty()
	if not Bedside.valid(raw.bedside): return
	if not raw.has("linen"): raw.linen=Linen.empty()
	if not Linen.valid(raw.linen): return
	if not raw.has("garden"): raw.garden=Garden.empty()
	if not Garden.valid(raw.garden): return
	if not Friend.valid(raw.get("friend",{})):
		raw.invalid_friend=raw.friend
		raw.erase("friend")
	if not Dripper.valid(raw.get("dripper",{})):
		# Quarantine only the faulty attachment. Never trust it to water or
		# disable unrelated furniture in an older home.
		raw.invalid_dripper = raw.dripper
		raw.erase("dripper")
	_state = raw
	_ready = true


func available() -> bool:
	return _ready and _home._house.active and _home._is_live_mode and not _home._public_view and not _home.privacy_veil.active \
		and not _home.autonomy.is_paused and _home.autonomy.recording_allowed and not _home.character._private_use and _store.current()


static func describe(item: Dictionary) -> Dictionary:
	var kind := str(item.get("type",""))
	var role: String = BUILTINS.get(kind,"")
	var uid := "fixture_"+str(item.get("id",""))
	var slots := 4
	var shared := kind == "storage_box"
	if kind == "custom":
		role = str(item.get("purpose",""))
		uid = str(item.get("piece_id",""))
		slots = int(item.get("slots",0))
		shared = item.get("shared",false) == true
		if role not in ["cabinet","display","seat","lamp","table"] or uid.is_empty() or not uid.is_valid_identifier():
			return {}
	if role.is_empty() or (role in ["cabinet","display"] and (slots < 1 or slots > 8)):
		return {}
	return {"uid":uid,"role":role,"part":("lamp" if role=="lamp" else item.get("front","")),"install_id":item.get("install_id",""),"whale":kind=="display_case","sofa":kind=="lounge_sofa","slots":slots,"shared":shared,"item_id":item.id,
		"name":str(item.get("name",item.id)).left(24)}


func fixtures() -> Dictionary:
	var found := {}
	var duplicate := {}
	if not _home._house.active:
		return found
	for rid in _home._house.neighbors.layouts:
		var layout: Dictionary = _home._house.neighbors.layouts[rid]
		for item in layout.items:
			var f := describe(item)
			if f.is_empty():
				continue
			if found.has(f.uid):
				duplicate[f.uid] = true
			f.slots = int(_state.get("capacities",{}).get(f.uid,f.slots))
			f.room_id = rid
			Still.describe(f,item)
			if Pieces.ANCHORS.has(item.type): f.extra=Pieces.ANCHORS[item.type]
			if f.role=="planter": f.mount=JSON.stringify([rid,item.get("grid"),item.get("rotation",0)]).sha256_text()
			f.location = str(layout.room_name).left(18)
			Controls.describe(f,_state)
			found[f.uid] = f
	for uid in duplicate:
		found.erase(uid)
	return found


static func _slot(state: Dictionary, uid: String, slot: int) -> String:
	for id in state.objects:
		var obj: Dictionary = state.objects[id]
		if obj.at == uid and obj.slot == slot:
			return id
	return ""


func relief_visible() -> bool:
	return not _state.get("gallery",{}).get("tiles",{}).is_empty()


func clipped() -> String:
	return _state.sketch.rack.get("art","") if _ready else ""


func leave_garden(uid:String,revision:int,kind:String) -> bool:
	if not available() or revision!=_state.rev or fixtures().get(uid,{}).get("role")!="planter": return false
	var next:=_state.duplicate(true)
	return Garden.supply(next.garden,uid,kind) and _save(next)


func leave_supply(uid:String,revision:int,kind:String) -> bool:
	if not available() or revision!=_state.rev or fixtures().get(uid,{}).get("role")!="linen": return false
	var next:=_state.duplicate(true)
	return Linen.supply(next.linen,uid,kind,int(Time.get_unix_time_from_system())) and _save(next)


func guest_piece(uid:String,revision:int,order:Dictionary) -> bool:
	if not available() or revision!=_state.rev or order.get("op")=="bath_soak": return false
	var f:Dictionary=fixtures().get(uid,{})
	if not f.has("extra") or not _home.character.facility_op.is_empty(): return false
	# Changing the ledger revision during travel would invalidate her own order.
	if _home.autonomy._pending_task.get("interaction_extra",{}).has("facility"): return false
	var next:=_state.duplicate(true)
	return Pieces.change(next,f,order) and _save(next)


func prepared_kit() -> String:
	if not available() or _state.linen.held.get("used",true): return ""
	return _state.linen.held.token


func finish_kit(token:String,decision:String) -> bool:
	# Called only by the controller while privacy is still active. An ordinary
	# guest/model request cannot commit use or obtain the held kit here.
	if not _ready or token.is_empty() or decision.is_empty() or not _home.character._private_use: return false
	if not _store.current() or _state.used.has(decision) or _state.linen.held.get("token")!=token or _state.linen.held.used: return false
	var next:=_state.duplicate(true)
	next.linen.held.used=true
	next.used[decision]=true
	return _save(next)


func quiet() -> bool:
	return _ready and Bedside.quiet(_state.bedside)


func shared_page(uid:String) -> Dictionary:
	if not available() or fixtures().get(uid,{}).get("role")!="journal": return {}
	var p:Dictionary=_state.bedside.display.get(uid,{})
	return {} if p.is_empty() else {"date":p.date,"text":p.text,"version":p.version}


func context() -> Dictionary:
	if not available():
		return {}
	var places:=fixtures()
	var shelf:=false
	for f in places.values():
		if f.role=="shelf": shelf=true
	return {"keepsakes":Still.view(_state,places),"home_pieces":Pieces.view(_state.get("pieces",{}),places),"occasions":_state.get("occasions",{}).duplicate(true),"visitors":Visitors.view(_home,_state,_home.home_clock.sky,int(Time.get_unix_time_from_system())),"outside":Outside.view(_state,places,_home.home_clock.sky,int(Time.get_unix_time_from_system())),"market":Market.view(_home.autonomy.kitchen.ledger._state),"friend":friend.view(_state.get("friend",{})),"dripper":_state.get("dripper",{}).duplicate(true),"garden":Garden.context(_state.garden,places,int(Time.get_unix_time_from_system())),
		"linen":Linen.context(_state.linen,places,int(Time.get_unix_time_from_system())),"bedside":Bedside.context(_home,_state.bedside),"sketch":Sketch.context(_home,_state.sketch,places),"prints":_state.prints.duplicate(true),"atelier":_atelier_view(),"folio":Folio.context(_state),"gallery":ExhibitRoom.context(_state),"textiles":Textiles.context(_home,_state,places),"mailbox":_home.foyer.tray_view() if _home.foyer!=null else {},
		"joinery":Joinery.context(_home,_state),"small_tools":SmallTools.context(_state),"study_aids":StudyAids.context(_state,_printed_library()),"library":Books.context(_printed_library(),shelf),"rev":_state.rev,"shared_items":visible_items(),"fixtures":places.values(),"objects":_state.objects.duplicate(true),
		"folders":_state.folders.duplicate(true),"last":_state.get("last",{}).duplicate(true)}


func _save(candidate: Dictionary) -> bool:
	candidate.rev += 1
	if not _store.save(candidate):
		return false
	var changed:bool=candidate.atelier.walls!=_state.atelier.walls
	var replied:bool=candidate.atelier.frames!=_state.atelier.frames and candidate.atelier.frames.size()==_state.atelier.frames.size()
	var gallery_changed:bool=candidate.get("gallery",{})!=_state.get("gallery",{})
	var exhibits_changed:bool=candidate.objects!=_state.objects
	var printed:bool=candidate.prints.pieces!=_state.prints.pieces
	var cookbook:bool=candidate.prints.recipes!=_state.prints.recipes
	var adjusted:bool=candidate.sketch.get("levels",{})!=_state.sketch.get("levels",{})
	var moved:bool=candidate.sketch.rack!=_state.sketch.rack
	var planted:bool=candidate.garden.pots!=_state.garden.pots
	var journal:bool=candidate.bedside.display!=_state.bedside.display
	var lighting:bool=candidate.bedside.lamps!=_state.bedside.lamps or candidate.bedside.quiet_until!=_state.bedside.quiet_until
	_state = candidate
	Still.sync(_home,candidate,fixtures())
	if candidate.has("pieces"): Pieces.sync(_home,candidate.pieces,fixtures())
	if candidate.has("fittings"): Controls.sync(_home,fixtures())
	if exhibits_changed: Exhibits.sync(_home,_state.objects,fixtures())
	if _state.has("textiles"): Textiles.sync(_home,_state.textiles,fixtures())
	if gallery_changed or exhibits_changed: ExhibitRoom.sync(_home,_state,fixtures())
	if planted or adjusted or candidate.has("dripper") or candidate.get("last",{}).get("op")=="remove_drip": sync_wall(0.0)
	if journal: journal_changed.emit()
	if lighting: Bedside.sync(_home,_state.bedside)
	if moved:
		sync_wall(0.0)
		_home.art_panel.refresh_sheets()
	if printed: Prints.sync(_home,_state,fixtures())
	if cookbook: _home._refresh_kitchen()
	if changed:
		sync_wall(0.0)
	if changed or exhibits_changed:
		public_sources_changed.emit()
	if changed or replied:
		wall_changed.emit()
	return true


static func _short(value, n: int) -> bool:
	return value is String and not value.strip_edges().is_empty() and value.length() <= n and not "\n" in value and not "\r" in value


static func _make(data: Dictionary, kind, name, at: String, cell: int, owner: String) -> bool:
	if not kind in TYPES or not _short(name,32) or data.objects.size() >= 128:
		return false
	var id := "obj_"+Crypto.new().generate_random_bytes(8).hex_encode()
	data.objects[id] = {"kind":kind,"name":name.strip_edges(),"at":at,"slot":cell,"owner":owner,"offered":owner=="guest"}
	return true


# Public projection has no private names, counts, versions, notes or source paths.
func display_token(id: String) -> String:
	return _state.objects.get(id,{}).get("placed",{}).get("token","")


func visible_items() -> Array:
	var result := []
	var places := fixtures()
	for id in _state.objects:
		var obj: Dictionary = _state.objects[id]
		var f: Dictionary = places.get(obj.at,{})
		if not f.is_empty() and (f.role=="display" or (f.shared and obj.slot==1)):
			result.append({"id":id,"uid":f.uid,"name":obj.name,"kind":obj.kind,"where":f.location+" · "+f.name,
				"slot":obj.slot,"withdraw":obj.offered})
	for id in _merchandise():
		var item:Dictionary=_merchandise()[id]
		var cabinet:Dictionary=places.get(item.at,{})
		if item.slot==1 and cabinet.get("shared",false):
			result.append({"id":id,"uid":item.at,"name":item.kind,"kind":"小店","where":cabinet.location+" · "+cabinet.name,"slot":1,"withdraw":false})
	var pieces:=_vessels()
	for id in pieces:
		var p:Dictionary=pieces[id]
		var f:Dictionary=places.get(p.at,{})
		if f.get("shared",false) and p.slot==1:
			result.append({"id":id,"uid":p.at,"name":p.name,"kind":p.pattern+p.form,"where":f.location+" · "+f.name,
				"slot":1,"withdraw":false})
	return result


func gift_view(uid:String) -> Dictionary:
	if not available() or _home.resident_screen.closed: return {}
	return Market.Gifts.guest_view(_home.autonomy.kitchen.ledger._state.get("market",{}),uid)


func _merchandise() -> Dictionary:
	return _home.autonomy.kitchen.ledger._state.get("market",{}).get("items",{})


func _vessels() -> Dictionary:
	return _home.autonomy.kitchen.ledger._state.get("tableware",{}).get("pieces",{})


func _occupied(uid:String,slot:int) -> bool:
	return Ware.occupied(_home.autonomy.kitchen.ledger._state,uid,slot)


static func label(op:String) -> String:
	if op in Still.LABELS:return Still.LABELS[op]
	if op in Pieces.LABELS: return Pieces.LABELS[op]
	if op in Anniversaries.LABELS: return Anniversaries.LABELS[op]
	if op in Visitors.LABELS: return Visitors.LABELS[op]
	if op in Outside.LABELS: return Outside.LABELS[op]
	if op in Controls.LABELS: return Controls.LABELS[op]
	if op in Joinery.LABELS: return Joinery.LABELS[op]
	if op in SmallTools.LABELS: return SmallTools.LABELS[op]
	if op in StudyAids.LABELS: return StudyAids.LABELS[op]
	if op in Textiles.LABELS: return Textiles.LABELS[op]
	if op in ExhibitRoom.LABELS: return ExhibitRoom.LABELS[op]
	if op in Folio.LABELS: return Folio.LABELS[op]
	if op in Penbox.LABELS: return Penbox.LABELS[op]
	if op in Ware.LABELS: return Ware.LABELS[op]
	if op in Friend.LABELS: return Friend.LABELS[op]
	if op in Market.Gifts.LABELS: return Market.Gifts.LABELS[op]
	if op in Market.LABELS: return Market.LABELS[op]
	if op in Dripper.LABELS: return Dripper.LABELS[op]
	if op in Garden.LABELS: return Garden.LABELS[op]
	if op in Linen.LABELS: return Linen.LABELS[op]
	if op in Bedside.LABELS: return Bedside.LABELS[op]
	if op in Sketch.LABELS: return Sketch.LABELS[op]
	return Prints.LABELS.get(op,Atelier.LABELS.get(op,Books.LABELS.get(op,LABELS.get(op,"使用家具"))))


static func pose(op) -> String:
	if op in Still.LABELS:return "inspect_low"
	if op in Pieces.LABELS: return "inspect_low"
	if op in Anniversaries.LABELS: return "diary_write" if op=="day_letter" else "read"
	if op in Visitors.LABELS: return "inspect_low" if op in ["take_parcel","offer_water"] else "read"
	if op in Outside.LABELS: return "paint_inspect"
	if op in Controls.LABELS: return "inspect_low"
	if op in Joinery.LABELS: return "inspect_low"
	if op in ["swap_cups","rinse_tip","fresh_rinse"]: return "wash_hands"
	if op in SmallTools.LABELS: return "inspect_low"
	if op in StudyAids.LABELS: return "read" if op in StudyAids.SHELF else "computer_observe"
	if op in Textiles.MAIL: return "read"
	if op in Textiles.LABELS: return "inspect_low"
	if op in ExhibitRoom.LABELS: return "inspect_low"
	if op in ["finish_day","keep_first"]: return "paint_inspect"
	if op in Folio.LABELS: return "computer_observe"
	if op in Penbox.LABELS: return "paint_inspect"
	if op in ["study_plant","clear_study"]: return "paint_inspect"
	if op in Friend.LABELS: return "paint_inspect"
	if op in Market.Gifts.LABELS or op in Market.LABELS or op in Dripper.LABELS or op in Ware.LABELS or op in Linen.LABELS or op in Garden.LABELS: return "inspect_low"
	if op in Bedside.LABELS: return Bedside.pose(op)
	if op in Sketch.LABELS: return "paint_inspect"
	if op in Prints.LABELS: return "paint_inspect" if op in ["print_piece","clear_piece"] else "read"
	if op in Books.LABELS: return "read"
	if op in Atelier.LABELS: return "paint_inspect"
	return POSES.get(op,"")


func sync_wall(delta:float) -> void:
	if not _ready or not _home._house.active: return
	if delta>0 and _state.get("dripper",{}).get("phase") in ["installed","enabled"] and Time.get_ticks_msec()>=_next_drip:
		_next_drip=Time.get_ticks_msec()+5000
		if available():
			var candidate:=_state.duplicate(true)
			if Dripper.deliver(candidate,fixtures(),int(Time.get_unix_time_from_system())): _save(candidate)
	_wall_delay-=delta
	if delta>0 and _wall_delay>0: return
	_wall_delay=0.25
	# Read-only for this pass. Never retain across layout edits or door transitions.
	var current := fixtures()
	Still.sync(_home,_state,current)
	Pieces.sync(_home,_state.get("pieces",{}),current)
	Visitors.sync(_home,_state)
	Outside.sync(_home,_state,current)
	StudyAids.sync(_home,_state,current)
	Controls.sync(_home,current)
	Joinery.sync(_home,_state,current)
	SmallTools.sync(_home,_state,current)
	ExhibitRoom.sync(_home,_state,current)
	Textiles.sync(_home,_state.get("textiles",Textiles.initial()),current)
	Linen.sync(_home)
	if _state.has("folio"): Folio.sync(_home,_state,current)
	if not _state.objects.is_empty(): Exhibits.sync(_home,_state.objects,current)
	if not _state.garden.pots.is_empty():
		var growing:={}
		var now:=int(Time.get_unix_time_from_system())
		for uid in _state.garden.pots:
			growing[uid]=Garden.state(_state.garden.pots[uid],now)
			var drip:Dictionary=_state.get("dripper",{})
			if drip.get("uid")==uid and drip.phase in ["installed","enabled","fault"]:
				growing[uid].drip=drip.phase
				growing[uid].level=ceili(drip.water/28800.)
		Garden.Flowers.sync(_home,growing,current,_state.get("small_tools",{}).get("pot",{}))
	Bedside.sync(_home,_state.bedside)
	Sketch.sync(_home,_state.sketch,delta==0)
	if delta==0 or not _state.atelier.walls.is_empty(): Atelier.sync(_home,_state.atelier,_state.rev)
	if not _state.prints.pieces.is_empty(): Prints.sync(_home,_state,current)


func illustrate_menu(view:Dictionary) -> void:
	if not available(): return
	for recipe in view.get("recipes",[]):
		var png:=Prints.image(_state,"recipes",recipe.recipe_id)
		if png!="": recipe.cover=png


func exhibit(uid:String) -> Dictionary:
	if not available() or fixtures().get(uid,{}).get("role")!="gallery": return {}
	return {"rev":_state.rev,"frames":Atelier.public_frames(_state.atelier,uid)}


func mark_art(uid:String,rev:int,id:String,pos:Vector2,text:String) -> bool:
	if rev!=_state.rev or not available() or fixtures().get(uid,{}).get("role")!="gallery": return false
	var next:=_state.duplicate(true)
	return Atelier.annotate(next.atelier,uid,id,pos,text) and _save(next)


func _printed_library() -> Dictionary:
	return Prints.reading(_state,_home.autonomy.kitchen.ledger)


func browse_book(uid:String,id:String,page:int) -> Dictionary:
	if not available() or fixtures().get(uid,{}).get("role")!="shelf":
		return {}
	var library:=_printed_library()
	var view:=Books.guest(library,id,page)
	if view.has("content"):
		var rid:String=library.catalog[id].get("recipe_id","")
		var png:=Prints.image(_state,"books",id) if rid=="" else Prints.image(_state,"recipes",rid)
		if png!="": view.cover=png
	view.rev=_state.rev
	return view


func edit_book(uid:String,rev:int,op:String,id:String,page:int,body:Dictionary) -> bool:
	if not available() or rev!=_state.rev or fixtures().get(uid,{}).get("role")!="shelf":
		return false
	var next:=_state.duplicate(true)
	var library:Dictionary=next.library if op=="add" else _printed_library()
	if not Books.edit(library,op,id,page,body): return false
	Prints.commit_reading(next,library)
	if op=="remove": next.prints.books.erase(id)
	return _save(next)


func packed_catalog() -> Array:
	if not available(): return []
	return Packed.catalog(_home._house.neighbors.layouts,_state.objects)


func withdraw_packed(uid:String,id:String) -> bool:
	for row in packed_catalog():
		if row.uid!=uid or row.get("offer",{}).get("id")!=id: continue
		var next:=_state.duplicate(true)
		next.objects.erase(id)
		return _save(next)
	return false


func guest(uid: String, op: String, arg: String, text: String) -> bool:
	if not available():
		return false
	var places := fixtures()
	var f: Dictionary = places.get(uid,{})
	if f.is_empty():
		return false
	var next := _state.duplicate(true)
	match op:
		"offer":
			if f.role!="cabinet" or not f.shared or _occupied(uid,1) or _slot(next,uid,1)!="" or not _make(next,arg,text,uid,1,"guest"):
				return false
		"withdraw":
			if not f.shared or arg.is_empty() or _slot(next,uid,1)!=arg or not next.objects[arg].offered:
				return false
			next.objects.erase(arg)
		"feedback":
			if f.role not in ["desk","archive"] or not Study.feedback(next.folders,arg,text):
				return false
		_:
			return false
	return _save(next)


func _atelier_view() -> Dictionary:
	var out:=Atelier.context(_state.atelier,_home.art_studio.paintings(true))
	out.penbox=Penbox.context(_state.atelier.get("penbox",Penbox.empty()))
	return out


func _change(next: Dictionary, f: Dictionary, order: Dictionary) -> bool:
	var op = order.get("op")
	if op in Still.LABELS:return Still.change(next,fixtures(),f,order)
	if op in Pieces.LABELS: return Pieces.change(next,f,order)
	if op in Anniversaries.LABELS: return Anniversaries.change(_home,next,f,order)
	if op in Visitors.LABELS: return Visitors.change(_home,next,f,order)
	if op in Outside.LABELS: return Outside.change(_home,next,f,order)
	if op in Controls.LABELS: return Controls.change(next,f,op)
	if op in Penbox.LABELS: return Penbox.change(_home,next,f,order)
	if op in ["desk_copy","erase_detail"] and next.get("study_aids",{}).get("pins",{}).has(f.uid): return false
	if op in Folio.LABELS: return Folio.change(_home,next,f,order)
	if op in ExhibitRoom.LABELS: return ExhibitRoom.change(_home,next,f,order)
	if op in Textiles.LABELS: return Textiles.change(_home,next,f,order)
	if op in StudyAids.LABELS: return StudyAids.change(_home,next,f,order)
	if op in SmallTools.LABELS: return SmallTools.change(_home,next,f,order)
	if op in Joinery.LABELS: return Joinery.change(_home,next,f,order)
	if op in Friend.LABELS: return Friend.change(_home,next,f,order)
	if op in Dripper.LABELS: return Dripper.change(next,f,order)
	if op in Garden.LABELS: return SmallTools.garden_change(next,f,order)
	if op in Linen.LABELS: return Linen.change(next.linen,f,order,int(Time.get_unix_time_from_system()))
	if op in Bedside.LABELS: return Bedside.change(_home,next.bedside,f,order)
	if op in Sketch.LABELS: return Sketch.change(_home,next.sketch,f,order)
	if op in Prints.LABELS:
		return Prints.change(next,f,order,_home.autonomy.kitchen.ledger)
	if op in Atelier.LABELS:
		var sources:Array=_home.art_studio.paintings(true) if op in ["frame_art","compare_ink"] else []
		return Atelier.change(next.atelier,f,order,sources)
	if op in Books.LABELS:
		var library:=_printed_library()
		var prior:String=library.held
		if not Books.change(library,f.role,order): return false
		if not StudyAids.pickup(next,f,library,prior): return false
		Prints.commit_reading(next,library)
		return true
	if f.role in ["desk","archive"]:
		if op=="preview":
			var trial: Dictionary=next.folders.duplicate(true)
			var query: Dictionary=order.duplicate(true)
			query.op="publish"
			if not Study.change(trial,f.role,query):
				return false
			var version:Dictionary=trial[query.folder].releases.back()
			next.trial=Study.run(version,visible_items(),"").left(600)
			var draft:Dictionary=next.folders[query.folder].drafts.back()
			var runs:Array=draft.get("trials",[])
			runs.append({"mode":version.mode,"kind":version.kind,"sort":version.sort,
				"title":version.title,"at":Time.get_datetime_string_from_system(),"result":next.trial})
			draft.trials=runs.slice(-8)
			return true
		return Study.change(next.folders,f.role,order)
	if op=="sit":
		return f.role=="seat"
	if f.role not in ["cabinet","display"]:
		return false
	if op=="resize":
		var size = order.get("slots")
		if not (size is int or size is float) or size!=int(size) or size<1 or size>8 or size==f.slots:
			return false
		for row in next.objects.values()+_vessels().values()+_merchandise().values():
			if row.at==f.uid and row.slot>size:
				return false
		if not next.has("capacities"):
			next.capacities={}
		next.capacities[f.uid]=int(size)
		return true
	if op=="craft":
		return f.role=="cabinet" and _make(next,order.get("kind"),order.get("name"),"hand",0,"resident")
	var id = order.get("object_id")
	if not id is String or not next.objects.has(id):
		return false
	var obj: Dictionary = next.objects[id]
	if op=="take":
		if obj.at!=f.uid:
			return false
		obj.at="hand"
		obj.erase("placed")
		obj.slot=0
		obj.offered=false
		return true
	var pos = order.get("slot")
	if not (pos is int or pos is float) or pos!=int(pos) or pos<1 or pos>f.slots:
		return false
	if (op!="show" if f.role=="display" else op!="put") or obj.at!="hand" or _occupied(f.uid,int(pos)) or _slot(next,f.uid,int(pos))!="":
		return false
	if (f.role=="display" or (f.shared and pos==1)) and order.get("share")!=true:
		return false
	obj.at=f.uid
	obj.slot=int(pos)
	ExhibitRoom.moved(next,f.uid,id,int(pos))
	return true


func test_order(room: String, item: String, order: Dictionary, decision: String, pose: String) -> Dictionary:
	if not available() or decision.is_empty() or _state.used.has(decision) or order.get("rev") != _state.rev:
		return {}
	var f: Dictionary = fixtures().get(order.get("uid"),{})
	if f.is_empty() or f.room_id!=room or f.item_id!=item or pose.is_empty() or self.pose(order.get("op"))!=pose:
		return {}
	if order.get("install_id","")!=f.install_id: return {}
	if order.op in Controls.MOVES and f.get("opened",true)==false: return {}
	if _home.autonomy.kitchen.ledger.already_used(decision): return {}
	if order.op in Textiles.MAIL:
		if f.role!="gallery" or not _home.foyer.handle_tray(order,decision,false): return {}
		return {"mail_action":true}
	if order.op in Market.LABELS or order.op in Market.Gifts.LABELS:
		if not Market.transact(self,_home.autonomy.kitchen.ledger,f,order,decision,false): return {}
		return {"shop":f}
	if order.op in Ware.LABELS:
		if order.op=="shelve_bowl":
			var slot=order.get("slot")
			if not Ware._integer(slot,1,f.slots) or _slot(_state,f.uid,int(slot))!="": return {}
		if not _home.autonomy.kitchen.ledger.cupboard(f,order,decision,false): return {}
		return {"cupboard":f}
	if order.op=="wear_look": return Bedside.wear(_home,_state.bedside,f,order)
	if order.op in ["list_missing","cancel_list"]:
		if f.role!="cookbook" or not _home.autonomy.kitchen.ledger.shopping(order,decision,false): return {}
		return {"shopping":true}
	var next := _state.duplicate(true)
	return next if _change(next,f,order) else {}


func finish(room: String, item: String, order: Dictionary, decision: String, pose: String) -> bool:
	var next := test_order(room,item,order,decision,pose)
	if next.is_empty():
		return false
	if next.has("mail_action"): return _home.foyer.handle_tray(order,decision,true)
	if next.has("shop"): return Market.transact(self,_home.autonomy.kitchen.ledger,next.shop,order,decision,true)
	if next.has("cupboard"): return _home.autonomy.kitchen.ledger.cupboard(next.cupboard,order,decision,true)
	if next.has("wear"): return _home.appearance.respond(next.wear).get("ok",false)
	if next.get("shopping")==true:
		return _home.autonomy.kitchen.ledger.shopping(order,decision,true)
	if order.op in Controls.LABELS:
		var node:Node3D=_home.character.fitting
		if not is_instance_valid(node) or node.get_meta("uid")!=order.uid: return false
		if node.get_meta("level")!=(1. if next.fittings[order.uid] else 0.): return false
	if order.op in Joinery.LABELS and not Joinery.final_readback(_home,next,order): return false
	if order.op in ["plant_seed","lift_pot"] and next.get("dripper",{}).get("phase") in ["installed","enabled"]:
		if not Dripper._fits(next,fixtures().get(next.dripper.uid,{}),next.dripper): next.dripper.phase="fault"
	next.used[decision]=true
	next.last={"decision":decision,"op":order.op,"uid":order.uid,"at":Time.get_datetime_string_from_system()}
	if next.has("trial"):
		next.last.preview=next.trial
		next.erase("trial")
	return _save(next)


# A receipt is a statement about one committed operation, never a copy of private content.
func confirm_effect(order:Dictionary,decision:String) -> bool:
	var op:String=order.op
	if op in ["shelve_bowl","fetch_bowl"]:
		if not _home.autonomy.kitchen.ledger.already_used(decision): return false
		var bowl:Dictionary=_vessels().get(order.get("bowl"),{})
		return bowl.get("at")=="@hand" if op=="fetch_bowl" else bowl.get("at")==order.uid and bowl.get("slot")==order.slot
	if not _store.current() or not _state.used.has(decision): return false
	if _state.last.get("decision")!=decision or _state.last.uid!=order.uid or _state.last.op!=op: return false
	if op in Still.LABELS:
		var row:Dictionary=_state.keepsakes[order.object_id]
		if op=="use_keepsake":return row.at==order.uid and row.uses>0
		return row.at==order.uid and row.slot==order.slot if op=="place_keepsake" else row.at==""
	if op in Controls.LABELS:
		var f:Dictionary=fixtures().get(order.uid,{})
		return f.has("controls") and op not in f.controls
	if op in ["put","show","take"]:
		var obj:Dictionary=_state.objects.get(order.object_id,{})
		return obj.get("at")=="hand" if op=="take" else obj.get("at")==order.uid and obj.get("slot")==order.slot
	return op in ["sit","seat_read"]



func guest_keepsake(uid:String,rev:int,order:Dictionary)->bool:
	if not available() or rev!=_state.rev or not _home.character.facility_op.is_empty():return false
	var places:=fixtures()
	var next:=_state.duplicate(true)
	return Still.change(next,places,places.get(uid,{}),order,true) and _save(next)
