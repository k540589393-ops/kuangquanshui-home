class_name RoomHTTPBridge
extends Node

## Lightweight embedded HTTP/1.1 JSON server on 127.0.0.1:17890.
## Exposes full room perception, movement, furniture interaction, voxel creation,
## layout redesign, custom easel painting, wish management, and snapshots for MCP / DSH.

signal layout_mutated(new_layout: Dictionary)
signal world_room_switched(new_layout: Dictionary, character_grid: Array, room_id: String, floor_idx: int)

var active_room_id := "main_room"
var active_floor := 0
var world_version := 1
var world_room_count := 1
var _walking_decision := ""
var _approach: Dictionary = {}
var _crossing_id := ""
var _entry_point := Vector3.ZERO
var _crossed := false
var house_neighbors: Node

@export var bind_host: String = "127.0.0.1"
@export var bind_port: int = 17890

var room_builder: RoomBuilder
var character: VoxelCharacter
var autonomy: AutonomyController
var data_bridge: DataBridge

var _server: TCPServer = TCPServer.new()
var _clients: Array[Dictionary] = [] # { "peer": StreamPeerTCP, "buf": PackedByteArray, "age": float }


func setup(p_room: RoomBuilder, p_char: VoxelCharacter, p_autonomy: AutonomyController, p_bridge: DataBridge) -> void:
	room_builder = p_room
	character = p_char
	autonomy = p_autonomy
	data_bridge = p_bridge
	character.arrived_at_destination.connect(_on_travel_arrival)


var _poll_life := 0.0


func start_server() -> void:
	if _server.is_listening():
		return
	var err := _server.listen(bind_port, bind_host)
	if err == OK:
		print("[RoomHTTPBridge] Listening on http://%s:%d" % [bind_host, bind_port])
	else:
		push_warning("[RoomHTTPBridge] Failed to bind %s:%d (err=%d)" % [bind_host, bind_port, err])


func _exit_tree() -> void:
	if _server.is_listening():
		_server.stop()


func _process(delta: float) -> void:
	if not _server.is_listening():
		return

	_poll_life -= delta
	if _poll_life <= 0.0:
		_poll_life = 1.0
		# A physical walk owns .life.lock. Keep a due heartbeat due until it is free.
		var trip=get_parent().get("spot")
		var busy:bool=trip!=null and ((trip.moving() and Time.get_ticks_msec()<trip.travel_deadline)
			or (trip.furniture.active() and Time.get_ticks_msec()<trip.furniture.deadline))
		data_bridge.tick_life(autonomy.is_paused or busy)
	while _server.is_connection_available():
		var peer := _server.take_connection()
		if peer != null:
			peer.set_no_delay(true)
			_clients.append({ "peer": peer, "buf": PackedByteArray(), "age": 0.0 })

	var i := _clients.size() - 1
	while i >= 0:
		var entry: Dictionary = _clients[i]
		var peer: StreamPeerTCP = entry["peer"]
		peer.poll()
		entry["age"] = float(entry["age"]) + delta

		var status := peer.get_status()
		if status == StreamPeerTCP.STATUS_ERROR or status == StreamPeerTCP.STATUS_NONE or float(entry["age"]) > 5.0:
			peer.disconnect_from_host()
			_clients.remove_at(i)
			i -= 1
			continue

		var avail := peer.get_available_bytes()
		if avail > 0:
			var res := peer.get_data(avail)
			if res[0] == OK:
				var buf: PackedByteArray = entry["buf"]
				buf.append_array(res[1])
				entry["buf"] = buf
				if _try_handle_request(peer, buf):
					peer.disconnect_from_host()
					_clients.remove_at(i)
		i -= 1


func _try_handle_request(peer: StreamPeerTCP, raw: PackedByteArray) -> bool:
	var text := raw.get_string_from_utf8()
	var sep_idx := text.find("\r\n\r\n")
	if sep_idx == -1:
		return false

	var header_block := text.substr(0, sep_idx)
	var body_str := text.substr(sep_idx + 4)
	var lines := header_block.split("\r\n")
	if lines.is_empty():
		return true

	var req_parts := lines[0].split(" ")
	if req_parts.size() < 2:
		return true
	var method := req_parts[0].to_upper()
	var path := req_parts[1].split("?")[0]

	var content_length := 0
	for idx in range(1, lines.size()):
		var l := lines[idx]
		if l.to_lower().begins_with("content-length:"):
			content_length = int(l.substr(15).strip_edges())

	# Wait until full HTTP body has arrived
	if body_str.to_utf8_buffer().size() < content_length:
		return false

	var payload: Dictionary = {}
	if not body_str.strip_edges().is_empty():
		var parsed = JSON.parse_string(body_str)
		if parsed is Dictionary:
			payload = parsed

	var response := _route(method, path, payload)
	_send_json(peer, int(response.get("_status", 200)), response)
	return true


