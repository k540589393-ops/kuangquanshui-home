extends RefCounted

## The actual meal and its completion proof share one atomic kitchen write.
## No policy changes, self-reports, dialogue or private recipe text are copied.
static func append(state: Dictionary, root: String, event: Dictionary, amount: int) -> void:
	if (event.is_empty() or event.get("source") != "autonomous_studio"
			or event.get("test") == true or event.get("is_test") == true
			or event.get("requested") != "eat" or event.get("actual") != "eat"
			or event.get("contact") != true or event.get("reached_target") != true
			or event.get("item") != "dining_table" or str(event.get("room_id","")).is_empty()
			or event.get("target") != event.get("landed") or amount not in [10, 20, 40]):
		return
	var folder := DirAccess.open(root)
	if folder == null or folder.is_link(".needs") or folder.change_dir(".needs") != OK or folder.is_link("state.json"):
		return
	var f := FileAccess.open(root.path_join(".needs/state.json"), FileAccess.READ)
	if f == null or f.get_length() > 1024 * 1024:
		return
	var account = JSON.parse_string(f.get_as_text())
	if (not account is Dictionary or not account.get("pending") is Dictionary
			or not account.get("isolated") is bool or not account.get("enabled") is Array
			or event.get("isolated", account.isolated) != account.isolated
			or "satiety" not in account.enabled):
		return
	var match_info = account.pending.get(event.get("decision_id"))
	if (not match_info is Dictionary or match_info.get("meal_managed") != true
			or match_info.get("room_id",event.room_id)!=event.room_id
			or not match_info.get("since") is String):
		return
	var fact := {"isolated":account.isolated, "pending_since":match_info.since,
			"status":"completed", "outcome":"reached", "meal_satiety":amount}
	for key in ["event_id","decision_id","source","room_id","object_id","item","requested","actual",
			"started","ended","target","landed","reached_target","contact"]:
		if not event.has(key):
			return
		fact[key] = event[key]
	var row := JSON.stringify(fact)
	var outbox: Array = state.get("meal_outbox", [])
	outbox.append({"row":row, "sha256":row.sha256_text()})
	state.meal_outbox = outbox.slice(-64)
