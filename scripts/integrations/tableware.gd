extends RefCounted

# A single ledger owns clean, stored, in-use and dirty vessels. A dish
# reference lives here, never in a recipe, a saved copy of a plate or a log.
const LABELS := {"make_bowl":"制作餐具","shelve_bowl":"收进餐边柜","fetch_bowl":"取出餐具"}
const TABLE := ["park_bowl","lift_bowl","carry_plate"]
const FORMS := ["小碗","浅盘"]
const PATTERNS := ["素面","青点","双线","花瓣"]
const SPECIAL := ["@wash","@rack","@hand","@dish","@corner","@dirty","@guest"]
const LIMIT := 48


static func empty() -> Dictionary:
	return {"rev":0,"pieces":{}}


static func _integer(n,lo:int,hi:int) -> bool:
	return typeof(n) in [TYPE_FLOAT,TYPE_INT] and n==int(n) and n>=lo and n<=hi


static func _tint(s) -> bool:
	return s is String and s.length()==7 and s.begins_with("#") and s.is_valid_html_color()


static func _design(p:Dictionary) -> bool:
	var title=p.get("name")
	return title is String and not title.strip_edges().is_empty() and title.length()<=20 and not title.contains("\n") and not title.contains("\r") and p.get("form") in FORMS and p.get("pattern") in PATTERNS and _tint(p.get("color")) and _tint(p.get("rim"))


static func _dishes(data:Dictionary) -> Dictionary:
	var ids:={}
	for dish in data.plates+data.stored:
		ids[dish.id]=true
	var guest:Dictionary=data.get("dining",{}).get("plate",{})
	if not guest.is_empty(): ids[guest.id]=true
	return ids


static func valid(data:Dictionary) -> bool:
	if not data.has("tableware"): return true
	var w=data.tableware
	if not w is Dictionary or not _integer(w.get("rev"),0,2147483647) or not w.get("pieces") is Dictionary or w.pieces.size()>LIMIT: return false
	var seen:={}
	var dishes:=_dishes(data)
	for id in w.pieces:
		var p=w.pieces[id]
		if not id is String or not id.begins_with("ware_") or not p is Dictionary or not _design(p): return false
		if not p.get("at") is String or not p.get("dish") is String or not _integer(p.get("slot"),0,8): return false
		if p.at=="@dish":
			if not dishes.has(p.dish) or seen.has(p.dish): return false
			seen[p.dish]=true
		elif not p.dish.is_empty(): return false
		if p.at in ["@wash","@rack"]:
			if p.form!="浅盘" or p.get("spots")!=(0 if p.at=="@rack" else 3): return false
		if p.at in SPECIAL:
			if p.slot!=0: return false
			if p.at in ["@corner","@guest"]:
				if seen.has(p.at): return false
				seen[p.at]=true
				if p.at=="@guest" and not data.get("dining",{}).get("dirty",false): return false
		else:
			if not p.at.is_valid_identifier() or p.slot==0: return false
			var key:String=p.at+"/"+str(int(p.slot))
			if seen.has(key): return false
			seen[key]=true
	return true


static func occupied(data:Dictionary,uid:String,slot:int) -> bool:
	for p in data.get("market",{}).get("items",{}).values():
		if p.at==uid and p.slot==slot: return true
	for p in data.get("tableware",{}).get("pieces",{}).values():
		if p.at==uid and p.slot==slot: return true
	return false


static func at_dish(data:Dictionary,id:String) -> Dictionary:
	if id.is_empty(): return {}
	for p in data.get("tableware",{}).get("pieces",{}).values():
		if p.dish==id: return p
	return {}


static func _move(p:Dictionary,at:String,slot:=0,dish:="") -> void:
	p.at=at
	p.slot=slot
	p.dish=dish


