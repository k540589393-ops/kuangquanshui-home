extends RefCounted

## An owner starts a finite session. The resident can opt in on an ordinary
## turn. Only observed time with both present is counted, never time offline.
const Store := preload("lounge_store.gd")
const PATH := "res://data/.company/session.json"
const PRESENCE := "res://data/owner_presence.json"
const MODES := {"available":"有空","busy":"忙碌","dnd":"勿扰","work":"工作","study":"学习","rest":"休息","bedtime":"准备睡觉"}
const LABELS := {"empty":"还没有邀请","waiting":"已邀请，等她自己决定","joined":"正在安静共处",
		"declined":"她这次没有加入","left":"她已离开","ended":"你已结束","expired":"本次时间已到","interrupted":"上次共处已中断"}
var cards := preload("postcards.gd").new()
var _home
var _store := Store.new()
var _doc := {"state":"empty","rev":0,"duration":0,"table":0,"sofa":0}
var ready := false
var mode := "available"
var _previous := 0
var _last_wall := 0
var _participating := false
var _place := ""
var _checkpoint := 0
var _poll := 0
var _notice := 0


static func read_presence() -> Dictionary:
	if not FileAccess.file_exists(PRESENCE):
		return {"mode":"available"}
	var directory := DirAccess.open("res://data")
	if directory!=null and not directory.is_link("owner_presence.json"):
		var file := FileAccess.open(PRESENCE,FileAccess.READ)
		if file!=null and file.get_length()<4096:
			var parser := JSON.new()
			if parser.parse(file.get_as_text())==OK and parser.data is Dictionary and MODES.has(parser.data.get("mode")):
				return {"mode":parser.data.mode,"updated_at":str(parser.data.get("updated_at","")).left(19)}
	return {"mode":"dnd"}


static func write_presence(value: String) -> Dictionary:
	if not MODES.has(value):
		return {"ok":false,"_status":400,"error":"invalid_presence"}
	var folder := DirAccess.open("res://data")
	if folder==null or folder.is_link("owner_presence.json"):
		return {"ok":false,"error":"presence_unavailable"}
	var payload := {"mode":value,"updated_at":Time.get_datetime_string_from_system()}
	var path := ProjectSettings.globalize_path(PRESENCE)
	var tmp := path+"."+Crypto.new().generate_random_bytes(8).hex_encode()
	var f := FileAccess.open(tmp,FileAccess.WRITE)
	if f==null:
		return {"ok":false,"error":"presence_write_failed"}
	var ok := OS.get_name() not in ["macOS","Linux"] or FileAccess.set_unix_permissions(tmp,384)==OK
	if ok:
		f.store_string(JSON.stringify(payload))
		f.flush()
		ok = f.get_error()==OK
	f.close()
	if not ok or DirAccess.rename_absolute(tmp,path)!=OK:
		DirAccess.remove_absolute(tmp)
		return {"ok":false,"error":"presence_write_failed"}
	return {"ok":true,"owner_presence":payload}


func setup(home) -> void:
	_home = home
	cards.setup()
	sync_mode()
	var saved = _store.load_state(PATH)
	if not saved is Dictionary:
		return
	if not saved.is_empty():
		if saved.get("version")!=1 or not LABELS.has(saved.get("state")) or not saved.get("id") is String:
			return
		for field in ["rev","duration","table","sofa","until"]:
			if not saved.get(field) is float or saved[field]<0 or saved[field]!=int(saved[field]):
				return
			saved[field] = int(saved[field])
		_doc = saved
	ready = true
	if ongoing():
		_end("interrupted")


func sync_mode() -> void:
	mode = read_presence().mode
	_home.hud._presence_mode = mode
	_home.hud._update_presence_button()
	if mode!="available":
		cards.until = 0
		_notice = 0
		_home.life_bubble.silence_invitations()
		_home.art_studio.dismiss_notice()
		_home.invitation.dismiss_notice()
	if mode=="dnd" and ready and ongoing():
		_end("ended")


func ongoing() -> bool:
	return _doc.state in ["waiting","joined"]


func _permitted(redirect:=false) -> bool:
	var awake:bool=_home.character._current_pose!="sleep"
	return ready and mode!="dnd" and _home.art_studio._allowed() and (awake or (redirect and _home.spot.furniture.owns(_home.character)))


func _commit(next: Dictionary) -> bool:
	next.rev = _doc.rev+1
	if not _store.save(next):
		ready = false
		_notice = 0
		return false
	_doc = next
	_previous = 0
	_notice = 0
	_participating = false
	return true


