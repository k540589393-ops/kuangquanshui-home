extends RefCounted
## A visual layer over the existing nine-room layout. No paths, code, transforms
## or gameplay properties are accepted in a design.
signal changed

const Store := preload("res://scripts/integrations/lounge_store.gd")
const PATH := "res://data/.appearance/state.json"
const ROOMS := {
	"main_room":"猫咪客厅", "study":"电脑书房", "library":"阅读室", "studio":"画室",
	"gallery":"照片廊", "workshop":"手作收纳室", "bedroom":"卧室", "kitchen":"厨房", "bathroom":"洗浴间"
}
const CATALOG := {
	"architecture":{"sea":"海盐木屋", "barn":"藏画仓", "alcove":"暖杏拱龛", "lattice":"格扇和室"},
	"furniture":{"sea":"海盐原木", "walnut":"胡桃蓝金", "sherbet":"薄荷奶杏", "midnight":"靛蓝星夜"},
	"person":{"sea":"晴蓝短发", "pixel":"像素短发", "clay":"软陶圆脸", "moonhair":"蓝鲸长发", "sketch":"画室缎带"},
	"outfit":{"apron":"蓝鲸围裙", "toggle":"木扣外套", "moonlace":"海盐围裙", "cape":"月牙披肩"},
	"light":{"sea":"海盐白昼", "dawn":"玫瑰晨曦", "sunset":"琥珀落日", "moon":"蓝调月光"}
}
const PIECES := {
	"hair":{"base":"跟随人物","bob156":"齐刘海内收短发"},
	"blouse":{"base":"原款内搭","puff155":"奶白泡袖衫"},
	"skirt":{"base":"原款裙装","wrap155":"浅紫斜裹裙"},
	"shoes":{"base":"原款鞋子","navy":"藏蓝平底鞋"},
	"anklet":{"base":"不戴踝带","foam154":"海沫方扣踝带"}}
const DEFAULTS := {"hair":"base","blouse":"base","skirt":"base","shoes":"base","anklet":"base"}
const RUGS := ["match","sea","walnut","sherbet","midnight"]
const LOCAL := ["architecture", "furniture"]
const GLOBAL := ["person", "outfit", "light"]
const PATTERNS := ["plain","stripe","wave","star"]
const LIMIT := 48
var _store := Store.new()
var _state := {}
var allowed: Callable


func setup(path := PATH) -> void:
	var loaded = _store.load_state(path)
	if not loaded is Dictionary:
		return
	if loaded.is_empty():
		loaded = {"version":1,"rev":0,"designs":{},"rooms":{},"person":"sea","outfit":"apron","light":"sea"}
		for rid in ROOMS:
			loaded.rooms[rid] = {"architecture":"sea","furniture":"sea"}
	if not loaded.has("pieces") and loaded.get("version")==1:
		loaded.pieces=DEFAULTS.duplicate()
	if _valid(loaded):
		loaded.version = 1
		loaded.rev = int(loaded.rev)
		_state = loaded


func available() -> bool:
	return not _state.is_empty() and _store.current()


func snapshot() -> Dictionary:
	return _state.duplicate(true)


static func _valid_design(spec: Dictionary) -> bool:
	var slot = spec.get("slot")
	if not slot is String or not CATALOG.has(slot) or not spec.get("base") is String or not CATALOG[slot].has(spec.base):
		return false
	if not spec.get("colors") is Array or spec.colors.size() != 3 or not spec.get("pattern") in PATTERNS:
		return false
	if slot == "light" and spec.pattern != "plain":
		return false
	for tint in spec.colors:
		if not tint is String or tint.length() != 7 or not tint.begins_with("#") or not tint.is_valid_html_color():
			return false
	return true


static func _known(state: Dictionary, slot: String, id: Variant) -> bool:
	return id is String and (CATALOG[slot].has(id) or state.designs.get(id,{}).get("slot") == slot)


static func _valid(state: Dictionary) -> bool:
	if not state.get("pieces") is Dictionary or state.pieces.size()!=PIECES.size(): return false
	for part in PIECES:
		if not PIECES[part].has(state.pieces.get(part)): return false
	if state.size() != 8 or state.get("version") != 1 or typeof(state.get("rev")) not in [TYPE_FLOAT,TYPE_INT]:
		return false
	if state.rev < 0 or state.rev != int(state.rev) or not state.get("designs") is Dictionary or not state.get("rooms") is Dictionary:
		return false
	var count := {"guest":0, "resident":0}
	for id in state.designs:
		var d = state.designs[id]
		if not d is Dictionary or d.size() != 5 or not d.get("author") in count or not _valid_design(d):
			return false
		count[d.author] += 1
		if count[d.author] > LIMIT:
			return false
		var expected := _id(d.author,count[d.author])
		if not state.designs.get(expected) is Dictionary or state.designs[expected].get("author") != d.author:
			return false
	for slot in GLOBAL:
		if not _known(state,slot,state.get(slot)):
			return false
	if state.rooms.size() != ROOMS.size():
		return false
	for rid in ROOMS:
		var room = state.rooms.get(rid)
		if not room is Dictionary or room.size() != LOCAL.size()+int(room.has("rug")) or room.get("rug","match") not in RUGS:
			return false
		for slot in LOCAL:
			if not _known(state,slot,room.get(slot)):
				return false
	return true