func _route(method: String, path: String, body: Dictionary) -> Dictionary:
	var screen=get_parent().get("resident_screen")
	if method=="POST" and path=="/local_destination":
		var owner=get_parent().get("spot")
		var token=body.get("local_visit")
		if owner==null or not token is String or body.get("room_pid")!=OS.get_process_id() or not owner.authorized_step(token):
			return {"ok":false}
		return {"ok":true,"room":owner.destination.room,"cell":owner.destination.cell}
	if method=="POST" and path=="/local_arrived":
		var offer=get_parent().get("spot")
		if offer==null or body.get("room_pid")!=OS.get_process_id() or offer.local_token.is_empty() or body.get("local_visit")!=offer.local_token:
			return {"ok":false}
		offer.local_verified=true
		return {"ok":true}
	if method=="POST" and path in ["/walk_segment","/sync_world"] and body.has("local_visit"):
		var owner=get_parent().get("spot")
		var key=body.local_visit
		if not key is String or owner==null or not owner.authorized_step(key) or body.get("decision_id",key)!=key:
			return {"ok":false,"error":"room_busy"}
	if method=="POST" and path=="/resident_view":
		if autonomy.kitchen==null or not autonomy.kitchen.authorized(body): return {"ok":false}
		if body.get("view")=="state": return _handle_get_state()
		if body.get("view")=="travel": return _travel_status()
		return {"ok":false}
	if screen!=null and screen.blocked and (method=="GET" or path=="/capture_preview"):
		return {"ok":false,"error":"observation_closed"}
	# The desktop observer needs counters only. Keep it behind the same privacy
	# gate and do not build a resident snapshot, query memories or render a view.
	if method == "GET" and path == "/health":
		return {
			"room_pid": OS.get_process_id(),
			"home_live": autonomy.recording_allowed and not autonomy.is_paused and DisplayServer.get_name() != "headless",
			"autonomy_paused": autonomy.is_paused,
			"items": room_builder.current_layout.get("items", []).size(),
			"fps": Engine.get_frames_per_second(),
			"nodes": get_tree().get_node_count(),
			"orphans": int(Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT)),
			"draw_calls": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_DRAW_CALLS_IN_FRAME),
			"primitives": RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_TOTAL_PRIMITIVES_IN_FRAME),
			"video_kib": int(RenderingServer.get_rendering_info(RenderingServer.RENDERING_INFO_VIDEO_MEM_USED) / 1024)
		}
	if screen!=null and not screen.state.spans.is_empty() and method=="GET" and path in ["/state","/"]:
		var public_state:=_handle_get_state()
		for key in ["memory_history","activity_view","work_showcase","last_completed","last_execution_fact",
				"current_memory","last_greeting","current_wish","observer_view","pending_owner_interaction","active_decision"]:
			public_state.erase(key)
		return public_state
	if not _crossing_id.is_empty() and character._is_walking and method == "POST" and path in [
			"/move", "/use_furniture", "/reload_layout", "/update_layout", "/create_voxel_furniture"]:
		return {"ok": false, "error": "room_busy"}
	if method == "GET" and (path == "/state" or path == "/"):
		return _handle_get_state()
	elif method == "POST" and path == "/kitchen":
		if (autonomy.kitchen == null or autonomy.is_paused or not autonomy.recording_allowed
				or character._private_use or body.get("room_pid") != OS.get_process_id()):
			return {"ok":false, "error":"kitchen_unavailable"}
		return autonomy.kitchen.request(body)
	elif method == "POST" and path == "/walk_segment":
		return _walk_segment(body)
	elif method == "GET" and path == "/travel_status":
		return _travel_status()
	elif method == "POST" and path == "/move":
		_clear_travel()
		return _handle_move(body)
	elif method == "POST" and path == "/use_furniture":
		return _handle_use_furniture(body)
	elif method == "POST" and path == "/stop":
		return _handle_stop(body)
	elif method == "POST" and path == "/create_voxel_furniture":
		return _handle_create_voxel_furniture(body)
	elif method == "POST" and path == "/update_layout":
		return _handle_update_layout(body)
	elif method == "POST" and path == "/update_canvas":
		return _handle_update_canvas(body)
	elif method == "POST" and path == "/manage_wish":
		return _handle_manage_wish(body)
	elif method == "POST" and path == "/save_snapshot":
		return _handle_save_snapshot()
	elif method == "POST" and path == "/capture_preview":
		return _handle_capture_preview(body)
	elif method == "POST" and path == "/reload_layout":
		return _handle_reload_layout()
	elif method == "POST" and path == "/workshop_view":
		return _workshop_view(body)
	elif method == "POST" and path == "/sync_world":
		return _handle_sync_world(body)
	elif method == "POST" and path == "/hold_decision":
		return _handle_hold_decision(body)
	elif method == "GET" and path == "/dialogue":
		return _handle_get_dialogue()
	elif method == "GET" and path == "/mac_permissions":
		return _handle_get_mac_permissions()
	elif method == "POST" and path == "/set_owner_presence":
		return _handle_set_owner_presence(body)
	elif method == "POST" and path == "/set_mac_automation":
		return _handle_set_mac_automation(body)
	elif method == "POST" and path == "/set_silence":
		return _handle_set_silence(body)
	elif method == "POST" and path == "/trigger_greeting_check":
		return _handle_trigger_greeting_check(body)
	elif method == "POST" and path == "/character_express":
		return _handle_character_express(body)
	elif method == "POST" and path == "/voice_lip_sync":
		return _handle_voice_lip_sync(body)
	return { "_status": 404, "ok": false, "error": "Unknown route: %s %s" % [method, path] }


# Only attest the already saved layout. Never accept geometry, paths or commands here.
func _workshop_view(body: Dictionary) -> Dictionary:
	var home = get_parent()
	var rid = body.get("room_id")
	var house = home._house
	if body.get("room_pid") != OS.get_process_id() or not house.active or rid not in house.ROOMS \
			or autonomy.is_paused or not autonomy.recording_allowed or character._private_use \
			or character._is_walking or autonomy._waiting_for_arrival or not autonomy._active_event_id.is_empty():
		return {"ok":false}
	if rid != active_room_id and room_builder.get_item_config(autonomy.current_item_id).get("type") != "tool_wall":
		return {"ok":false}
	var path: String = "res://data/"+house.neighbors._file_name(rid)
	if FileAccess.get_sha256(path) != body.get("digest"):
		return {"ok":false}
	if body.get("refresh",false) and rid != active_room_id:
		home._refresh_neighbors()
	var saved = JSON.parse_string(FileAccess.get_file_as_string(path))
	if not saved is Dictionary or not house.active or house.neighbors.layouts.get(rid) != saved:
		return {"ok":false}
	if rid == active_room_id and room_builder.current_layout != saved:
		return {"ok":false}
	if rid == "main_room" and home.lounge != null and not home.lounge.cat.clear_for_work(body.get("blocked",[])):
		return {"ok":false}
	return {"ok":true}


func _handle_get_state() -> Dictionary:
	var pos := character.global_position if character != null else Vector3.ZERO
	return {
		"ok": true,
		"owner": "矿泉水",
		"kitchen_available": autonomy.kitchen != null and autonomy.kitchen.available(),
		"room_pid": OS.get_process_id(),
		"need_clock": autonomy.need_clock(),
		"memory_history": autonomy.memory_history,
		"home_live": autonomy.recording_allowed and not autonomy.is_paused and DisplayServer.get_name() != "headless",
		"activity_view": get_parent().activity_view.summary(),
		"work_showcase": get_parent().showcase.summary(),
		"last_completed": autonomy.last_completed,
		"last_execution_fact": autonomy.last_execution_fact if autonomy != null else {},
		"environment_objects": room_builder.get_environment_observations(pos, autonomy.current_item_id if autonomy != null else "") if room_builder != null else {},
		"observer_view": character.observer_view(),
		"last_greeting": {} if character.last_greeting.get("trigger") == "lounge" else character.last_greeting,
		"current_memory": autonomy.current_memory,
		"character_grid": [int(floor(pos.x)), int(floor(pos.z))],
		"active_room_id": active_room_id,
		"active_floor": active_floor,
		"world_version": world_version,
		"world_room_count": world_room_count,
		"current_item_id": autonomy.current_item_id if autonomy != null else "",
		"walking": character != null and character._is_walking,
		"activity_in_progress": not autonomy._active_event_id.is_empty() or _using_local_furniture(),
		"current_pose": character._current_pose if character != null else "idle",
		"pending_owner_interaction": autonomy.get_pending_owner_interaction() if autonomy != null else {},
		"current_activity": autonomy.current_activity_name if autonomy != null else "",
		"current_wish": autonomy.current_wish_title if autonomy != null else "",
		"active_decision": autonomy.get_active_decision_summary() if autonomy != null else {},
		"silent_mode": {
			"active": autonomy.is_silent() if autonomy != null else false,
			"until": autonomy.silent_until if autonomy != null else 0.0,
		},
		"autonomy_paused": autonomy.is_paused if autonomy != null else false,
		"recent_logs": autonomy.activity_log if autonomy != null else [],
		"wishes": data_bridge.load_wishes().get("wishes", []) if data_bridge != null else [],
		"integrations": data_bridge.status_summary if data_bridge != null else {},
		"room_layout": room_builder.current_layout if room_builder != null else {},
		"module_errors": room_builder.module_errors if room_builder != null else {},
	}