func _end(state: String, decision := "") -> bool:
	var next := _doc.duplicate()
	next.state = state
	next.finished = Time.get_datetime_string_from_system()
	next.decision = decision
	return _commit(next)


func guest(rev: int, minutes: int) -> bool:
	sync_mode()
	if not ready or rev!=_doc.rev or not (_home._can_use_kitchen() or _home._can_view_need_panel(true)):
		return false
	if minutes==0:
		return ongoing() and _end("ended")
	if ongoing() or mode=="dnd" or minutes not in [30,60,120]:
		return false
	return _commit({"version":1,"id":Crypto.new().generate_random_bytes(16).hex_encode(),
			"state":"waiting","duration":0,"sofa":0,"table":0,"started":Time.get_datetime_string_from_system(),
			"until":int(Time.get_unix_time_from_system())+60*minutes})


func view() -> Dictionary:
	var out := {"ready":ready,"rev":_doc.rev,"mode":mode,"state":_doc.state,
			"seconds":floori(_doc.duration/1000.0),"table":floori(_doc.table/1000.0),"sofa":floori(_doc.sofa/1000.0)}
	if ongoing():
		out.remaining = maxi(0,_doc.until-int(Time.get_unix_time_from_system()))
	return out


func context() -> Dictionary:
	if not ongoing() or not _permitted() or not _store.current() or _doc.until<=Time.get_unix_time_from_system():
		return {}
	return {"id":_doc.id,"rev":_doc.rev,"state":_doc.state,"mode":mode,
			"seconds":floori(_doc.duration/1000.0),"remaining":view().remaining}


func respond(order: Dictionary, decision: String) -> bool:
	sync_mode()
	var ticket := context()
	if ticket.is_empty() or decision.is_empty() or ticket.id!=order.get("id") or ticket.rev!=order.get("rev"):
		return false
	if ticket.state=="joined":
		return order.get("op")=="leave" and _end("left",decision)
	if order.get("op")=="decline":
		return _end("declined",decision)
	if order.get("op")!="join":
		return false
	var next := _doc.duplicate()
	next.state = "joined"
	next.decision = decision
	next.joined = Time.get_datetime_string_from_system()
	if not _commit(next):
		return false
	tick()
	if mode=="available" and not _home.objects.quiet():
		_notice = Time.get_ticks_msec()+5000
	return true


func notice() -> bool:
	return _notice>Time.get_ticks_msec() and _participating and mode=="available"


func _together() -> String:
	var actor = _home.character
	if actor._is_walking or _home.autonomy.current_item_id.is_empty():
		return ""
	var item = _home.room_builder.get_item_config(_home.autonomy.current_item_id)
	var kind = item.get("type")
	if kind=="dining_table" and _home.autonomy.kitchen.ledger.together():
		return "table"
	if kind=="lounge_sofa" and _home.lounge!=null and _home.lounge.ledger.together():
		return "sofa"
	return ""


func tick() -> void:
	var ticks := Time.get_ticks_msec()
	if ticks>=_poll:
		_poll = ticks+1000
		if read_presence().mode!=mode:
			sync_mode()
	if not ready or not ongoing():
		return
	var wall := int(Time.get_unix_time_from_system())
	if wall>=_doc.until:
		_end("expired")
		return
	if _doc.state!="joined":
		return
	var present := _permitted()
	var place := _together() if present else ""
	_sample(ticks,wall,present,place)
	if ticks>=_checkpoint:
		_checkpoint = ticks+30000
		if not _store.save(_doc):
			ready = false
			_participating = false


func _sample(ticks: int, wall: int, present: bool, place: String) -> void:
	var elapsed := ticks-_previous
	if present and _participating and elapsed>0 and elapsed<=5000 and abs(wall-_last_wall)<=5:
		_doc.duration += elapsed
		if place!="" and place==_place:
			_doc[place] += elapsed
	_previous = ticks
	_last_wall = wall
	_participating = present
	_place = place


func card_context() -> Dictionary:
	return cards.context() if _permitted() and not _home.privacy_veil.active and not _home.autonomy.is_paused else {}


func card_reply(order: Dictionary, decision: String) -> bool:
	sync_mode()
	return not card_context().is_empty() and cards.reply(order,decision,mode=="available" and not _home.company_panel.visible)


func card_notice() -> Dictionary:
	if cards.until<=Time.get_ticks_msec(): return {}
	if mode!="available" or not _permitted() or _home.privacy_veil.active:
		cards.until=0
		return {}
	return {"route":"postcard","id":str(cards.doc.rev)}
