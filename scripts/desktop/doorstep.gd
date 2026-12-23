extends RefCounted

## Indoor navigation owns the saved position. A desktop visit only lends
## BodyRoot to a native viewport; interruptions never replay a decision.
const Overlay := preload("companion_window.gd")
var _home
var _phase := ""
var _rev := 0
var _elapsed := 0.0
var _wall := 0.0
var _panel: Window
var _door: Node3D
var _rig: Node3D
var _cell := []
var _last := ""
var _choice := "idle"
var _share := ""
var _check_picture := 0


func setup(home) -> void:
	_home = home
	_home.invitation.invalidated.connect(_drop_picture)


func active() -> bool:
	return not _phase.is_empty()


func _landing() -> Array:
	var house = _home._house
	if not house.active or not is_instance_valid(house.shell.entry) or not is_instance_valid(house.shell.hinge):
		return []
	var p: Vector3 = house.shell.entry.global_position+house.origin-house.neighbors.origins.gallery
	var cell := Vector2i(0,floori(p.z))
	if absf(p.x)>.6 or cell.y<0 or cell.y>=house.neighbors.layouts.gallery.grid_size[1]:
		return []
	return [cell.x,cell.y]


func _available() -> bool:
	if OS.get_name()!="macOS" or DisplayServer.get_name()=="headless":
		return false
	var screen: int = _home.get_window().current_screen
	return screen>=0 and screen<DisplayServer.get_screen_count() and Overlay.bounds(
			DisplayServer.screen_get_usable_rect(screen),Vector2i(292,372)).has_area()


func _allowed() -> bool:
	var a = _home.autonomy
	var actor = _home.character
	return _home._wallpaper_active and _home._can_view_need_panel(true) and not _home.resident_screen.closed \
			and _home.company.mode=="available" and not _home.objects.quiet() and not a.is_silent() \
			and _home.room_builder.active_room_id!="bathroom" and actor.visible and not actor._is_walking \
			and actor._current_pose not in ["sleep","shower"] and not a._waiting_for_arrival and a._active_event_id.is_empty()


func context() -> Dictionary:
	if not _available() or not _allowed() or _phase not in ["","outside"]:
		return {}
	var grid := _landing()
	if grid.is_empty(): return {}
	return {"state":"outside" if active() else "home","grid":grid,"rev":_rev,"activity":_choice}


func _same_grid(raw, expected: Array) -> bool:
	return raw is Array and raw.size()==2 and raw[0]==expected[0] and raw[1]==expected[1]


func _at_entry(grid: Array) -> bool:
	var p: Vector3 = _home.character.global_position
	return _home.room_builder.active_room_id=="gallery" and grid==[floori(p.x),floori(p.z)] \
			and _home.pathfinder.is_walkable(Vector2i(grid[0],grid[1]))


func _prepare() -> bool:
	_panel = Overlay.new()
	if not _panel.prepare(_home.get_window().current_screen):
		_panel.free()
		_panel = null
		return false
	_home.add_child(_panel)
	_panel.close_requested.connect(restore)
	_panel.show()
	if not _panel.secure():
		_panel.hide()
		_panel.queue_free()
		_panel = null
		return false
	return true


func _drop_picture() -> void:
	if _share.is_empty(): return
	_share = ""
	_home.character.show_reference_frame(-1)
	_choice = "idle"
	if _panel!=null:
		_panel.caption.text = ""
		_panel.select("idle")
	_rev += 1


