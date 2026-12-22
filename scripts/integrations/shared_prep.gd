extends RefCounted

## One invitation references existing food. Only the kitchen can commit its result.
const Pantry := preload("res://scripts/integrations/pantry.gd")
const Dining := preload("res://scripts/integrations/dining.gd")
const STYLES := ["家常", "花环", "双拼"]
const KINDS := ["deliver", "wash", "split", "plate"]


static func _whole(n: Variant) -> bool:
	return (n is int or n is float) and is_finite(n) and n >= 0 and n <= 9007199254740991 and int(n) == n


static func valid(data: Dictionary) -> bool:
	var c = data.get("collab", {})
	if not c is Dictionary or not _whole(c.get("rev", 0)) or not c.get("last", {}) is Dictionary:
		return false
	var req = c.get("request", {})
	if not req is Dictionary:
		return false
	if not req.is_empty():
		if (not req.get("id") is String or not _whole(req.get("until")) or req.get("kind") not in KINDS
				or not req.get("options") is Array or not req.get("ingredients") is Array
				or not req.get("name") is String or not req.get("dish") is String
				or not Dining._text(req.get("note"), true) or not _whole(req.get("servings"))
				or int(req.servings) not in [1,2]):
			return false
		for food in req.ingredients:
			if not data.stock.has(food) or req.ingredients.count(food) != 1:
				return false
		if req.ingredients.is_empty() or req.ingredients.size() > 4:
			return false
	var prep: Dictionary = data.prep
	var washed = prep.get("washed", [])
	if not washed is Array:
		return false
	for food in washed:
		if food not in prep.get("ingredients", []) or washed.count(food) != 1:
			return false
	var separate = prep.get("side", "")
	if separate != "" and (separate not in prep.get("ingredients", []) or prep.ingredients.size() < 2):
		return false
	for p in data.plates + data.stored + data.tasted + [data.pot, data.get("dining", {}).get("plate", {})]:
		if p.is_empty():
			continue
		var side = p.get("side", "")
		if p.get("style","家常") not in STYLES or (side != "" and (not data.stock.has(side)
				or p.get("ingredients", []).is_empty() or side in p.ingredients or p.ingredients.size() > 3)):
			return false
	return true


static func _plate(data: Dictionary, id: String) -> Dictionary:
	if Dining.is_offered(data, id):
		return {}
	for dish in data.plates:
		if dish.id == id and not dish.ingredients.is_empty():
			return dish
	return {}


static func _finish(c: Dictionary, action: String, value := "") -> void:
	c.last = {"kind":c.request.kind, "action":action, "value":value}
	c.request = {}


static func view(data: Dictionary, now: int) -> Dictionary:
	var c: Dictionary = data.get("collab", {})
	var result := {"rev":int(c.get("rev",0)), "last":c.get("last",{}).duplicate(),
			"request":c.get("request",{}).duplicate(true)}
	if not result.request.is_empty():
		result.request.until = int(result.request.until)
		result.request.servings = int(result.request.servings)
		if result.request.until <= now:
			_finish(result,"expired")
	return result


static func _guest_plate(data: Dictionary) -> Dictionary:
	var d: Dictionary = data.get("dining", {})
	return {} if d.get("packed",false) else d.get("plate",{})


# Reconcile in the same transaction as a transfer or an independent kitchen action.
# Washing one item leaves the rest in her basket, even if the guest stops.
static func reconcile(before: Dictionary, after: Dictionary, now: int) -> void:
	if before.is_empty():
		return
	var old: Dictionary = before.get("collab", {})
	var c: Dictionary = after.get("collab", {})
	if c != old:
		return # Explicit actions already updated the revision.
	var req: Dictionary = c.get("request", {})
	var changed: bool = (before.prep != after.prep or before.plates != after.plates
			or _guest_plate(before) != _guest_plate(after) or before.stock != after.stock
			or before.get("dining",{}).get("offer",{}) != after.get("dining",{}).get("offer",{}))
	if not req.is_empty():
		if now >= req.until:
			_finish(c, "expired")
			changed = true
		elif (req.kind == "plate" and _plate(before,req.dish) != _plate(after,req.dish)) or (
				req.kind != "plate" and (before.prep != after.prep or before.pot != after.pot)):
			_finish(c, "closed")
			changed = true
	if changed:
		c.rev = int(old.get("rev",0)) + 1
		after.collab = c


