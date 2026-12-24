extends RefCounted

## Single writer on the room's main thread. The caller verifies decision,
## fixture and contact. Nothing here schedules movement, thought or a meal.
signal changed

const Extras := preload("res://scripts/integrations/kitchen_extras.gd")
const Prep := preload("res://scripts/integrations/shared_prep.gd")
const Cookbook := preload("res://scripts/integrations/cookbook.gd")
const Ware := preload("res://scripts/integrations/tableware.gd")
const Dining := preload("res://scripts/integrations/dining.gd")
const Pantry := preload("res://scripts/integrations/pantry.gd")
const MealReceipt := preload("res://scripts/integrations/meal_receipt.gd")

const INGREDIENTS := ["米饭", "面条", "鸡蛋", "豆腐", "蘑菇", "番茄", "草莓", "香蕉", "牛奶", "奶酪", "辣椒", "巧克力"]
const METHODS := ["拌", "煮", "炒", "煎"]
const FLAVORS := ["甜", "酸", "鲜", "辣", "奶香"]
const STRENGTH := ["00000", "00000", "00200", "00100", "00200", "02100", "21000", "20000", "10002", "00102", "00020", "20001"]
const LEVELS := [0, 40, 90, 150, 220, 300, 390, 490, 600, 720]
const QUALITY := ["出色", "成功", "小失手", "失败"]
const CLASSICS := {
	"炒:鸡蛋,番茄": "番茄炒蛋", "炒:米饭,鸡蛋,草莓,辣椒": "草莓辣椒蛋炒饭",
	"煮:香蕉,牛奶,巧克力": "香蕉巧克力奶", "煮:豆腐,蘑菇": "蘑菇豆腐汤",
	"煮:面条,鸡蛋,番茄": "番茄鸡蛋面", "炒:米饭,鸡蛋,蘑菇,番茄": "番茄蘑菇蛋炒饭",
	"煎:鸡蛋,奶酪": "奶酪煎蛋"
}
const OPS := {
	"stove": ["cook", "resume", "discard", "split"],
	"kitchen_sink": ["pour_water", "wash", "return", "wash_bowl"],
	"fridge": ["mark_recipe", "take_loaf", "take", "store", "serve", "discard_dish"],
	"dining_table": ["halve_loaf","carry_plate","eat", "simple", "sit", "arrange","park_bowl","lift_bowl"],
}
const FRIDGE_LIMIT := 12
const STOCK_LIMIT := 99
const STATE_LIMIT := 8 * 1024 * 1024

var _path := ""
var _digest := ""
var _state: Dictionary = {}
var _active: Dictionary = {}
var _awaiting_receipt:=false


func _error(reason: String) -> Dictionary:
	return {"ok": false, "error": reason}


func _whole(value: Variant, lo: int, hi: int) -> bool:
	return (value is int or value is float) and is_finite(value) and value >= lo and value <= hi and value == int(value)


func _new_state(initial: Dictionary) -> Dictionary:
	var seed := str(initial.get("seed", "矿泉水:1"))
	var supplied = initial.get("preferences", {})
	var avoid = initial.get("avoid", [])
	if not supplied is Dictionary or not avoid is Array:
		return {}
	var stock := {}
	for ingredient in INGREDIENTS:
		stock[ingredient] = 2
	var weights := {}
	for flavor in FLAVORS:
		var generated: int = (seed + ":" + flavor).sha256_text().left(8).hex_to_int() % 5 - 2
		var w = supplied.get(flavor, generated)
		if not _whole(w, -2, 2):
			return {}
		weights[flavor] = int(w)
	for ingredient in avoid:
		if not ingredient in INGREDIENTS:
			return {}
	return {
		"version": 1, "stock": stock, "xp": 0, "seed_digest": seed.sha256_text(),
		"preferences": weights, "preset_flavors": supplied.keys(), "avoid": avoid.duplicate(),
		"prep": {}, "pot": {}, "plates": [], "stored": [], "last": {}, "suggestion": {},
		"used": {}, "mastered": {}, "tasted": [], "opinions": {}, "recipes": []
	}


