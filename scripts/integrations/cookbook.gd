extends RefCounted

## Kitchen owns persistence. Preparation records are private, and only a
## snapshot from tasted can be the source of a saved recipe.
static func _new_id(prefix: String) -> String:
	return prefix + Crypto.new().generate_random_bytes(10).hex_encode()


static func _recipe_id(recipe: Dictionary, index: int) -> String:
	if recipe.has("recipe_id"):
		return recipe.recipe_id
	# Old records are append-only. Give them stable handles without rewriting
	# the ledger on load or using their private notes to generate public IDs.
	return "r_" + ("legacy:%d:%s" % [index, recipe.id]).sha256_text().left(20)


static func _dish(dish: Dictionary) -> Dictionary:
	return {"name":dish.name, "ingredients":dish.ingredients.duplicate(), "method":dish.method,
			"side":dish.get("side", ""), "style":dish.get("style", "家常")}


static func taste_key(dish: Dictionary) -> String:
	var key: String = dish.method + ":" + ",".join(dish.ingredients)
	var side: String = dish.get("side", "")
	var style: String = dish.get("style", "家常")
	if not side.is_empty() or style != "家常":
		key += "|" + side + "|" + style
	return key


static func _valid_note(note: Variant) -> bool:
	return note is String and note.length() <= 96


static func _whole(n: Variant, lo: int, hi: int) -> bool:
	return (n is int or n is float) and is_finite(n) and n >= lo and n <= hi and n == int(n)


static func _valid_dish(item: Variant, stock: Dictionary) -> bool:
	if (not item is Dictionary or not item.get("name") is String or item.name.strip_edges().is_empty()
			or not item.get("ingredients") is Array or item.ingredients.is_empty() or item.ingredients.size() > 4
			or item.get("method") not in ["拌", "煮", "炒", "煎"]
			or item.get("style", "家常") not in ["家常", "花环", "双拼"]
			or not _valid_note(item.get("note", ""))):
		return false
	for food in item.ingredients:
		if not food is String or not stock.has(food) or item.ingredients.count(food) != 1:
			return false
	var side = item.get("side", "")
	return side is String and (side.is_empty() or (stock.has(side)
			and side not in item.ingredients and item.ingredients.size() < 4))


# A family is numbered by save order, so two children of one parent have
# distinct versions. For a public view, count only connected visible records.
static func _number(families: Dictionary, counts: Dictionary, rid: String, parent: String) -> int:
	var root: String = families.get(parent, rid)
	families[rid] = root
	counts[root] = counts.get(root, 0) + 1
	return counts[root]


static func valid(state: Dictionary) -> bool:
	if (not state.get("recipes") is Array or not state.get("trials", []) is Array
			or not state.get("stock") is Dictionary):
		return false
	var families := {}
	var counts := {}
	for i in state.recipes.size():
		var entry = state.recipes[i]
		if (not _valid_dish(entry, state.stock) or entry.name.length() > 32
				or not entry.get("id") is String or entry.id.is_empty() or not entry.get("share") is bool
				or not entry.get("recipe_id", "") is String):
			return false
		var rid := _recipe_id(entry, i)
		var parent = entry.get("parent_id", "")
		if (rid.is_empty() or families.has(rid) or not parent is String
				or (not parent.is_empty() and not families.has(parent))):
			return false
		var version := _number(families, counts, rid, parent)
		if entry.has("recipe_id"):
			if not _whole(entry.get("version"), version, version):
				return false
		elif not parent.is_empty() or entry.has("version"):
			return false
	var seen := {}
	for trial in state.get("trials", []):
		if (not _valid_dish(trial, state.stock) or not trial.get("trial_id") is String
				or trial.trial_id.is_empty() or seen.has(trial.trial_id)
				or trial.get("quality") not in ["出色", "成功", "小失手", "失败"]
				or not trial.get("reason") is String or not _whole(trial.get("xp_gain"), 0, 14)):
			return false
		seen[trial.trial_id] = true
	return true


static func shared(state: Dictionary) -> Array:
	var result := []
	var families := {}
	var counts := {}
	for i in state.recipes.size():
		var entry: Dictionary = state.recipes[i]
		if not entry.share:
			continue
		var view := _dish(entry)
		var parent: String = entry.get("parent_id", "")
		view.recipe_id = _recipe_id(entry, i)
		if families.has(parent):
			view.parent_id = parent
		view.version = _number(families, counts, view.recipe_id, parent)
		result.append(view)
	return result


static func context(state: Dictionary, result: Dictionary) -> void:
	# Keep old saved_recipes intact, including the old pre-versioning shape.
	result.recipe_index = []
	for i in range(maxi(0, state.recipes.size() - 12), state.recipes.size()):
		var item: Dictionary = state.recipes[i]
		result.recipe_index.append({"recipe_id":_recipe_id(item, i), "name":item.name, "id":item.id,
				"parent_id":item.get("parent_id", ""), "version":int(item.get("version", 1)), "share":item.share})
	result.trials = state.get("trials", []).slice(-8).duplicate(true)


static func record_trial(state: Dictionary, pot: Dictionary) -> void:
	var trial := _dish(state.last)
	trial.side = pot.get("side", trial.side)
	trial.style = pot.get("style", trial.style)
	trial.trial_id = _new_id("t_")
	for key in ["quality", "reason", "xp_gain"]:
		trial[key] = state.last[key]
	if not state.has("trials"):
		state.trials = []
	state.trials.append(trial)