func _clear_travel() -> void:
	_walking_decision = ""
	_approach = {}
	_crossing_id = ""
	_crossed = false


func _on_travel_arrival() -> void:
	if not _approach.is_empty():
		_approach.ready = character.global_position.is_equal_approx(_approach.start)
	elif not _crossing_id.is_empty():
		_crossed = character.global_position.is_equal_approx(_entry_point)


func _using_local_furniture()->bool:
	var trip=get_parent().get("spot")
	return trip!=null and trip.furniture.active()


func _travel_status() -> Dictionary:
	var pos := character.global_position
	return {
		"ok": true, "room_pid": OS.get_process_id(), "active_room_id": active_room_id,
		"world_version": world_version, "character_grid": [floori(pos.x), floori(pos.z)],
		"walking": character._is_walking, "decision_id": _walking_decision,
		"crossing_id": _crossing_id, "crossing_complete": _crossed and pos.is_equal_approx(_entry_point),
		"activity_in_progress": not autonomy._active_event_id.is_empty() or _using_local_furniture(),
		"autonomy_paused": autonomy.is_paused or not autonomy.recording_allowed,
	}


func _has_sill(rid: String, other: String, cell: Array) -> bool:
	for door in house_neighbors.layouts[rid].doorways:
		if door.room_id == other and door.cell == cell:
			return true
	return false


func _door_step(world: Dictionary, link: Dictionary, grid: Array) -> Dictionary:
	# HouseNeighbors has checked both openings and walkable cells. Only use
	# the same geometry the renderer is actually displaying.
	if not room_builder.use_connected_shell or house_neighbors == null:
		return {}
	var forward: bool = link.get("from_room") == active_room_id
	var other = link.get("to_room" if forward else "from_room")
	var cell = link.get("to_cell" if forward else "from_cell")
	if not other is String or not cell is Array:
		return {"error": "door_changed"}
	var origins: Dictionary = house_neighbors.origins
	if not origins.has(other):
		return {} # Stairs or an extension using the old room switch.
	if (world.get("active_room_id") != active_room_id or world.get("world_version") != world_version
			or link.get("kind") != "door" or not origins.has(active_room_id) or not world.get("rooms") is Dictionary
			or not _has_sill(active_room_id, other, grid) or not _has_sill(other, active_room_id, cell)):
		return {"error": "door_changed"}
	for rid in [active_room_id, other]:
		var origin: Vector3 = origins[rid]
		var meta = world.rooms.get(rid)
		if (not meta is Dictionary or meta.get("floor") != active_floor
				or meta.get("world_origin") != [origin.x, origin.y, origin.z]):
			return {"error": "door_changed"}
	var start := Vector3(grid[0] + 0.5, 0, grid[1] + 0.5)
	var finish := Vector3(cell[0] + 0.5, 0, cell[1] + 0.5)
	var offset: Vector3 = origins[active_room_id] - origins[other]
	var step := finish - (start + offset)
	if step != step.round() or step.length_squared() != 1.0 or step.y != 0:
		return {"error": "door_changed"}
	return {"id": str(Time.get_ticks_usec()), "ready": false, "link": link, "room": other, "cell": cell,
			"start": start, "offset": offset, "finish": finish, "rooms": world.rooms}


func _walk_segment(body: Dictionary) -> Dictionary:
	var state := _travel_status()
	var decision := str(body.get("decision_id", ""))
	if decision.is_empty() or state.autonomy_paused or state.walking or state.activity_in_progress or autonomy._waiting_for_arrival:
		return {"ok": false, "error": "room_busy"}
	for key in ["room_pid", "active_room_id", "world_version"]:
		if state[key] != body.get(key):
			return {"ok": false, "error": "room_changed"}
	# JSON numbers arrive as floats, while navigation uses integer cells.
	var start = body.get("start")
	var grid = body.get("grid")
	if not start is Array or start.size() != 2 or not grid is Array or grid.size() != 2:
		return {"ok": false, "error": "invalid_route"}
	for i in 2:
		if start[i] != state.character_grid[i] or typeof(grid[i]) not in [TYPE_INT, TYPE_FLOAT] or grid[i] != int(grid[i]):
			return {"ok": false, "error": "invalid_route"}
	var target := Vector2i(int(grid[0]), int(grid[1]))
	var nav := autonomy.pathfinder
	if not nav.is_walkable(target):
		return {"ok": false, "error": "blocked_landing"}
	var door := str(body.get("door_id", ""))
	var approach := {}
	if not door.is_empty():
		var matched := false
		var world := data_bridge._read_json("res://data/world_index.json")
		for link in world.get("connections", []):
			if link.get("connection_id") == door:
				matched = ((link.get("from_room") == active_room_id and link.get("from_cell") == grid)
					or (link.get("bidirectional", true) and link.get("to_room") == active_room_id and link.get("to_cell") == grid))
				if matched:
					approach = _door_step(world, link, grid)
				break
		if not matched or approach.has("error"):
			return {"ok": false, "error": "door_changed"}
	var route := nav.get_world_path(character.global_position, target)
	if route.is_empty():
		return {"ok": false, "error": "door_unreachable"}
	_clear_travel()
	_walking_decision = decision
	_approach = approach
	autonomy._rest_decision = ""
	if body.has("local_visit") and autonomy.kitchen!=null:
		autonomy.kitchen.ledger.depart("resident")
	autonomy._set_item_active(autonomy.current_item_id, false)
	autonomy.current_item_id = ""
	autonomy.current_activity_name = "在房间里走动" if door.is_empty() else "走向房门"
	autonomy._timer = maxf(autonomy._timer, route.size() / maxf(0.1, character.move_speed) * 1.6 + 3.0)
	character.walk_along_path(route)
	return {"ok": true, "execution_status": "in_transit", "crossing_id": approach.get("id", "")}


func _handle_move(body: Dictionary) -> Dictionary:
	var gx := int(body.get("x", 5))
	var gz := int(body.get("z", 5))
	var thought := str(body.get("thought", ""))
	if autonomy != null:
		autonomy.walk_to_grid(gx, gz, thought)
	return { "ok": true, "moved_to": [gx, gz], "thought": thought }


func _can_observe_rest(body: Dictionary) -> bool:
	return (body.get("decision_source") == "autonomous_studio"
			and body.get("decision_id") is String and not body.decision_id.strip_edges().is_empty()
			and body.get("observed_rest") is bool and body.observed_rest)


const LoungeRoom := preload("res://scripts/integrations/lounge_room.gd")