func _safe_path(create: bool) -> bool:
	var folder := _path.get_base_dir()
	var project := DirAccess.open("res://")
	if folder.get_base_dir() == ProjectSettings.globalize_path("res://data"):
		if project == null or project.is_link("data"):
			return false
		if not project.dir_exists("data") and (not create or project.make_dir("data") != OK):
			return false
	var root := DirAccess.open(folder.get_base_dir())
	if root == null or root.is_link(folder.get_file()):
		return false
	if not root.dir_exists(folder.get_file()):
		if not create or DirAccess.make_dir_absolute(folder) != OK:
			return false
		if OS.get_name() in ["macOS", "Linux"] and FileAccess.set_unix_permissions(folder, 448) != OK:
			return false
	var dir := DirAccess.open(folder)
	return dir != null and not dir.is_link(_path.get_file()) and not dir.dir_exists(_path.get_file())


func setup(path: String = "res://data/.kitchen/state.json", initial: Dictionary = {}, keep_seat:=false) -> void:
	_path = ProjectSettings.globalize_path(path)
	_state = {}
	_active = {}
	_digest = ""
	_awaiting_receipt=false
	if not _safe_path(true):
		return
	if not FileAccess.file_exists(_path):
		var fresh := _new_state(initial)
		if not fresh.is_empty():
			Pantry.initialize(fresh, true)
		if not fresh.is_empty() and _commit(fresh):
			changed.emit()
		return
	var f := FileAccess.open(_path, FileAccess.READ)
	if f == null or f.get_length() > STATE_LIMIT:
		return
	var text := f.get_as_text()
	f.close()
	var parser := JSON.new()
	if parser.parse(text) != OK or not parser.data is Dictionary:
		return
	var data: Dictionary = parser.data
	var checksum = data.get("_checksum")
	data.erase("_checksum")
	if not checksum is String or checksum != JSON.stringify(data).sha256_text() or not _valid(data):
		return
	# JSON has only one numeric type. Restore integral units for UI and API consumers.
	data.xp = int(data.xp)
	for key in ["stock", "preferences"]:
		for name in data[key]:
			data[key][name] = int(data[key][name])
	for plate in data.plates + data.stored + data.tasted:
		plate.halves = int(plate.halves)
	for batch in [data.prep, data.pot]:
		if not batch.is_empty():
			batch.servings = int(batch.servings)
	if not data.last.is_empty():
		data.last.xp_gain = int(data.last.xp_gain)
	_digest = text.sha256_text()
	Pantry.initialize(data, false)
	if keep_seat and data.get("dining",{}).get("resident_seated",false):
		if Dining.leave(data,"guest",_now()) and not _commit(data):return
	elif Dining.reset_presence(data, _now()) and not _commit(data):
		return
	_state = data
	changed.emit()


func _valid(data: Dictionary) -> bool:
	if not _whole(data.get("version"), 1, 1) or not _whole(data.get("xp"), 0, LEVELS[-1]):
		return false
	for key in ["stock", "preferences", "pot", "prep", "used", "mastered", "last", "suggestion", "opinions"]:
		if not data.get(key) is Dictionary:
			return false
	for key in ["recipes", "tasted", "plates", "stored", "avoid"]:
		if not data.get(key) is Array:
			return false
	for name in INGREDIENTS:
		if not _whole(data.stock.get(name), 0, STOCK_LIMIT):
			return false
	for name in FLAVORS:
		if not _whole(data.preferences.get(name), -2, 2):
			return false
	return (data.plates.size() <= 2 and data.stored.size() <= FRIDGE_LIMIT
			and data.get("meal_outbox", []) is Array and data.get("tap_meals", []) is Array and data.get("visit", {}) is Dictionary
			and Pantry.valid(data) and Dining.valid(data) and Prep.valid(data) and Cookbook.valid(data)
			and _valid_shopping(data) and Ware.valid(data) and Extras.valid(data))


func _valid_shopping(data:Dictionary) -> bool:
	if not data.has("shopping"): return true
	var paper=data.shopping
	if not paper is Dictionary or not paper.get("token") is String or paper.token.is_empty() or not paper.get("recipe_id") is String: return false
	if not paper.get("missing") is Array or paper.missing.is_empty(): return false
	var allowed:=_shortage(data,paper.recipe_id)
	for ingredient in paper.missing:
		if ingredient not in allowed or paper.missing.count(ingredient)!=1: return false
	return true


# A list is a request for one public recipe, never a reservation.
func _shortage(state:Dictionary,id:String) -> Array:
	var missing:=[]
	for recipe in Cookbook.shared(state):
		if recipe.recipe_id!=id: continue
		for name in recipe.ingredients+[recipe.side]:
			if name!="" and state.stock.get(name,0)==0: missing.append(name)
		break
	return missing