static func _error(reason: String) -> Dictionary:
	return {"ok":false, "error":reason}


static func _annotate(state: Dictionary, info: Dictionary) -> Dictionary:
	if info.size() != 2 or not info.trial_id is String or not _valid_note(info.get("note")):
		return _error("invalid_feedback")
	for trial in state.get("trials", []):
		if trial.trial_id == info.trial_id:
			var note: String = info.note.strip_edges()
			if note.is_empty():
				trial.erase("note")
			else:
				trial.note = note
			return {"ok":true}
	return _error("trial_not_found")


static func _share_version(state: Dictionary, info: Dictionary) -> Dictionary:
	if (not info.recipe_id is String or not info.get("share") is bool
			or not info.get("id", "") is String
			or info.size() != (3 if info.has("id") else 2)):
		return _error("invalid_feedback")
	for i in state.recipes.size():
		var item: Dictionary = state.recipes[i]
		if _recipe_id(item, i) == info.recipe_id and info.get("id", item.id) == item.id:
			item.share = info.share
			return {"ok":true}
	return _error("recipe_not_found")


static func _share_plate(state: Dictionary, info: Dictionary) -> Dictionary:
	# Old clients addressed the most recent recipe by plate and withdrew all
	# shares of that plate. New clients can always address an exact version.
	var found := false
	for i in range(state.recipes.size() - 1, -1, -1):
		var item: Dictionary = state.recipes[i]
		if item.id == info.id:
			item.share = info.share
			found = true
			if info.share:
				break
	return {"ok":true} if found else _error("recipe_not_found")


static func _index_by_plate(items: Array, id: String) -> int:
	for i in items.size():
		if items[i].id == id:
			return i
	return -1


static func _save_recipe(state: Dictionary, info: Dictionary, plate: Dictionary, opinion: Dictionary) -> Dictionary:
	var parent: String = info.get("parent_id", "")
	var title: String = info.save_as.strip_edges()
	var families := {}
	var counts := {}
	var same_plate := {}
	var parent_plate := ""
	for i in state.recipes.size():
		var item: Dictionary = state.recipes[i]
		var rid := _recipe_id(item, i)
		# Replaying an original save cannot duplicate or re-publish a withdrawn recipe.
		if item.id == plate.id and item.name == title and item.get("parent_id", "") == parent:
			return {"ok":true}
		_number(families, counts, rid, item.get("parent_id", ""))
		if item.id == plate.id:
			same_plate[families[rid]] = true
		if rid == parent:
			parent_plate = item.id
	if not parent.is_empty():
		# One actual tasting cannot count as two revisions of the same recipe,
		# even with a different title, a sibling branch, or after a restart.
		if parent_plate.is_empty() or same_plate.has(families[parent]):
			return _error("invalid_parent")
		var prior := _index_by_plate(state.tasted, parent_plate)
		if prior >= _index_by_plate(state.tasted, plate.id):
			return _error("invalid_parent")
	var recipe := _dish(plate)
	recipe.id = plate.id
	recipe.name = title
	recipe.recipe_id = _new_id("r_")
	recipe.parent_id = parent
	recipe.version = _number(families, counts, recipe.recipe_id, parent)
	recipe.share = info.get("share", false)
	if opinion.get("note_id", "") == plate.id and not opinion.get("note", "").is_empty():
		recipe.note = opinion.note
	state.recipes.append(recipe)
	return {"ok":true}


static func feedback(state: Dictionary, info: Dictionary) -> Dictionary:
	if info.has("trial_id"):
		return _annotate(state, info)
	if info.has("recipe_id"):
		return _share_version(state, info)
	if not info.get("id") is String or info.id.is_empty():
		return _error("taste_required")
	for key in info:
		if key not in ["id", "rating", "note", "save_as", "share", "parent_id"]:
			return _error("invalid_feedback")
	if (info.size() < 2 or not _valid_note(info.get("note", "")) or not info.get("share", false) is bool
			or (info.has("rating") and info.rating not in ["喜欢", "一般", "不喜欢"])
			or (info.has("save_as") and (not info.save_as is String or info.save_as.length() > 32
				or info.save_as.strip_edges().is_empty()))
			or (info.has("parent_id") and (not info.has("save_as") or not info.parent_id is String
				or info.parent_id.is_empty()))):
		return _error("invalid_feedback")
	var pos := _index_by_plate(state.tasted, info.id)
	if pos == -1:
		if info.size() == 2 and info.get("share", true) == false:
			return _share_plate(state, info)
		return _error("taste_required")
	var plate: Dictionary = state.tasted[pos]
	if not _valid_dish(plate, state.stock) or plate.get("quality") == "失败":
		return _error("taste_required")
	var key := taste_key(plate)
	var opinion: Dictionary = state.opinions.get(key, _dish(plate)).duplicate()
	if info.has("rating"):
		opinion.rating = info.rating
	if info.has("note"):
		# Taste preferences are per combination. Recipe notes belong to one plate.
		opinion.note = info.note.strip_edges()
		opinion.note_id = plate.id
	var result := {"ok":true}
	if info.has("save_as"):
		result = _save_recipe(state, info, plate, opinion)
	elif info.has("share"):
		result = _share_plate(state, info)
	if result.ok and (info.has("rating") or info.has("note")):
		state.opinions.erase(key)
		state.opinions[key] = opinion
	return result