func _handle_use_furniture(body: Dictionary) -> Dictionary:
	if body.has("expected_room_id") and (body.expected_room_id != active_room_id or autonomy.is_paused
			or not autonomy.recording_allowed or (room_builder.current_layout.get("home_suite") == 1
			and (character._is_walking or autonomy._waiting_for_arrival or not autonomy._active_event_id.is_empty()))):
		return {"ok": false, "error": "room_changed_or_busy"}
	var item_id := str(body.get("item_id", ""))
	var thought := str(body.get("thought", ""))
	var dec_id := str(body.get("decision_id", ""))
	var dec_src := str(body.get("decision_source", "external"))
	var imode := str(body.get("interaction_mode", ""))
	var iextra := {}
	if imode == "sleep" and _can_observe_rest(body):
		iextra["observed_rest"] = true
	if body.get("paint_step") in ["continue","meal","pause","sample","pen","other","idea"]:
		iextra.paint_step=body.paint_step
	if body.has("stroke_cells"):
		iextra["stroke_cells"] = body["stroke_cells"]
	if body.has("stroke_color"):
		iextra["stroke_color"] = body["stroke_color"]
	if item_id.is_empty() or room_builder == null or room_builder.get_item_config(item_id).is_empty():
		return { "_status": 400, "ok": false, "error": "Item not found: " + item_id }
	if body.has("tool_step"):
		var step=str(body.tool_step)
		if (not character.TOOL_STEPS.has(step) or character.TOOL_STEPS[step][0]!=imode
				or room_builder.get_item_config(item_id).get("type")!="computer"
				or dec_src!="autonomous_studio" or dec_id.is_empty() or body.has("facility") or body.has("cooking")):
			return {"ok":false,"error":"invalid_tool_step"}
		iextra.tool_step=step
		thought=""
	if body.has("facility"):
		if (not body.facility is Dictionary or body.get("expected_room_id") != active_room_id
				or dec_src != "autonomous_studio" or body.get("room_pid") != OS.get_process_id()
				or character._private_use or body.has("cooking") or autonomy.kitchen == null
				or not autonomy.kitchen.authorized(body) or autonomy.kitchen.objects == null
				or autonomy.kitchen.objects.test_order(active_room_id,item_id,body.facility,dec_id,imode).is_empty()):
			return {"ok":false,"error":"facility_changed"}
		iextra = {"facility":body.facility.duplicate(true)}
		thought = ""
	if imode == "check_mail":
		if (body.get("expected_room_id") != active_room_id
				or room_builder.get_item_config(item_id).get("type") != "photo_wall"
				or dec_src != "autonomous_studio" or dec_id.is_empty() or autonomy.is_silent()
				or body.get("room_pid") != OS.get_process_id() or autonomy.kitchen == null
				or not autonomy.kitchen.authorized(body) or autonomy.kitchen.foyer == null
				or not autonomy.kitchen.foyer.available() or body.has("cooking")):
			return {"ok":false,"error":"foyer_unavailable"}
		iextra = {"foyer":true}
		thought = ""
	if imode in LoungeRoom.MODES:
		var kind := str(room_builder.get_item_config(item_id).get("type", ""))
		if (body.has("cooking") or body.get("expected_room_id") != room_builder.active_room_id
				or dec_src != "autonomous_studio" or character._private_use
				or body.get("room_pid") != OS.get_process_id() or autonomy.kitchen == null
				or not autonomy.kitchen.authorized(body) or autonomy.kitchen.lounge == null
				or not autonomy.kitchen.lounge.check(kind,imode,body.get("decision_id"))):
			return {"ok":false,"error":"invalid_lounge_request"}
		iextra.lounge = LoungeRoom.MODES[imode].op
	if body.has("cooking"):
		if (autonomy.kitchen == null or body.get("room_pid") != OS.get_process_id()
				or character._private_use or autonomy.is_paused or not autonomy.recording_allowed):
			return {"ok":false, "error":"kitchen_unavailable"}
		var kind := str(room_builder.get_item_config(item_id).get("type", ""))
		var check := autonomy.kitchen.validate(body, kind, active_room_id)
		if check.get("ok") != true:
			return {"ok":false, "error":check.get("error", "kitchen_unavailable")}
		iextra["cooking"] = body.cooking.duplicate(true)
	# Separate origin vs experience recording eligibility: ONLY trusted internal autonomous sources
	# (`autonomous_studio` / `life_engine`) are eligible; visitor/manual/external/isolated are NOT!
	var is_autonomous_origin := dec_src in ["autonomous_studio", "life_engine"]
	_clear_travel()
	var accepted := autonomy.direct_to_item(item_id, false, thought, {}, "", is_autonomous_origin, "", dec_id, dec_src, imode, iextra)
	if not accepted:
		return {
			"_status": 409,
			"ok": false,
			"item_id": item_id,
			"decision_id": dec_id,
			"execution_status": "blocked_by_active_decision",
			"active_decision": autonomy.get_active_decision_summary(),
		}
	var ic := room_builder.get_item_interact_cell(item_id)
	return {
		"ok": true,
		"active_room_id": active_room_id,
		"active_floor": active_floor,
		"item_id": item_id,
		"target_interact_cell": [ic.x, ic.y],
		"meal_managed": iextra.has("cooking") or (autonomy.kitchen != null
			and room_builder.get_item_config(item_id).get("type") == "dining_table"),
		"thought": thought,
		"decision_id": dec_id,
		"arrived": false,
		"execution_status": "in_transit",
	}


func _handle_stop(body: Dictionary) -> Dictionary:
	var pause := bool(body.get("paused", true))
	var thought := str(body.get("thought", ""))
	if autonomy != null:
		autonomy.is_paused = pause
		if pause and not _walking_decision.is_empty():
			if not _crossing_id.is_empty() and character._is_walking:
				# The local origin already changed. Stay on the nearest part of
				# the sill inside this room, without firing an arrival.
				var pos := character.global_position
				pos.x = clampf(pos.x, 0.01, room_builder.grid_w - 0.01)
				pos.z = clampf(pos.z, 0.01, room_builder.grid_d - 0.01)
				character.global_position = pos
			_clear_travel()
			character.clear_room_path()
	if character != null and not thought.is_empty():
		character.set_thought(thought)
	return { "ok": true, "autonomy_paused": pause }


func _save_room_edit(layout: Dictionary) -> bool:
	if layout.is_empty() or room_builder.current_layout != data_bridge.load_room_layout():
		return false
	if layout.get("home_suite") == 1:
		if layout.get("room_id") != active_room_id:
			return false
		var nav := RoomGridPathfinder.new()
		nav.rebuild_from_layout(layout)
		var pos := character.global_position
		var current := Vector2i(floori(pos.x), floori(pos.z))
		if not nav.is_walkable(current):
			return false
		for door in layout.get("doorways", []):
			var cell := Vector2i(door.cell[0], door.cell[1])
			if not nav.is_walkable(cell) or nav.astar.get_id_path(current, cell).is_empty():
				return false
		for item in layout.get("items", []):
			if item.has("interact_cell"):
				var pair = item.interact_cell
				if not pair is Array or pair.size() != 2:
					return false
				var target := Vector2i(int(pair[0]), int(pair[1]))
				if not nav.is_walkable(target) or nav.astar.get_id_path(current, target).is_empty():
					return false
		layout["layout_version"] = int(layout.get("layout_version", 1)) + 1
	return data_bridge.save_room_layout(layout)


