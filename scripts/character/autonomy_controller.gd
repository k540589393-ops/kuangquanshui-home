class_name AutonomyController
extends Node

## Independent life loop for Kuangquanshui.
## Decides what she wants to do (or responds to visitor / Mac / Mem0 / NAS events),
## walks her to the corresponding object, and drives live visual state updates.

signal activity_changed(activity_info: Dictionary)
signal log_appended(entry: String)

var room_builder: RoomBuilder
var pathfinder: RoomGridPathfinder
var character: VoxelCharacter
var data_bridge: DataBridge
const KitchenSession := preload("res://scripts/integrations/kitchen_session.gd")
var kitchen: KitchenSession
var _kitchen_decision := ""
const LoungeRoom := preload("res://scripts/integrations/lounge_room.gd")
var _lounge_decision := ""

var is_paused: bool = false:
	set(value):
		is_paused = value
		if value:
			_need_last_tick = -1
			cancel_experience()

var recording_allowed := true
var silent_until: float = 0.0
var _was_silent: bool = false
var _experience: Dictionary = {}
var last_completed: Dictionary = {}
var current_item_id: String = ""
var current_activity_name: String = "发呆中"
var current_wish_title: String = ""
var active_decision_id: String = ""
var active_decision_source: String = ""
var active_decision_status: String = "idle"
var active_target_item_id: String = ""
var _restore_status: String = "none"
var _expired_seat_grid := Vector2i(-1,-1)
var _decision_lock_until: float = 0.0
var activity_log: Array[String] = []

var memory_history: Array[Dictionary] = []
var current_memory: Dictionary = {}
var _next_greeting := randf_range(30.0, 65.0)
var _last_line := ""
var _break_turns := 0
var _last_sync := 0.0
var _timer: float = 1.8
var _waiting_for_arrival: bool = false
var _pending_task: Dictionary = {}
var _fixture_in_use := ""
var _linen_token := ""

const Amenities := preload("res://scripts/voxel/amenities.gd")

const ACTIVITY_DEFS := {
	"stove": {"pose": "cook", "bubble": "", "label": "在灶台料理", "duration": 12.0},
	"kitchen_sink": {"pose": "wash_food", "bubble": "🥬 清洗蔬菜", "label": "在水池清洗蔬菜", "duration": 8.0},
	"dining_table": {"pose": "eat", "bubble": "🍽️ 在餐桌前用餐", "label": "在餐桌前用餐", "duration": 12.0},
	"washbasin": {"pose": "wash_hands", "bubble": "🫧 洗手", "label": "在洗漱台洗手", "duration": 8.0},
	"shower": {"pose": "shower", "bubble": "", "label": "个人时间", "duration": 12.0},
	"computer": {
		"pose": "computer_observe",
		"bubble": "💻 在电脑前",
		"label": "在电脑前",
		"duration": 11.0,
	},
	"easel": {
		"pose": "paint_inspect",
		"bubble": "🎨 看着画架上的画布",
		"label": "在画架前",
		"duration": 13.0,
	},
	"bookshelf": {
		"pose": "read",
		"bubble": "📚 翻看收藏的色彩理论与笔记",
		"label": "阅读收藏的书",
		"duration": 10.0,
	},
	"diary": {
		"pose": "diary_read",
		"bubble": "📖 翻看以前的日记",
		"label": "回顾 Mem0 日记",
		"duration": 10.0,
	},
	"storage_box": {
		"pose": "inspect_low",
		"bubble": "📦 翻看 NAS 里的《环世界》旧存档",
		"label": "翻阅 NAS 旧存档",
		"duration": 9.0,
	},
	"photo_wall": {
		"pose": "inspect_low",
		"bubble": "🖼️ 看着照片墙回忆以前的瞬间",
		"label": "驻足照片墙",
		"duration": 8.0,
	},
	"bed": {
		"pose": "sleep",
		"bubble": "💤 休息一会儿，整理记忆中...",
		"label": "休息与记忆沉淀",
		"duration": 11.0,
	},
	"window": {
		"pose": "window_gaze",
		"bubble": "🪟 看看窗外此刻的天色",
		"label": "在窗边远望",
		"duration": 8.0,
	},
	"giant_fish_tank": {
		"pose": "window_gaze",
		"bubble": "🐠 盯着新造的巨型鱼缸看小鱼游来游去",
		"label": "观察巨型鱼缸",
		"duration": 10.0,
	},
	"souvenir_shelf": {
		"pose": "inspect_low",
		"bubble": "🏆 端详《环世界》殖民地纪念品",
		"label": "欣赏游戏纪念品",
		"duration": 7.0,
	},
	"sunny_cat": {
		"pose": "watch_cat",
		"bubble": "🐱 看看在阳光里打盹的小橘猫",
		"label": "陪伴阳光小橘猫",
		"duration": 8.0,
	},
}

var _pending_owner_event: Dictionary = {}
var _last_click_unix: float = 0.0
var last_execution_fact: Dictionary = {}
var _peak_cat_contact: bool = false
var _active_requested_action: String = ""
var _active_target_cell: Vector2i = Vector2i.ZERO
var _active_landed_cell: Vector2i = Vector2i.ZERO
var _active_reached_target: bool = false
var _active_event_id: String = ""
var _cat_settle_left := 0.0

# Observations only. Do not drive the activity timer, mutate the room, or
# restore these counters from disk. Each new instance needs a fresh baseline.
var _need_session := "%d-%d-%d" % [OS.get_process_id(), int(Time.get_unix_time_from_system() * 1e6), get_instance_id()]
var _room_visit := 0
var _cell_visit := 0
var _observed_cell := Vector2i(-1, -1)
var _online_usec := 0
var _rest_usec := 0
var _need_last_tick := -1
var _need_last_wall := 0.0
var _rest_decision := ""
var _rest_bed := ""
var _restored_room := ""
var _arrival_grid := []
var _arrival_origin := []
var _scheduled_rest:=false
var _sleep_check:=0.


func _same_rest(id:String, require_rest:=false, ongoing:=false) -> bool:
	var file:=FileAccess.open("res://data/.sleep_schedule.json",FileAccess.READ)
	if not file or file.get_length()>262144 or id.is_empty(): return false
	var schedule=JSON.parse_string(file.get_as_text())
	if not (schedule is Dictionary and schedule.get("active")==true and schedule.get("set_by_decision_id")==id):
		return false
	if not schedule.has("action") and not schedule.has("wake_at_ts"):
		return not require_rest  # legacy schedule
	var action = schedule.get("action")
	if require_rest and action != "rest": return false
	if action not in ["rest","do_nothing","keep_current","daily_activity"]: return false
	var wake = schedule.get("wake_at_ts")
	# The deadline permits a fresh decision. It is not a command to get up.
	return (wake is float or wake is int) and is_finite(wake) and (ongoing or wake>Time.get_unix_time_from_system())


func _sync_rest(delta:float) -> void:
	character.frozen_motion=is_paused
	if is_paused or character._interact_mode=="local_sleep" or (not character.bed_motion.bound() and not character.quiet_rest): return
	_sleep_check-=delta
	if _sleep_check>0.: return
	_sleep_check=2.
	if _same_rest(active_decision_id,false,true):
		_scheduled_rest=true
	elif _scheduled_rest:
		_scheduled_rest=false
		character.quiet_rest=false
		if character.bed_motion.contact: character.bed_motion.waking=true
	elif Time.get_unix_time_from_system()>=_decision_lock_until and _active_event_id.is_empty():
		character.quiet_rest=false
		if character.bed_motion.contact: character.bed_motion.waking=true
var _rest_position := Vector3.ZERO
var _was_resting := false
var _bed_usec := 0
var _moving_usec := 0
var _focused_usec := 0
var _prior_effort := ""


func need_clock() -> Dictionary:
	return {"session": _need_session, "online_s": _online_usec / 1e6,
			"bed_s": _bed_usec / 1e6, "moving_s": _moving_usec / 1e6, "focus_s": _focused_usec / 1e6,
			"rest_s": _rest_usec / 1e6, "room_visit": _room_visit, "cell_visit": _cell_visit}


func _observe_rest(decision: String, bed: String = "") -> void:
	_was_resting = false
	_rest_decision = decision
	_rest_bed = bed
	if character != null:
		_rest_position = character.global_position
	if not _rest_context_matches():
		_rest_decision = ""


func _rest_is_visible() -> bool:
	# The sidebar can show an already restored posture without awarding time.
	if character == null or is_paused or character._is_walking or character.greeting_active():
		return false
	if character.quiet_rest and character._current_pose in ["idle", "lounge_sit"]:
		return not character._lip_sync_active
	return (character._current_pose=="sleep" and character.bed_motion.bound()
			and character.bed_motion.contact and not character.bed_motion.leaving and not character.bed_motion.waking)