func already_used(decision:String) -> bool:
	return not _state.is_empty() and _state.used.has(decision.sha256_text())


func shopping(order:Dictionary,decision:String,commit:bool) -> bool:
	if _state.is_empty() or decision=="" or already_used(decision): return false
	var id=order.get("recipe_id")
	if not id is String or id=="": return false
	var next:=_state.duplicate(true)
	var prior:Dictionary=next.get("shopping",{})
	if order.op=="list_missing":
		var missing:=_shortage(next,id)
		if not prior.is_empty() or missing.is_empty() or not order.get("share") is bool or not order.share: return false
		if missing!=order.get("missing"): return false
		next.shopping={"token":_id(),"recipe_id":id,"missing":missing}
	elif order.op=="cancel_list":
		if prior.get("recipe_id")!=id or prior.token!=order.get("token"): return false
		next.erase("shopping")
	else: return false
	if not commit: return true
	next.used[decision.sha256_text()]=true
	return _save(next).ok


func cupboard(f:Dictionary,order:Dictionary,decision:String,commit:bool) -> bool:
	if not available() or not _active.is_empty() or decision.is_empty() or already_used(decision): return false
	var next:=_state.duplicate(true)
	if not Ware.change(next,f,order): return false
	if not commit: return true
	next.used[decision.sha256_text()]=true
	return _save(next).ok


func _commit(next: Dictionary) -> bool:
	if _awaiting_receipt: return false
	Ware.reconcile(_state,next)
	if not Ware.valid(next) or not Extras.valid(next): return false
	if next.has("shopping"):
		if not next.shopping is Dictionary or not next.shopping.get("recipe_id") is String or not next.shopping.get("token") is String or not next.shopping.get("missing") is Array:
			return false
		var missing:=_shortage(next,next.shopping.recipe_id)
		next.shopping.missing=next.shopping.missing.filter(func(food):return food in missing)
		if next.shopping.missing.is_empty(): next.erase("shopping")
	Prep.reconcile(_state, next, _now())
	if not Pantry.valid(next) or not Dining.valid(next) or not Prep.valid(next) or not Cookbook.valid(next) or not _valid_shopping(next):
		return false
	# Refuse to replace an externally changed file. Canonicalize numeric types
	# before computing the checksum because Godot reads JSON numbers as floats.
	var exists := FileAccess.file_exists(_path)
	if (not _safe_path(false) or (exists and FileAccess.get_sha256(_path) != _digest)
			or (not _digest.is_empty() and not exists)):
		_state = {}
		_active = {}
		changed.emit()
		return false
	var doc: Dictionary = JSON.parse_string(JSON.stringify(next))
	doc["_checksum"] = JSON.stringify(doc).sha256_text()
	var text := JSON.stringify(doc)
	if text.to_utf8_buffer().size() > STATE_LIMIT:
		return false
	var tmp := _path + "." + _id() + ".tmp"
	var f := FileAccess.open(tmp, FileAccess.WRITE)
	if f == null:
		return false
	var ok := OS.get_name() not in ["macOS", "Linux"] or FileAccess.set_unix_permissions(tmp, 384) == OK
	if ok:
		f.store_string(text)
		f.flush()
		ok = f.get_error() == OK
	f.close()
	var digest := text.sha256_text()
	if not ok or FileAccess.get_sha256(tmp) != digest or DirAccess.rename_absolute(tmp, _path) != OK:
		DirAccess.remove_absolute(tmp)
		return false
	_digest = digest
	_state = next
	return true


func _id() -> String:
	return Crypto.new().generate_random_bytes(10).hex_encode()


func _level(xp: int) -> int:
	return LEVELS.bsearch(xp, false)


func _parts(raw: Variant) -> Array:
	# The canonical ingredient order is independent of recipe names and servings.
	if not raw is Array or raw.is_empty() or raw.size() > 4:
		return []
	var result := []
	for name in INGREDIENTS:
		if name in raw:
			result.append(name)
	return result if result.size() == raw.size() else []


func _key(dish: Dictionary) -> String:
	return dish.method + ":" + ",".join(dish.ingredients)


