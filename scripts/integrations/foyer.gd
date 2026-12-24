extends RefCounted

## The local player writes. Only a completed, intentional visit can grant
## the resident a single envelope. No timer, wake signal or simulated reply.
const Store := preload("res://scripts/integrations/lounge_store.gd")
const PATH := "res://data/.foyer/state.json"
signal changed
var _home
var _disk := Store.new()
var _notes := []
var _ready := false
var _visit := ""
var _envelope := ""


func setup(home) -> void:
	_home = home
	_ready = false
	_visit = ""
	_envelope = ""
	var saved = _disk.load_state(PATH)
	if not saved is Dictionary:
		return
	if saved.is_empty():
		saved = {"version":1,"notes":[]}
	if saved.get("version") != 1 or not saved.get("notes") is Array:
		return
	var ids := {}
	for note in saved.notes:
		if not note is Dictionary or not note.get("id") is String or note.id.length() != 32 or ids.has(note.id):
			return
		if not _valid(note.get("text")) or not note.get("reply") is String or not note.get("at") is String \
				or not note.get("seen") is String or not note.get("answered") is String:
			return
		if note.reply != "" and (not _valid(note.reply) or note.seen.is_empty() or note.answered.is_empty()):
			return
		ids[note.id] = true
	_notes = saved.notes
	_ready = true


func available() -> bool:
	return _ready and _home != null and _home._is_live_mode and not _home.autonomy.is_paused \
			and _home.autonomy.recording_allowed and not _home.character._private_use and not _home._public_view \
			and not _home.privacy_veil.active


func _valid(value) -> bool:
	return value is String and value.length() <= 400 and not value.strip_edges().is_empty()


func _save(notes: Array) -> bool:
	if not available() or not _disk.save({"version":1,"notes":notes}):
		return false
	_notes = notes
	changed.emit()
	return true


func guest() -> Array:
	var notes:=_notes.duplicate(true) if available() else []
	for note in notes:
		note.erase("idea")
		note.erase("tray")
	return notes


func ideas() -> Array:
	var items:=[]
	if available() and _disk.current() and not _home.autonomy.is_silent():
		for note in _notes:
			if not note.seen.is_empty() and note.get("idea") is Dictionary:
				items.append(note.idea.duplicate(true))
	return items.slice(-12)


func post(message: String) -> bool:
	if not available() or not _valid(message):
		return false
	var notes := _notes.duplicate(true)
	notes.append({"id":Crypto.new().generate_random_bytes(16).hex_encode(),
			"text":message.strip_edges(),"at":Time.get_datetime_string_from_system(),
			"seen":"","answered":"","reply":""})
	return _save(notes)


func summary() -> Dictionary:
	if not available():
		return {}
	var count := 0
	for note in _notes:
		if note.seen.is_empty():
			count += 1
	return {"unread":count}


const TRAY := {"browse_mail":"看信封","take_letter":"取一封信","read_tray":"读托盘里的信"}


func _inside() -> bool:
	if not available() or _home.autonomy.is_silent() or _home.character._is_walking or not _disk.current(): return false
	var id:String=_home.autonomy.current_item_id
	if id=="" or _home.room_builder.get_item_config(id).get("type")!="photo_wall": return false
	var cell:Vector2i=_home.room_builder.get_item_interact_cell(id)
	return _home.character.global_position.distance_to(Vector3(cell.x+.5,0,cell.y+.5))<.09


func _key(note:Dictionary) -> String:
	return ("inside:"+str(note.id)).sha256_text().left(24)


func tray_view() -> Dictionary:
	if not _inside(): return {}
	var out:={"envelopes":[],"tray":{}}
	for note in _notes:
		var envelope:={"token":_key(note),"posted":note.at}
		if note.get("tray",false):
			out.tray=envelope
		elif note.seen.is_empty():
			out.envelopes.append(envelope)
	return out


func handle_tray(order:Dictionary,decision:String,commit:bool) -> bool:
	if not available() or decision.is_empty() or _home.autonomy.is_silent() or not _disk.current(): return false
	if order.op=="browse_mail": return not commit or _inside()
	if not _inside() or order.get("share",false)!=false: return false
	var notes:=_notes.duplicate(true)
	for note in notes:
		if _key(note)!=order.get("token") or not note.seen.is_empty(): continue
		if order.op=="take_letter" and tray_view().tray.is_empty():
			note.tray=true
			return not commit or _save(notes)
		if order.op=="read_tray" and note.get("tray",false):
			if commit:
				_visit=decision
				_envelope=note.id
			return true
	return false


func _at_box(decision: String) -> bool:
	if not available() or decision.is_empty() or _home.autonomy.is_silent():
		return false
	var actor = _home.character
	var room = _home.room_builder
	var life = _home.autonomy
	var item: String = life.current_item_id
	if actor._is_walking or not actor.visible or item.is_empty() \
			or life.active_decision_id != decision or life.active_decision_source != "autonomous_studio" \
			or life.active_decision_status != "completed" or room.get_item_config(item).get("type") != "photo_wall":
		return false
	var cell: Vector2i = room.get_item_interact_cell(item)
	return actor.global_position.distance_to(Vector3(cell.x+0.5,0,cell.y+0.5)) < 0.09


var _last_arrival := ""

func arrived(decision: String) -> void:
	if not _at_box(decision) or decision == _last_arrival:
		return
	_last_arrival = decision
	_visit = ""
	_envelope = ""
	var deferred := ""
	for note in _notes:
		if note.get("tray",false): continue
		if note.seen.is_empty():
			_envelope = note.id
			break
		if note.reply.is_empty() and deferred.is_empty():
			deferred = note.id
	_visit = decision
	if _envelope.is_empty():
		_envelope = deferred


func open_letter() -> Dictionary:
	if _envelope.is_empty() or not _at_box(_visit) or not _disk.current():
		return {}
	for note in _notes:
		if note.id == _envelope and note.reply.is_empty():
			return {"id":note.id,"text":note.text,"at":note.at}
	return {}


func receive(order: Dictionary) -> bool:
	var letter := open_letter()
	if letter.is_empty() or order.get("id") != letter.id:
		return false
	var answer = order.get("reply","")
	if not answer is String or (answer != "" and not _valid(answer)):
		return false
	var notes := _notes.duplicate(true)
	for note in notes:
		if note.id != letter.id:
			continue
		var now := Time.get_datetime_string_from_system()
		if note.seen.is_empty():
			note.seen = now
		note.erase("tray")
		var subject=order.get("idea")
		if subject is String and _valid(subject) and subject.length()<=48 and not note.has("idea") and not note.text.contains(subject.strip_edges()):
			note.idea={"token":Crypto.new().generate_random_bytes(12).hex_encode(),"subject":subject.strip_edges()}
		if answer != "":
			note.reply = answer.strip_edges()
			note.answered = now
		elif notes.back() != note:
			# Rotate an unanswered note to let the next visit revisit older mail.
			notes.erase(note)
			notes.append(note)
		if not _save(notes):
			return false
		_visit = ""
		_envelope = ""
		return true
	return false