func _rest_context_matches() -> bool:
	if (_rest_decision.is_empty() or active_decision_id != _rest_decision
			or active_decision_source != "autonomous_studio" or not recording_allowed or is_paused
			or character == null or room_builder == null or character._is_walking or _waiting_for_arrival
			or character.greeting_active() or character.global_position != _rest_position):
		return false
	if _rest_bed.is_empty():
		# A hold may have preserved an unfinished activity. Never count it as rest.
		return (active_decision_status == "holding_current" and _active_event_id.is_empty()
				and character.quiet_rest and character._current_pose == "idle" and not character._lip_sync_active)
	var here := Vector2i(floori(_rest_position.x), floori(_rest_position.z))
	return (current_item_id == _rest_bed and character._current_pose == "sleep" and character.bed_motion.bound() and not character.bed_motion.waking
			and not character.bed_motion.leaving and character.bed_motion.bed_id == _rest_bed
			and active_decision_status in ["arrived", "completed"]
			and room_builder.get_item_config(_rest_bed).get("type") == "bed"
			and room_builder.get_item_interact_cell(_rest_bed) == here)


func _tick_need_clock(tick_usec: int, wall_sec: float) -> void:
	if is_paused or not recording_allowed or room_builder == null or character == null:
		_need_last_tick = -1
		_rest_decision = ""
		return
	var elapsed := tick_usec - _need_last_tick
	var cell := Vector2i(floori(character.global_position.x), floori(character.global_position.z))
	if _observed_cell != cell:
		_observed_cell = cell
		_cell_visit += 1
	# Keep provenance while settling, but credit only intervals whose two
	# endpoints both have mattress contact. Leaving invalidates it immediately.
	var matches := _rest_context_matches()
	if not matches:
		_rest_decision = ""
	var resting := matches and (_rest_bed.is_empty() or character.bed_motion.contact)
	# A player-directed nap has no studio ID. Only real, uninterrupted contact counts.
	if character._interact_mode=="local_sleep" and character._current_pose=="sleep":
		resting=_rest_is_visible() and character.bed_motion.bed_id==character._interact_item_id
	var effort := ""
	if resting:
		effort = "bed" if character._current_pose == "sleep" else "rest"
	elif character._is_walking:
		effort = "moving"
	elif not _active_event_id.is_empty() and character._current_pose in ["cook","paint","computer_type","computer_mouse","wash_food","read"]:
		effort = "focus"
	# Use monotonic real time, independent of animation speed. Discard gaps
	# across system sleep, stalled frames or a wall-clock adjustment.
	if (_need_last_tick >= 0 and elapsed > 0 and elapsed <= 2000000
			and absf(wall_sec - _need_last_wall - elapsed / 1e6) < 0.5):
		_online_usec += elapsed
		if resting and _was_resting:
			_rest_usec += elapsed
		if _prior_effort == effort:
			match effort:
				"bed": _bed_usec += elapsed
				"moving": _moving_usec += elapsed
				"focus": _focused_usec += elapsed
	_prior_effort = effort
	_need_last_tick = tick_usec
	_need_last_wall = wall_sec
	_was_resting = resting


func setup(p_room: RoomBuilder, p_pathfinder: RoomGridPathfinder, p_character: VoxelCharacter, p_bridge: DataBridge = null) -> void:
	room_builder = p_room
	pathfinder = p_pathfinder
	character = p_character
	data_bridge = p_bridge
	if not character.arrived_at_destination.is_connected(_on_character_arrived):
		character.arrived_at_destination.connect(_on_character_arrived)
	_restore_active_decision()


func _active_decision_state_path() -> String:
	return ProjectSettings.globalize_path("res://data/active_decision_state.json")


# Door travel saves the room entrance. A subsequent furniture arrival can be
# newer, but must never override a later walk or follow an item that moved.
func _world_origin() -> Array:
	var file:=FileAccess.open("res://data/world_index.json",FileAccess.READ)
	if not file or file.get_length()>1048576 or room_builder==null:return []
	var world=JSON.parse_string(file.get_as_text())
	if not world is Dictionary or world.get("active_room_id")!=room_builder.active_room_id:return []
	var pose=world.get("character_pose")
	if not pose is Dictionary or pose.get("room_id")!=room_builder.active_room_id:return []
	var grid=pose.get("grid")
	return grid if grid is Array and grid.size()==2 else []


func _persist_active_decision() -> void:
	if not recording_allowed:
		return
	var char_grid := [5, 5]
	if character != null:
		char_grid = [int(floor(character.global_position.x)), int(floor(character.global_position.z))]
	var eff_item := active_target_item_id if not active_target_item_id.is_empty() else current_item_id
	var payload := {
		"timestamp": Time.get_datetime_string_from_system(),
		"decision_id": active_decision_id,
		"source": active_decision_source,
		"status": active_decision_status,
		"item_id": eff_item,
		"current_item_id": current_item_id,
		"target_item_id": active_target_item_id,
		"room_id": room_builder.active_room_id if room_builder != null else "",
		"character_grid": char_grid,
		"activity_name": current_activity_name,
		"lock_until": _decision_lock_until,
		"silent_until": silent_until,
	}
	if active_decision_status in ["arrived","completed"] and not current_item_id.is_empty() and current_item_id==eff_item:
		payload.origin_grid=_world_origin()
	var p := _active_decision_state_path()
	var tmp := p + ".tmp"
	var f := FileAccess.open(tmp, FileAccess.WRITE)
	if f == null:
		return
	f.store_string(JSON.stringify(payload, "\t"))
	f.close()
	DirAccess.rename_absolute(tmp, p)


func _restore_active_decision() -> void:
	_expired_seat_grid = Vector2i(-1,-1)
	var p := _active_decision_state_path()
	if not FileAccess.file_exists(p):
		_restore_status = "no_saved_state"
		return
	var parsed = JSON.parse_string(FileAccess.get_file_as_string(p))
	if not (parsed is Dictionary):
		_restore_status = "corrupt_state"
		return
	var now_ts := Time.get_unix_time_from_system()
	var saved_silent := float(parsed.get("silent_until", 0.0))
	if saved_silent > now_ts:
		silent_until = saved_silent
		_was_silent = true
		if character != null:
			character.set_silent_display(true)
	var saved_lock := float(parsed.get("lock_until", 0.0))
	# Voluntary quiet can outlast priority. Restore the same provenance
	# without extending the deadline or issuing an action.
	_restored_room = str(parsed.get("room_id", ""))
	if parsed.get("origin_grid") is Array and parsed.get("character_grid") is Array:
		_arrival_origin=parsed.origin_grid
		_arrival_grid=parsed.character_grid
	_scheduled_rest=(parsed.get("source")=="autonomous_studio" and parsed.get("status") in ["holding_current","completed"]
			and _same_rest(str(parsed.get("decision_id",""))))
	if (saved_lock > now_ts or _scheduled_rest) and not str(parsed.get("decision_id", "")).is_empty():
		active_decision_id = str(parsed.get("decision_id", ""))
		active_decision_source = str(parsed.get("source", ""))
		active_decision_status = str(parsed.get("status", "restored"))
		active_target_item_id = str(parsed.get("target_item_id", parsed.get("item_id", "")))
		current_item_id = str(parsed.get("current_item_id", parsed.get("item_id", "")))
		current_activity_name = str(parsed.get("activity_name", current_activity_name))
		_decision_lock_until = saved_lock
		_timer = maxf(_timer, saved_lock - now_ts)
		_restore_status = "pending_layout_sync"
	else:
		_restore_status = "expired_or_empty"
		# A priority deadline is not a physical departure. Only retain the
		# evidence of where she was sitting, never the expired action or lock.
		var cell = parsed.get("character_grid")
		if (saved_lock > 0 and parsed.get("source") == "autonomous_studio"
				and not str(parsed.get("decision_id","")).is_empty()
				and parsed.get("current_item_id") == "lounge_sofa" and parsed.get("target_item_id") == "lounge_sofa"
				and parsed.get("activity_name") == "在沙发上小坐"
				and parsed.get("status") in ["completed","no_op","holding_current"]
				and cell is Array and cell.size() == 2 and cell[0] is float and cell[1] is float
				and cell[0] == floorf(cell[0]) and cell[1] == floorf(cell[1])):
			_expired_seat_grid = Vector2i(cell[0],cell[1])