func _prediction(dish: Dictionary) -> Dictionary:
	var taste := {}
	var score := 0
	for i in FLAVORS.size():
		var strength := 0
		for name in dish.ingredients:
			strength = maxi(strength, int(STRENGTH[INGREDIENTS.find(name)][i]))
		taste[FLAVORS[i]] = strength
		score += strength * int(_state.preferences[FLAVORS[i]])
	var hint := "可能合口" if score >= 3 else ("可能不太合口" if score <= -2 else "待品尝")
	var opinion: Dictionary = _state.opinions.get(Cookbook.taste_key(dish), {})
	if opinion.has("rating"):
		hint = "上次评价 · " + opinion.rating
	var texture: String = ["拌匀", "软嫩", "翻炒", "焦脆"][METHODS.find(dish.method)]
	return {"flavors": taste, "texture": texture, "hint": hint, "opinion": opinion}


func _serving(id: String, name: String, ingredients: Array, method: String, quality: String) -> Dictionary:
	return {"id": id, "name": name, "ingredients": ingredients, "method": method, "quality": quality, "halves": 2}


func _simple(id: String) -> Dictionary:
	return _serving(id, "家常简餐", [], "", "")


func available() -> bool:
	return not _state.is_empty()


func _now() -> int:
	return int(Time.get_unix_time_from_system())


func _save(next: Dictionary) -> Dictionary:
	if not _commit(next):
		return _error("write_failed")
	changed.emit()
	return {"ok":true}


func visit() -> Dictionary:
	var paper: Dictionary = _state.get("visit", {})
	return paper.duplicate() if paper.get("until", 0) > _now() else {}


func suggest_visit(room: String, item: String) -> Dictionary:
	if not available() or room.is_empty() or item.is_empty():
		return _error("unavailable")
	var next := _state.duplicate(true)
	var previous := visit()
	if not previous.is_empty():
		if previous.room_id != room or previous.item_id != item:
			return _error("existing_visit")
		next.erase("visit")
	else:
		next.visit = {"room_id":room, "item_id":item, "author":"guest", "until":_now() + 3600}
	return _save(next)


func prep_action(author: String, order: Dictionary) -> Dictionary:
	if not available():
		return _error("unavailable")
	if not _active.is_empty() and order.get("action") not in ["cancel","decline","arrange"]:
		return _error("kitchen_busy")
	if author == "resident" and order.get("action") == "ask" and order.get("kind") == "deliver":
		var parts := {"op":"take"}
		var reason := _prepare(parts,order)
		if reason != "":
			return _error(reason)
		order = order.duplicate()
		order.ingredients = parts.ingredients
	var next := _state.duplicate(true)
	var result := Prep.act(next,author,order,_now())
	return _save(next) if result.ok else result


func dining_action(author: String, order: Dictionary) -> Dictionary:
	if not available() or author not in ["guest", "resident"]:
		return _error("unavailable")
	# Resident presence comes from actual arrival. Never trust a side field to seat her.
	if author == "resident" and order.get("action") == "sit":
		return _error("arrival_required")
	if (order.get("action") in ["offer", "take", "return"]
			and _active.get("op") in ["store","serve","cook","resume","discard_dish","eat","arrange"]):
		return _error("kitchen_busy")
	var next := _state.duplicate(true)
	var result := Dining.act(next, author, order, _now())
	return _save(next) if result.get("ok") == true else result


func depart(author: String) -> void:
	if not available() or not _state.has("dining"):
		return
	if not _state.dining.get(author + "_seated", false):
		return
	var next := _state.duplicate(true)
	if Dining.leave(next, author, _now()):
		_save(next)


func _verified_extra() -> bool:
	if not _safe_path(false) or not FileAccess.file_exists(_path): return false
	var file:=FileAccess.open(_path,FileAccess.READ)
	if not file or file.get_length()>STATE_LIMIT: return false
	var text:=file.get_as_text()
	file.close()
	if text.sha256_text()!=_digest: return false
	var readback=JSON.parse_string(text)
	return readback is Dictionary and Extras.confirm(readback,_state)


func public_recipes() -> Array:
	if _awaiting_receipt or not available() or not _safe_path(false) or not FileAccess.file_exists(_path) or FileAccess.get_sha256(_path)!=_digest:
		return []
	return Cookbook.shared(_state)


func together() -> bool:
	return available() and Dining._shared(_state.dining)