func _handle_create_voxel_furniture(body: Dictionary) -> Dictionary:
	if data_bridge == null or room_builder == null:
		return { "_status": 500, "ok": false, "error": "Bridge not initialized" }
	var item_id := str(body.get("id", "custom_" + str(Time.get_unix_time_from_system())))
	var item_name := str(body.get("name", "✨ 矿泉水亲手造的家具"))
	var grid_arr: Array = body.get("grid", [5, 5])
	var fp_arr: Array = body.get("footprint", [1, 1])
	var voxels: Array = body.get("voxels", [])
	var desc := str(body.get("description", "矿泉水自己用体素坐标亲手设计并造出的家具！"))
	if voxels.is_empty():
		return { "_status": 400, "ok": false, "error": "voxels array cannot be empty; format [[x,y,z,\"#RRGGBB\",emissive], ...]" }

	var layout := data_bridge.load_room_layout()
	var items: Array = layout.get("items", [])
	# Replace existing item with same id if present
	var new_item := {
		"id": item_id,
		"type": "custom",
		"name": item_name,
		"grid": [int(grid_arr[0]), int(grid_arr[1])],
		"footprint": [int(fp_arr[0]), int(fp_arr[1])],
		"rotation": int(body.get("rotation", 0)),
		"interact_cell": body.get("interact_cell", [clampi(int(grid_arr[0]), 0, 9), clampi(int(grid_arr[1]) + 1, 0, 9)]),
		"interact_label": str(body.get("interact_label", "")),
		"interact_pose": str(body.get("interact_pose", "idle")),
		"walkable": bool(body.get("walkable", false)),
		"binding": "ai_created",
		"description": desc,
		"voxels": voxels,
	}
	var replaced := false
	for i in range(items.size()):
		if str(items[i].get("id", "")) == item_id:
			items[i] = new_item
			replaced = true
			break
	if not replaced:
		items.append(new_item)
	layout["items"] = items
	if not _save_room_edit(layout):
		return {"ok": false, "error": "room_changed_or_blocked"}
	layout_mutated.emit(layout)
	if character != null:
		character.set_thought("🛠️ 我亲手造了新家具：%s！" % item_name)
	return { "ok": true, "id": item_id, "voxel_count": voxels.size(), "replaced": replaced }


func _handle_update_layout(body: Dictionary) -> Dictionary:
	if data_bridge == null:
		return { "_status": 500, "ok": false, "error": "Bridge not initialized" }
	var layout := data_bridge.load_room_layout()
	var changed := false

	if body.has("theme"):
		layout["theme"] = str(body["theme"])
		changed = true

	var items: Array = layout.get("items", [])
	var action := str(body.get("action", ""))
	var item_id := str(body.get("item_id", ""))

	if action == "remove" and not item_id.is_empty():
		for i in range(items.size() - 1, -1, -1):
			if str(items[i].get("id", "")) == item_id:
				items.remove_at(i)
				changed = true
	elif action == "move" and not item_id.is_empty():
		for item in items:
			if str(item.get("id", "")) == item_id:
				if body.has("grid"):
					item["grid"] = body["grid"]
				if body.has("rotation"):
					item["rotation"] = int(body["rotation"])
				if body.has("interact_cell"):
					item["interact_cell"] = body["interact_cell"]
				changed = true
	elif action == "replace_type" and not item_id.is_empty():
		for item in items:
			if str(item.get("id", "")) == item_id:
				item["type"] = str(body.get("new_type", item.get("type", "storage_box")))
				if body.has("name"):
					item["name"] = str(body["name"])
				if body.has("description"):
					item["description"] = str(body["description"])
				changed = true

	if not changed:
		return { "_status": 400, "ok": false, "error": "No valid layout change provided (theme or action: move/remove/replace_type)" }

	layout["items"] = items
	if not _save_room_edit(layout):
		return {"ok": false, "error": "room_changed_or_blocked"}
	layout_mutated.emit(layout)
	return { "ok": true, "theme": layout.get("theme", ""), "item_count": items.size() }


func _handle_update_canvas(body: Dictionary) -> Dictionary:
	if data_bridge == null or room_builder == null:
		return { "_status": 500, "ok": false, "error": "Bridge not initialized" }
	var progress := clampf(float(body.get("progress", 1.0)), 0.0, 1.0)
	var title := str(body.get("title", ""))
	var pixel_grid = body.get("pixel_grid", null)

	var state_patch := { "painting_progress": progress }
	if pixel_grid != null:
		if not preload("res://scripts/voxel/canvas_surface.gd").valid_grid(pixel_grid) or pixel_grid.size() not in [8,128]:
			return {"ok":false,"error":"invalid_pixel_grid"}
		state_patch["pixel_grid"] = pixel_grid

	# Only change the unique easel in the currently loaded room.
	var layout := data_bridge.load_room_layout()
	var easel := {}
	for item in layout.get("items", []):
		if item.get("type") == "easel":
			if not easel.is_empty():
				return {"ok": false, "error": "ambiguous_easel"}
			easel = item
	var easel_id := str(easel.get("id", ""))
	if easel_id.is_empty() or room_builder.get_item_config(easel_id).get("type") != "easel":
		return {"ok": false, "error": "no_easel_in_active_room"}
	# The actual studio already owns the pixels. Keep them out of shared layouts.
	if body.has("artwork_id") and autonomy!=null and autonomy.kitchen.objects!=null:
		var objects=autonomy.kitchen.objects
		var active:Dictionary=objects.Sketch._read("active_canvas")
		if active.is_empty() or active.art!=body.artwork_id or active.art==objects.clipped() or active.canvas.pixels!=pixel_grid:
			return {"ok":false,"error":"inactive_canvas"}
		objects.sync_wall(0.0)
		return {"ok":true,"title":title,"progress":progress,"custom_pixels":true}
	easel.merge(state_patch, true)
	if not title.is_empty():
		easel["painting_title"] = title
	if not _save_room_edit(layout):
		return {"ok": false, "error": "canvas_save_failed"}
	room_builder.current_layout = layout.duplicate(true)
	room_builder._item_configs[easel_id] = easel
	room_builder.update_item_state(easel_id, state_patch)
	layout_mutated.emit(layout)
	if character != null and not title.is_empty():
		character.set_thought("🎨 更新了画作 %s (%d%%)" % [title, int(round(progress * 100.0))])
	return { "ok": true, "title": title, "progress": progress, "custom_pixels": pixel_grid is Array }