func restore_after_layout_ready() -> void:
	# Reconcile restored decision with actual built room layout, item existence, and character grid.
	if _restore_status != "pending_layout_sync" or room_builder == null or character == null:
		return
	if not _restored_room.is_empty() and _restored_room != room_builder.active_room_id:
		_restore_status = "room_changed"
		if active_decision_status in ["in_transit","arrived","partial"]:
			active_decision_status = "interrupted"
		_scheduled_rest = false
		current_item_id = ""
		active_target_item_id = ""
		current_activity_name = ""
		return
	# A finished wash can leave a fixture ID with an empty label. Restore
	# only a matching voluntary rest, never the prior use or its animation.
	if _scheduled_rest and active_decision_status=="holding_current" and (
			current_activity_name=="休息" or (current_activity_name.is_empty()
			and character._current_pose=="idle" and _same_rest(active_decision_id,true))):
		character.quiet_rest=true
		_restore_status="restored_consistent"
		return
	var target_id := active_target_item_id if not active_target_item_id.is_empty() else current_item_id
	if target_id.is_empty():
		_restore_status = "restored_no_item"
		return
	var cfg := room_builder.get_item_config(target_id)
	if cfg.is_empty():
		# Honest failure: item no longer exists in layout! Do NOT pretend restore succeeded.
		active_decision_status = "restore_item_missing"
		current_item_id = ""
		active_target_item_id = ""
		_restore_status = "item_missing"
		_log_decision_event(active_decision_id, active_decision_source, "restore_item_missing", target_id)
		return
	var cell := room_builder.get_item_interact_cell(target_id)
	var look_pos := room_builder.get_item_world_center(target_id)
	var kind := str(cfg.get("type", ""))
	if (not _restored_room.is_empty() and _arrival_origin.size()==2
			and active_decision_status in ["completed","arrived"] and current_item_id==target_id
			and _arrival_grid.size()==2 and _arrival_grid[0]==cell.x and _arrival_grid[1]==cell.y
			and _arrival_origin==_world_origin()
			and _arrival_origin[0]==floori(character.global_position.x) and _arrival_origin[1]==floori(character.global_position.z)
			and pathfinder!=null and pathfinder.is_walkable(cell)
			and not pathfinder.get_world_path(character.global_position,cell).is_empty()):
		character.global_position=Vector3(cell.x+.5,0.,cell.y+.5)
	# A finished furniture operation has already cleared its gesture. Its
	# priority deadline may still be active. Keep the saved grid and target.
	# Holding rest after a completed interaction retains the old furniture
	# id. It is not a request to replay its default pose on restart.
	if active_decision_status in ["completed","holding_current"] and current_activity_name == "休息" and kind!="sunny_cat" and not Amenities.POSES.has(kind):
		_restore_status = "restored_consistent"
		return
	# Old checkpoints were written just before the last page or brush stroke
	# settled. A remaining priority lock is not permission to repeat the gesture.
	if active_decision_status=="completed" and kind in ["bookshelf","diary","easel"] and current_item_id==target_id:
		current_activity_name="休息"
		_restore_status="restored_consistent"
		return
	# Keep an already finished meal at its actual seat, without replaying it
	# or replacing the persisted target with an empty fixture.
	if kind=="dining_table" and active_decision_status=="completed" and current_item_id==target_id:
		if Vector2i(floori(character.global_position.x),floori(character.global_position.z))==cell:
			_restore_status="restored_consistent"
			return
	if kind=="bed" and active_decision_status!="in_transit":
		# Never turn a bedside control or a stale bed target into a new nap.
		var here:=Vector2i(floori(character.global_position.x),floori(character.global_position.z))
		if here!=cell or current_activity_name!=ACTIVITY_DEFS.bed.label or active_decision_status not in ["completed","arrived"]:
			_restore_status="restored_no_item"
			return
	if kind == "sunny_cat" and active_decision_status in ["completed", "partial", "no_op", "holding_current", "silent"]:
		# A saved priority deadline does not prove an ongoing visit. Keep the
		# restored grid and decision. Do not walk back to a former target.
		_restore_status = "restored_no_item"
		_end_cat_view()
		return
	if Amenities.POSES.has(kind):
		# Only a pending walk can be resumed. The save does not prove how much
		# of an earlier use occurred. Never turn taps or stoves back on here.
		if active_decision_status != "in_transit" or not _can_reach_fixture(target_id, cell):
			if active_decision_status in ["in_transit", "arrived"]:
				active_decision_status = "interrupted"
				_log_decision_event(active_decision_id, active_decision_source, "interrupted", target_id, "fixture_not_resumed")
			current_item_id = ""
			active_target_item_id = ""
			current_activity_name = ""
			_restore_status = "fixture_inactive"
			_persist_active_decision()
			return
		look_pos = room_builder.get_item_interaction_point(target_id, "use").position
	if active_decision_status == "in_transit" and pathfinder != null:
		# Resume walking toward target_id instead of getting stuck in stale in_transit
		var path := pathfinder.get_world_path(character.global_position, cell)
		if path.is_empty() or path.back() != Vector3(cell.x+0.5,0,cell.y+0.5):
			active_decision_status = "interrupted"
			current_item_id = ""
			active_target_item_id = ""
			current_activity_name = ""
			_restore_status = "unreachable"
			_log_decision_event(active_decision_id, active_decision_source, "interrupted", target_id, "unreachable")
		else:
			_pending_task = {
				"item_id": target_id,
				"item_type": str(cfg.get("type", "idle")),
				"def": ACTIVITY_DEFS.get(str(cfg.get("type", "idle")), {
					"pose": str(cfg.get("interact_pose", "idle")),
					"bubble": current_activity_name,
					"label": current_activity_name,
					"duration": 10.0,
				}).duplicate(true),
				"by_visitor": false,
				"decision_id": active_decision_id,
				"source": active_decision_source,
				"memory": {},
				"wish": "",
				"wish_id": "",
				"record": false,
				"target": cell,
			}
			_waiting_for_arrival = true
			character.walk_along_path(path, look_pos, true)
			_restore_status = "resumed_transit"
	else:
		if Vector2i(floori(character.global_position.x),floori(character.global_position.z)) != cell:
			_restore_status = "position_changed"
			if active_decision_status in ["arrived","partial"]: active_decision_status="interrupted"
			current_item_id = ""
			active_target_item_id = ""
			return
		current_item_id = target_id
		active_target_item_id = target_id
		_set_item_active(target_id, active_decision_status != "completed")
		var def: Dictionary = ACTIVITY_DEFS.get(str(cfg.get("type", "idle")), {
			"pose": str(cfg.get("interact_pose", "idle")),
			"bubble": current_activity_name,
		})
		if not is_silent():
			if kind == "sunny_cat":
				# An arrival has no resumable contact or timer after restart.
				character.set_interaction_context(room_builder,target_id,"watch_cat")
				_cat_settle_left = 2.0
			if kind=="bed":
				character.set_interaction_context(room_builder,target_id,"sleep")
				character.bed_motion.begin(character,room_builder,target_id,true)
			character.set_activity_pose(str(def.get("pose", "idle")), str(def.get("bubble", current_activity_name)))
		_restore_status = "restored_consistent"
	_persist_active_decision()


func _end_cat_view() -> void:
	_cat_settle_left = 0.0
	current_item_id = ""
	active_target_item_id = ""
	current_activity_name = ""
	current_memory = {}
	current_wish_title = ""
	_pending_task = {}
	character.set_interaction_context(null, "")
	character.set_activity_pose("idle", "")
	activity_changed.emit({"item_id":"", "label":"在屋里", "bubble":""})


func cancel_experience(reason: String = "interrupted", keep_seat := false) -> void:
	_cat_settle_left = 0.0
	var transient:=character!=null and (not character.facility_op.is_empty() or not character.tool_step.is_empty()
		or character._current_pose in ["diary_write","computer_type","computer_mouse","paint","read","diary_read","paint_inspect",
			"water_sip","tea_sip","cat_play","cat_feed"])
	if character != null:
		character.clear_facility()
	_interrupt_kitchen()
	if kitchen != null and kitchen.lounge != null:
		kitchen.lounge.interrupt(_active_requested_action,keep_seat and current_item_id == "lounge_sofa")
	_lounge_decision = ""
	if kitchen != null and not keep_seat:
		kitchen.ledger.depart("resident")
	_rest_decision = ""
	_active_event_id = ""
	if not _experience.is_empty():
		var entry := _experience.duplicate(true)
		_experience.clear()
		var actual_pose := character._current_pose if character != null else "idle"
		var req := str(entry.get("requested", actual_pose))
		entry["ended"] = Time.get_datetime_string_from_system()
		entry["actual"] = actual_pose
		entry["contact"] = _evaluate_current_contact(str(entry.get("object_id", current_item_id)), req)
		entry["status"] = "interrupted"
		entry["outcome"] = "interrupted"
		entry["interrupt_reason"] = reason
		last_execution_fact = entry.duplicate(true)
		if recording_allowed and not is_paused and data_bridge != null:
			if data_bridge.append_experience(entry):
				last_completed = entry
	_pending_task["record"] = false
	_close_fixture()
	if transient and not character._is_walking:
		character.set_activity_pose("idle","")


func _can_reach_fixture(item_id: String, cell: Vector2i) -> bool:
	if pathfinder == null or not pathfinder.is_walkable(cell):
		return false
	var point := room_builder.get_item_interaction_point(item_id, "use")
	if not point.get("ok", false):
		return false
	var pos: Vector3 = point.position
	if Vector2(pos.x, pos.z).distance_to(Vector2(cell) + Vector2(0.5, 0.5)) > 1.05:
		return false
	return not pathfinder.get_world_path(character.global_position, cell).is_empty()


