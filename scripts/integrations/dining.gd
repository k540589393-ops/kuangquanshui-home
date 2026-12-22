extends RefCounted

## Changes a candidate kitchen ledger. Only the kitchen commits it and publishes
## a new view. No timer, character movement, score, model call or file access.
const AUTHORS := ["guest", "resident"]
const ACTIVE := ["pending", "accepted"]
const WITH_ID := ["accept", "decline", "counter", "cancel", "offer", "recall", "take",
		"return", "bite", "pack", "unpack", "discard", "card", "retract"]


static func _whole(value: Variant, lo: int = 0, hi: int = 9007199254740991) -> bool:
	return (value is int or value is float) and is_finite(value) and value >= lo and value <= hi and value == int(value)


static func _text(value: Variant, optional := false) -> bool:
	if not value is String or value.length() > 80:
		return false
	if value.strip_edges().is_empty():
		return optional and value.is_empty()
	for i in value.length():
		var ch: int = value.unicode_at(i)
		if ch < 32 or ch == 127 or (ch >= 0x202a and ch <= 0x202e) or (ch >= 0x2066 and ch <= 0x2069):
			return false
	return true


static func _find(items: Array, id: String) -> Dictionary:
	for item in items:
		if item is Dictionary and item.get("id") == id:
			return item
	return {}


static func _source(data: Dictionary, id: String) -> String:
	for bucket in ["plates", "stored"]:
		if not _find(data[bucket], id).is_empty():
			return bucket
	return ""


static func is_offered(data: Dictionary, id: String) -> bool:
	return not id.is_empty() and data.get("dining", {}).get("offer", {}).get("id") == id


static func valid(data: Dictionary) -> bool:
	var d = data.get("dining", {})
	if not d is Dictionary or not _whole(d.get("rev", 0)):
		return false
	for key in ["invite", "offer", "plate", "last"]:
		if not d.get(key, {}) is Dictionary:
			return false
	for key in ["guest_seated", "resident_seated", "guest_ate", "resident_ate", "dirty", "packed"]:
		if not d.get(key, false) is bool:
			return false
	for key in ["tasted", "messages", "history"]:
		if not d.get(key, []) is Array:
			return false
	var inv: Dictionary = d.get("invite", {})
	if not inv.is_empty() and (inv.size() != 5 or not inv.get("id") is String or inv.get("author") not in AUTHORS
			or inv.get("status") not in ACTIVE + ["expired", "ended", "withdrawn", "declined"]
			or not _whole(inv.get("until")) or not _text(inv.get("note"), true)):
		return false
	var offer: Dictionary = d.get("offer", {})
	if not offer.is_empty() and (not offer.get("id") is String or _source(data, offer.id).is_empty() or not _text(offer.get("note"), true)):
		return false
	var plate: Dictionary = d.get("plate", {})
	if plate.is_empty() and d.get("packed", false):
		return false
	if not plate.is_empty() and (not plate.get("id") is String or plate.id.is_empty() or not plate.get("name") is String
			or not plate.get("ingredients") is Array or not plate.get("method") is String or not plate.get("quality") is String
			or not _whole(plate.get("halves"), 1, 2) or not d.has("packed")
			or not _source(data, plate.id).is_empty() or d.get("dirty", false)):
		return false
	if not _shared(d) and (d.get("guest_ate", false) or d.get("resident_ate", false)):
		return false
	var last: Dictionary = d.get("last", {})
	if not last.is_empty() and (last.size() != 3 or last.get("shared") != true or not last.get("meal") is bool or not _whole(last.get("at"))):
		return false
	for row in d.get("tasted", []):
		if not row is Dictionary or row.size() != 2 or not row.get("id") is String or not row.get("name") is String:
			return false
	for row in d.get("messages", []):
		if (not row is Dictionary or row.size() != 7 or not row.get("id") is String or row.get("author") not in AUTHORS
				or row.get("kind") not in ["note", "card"] or not _text(row.get("text")) or not _whole(row.get("at"))
				or not row.get("dish_id") is String or not row.get("dish_name") is String):
			return false
	return true


static func _invitation(d: Dictionary, now: int) -> Dictionary:
	var inv: Dictionary = d.get("invite", {}).duplicate()
	if not inv.is_empty():
		inv.until = int(inv.until)
		if inv.status in ACTIVE and now >= inv.until:
			inv.status = "expired"
			inv.note = ""
	return inv


static func _shared(d: Dictionary) -> bool:
	return d.get("guest_seated", false) and d.get("resident_seated", false)


static func _meal(d: Dictionary) -> bool:
	return _shared(d) and d.get("guest_ate", false) and d.get("resident_ate", false)


static func _label(plate: Dictionary) -> Dictionary:
	return {"id": plate.id, "name": plate.name, "halves": int(plate.halves)}