func snapshot() -> Dictionary:
	var result := {"available": false, "stock": {}, "level": 1, "xp": 0, "next_xp": LEVELS[1],
		"prep": {}, "pot": {}, "plates": [], "stored": [], "recipes": [], "suggestion": {}, "last": {}, "eating": {}}
	if _awaiting_receipt:
		result.pending_readback=true
		return result
	if _state.is_empty():
		return result
	result.available = true
	result.dining = Dining.view(_state, _now())
	result.collab = Prep.view(_state, _now())
	result.stock_sources = Pantry.sources(_state)
	for key in ["stock", "xp", "prep", "plates", "stored", "suggestion", "last"]:
		result[key] = _state[key]
	result.level = _level(int(_state.xp))
	result.next_xp = LEVELS[mini(result.level, LEVELS.size() - 1)]
	if not _state.pot.is_empty():
		result.pot = {"ingredients": _state.pot.ingredients, "method": _state.pot.method, "servings": _state.pot.servings,
				"side": _state.pot.get("side",""), "style": _state.pot.get("style","家常"),
				"stage": "烹饪中" if _active.get("op") in ["cook", "resume"] else "已关火"}
	if _active.get("op") == "wash" and not _active.ingredients.is_empty():
		result.prep = {"ingredients": _active.ingredients, "stage": "清洗中", "servings": _active.servings,
				"washed": _state.prep.get("washed",[]), "side":_state.prep.get("side","")}
	if _active.get("op") in ["eat", "simple"]:
		result.eating = _active.plate
	result.recipes = Cookbook.shared(_state)
	if _state.has("shopping"):
		for recipe in result.recipes:
			if recipe.recipe_id==_state.shopping.recipe_id:
				recipe.shopping=_state.shopping.duplicate(true)
	var view := result.duplicate(true)
	if _active.get("op") == "arrange" and view.plates.size() == 2 and view.plates[1].id == _active.plate.id:
		view.plates.reverse()
	# Keep the per-batch bookkeeping private. Views show counts by source.
	view.prep.erase("lots")
	for dish in view.plates + view.stored + [view.eating]:
		dish.erase("ingredient_lots")
	Ware.decorate(view,_state)
	return view


func context() -> Dictionary:
	if _awaiting_receipt and _verified_extra(): _awaiting_receipt=false
	var result := snapshot()
	if not result.available:
		return result
	for key in ["preferences", "avoid"]:
		result[key] = _state[key]
	result.recipes = result.recipes.slice(-12)
	if _state.has("shopping"): result.shopping=_state.shopping.duplicate(true)
	result.shortages={}
	for recipe in result.recipes:
		result.shortages[recipe.recipe_id]=_shortage(_state,recipe.recipe_id)
	result.tableware=_state.get("tableware",Ware.empty()).duplicate(true)
	result.visit = visit()
	result.dining.messages = result.dining.messages.slice(-12)
	result.feedback_candidates = _state.tasted.duplicate(true)
	for plate in result.feedback_candidates:
		plate.erase("ingredient_lots")
		plate.prediction = _prediction(plate)
	result.saved_recipes = _state.recipes.slice(-12)
	Cookbook.context(_state,result)
	Extras.context(_state,result)
	result.opinions = _state.opinions.values().slice(-12)
	for dish in result.plates + result.stored + [result.suggestion, result.pot, result.last]:
		if not dish.is_empty() and not dish.ingredients.is_empty():
			dish.prediction = _prediction(dish)
	return result.duplicate(true)


func supply(order: Dictionary) -> Dictionary:
	if _state.is_empty():
		return _error("kitchen_unavailable")
	if order.get("op") == "prep":
		return prep_action("guest",order)
	if order.get("op") == "dining":
		return dining_action("guest", order)
	var next := _state.duplicate(true)
	match order.get("op"):
		"supply":
			var items = order.get("items")
			if order.has("shopping_token"):
				var paper:Dictionary=next.get("shopping",{})
				if paper.is_empty() or paper.token!=order.shopping_token: return _error("stale_recipe")
				var expected:={}
				for food in paper.missing: expected[food]=1
				if items!=expected: return _error("stale_recipe")
			if not items is Dictionary or items.is_empty() or items.size() > INGREDIENTS.size():
				return _error("invalid_supply")
			for name in items:
				if not name in INGREDIENTS or not _whole(items[name], 1, STOCK_LIMIT):
					return _error("invalid_supply")
				var held := 0
				if name in next.prep.get("ingredients", []):
					held = int(next.prep.servings)
				if int(next.stock[name]) + int(items[name]) + held > STOCK_LIMIT:
					return _error("stock_full")
				next.stock[name] += int(items[name])
			Pantry.supply(next, items, _id())
		"suggest":
			var ingredients := _parts(order.get("ingredients"))
			if ingredients.is_empty() or not order.get("method") in METHODS:
				return _error("invalid_recipe")
			next.suggestion = {"ingredients": ingredients, "method": order.method, "author":"guest"}
		"meal":
			if next.stored.size() >= FRIDGE_LIMIT:
				return _error("fridge_full")
			var dish := _simple(_id())
			dish.origin = "guest"
			next.stored.append(dish)
		_:
			return _error("invalid_operation")
	if not _commit(next):
		return _error("write_failed")
	changed.emit()
	return {"ok": true}