func _close_fixture() -> void:
	_linen_token=""
	if _fixture_in_use.is_empty():
		return
	_set_item_active(_fixture_in_use, false)
	_fixture_in_use = ""
	character.set_private_use(false)
	character.set_interaction_context(null, "")
	character.set_activity_pose("idle", "")
	current_activity_name = ""


func hold_decision(dec_id: String, dec_src: String, mode: String = "keep_current", duration_seconds: float = 360.0, observed_rest: bool = false) -> Dictionary:
	# Authoritatively hold current activity / no-op / silence WITHOUT moving, interrupting, or forcing speech.
	var now_ts := Time.get_unix_time_from_system()
	var hold_sec := maxf(duration_seconds, 10.0)
	if not dec_id.is_empty():
		active_decision_id = dec_id
	active_decision_source = dec_src if not dec_src.is_empty() else "autonomous_studio"
	if mode == "silence":
		active_decision_status = "silent"
		set_silence(true, hold_sec)
	elif mode == "do_nothing":
		active_decision_status = "no_op"
	else:
		active_decision_status = "holding_current"
	_decision_lock_until = maxf(_decision_lock_until, now_ts + hold_sec)
	_rest_decision = ""
	if character!=null and mode=="rest" and _active_event_id.is_empty() and not character._is_walking:
		character.quiet_rest=character._current_pose in ["idle","lounge_sit"]
		_sleep_check=0.
	if mode == "rest" and kitchen != null:
		kitchen.ledger.depart("resident")
		if kitchen.lounge != null:
			kitchen.lounge.interrupt(_active_requested_action,false)
	if observed_rest and mode == "rest" and dec_src == "autonomous_studio":
		_observe_rest(dec_id)
	# The priority deadline protects this decision. It must not extend a physical action.
	_log_decision_event(active_decision_id, active_decision_source, active_decision_status, current_item_id, "mode:" + mode)
	_persist_active_decision()
	return get_active_decision_summary()


func get_active_decision_summary() -> Dictionary:
	var eff_item := active_target_item_id if not active_target_item_id.is_empty() else current_item_id
	return {
		"decision_id": active_decision_id,
		"source": active_decision_source,
		"status": active_decision_status,
		"item_id": eff_item,
		"current_item_id": current_item_id,
		"target_item_id": active_target_item_id,
		"restore_status": _restore_status,
		"locked": Time.get_unix_time_from_system() < _decision_lock_until,
	}


func _log_decision_event(dec_id: String, src: String, status: String, item_id: String, reason: String = "", extra: Dictionary = {}) -> void:
	if dec_id.is_empty():
		return
	var p := ProjectSettings.globalize_path("res://data/decision_trace.jsonl")
	var f := FileAccess.open(p, FileAccess.READ_WRITE)
	if f == null:
		f = FileAccess.open(p, FileAccess.WRITE)
	if f == null:
		return
	f.seek_end()
	var row := {
		"timestamp": Time.get_datetime_string_from_system(),
		"decision_id": dec_id,
		"source": src,
		"execution_status": status,
		"target_item": item_id,
		"reason": reason,
	}
	for k in extra.keys():
		row[k] = extra[k]
	f.store_line(JSON.stringify(row))
	f.close()


func _evaluate_current_contact(item_id: String, requested: String) -> Variant:
	if requested=="sleep":
		return character.bed_motion.contact and character.bed_motion.bed_id==item_id and character._current_pose=="sleep"
	if not _kitchen_decision.is_empty() and room_builder.get_item_config(item_id).get("type") == "fridge":
		var at := Vector2i(floori(character.global_position.x), floori(character.global_position.z))
		return (requested == "inspect_low" and character._current_pose == requested
				and at == room_builder.get_item_interact_cell(item_id)
				and character.household_contact
				and room_builder.get_item_state(item_id).get("active") == true)
	if item_id == _fixture_in_use and not _fixture_in_use.is_empty():
		var kind := str(room_builder.get_item_config(item_id).get("type", ""))
		var active := bool(room_builder.get_item_state(item_id).get("active", false))
		var landed := Vector2i(floori(character.global_position.x), floori(character.global_position.z))
		var kitchen_pose := not _kitchen_decision.is_empty() and (
				(kind == "dining_table" and requested in ["table_sit","plate_food"])
				or (kind == "stove" and requested == "split_food"))
		if (not active or (not kitchen_pose and requested != Amenities.POSES.get(kind, "")) or character._current_pose != requested
				or landed != room_builder.get_item_interact_cell(item_id)):
			return false
		if kind in Amenities.PRIVATE:
			return character._private_use and not character.visible
		return character.household_contact
	if item_id == "sunny_cat" and requested == "pet_cat":
		var live_contact := _peak_cat_contact
		if room_builder != null and room_builder._cat_pet_active:
			live_contact = true
		if character != null and character._cat_contact_active:
			live_contact = true
		return live_contact
	return "unknown"


func _finish_extra_motion() -> void:
	if character!=null and not character._kitchen_op.is_empty():
		character.clear_facility()
		character._kitchen_op=""
		character.set_activity_pose("idle","")


func _interrupt_kitchen() -> void:
	if kitchen == null or _kitchen_decision.is_empty():
		return
	kitchen.ledger.interrupt(_kitchen_decision)
	_finish_extra_motion()
	_kitchen_decision = ""
	if room_builder.get_item_config(current_item_id).get("type") == "fridge":
		_set_item_active(current_item_id, false)