static func view(data: Dictionary, now: int) -> Dictionary:
	var d: Dictionary = data.get("dining", {})
	var result := {"rev": int(d.get("rev", 0)), "invite": _invitation(d, now), "offer": {}, "plate": {},
			"dirty": d.get("dirty", false), "guest_seated": d.get("guest_seated", false),
			"resident_seated": d.get("resident_seated", false), "shared": _shared(d), "meal": _meal(d),
			"last": d.get("last", {}).duplicate(), "messages": d.get("messages", []).duplicate(true),
			"tasted": d.get("tasted", []).duplicate(true)}
	if not result.last.is_empty():
		result.last.at = int(result.last.at)
	for msg in result.messages:
		msg.at = int(msg.at)
	if not d.get("offer", {}).is_empty():
		var bucket := _source(data, d.offer.id)
		if not bucket.is_empty():
			result.offer = _label(_find(data[bucket], d.offer.id))
			result.offer.note = d.offer.note
	if not d.get("plate", {}).is_empty():
		result.plate = _label(d.plate)
		result.plate.packed = d.get("packed", false)
		for field in ["ingredients", "method", "quality", "origin", "style", "side"]:
			if d.plate.has(field):
				result.plate[field] = d.plate[field]
	return result


static func _bump(d: Dictionary) -> void:
	d.rev = int(d.get("rev", 0)) + 1


static func _close(d: Dictionary, now: int) -> void:
	# Only overlapping seats count. Either seat leaving erases both meal flags
	# so two separate encounters can never add up to a shared meal.
	if _shared(d):
		d.last = {"shared": true, "meal": _meal(d), "at": now}
		var history: Array = d.get("history", [])
		history.append(d.last.duplicate())
		d.history = history.slice(-24)
	d.guest_ate = false
	d.resident_ate = false
	d.invite = _invitation(d, now)
	if d.invite.get("status") == "accepted":
		d.invite.status = "ended"
		d.invite.note = ""


static func leave(data: Dictionary, author: String, now: int) -> bool:
	var d: Dictionary = data.get("dining", {})
	if author not in AUTHORS or not d.get(author + "_seated", false):
		return false
	_close(d, now)
	d[author + "_seated"] = false
	_bump(d)
	return true


static func reset_presence(data: Dictionary, now: int) -> bool:
	var d: Dictionary = data.get("dining", {})
	if not d.get("guest_seated", false) and not d.get("resident_seated", false):
		return false
	_close(d, now)
	d.guest_seated = false
	d.resident_seated = false
	_bump(d)
	return true


static func resident_meal(data: Dictionary, _now: int) -> void:
	# Called only by the room on verified completion of her own meal.
	var d: Dictionary = data.get("dining", {})
	if _shared(d) and not d.get("resident_ate", false):
		d.resident_ate = true
		_bump(d)


static func _invite(d: Dictionary, author: String, order: Dictionary, now: int) -> String:
	var inv := _invitation(d, now)
	var action: String = order.action
	if action == "invite":
		if inv.get("status") in ACTIVE:
			return "invite_busy"
	else:
		if inv.get("id") != order.id or inv.get("status") not in ACTIVE:
			return "invite_expired"
		if inv.status == "pending":
			if (action == "cancel") != (author == inv.author):
				return "not_authorized"
		elif action not in ["cancel", "counter"]:
			return "invalid_action"
	if action in ["invite", "counter"]:
		var minutes = order.get("minutes", 60)
		if not _whole(minutes, 1, 1440):
			return "invalid_minutes"
		inv = {"id": "i%d" % (int(d.get("rev", 0)) + 1), "author": author,
				"status": "pending", "note": order.get("text", "").strip_edges(), "until": now + int(minutes) * 60}
	else:
		inv.status = {"accept": "accepted", "decline": "declined", "cancel": "withdrawn"}[action]
		if action != "accept":
			inv.note = ""
	d.invite = inv
	return ""


static func _transfer(data: Dictionary, d: Dictionary, author: String, order: Dictionary, now: int) -> String:
	# An offer is only a reference. The physical plate always has a single owner.
	var id: String = order.id
	var action: String = order.action
	var bucket := _source(data, id)
	var offered: bool = d.get("offer", {}).get("id") == id
	if action == "offer":
		if author != "resident" or bucket.is_empty():
			return "dish_missing"
		if not d.get("offer", {}).is_empty():
			return "plate_busy"
		d.offer = {"id": id, "note": order.get("text", "").strip_edges()}
	elif action == "recall" or (action == "return" and offered):
		if not offered or (action == "recall") != (author == "resident"):
			return "dish_missing"
		d.offer = {}
	elif author != "guest":
		return "not_authorized"
	elif action == "take":
		if not offered or bucket.is_empty():
			return "dish_missing"
		if not d.get("plate", {}).is_empty() or d.get("dirty", false):
			return "plate_busy"
		d.plate = _find(data[bucket], id)
		data[bucket].erase(d.plate)
		d.packed = bucket == "stored"
		if not d.offer.note.is_empty():
			_append(d, "resident", "note", d.offer.note, d.plate, now)
		d.offer = {}
	else:
		if d.get("plate", {}).get("id") != id:
			return "dish_missing"
		if data.stored.size() >= 12 and data.plates.size() >= 2:
			return "no_space"
		d.plate.halves = int(d.plate.halves)
		if data.stored.size() < 12:
			data.stored.append(d.plate)
		else:
			data.plates.append(d.plate)
		d.plate = {}
		d.packed = false
	return ""