static func _id(author: String, num: int) -> String:
	return ("r" if author == "resident" else "g") + "%02d" % num


static func title(slot: String, id: String) -> String:
	if CATALOG[slot].has(id):
		return CATALOG[slot][id]
	return ("矿泉水" if id.begins_with("r") else "玩家") + " · " + id.substr(1)


static func resolve(state: Dictionary, id: String) -> Dictionary:
	var d: Dictionary = state.designs.get(id,{})
	if d.is_empty():
		return {"base":id}
	return {"base":d.base, "colors":d.colors.duplicate(), "pattern":d.pattern}


func context() -> Dictionary:
	if not available() or (allowed.is_valid() and not allowed.call()):
		return {}
	# Only return finite swatches and identifiers, never arbitrary player text.
	var view := snapshot()
	view.available = true
	view.options = CATALOG.duplicate()
	view.options.merge(PIECES)
	view.patterns = PATTERNS
	view.remaining = LIMIT
	for id in view.designs:
		if view.designs[id].author == "resident":
			view.remaining -= 1
	return view


func respond(order: Dictionary) -> Dictionary:
	if not allowed.is_valid() or not allowed.call():
		return {"ok":false,"error":"unavailable"}
	return submit("resident", order)


func submit(author: String, order: Dictionary, preview := false) -> Dictionary:
	if not available() or author not in ["guest","resident"]:
		return {"ok":false,"error":"unavailable"}
	if order.get("rev") != _state.rev:
		return {"ok":false,"error":"stale_revision"}
	var next := snapshot()
	var changes = order.get("changes",{})
	var rid = order.get("room_id")
	if not changes is Dictionary or (rid != null and (not rid is String or (rid != "*" and not ROOMS.has(rid)))):
		return {"ok":false,"error":"invalid_selection"}
	changes = changes.duplicate()
	var keys := ["action","rev","room_id","changes"]
	var created := ""
	match order.get("action"):
		"apply":
			if changes.is_empty():
				return {"ok":false,"error":"empty"}
		"create":
			keys.append_array(["slot","base","colors","pattern","apply"])
			if not _valid_design(order) or not order.get("apply",false) is bool or changes.has(order.slot):
				return {"ok":false,"error":"invalid_design"}
			var spec := {"author":author,"slot":order.slot,"base":order.base,"colors":order.colors.duplicate(),"pattern":order.pattern}
			var count := 0
			for id in next.designs:
				if next.designs[id].author == author:
					count += 1
					if next.designs[id] == spec:
						created = id
			if created.is_empty():
				if count >= LIMIT:
					return {"ok":false,"error":"full"}
				created = _id(author,count+1)
				next.designs[created] = spec
			if order.get("apply",false):
				changes[order.slot] = created
		_:
			return {"ok":false,"error":"invalid_action"}
	for key in order:
		if not key in keys:
			return {"ok":false,"error":"invalid_field"}
	for slot in changes:
		if slot=="rug":
			if rid==null or changes[slot] not in RUGS: return {"ok":false,"error":"invalid_selection"}
			for room in ROOMS:
				if rid!="*" and room!=rid: continue
				if changes.rug=="match": next.rooms[room].erase("rug")
				else: next.rooms[room].rug=changes.rug
			continue
		if PIECES.has(slot):
			if not PIECES[slot].has(changes[slot]): return {"ok":false,"error":"invalid_selection"}
			next.pieces[slot]=changes[slot]
			continue
		if not slot is String or not CATALOG.has(slot) or not _known(next,slot,changes[slot]):
			return {"ok":false,"error":"invalid_selection"}
		if slot in LOCAL:
			if rid == null:
				return {"ok":false,"error":"missing_room"}
			for room in ROOMS:
				if rid == "*" or rid == room:
					next.rooms[room][slot] = changes[slot]
		else:
			next[slot] = changes[slot]
	if preview:
		return {"ok":true,"state":next}
	if next != _state:
		next.rev += 1
		if not _store.save(next):
			return {"ok":false,"error":"write_failed"}
		_state = next
		changed.emit()
	return {"ok":true,"rev":_state.rev,"id":created}