func _finish_experience() -> void:
	if _active_event_id.is_empty():
		return
	var event_id := _active_event_id
	var owner_id := str(_pending_task.get("decision_id", active_decision_id))
	var owner_source := str(_pending_task.get("source", active_decision_source))
	if not _experience.is_empty():
		var cfg := room_builder.get_item_config(current_item_id)
		if (cfg.is_empty()
				or current_item_id != str(_experience.get("object_id", ""))
				or room_builder.active_room_id != str(_experience.get("room_id", ""))
				or str(cfg.get("source_sha256", "")) != str(_experience.get("source_sha256", ""))
				or str(cfg.get("type", "")) != str(_experience.get("item", ""))):
			cancel_experience("object_changed")
			return
	_active_event_id = ""
	var actual_pose := character._current_pose if character != null else "idle"
	var req := _active_requested_action if not _active_requested_action.is_empty() else actual_pose
	var contact_val: Variant = _evaluate_current_contact(current_item_id, req)
	var contact_failed: bool = (req == "pet_cat" and (((contact_val is bool) and not bool(contact_val)) or actual_pose != "pet_cat"))
	if not _fixture_in_use.is_empty() or req=="sleep":
		contact_failed = not (contact_val is bool and contact_val)
	var final_status := "completed"
	var fail_reason := ""
	if contact_failed:
		final_status = "partial"
		fail_reason = "contact_not_achieved:actual_" + actual_pose
	elif not _active_reached_target:
		final_status = "partial"
		fail_reason = "target_cell_not_reached"

	var facility: Dictionary = _pending_task.get("interaction_extra",{}).get("facility",{})
	if not facility.is_empty():
		var at := Vector2i(floori(character.global_position.x),floori(character.global_position.z))
		contact_val = (final_status=="completed" and req==actual_pose and owner_source=="autonomous_studio"
			and owner_id==active_decision_id and not _experience.is_empty() and _pending_task.get("record")==true
			and recording_allowed and not is_paused and not character._is_walking and not character._private_use
			and _active_target_cell==at and room_builder.get_item_interact_cell(current_item_id)==at
			and character.facility_op==facility.op and character.facility_contact)
		var public_kind:=""
		if contact_val and facility.op=="take":
			for shown in kitchen.objects.visible_items():
				if shown.id==facility.get("object_id") and shown.uid==facility.uid:
					public_kind=shown.kind
					break
		var consumed := ""
		if contact_val and facility.op=="use_keepsake":
			var key: String = facility.get("object_id","")
			var row: Dictionary = kitchen.objects._state.get("keepsakes",{}).get(key,{})
			if row.get("level",0)>0:
				consumed = {"cup":"cup_sip","tin":"cookie"}.get(key,"")
		if not contact_val or not kitchen.objects.finish(room_builder.active_room_id,current_item_id,facility,owner_id,req):
			final_status="partial"
			fail_reason="facility_changed_or_interrupted"
		else:
			_experience["facility_op"]=facility.op
			if consumed!="": _experience.consumed=consumed
			if not _experience.get("install_id","").is_empty():
				_experience.facility_uid=facility.uid
				_experience.effect_verified=kitchen.objects.confirm_effect(facility,owner_id)
			if public_kind!="": _experience["public_kind"]=public_kind
		character.clear_facility()
		character.set_activity_pose("idle","")
		current_activity_name="休息"
	if not _lounge_decision.is_empty():
		var cell := Vector2i(floori(character.global_position.x),floori(character.global_position.z))
		contact_val = (final_status == "completed" and req == actual_pose and character.household_contact
			and owner_id == _lounge_decision and owner_id == active_decision_id and not _experience.is_empty()
			and recording_allowed and not is_paused and not character._is_walking and not character._private_use
			and room_builder.get_item_config(current_item_id).get("type") == kitchen.lounge.MODES[req].kind
			and _active_target_cell == cell
			and room_builder.get_item_interact_cell(current_item_id) == cell)
		if not contact_val or not kitchen.lounge.finish(owner_id,req):
			final_status = "partial"
			fail_reason = "lounge_not_completed"
			kitchen.lounge.interrupt(req,false)
		_lounge_decision = ""
		if actual_pose == req:
			var seated := req in ["tea_sip","water_sip","lounge_sit"] and final_status == "completed"
			var after := "lounge_sit" if seated else ("watch_cat" if req in ["cat_play","cat_feed"] else "idle")
			character.set_activity_pose(after,"")
			current_activity_name = {"lounge_sit":"在沙发上小坐","watch_cat":"看小橘猫","idle":"休息"}[after]

	if not _kitchen_decision.is_empty():
		if (final_status == "completed" and owner_id == _kitchen_decision
				and owner_source == "autonomous_studio" and recording_allowed and not is_paused
				and not _experience.is_empty() and contact_val is bool and contact_val
				and actual_pose == req and _active_target_cell == _active_landed_cell):
			var proof := _experience.duplicate()
			proof.actual = actual_pose
			proof.contact = contact_val
			proof.ended = Time.get_datetime_string_from_system()
			var meal: Dictionary = kitchen.ledger.finish(_kitchen_decision, proof)
			if meal.get("ok") == true:
				_finish_extra_motion()
				_kitchen_decision = ""
				_experience.ended = proof.ended
				if meal.has("trial_id"): _experience.trial_id=meal.trial_id
				var order:Dictionary=_pending_task.get("interaction_extra",{}).get("cooking",{})
				if order.get("op") in ["mark_recipe","take_loaf","halve_loaf","pour_water","carry_plate","park_bowl","lift_bowl","wash_bowl"]: _experience.facility_op=order.op
				if order.get("op")=="arrange" and order.has("bowl"): _experience.facility_op="arrange_bowl"
				if req == "eat":
					_experience["meal_groups"] = meal.get("meal_groups", [])
					_experience["meal_satiety"] = int(meal.get("satiety", 0))
				if room_builder.get_item_config(current_item_id).get("type") == "fridge":
					_set_item_active(current_item_id, false)
		if not _kitchen_decision.is_empty():
			final_status = "partial"
			fail_reason = "kitchen_not_completed"
			_interrupt_kitchen()

	if not owner_id.is_empty():
		_log_decision_event(owner_id, owner_source, final_status, current_item_id, fail_reason, {
			"event_id": event_id,
			"requested": req,
			"actual": actual_pose,
			"target": [_active_target_cell.x, _active_target_cell.y],
			"landed": [_active_landed_cell.x, _active_landed_cell.y],
			"reached_target": _active_reached_target,
			"contact": contact_val,
		})
		if owner_id == active_decision_id and active_decision_status in ["arrived", "partial"]:
			active_decision_status = final_status
			_persist_active_decision()

	if (req == "check_mail" and actual_pose == "read" and final_status == "completed"
			and owner_source == "autonomous_studio" and kitchen != null and kitchen.foyer != null):
		kitchen.foyer.arrived(owner_id)
		character.set_activity_pose("idle","")
		current_activity_name = "在玄关"

	var effect_str := "unknown"
	if not _fixture_in_use.is_empty():
		if final_status == "completed":
			if (req=="shower" and actual_pose==req and character._private_use and not _linen_token.is_empty()
					and contact_val==true and owner_source=="autonomous_studio" and owner_id==active_decision_id
					and not _experience.is_empty() and recording_allowed and not is_paused and not character._is_walking
					and _pending_task.get("record")==true and kitchen!=null and kitchen.objects!=null):
				if not kitchen.objects.finish_kit(_linen_token,owner_id): push_warning("Linen reservation unchanged")
			effect_str = "private_time_finished" if character._private_use else req + "_finished"
		_close_fixture()
	var obj_state_after: Dictionary = {}
	if room_builder != null and not current_item_id.is_empty():
		var raw_st := room_builder.get_environment_object_raw_state(current_item_id)
		if not raw_st.is_empty():
			obj_state_after = raw_st
			if req == "pet_cat" and (contact_val is bool) and bool(contact_val):
				effect_str = str(raw_st.get("last_effect", "no_change"))
			else:
				effect_str = "no_change"

	# End the short keyboard/mouse gesture, retaining her seat and decision.
	if facility.is_empty() and actual_pose in ["read","diary_write","diary_read","paint","paint_inspect"]:
		character.set_activity_pose("idle","")
		current_activity_name="休息"
		if not owner_id.is_empty() and owner_id==active_decision_id and final_status=="completed":
			_persist_active_decision()
	if not character.tool_step.is_empty() or (facility.is_empty() and actual_pose in ["computer_type","computer_mouse"]):
		character.tool_step=""
		character.set_activity_pose("computer_observe","")
		current_activity_name="看屏幕"
	# A held decision can last minutes. Its stroke ends with the actual visit,
	# leaving the cat free to walk away or go to sleep after the receipt.
	if req == "pet_cat" and actual_pose == "pet_cat" and room_builder != null and room_builder.cat_life_enabled:
		character.set_activity_pose("watch_cat","")
		current_activity_name = "看小橘猫"
	last_execution_fact = {
		"event_id": event_id,
		"source": owner_source,
		"decision_id": owner_id,
		"object_id": current_item_id,
		"requested": req,
		"actual": actual_pose,
		"target": [_active_target_cell.x, _active_target_cell.y],
		"landed": [_active_landed_cell.x, _active_landed_cell.y],
		"reached_target": _active_reached_target,
		"contact": contact_val,
		"effect": effect_str,
		"object_state_after": obj_state_after,
		"status": final_status,
		"reason": fail_reason,
		"ended": Time.get_datetime_string_from_system(),
	}
	# Save the real target and contact above. A quiet decision can outlast
	# the visit but must never extend its animation or generate another event.
	if req in ["watch_cat", "pet_cat", "cat_play", "cat_feed"] and character._current_pose == "watch_cat":
		if req == "watch_cat":
			_end_cat_view()
			_persist_active_decision()
		else:
			_cat_settle_left = 2.0
	if not recording_allowed or is_paused or _experience.is_empty():
		return
	var entry := _experience.duplicate(true)
	_experience.clear()
	entry["ended"] = entry.get("ended", Time.get_datetime_string_from_system())
	entry["actual"] = actual_pose
	entry["contact"] = contact_val
	entry["effect"] = effect_str
	entry["status"] = final_status
	entry["outcome"] = "reached" if final_status == "completed" else ("out_of_range" if contact_failed else final_status)
	if not fail_reason.is_empty():
		entry["reason"] = fail_reason
	if data_bridge.append_experience(entry):
		last_completed = entry


func is_silent() -> bool:
	return silent_until > 0.0 and Time.get_unix_time_from_system() < silent_until


func set_silence(enabled: bool, duration_seconds: float = 600.0) -> void:
	if enabled:
		silent_until = Time.get_unix_time_from_system() + maxf(duration_seconds, 1.0)
		_was_silent = true
		if character != null:
			character.finish_greeting()
			character.set_silent_display(true)
	else:
		silent_until = 0.0
		_was_silent = false
		if character != null:
			character.set_silent_display(false)
	_persist_active_decision()


func _owner_interactions_path() -> String:
	return ProjectSettings.globalize_path("res://data/owner_interactions.json")


func _save_owner_interaction_event(ev: Dictionary) -> void:
	if not recording_allowed:
		return
	var p := _owner_interactions_path()
	var tmp := p + ".tmp"
	var f := FileAccess.open(tmp, FileAccess.WRITE)
	if f == null:
		return
	f.store_string(JSON.stringify({"pending": ev, "updated_at": Time.get_datetime_string_from_system()}, "\t"))
	f.close()
	DirAccess.rename_absolute(tmp, p)


func get_pending_owner_interaction() -> Dictionary:
	return _pending_owner_event.duplicate(true)


func resolve_owner_interaction(status: String, mode: String = "none") -> void:
	if not _pending_owner_event.is_empty():
		_pending_owner_event["status"] = status
		_pending_owner_event["response_mode"] = mode
		_pending_owner_event["resolved_at"] = Time.get_datetime_string_from_system()
		_save_owner_interaction_event(_pending_owner_event)
		_pending_owner_event = {}


