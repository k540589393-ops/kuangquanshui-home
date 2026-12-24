extends RefCounted

## One replaceable inspiration card. No source path, image file, EXIF or
## owner's prompt is persisted in the resident's artwork or public room state.
const Store := preload("res://scripts/integrations/lounge_store.gd")
const Surface := preload("res://scripts/voxel/canvas_surface.gd")
const REFERENCE := Surface.REFERENCE
const PATH := "res://data/.art_studio/inspiration.json"
const CANVASES := "res://data/works/canvases"
var _home
var _store := Store.new()
var _card := {}
var _request := {}
var _notice_until := 0
var _next_presence_check := 0
const WAITING := ["pending","later"]
const PRESENCE := "res://data/owner_presence.json"
var ready := false


func setup(home) -> void:
	_home = home
	var saved = _store.load_state(PATH)
	if not saved is Dictionary:
		return
	if not saved.is_empty():
		if saved.get("version") != 1 or not saved.get("card") is Dictionary:
			return
		var card: Dictionary = saved.card
		if not card.is_empty() and (not card.get("topic") is String or card.topic.length() > 120
				or not card.get("grid") is Array or (not card.grid.is_empty() and not Surface.valid_grid(card.grid))):
			return
		var req = saved.get("request",{})
		if not req is Dictionary:
			return
		if not req.is_empty():
			if not req.get("id") is String or req.id.length()!=32 or not req.id.is_valid_hex_number() \
					or not req.get("rev") is float or req.rev<1 or not req.get("text") is String \
					or req.text.is_empty() or req.text.length()>60 or not req.get("seen") is Array \
					or req.get("state") not in ["pending","later","provided","declined","removed","withdrawn","closed"]:
				return
			if req.state=="provided" and not card.has("request_id"):
				return
			req.rev = int(req.rev)
		if card.has("request_id") and (req.get("id")!=card.request_id or req.get("state") not in ["provided","closed"]
				or req.get("token")!=JSON.stringify(card).sha256_text()):
			return
		_request = req
		_card = card
	ready = true


func available() -> bool:
	return ready and _home != null and _home._is_live_mode and not _home.autonomy.is_paused \
			and _home.autonomy.recording_allowed and not _home.character._private_use \
			and not _home._public_view and not _home.privacy_veil.active


static func sample(img: Image) -> Array:
	if img == null or img.is_empty():
		return []
	var ratio := float(REFERENCE)/maxi(img.get_width(),img.get_height())
	var w := maxi(1,roundi(img.get_width()*ratio))
	var h := maxi(1,roundi(img.get_height()*ratio))
	img.convert(Image.FORMAT_RGBA8)
	img.resize(w,h,Image.INTERPOLATE_LANCZOS)
	var grid := []
	for y in REFERENCE:
		var row := []
		for x in REFERENCE:
			var sx := x-floori((REFERENCE-w)*0.5)
			var sy := y-floori((REFERENCE-h)*0.5)
			var c := img.get_pixel(sx,sy) if sx>=0 and sx<w and sy>=0 and sy<h else Color.TRANSPARENT
			row.append("#"+c.to_html(false).to_upper() if c.a>0.2 else "")
		grid.append(row)
	return grid


func guest() -> Dictionary:
	return _card.duplicate(true) if available() else {}


func _save(card: Dictionary, req: Dictionary) -> bool:
	var state := {"version":1,"card":card}
	if not req.is_empty():
		state.request = req
	if not _store.save(state):
		return false
	_request = req
	_card = card
	return true


func _allowed() -> bool:
	return available() and not _home.autonomy.is_silent() and not _home.resident_screen.blocked and not _home.resident_screen.closed \
			and _home.room_builder.active_room_id!="bathroom"


func request_view() -> Dictionary:
	if not _allowed():
		return {}
	return {"available":true,"id":_request.get("id",""),"rev":_request.get("rev",0),
			"state":_request.get("state","empty"),"text":_request.get("text","")}


func request_context() -> Dictionary:
	return request_view() if _allowed() and _store.current() else {}


func _notify_allowed() -> bool:
	if _home.objects.quiet():
		return false
	if not FileAccess.file_exists(PRESENCE):
		return true
	var data = JSON.parse_string(FileAccess.get_file_as_string(PRESENCE))
	return data is Dictionary and data.get("mode")=="available"


func dismiss_notice() -> void:
	_notice_until = 0


func request_notice() -> Dictionary:
	var ticks := Time.get_ticks_msec()
	if _notice_until<=ticks:
		return {}
	if ticks>=_next_presence_check:
		_next_presence_check = ticks+250
		if not _notify_allowed():
			dismiss_notice()
			return {}
	if not _allowed() or _request.get("state")!="pending" or _home.art_panel.visible:
		_notice_until = 0
		return {}
	return {"route":"art_request","id":_request.id}


