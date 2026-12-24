extends RefCounted

# Explicit local visits and deferred offers never share an acceptance path.
const FILE := "res://data/.company/spot.json"
const STATES := {"waiting":"邀请已送出 · 等她有空回应","later":"她想晚点再说","declined":"她这次不来","walking":"已接受 · 正在赶来",
	"arrived":"她已到达","stopped":"行程中断","expired":"邀请已过期","withdrawn":"已撤回","closed":"已收起","changed":"地点已变化"}
var home
var store := preload("lounge_store.gd").new()
var ready := false
var doc := {"state":"closed","rev":0}
var draft := {}
var error := ""
var next_check := 0
var travel_deadline := 0
var worker:=-1
var local_token:=""
var destination:={}
const LocalKitchen:=preload("local_kitchen.gd")
var furniture:=preload("local_furniture.gd").new()
var followup:={}
var follow_until:=0
var local_verified:=false
var start_decision:=""
var check_worker:=0


func setup(main) -> void:
	home=main
	var saved=store.load_state(FILE)
	if not saved is Dictionary: return
	if not saved.is_empty():
		if saved.get("version")!=1 or not STATES.has(saved.get("state")) or not saved.get("rev") is float: return
		if not saved.get("room") is String or not saved.get("cell") is Array or saved.cell.size()!=2: return
		if not saved.get("until") is float or not saved.get("text","") is String or saved.get("text","").length()>240: return
		if not saved.get("impression","") is String or saved.get("impression","").length()>240: return
		for i in 2:
			if not saved.cell[i] is float or saved.cell[i]!=int(saved.cell[i]): return
			saved.cell[i]=int(saved.cell[i])
		doc=saved
		doc.rev=int(doc.rev)
	ready=true
	if doc.state=="walking": _save("stopped")


func pending() -> bool:
	return doc.state in ["waiting","later"]


func _save(state: String, extras:={}, fresh:=false) -> bool:
	var updated: Dictionary=(draft if fresh else doc).duplicate(true)
	updated.merge(extras,true)
	updated.state=state
	updated.rev=doc.rev+1
	updated.version=1
	if state in ["closed","expired","withdrawn","changed"]:
		updated.erase("text")
		updated.erase("impression")
	if not store.save(updated):
		error="记录已变化，未提交"
		ready=false
		return false
	doc=updated
	error=""
	draft={}
	return true


func permitted(redirect:=false) -> bool:
	return (ready and home.company._permitted(redirect) and not home.privacy_veil.active
		and not home.autonomy.is_paused and not home.doorstep.active() and home._house.active)


# JSON reloads numbers as floats, while the live grid uses ints.
func _same_cell(a,b)->bool:
	return a is Array and b is Array and a.size()==2 and b.size()==2 and a[0]==b[0] and a[1]==b[1]


func valid(place: Dictionary) -> bool:
	if home==null or not home._house.active or place.get("room")=="bathroom": return false
	var layout: Dictionary=home._house.neighbors.layouts.get(place.get("room"),{})
	if layout.is_empty() or place.get("layout")!=layout.get("layout_version",0): return false
	var cell:=Vector2i(place.cell[0],place.cell[1])
	var nav:=RoomGridPathfinder.new()
	nav.rebuild_from_layout(layout)
	if not nav.is_walkable(cell): return false
	for door in layout.get("doorways",[]):
		if door.cell[0]==cell.x and door.cell[1]==cell.y: return false
	if place.has("purpose"):
		if place.purpose not in ["read","sit","near"]: return false
		var kind: String="bookshelf" if place.purpose=="read" else "lounge_sofa"
		if place.purpose=="near":kind=place.get("fixture_type","")
		for item in layout.items:
			if item.type==kind and item.id==place.get("item") and _same_cell(item.get("interact_cell"),place.cell):
				return true
		return false
	return true


# Player taps are physical walks. Keep the mailbox exclusively for deliberate offers.
func moving()->bool:
	return not local_token.is_empty()