func greet_viewer(clicked: bool) -> void:
	## Owner click is recorded as a perceivable interaction event rather than forcing hardcoded
	## random lines or interrupting sleep/focus/silence. Coalesces rapid clicks cleanly.
	if is_paused or not recording_allowed or is_silent() or (kitchen!=null and kitchen.objects!=null and kitchen.objects.quiet()):
		return
	if not clicked:
		# No longer auto-fires random timed greetings — Kuangquanshui decides when to interact!
		return
	var now_u := Time.get_unix_time_from_system()
	var view := character.observer_view()
	if not _pending_owner_event.is_empty() and str(_pending_owner_event.get("status", "")) == "pending" and (now_u - _last_click_unix) < 6.0:
		# Coalesce rapid repeated clicks without spamming or interrupting current work
		_pending_owner_event["click_count"] = int(_pending_owner_event.get("click_count", 1)) + 1
		_pending_owner_event["last_click_at"] = Time.get_datetime_string_from_system()
		_pending_owner_event["observer_view"] = view
		_last_click_unix = now_u
		_save_owner_interaction_event(_pending_owner_event)
		return
	_last_click_unix = now_u
	_pending_owner_event = {
		"event_id": "owner_click_%d" % int(now_u),
		"kind": "click",
		"click_count": 1,
		"timestamp": Time.get_datetime_string_from_system(),
		"observer_view": view,
		"current_item_id": current_item_id,
		"current_pose": character._current_pose if character != null else "idle",
		"is_sleeping": (character != null and character._current_pose == "sleep"),
		"status": "pending",
	}
	_save_owner_interaction_event(_pending_owner_event)
	# Round 45: No fixed/immediate forced glance on click!
	# Kuangquanshui's model receives `pending_owner_interaction` and decides whether to look, speak, nod, wave, or stay focused/silent.


func _load_real_active_canvas() -> Dictionary:
	var p := ProjectSettings.globalize_path("res://data/works/canvases/active_canvas.json")
	if not FileAccess.file_exists(p):
		return {}
	var parsed = JSON.parse_string(FileAccess.get_file_as_string(p))
	if parsed is Dictionary and kitchen.objects!=null and kitchen.objects.clipped()==parsed.get("artwork_id"): return {}
	return parsed if parsed is Dictionary else {}


func _process(delta: float) -> void:
	if character: _sync_rest(delta)
	_tick_need_clock(Time.get_ticks_usec(), Time.get_unix_time_from_system())
	if is_paused or room_builder == null or character == null:
		return

	var now_silent := is_silent()
	if _was_silent and not now_silent:
		_was_silent = false
		silent_until = 0.0
		character.set_silent_display(false)
	# Timed random greetings removed — interactions are event-driven & decided by Kuangquanshui!

	# NOTE: No fake time-based pixel reveal on the easel!
	# Every pixel shown on the easel comes strictly from real brush strokes in data/works/canvases/.

	if _waiting_for_arrival or character._interact_mode.begins_with("local_"):
		return

	# Also settle a visit interrupted by pause. Never end a new walk or
	# gesture, or let a cosmetic transition run into the next activity.
	if (_active_event_id.is_empty() and not character._is_walking
			and character._current_pose in ["watch_cat", "pet_cat"]
			and room_builder.get_item_config(current_item_id).get("type") == "sunny_cat"):
		_cat_settle_left -= delta
		if _cat_settle_left <= 0.0:
			_end_cat_view()
			_persist_active_decision()

	if current_item_id == "sunny_cat":
		if (room_builder != null and room_builder._cat_pet_active) or (character != null and character._cat_contact_active):
			_peak_cat_contact = true

	_timer -= delta
	if _timer <= 0.0:
		if not _active_event_id.is_empty():
			_finish_experience()
		if Time.get_unix_time_from_system() >= _decision_lock_until:
			choose_next_autonomous_activity()


func _try_memory_activity() -> bool:
	if data_bridge == null or data_bridge.life_choices.is_empty():
		return false
	var sync := float(data_bridge.status_summary["mem0"].get("synced_at", 0))
	if sync != _last_sync:
		_last_sync = sync
		_break_turns = 0
	if _break_turns > 0:
		_break_turns -= 1
		return false
	var wishes := data_bridge.get_active_wishes()
	var remaining := data_bridge.life_choices.size()
	for _i in range(remaining):
		var choice: Dictionary = data_bridge.life_choices.pop_front()
		var item := str(choice["item"])
		var cfg := room_builder.get_item_config(item)
		if cfg.is_empty() or Amenities.POSES.has(cfg.get("type")) or str(cfg.get("binding", "")).begins_with("nas"):
			continue
		if item == current_item_id:
			data_bridge.life_choices.push_back(choice)
			continue
		var title := ""
		if not str(choice["wish_id"]).is_empty():
			for w in wishes:
				if w.get("id") == choice["wish_id"] and item in w.get("target_items", []):
					title = str(w.get("title", ""))
			if title.is_empty():
				continue
		_break_turns = 2
		direct_to_item(item, false, str(choice["thought"]), choice, title, true, str(choice["wish_id"]))
		return true
	return false


func choose_next_autonomous_activity() -> void:
	# Strictly yield to authoritative LLM decisions, silence mode, and pause state.
	# Never use probabilistic wish-picking or local random wander to override her chosen activity.
	if room_builder == null or is_paused or is_silent():
		return
	if Time.get_unix_time_from_system() < _decision_lock_until:
		return

	# In a connected home the studio dispatches the chosen action directly.
	# A legacy suggestion or random walk would hold the room busy again on
	# the very frame a real activity ends, including during voluntary rest.
	if data_bridge != null and data_bridge.studio_drives_actions and room_builder.current_layout.get("home_suite") == 1:
		return

	if _try_memory_activity():
		return

	current_wish_title = ""
	var available: Array[String] = []
	var nas_ok := data_bridge != null and bool(data_bridge.status_summary.get("nas", {}).get("connected", false))
	for item_id in room_builder.get_all_item_ids():
		var sid := str(item_id)
		var cfg := room_builder.get_item_config(sid)
		var t := str(cfg.get("type", ""))
		var binding := str(cfg.get("binding", ""))
		# Honesty rule: do not autonomously pretend to browse NAS when NAS is not mounted
		if not nas_ok and binding.begins_with("nas"):
			continue
		# A personal routine requires a deliberate choice, never a random draw.
		if ACTIVITY_DEFS.has(t) and not Amenities.POSES.has(t) and sid != current_item_id:
			available.append(sid)

	if available.is_empty():
		_rest_decision = ""
		var rand_cell := pathfinder.pick_random_walkable_cell()
		var path := pathfinder.get_world_path(character.global_position, rand_cell)
		character.set_thought("💧 在房间里四处走走...")
		character.walk_along_path(path)
		_timer = 12.0
		return

	var chosen_id: String = available[randi() % available.size()]
	direct_to_item(chosen_id, false, "", {}, "", true, "", "", "local_idle_fallback")


func leave_room() -> void:
	_room_visit += 1
	cancel_experience("room_changed")
	if active_decision_status in ["in_transit", "arrived", "partial"]:
		active_decision_status = "interrupted"
		_log_decision_event(active_decision_id, active_decision_source, "interrupted", active_target_item_id, "room_changed")
	active_target_item_id = ""
	_restore_status = "room_changed"
	_waiting_for_arrival = false
	_pending_task = {}
	current_item_id = ""
	current_wish_title = ""
	current_memory = {}
	current_activity_name = ""
	character.clear_room_path()
	if active_decision_status == "interrupted": _persist_active_decision()


func walk_to_grid(gx: int, gz: int, thought: String = "") -> void:
	if pathfinder == null or character == null:
		return
	cancel_experience()
	_set_item_active(current_item_id, false)
	current_item_id = ""
	current_wish_title = ""
	current_memory = {}
	_waiting_for_arrival = false
	_pending_task = {}
	var target_cell := Vector2i(gx, gz)
	var path := pathfinder.get_world_path(character.global_position, target_cell)
	var msg := thought if not thought.is_empty() else "🚶 移动到 (%d, %d)" % [gx, gz]
	character.set_thought(msg)
	character.walk_along_path(path)
	current_activity_name = msg
	_timer = 10.0
	_append_log("[AI 指令] " + msg)


