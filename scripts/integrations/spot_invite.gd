extends RefCounted

# Only the local click can offer a place. Only a current studio turn can claim it.
const FILE := "res://data/.company/spot.json"
const STATES := {"waiting":"等她回应","later":"她想晚点再说","declined":"她这次不来","walking":"已接受 · 正在赶来",
	"arrived":"她已到达","stopped":"行程中断","expired":"邀请已过期","withdrawn":"已撤回","closed":"已收起","changed":"地点已变化"}
var home
var store := preload("lounge_store.gd").new()
var ready := false
var doc := {"state":"closed","rev":0}
var draft := {}
var error := ""
var next_check := 0
var travel_deadline := 0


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


func permitted() -> bool:
	return (ready and home.company._permitted() and not home.privacy_veil.active
		and not home.autonomy.is_paused and not home.doorstep.active() and home._house.active)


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
	return true


func select_at(point: Vector2) -> bool:
	if not ready or not home.life_sidebar.visible or not home._can_move_camera() or not home._house.active: return false
	if pending() or doc.state=="walking" or home.character.hit_character(point): return false
	var cam: Camera3D=home._camera
	var ray:=cam.project_ray_normal(point)
	var start:=cam.project_ray_origin(point)
	var rid: String=home._house.floor_at(start,ray)
	if rid.is_empty(): return false
	var at: Vector3=Plane(Vector3.UP,0).intersects_ray(start+home._house.origin,ray)-home._house.neighbors.origins[rid]
	var layout: Dictionary=home._house.neighbors.layouts[rid]
	var target:={"room":rid,"cell":[floori(at.x),floori(at.z)],"layout":layout.get("layout_version",0)}
	if not valid(target):
		draft={}
		return false
	error=""
	draft=target
	return true


func act(op: String, rev: int) -> void:
	if not ready or rev!=doc.rev: return
	home.company.sync_mode()
	if op=="cancel": draft={}; error=""
	elif op=="send" and not draft.is_empty() and not pending() and doc.state!="walking":
		if not valid(draft): error="位置变了，请重新选择"
		elif home.company.mode=="dnd": error="勿扰中，暂不发送"
		else: _save("waiting",{"until":int(Time.get_unix_time_from_system())+1800},true)
	elif op=="withdraw" and pending(): _save("withdrawn")
	elif op=="close" and not pending() and doc.state!="walking": _save("closed")


func tick(force:=false) -> void:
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
	return {"rev":doc.rev,"room":doc.room,"cell":doc.cell.duplicate(),"state":doc.state}


func answer(order: Dictionary, decision: String) -> bool:
	if not ready or decision.is_empty() or doc.rev!=order.get("rev"): return false
	var op=order.get("op")
	if doc.state=="walking":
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