static func change(next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var w:Dictionary=next.get("tableware",empty())
	if o.get("ware_rev")!=w.rev: return false
	var p:Dictionary=w.pieces.get(o.get("bowl"),{})
	match o.op:
		"make_bowl":
			if f.role!="test" or w.pieces.size()>=LIMIT or not _design(o): return false
			var id:="ware_"+Crypto.new().generate_random_bytes(8).hex_encode()
			p={"name":o.name.strip_edges(),"form":o.form,"pattern":o.pattern,"color":o.color,"rim":o.rim}
			_move(p,"@hand")
			w.pieces[id]=p
		"shelve_bowl":
			if f.role!="cabinet" or p.get("at") not in ["@hand","@rack"] or not _integer(o.get("slot"),1,f.slots): return false
			if occupied(next,f.uid,int(o.slot)) or (f.shared and o.slot==1 and o.get("share")!=true): return false
			_move(p,f.uid,int(o.slot))
		"fetch_bowl":
			if f.role!="cabinet" or p.get("at")!=f.uid: return false
			_move(p,"@hand")
		_: return false
	next.tableware=w
	return true


static func check(data:Dictionary,o:Dictionary) -> bool:
	var w:Dictionary=data.get("tableware",empty())
	var p:Dictionary=w.pieces.get(o.get("bowl"),{})
	if p.is_empty() or o.get("ware_rev")!=w.rev: return false
	match o.op:
		"park_bowl":
			if p.at!="@hand" or o.get("share")!=true: return false
			for other in w.pieces.values():
				if other.at=="@corner": return false
			return true
		"lift_bowl": return p.at=="@corner"
		"carry_plate": return p.at=="@dirty" and p.form=="浅盘" and p.get("spots",3)>0
		"wash_bowl": return p.at=="@wash" or (p.at=="@dirty" and p.form!="浅盘")
		"arrange":
			return p.at in ["@hand","@corner"] and o.get("share")==true and o.get("id") is String and at_dish(data,o.id).is_empty()
	return false


static func finish(data:Dictionary,o:Dictionary) -> bool:
	if not check(data,o): return false
	var p:Dictionary=data.tableware.pieces[o.bowl]
	if o.op=="arrange": _move(p,"@dish",0,o.id)
	elif o.op=="park_bowl": _move(p,"@corner")
	elif o.op=="carry_plate":
		p.spots=3
		_move(p,"@wash")
	elif o.op=="wash_bowl" and p.at=="@wash":
		if p.spots!=3: return false
		p.spots=0
		_move(p,"@rack")
	else: _move(p,"@hand")
	return true


static func reconcile(before:Dictionary,next:Dictionary) -> void:
	# Loading a valid ledger can close an interrupted visit before _state is assigned.
	# That presence-only save must preserve the vessel revision.
	if before.is_empty() or not next.has("tableware"): return
	var w:Dictionary=next.tableware
	var prior:Dictionary=before.get("tableware",empty())
	var dishes:=_dishes(next)
	var guest:String=before.get("dining",{}).get("plate",{}).get("id","")
	for p in w.pieces.values():
		if p.at=="@dish" and not dishes.has(p.dish):
			_move(p,"@guest" if p.dish==guest and next.get("dining",{}).get("dirty",false) else "@dirty")
		elif p.at=="@guest" and not next.get("dining",{}).get("dirty",false):
			_move(p,"@hand")
		if p.at=="@dirty" and p.form=="浅盘": p.spots=3
	if w.pieces!=prior.pieces: w.rev=int(prior.rev)+1


static func motif(p:Dictionary) -> Dictionary:
	return {"form":p.form,"pattern":p.pattern,"color":p.color,"rim":p.rim}


static func decorate(view:Dictionary,data:Dictionary) -> void:
	if not data.has("tableware"): return
	for p in data.tableware.pieces.values():
		if p.at=="@corner": view.corner=motif(p)
		elif p.at=="@guest": view.dining.used_bowl=motif(p)
		elif p.at=="@dish":
			for dish in view.plates+view.stored+[view.eating,view.dining.plate]:
				if dish.get("id")==p.dish: dish.vessel=motif(p)