func direct_to_item(item_id: String, by_visitor: bool = false, custom_thought: String = "", memory: Dictionary = {}, wish_title: String = "", autonomous: bool = false, wish_id: String = "", decision_id: String = "", decision_source: String = "", interaction_mode: String = "", interaction_extra: Dictionary = {}) -> bool:
	# Viewer invitations are paper notes, never a movement authority.
	if by_visitor or room_builder == null or character == null:
		return false
	var cfg := room_builder.get_item_config(item_id)
	if cfg.is_empty():
		return false
	var item_type := str(cfg.get("type", "idle"))
	if item_type == "bed" and pathfinder != null:
		var bedside := room_builder.get_item_interact_cell(item_id)
		if not pathfinder.is_walkable(bedside) or pathfinder.get_world_path(character.global_position,bedside).is_empty():
			return false
	if interaction_mode in LoungeRoom.MODES or interaction_extra.has("lounge"):
		if (kitchen == null or kitchen.lounge == null or not autonomous or decision_source != "autonomous_studio"
				or not kitchen.lounge.check(item_type,interaction_mode,decision_id)
				or interaction_extra.get("lounge") != LoungeRoom.MODES[interaction_mode].op):
			return false
	var fixture := Amenities.POSES.has(item_type)
	if fixture:
		var cooking_pose: bool = (interaction_extra.get("cooking") is Dictionary
				and KitchenSession.pose_for(item_type, interaction_extra.cooking) == interaction_mode)
		var bath:bool=(item_type in ["washbasin","dining_table"] and interaction_mode=="inspect_low" and autonomous
				and decision_source=="autonomous_studio" and kitchen!=null and kitchen.objects!=null
				and interaction_extra.get("facility") is Dictionary
				and not kitchen.objects.test_order(room_builder.active_room_id,item_id,interaction_extra.facility,decision_id,interaction_mode).is_empty())
		if is_paused or (not bath and not cooking_pose and not interaction_mode.is_empty() and interaction_mode != Amenities.POSES[item_type]):
			return false
		if not _can_reach_fixture(item_id, room_builder.get_item_interact_cell(item_id)):
			return false
	elif interaction_mode.strip_edges() == "use_toilet" or interaction_mode in Amenities.POSES.values():
		return false

	# Strict priority: low-priority local/external calls cannot hijack an active authoritative studio decision!
	var now_ts := Time.get_unix_time_from_system()
	var is_authoritative := (decision_source == "autonomous_studio" or not decision_id.is_empty())
	if not is_authoritative and now_ts < _decision_lock_until:
		_log_decision_event(active_decision_id, active_decision_source, "blocked_low_priority", item_id, "rejected_source:" + (decision_source if not decision_source.is_empty() else "autonomy"))
		return false

	if not active_decision_id.is_empty() and active_decision_status in ["in_transit", "arrived"]:
		_log_decision_event(
			active_decision_id,
			active_decision_source,
			"interrupted",
			current_item_id,
			"superseded_by:" + (decision_id if not decision_id.is_empty() else item_id)
		)

	var same_seat := (item_id == current_item_id and item_type == "dining_table"
			and interaction_extra.has("cooking") and not character._is_walking)
	same_seat = same_seat or (item_type == "lounge_sofa" and item_id == current_item_id
			and interaction_extra.has("lounge") and not character._is_walking)
	cancel_experience("interrupted", same_seat)
	_set_item_active(current_item_id, false)
	active_decision_id = decision_id
	active_decision_source = decision_source if not decision_source.is_empty() else ("visitor" if by_visitor else "local_idle_fallback")
	active_decision_status = "in_transit"
	active_target_item_id = item_id
	if is_authoritative:
		# Cover the full 5-minute heartbeat window so local idle fallback never hijacks her decision
		_decision_lock_until = now_ts + 360.0
		_log_decision_event(active_decision_id, active_decision_source, "in_transit", item_id)
		_persist_active_decision()

	var custom_label := str(cfg.get("interact_label", ""))
	var custom_pose := str(cfg.get("interact_pose", "idle"))
	var def: Dictionary = ACTIVITY_DEFS.get(item_type, {
		"pose": custom_pose if not custom_pose.is_empty() else "idle",
		"bubble": ("✨ " + custom_label) if not custom_label.is_empty() else ("💧 看看 " + str(cfg.get("name", item_id))),
		"label": custom_label if not custom_label.is_empty() else ("查看 " + str(cfg.get("name", item_id))),
		"duration": 8.0,
	}).duplicate(true)

	# Honesty rule: reflect real connection state in activity labels & bubbles
	if data_bridge != null:
		var nas_ok := bool(data_bridge.status_summary.get("nas", {}).get("connected", false))
		var mem0_ok := bool(data_bridge.status_summary.get("mem0", {}).get("connected", false))
		if item_type == "storage_box" and not nas_ok:
			def["bubble"] = "📦 储物箱空着（等待 NAS 挂载）"
			def["label"] = "查看储物箱（NAS 未挂载）"
		elif item_type == "diary" and not mem0_ok:
			def["bubble"] = "📖 翻看本地日记本"
			def["label"] = "翻看日记（Mem0 未同步）"

	if interaction_extra.has("lounge"):
		var visit: Dictionary = LoungeRoom.MODES[interaction_mode]
		def = {"label":visit.label,"pose":interaction_mode,"bubble":"","duration":visit.duration}
	elif interaction_mode == "table_sit":
		def = {"label":"在餐桌旁小坐", "pose":"table_sit", "bubble":"", "duration":8.0}
	elif interaction_mode == "plate_food":
		def = {"label":"在餐桌摆盘", "pose":"plate_food", "bubble":"", "duration":6.0}
	elif interaction_mode == "split_food":
		def = {"label":"在备餐台分碟", "pose":"split_food", "bubble":"", "duration":6.0}
	elif interaction_extra.has("cooking"):
		var op = interaction_extra.cooking.get("op")
		if op in ["take","return","serve","store","discard","discard_dish"]:
			def.label = {"take":"从冰箱取菜","return":"收回备料","serve":"取出餐盒","store":"冷藏余餐",
					"discard":"收拾灶台","discard_dish":"收拾余餐"}[op]
			def.bubble = ""
	if interaction_extra.has("cooking"):
		var labels:={"park_bowl":"把餐具放在桌角","lift_bowl":"从桌角收回餐具","wash_bowl":"清洗餐具"}
		labels.merge(preload("res://scripts/integrations/kitchen_extras.gd").LABELS)
		def.label=labels.get(interaction_extra.cooking.get("op"),def.label)
		if labels.has(interaction_extra.cooking.get("op")): def.bubble=""
	if interaction_extra.has("tool_step"):
		var chosen:Array=character.TOOL_STEPS[interaction_extra.tool_step]
		def={"pose":chosen[0],"label":chosen[1],"bubble":"","duration":5.0}
	if interaction_extra.has("facility"):
		var op: String = interaction_extra.facility.op
		def = {"pose":interaction_mode,"label":kitchen.objects.label(op),"bubble":"","duration":5.0}
	if interaction_mode == "check_mail":
		if item_type != "photo_wall" or interaction_extra.get("foyer") != true:
			return false
		def = {"pose":"read","label":"在玄关翻看信箱","bubble":"","duration":8.0}
	if not custom_thought.is_empty() and item_type not in Amenities.PRIVATE:
		def["bubble"] = custom_thought

	var target_cell := room_builder.get_item_interact_cell(item_id)
	# If declared interact_cell is blocked by another obstacle, try a reachable orthogonal neighbor of the item
	if pathfinder != null and not pathfinder.is_walkable(target_cell):
		var g_arr: Array = cfg.get("grid", [0, 0])
		var cand_cells: Array[Vector2i] = [
			Vector2i(int(g_arr[0]) - 1, int(g_arr[1])),
			Vector2i(int(g_arr[0]) + 1, int(g_arr[1])),
			Vector2i(int(g_arr[0]), int(g_arr[1]) - 1),
			Vector2i(int(g_arr[0]), int(g_arr[1]) + 1),
		]
		for cc in cand_cells:
			if pathfinder.is_walkable(cc):
				var alt_path := pathfinder.get_world_path(character.global_position, cc)
				if not alt_path.is_empty():
					target_cell = cc
					break
	var look_pos := room_builder.get_item_world_center(item_id)
	if fixture:
		var board: bool = interaction_mode == "split_food" or interaction_extra.get("cooking",{}).get("method") == "拌"
		look_pos = room_builder.get_item_interaction_point(item_id, "board" if board else "use").position
	var path := pathfinder.get_world_path(character.global_position, target_cell)
	# A second action in the same chair must not create a one-frame departure
	# and a second shared memory. A displaced actor must still walk normally.
	if (same_seat and item_type == "lounge_sofa" and character._current_pose == "lounge_sit"
			and character.global_position.distance_to(Vector3(target_cell.x+0.5,0,target_cell.y+0.5)) < 0.06):
		path.clear()
	_peak_cat_contact = false

	_pending_task = {
		"item_id": item_id,
		"item_type": item_type,
		"def": def,
		"by_visitor": by_visitor,
		"memory": memory,
		"wish": wish_title,
		"wish_id": wish_id,
		"source": active_decision_source,
		"decision_id": active_decision_id,
		"record": autonomous and recording_allowed and not is_paused and not by_visitor,
		"target": target_cell,
		"interaction_mode": interaction_mode,
		"interaction_extra": interaction_extra.duplicate(true),
	}
	_waiting_for_arrival = true
	if not is_silent():
		character.set_thought("" if item_type in Amenities.PRIVATE else "🚶 正走向 %s..." % str(cfg.get("name", item_id)))
	character.walk_along_path(path, look_pos, true)
	return true


