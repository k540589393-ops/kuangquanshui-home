extends Node

# The sofa and mat may be in different rooms. Neither the panel nor the cat can call a
# movement API. A resident action has to come through an actual furniture visit.
const MODES := {
	"lounge_sit":{"kind":"lounge_sofa","op":"sit","label":"在沙发上小坐","duration":12.0},
	"water_sip":{"kind":"lounge_sofa","op":"sit","label":"捧杯喝水","duration":8.0},
	"tea_sip":{"kind":"lounge_sofa","op":"sip","label":"捧杯喝茶","duration":8.0},
	"cat_play":{"kind":"sunny_cat","op":"play","label":"挥动逗猫棒","duration":12.0},
	"cat_feed":{"kind":"sunny_cat","op":"feed","label":"往碗里放猫零食","duration":5.0},
}
const FEELINGS := {"开心":"wave","好奇":"tilt","放松":"nod","想安静":"glance","有点累":"weary"}
var ledger := preload("res://scripts/integrations/lounge.gd").new()
var cat := preload("res://scripts/voxel/cat_life.gd").new()
var props := preload("res://scripts/voxel/lounge_props.gd").new()
var _home
var _mode := ""
var _until := 0
var _seated := false
var _holding_cup := false


func setup(home) -> void:
	_home = home
	add_child(cat)
	var decision: Dictionary = home.autonomy.get_active_decision_summary()
	var resume: bool = (decision.locked and decision.restore_status == "restored_consistent"
			and decision.status in ["completed","no_op","holding_current"]
			and decision.current_item_id == "lounge_sofa"
			and home.room_builder.get_item_config("lounge_sofa").get("type") == "lounge_sofa"
			and home.autonomy.current_activity_name == "在沙发上小坐" and not home.autonomy.is_silent())
	if decision.restore_status == "expired_or_empty" \
			and not home.autonomy.is_silent() and home.room_builder.get_item_config("lounge_sofa").get("type") == "lounge_sofa":
		var cell: Vector2i = home.room_builder.get_item_interact_cell("lounge_sofa")
		resume = (cell == home.autonomy._expired_seat_grid and cell.x >= 0 and cell.y >= 0
				and home.character.global_position.distance_to(Vector3(cell.x+0.5,0,cell.y+0.5)) < 0.06)
	ledger.setup("res://data/.lounge/state.json",resume)
	if not ledger.available():
		return
	if resume and ledger.snapshot().resident_seated:
		if not decision.locked:
			home.autonomy.current_item_id = "lounge_sofa"
			home.autonomy.current_activity_name = "在沙发上小坐"
		home.character.set_interaction_context(home.room_builder,"lounge_sofa","lounge_sit")
		home.character.set_activity_pose("lounge_sit","")
	cat.setup(home.room_builder,home._house.neighbors,home.character,ledger)
	ledger.changed.connect(refresh)
	refresh()


func available() -> bool:
	return ledger.available() and _home._is_live_mode and _home.autonomy.recording_allowed and not _home.autonomy.is_paused


func context() -> Dictionary:
	var view := ledger.context()
	var seen: Dictionary = _home.room_builder.get_object_observation("sunny_cat",_home.character.global_position)
	view.cat = cat.view() if seen.get("observed_now",false) else {"mode":"unobserved"}
	return view


func view_for_guest() -> Dictionary:
	var view := ledger.snapshot()
	view.cat = cat.view()
	return view


func refresh_layout() -> void:
	if available():
		cat.refresh()
		refresh()


func refresh() -> void:
	var view := view_for_guest()
	_mode = view.cat.mode
	_until = int(view.get("invite",{}).get("until",0))
	if view.invite.get("status") not in ["pending","accepted"] or _until <= Time.get_unix_time_from_system():
		_until = 0
	_seated = view.resident_seated
	_holding_cup = _home.character._current_pose in ["tea_sip","water_sip"]
	props.sync(_home.room_builder,_home._house.neighbors,view,_holding_cup)
	_home.life_bubble.sync_lounge(view)
	if _home.lounge_panel.visible:
		_home.lounge_panel.update_view(view)


func tick(delta: float) -> void:
	if not available():
		return
	cat.tick(delta)
	if _seated and (_home.character._is_walking or _home.room_builder.get_item_config("lounge_sofa").get("type") != "lounge_sofa"
			or _home.character._current_pose not in ["tea_sip","water_sip","lounge_sit"]):
		ledger.depart("resident")
	if (_holding_cup != (_home.character._current_pose in ["tea_sip","water_sip"])
			or _home.lounge_panel.visible and _mode != cat.view(false).mode
			or _until > 0 and Time.get_unix_time_from_system() >= _until):
		refresh()


func guest(order: Dictionary) -> Dictionary:
	var result := ledger.act("guest",order)
	if result.get("ok") and order.action == "play":
		cat.wave_toy("guest")
	return result


func respond(order: Dictionary) -> Dictionary:
	if not available():
		return {"ok":false,"error":"unavailable"}
	if order.get("action") != "express":
		return ledger.act("resident",order)
	var actor: VoxelCharacter = _home.character
	if (order.size() != 3 or not FEELINGS.has(order.get("feeling")) or order.get("rev") != ledger.context().rev
			or (_home.room_builder.get_item_config("lounge_sofa").get("type") != "lounge_sofa"
				and _home.room_builder.get_item_config("sunny_cat").get("type") != "sunny_cat") or not (_home._can_view_need_panel(true)
				or (_home.lounge_panel.visible and _home._can_use_kitchen()))
			or _home.autonomy.is_silent() or actor._silent_display or not actor.can_greet()
			or actor._current_pose not in ["idle","watch_cat","lounge_sit","inspect_low"]):
		return {"ok":false,"error":"expression_unavailable"}
	return {"ok":actor.express_to_observer(FEELINGS[order.feeling],order.feeling,"lounge",3.5)}


func check(kind, mode, decision) -> bool:
	return (available() and decision is String and not decision.strip_edges().is_empty() and decision.length() <= 256
		and mode is String and MODES.has(mode) and MODES[mode].kind == kind
		and cat.anchor() != null and ledger.can_start(decision, MODES[mode].op))


func begin(kind: String, mode: String, decision: String) -> bool:
	if not check(kind,mode,decision):
		return false
	if kind == "lounge_sofa":
		return ledger.arrive(decision).get("ok",false)
	if mode == "cat_play":
		cat.wave_toy("resident")
	return true


func finish(decision: String, mode: String) -> bool:
	var result := ledger.finish(decision,MODES[mode].op)
	return result.get("ok",false) and not result.get("replayed",false)


func interrupt(mode: String, keep: bool) -> void:
	if mode == "cat_play":
		cat.cancel_wave("resident")
	if not keep:
		ledger.depart("resident")
