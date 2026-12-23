extends RefCounted

## Lots account for ingredients before cooking. A prep tray carries the exact
## lots taken out, including when the owner adds food in the meantime.
static func _lot(batch: String, origin: String, units: int, at: int) -> Dictionary:
	return {"batch":batch, "origin":origin, "units":units, "at":at}


static func initialize(state: Dictionary, fresh: bool) -> void:
	if state.has("lots"):
		for lots in [state.lots, state.prep.get("lots", {}), state.pot.get("lots", {})]:
			for queue in lots.values():
				for lot in queue:
					lot.units = int(lot.units)
					lot.at = int(lot.at)
		return
	var origin := "initial" if fresh else "legacy"
	var lots := {}
	for food in state.stock:
		lots[food] = [_lot(origin, origin, int(state.stock[food]), 0)] if state.stock[food] > 0 else []
	state.lots = lots
	# v1 already debited both prep and interrupted pots from stock.
	for tray in [state.prep, state.pot]:
		if tray.is_empty():
			continue
		tray.lots = {}
		for food in tray.ingredients:
			tray.lots[food] = [_lot(origin, origin, int(tray.servings), 0)]
	if not state.pot.is_empty():
		state.pot.batch = origin
	for dish in state.plates + state.stored + state.tasted:
		dish.origin = "legacy"


static func _whole(value: Variant, lo: int, hi: int) -> bool:
	return (value is int or value is float) and is_finite(value) and value >= lo and value <= hi and value == int(value)


static func _matches(lots: Variant, units: int) -> bool:
	if not lots is Array or lots.size() > 99:
		return false
	for lot in lots:
		if (not lot is Dictionary or not lot.get("origin") in ["guest", "legacy", "initial", "shop"]
				or not lot.get("batch") is String or lot.batch.is_empty()
				or not _whole(lot.get("at"), 0, 9007199254740991) or not _whole(lot.get("units"), 1, 99)):
			return false
		units -= int(lot.units)
	return units == 0


static func valid(state: Dictionary) -> bool:
	var traced := state.has("lots")
	if traced and (not state.lots is Dictionary or state.lots.size() != state.stock.size()):
		return false
	for name in state.stock:
		if not _whole(state.stock[name], 0, 99) or (traced and not _matches(state.lots.get(name), int(state.stock[name]))):
			return false
	for key in ["prep", "pot"]:
		var tray: Dictionary = state[key]
		if tray.is_empty():
			continue
		if (not _whole(tray.get("servings"), 1, 2) or not tray.get("ingredients") is Array
				or tray.ingredients.is_empty() or tray.ingredients.size() > 4):
			return false
		if key == "pot" and (not _whole(tray.get("roll"), 1, 100) or not tray.get("method") is String
				or (traced and (not tray.get("batch") is String or tray.batch.is_empty()))):
			return false
		var reserved: Array = tray.ingredients.duplicate()
		if key == "pot" and tray.get("side","") != "":
			reserved.append(tray.side)
		if traced != tray.has("lots") or (traced and (not tray.lots is Dictionary or tray.lots.size() != reserved.size())):
			return false
		for name in reserved:
			if not state.stock.has(name) or reserved.count(name) != 1:
				return false
			if key == "prep" and state.stock[name] + tray.servings > 99:
				return false
			if traced and not _matches(tray.lots.get(name), int(tray.servings)):
				return false
	# Tasting history can refer to a plate that still has half a serving.
	var physical := {}
	for key in ["plates", "stored", "tasted"]:
		for dish in state[key]:
			if (not dish is Dictionary or not dish.get("id") is String or dish.id.is_empty()
					or not dish.get("name") is String or not dish.get("ingredients") is Array
					or not dish.get("method") is String or not dish.get("quality") is String
					or not _whole(dish.get("halves"), 1, 2)):
				return false
			if key != "tasted":
				if physical.has(dish.id):
					return false
				physical[dish.id] = true
	return true


static func sources(state: Dictionary) -> Dictionary:
	var result := {}
	for name in state.lots:
		var counts := {"initial":0, "legacy":0, "guest":0}
		for lot in state.lots[name]:
			counts[lot.origin] = counts.get(lot.origin,0)+int(lot.units)
		result[name] = counts
	return result


static func supply(state: Dictionary, items: Dictionary, batch: String) -> void:
	var now := int(Time.get_unix_time_from_system())
	for name in items:
		state.lots[name].append(_lot(batch, "guest", int(items[name]), now))


static func take(state: Dictionary, order: Dictionary) -> Dictionary:
	if not state.prep.is_empty():
		var held: Dictionary = state.prep.lots
		state.prep = {}
		return held
	var actual := {}
	for name in order.ingredients:
		var queue: Array = state.lots[name]
		var needed := int(order.servings)
		state.stock[name] -= needed
		actual[name] = []
		while needed > 0:
			var portion: Dictionary = queue.front().duplicate()
			portion.units = mini(needed, int(portion.units))
			needed -= int(portion.units)
			queue[0].units -= portion.units
			if queue[0].units == 0:
				queue.pop_front()
			actual[name].append(portion)
	return actual


static func put_back(state: Dictionary) -> void:
	for name in state.prep.ingredients:
		state.stock[name] += state.prep.servings
		var held: Array = state.prep.lots[name]
		var queue: Array = state.lots[name]
		if (not queue.is_empty() and queue.front().batch == held.back().batch
				and queue.front().origin == held.back().origin and queue.front().at == held.back().at):
			queue[0].units += held.pop_back().units
		state.lots[name] = held + queue
	state.prep = {}