func _on_character_arrived() -> void:
	if not _waiting_for_arrival or _pending_task.is_empty():
		return
	_waiting_for_arrival = false

	current_item_id = str(_pending_task["item_id"])
	var actual := Vector2i(floori(character.global_position.x), floori(character.global_position.z))
	var wanted: Vector2i = _pending_task["target"]
	var reached_target := (actual == wanted)
	var item_type: String = str(_pending_task["item_type"])
	var fixture := Amenities.POSES.has(item_type)
	if fixture:
		reached_target = (reached_target and not is_paused
			and room_builder.get_item_config(current_item_id).get("type") == item_type
			and wanted == room_builder.get_item_interact_cell(current_item_id)
			and _can_reach_fixture(current_item_id, wanted))
	var def: Dictionary = _pending_task["def"]
	var by_visitor: bool = bool(_pending_task.get("by_visitor", false))

	current_memory = _pending_task.get("memory", {})
	current_wish_title = str(_pending_task.get("wish", ""))
	current_activity_name = str(def["label"])
	_timer = float(def["duration"])

	if item_type == "easel":
		# Never reset or overwrite the real canvas on arrival! Load exact persisted strokes if present.
		var real_canvas := _load_real_active_canvas()
		if not real_canvas.is_empty() and real_canvas.get("pixels") is Array:
			room_builder.update_item_state(current_item_id, {
				"painting_progress": 1.0,
				"pixel_grid": real_canvas["pixels"],
				"artwork_id": str(real_canvas.get("artwork_id", "")),
				"stroke_count": (real_canvas.get("strokes", []) as Array).size(),
			})

	# The floor bath shares the approach cell, not the tap or hand-washing receipt.
	var bath:bool=item_type in ["washbasin","dining_table"] and _pending_task.get("interaction_extra",{}).has("facility")
	if not bath and (not fixture or reached_target):
		_set_item_active(current_item_id, true)
	if not bath and fixture and reached_target:
		_fixture_in_use = current_item_id
		if item_type=="shower" and kitchen!=null and kitchen.objects!=null:
			_linen_token=kitchen.objects.prepared_kit()
		character.set_private_use(item_type in Amenities.PRIVATE)
	var eff_pose: String = str(def["pose"])
	var imode: String = str(_pending_task.get("interaction_mode", "")).strip_edges()
	var iextra: Dictionary = _pending_task.get("interaction_extra", {})
	if iextra.has("lounge"):
		var visitor_id := str(_pending_task.get("decision_id",""))
		if (not reached_target or wanted != room_builder.get_item_interact_cell(current_item_id)
				or not recording_allowed or is_paused
				or _pending_task.get("record") != true or _pending_task.get("source") != "autonomous_studio"
				or visitor_id != active_decision_id or room_builder.get_item_config(current_item_id).get("type") != item_type
				or not kitchen.lounge.begin(item_type,imode,visitor_id)):
			cancel_experience("lounge_not_started")
			character.set_activity_pose("idle","")
			active_decision_status = "partial"
			_log_decision_event(visitor_id,active_decision_source,"partial",current_item_id,"lounge_not_started")
			_persist_active_decision()
			return
		_lounge_decision = visitor_id
	if iextra.has("cooking"):
		var chef := str(_pending_task.get("decision_id", ""))
		var cooked := false
		if (reached_target and kitchen != null and not is_paused and recording_allowed
				and _pending_task.get("record") == true and _pending_task.get("source") == "autonomous_studio"
				and not chef.is_empty() and chef == active_decision_id):
			var accepted: Dictionary = kitchen.ledger.begin(item_type, iextra.cooking, chef)
			cooked = accepted.get("ok") == true
		if cooked:
			_kitchen_decision = chef
			if item_type == "stove" and iextra.cooking.get("op") == "resume":
				iextra.cooking.method = kitchen.ledger.snapshot().pot.get("method","")
		else:
			cancel_experience("kitchen_not_started")
			_set_item_active(current_item_id, false)
			active_decision_status = "partial"
			_log_decision_event(chef, active_decision_source, "partial", current_item_id, "kitchen_not_started")
			_persist_active_decision()
			return
	if imode == "paint_strokes":
		eff_pose = "paint"
	elif imode in ["pet_cat", "watch_cat", "paint_inspect", "computer_type", "computer_mouse", "computer_observe", "diary_read", "diary_write", "read", "window_gaze", "inspect_low", "sleep"]:
		eff_pose = imode
	var req_action := imode if not imode.is_empty() else eff_pose
	if (fixture or eff_pose=="sleep") and not reached_target:
		eff_pose = "idle"
		current_activity_name = "未到达设施"
		def["bubble"] = ""
	_scheduled_rest=false
	_sleep_check=0.
	character.set_interaction_context(room_builder, current_item_id, imode, iextra)
	character.set_activity_pose(eff_pose, str(def["bubble"]))

	var now_iso := Time.get_datetime_string_from_system()
	_active_event_id = "evt_%d_%s" % [int(Time.get_unix_time_from_system() * 1000.0), current_item_id]
	_active_requested_action = req_action
	_active_target_cell = wanted
	_active_landed_cell = actual
	_active_reached_target = reached_target
	_peak_cat_contact = (current_item_id == "sunny_cat" and req_action == "pet_cat" and room_builder._cat_pet_active)

	var arrival_status := "arrived" if reached_target else "partial"
	last_execution_fact = {
		"event_id": _active_event_id,
		"source": str(_pending_task.get("source", active_decision_source)),
		"decision_id": str(_pending_task.get("decision_id", active_decision_id)),
		"object_id": current_item_id,
		"item": item_type,
		"requested": req_action,
		"actual": character._current_pose,
		"target": [wanted.x, wanted.y],
		"landed": [actual.x, actual.y],
		"reached_target": reached_target,
		"contact": _evaluate_current_contact(current_item_id, req_action),
		"status": arrival_status,
		"started": now_iso,
	}

	if _pending_task.get("record", false) and not is_paused and recording_allowed:
		_experience = {
			"event_id": _active_event_id,
			"room_id": room_builder.active_room_id,
			"piece_id":str(room_builder.get_item_config(current_item_id).get("piece_id","")),
			"install_id":str(room_builder.get_item_config(current_item_id).get("install_id","")),
			"source_sha256": str(room_builder.get_item_config(current_item_id).get("source_sha256", "")),
			"source": str(_pending_task.get("source", active_decision_source)),
			"decision_id": str(_pending_task.get("decision_id", active_decision_id)),
			"object_id": current_item_id,
			"item": item_type,
			"requested": req_action,
			"actual": character._current_pose,
			"target": [wanted.x, wanted.y],
			"landed": [actual.x, actual.y],
			"reached_target": reached_target,
			"contact": _evaluate_current_contact(current_item_id, req_action),
			"started": now_iso,
			"topic": _pending_task["memory"].get("topic", ""),
			"wish_id": _pending_task["wish_id"],
		}

	var prefix := "[访客邀请] " if by_visitor else "[自主决定] "
	if not current_memory.is_empty():
		var record := current_memory.duplicate(true)
		record["arrived_at"] = now_iso
		memory_history.push_front(record)
		if memory_history.size() > 10:
			memory_history.resize(10)
		prefix = "[%s · %s] " % [str(record["day"]).substr(5), str(record["topic"])]
	var owner_id := str(_pending_task.get("decision_id", active_decision_id))
	if not owner_id.is_empty():
		if owner_id == active_decision_id:
			active_decision_status = arrival_status
			active_target_item_id = current_item_id
			if (reached_target and item_type == "bed" and imode == "sleep"
					and _pending_task.get("record", false) and iextra.get("observed_rest", false)):
				_observe_rest(owner_id, current_item_id)
		_log_decision_event(owner_id, str(_pending_task.get("source", active_decision_source)), arrival_status, current_item_id, "" if reached_target else "target_cell_not_reached", {
			"event_id": _active_event_id,
			"requested": req_action,
			"actual": character._current_pose,
			"target": [wanted.x, wanted.y],
			"landed": [actual.x, actual.y],
			"reached_target": reached_target,
		})
		_persist_active_decision()
	_append_log(prefix + current_activity_name)
	activity_changed.emit({
		"item_id": current_item_id,
		"label": current_activity_name,
		"bubble": str(def["bubble"]),
	})


func _set_item_active(item_id: String, active: bool) -> void:
	if item_id.is_empty() or room_builder == null:
		return
	var cfg := room_builder.get_item_config(item_id)
	var t := str(cfg.get("type", ""))
	if Amenities.POSES.has(t) and active == bool(room_builder.get_item_state(item_id).get("active", false)):
		return
	if t in ["computer", "bookshelf", "diary", "storage_box", "bed", "fridge"] or Amenities.POSES.has(t):
		room_builder.update_item_state(item_id, { "active": active })


func _append_log(text: String) -> void:
	var dt := Time.get_datetime_dict_from_system()
	var stamp := "%02d:%02d" % [int(dt["hour"]), int(dt["minute"])]
	var line := "%s  %s" % [stamp, text]
	activity_log.push_front(line)
	if activity_log.size() > 14:
		activity_log.resize(14)
	log_appended.emit(line)