func _plate(items: Array, id: Variant) -> Dictionary:
	if not id is String or id.is_empty():
		return {}
	for plate in items:
		if plate.id == id:
			return plate
	return {}


func _prepare(order: Dictionary, spec: Dictionary) -> String:
	var prep: Dictionary = _state.prep
	var raw = spec.get("ingredients", [])
	if not raw is Array:
		return "invalid_recipe"
	var ingredients := _parts(raw)
	if not raw.is_empty() and ingredients.is_empty():
		return "invalid_recipe"
	var count = spec.get("servings", prep.get("servings", 1))
	if not _whole(count, 1, 2):
		return "invalid_servings"
	if not prep.is_empty():
		if order.op == "take" or (not ingredients.is_empty() and ingredients != prep.ingredients) or count != prep.servings:
			return "prep_occupied"
		ingredients = prep.ingredients
	elif ingredients.is_empty() and order.op != "wash":
		return "missing_ingredients"
	for name in ingredients:
		if name in _state.avoid:
			return "avoided_ingredient"
		if prep.is_empty() and _state.stock[name] < count:
			return "insufficient_stock"
	order.ingredients = ingredients
	order.servings = int(count)
	if order.op == "cook":
		if not spec.get("method") in METHODS:
			return "invalid_recipe"
		if _state.plates.size() + int(count) > 2:
			return "table_full"
		order.method = spec.method
		var side = spec.get("side",prep.get("side",""))
		if not side is String or (side != "" and (side not in ingredients or ingredients.size() < 2)):
			return "invalid_choice"
		order.side = side
		order.style = spec.get("style","家常")
		if order.style not in Prep.STYLES:
			return "invalid_choice"
	return ""


func _plan(kind: String, spec: Dictionary, decision_id: String) -> Dictionary:
	if _awaiting_receipt: return _error("readback_unknown")
	if _state.is_empty():
		return _error("kitchen_unavailable")
	if decision_id.strip_edges().is_empty() or decision_id.length() > 256 or not OPS.has(kind):
		return _error("invalid_request")
	if not _active.is_empty():
		return _error("kitchen_busy")
	if _state.used.has(decision_id.sha256_text()):
		return _error("already_processed")
	var op = spec.get("op")
	if spec.is_empty():
		op = {"kitchen_sink": "wash", "stove": "inspect", "fridge": "inspect", "dining_table": "simple"}[kind]
	elif not op in OPS[kind]:
		return _error("invalid_operation")
	var order := {"ok": true, "op": op, "decision_id": decision_id}
	if op in Extras.LABELS and op!="carry_plate":
		if not Extras.change(_state.duplicate(true),spec): return _error("kitchen_extra_changed")
		order.extra=spec.duplicate(true)
		return order
	if spec.has("bowl") or op in Ware.TABLE or op=="wash_bowl":
		if not Ware.check(_state,spec): return _error("invalid_vessel")
		order.vessel=spec.duplicate(true)
	if kind == "stove" and not _state.pot.is_empty() and op not in ["resume", "discard"]:
		return _error("pot_occupied")
	match op:
		"cook", "take", "wash":
			var reason := _prepare(order, spec)
			if not reason.is_empty():
				return _error(reason)
		"split":
			if _state.prep.is_empty() or _state.prep.ingredients.size() < 2:
				return _error("no_prep")
			var side = spec.get("side")
			if not side is String or (side != "" and side not in _state.prep.ingredients):
				return _error("invalid_choice")
			order.side = side
		"arrange":
			var plate := _plate(_state.plates, spec.get("id"))
			if plate.is_empty() or Dining.is_offered(_state,plate.id):
				return _error("dish_missing")
			if spec.get("style") not in Prep.STYLES:
				return _error("invalid_choice")
			order.plate = plate.duplicate(true)
			order.style = spec.style
		"return":
			if _state.prep.is_empty():
				return _error("no_prep")
		"resume", "discard":
			if _state.pot.is_empty():
				return _error("no_pot")
			if op == "resume" and _state.plates.size() + int(_state.pot.servings) > 2:
				return _error("table_full")
		"store", "serve", "eat", "discard_dish":
			var plate := _plate(_state.stored if op == "serve" else _state.plates, spec.get("id"))
			if op == "discard_dish" and plate.is_empty():
				plate = _plate(_state.stored, spec.get("id"))
			if plate.is_empty():
				return _error("dish_missing")
			if Dining.is_offered(_state, plate.id):
				return _error("dish_offered")
			if op == "serve" and _state.plates.size() >= 2:
				return _error("table_full")
			if op == "store" and _state.stored.size() >= FRIDGE_LIMIT:
				return _error("fridge_full")
			if op == "eat":
				var halves = spec.get("halves", plate.halves)
				if not _whole(halves, 1, int(plate.halves)):
					return _error("invalid_portion")
				order.halves = int(halves)
			order.plate = plate.duplicate(true)
		"simple":
			if spec.has("id") or spec.has("halves") or spec.has("ingredients"):
				return _error("invalid_portion")
			order.plate = _simple("simple")
			order.plate.origin = "simple"
		"sit":
			if spec.size() != 1:
				return _error("invalid_operation")
	return order