func request_change(order: Dictionary, decision: String) -> bool:
	var current := request_context()
	if current.is_empty() or decision.is_empty() or order.get("id")!=current.id or order.get("rev")!=current.rev \
			or decision==_request.get("decision"):
		return false
	var req := _request.duplicate(true)
	var now := Time.get_datetime_string_from_system()
	match order.get("op"):
		"ask","edit":
			var words = order.get("text")
			if not words is String or words.strip_edges().is_empty() or words.length()>60:
				return false
			var seen: Array = req.get("seen",[])
			var key: String = words.strip_edges().to_lower().sha256_text()
			if key in seen:
				return false
			if order.op=="ask":
				if current.state in WAITING or current.state=="provided" or _card.has("request_id") \
						or _home._find_fixture("easel").is_empty():
					return false
				req = {"id":Crypto.new().generate_random_bytes(16).hex_encode(),"state":"pending","created":now}
			elif current.state!="pending":
				return false
			seen.append(key)
			req.seen = seen.slice(-64)
			req.text = words
		"withdraw":
			if current.state not in WAITING:
				return false
			req.state = "withdrawn"
		"close":
			if current.state in ["empty","closed","withdrawn"]:
				return false
			req.state = "closed"
		_:
			return false
	req.rev = current.rev+1
	req.decision = decision
	req.updated = now
	if not _save(_card,req):
		return false
	_notice_until = Time.get_ticks_msec()+6000 if order.op=="ask" and _notify_allowed() and not _home.art_panel.visible else 0
	return true


func answer(snapshot: Dictionary, choice: String, topic := "", grid := []) -> bool:
	var current := request_context()
	if current.is_empty() or current!=snapshot or current.state not in WAITING:
		return false
	var req := _request.duplicate(true)
	var card := _card
	match choice:
		"provided":
			if not card.is_empty() or topic.length()>120 or grid.size()!=REFERENCE or not Surface.valid_grid(grid) or grid[0].size()!=REFERENCE \
					or _home._find_fixture("easel").is_empty():
				return false
			card = {"topic":topic.strip_edges(),"grid":grid.duplicate(true),"request_id":req.id}
			req.token = JSON.stringify(card).sha256_text()
		"later":
			if current.state=="later":
				return false
		"declined":
			pass
		_:
			return false
	req.state = choice
	req.answer = choice
	req.answered = Time.get_datetime_string_from_system()
	req.rev += 1
	return _save(card,req)


func save_card(topic: String, grid: Array, withdraw := false) -> bool:
	if not available() or topic.length() > 120 or (not grid.is_empty() and (not Surface.valid_grid(grid) or grid.size()!=grid[0].size() or grid.size() not in [8,REFERENCE,128])):
		return false
	var card := {}
	if not withdraw:
		if topic.strip_edges().is_empty() and grid.is_empty():
			return false
		card = {"topic":topic.strip_edges(),"grid":grid.duplicate(true)}
	var req := _request.duplicate(true)
	if _card.has("request_id"):
		if not withdraw:
			return false
		req.state = "removed"
		req.rev += 1
		req.removed = Time.get_datetime_string_from_system()
	return _save(card,req)


func context() -> Dictionary:
	if not available() or _home.autonomy.is_silent() or _card.is_empty() or not _store.current():
		return {}
	var info := {"available":true}
	var room = _home.room_builder
	var actor = _home.character
	var item: String = _home.autonomy.current_item_id
	if not actor._is_walking and not item.is_empty() \
			and room.get_item_config(item).get("type") == "easel":
		var cell: Vector2i = room.get_item_interact_cell(item)
		if actor.global_position.distance_to(Vector3(cell.x+0.5,0,cell.y+0.5)) < 0.1:
			if _card.has("request_id"):
				info.request_id = _card.request_id
			info.topic = _card.topic
			info.token = JSON.stringify(_card).sha256_text()
			info.grid = _card.grid.duplicate(true)
	return info


func paintings(private_access:=false) -> Array:
	var result := []
	if not available():
		return result
	var dir := DirAccess.open("res://")
	for name in ["data","works","canvases"]:
		if dir == null or dir.is_link(name) or dir.change_dir(name) != OK:
			return []
	for name in dir.get_files():
		if name == "active_canvas.json" or not name.ends_with(".json") or dir.is_link(name):
			continue
		var f := FileAccess.open(CANVASES.path_join(name),FileAccess.READ)
		if f == null or f.get_length() > 8388608:
			continue
		var parser := JSON.new()
		if parser.parse(f.get_as_text()) != OK or not parser.data is Dictionary:
			continue
		var art: Dictionary = parser.data
		if not Surface.valid_grid(art.get("pixels")) or not art.get("strokes") is Array or not art.get("artwork_id") is String:
			continue
		if art.artwork_id+".json"!=name or art.artwork_id==_home.objects.clipped(): continue
		if not private_access and _home.resident_screen.hidden(str(art.get("updated_at",""))): continue
		result.append({"id":art.artwork_id,"title":str(art.get("title","无题")).left(64),
				"grid":art.pixels,"strokes":art.strokes,"status":art.get("status",""),
				"updated":str(art.get("updated_at",""))})
	result.sort_custom(func(a,b): return a.updated > b.updated)
	return result