func _offer(target:Dictionary) -> void:
	home.company.sync_mode()
	error=""
	if not home.handplay.allowed(true):
		error="正在休息或勿扰"
	elif pending() or doc.state=="walking" or doc.state=="declined":
		error="请先处理原来的邀请"
	elif not valid(target):
		error="这里不能停留，换块空地吧"
	elif furniture.active():
		furniture.redirect(home,target)
		return
	elif moving():
		# Keep only the last tap during a short walk. Never queue over an AI turn.
		followup=target
		follow_until=Time.get_ticks_msec()+8000
		home.play_dock.receipt("已更新落点")
		return
	else:
		_try_local(target)
		if error=="" and draft==target:draft={}
	if error!="":home.play_dock.receipt(error)


# Neighbouring rooms deliberately have no physics bodies. Test their rendered
# furniture only on a click; never install colliders or mutate their layouts.
func pick_fixture(point:Vector2,wallpaper:=false) -> bool:
	if not home.life_sidebar.visible or not home._can_move_camera():return false
	var start:Vector3=home._camera.project_ray_origin(point)
	var ray:Vector3=home._camera.project_ray_normal(point)
	var best:=INF
	var found:={}
	var room:=""
	var neighbors=home._house.neighbors
	for rid in neighbors.layouts:
		var local:bool=rid==home.room_builder.active_room_id
		if local and not wallpaper:continue
		if not local and not neighbors._views.has(rid):continue
		var origin:Vector3=neighbors.origins[rid]-home._house.origin
		var grid:Array=neighbors.layouts[rid].grid_size
		if AABB(origin,Vector3(grid[0],4,grid[1])).intersects_ray(start,ray)==null:continue
		var nodes:Array=home.room_builder._item_nodes.values() if local else neighbors._views[rid].get_children()
		for node in nodes:
			if not node.is_visible_in_tree():continue
			var item:Dictionary
			if local:
				var body=node.get_node_or_null("ClickCollider")
				if body==null:continue
				item=home.room_builder.get_item_config(body.get_meta("item_id"))
			else:
				item=neighbors.layouts[rid].items[node.get_meta("item_index")]
			for mesh in node.find_children("*","MeshInstance3D",true,false):
				if not mesh.is_visible_in_tree():continue
				var hit=mesh.get_aabb().intersects_ray(mesh.to_local(start),mesh.global_basis.inverse()*ray)
				if hit==null:continue
				var distance:=start.distance_squared_to(mesh.to_global(hit))
				if distance>=best:continue
				best=distance
				found=item
				room=rid
	if found.is_empty() or found.type in ["rug","sunny_cat"]:return false
	if can_use(room,found):
		by_fixture(room,found)
		return true
	if room=="bathroom":
		home._open_desk("linen")
		return true
	if home.fixture_bubble.tap(room,found):return true
	return false


func can_use(rid:String,item:Dictionary)->bool:
	return (rid!="bathroom" and furniture.ACTIONS.has(item.get("type")) and item.has("interact_cell")
		and home._house.active and (home.http_bridge._server.is_listening() or item.type in ["bookshelf","lounge_sofa"]))

func by_fixture(rid:String,item:Dictionary) -> void:
	home.handplay.dismiss_light()
	var layout:Dictionary=home._house.neighbors.layouts.get(rid,{})
	if layout.is_empty() or rid=="bathroom" or item.get("type")=="sunny_cat" or not item.has("interact_cell"):
		home.play_dock.receipt("这里没有可用的位置")
		return
	var target:=fixture_target(rid,item)
	if item.type=="dining_table" and not (furniture.active() and furniture.target.get("item")==item.id and furniture.target.room==rid):
		target=LocalKitchen.route(home,target)
	if rid==home.room_builder.active_room_id:
		home.play_dock.notice("floor",Vector3(target.cell[0]+.5,.3,target.cell[1]+.5))
	_offer(target)


func fixture_target(rid:String,item:Dictionary)->Dictionary:
	var layout:Dictionary=home._house.neighbors.layouts[rid]
	var target:={"room":rid,"cell":[int(item.interact_cell[0]),int(item.interact_cell[1])],"layout":layout.get("layout_version",0),
		"purpose":{"bookshelf":"read","lounge_sofa":"sit"}.get(item.type,"near"),"item":item.id}
	if target.purpose=="near":target.fixture_type=item.type
	return target

