extends Node
## One companion, in main_room coordinates even when seen through a doorway.
## No resident commands, goals, messages, timers, world writes or shared random stream.
const Rig := preload("res://scripts/voxel/cat_rig.gd")
const Store := preload("res://scripts/integrations/lounge_store.gd")
const LABELS := {"nest":"在猫窝里打盹","perch":"在跳台上张望","leap":"轻轻一跃","idle":"在四处张望", "walk":"在客厅散步", "near":"在身边陪坐",
	"eat":"在吃猫零食", "play":"在扑逗猫棒", "purr":"在蹭手呼噜", "sleep":"蜷着睡着了", "doze":"在打盹"}
const OFFSTAGE := Vector2(-100,-100)
var _room: RoomBuilder
var _neighbors: Node
var _actor: VoxelCharacter
var _lounge
var _store := Store.new()
var _rng := RandomNumberGenerator.new()
var _nav := RoomGridPathfinder.new()
var _layout := {}
var _source: Node3D
var _mesh: Node3D
var _home := Vector2i.ZERO
var _bed_yaw := 0.0
var _sofa := OFFSTAGE
var _rug := Rect2()
var _pos := OFFSTAGE
var _yaw := 0.0
var _steps: Array[Vector2i] = []
var _intent := ""
var _mode := "doze"
var _time := 0.0
var _stride := 0.0
var _wait := 0.0
var _wave := 0.0
var play_notice := ""
var _notice_until := 0.0

func _toy_notice(text:String) -> void:
	play_notice=text
	_notice_until=_time+2.6
var _waves := {"guest":0.0,"resident":0.0}
var _snack_wait := 0.0
var _snacks := 0
var _guest := false
var _save_in := 30.0
var _saved: Variant
var _save_ok := false
var yarn:=preload("res://scripts/voxel/yarn.gd").new()
var places := preload("res://scripts/voxel/cat_places.gd").new()
var _spot := ""
var _on_spot := false
var _flight := 0
var _progress := 0.0


func setup(room: RoomBuilder, neighbors: Node, actor: VoxelCharacter, lounge,
		path: String = "res://data/.lounge/cat.json") -> void:
	_room = room
	_room.cat_life_enabled = true
	_neighbors = neighbors
	_actor = actor
	_lounge = lounge
	_lounge.changed.connect(_read_lounge)
	_saved = _store.load_state(path)
	_read_lounge()
	refresh()


func _read_lounge() -> void:
	var state: Dictionary = _lounge.snapshot()
	var count := int(state.get("snacks",0))
	if count > _snacks and _mode not in ["eat","nest","sleep","purr","play"]:
		_wait = minf(_wait, 2.0)
	_snacks = count
	_guest = state.get("guest_seated",false)


func view(details:=true) -> Dictionary:
	if anchor() == null:
		return {"mode":"away", "label":"客厅暂不可见"}
	var result:={"mode":_mode, "label":LABELS[_mode]}
	if details and yarn.position!=yarn.OUT:result.yarn={"cell":[floori(yarn.position.x),floori(yarn.position.y)],"rolls":yarn.turns}
	if yarn.age<1.25:result.label="碰到毛线球啦"
	if _on_spot and _flight==0: result.using_piece=_spot
	if details and (not places.spots.is_empty() or not places.recent.is_empty()):
		result.furniture=places.view()
		result.recent=places.recent.duplicate(true)
	return result


func anchor() -> Node3D:
	if not is_instance_valid(_mesh) or not _mesh.is_inside_tree() or not _mesh.is_visible_in_tree():
		return null
	return _mesh.get_node("Tabby")


func wave_toy(author: String) -> void:
	if anchor() == null or author not in ["guest","resident"]:
		return
	if _waves[author]>0.:return
	_waves[author] = 12.0
	_wave = 12.0
	if _mode=="play" or _intent=="play":return
	var st := _room.cat_cycle(0.0)
	if _spot.is_empty() and st.get("alertness") != "sleeping" and _mode not in ["purr","eat"]:
		if _rng.randf() >= 0.72:
			_toy_notice("这轮没跟着玩")
		elif _go(_home,"play"):
			play_notice=""


func cancel_wave(author: String) -> void:
	if _waves.has(author):
		_waves[author] = 0.0
		_update_toy(0.0)
		if anchor() != null:
			_present()