static func _utensils(d: Dictionary, order: Dictionary) -> String:
	if order.action == "wash":
		if not d.get("dirty", false):
			return "empty_rack"
		d.dirty = false
		return ""
	var plate: Dictionary = d.get("plate", {})
	if plate.get("id") != order.id:
		return "dish_missing"
	if order.action == "discard":
		d.plate = {}
		d.packed = false
		d.dirty = true
		return ""
	if order.action in ["pack", "unpack"]:
		if d.packed == (order.action == "pack"):
			return "invalid_action"
		d.packed = order.action == "pack"
		return ""
	if not d.get("guest_seated", false):
		return "not_seated"
	if d.packed:
		return "plate_packed"
	var tasted: Array = d.get("tasted", [])
	if _find(tasted, plate.id).is_empty():
		tasted.append({"id": plate.id, "name": plate.name})
		d.tasted = tasted.slice(-12)
	if _shared(d):
		d.guest_ate = true
	plate.halves = int(plate.halves) - 1
	if plate.halves == 0:
		d.plate = {}
		d.dirty = true
	return ""


static func _append(d: Dictionary, author: String, kind: String, text: String, dish: Dictionary, now: int) -> void:
	var rows: Array = d.get("messages", [])
	rows.append({"id": "m%d" % (int(d.get("rev", 0)) + 1), "author": author, "kind": kind,
			"text": text.strip_edges(), "dish_id": dish.get("id", ""), "dish_name": dish.get("name", ""), "at": now})
	d.messages = rows


static func _message(data: Dictionary, d: Dictionary, author: String, order: Dictionary, now: int) -> String:
	if order.action == "retract":
		var rows: Array = d.get("messages", [])
		var msg := _find(rows, order.id)
		if msg.get("author") != author:
			return "not_authorized"
		rows.erase(msg)
		return ""
	var dish := {}
	if order.action == "card":
		dish = _find(d.get("tasted", []) if author == "guest" else data.get("tasted", []), order.id)
		if dish.is_empty():
			return "taste_required"
	_append(d, author, order.action, order.text, dish, now)
	return ""


static func act(data: Dictionary, author: String, order: Dictionary, now: int) -> Dictionary:
	var d: Dictionary = data.get("dining", {})
	var action = order.get("action")
	if author not in AUTHORS or order.get("op") != "dining" or not action is String:
		return {"ok": false, "error": "invalid_action"}
	if not _whole(order.get("rev")) or int(order.rev) != int(d.get("rev", 0)):
		return {"ok": false, "error": "stale_revision"}
	for field in order:
		if field not in ["op", "action", "rev", "id", "text", "minutes", "confirm"]:
			return {"ok": false, "error": "invalid_action"}
	if (action == "discard" and not (order.get("confirm") is bool and order.confirm)) or (action != "discard" and order.has("confirm")):
		return {"ok": false, "error": "confirmation_required"}
	if (action in WITH_ID) != order.has("id") or (order.has("id") and (not order.id is String or order.id.is_empty())):
		return {"ok": false, "error": "invalid_id"}
	if order.has("minutes") and action not in ["invite", "counter"]:
		return {"ok": false, "error": "invalid_minutes"}
	if order.has("text") and action not in ["invite", "counter", "offer", "note", "card"]:
		return {"ok": false, "error": "invalid_text"}
	if not _text(order.get("text", ""), action not in ["note", "card"]):
		return {"ok": false, "error": "invalid_text"}

	var error := ""
	match action:
		"invite", "counter", "accept", "decline", "cancel":
			error = _invite(d, author, order, now)
		"sit":
			if d.get(author + "_seated", false):
				error = "already_seated"
			else:
				d[author + "_seated"] = true
		"leave":
			return {"ok": true} if leave(data, author, now) else {"ok": false, "error": "not_seated"}
		"offer", "recall", "take", "return":
			error = _transfer(data, d, author, order, now)
		"bite", "pack", "unpack", "wash", "discard":
			error = _utensils(d, order) if author == "guest" else "not_authorized"
		"note", "card", "retract":
			error = _message(data, d, author, order, now)
		_:
			error = "invalid_action"
	if not error.is_empty():
		return {"ok": false, "error": error}
	_bump(d)
	data.dining = d
	return {"ok": true}