func _handle_manage_wish(body: Dictionary) -> Dictionary:
	if data_bridge == null:
		return { "_status": 500, "ok": false, "error": "Bridge not initialized" }
	var action := str(body.get("action", "list"))
	var doc := data_bridge.load_wishes()
	var wishes: Array = doc.get("wishes", [])

	if action == "list":
		return { "ok": true, "wishes": wishes }
	elif action == "add":
		if str(body.get("id", "")).begins_with("home_"):
			if autonomy.is_paused or not autonomy.recording_allowed or int(body.get("room_pid", -1)) != OS.get_process_id():
				return { "_status": 409, "ok": false, "error": "Room changed" }
			if data_bridge._read_json(data_bridge.WISHES_PATH).get("wishes") != wishes:
				return { "_status": 409, "ok": false, "error": "Invalid wishes file" }
			for target in body.get("target_items", []):
				if room_builder.get_item_config(str(target)).is_empty():
					return { "_status": 409, "ok": false, "error": "Target changed" }
		for existing in wishes:
			if existing.get("id") == body.get("id", ""):
				return { "ok": true, "wish": existing, "existing": true }
		var dt := Time.get_datetime_dict_from_system()
		var new_wish := {
			"id": str(body.get("id", "wish_" + str(Time.get_unix_time_from_system()))),
			"title": str(body.get("title", "新的小打算")),
			"reason": str(body.get("reason", "")),
			"source": str(body.get("source", "AI 自主产生")),
			"target_items": body.get("target_items", ["computer", "diary"]),
			"progress": clampf(float(body.get("progress", 0.0)), 0.0, 1.0),
			"status": "active",
			"created_at": "%04d-%02d-%02d" % [int(dt["year"]), int(dt["month"]), int(dt["day"])],
		}
		if str(new_wish["id"]).begins_with("home_"):
			new_wish["experience_id"] = str(body.get("experience_id", ""))
			new_wish["mem0_id"] = str(body.get("mem0_id", ""))
		wishes.append(new_wish)
		doc["wishes"] = wishes
		if not data_bridge.save_wishes(doc):
			return { "_status": 500, "ok": false, "error": "Wish not saved" }
		if character != null:
			character.set_thought("🌟 新愿望：%s" % str(new_wish["title"]))
		return { "ok": true, "wish": new_wish }
	elif action == "update":
		var wid := str(body.get("id", ""))
		for w in wishes:
			if str(w.get("id", "")) == wid:
				if body.has("progress"):
					w["progress"] = clampf(float(body["progress"]), 0.0, 1.0)
				if body.has("status"):
					w["status"] = str(body["status"])
				if body.has("reason"):
					w["reason"] = str(body["reason"])
				doc["wishes"] = wishes
				if not data_bridge.save_wishes(doc):
					return { "_status": 500, "ok": false, "error": "Wish not saved" }
				return { "ok": true, "wish": w }
		return { "_status": 404, "ok": false, "error": "Wish not found: " + wid }

	return { "_status": 400, "ok": false, "error": "Unknown wish action: " + action }


func _handle_save_snapshot() -> Dictionary:
	if data_bridge == null or room_builder == null:
		return { "_status": 500, "ok": false, "error": "Bridge not initialized" }
	var date_str := data_bridge.save_today_snapshot(room_builder.current_layout)
	return { "ok": true, "date": date_str }


func _handle_hold_decision(body: Dictionary) -> Dictionary:
	if autonomy == null:
		return { "_status": 500, "ok": false, "error": "Autonomy not initialized" }
	var dec_id := str(body.get("decision_id", ""))
	var dec_src := str(body.get("decision_source", "autonomous_studio"))
	var mode := str(body.get("mode", "keep_current"))
	var dur := float(body.get("duration_seconds", 360.0))
	var summary := autonomy.hold_decision(dec_id, dec_src, mode, dur, _can_observe_rest(body))
	return { "ok": true, "mode": mode, "active_decision": summary, "interrupted_current": false }


# Dialogues are append-only. Project the private receipt onto its own message only.
func _chat_delivery(message: Dictionary) -> void:
	if message.get("sender") != "owner" or message.get("chat_delivery") != "processing":
		return
	var mid := str(message.get("message_id",""))
	if not mid.begins_with("owner_") or not mid.is_valid_identifier() or mid.length() > 80:
		return
	var path := "res://data/.dialogue/" + mid + ".json"
	var data := DirAccess.open("res://data")
	if data != null and not data.is_link(".dialogue") and not data.is_link(".dialogue/"+mid+".json") and FileAccess.file_exists(path):
		var r = JSON.parse_string(FileAccess.get_file_as_string(path))
		if r is Dictionary and r.get("status") in ["replied","silent","timeout","invalid","unavailable","failed","project_failed","reply_failed"]:
			message.chat_delivery = r.status
			message.read_by_ai = r.status in ["replied","silent","project_failed","reply_failed"]
			return
	if Time.get_unix_time_from_system() - float(message.get("submitted_unix",0)) > 120:
		message.chat_delivery = "unconfirmed"


func _handle_get_dialogue() -> Dictionary:
	var inbox_path := ProjectSettings.globalize_path("res://data/dialogue_inbox.jsonl")
	var msgs: Array = []
	if FileAccess.file_exists(inbox_path):
		var lines := FileAccess.get_file_as_string(inbox_path).split("\n", false)
		var start_idx := maxi(0, lines.size() - 20)
		for i in range(start_idx, lines.size()):
			var parsed = JSON.parse_string(lines[i])
			if parsed is Dictionary:
				_chat_delivery(parsed)
				msgs.append(parsed)
	var presence := preload("res://scripts/integrations/quiet_company.gd").read_presence()
	var reg_path := ProjectSettings.globalize_path("res://data/projects/registry.json")
	var projects: Array = []
	if FileAccess.file_exists(reg_path):
		var r = JSON.parse_string(FileAccess.get_file_as_string(reg_path))
		if r is Dictionary and r.get("projects") is Array:
			projects = r["projects"]
	return { "ok": true, "messages": msgs, "owner_presence": presence, "projects": projects }


func _handle_get_mac_permissions() -> Dictionary:
	# Check TCC permissions from the ACTUAL running Godot process tree (not dev terminal!)
	var script_path := ProjectSettings.globalize_path("res://brain/mac_ui_bridge.py")
	var out: Array = []
	var code := OS.execute("python3", PackedStringArray(["-B", "-c",
		"import sys,json; sys.path.insert(0, '%s'); import mac_ui_bridge; print(json.dumps(mac_ui_bridge.check_macos_permissions(), ensure_ascii=False))" % script_path.get_base_dir()
	]), out, true)
	if code == 0 and not out.is_empty():
		var parsed = JSON.parse_string(str(out[0]).strip_edges())
		if parsed is Dictionary:
			parsed["checked_from_godot_pid"] = OS.get_process_id()
			return parsed
	return { "ok": false, "checked_from_godot_pid": OS.get_process_id(), "error": "permission_probe_failed" }


func _handle_set_owner_presence(body: Dictionary) -> Dictionary:
	var mode := str(body.get("mode","")).strip_edges().to_lower()
	var result := preload("res://scripts/integrations/quiet_company.gd").write_presence(mode)
	if result.get("ok") and get_parent()!=null and get_parent().get("company")!=null:
		get_parent().company.sync_mode()
	return result