func _update_toy(delta: float) -> void:
	for key in _waves:
		_waves[key] = maxf(0.0,_waves[key]-delta)
	_wave = maxf(_waves.guest,_waves.resident)
	if _mode == "play":
		_wait = minf(_wait,_wave)
		if _wait <= 0:
			if _wave>0.:_toy_notice("玩了一会儿，停下了")
			_mode = "idle"
	if _wave <= 0 and _intent == "play":
		_intent = ""
		_steps.clear()


func refresh() -> void:
	var layout: Dictionary
	if _room.active_room_id == "main_room":
		_source = _room
		_mesh = _room.cat_mesh()
		layout = _room.current_layout
	else:
		_source = _neighbors.get_node_or_null("View_main_room") if _neighbors != null else null
		_mesh = _source.get_node_or_null("Item_sunny_cat/SunnyCat") if _source != null else null
		layout = _neighbors.layouts.get("main_room",{}) if _source != null else {}
	if _mesh == null:
		return
	if _layout != layout:
		_layout = layout.duplicate(true)
		_plan(layout)
		yarn.reseat(self)
		if _mode in ["play","eat","walk"]:
			_mode = "idle"
	if _saved is Dictionary:
		_restore(_saved)
		if _save_ok:yarn.restore(self,_saved)
		_saved = null
		var phase: String = _room.cat_cycle(0.0).get("alertness","dozing")
		_mode = {"awake":"idle", "dozing":"doze", "sleeping":"sleep"}[phase]
		if _on_spot and phase!="sleeping":
			_mode="nest" if places.spots[_spot].kind=="猫窝" else "perch"
	_present()


func _plan(layout: Dictionary) -> void:
	# A private cardinal grid also respects rotated furniture/custom voxel overhangs.
	var fixtures := []
	var reserved := []
	_sofa = OFFSTAGE
	_rug = Rect2()
	for item in layout.get("items",[]):
		if not item is Dictionary:
			continue
		var pos := Vector2i(item.grid[0],item.grid[1])
		var fp: Array = item.get("footprint",[1,1])
		if item.get("id") == "sunny_cat":
			_home = pos
			_bed_yaw = deg_to_rad(float(item.get("rotation",0)))
		elif item.get("type") == "rug":
			_rug = Rect2(Vector2(pos),Vector2(fp[0],fp[1]))
		else:
			# Keep clear of handmade objects, including those the resident can step over.
			var fixture: Dictionary = item.duplicate(false)
			fixture.walkable = false
			fixtures.append(fixture)
			if item.get("type") == "lounge_sofa":
				_sofa = Vector2(pos) + Vector2(float(fp[0])*0.5,0.5)
		if item.has("interact_cell"):
			reserved.append(item.interact_cell)
	for door in layout.get("doorways",[]):
		reserved.append(door.cell)
	_nav.rebuild_from_layout({"grid_size":layout.get("grid_size",[10,10]),"items":fixtures})
	_nav.astar.diagonal_mode = AStarGrid2D.DIAGONAL_MODE_NEVER
	for cell in reserved:
		var point := Vector2i(cell[0],cell[1])
		if _nav.is_walkable(point):
			_nav.astar.set_point_solid(point)
	_steps.clear()
	_intent = ""
	places.scan(fixtures,_nav,_home)
	if not (_on_spot or _flight!=0) or not places.spots.has(_spot) or _cell(_pos) not in places.spots[_spot].entry:
		if _on_spot:places.leave(_spot)
		_spot=""
		_flight=0
		_on_spot=false
	if not _nav.is_walkable(_cell(_pos)):
		_pos = _center(_home)
		_yaw = _bed_yaw


func _restore(doc: Dictionary) -> void:
	if doc.is_empty():
		_save_ok = true
		return
	if doc.get("version") != 1 or doc.get("phase") not in ["awake","dozing","sleeping"]:
		return
	for key in ["x","z","yaw","elapsed","snack_wait"]:
		if not (doc.get(key) is int or doc.get(key) is float) or not is_finite(doc[key]):
			return
	if doc.elapsed < 0 or doc.elapsed >= 240 or doc.snack_wait < 0 or doc.snack_wait > 180:
		return
	var cell := Vector2i(doc.x,doc.z)
	if _nav.is_walkable(cell) and not _nav.astar.get_id_path(_home,cell).is_empty():
		_pos = _center(cell)
		_yaw = doc.yaw
	if not places.load_counts(doc): return
	var held=doc.get("resting","")
	if held is String and places.spots.has(held) and cell in places.spots[held].entry and _cell(_pos)==cell and not places.recent.is_empty() and places.recent[0].uid==held and not places.recent[0].has("left"):
		_spot=held
		_on_spot=true
		_wait=12
	_snack_wait = doc.snack_wait
	_room.restore_cat_cycle(doc.phase,doc.elapsed)
	_save_ok = true


