extends RefCounted

## A per-process capability for the local studio, kept out of /state, logs and model inputs.
const Ledger := preload("res://scripts/integrations/kitchen.gd")
var resident_screen
const SESSION := "res://data/.kitchen/session"
const MODES := {"fridge":"inspect_low", "kitchen_sink":"wash_food", "stove":"cook", "dining_table":"eat"}
var ledger := Ledger.new()
var lounge
var appearance
var foyer
var objects
var art_studio
var invitation
var company
var doorstep
var _key := ""


func setup(initial: Dictionary, keep_seat:=false) -> void:
	ledger.setup("res://data/.kitchen/state.json", initial, keep_seat)
	if not ledger.snapshot().get("available", false):
		return
	var path := ProjectSettings.globalize_path(SESSION)
	var folder := DirAccess.open(path.get_base_dir())
	if folder == null or folder.is_link(path.get_file()):
		return
	var token := Crypto.new().generate_random_bytes(32).hex_encode()
	var tmp := path + "." + Crypto.new().generate_random_bytes(8).hex_encode()
	var file := FileAccess.open(tmp, FileAccess.WRITE)
	if file == null:
		return
	var secure := OS.get_name() not in ["macOS", "Linux"] or FileAccess.set_unix_permissions(tmp, 384) == OK
	if secure:
		file.store_string(token)
		file.flush()
		secure = file.get_error() == OK
	file.close()
	if secure and FileAccess.get_file_as_string(tmp) == token and DirAccess.rename_absolute(tmp, path) == OK:
		_key = token
	else:
		DirAccess.remove_absolute(tmp)


func available() -> bool:
	return not _key.is_empty() and ledger.available()


func authorized(body: Dictionary) -> bool:
	return available() and body.get("kitchen_key") == _key