func _handle_set_mac_automation(body: Dictionary) -> Dictionary:
	var p := ProjectSettings.globalize_path("res://data/mac_automation_control.json")
	var cur := { "paused": false, "owner_takeover": false }
	if FileAccess.file_exists(p):
		var parsed = JSON.parse_string(FileAccess.get_file_as_string(p))
		if parsed is Dictionary:
			cur = parsed
	if body.has("paused"):
		cur["paused"] = bool(body["paused"])
	if body.has("owner_takeover"):
		cur["owner_takeover"] = bool(body["owner_takeover"])
	cur["updated_at"] = Time.get_datetime_string_from_system()
	var tmp := p + ".tmp"
	var f := FileAccess.open(tmp, FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify(cur, "\t"))
		f.close()
		DirAccess.rename_absolute(tmp, p)
	return { "ok": true, "control": cur }


func _handle_set_silence(body: Dictionary) -> Dictionary:
	var silent := bool(body.get("silent", true))
	var duration := float(body.get("duration_seconds", 600.0))
	if autonomy != null:
		autonomy.set_silence(silent, duration)
	return {
		"ok": true,
		"silent": autonomy.is_silent() if autonomy != null else false,
		"until": autonomy.silent_until if autonomy != null else 0.0,
	}


func _handle_character_express(body: Dictionary) -> Dictionary:
	if character == null or autonomy == null:
		return {"_status": 500, "ok": false, "error": "Character not ready"}
	var mode := str(body.get("mode", "none")).strip_edges().to_lower()
	var text := str(body.get("text", "")).strip_edges()
	var trigger := str(body.get("trigger", "model_choice")).strip_edges()
	var duration := float(body.get("duration", 2.6))
	var imode := str(body.get("interaction_mode", "")).strip_edges()
	if autonomy.is_silent():
		autonomy.resolve_owner_interaction("silent_respected", "none")
		return {"ok": true, "expressed": false, "mode": "none", "reason": "silent_active"}
	# A reply cannot start a cat visit without a target, contact or end timer.
	# Leave an existing activity intact and allow the outward expression.
	if not imode.is_empty() and imode in ["paint_inspect", "computer_type", "computer_mouse", "computer_observe", "diary_read", "diary_write", "read", "window_gaze", "inspect_low"]:
		character.set_interaction_context(room_builder, autonomy.current_item_id, imode, body)
		character.set_activity_pose(imode, text if not text.is_empty() else character._normal_text)
	var expressed := character.express_to_observer(mode, text, trigger, duration)
	autonomy.resolve_owner_interaction("responded" if expressed else "declined_or_sleeping", mode if expressed else "none")
	return {
		"ok": true,
		"expressed": expressed,
		"mode": mode if expressed else "none",
		"current_pose": character._current_pose,
	}


func _handle_voice_lip_sync(body: Dictionary) -> Dictionary:
	if character == null:
		return {"_status": 500, "ok": false, "error": "Character not ready"}
	if bool(body.get("stop", false)):
		character.stop_lip_sync()
		return {"ok": true, "lip_sync_active": false}
	var frames = body.get("frames", [])
	var rate := float(body.get("rate_hz", 20.0))
	if frames is Array and not frames.is_empty():
		character.set_lip_sync_envelope(frames, rate)
	return {"ok": true, "lip_sync_active": character._lip_sync_active}


func _handle_trigger_greeting_check(body: Dictionary) -> Dictionary:
	var clicked := bool(body.get("clicked", false))
	var before_greet: Dictionary = character.last_greeting.duplicate(true) if character != null else {}
	if autonomy != null:
		autonomy.greet_viewer(clicked)
	var active := character.greeting_active() if character != null else false
	var after_greet: Dictionary = character.last_greeting.duplicate(true) if character != null else {}
	return {
		"ok": true,
		"silent": autonomy.is_silent() if autonomy != null else false,
		"greeting_triggered": active or (after_greet != before_greet),
		"greeting_active": active,
	}


func load_active_world_state(crossing: Dictionary = {}) -> Dictionary:
	var idx_path := "res://data/world_index.json"
	if not FileAccess.file_exists(idx_path):
		return {"ok": false, "legacy_single_room": true}
	var parsed = JSON.parse_string(FileAccess.get_file_as_string(idx_path))
	if not (parsed is Dictionary):
		return {"ok": false, "error": "invalid_world_index"}
	var pose = parsed.get("character_pose", {})
	var target_rid := str(parsed.get("active_room_id", ""))
	if target_rid.is_empty() and pose is Dictionary:
		target_rid = str(pose.get("room_id", "main_room"))
	if target_rid.is_empty():
		target_rid = "main_room"
	var rooms_raw = parsed.get("rooms", {})
	var matched_room: Dictionary = {}
	var room_total := 1
	if rooms_raw is Dictionary:
		room_total = maxi(1, (rooms_raw as Dictionary).size())
		if (rooms_raw as Dictionary).has(target_rid) and rooms_raw[target_rid] is Dictionary:
			matched_room = rooms_raw[target_rid]
		else:
			for k in (rooms_raw as Dictionary).keys():
				if rooms_raw[k] is Dictionary:
					matched_room = rooms_raw[k]
					target_rid = str(matched_room.get("room_id", str(k)))
					break
	elif rooms_raw is Array:
		room_total = maxi(1, (rooms_raw as Array).size())
		for r in rooms_raw:
			if r is Dictionary and str(r.get("room_id", "")) == target_rid:
				matched_room = r
				break
		if matched_room.is_empty() and not (rooms_raw as Array).is_empty() and rooms_raw[0] is Dictionary:
			matched_room = rooms_raw[0]
			target_rid = str(matched_room.get("room_id", "main_room"))
	var rel_layout := str(matched_room.get("layout_file", "room_layout.json"))
	if rel_layout.is_absolute_path() or ".." in rel_layout or "\\" in rel_layout:
		return {"ok": false, "error": "invalid_layout_path"}
	var full_layout := "res://data/" + rel_layout
	if not FileAccess.file_exists(full_layout):
		return {"ok": false, "error": "layout_file_missing:" + rel_layout}
	var lay_parsed = JSON.parse_string(FileAccess.get_file_as_string(full_layout))
	if not (lay_parsed is Dictionary):
		return {"ok": false, "error": "invalid_room_layout:" + rel_layout}
	var floor_idx := int(matched_room.get("floor", 0))
	var char_grid: Array = []
	if pose is Dictionary and pose.get("grid") is Array and (pose["grid"] as Array).size() == 2:
		char_grid = pose["grid"]
	if str(lay_parsed.get("room_id", target_rid)) != target_rid:
		return {"ok": false, "error": "room_layout_mismatch"}
	if not crossing.is_empty():
		if (target_rid != crossing.room or not pose is Dictionary or pose.get("room_id") != target_rid or char_grid != crossing.cell
				or parsed.get("world_version") != world_version or parsed.get("active_floor") != active_floor
				or rooms_raw != crossing.rooms or crossing.link not in parsed.get("connections", [])
				or lay_parsed != house_neighbors.layouts.get(target_rid)):
			return {"ok": false, "error": "door_changed"}
	elif not _approach.is_empty() and target_rid != active_room_id:
		return {"ok": false, "error": "missing_crossing"}
	data_bridge.active_layout_path = full_layout
	data_bridge.mark_layout_synced()
	active_room_id = target_rid
	active_floor = floor_idx
	world_version = int(parsed.get("world_version", 1))
	world_room_count = room_total
	return {
		"ok": true,
		"room_id": target_rid,
		"floor": floor_idx,
		"world_version": world_version,
		"room_count": world_room_count,
		"character_grid": char_grid,
		"layout": lay_parsed,
	}