func change(order: Dictionary, decision: String) -> bool:
	var ticket := context()
	if decision.is_empty() or decision==_last or ticket.is_empty() or order.get("rev")!=ticket.rev \
			or not _same_grid(order.get("grid"),ticket.grid) or not _at_entry(ticket.grid):
		return false
	var selection = order.get("activity","idle")
	if selection not in ["idle","stroll","sit","show"]: return false
	if order.get("op")=="desktop_return" and _phase=="outside":
		_drop_picture()
		_home.character.desktop_display = null
		_phase = "return"
	elif order.get("op")=="desktop_activity" and _phase=="outside":
		if selection=="show":
			var picture = _home.invitation.held_picture()
			var card: Dictionary = _home.invitation.current()
			if picture==null or card.is_empty() or not _home.life_bubble.enabled: return false
			_share = card.id
			_home.character.set_held_picture(picture)
		else:
			_drop_picture()
		_choice = selection
		_panel.select(selection)
	elif order.get("op")=="desktop_visit" and not active():
		if selection=="show" or not _prepare(): return false
		_choice = selection
		_cell = ticket.grid
		_door = _home._house.shell.hinge
		_rig = _home.character._body_root
		_home.life_bubble.clear()
		_home.character.set_activity_pose("idle","")
		_home.autonomy._set_item_active(_home.autonomy.current_item_id,false)
		_home.autonomy.current_item_id = ""
		_home.autonomy.current_activity_name = "在玄关"
		_home.autonomy.active_target_item_id = ""
		_phase = "exit"
	else:
		return false
	_last = decision
	_home.autonomy.hold_decision(decision,"autonomous_studio","keep_current",360)
	_elapsed = 0
	_wall = Time.get_unix_time_from_system()
	_rev += 1
	return true


func _safe() -> bool:
	return _panel!=null and _panel.secure()


func _transfer(outside: bool) -> void:
	var target: Node3D = _panel.stage if outside else _home.character
	if _rig.get_parent()!=target:
		_rig.reparent(target,false)


func restore() -> void:
	if not active(): return
	_drop_picture()
	_home.character.desktop_display = null
	_home.character.desktop_distance = 0
	_choice = "idle"
	if is_instance_valid(_rig):
		_transfer(false)
		_rig.position.x = 0
		_rig.position.z = 0
	if is_instance_valid(_door): _door.rotation.y = 0
	if is_instance_valid(_panel):
		_panel.hide()
		_panel.queue_free()
	_panel = null
	_phase = ""
	_rev += 1


func tick(delta: float) -> void:
	var now := Time.get_unix_time_from_system()
	if absf(now-_wall)>5 or not _safe() or not _allowed() or not is_instance_valid(_door) \
			or not is_instance_valid(_rig) or _home.character._body_root!=_rig or _home.character._current_pose!="idle" \
			or _landing()!=_cell or not _at_entry(_cell) or _home._house.shell.hinge!=_door:
		restore()
		return
	_wall = now
	_elapsed += delta
	if _phase=="outside":
		if _choice=="show" and (_elapsed>12 or not _home.life_bubble.enabled or not _home.invitation.pending()):
			_drop_picture()
		if _choice=="show" and Time.get_ticks_msec()>=_check_picture:
			_check_picture = Time.get_ticks_msec()+250
			if _home.invitation.current().get("id")!=_share: _drop_picture()
		_home.character.desktop_distance = _panel.advance(delta,_home.life_bubble.enabled)
		return
	var out := _phase=="exit"
	var progress := clampf(_elapsed/1.3,0,1)
	_door.rotation.y = float(_door.get_meta("swing"))*smoothstep(0,.32,minf(progress,1-progress))
	if progress>=.55:
		_transfer(out)
	var actor = _home.character
	if _rig.get_parent()==actor:
		actor.rotation.y = -PI/2 if out else PI/2
		var step := smoothstep(.26,.55,progress) if out else 1-smoothstep(.55,.84,progress)
		_rig.position.z = step*(.36 if out else -.36)
		_rig.position.y += .045*sin(step*PI)
	_panel.caption.text = ("走出玄关" if out else "回家啦") if _home.life_bubble.enabled else ""
	if progress>=1:
		if out:
			_phase = "outside"
			_panel.select(_choice)
			actor.desktop_display = _panel
			_elapsed = 0
		else:
			restore()