func request(body: Dictionary) -> Dictionary:
	if not authorized(body):
		return {"ok":false, "error":"kitchen_unavailable"}
	match body.get("op"):
		"context":
			var view: Dictionary = ledger.context()
			if resident_screen!=null: view.observation=resident_screen.context()
			if objects != null:
				view.facilities = objects.context()
			if doorstep!=null:
				var entry: Dictionary=doorstep.context()
				if not entry.is_empty(): view.desktop_entry=entry
			if company!=null:
				var gesture: Dictionary = company._home.handplay.context()
				if not gesture.is_empty(): view.handplay=gesture
				var point: Dictionary = company._home.spot.context()
				if not point.is_empty(): view.spot_invite=point
				var card: Dictionary = company.card_context()
				if not card.is_empty(): view.postcard = card
				var quiet_time: Dictionary = company.context()
				if not quiet_time.is_empty():
					view.quiet_company = quiet_time
			if invitation!=null:
				var shares: Dictionary = invitation.context()
				if not shares.is_empty():
					view.work_share = shares
			if art_studio != null:
				var request_info: Dictionary = art_studio.request_context()
				if not request_info.is_empty():
					view.art_request = request_info
				var materials: Dictionary = art_studio.context()
				if not materials.is_empty():
					view.art_studio = materials
			if foyer != null and foyer.available():
				view.foyer = foyer.summary()
				var ideas:Array=foyer.ideas()
				if not ideas.is_empty(): view.foyer.ideas=ideas
			if lounge != null and lounge.available():
				view.lounge = lounge.context()
			if appearance != null:
				var styles: Dictionary = appearance.context()
				if not styles.is_empty():
					view.appearance = styles
			if objects!=null and objects.quiet():
				view.visit={}
				for area in ["dining","lounge"]:
					var invitation:Dictionary=view.get(area,{}).get("invite",{})
					if invitation.get("author")=="guest" and invitation.get("status")=="pending":
						view[area].invite={}
			return {"ok":true, "view":view}
		"desktop_entry":
			if doorstep!=null and body.get("order") is Dictionary and body.get("decision") is String:
				return {"ok":doorstep.change(body.order,body.decision)}
			return {"ok":false}
		"handplay":
			if company!=null and body.get("order") is Dictionary and body.get("decision") is String:
				return {"ok":company._home.handplay.answer(body.order,body.decision)}
			return {"ok":false}
		"spot_invite":
			if company!=null and body.get("order") is Dictionary and body.get("decision") is String:
				return {"ok":company._home.spot.answer(body.order,body.decision)}
			return {"ok":false}
		"postcard":
			if company!=null and body.get("order") is Dictionary and body.get("decision") is String:
				return {"ok":company.card_reply(body.order,body.decision)}
			return {"ok":false}
		"quiet_company":
			if company!=null and body.get("order") is Dictionary and body.get("decision") is String:
				return {"ok":company.respond(body.order,body.decision)}
			return {"ok":false}
		"work_share":
			if invitation!=null and body.get("order") is Dictionary and body.get("decision") is String:
				return {"ok":invitation.change(body.order,body.decision)}
			return {"ok":false}
		"art_request":
			if art_studio != null and body.get("order") is Dictionary and body.get("decision") is String:
				return {"ok":art_studio.request_change(body.order,body.decision)}
			return {"ok":false}
		"observation":
			if resident_screen!=null and body.get("order") is Dictionary and body.get("decision") is String:
				return {"ok":resident_screen.change(body.order,body.decision)}
			return {"ok":false}
		"facility_check":
			if objects != null and body.get("order") is Dictionary and body.get("decision") is String and body.get("room") is String and body.get("item") is String:
				var pose: String = objects.pose(body.order.get("op"))
				return {"ok":not pose.is_empty() and not objects.test_order(body.room,body.item,body.order,body.decision,pose).is_empty()}
		"foyer_check":
			return {"ok":foyer != null and foyer.available()}
		"foyer_open":
			if foyer != null:
				return {"letter":foyer.open_letter()}
		"foyer_receive":
			if foyer != null and body.get("order") is Dictionary:
				return {"ok":foyer.receive(body.order)}
		"appearance":
			if appearance != null and body.get("order") is Dictionary:
				return appearance.respond(body.order)
		"lounge":
			if lounge != null and body.get("order") is Dictionary:
				return lounge.respond(body.order)
		"lounge_check":
			if lounge != null:
				return {"ok":lounge.check(body.get("kind"),body.get("mode"),body.get("decision_id"))}
		"prep":
			if body.get("order") is Dictionary:
				return ledger.prep_action("resident", body.order)
		"dining":
			if body.get("order") is Dictionary:
				return ledger.dining_action("resident", body.order)
		"feedback":
			if body.get("feedback") is Dictionary:
				var result: Dictionary = ledger.feedback(body.feedback)
				return {"ok":result.get("ok") == true}
		"check":
			if body.get("kind") in MODES and body.get("cooking") is Dictionary and body.get("decision_id") is String:
				return ledger.check(body.kind, body.cooking, body.decision_id)
	return {"ok":false, "error":"invalid_kitchen_request"}


func validate(body: Dictionary, kind: String, room: String) -> Dictionary:
	if (not MODES.has(kind) or not authorized(body)
			or body.get("expected_room_id") != room or body.get("decision_source") != "autonomous_studio"
			or not body.get("decision_id") is String or body.decision_id.is_empty()
			or not body.get("cooking") is Dictionary):
		return {"ok":false, "error":"invalid_kitchen_request"}
	if body.get("interaction_mode") != pose_for(kind, body.cooking):
		return {"ok":false, "error":"invalid_kitchen_request"}
	return ledger.check(kind, body.cooking, body.decision_id)


static func pose_for(kind: String, spec: Dictionary) -> String:
	if kind == "dining_table":
		if spec.get("op") == "sit":
			return "table_sit"
		if spec.get("op") in ["arrange","park_bowl","lift_bowl","carry_plate","halve_loaf"]:
			return "plate_food"
	if kind == "stove" and spec.get("op") == "split":
		return "split_food"
	return MODES.get(kind,"")