func _handle_sync_world(body: Dictionary) -> Dictionary:
	if data_bridge == null:
		return { "_status": 500, "ok": false, "error": "Bridge not initialized" }
	if room_builder.current_layout.get("home_suite") == 1 and (autonomy.is_paused or not autonomy.recording_allowed
			or character._is_walking or autonomy._waiting_for_arrival or not autonomy._active_event_id.is_empty()):
		return {"ok": false, "error": "room_busy"}
	var step := {}
	if body.has("crossing_id"):
		if (_approach.is_empty() or not _approach.ready or body.crossing_id != _approach.id or body.get("room_pid") != OS.get_process_id()
				or _walking_decision.is_empty() or body.get("decision_id") != _walking_decision
				or not room_builder.use_connected_shell or not character.global_position.is_equal_approx(_approach.start)):
			return {"ok": false, "error": "invalid_crossing"}
		step = _approach
		_approach = {}
	var ws := load_active_world_state(step)
	if not bool(ws.get("ok", false)):
		if step.is_empty() and bool(ws.get("legacy_single_room", false)):
			var fb := _handle_reload_layout()
			fb["active_room_id"] = "main_room"
			fb["active_floor"] = 0
			fb["room_count"] = 1
			return fb
		return { "_status": 500, "ok": false, "error": str(ws.get("error", "sync_world_failed")) }
	var layout: Dictionary = ws["layout"]
	var char_grid: Array = ws.get("character_grid", [])
	data_bridge.mark_layout_synced()
	world_room_switched.emit(layout, char_grid, active_room_id, active_floor)
	if not step.is_empty():
		if not room_builder.use_connected_shell or not character.global_position.is_equal_approx(step.finish):
			_clear_travel()
			return {"ok": false, "error": "door_changed"}
		# The room switch rebased the camera and house. Rebase the old foot
		# position in this same frame, then walk the remaining metre normally.
		_crossing_id = step.id
		_entry_point = step.finish
		character.global_position = step.start + step.offset
		autonomy.current_activity_name = "穿过房门"
		autonomy._timer = maxf(autonomy._timer, 1.6 / maxf(0.1, character.move_speed) + 3.0)
		character.walk_along_path([_entry_point])
	else:
		_clear_travel()
	var ids: Array[String] = []
	for it in layout.get("items", []):
		if it is Dictionary:
			ids.append(str(it.get("id", "")))
	var pos := character.global_position if character != null else Vector3.ZERO
	var result := {
		"ok": true,
		"active_room_id": active_room_id,
		"active_floor": active_floor,
		"world_version": world_version,
		"room_count": world_room_count,
		"item_count": ids.size(),
		"item_ids": ids,
		"character_grid": [int(floor(pos.x)), int(floor(pos.z))],
	}
	if not step.is_empty():
		result.merge(_travel_status())
		result.execution_status = "crossing_door"
	return result


func _handle_reload_layout() -> Dictionary:
	if data_bridge == null:
		return { "_status": 500, "ok": false, "error": "Bridge not initialized" }
	# Multi-room safety: when world_index.json exists, reload the ACTIVE room's layout file
	# instead of clobbering secondary rooms with main_room's room_layout.json!
	if FileAccess.file_exists("res://data/world_index.json"):
		return _handle_sync_world({})
	var layout := data_bridge.load_room_layout()
	if layout.is_empty():
		return { "_status": 500, "ok": false, "error": "Failed to read room_layout.json" }
	data_bridge.mark_layout_synced()
	layout_mutated.emit(layout)
	var ids: Array[String] = []
	for it in layout.get("items", []):
		if it is Dictionary:
			ids.append(str(it.get("id", "")))
	return { "ok": true, "active_room_id": active_room_id, "item_count": ids.size(), "item_ids": ids }


func _handle_capture_preview(body: Dictionary) -> Dictionary:
	if get_parent().get("resident_screen")!=null and get_parent().resident_screen.blocked:
		return {"ok":false,"error":"observation_closed"}
	if get_parent().get("objects")!=null and get_parent().objects.relief_visible():
		return {"_status":409,"ok":false,"error":"private_overlay"}
	if character!=null and (character._private_use or character.private_frame):
		return {"_status":409,"ok":false,"error":"private_overlay"}
	if (get_parent().hud.need_panel.capture_blocked or get_parent().kitchen_panel.capture_blocked
			or get_parent().lounge_panel.capture_blocked or get_parent().life_bubble.capture_blocked
			or get_parent().appearance_panel.capture_blocked or get_parent().api_panel.capture_blocked or get_parent().company_panel.capture_blocked or get_parent().goal_panel.capture_blocked or get_parent().foyer_panel.capture_blocked or get_parent().art_panel.capture_blocked or get_parent().workshop_panel.capture_blocked
			or (get_parent().hud.reading_mode and get_parent().hud._chat_panel.is_visible_in_tree())):
		return {"_status": 409, "ok": false, "error": "private_overlay"}
	var raw_name := str(body.get("name", "live_check")).get_file().get_basename()
	var safe_name := raw_name.validate_filename()
	if safe_name.is_empty():
		safe_name = "live_check"
	var vp := get_viewport()
	if vp == null or vp.get_texture() == null:
		return { "_status": 500, "ok": false, "error": "Viewport texture unavailable" }
	var img := vp.get_texture().get_image()
	if img == null or img.is_empty():
		return { "_status": 500, "ok": false, "error": "Empty viewport image" }
	get_parent().life_sidebar.mask_preview(img)
	get_parent().spot_card.mask_preview(img)
	get_parent().fixture_bubble.mask_preview(img)
	get_parent().play_dock.mask_preview(img)
	get_parent().handplay.mask_preview(img)
	var dir_abs := ProjectSettings.globalize_path("res://previews")
	DirAccess.make_dir_recursive_absolute(dir_abs)
	var out_abs := dir_abs.path_join(safe_name + ".png")
	var err := img.save_png(out_abs)
	if err != OK:
		return { "_status": 500, "ok": false, "error": "save_png failed: %d" % err }
	return { "ok": true, "path": out_abs, "width": img.get_width(), "height": img.get_height() }


func _send_json(peer: StreamPeerTCP, status_code: int, data: Dictionary) -> void:
	var clean := data.duplicate()
	clean.erase("_status")
	var json_str := JSON.stringify(clean)
	var body_bytes := json_str.to_utf8_buffer()
	var status_text := "OK" if status_code == 200 else ("Bad Request" if status_code == 400 else "Error")
	var headers := "HTTP/1.1 %d %s\r\nContent-Type: application/json; charset=utf-8\r\nContent-Length: %d\r\nConnection: close\r\n\r\n" % [
		status_code, status_text, body_bytes.size()
	]
	peer.put_data(headers.to_utf8_buffer())
	peer.put_data(body_bytes)
