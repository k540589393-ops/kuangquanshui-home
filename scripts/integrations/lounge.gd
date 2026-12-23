extends RefCounted

## Only the room may confirm that the resident actually arrived or completed
## a physical action. An invitation, a gesture and a player's click cannot do it.
signal changed

const Store := preload("res://scripts/integrations/lounge_store.gd")
const Dining := preload("res://scripts/integrations/dining.gd")
const SNACK_LIMIT := 3
const INVITATIONS := ["invite","counter","accept","decline","cancel"]
const SEAT_ACTIONS := ["sit","sip"]
const MAT_ACTIONS := ["play","feed"]
const GUEST_ACTIONS := ["sit","leave","pour","sip","play","feed"]
const FLAGS := ["guest_seated","resident_seated","guest_tea","resident_tea"]

var _file := Store.new()
var _state := {}


func _now() -> int:
	return int(Time.get_unix_time_from_system())


func _error(reason: String) -> Dictionary:
	return {"ok":false,"error":reason}


func _empty() -> Dictionary:
	return {"version":1,"rev":0,"guest_seated":false,"resident_seated":false,
		"guest_tea":false,"resident_tea":false,"snacks":0,"invite":{},"memories":[],
		"seat_id":"","finished":{}}


func available() -> bool:
	return not _state.is_empty()


func setup(path: String = "res://data/.lounge/state.json", resume_seat := false) -> void:
	_state = {}
	var loaded = _file.load_state(path)
	if not loaded is Dictionary:
		return
	if loaded.is_empty():
		var fresh := _empty()
		if _file.save(fresh):
			_state = fresh
			changed.emit()
		return
	if not _valid(loaded):
		return
	for field in ["version","rev","snacks"]:
		loaded[field] = int(loaded[field])
	if not loaded.invite.is_empty():
		loaded.invite.until = int(loaded.invite.until)
	for memory in loaded.memories:
		memory.at = int(memory.at)
	# Only preserve an already completed seat on a matching location restore.
	# A guest or an unfinished interaction never resumes after restart.
	var keep: bool = resume_seat and loaded.resident_seated and loaded.finished.get(loaded.seat_id) in ["sit","sip"]
	if loaded.guest_seated or (loaded.resident_seated and not keep):
		_leave(loaded,"guest")
		if not keep:
			_leave(loaded,"resident")
		loaded.rev += 1
		if not _file.save(loaded):
			return
	_state = loaded
	changed.emit()


func _valid_id(id: Variant) -> bool:
	return id is String and not id.strip_edges().is_empty() and id.length() <= 256


func _valid(data: Dictionary) -> bool:
	if (data.size() != _empty().size() or not Dining._whole(data.get("version"),1,1)
			or not Dining._whole(data.get("rev")) or not Dining._whole(data.get("snacks"),0,SNACK_LIMIT)
			or not data.get("invite") is Dictionary or not data.get("memories") is Array
			or not data.get("seat_id") is String or not data.get("finished") is Dictionary):
		return false
	for field in FLAGS:
		if not data.get(field) is bool:
			return false
	if data.resident_seated:
		if not _valid_id(data.seat_id) or data.finished.get(data.seat_id,"") not in ["","sit","sip"]:
			return false
	elif data.seat_id != "":
		return false
	for id in data.finished:
		if not _valid_id(id) or data.finished[id] not in ["sit","sip","play","feed","interrupted"]:
			return false
	var inv: Dictionary = data.invite
	if not inv.is_empty() and (inv.size() != 5 or not _valid_id(inv.get("id"))
			or inv.get("author") not in Dining.AUTHORS or not Dining._whole(inv.get("until"))
			or inv.get("status") not in Dining.ACTIVE + ["expired","ended","withdrawn","declined"]
			or not Dining._text(inv.get("note"),true)):
		return false
	var ids := {}
	for entry in data.memories:
		if (not entry is Dictionary or entry.size() != 7 or not _valid_id(entry.get("id"))
				or ids.has(entry.id) or not Dining._whole(entry.get("at"))
				or entry.get("kind") not in ["shared","tea","play","feed"]
				or entry.get("author") not in Dining.AUTHORS or not entry.get("share") is bool
				or not Dining._text(entry.get("guest_note"),true)
				or not Dining._text(entry.get("resident_note"),not entry.share)):
			return false
		ids[entry.id] = true
	return true