func _save() -> void:
	if not _save_ok or not is_instance_valid(_room) or _layout.is_empty():
		return
	var st := _room.cat_cycle(0.0)
	if st.is_empty():
		return
	var cell := _cell(_pos)
	var doc:={"version":1, "x":cell.x, "z":cell.y, "yaw":_yaw,
			"phase":st.alertness, "elapsed":_room.cat_elapsed(), "snack_wait":_snack_wait}
	if not places.uses.is_empty():
		doc.visits=places.uses
		doc.recent=places.recent
		if _on_spot: doc.resting=_spot
	yarn.save(doc)
	_save_ok=_store.save(doc)


func _exit_tree() -> void:
	_save()


func clear_for_work(blocked) -> bool:
	if not blocked is Array:
		return false
	for pair in blocked:
		if not pair is Array or pair.size()!=2 or not (pair[0] is int or pair[0] is float) or not (pair[1] is int or pair[1] is float):
			return false
		var cell := Vector2i(pair[0],pair[1])
		if places.spots.has(_spot) and cell==places.spots[_spot].at: return false
		if cell == _cell(_pos) or cell in _steps:
			return false
	return true


func _cell(p: Vector2) -> Vector2i:
	return Vector2i(p.floor())


func _center(c: Vector2i) -> Vector2:
	return Vector2(c) + Vector2(0.5,0.5)


func _resident() -> Vector2:
	if _room.active_room_id != "main_room" or _actor == null:
		return OFFSTAGE
	var p := _room.to_local(_actor.global_position)
	return Vector2(p.x,p.z)


func _occupied(c: Vector2i) -> bool:
	var p := _resident()
	if p == OFFSTAGE:
		return false
	if _center(c).distance_to(p) < 0.84:
		return true
	if _actor._is_walking:
		for i in range(_actor._path_idx,mini(_actor._path.size(),_actor._path_idx + 3)):
			var point := _room.to_local(_actor._path[i])
			if _cell(Vector2(point.x,point.z)) == c:
				return true
	return false


func _go(cell: Vector2i, intent: String) -> bool:
	if _on_spot or _flight!=0 or not _nav.is_walkable(cell) or _occupied(cell):
		return false
	var path := _nav.astar.get_id_path(_cell(_pos),cell)
	if path.is_empty():
		return false
	if intent!="visit": _spot=""
	_steps = path
	if _center(_steps[0]).is_equal_approx(_pos):
		_steps.pop_front()
	_intent = intent
	_wait = 0
	return true


func _give_way() -> bool:
	# Look ahead along her *existing* route and leave the lane without ever
	# reserving a tile in the character's own pathfinder or redirecting her.
	var cell := _cell(_pos)
	if cell == _home or not _occupied(cell):
		return false
	for offset in [Vector2i.LEFT, Vector2i.RIGHT, Vector2i.UP, Vector2i.DOWN]:
		var target: Vector2i = cell + offset
		if not _nav.is_walkable(target) or _occupied(target):
			continue
		if _intent != "yield":
			_go(target, "yield")
		return true
	return false


func _decide(awake: bool) -> void:
	_wait = _rng.randf_range(5,14) if awake else _rng.randf_range(13,27)
	if _snacks > 0 and _snack_wait <= 0 and _rng.randf() < (0.72 if awake else 0.38):
		if _go(_home,"eat"):
			return
	if _choose_place(awake): return
	if _pos != _center(_home) and (not awake or _rng.randf() < 0.26):
		if _go(_home,"rest"):
			return
	var other := _resident()
	if _guest and (other == OFFSTAGE or _rng.randf() < 0.5):
		other = _sofa
	var approach := other != OFFSTAGE and _rng.randf() < 0.40
	if not awake and not approach:
		return
	var choices: Array[Vector2i] = []
	for x in range(1,_nav.grid_w - 1):
		for z in range(1,_nav.grid_d - 1):
			var cell := Vector2i(x,z)
			var target := _center(cell)
			if not _nav.is_walkable(cell) or _occupied(cell):
				continue
			if approach:
				if target.distance_to(other) > 1.55:
					continue
			elif target.distance_to(_pos) < 1.0 or target.distance_to(_pos) > 4.0:
				continue
			choices.append(cell)
	if not choices.is_empty():
		_go(choices[_rng.randi_range(0,choices.size()-1)], "near" if approach else "wander")