static func _ask(data: Dictionary, c: Dictionary, order: Dictionary, now: int) -> String:
	var kind = order.get("kind")
	var minutes = order.get("minutes",60)
	if kind not in KINDS or not _whole(minutes) or minutes < 1 or minutes > 1440:
		return "invalid_choice"
	if not c.request.is_empty():
		return "request_busy"
	if not Dining._text(order.get("note",""), true):
		return "invalid_text"
	var req := {"kind":kind, "id":"b%d" % (c.rev + 1), "name":"", "ingredients":[], "servings":1,
			"options":[], "note":order.get("note","").strip_edges(), "until":now + int(minutes)*60, "dish":""}
	var tray: Dictionary = data.prep
	match kind:
		"deliver":
			# Ingredient names, quantities, stock and exclusions preflighted by Kitchen.
			if not tray.is_empty() or not data.pot.is_empty() or not order.has("ingredients"):
				return "prep_occupied"
			req.ingredients = order.ingredients.duplicate()
			req.servings = int(order.get("servings",1))
		"plate":
			if not order.get("dish") is String:
				return "invalid_choice"
			var plate := _plate(data,order.dish)
			if plate.is_empty():
				return "dish_missing"
			req.name = plate.name
			req.dish = plate.id
			req.ingredients = plate.ingredients.duplicate()
			if plate.get("side","") != "":
				req.ingredients.append(plate.side)
			req.options = STYLES.duplicate()
		"wash", "split":
			if tray.is_empty():
				return "no_prep"
			req.ingredients = tray.ingredients.duplicate()
			req.servings = int(tray.servings)
			req.options = tray.ingredients.duplicate()
			if kind == "wash":
				if tray.stage == "已清洗":
					return "already_washed"
				for food in tray.get("washed",[]):
					req.options.erase(food)
			elif tray.ingredients.size() < 2 or tray.get("side","") != "":
				return "invalid_choice"
	if order.has("options"):
		if kind not in ["split","plate"] or not order.options is Array or order.options.is_empty():
			return "invalid_choice"
		for option in order.options:
			if option not in req.options or order.options.count(option) != 1:
				return "invalid_choice"
		req.options = order.options.duplicate()
	c.request = req
	return ""


static func _help(data: Dictionary, c: Dictionary, order: Dictionary) -> String:
	var req: Dictionary = c.request
	var value = order.get("value","")
	if req.kind == "deliver":
		if order.has("value") or not data.prep.is_empty() or not data.pot.is_empty():
			return "invalid_choice"
		for food in req.ingredients:
			if food in data.avoid or data.stock[food] < req.servings:
				return "insufficient_stock"
		var lots := Pantry.take(data,req)
		data.prep = {"stage":"已取料", "ingredients":req.ingredients.duplicate(), "servings":int(req.servings),
				"lots":lots, "delivered":true, "washed":[]}
	elif not value is String or value not in req.options:
		return "invalid_choice"
	elif req.kind == "plate":
		var plate := _plate(data,req.dish)
		if plate.is_empty():
			return "dish_missing"
		plate.style = value
		plate.arranged_by = "guest"
	else:
		var tray: Dictionary = data.prep
		if tray.get("ingredients") != req.ingredients or tray.get("servings") != req.servings:
			return "missing_request"
		if req.kind == "wash":
			var washed: Array = tray.get("washed",[])
			if value in washed:
				return "invalid_choice"
			washed.append(value)
			tray.washed = washed
			req.options.erase(value)
			tray.stage = "已清洗" if req.options.is_empty() else "部分洗净"
			if not req.options.is_empty():
				return ""
		else:
			tray.side = value
			tray.split_by = "guest"
	_finish(c, "done", value)
	return ""


static func act(data: Dictionary, author: String, order: Dictionary, now: int) -> Dictionary:
	var c := view(data, now)
	if not _whole(order.get("rev")) or order.rev != c.rev:
		return {"ok":false,"error":"stale_revision"}
	var action = order.get("action")
	var error := "invalid_choice"
	if order.get("op") != "prep" or action not in ["ask","cancel","help","decline","arrange"]:
		return {"ok":false,"error":error}
	var allowed := ["op","rev","action"]
	if action == "ask":
		allowed.append_array(["kind","minutes","note","options"])
		if order.get("kind") == "deliver":
			allowed.append_array(["ingredients","servings"])
		elif order.get("kind") == "plate":
			allowed.append("dish")
	else:
		allowed.append("id")
		if action in ["help","arrange"]:
			allowed.append("value")
	for field in order:
		if field not in allowed:
			return {"ok":false,"error":error}
	if author == "resident" and action == "ask":
		error = _ask(data,c,order,now)
	elif author == "guest" and action == "arrange":
		var plate := _guest_plate(data)
		if not plate.is_empty() and plate.id == order.get("id") and order.get("value") in STYLES:
			plate.style = order.value
			plate.arranged_by = "guest"
			data.dining.rev = int(data.dining.rev) + 1
			error = ""
	elif c.request.is_empty() or c.request.id != order.get("id"):
		error = "missing_request"
	elif (author == "guest" and action == "decline") or (author == "resident" and action == "cancel"):
		_finish(c,action)
		error = ""
	elif author == "guest" and action == "help":
		error = _help(data,c,order)
	if error != "":
		return {"ok":false,"error":error}
	c.rev += 1
	data.collab = c
	return {"ok":true}