func check(kind: String, spec: Dictionary, decision_id: String) -> Dictionary:
	var order := _plan(kind, spec, decision_id)
	return {"ok": true} if order.ok else order


func begin(kind: String, spec: Dictionary, decision_id: String) -> Dictionary:
	var order := _plan(kind, spec, decision_id)
	if not order.ok:
		return order
	if order.op in ["cook", "resume"]:
		var next := _state.duplicate(true)
		if order.op == "cook":
			var lots := Pantry.take(next, order)
			# Draw once and keep the unfinished batch, even across a crash.
			var rng := RandomNumberGenerator.new()
			rng.randomize()
			var main: Array = order.ingredients.duplicate()
			main.erase(order.side)
			next.pot = {"method":order.method, "ingredients":main, "side":order.side, "style":order.style,
					"lots":lots, "batch":_id(),
					"servings": order.servings, "roll": rng.randi_range(1, 100)}
		next.used[decision_id.sha256_text()] = true
		if not _commit(next):
			return _error("write_failed")
	if kind == "dining_table" and order.op not in ["arrange","park_bowl","lift_bowl","carry_plate","halve_loaf"]:
		var seating := _state.duplicate(true)
		var current := Dining.view(seating, _now())
		if not current.resident_seated:
			var seated := Dining.act(seating, "resident", {"op":"dining","action":"sit","rev":current.rev}, _now())
			if not seated.ok:
				return seated
			if not _commit(seating):
				return _error("write_failed")
	_active = order
	changed.emit()
	return {"ok": true}


func interrupt(decision_id: String) -> void:
	if _active.get("decision_id") == decision_id:
		_active = {}
		depart("resident")
		changed.emit()


func _resolve(pot: Dictionary, level: int) -> Dictionary:
	var method := METHODS.find(pot.method)
	var chance := clampi(78 + 4 * (level - 1) - method * 5 - (pot.ingredients.size() - 1) * 6, 30, 96)
	var roll := int(pot.roll)
	var index := 0
	if roll > chance + ceili((100 - chance) / 2.0):
		index = 3
	elif roll > chance:
		index = 2
	elif roll > floori(chance / 4.0):
		index = 1
	var reason := ""
	if index == 2:
		reason = ["拌料出水", "煮得过软", "锅底有点焦", "有些粘锅"][method]
	elif index == 3:
		reason = ["调味失衡", "煮成一团", "炒糊了", "煎焦了"][method]
	return {"quality": QUALITY[index], "reason": reason, "chance": chance}


func _serve_cooked(next: Dictionary) -> void:
	var pot: Dictionary = next.pot
	var result := _resolve(pot, _level(int(next.xp)))
	var key := _key(pot)
	var dish_name: String = CLASSICS.get(key, pot.method + "·" + "、".join(pot.ingredients))
	var gain := 10
	if result.quality == "失败":
		gain = 4
	elif result.quality == "小失手":
		gain = 6
	elif not next.mastered.has(key):
		gain += 4
		next.mastered[key] = true
	gain = mini(gain, int(LEVELS[-1]) - int(next.xp))
	next.xp += gain
	next.last = {"name": dish_name, "ingredients": pot.ingredients, "method": pot.method,
			"quality": result.quality, "reason": result.reason, "xp_gain": gain}
	next.last.side = pot.get("side","")
	next.last.style = pot.get("style","家常")
	Cookbook.record_trial(next, pot)
	if result.quality != "失败":
		for _i in int(pot.servings):
			var serving := _serving(_id(), dish_name, pot.ingredients, pot.method, result.quality)
			serving.origin = "resident"
			serving.side = next.last.side
			serving.style = next.last.style
			serving.batch = pot.get("batch", "legacy")
			serving.ingredient_lots = pot.get("lots", {}).duplicate(true)
			next.plates.append(serving)
	next.pot = {}