func _move(delta: float) -> void:
	var cell := _steps[0]
	if _occupied(cell) and cell != _cell(_pos):
		_steps.clear()
		_intent = ""
		_spot=""
		_wait = 0.5
		_mode = "idle"
		return
	var goal := _center(cell)
	var dir := _pos.direction_to(goal)
	_yaw = lerp_angle(_yaw,atan2(-dir.y,dir.x),minf(1,delta*12))
	var speed := 2.6 if _intent == "yield" else 1.34
	var next := _pos.move_toward(goal,delta*speed)
	_stride += _pos.distance_to(next)*12.0
	_pos = next
	_mode = "walk"
	if yarn.touch(self,dir):_save_in=0.
	if _pos == goal:
		_steps.pop_front()


func _arrive(awake: bool) -> void:
	var next := _intent
	_intent = ""
	_mode = "idle" if awake else "doze"
	_wait = _rng.randf_range(5,12)
	if next=="visit":
		if not places.spots.has(_spot) or _cell(_pos) not in places.spots[_spot].entry or _occupied(_cell(_pos)) or _occupied(places.spots[_spot].at):
			_spot=""
			return
		_flight=1
		_progress=0.0
		_mode="leap"
	elif next == "near":
		_mode = "near"
	elif next == "play" and _wave > 0:
		_mode = "play"
		_wait = minf(_wait,_wave)
		_yaw = _bed_yaw + 0.16
	elif next == "eat" and _snack_wait <= 0 and _snacks > 0 and _lounge.consume_snack():
		_mode = "eat"
		_wait = 5.0
		_yaw = _bed_yaw + atan2(0.21,0.32)
		_snack_wait = _rng.randf_range(115,180)
		_save()


func _choose_place(awake:bool) -> bool:
	# The original cushion, snacks and wandering remain available. A familiar
	# place gets a small, bounded weight, never a compulsory visit.
	if places.spots.is_empty() or not _save_ok or _rng.randf()>(.31 if awake else .56): return false
	var candidates:=[]
	var total:=0.0
	for uid in places.spots:
		var piece:Dictionary=places.spots[uid]
		if _occupied(piece.at): continue
		var best:=-1
		var entry:=Vector2i.ZERO
		for c in piece.entry:
			if _occupied(c): continue
			var path:=_nav.astar.get_id_path(_cell(_pos),c)
			if not path.is_empty() and (best<0 or path.size()<best):
				best=path.size()
				entry=c
		if best<0: continue
		var weight:=1.7 if (piece.kind=="跳台")==awake else .72
		weight+=minf(.35,float(places.uses.get(uid,0))*.05)
		total+=weight
		candidates.append([uid,entry,total])
	if candidates.is_empty(): return false
	var draw:=_rng.randf()*total
	for option in candidates:
		if draw<=option[2] and _go(option[1],"visit"):
			_spot=option[0]
			return true
	return false


func _land() -> void:
	var piece:Dictionary=places.spots[_spot]
	_on_spot=true
	_flight=0
	_mode="nest" if piece.kind=="猫窝" else "perch"
	_wait=_rng.randf_range(22,54) if _mode=="nest" else _rng.randf_range(10,28)
	places.arrive(_spot)
	_save()