func _save(next: Dictionary) -> Dictionary:
	next.rev += 1
	if not _valid(next) or not _file.save(next):
		# A failed save must not leave a stale chair or actionable invitation.
		_state = {}
		changed.emit()
		return _error("write_failed")
	_state = next
	changed.emit()
	return {"ok":true}


func together() -> bool:
	return available() and Dining._shared(_state)


func snapshot() -> Dictionary:
	return _view(false)


func context() -> Dictionary:
	return _view(true)


func _view(resident: bool) -> Dictionary:
	var view := _empty()
	view.erase("version")
	view.erase("finished")
	view.erase("seat_id")
	view.available = available()
	if not available():
		return view
	for key in FLAGS + ["rev","snacks"]:
		view[key] = _state[key]
	view.invite = Dining._invitation(_state,_now())
	# An event is shared, its interpretation is not. Neither the private text
	# nor the presence of a private note is sent to the player's panel.
	var rows: Array = _state.memories
	var start := maxi(0,rows.size()-12) if resident else 0
	for i in range(start,rows.size()):
		var record: Dictionary = rows[i].duplicate()
		if not resident:
			if not record.share:
				record.resident_note = ""
			record.erase("share")
		view.memories.append(record)
	return view


func _record(next: Dictionary, kind: String, actor: String) -> void:
	next.memories.append({"id":"m%d" % (next.rev+1),"at":_now(),"kind":kind,"author":actor,
		"guest_note":"","resident_note":"","share":false})


func _note(next: Dictionary, author: String, order: Dictionary) -> String:
	if author == "guest" and order.has("share"):
		return "not_authorized"
	if order.has("share") and not order.share is bool:
		return "invalid_action"
	if order.has("text") and not Dining._text(order.text,true):
		return "invalid_text"
	for record in next.memories:
		if record.id != order.id:
			continue
		if author == "guest":
			if not order.has("text"):
				return "invalid_text"
			record.guest_note = order.text.strip_edges()
		else:
			# Replacing a published note always starts private unless this
			# specific edit explicitly chooses to share the replacement.
			if not order.has("share") and not order.has("text"):
				return "invalid_action"
			if order.has("text"):
				record.resident_note = order.text.strip_edges()
			if record.resident_note.is_empty() and order.get("share",false):
				return "invalid_text"
			record.share = order.get("share",false)
		return ""
	return "memory_missing"


func _seat(next: Dictionary, author: String) -> void:
	if next[author+"_seated"]:
		return
	next[author+"_seated"] = true
	if Dining._shared(next):
		_record(next,"shared",author)


func _leave(next: Dictionary, author: String) -> void:
	if not next[author+"_seated"]:
		return
	if Dining._shared(next):
		next.invite = Dining._invitation(next,_now())
		if next.invite.get("status") == "accepted":
			next.invite.status = "ended"
			next.invite.note = ""
	if author == "resident":
		if not next.finished.has(next.seat_id):
			next.finished[next.seat_id] = "interrupted"
		next.seat_id = ""
	next[author+"_seated"] = false


func _gesture(next: Dictionary, author: String, action: String) -> String:
	match action:
		"sip":
			if not next[author+"_seated"]:
				return "not_seated"
			if author == "guest" and not next.guest_tea:
				return "no_tea"
			# A resident may fill and drink her own cup in the same activity.
			next[author+"_tea"] = false
		"feed":
			if next.snacks >= SNACK_LIMIT:
				return "snack_full"
			next.snacks += 1
		"play":
			pass
		_:
			return "invalid_action"
	# For her mat actions finish() is only called after verified contact in
	# the room. She need not be seated. Food offered does not imply eating.
	if next.guest_seated and (next.resident_seated or author == "resident"):
		_record(next,"tea" if action == "sip" else action,author)
	return ""