func _eat(next: Dictionary, order: Dictionary) -> int:
	var plate := _plate(next.plates, order.plate.id)
	var is_meal: bool = plate.ingredients.size() != 1 or plate.get("side","") != "" or "米饭" in plate.ingredients or "面条" in plate.ingredients
	if not plate.ingredients.is_empty() and _plate(next.tasted, plate.id).is_empty():
		next.tasted.append(plate.duplicate(true))
		next.tasted = next.tasted.slice(-8)
	plate.halves -= order.halves
	if plate.halves <= 0:
		next.plates.erase(plate)
	return (20 if is_meal else 10) * int(order.halves)


func finish(decision_id: String, evidence: Dictionary = {}) -> Dictionary:
	if _active.get("decision_id") != decision_id or _state.is_empty():
		return _error("no_matching_activity")
	var order := _active
	var next := _state.duplicate(true)
	var result := {"ok": true}
	if order.has("extra") and not Extras.change(next,order.extra):
		interrupt(decision_id)
		return _error("kitchen_extra_changed")
	if order.has("vessel") and not Ware.finish(next,order.vessel):
		interrupt(decision_id)
		return _error("vessel_changed")
	match order.op:
		"take", "wash":
			if not order.ingredients.is_empty():
				var tray: Dictionary = next.prep.duplicate(true)
				var lots := Pantry.take(next, order)
				tray.merge({"stage": "已取料" if order.op == "take" else "已清洗",
						"ingredients": order.ingredients, "servings": order.servings, "lots":lots}, true)
				if order.op == "wash":
					tray.washed = order.ingredients.duplicate()
				next.prep = tray
		"split":
			next.prep.side = order.side
			next.prep.split_by = "resident"
		"arrange":
			var plate := _plate(next.plates,order.plate.id)
			plate.style = order.style
			plate.arranged_by = "resident"
		"return":
			Pantry.put_back(next)
		"discard_dish":
			next.plates.erase(order.plate)
			next.stored.erase(order.plate)
		"cook", "resume":
			_serve_cooked(next)
			result.trial_id=next.trials.back().trial_id
		"discard":
			next.pot = {}
		"store", "serve":
			var source: Array = next.plates if order.op == "store" else next.stored
			var dest: Array = next.stored if order.op == "store" else next.plates
			if dest.size() >= (FRIDGE_LIMIT if order.op == "store" else 2):
				interrupt(decision_id)
				return _error("fridge_full" if order.op == "store" else "table_full")
			source.erase(order.plate)
			dest.append(order.plate)
		"eat":
			result.satiety = _eat(next, order)
		"simple":
			result.satiety = 40
	if result.has("satiety"):
		var foods: Array = order.plate.get("ingredients", []).duplicate()
		if order.plate.get("side", "") != "": foods.append(order.plate.side)
		var groups: Array = []
		for food in foods:
			var group := "主食" if food in ["米饭","面条"] else ("蛋白" if food in ["鸡蛋","豆腐","牛奶","奶酪"] else ("果蔬" if food in ["番茄","蘑菇","香蕉","草莓","辣椒"] else "甜点"))
			if group not in groups: groups.append(group)
		if order.op == "simple": groups = ["简餐"]
		result.meal_groups = groups
		evidence.meal_groups = groups
		Dining.resident_meal(next, _now())
		if evidence.get("decision_id") == decision_id:
			MealReceipt.append(next, _path.get_base_dir().get_base_dir(), evidence, result.satiety)
	next.used[decision_id.sha256_text()] = true
	_active = {}
	if not _commit(next):
		result = _error("write_failed")
	elif order.has("extra") and not _verified_extra():
		_awaiting_receipt=true
		result=_error("readback_unknown")
	changed.emit()
	return result


func feedback(info: Dictionary) -> Dictionary:
	if _state.is_empty():
		return _error("kitchen_unavailable")
	var next := _state.duplicate(true)
	var result := Cookbook.feedback(next, info)
	return _save(next) if result.ok else result