func _tick_place(dt:float,state:Dictionary) -> void:
	var piece:Dictionary=places.spots[_spot]
	var sleeping:bool=state.alertness=="sleeping"
	if _flight==0:
		if piece.kind=="跳台" and not sleeping:
			var lookout:=_center(piece.at).direction_to(_pos)
			_yaw=lerp_angle(_yaw,atan2(-lookout.y,lookout.x),minf(1,dt*2.2))
		_mode="sleep" if sleeping else ("nest" if piece.kind=="猫窝" else "perch")
		if sleeping or state.receptivity=="purring" or _wait>0: return
		var exit_cell:=_cell(_pos)
		if _occupied(exit_cell):
			var found:=false
			for cell in piece.entry:
				if not _occupied(cell):
					exit_cell=cell
					found=true
					break
			if not found: return
		_pos=_center(exit_cell)
		_flight=-1
		_mode="leap"
		_progress=0.0
	var dir:=_pos.direction_to(_center(piece.at))*float(_flight)
	_yaw=lerp_angle(_yaw,atan2(-dir.y,dir.x),minf(1.0,dt*16))
	_progress=clampf(_progress+dt/(.38+.2*piece.height),0,1)
	if _progress<1.0: return
	if _flight>0:
		_land()
	else:
		places.leave(_spot)
		_on_spot=false
		_flight=0
		_spot=""
		_mode="idle"
		_wait=1.2
		_save()


func _spot_pose() -> Vector3:
	var piece:Dictionary=places.spots[_spot]
	var end:=_center(piece.at)
	var t:=1.0 if _flight==0 else (_progress if _flight>0 else 1.0-_progress)
	var p:=_pos.lerp(end,smoothstep(0,1,t))
	var floor_y:=.024 if _rug.has_point(_pos) else 0.0
	var arc:=.26+float(piece.height)*.52
	var y:=lerpf(floor_y,piece.height,t)+4*t*(1.0-t)*arc
	return Vector3(p.x,y,p.y)


func tick(delta: float) -> void:
	if delta <= 0.0:
		return
	if anchor() == null:
		refresh()
		if anchor() == null:
			return
	var state := _room.cat_cycle(delta)
	if state.is_empty():
		return
	_time += delta
	if _time>=_notice_until:play_notice=""
	yarn.age+=delta
	_wait = maxf(0,_wait-delta)
	_update_toy(delta)
	_snack_wait = maxf(0,_snack_wait-delta)
	_save_in -= delta
	var awake: bool = state.alertness == "awake"
	var rest := "idle" if awake else "doze"
	if _flight!=0 or _on_spot:
		_tick_place(minf(.08,delta),state)
	elif state.receptivity != "purring" and _give_way() and not _steps.is_empty():
		_move(minf(0.15,delta))
	elif state.alertness == "sleeping" or state.receptivity == "purring":
		_mode = "sleep" if state.alertness == "sleeping" else "purr"
		_steps.clear()
		_intent = ""
		_spot=""
		_wait = 0
	else:
		if _mode in ["sleep","purr"] or (_mode == "doze" and awake) or _wait <= 0:
			_mode = rest
		if _mode == "near" and _pos.distance_to(_resident()) > 1.65 and (not _guest or _pos.distance_to(_sofa) > 1.65):
			_mode = rest
		if _steps.is_empty() and _intent.is_empty() and _wait <= 0:
			_decide(awake)
		if not _steps.is_empty():
			_move(minf(0.15,delta))
		elif not _intent.is_empty():
			_arrive(awake)
		elif _mode == "near":
			var face := _resident() if _pos.distance_to(_resident()) < 1.65 else _sofa
			var dir := _pos.direction_to(face)
			_yaw = lerp_angle(_yaw,atan2(-dir.y,dir.x),minf(1,delta*4))
	_present()
	if _save_in <= 0:
		_save_in = 30.0
		_save()


func _present() -> void:
	var rug_height := 0.024 if VoxelFurnitureLibrary.visual_style == "upgraded" else 0.1
	var bed := _center(_home)
	var cushion: Node3D = _mesh.get_node("CatCushion")
	cushion.position.y = rug_height if _rug.has_point(bed) else 0.0
	var y := rug_height if _rug.has_point(_pos) else 0.0
	y += 0.05 * (1.0 - smoothstep(0.23,0.46,_pos.distance_to(bed)))
	var tabby: Node3D = _mesh.get_node("Tabby")
	var point:=_spot_pose() if _flight!=0 or _on_spot else Vector3(_pos.x,y,_pos.y)
	var basis:=Basis(Vector3.UP,_yaw)
	if _flight!=0: basis=basis*Basis(Vector3.BACK,.24*sin(TAU*_progress))
	tabby.global_transform = _source.global_transform * Transform3D(basis,point)
	cushion.get_node("Dish/Snack").visible = _snacks > 0 or _mode == "eat"
	Rig.pose(_mesh,_mode,_time,_stride,_wave)
	yarn.present(self)