func _guest(next: Dictionary, action: String) -> String:
	match action:
		"sit":
			if next.guest_seated:
				return "already_seated"
			_seat(next,"guest")
		"leave":
			if not next.guest_seated:
				return "not_seated"
			_leave(next,"guest")
		"pour":
			if next.guest_tea and next.resident_tea:
				return "tea_ready"
			next.guest_tea = true
			next.resident_tea = true
		_:
			return _gesture(next,"guest",action)
	return ""


func act(author: String, order: Dictionary) -> Dictionary:
	if not available():
		return _error("unavailable")
	if not Dining._whole(order.get("rev")) or int(order.rev) != _state.rev:
		return _error("stale_revision")
	var action = order.get("action")
	if author not in Dining.AUTHORS or not action is String:
		return _error("invalid_action")
	var fields := ["action","rev"]
	if action in ["invite","counter"]:
		fields.append_array(["text","minutes"])
	if action == "note":
		fields.append_array(["text","share"])
	if action in ["note","cancel","counter","accept","decline"]:
		if not _valid_id(order.get("id")):
			return _error("invalid_action")
		fields.append("id")
	for key in order:
		if key not in fields:
			return _error("invalid_action")
	var next := _state.duplicate(true)
	var error := ""
	if action in INVITATIONS:
		if not Dining._text(order.get("text",""),true):
			return _error("invalid_text")
		error = Dining._invite(next,author,order,_now())
	elif action == "note":
		error = _note(next,author,order)
	elif action in GUEST_ACTIONS:
		error = _guest(next,action) if author == "guest" else "not_authorized"
	else:
		error = "invalid_action"
	return _error(error) if error != "" else _save(next)


func depart(author: String) -> Dictionary:
	if not available():
		return _error("unavailable")
	if author not in Dining.AUTHORS:
		return _error("invalid_action")
	if not _state[author+"_seated"]:
		return {"ok":true}
	var next := _state.duplicate(true)
	_leave(next,author)
	return _save(next)


func can_start(decision_id: String, action: String) -> bool:
	return (available() and _valid_id(decision_id) and action in SEAT_ACTIONS + MAT_ACTIONS
			and _state.seat_id != decision_id and not _state.finished.has(decision_id)
			and (action != "feed" or _state.snacks < SNACK_LIMIT))


func arrive(decision_id: String) -> Dictionary:
	if not available():
		return _error("unavailable")
	if not _valid_id(decision_id):
		return _error("invalid_action")
	if _state.seat_id == decision_id:
		return {"ok":true,"replayed":true}
	if _state.finished.has(decision_id):
		return _error("already_done")
	var next := _state.duplicate(true)
	if not next.seat_id.is_empty() and not next.finished.has(next.seat_id):
		next.finished[next.seat_id] = "interrupted"
	next.seat_id = decision_id
	_seat(next,"resident")
	return _save(next)


func finish(decision_id: String, action: String) -> Dictionary:
	if not available():
		return _error("unavailable")
	if not _valid_id(decision_id) or action not in SEAT_ACTIONS + MAT_ACTIONS:
		return _error("invalid_action")
	if _state.finished.has(decision_id):
		if _state.finished[decision_id] == action:
			return {"ok":true,"replayed":true}
		return _error("already_done")
	if action in SEAT_ACTIONS and _state.seat_id != decision_id:
		return _error("not_seated")
	var next := _state.duplicate(true)
	if action in MAT_ACTIONS:
		if next.seat_id == decision_id:
			return _error("invalid_action")
		_leave(next,"resident")
	if action != "sit":
		var error := _gesture(next,"resident",action)
		if not error.is_empty():
			return _error(error)
	next.finished[decision_id] = action
	return _save(next)


func consume_snack() -> bool:
	if not available() or _state.snacks < 1:
		return false
	var next := _state.duplicate(true)
	next.snacks -= 1
	return _save(next).ok