func by_shelf() -> void:
	var rooms:Dictionary=home._house.neighbors.layouts
	for rid in [home._view_room,home.room_builder.active_room_id,"library"]+rooms.keys():
		if rid=="bathroom":continue
		for item in rooms.get(rid,{}).get("items",[]):
			if item.type=="bookshelf" and item.has("interact_cell"):
				by_fixture(rid,item)
				return
	home.play_dock.receipt("没有找到可用的书柜")


func select_at(point: Vector2, direct:=false) -> bool:
	if not ready or not home.life_sidebar.visible or not home._can_move_camera() or not home._house.active: return false
	if home.character.hit_character(point): return false
	var cam: Camera3D=home._camera
	var ray:=cam.project_ray_normal(point)
	var start:=cam.project_ray_origin(point)
	var rid: String=home._house.floor_at(start,ray)
	if rid.is_empty(): return false
	var at: Vector3=Plane(Vector3.UP,0).intersects_ray(start+home._house.origin,ray)-home._house.neighbors.origins[rid]
	var layout: Dictionary=home._house.neighbors.layouts[rid]
	var target:={"room":rid,"cell":[floori(at.x),floori(at.z)],"layout":layout.get("layout_version",0)}
	if home.play_dock.visible and rid!="bathroom":
		home.play_dock.notice("floor",at+home._house.neighbors.origins[rid]-home._house.origin)
	if direct:
		home.handplay.dismiss_light()
		_offer(target)
		return true
	if pending() or doc.state=="walking":
		home.play_dock.receipt("原邀请仍在 · 这里只是指一指")
		return true
	if not valid(target):
		home.play_dock.receipt("这里不能停留")
		return false
	error=""
	draft=target
	return true


func act(op: String, rev: int) -> void:
	if not ready or rev!=doc.rev: return
	home.company.sync_mode()
	if op=="cancel": draft={}; error=""
	elif op in ["send","local"] and not moving() and not draft.is_empty() and not pending() and doc.state!="walking":
		if not valid(draft): error="位置变了，请重新选择"
		elif home.company.mode=="dnd": error="勿扰中，暂不发送"
		elif not home.handplay.allowed(): error="当前不方便互动"
		elif op=="local": _offer(draft)
		else: _save("waiting",{"until":int(Time.get_unix_time_from_system())+1800},true)
	elif op=="withdraw" and pending(): _save("withdrawn")
	elif op=="close" and not pending() and doc.state!="walking": _save("closed")


func _free(for_walk:=true)->bool:
	var life=home.autonomy
	var actor=home.character
	var decision:Dictionary=life.get_active_decision_summary()
	# A finished turn keeps priority over autonomous planning, not over player input.
	if decision.locked and decision.status not in ["completed","no_op"]:return false
	if decision.status in ["arrived","in_transit"]:return false
	if life.is_silent() or life._scheduled_rest or not actor.facility_op.is_empty() or not actor.tool_step.is_empty() or not actor._kitchen_op.is_empty():return false
	if furniture.active() or (not for_walk and moving()):return false
	return (home.handplay.allowed() and home.company.mode=="available" and not actor.quiet_rest
		and not actor.greeting_active() and not actor._is_walking and not actor.frozen_motion
		and not actor.bed_motion.bound() and actor._current_pose in ["idle","inspect_low","window_gaze","computer_observe","lounge_sit"] and not actor._lip_sync_active
		and life._active_event_id.is_empty() and life._experience.is_empty()
		and not life._waiting_for_arrival
		and life._pending_owner_event.is_empty() and home.handplay.answer_hand.is_empty())


func _try_local(target:Dictionary)->void:
	furniture.result_until=0
	if not _free() or worker>0:
		error="她正忙，等她忙完再点吧"
		return
	var bridge=home.http_bridge
	if not bridge._server.is_listening():
		error="暂时无法通行"
		return
	var live:Dictionary=bridge._travel_status()
	if live.active_room_id==target.room and _same_cell(live.character_grid,target.cell):
		if target.has("item"):furniture.begin(home,target)
		else:home.play_dock.receipt("已经在这里了")
		return
	destination=target
	start_decision=home.autonomy.active_decision_id
	local_verified=false
	local_token="local-"+Crypto.new().generate_random_bytes(16).hex_encode()
	travel_deadline=Time.get_ticks_msec()+90000
	worker=OS.create_process("/usr/bin/python3",PackedStringArray(["-B",
		ProjectSettings.globalize_path("res://brain/local_visit.py"),str(bridge._server.get_local_port()),str(OS.get_process_id()),local_token]),false)
	if worker<=0:
		local_token=""
		destination={}
		error="暂时无法通行"
	else:home.play_dock.receipt(("先去取餐" if target.has("dish_id") else "先去做饭") if target.has("table") else "走过去啦")


func authorized_step(key:String)->bool:
	return (moving() and key==local_token and ready and home.autonomy.active_decision_id==start_decision
		and Time.get_ticks_msec()<travel_deadline and valid(destination) and _free())


func _poll_local()->void:
	if worker<=0 or Time.get_ticks_msec()<check_worker:return
	check_worker=Time.get_ticks_msec()+75
	if OS.is_process_running(worker):return
	worker=-1
	local_token=""
	var target:=destination
	destination={}
	var next:=followup
	followup={}
	var life=home.autonomy
	if life.active_decision_id!=start_decision:return
	var live:Dictionary=home.http_bridge._travel_status()
	var world:Dictionary=home.data_bridge._read_json("res://data/world_index.json")
	var there:bool=(local_verified and live.active_room_id==target.room and _same_cell(live.character_grid,target.cell)
		and not live.walking and not live.activity_in_progress and not live.autonomy_paused and valid(target)
		and world.get("active_room_id")==target.room and _same_cell(world.get("character_pose",{}).get("grid"),target.cell))
	if not there:
		home.play_dock.receipt("暂时没走到，稍后再点一下")
		return
	# Detach the old furniture so a restart cannot teleport her back to a finished task.
	life.active_target_item_id=""
	life.current_item_id=""
	life.current_activity_name="在屋里"
	if not start_decision.is_empty():life._persist_active_decision()
	if not next.is_empty() and Time.get_ticks_msec()<follow_until and (not home.data_bridge._scheduled or home.data_bridge._next_sync>Time.get_unix_time_from_system()):
		_offer(next)
		return
	home.play_dock.clear_receipt()
	if target.has("item"):furniture.begin(home,target)


func tick(force:=false) -> void:
	furniture.tick(home)
	_poll_local()
	if ready and doc.state=="walking" and Time.get_ticks_msec()>=travel_deadline:
		_save("stopped")
	if not ready or not pending() or (not force and Time.get_ticks_msec()<next_check): return
	next_check=Time.get_ticks_msec()+1500
	if Time.get_unix_time_from_system()>=doc.until: _save("expired")
	elif home._house.active and not valid(doc): _save("changed")


func context() -> Dictionary:
	if not pending() or not permitted(): return {}
	tick(true)
	if not pending() or not store.current(): return {}
	var info:={"rev":doc.rev,"room":doc.room,"cell":doc.cell.duplicate(),"state":doc.state}
	if doc.has("purpose"): info.purpose=doc.purpose
	return info


func answer(order: Dictionary, decision: String) -> bool:
	if not ready or decision.is_empty() or doc.rev!=order.get("rev"): return false
	var op=order.get("op")
	if doc.state=="walking":
		if not local_token.is_empty():return false
		if decision!=doc.get("decision") or op not in ["arrived","stopped"]: return false
		var live: Dictionary=home.http_bridge._travel_status()
		var there: bool=(op=="arrived" and live.active_room_id==doc.room and live.character_grid==doc.cell
			and not live.walking and not live.activity_in_progress and not live.autonomy_paused and valid(doc))
		return _save("arrived" if there else "stopped") and (there or op=="stopped")
	home.company.sync_mode()
	if context().is_empty() or op not in ["later","declined","walking"]: return false
	if doc.state=="later" and op=="later": return false
	var impression=order.get("impression","")
	if not impression is String or impression.length()>240: return false
	var line=order.get("text","")
	if not line is String or line.length()>240: return false
	var state: Dictionary=home.http_bridge._travel_status()
	if op=="walking" and (state.walking or state.activity_in_progress or state.autonomy_paused): return false
	if op=="walking": travel_deadline=Time.get_ticks_msec()+180000
	return _save(op,{"text":line,"impression":impression,"decision":decision})
