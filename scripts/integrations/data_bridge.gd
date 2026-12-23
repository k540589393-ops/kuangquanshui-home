class_name DataBridge
extends Node

## Manages room_layout.json hot-reloading, daily snapshots for Time Rewind,
## and integration status/hooks for Mac, NAS, and Mem0 (hosted on NAS).

signal layout_hot_reloaded(new_layout: Dictionary)
signal integrations_updated(status: Dictionary)

const ChildProcess := preload("res://scripts/integrations/child_process.gd")
const ROOM_LAYOUT_PATH := "res://data/room_layout.json"
var active_layout_path := ROOM_LAYOUT_PATH
const INTEGRATIONS_PATH := "res://data/integrations.json"
const WISHES_PATH := "res://data/wishes.json"
const SNAPSHOTS_DIR := "res://data/snapshots"

var integrations_config: Dictionary = {}
var status_summary: Dictionary = {
	"mac": { "connected": true, "detail": "本机 Mac 已就绪", "art_count": 0, "reading_count": 0 },
	"mem0": { "connected": false, "detail": "待接入 NAS Mem0", "memories": [] },
	"nas": { "connected": false, "detail": "待挂载 NAS 目录", "archive_count": 0 },
}

var _last_layout_mtime: int = 0
var _last_layout_hash: String = ""
var _hot_reload_timer: float = 0.0
const PLAN_PATH := "res://data/.life_plan.json"
var life_choices: Array = []
var _last_plan := 0.0
var _next_sync := 0.0
var _sync_interval := 300.0
var _scheduled := false
var studio_drives_actions := false
var _next_perception := 0.0
var _last_perception_wakeup_id := ""
var _last_wakeup_ts := 0.0


func _ready() -> void:
	var brain := _read_json("res://data/brain_config.json")
	_sync_interval = maxf(float(brain.get("heartbeat_interval_seconds", 300)), 60.0)
	_scheduled = brain.get("provider") == "persona" and bool(brain.get("enabled", false))
	studio_drives_actions = _scheduled and bool(brain.get("studio_enabled", true))
	load_integrations_config()
	_last_layout_mtime = _get_file_mtime(active_layout_path)
	_last_layout_hash = _get_file_sha256(active_layout_path)
	refresh_integrations()


func _process(delta: float) -> void:
	var interval: float = float(integrations_config.get("mac", {}).get("hot_reload_room_seconds", 2.0))
	_hot_reload_timer += delta
	if _hot_reload_timer >= maxf(interval, 0.5):
		_hot_reload_timer = 0.0
		var mtime := _get_file_mtime(active_layout_path)
		var fhash := _get_file_sha256(active_layout_path)
		if (mtime > 0 and mtime != _last_layout_mtime) or (not fhash.is_empty() and fhash != _last_layout_hash):
			_last_layout_mtime = mtime
			_last_layout_hash = fhash
			var updated := load_room_layout()
			if not updated.is_empty():
				layout_hot_reloaded.emit(updated)


func mark_layout_synced() -> void:
	_last_layout_mtime = _get_file_mtime(active_layout_path)
	_last_layout_hash = _get_file_sha256(active_layout_path)


func _get_file_sha256(res_path: String) -> String:
	var abs_path := ProjectSettings.globalize_path(res_path)
	if FileAccess.file_exists(abs_path):
		return FileAccess.get_sha256(abs_path)
	return ""


func load_room_layout() -> Dictionary:
	return _read_json(active_layout_path)


func save_room_layout(layout: Dictionary) -> bool:
	var tmp := active_layout_path + ".tmp"
	if not _write_json(tmp, layout):
		return false
	var saved := _read_json(tmp)
	if saved.is_empty() or saved != JSON.parse_string(JSON.stringify(layout)):
		return false
	if DirAccess.rename_absolute(ProjectSettings.globalize_path(tmp), ProjectSettings.globalize_path(active_layout_path)) != OK:
		return false
	# Keep the live copy in the same JSON numeric representation as the watcher.
	layout.assign(saved)
	mark_layout_synced()
	return true


func load_wishes() -> Dictionary:
	var d := _read_json(WISHES_PATH)
	if not d.has("wishes") or not (d["wishes"] is Array):
		d = { "schema_version": 1, "owner": "矿泉水", "wishes": [] }
	return d


func save_wishes(wishes_doc: Dictionary) -> bool:
	var temp := WISHES_PATH + ".tmp"
	if not _write_json(temp, wishes_doc) or _read_json(temp).get("wishes") != wishes_doc.get("wishes"):
		return false
	return DirAccess.rename_absolute(ProjectSettings.globalize_path(temp), ProjectSettings.globalize_path(WISHES_PATH)) == OK


func append_experience(entry: Dictionary) -> bool:
	# Local short-term grounded fact recording is decoupled from remote NAS write_home.
	# Turning off mem0.write_home only stops remote NAS archival, not local factual continuity.
	if bool(integrations_config.get("local_experience_disabled", false)):
		return false
	if bool(entry.get("is_test", false)) or bool(entry.get("test", false)):
		return false
	var item_key := str(entry.get("item", "")).strip_edges()
	var obj_id := str(entry.get("object_id", "")).strip_edges()
	if item_key.is_empty() and obj_id.is_empty():
		return false
	if item_key.length() > 64 or obj_id.length() > 64:
		return false
	var date_src := str(entry.get("ended", entry.get("started", ""))).strip_edges()
	if date_src.length() < 10:
		date_src = Time.get_date_string_from_system()
	var root := ProjectSettings.globalize_path("res://data/.home_life")
	if DirAccess.make_dir_recursive_absolute(root) != OK:
		push_warning("无法创建生活记录目录")
		return false
	var path := root + "/" + date_src.left(10) + ".jsonl"
	var f := FileAccess.open(path, FileAccess.READ_WRITE if FileAccess.file_exists(path) else FileAccess.WRITE)
	if f == null:
		push_warning("无法追加生活记录")
		return false
	f.seek_end()
	f.store_line(JSON.stringify(entry))
	f.flush()
	var ok := f.get_error() == OK
	f.close()
	return ok


func get_active_wishes() -> Array:
	var doc := load_wishes()
	var active: Array = []
	for w in doc.get("wishes", []):
		if w is Dictionary and str(w.get("status", "active")) == "active":
			active.append(w)
	return active


func load_integrations_config() -> void:
	integrations_config = _read_json(INTEGRATIONS_PATH)


func list_snapshots() -> Array[Dictionary]:
	var result: Array[Dictionary] = []
	var abs_dir := ProjectSettings.globalize_path(SNAPSHOTS_DIR)
	var dir := DirAccess.open(abs_dir)
	if dir == null:
		return result
	var files: Array[String] = []
	dir.list_dir_begin()
	var fname := dir.get_next()
	while fname != "":
		if not dir.current_is_dir() and fname.ends_with(".json"):
			files.append(fname)
		fname = dir.get_next()
	dir.list_dir_end()
	files.sort()

	for f in files:
		var path := SNAPSHOTS_DIR + "/" + f
		var data := _read_json(path)
		if not data.is_empty():
			data["_file"] = f
			result.append(data)
	return result


func save_today_snapshot(layout: Dictionary) -> String:
	var dt := Time.get_datetime_dict_from_system()
	var date_str := "%04d-%02d-%02d" % [int(dt["year"]), int(dt["month"]), int(dt["day"])]
	var snap := layout.duplicate(true)
	snap["date"] = date_str
	if not snap.has("diary_summary"):
		snap["diary_summary"] = "手动保存于 %02d:%02d 的房间状态快照。" % [int(dt["hour"]), int(dt["minute"])]
	var target_path := SNAPSHOTS_DIR + "/" + date_str + ".json"
	_write_json(target_path, snap)
	return date_str


func refresh_integrations() -> void:
	# 1. Mac local folders
	var mac_cfg: Dictionary = integrations_config.get("mac", {})
	var resident := preload("res://scripts/integrations/workspace_location.gd").root(OS.get_environment("HOME"))
	var art_dir := _expand_home(str(mac_cfg.get("art_dir", resident.path_join("Art"))))
	var read_dir := _expand_home(str(mac_cfg.get("reading_dir", resident.path_join("Reading"))))
	var art_count := _count_files(art_dir)
	var read_count := _count_files(read_dir)
	status_summary["mac"] = {
		"connected": true,
		"detail": "本机 Mac 在线 · 画作 %d · 收藏 %d" % [art_count, read_count],
		"art_count": art_count,
		"reading_count": read_count,
		"art_dir": art_dir,
		"reading_dir": read_dir,
	}

	# 2. NAS mounted path — honestly inspect root and configured subdirectories
	var nas_cfg: Dictionary = integrations_config.get("nas", {})
	var nas_enabled := bool(nas_cfg.get("enabled", false))
	var nas_path := _expand_home(str(nas_cfg.get("mount_path", "/Volumes/NAS/kuangquanshui")))
	if nas_enabled and DirAccess.dir_exists_absolute(nas_path):
		var root_files := _list_files_brief(nas_path, 8)
		var sub_info := {}
		var sub_parts: Array[String] = []
		for key in ["saves_subdir", "photos_subdir", "archives_subdir"]:
			var sub_name := str(nas_cfg.get(key, ""))
			var sub_path := nas_path.path_join(sub_name)
			if not sub_name.is_empty() and DirAccess.dir_exists_absolute(sub_path):
				var sf := _list_files_brief(sub_path, 8)
				sub_info[sub_name] = { "exists": true, "count": sf.size(), "files": sf }
				sub_parts.append("%s:%d" % [sub_name, sf.size()])
			else:
				sub_info[sub_name] = { "exists": false, "count": 0, "files": [] }
				sub_parts.append("%s:无目录" % sub_name)
		var total_readable: int = root_files.size()
		for k in sub_info.keys():
			total_readable += int(sub_info[k]["count"])
		status_summary["nas"] = {
			"connected": true,
			"detail": "NAS 已挂载 · 根目录 %d 个文件（%s）" % [root_files.size(), " / ".join(sub_parts)],
			"archive_count": total_readable,
			"root_files": root_files,
			"subdirs": sub_info,
			"mount_path": nas_path,
		}
	else:
		status_summary["nas"] = {
			"connected": false,
			"detail": "NAS 未挂载或未启用",
			"archive_count": 0,
			"root_files": [],
			"subdirs": {},
			"mount_path": nas_path,
		}

	_set_mem0_fallback("等待同步日记" if integrations_config.get("mem0", {}).get("enabled", false) else "Mem0 已关闭")
	integrations_updated.emit(status_summary)


func tick_life(paused: bool) -> void:
	if not _scheduled or paused:
		return
	var now := Time.get_unix_time_from_system()
	# Background non-activating perception (every 25s, never steals focus or clicks QQ)
	if DisplayServer.get_name() != "headless" and now >= _next_perception:
		_next_perception = now + 25.0
		var qq_script := ProjectSettings.globalize_path("res://brain/qq_bridge.py")
		if FileAccess.file_exists(qq_script):
			ChildProcess.launch(get_tree(), "/usr/bin/python3", PackedStringArray(["-B", qq_script, "--perceive"]))
		# If a brand-new pending perception event arrived, give her an earlier thinking opportunity (rate-limited >= 35s)
		var ev_doc := _read_json("res://data/perception_events.json")
		var evs: Array = ev_doc.get("events", []) if ev_doc.get("events") is Array else []
		for ev in evs:
			if ev is Dictionary and str(ev.get("status", "")) == "pending":
				var eid := str(ev.get("event_id", ""))
				if not eid.is_empty() and eid != _last_perception_wakeup_id and (now - _last_wakeup_ts) >= 35.0:
					_last_perception_wakeup_id = eid
					_last_wakeup_ts = now
					_next_sync = minf(_next_sync, now)
				break
	if now >= _next_sync:
		_next_sync = now + _sync_interval
		var engine := ProjectSettings.globalize_path("res://brain/life_engine.py")
		ChildProcess.launch(get_tree(), "/usr/bin/python3", PackedStringArray([engine, "--once", "--automatic"]))
	var packet := _read_json(PLAN_PATH)
	var created := float(packet.get("created", 0))
	if now - _last_plan > _sync_interval + 40.0 and _last_plan > 0 and status_summary["mem0"]["connected"]:
		_set_mem0_fallback("日记同步过期，暂按房间愿望活动")
		integrations_updated.emit(status_summary)
	if int(packet.get("pid", -1)) != OS.get_process_id() or created <= _last_plan or now-created > _sync_interval+40.0:
		return
	_last_plan = created
	status_summary["home_life"] = packet.get("home_life", {})
	var scoped_mem: Dictionary = packet.get("scoped_memories", {}) if packet.get("scoped_memories") is Dictionary else {}
	var mem_status := str(packet.get("status", "unknown"))
	if packet.get("status") != "online":
		var detail := "未取到近期日记，暂按房间愿望活动"
		if mem_status == "disabled":
			detail = "Mem0 已关闭"
		elif mem_status.begins_with("unavailable:"):
			detail = "NAS Mem0 暂不可达（" + mem_status + "）"
		_set_mem0_fallback(detail)
		life_choices = packet.get("choices", []).duplicate(true)
		status_summary["mem0"]["status"] = str(scoped_mem.get("status", mem_status)) if not scoped_mem.is_empty() else mem_status
		status_summary["mem0"]["scoped_memories"] = scoped_mem
		status_summary["mem0"]["synced_at"] = created
	else:
		var summaries: Array[String] = []
		var mem_rows: Array = packet.get("memories", []) if packet.get("memories") is Array else []
		for row in mem_rows:
			var tags := "、".join(row["topics"])
			summaries.append(str(row["day"]) + " · " + (tags if not tags.is_empty() else "日记"))
		life_choices = packet.get("choices", []).duplicate(true)
		status_summary["mem0"] = {
			"connected": true, "status": str(scoped_mem.get("status", mem_status)) if not scoped_mem.is_empty() else mem_status,
			"detail": "NAS Mem0 · %d 天日记（主题摘要）" % summaries.size(),
			"memories": summaries, "scoped_memories": scoped_mem,
			"synced_at": created, "mode": packet.get("mode"),
			"model": packet.get("model"), "intentions": mem_rows[0].get("goals", []) if not mem_rows.is_empty() else [],
		}
	integrations_updated.emit(status_summary)


func _set_mem0_fallback(detail: String) -> void:
	life_choices.clear()
	status_summary["mem0"] = {
		"connected": false,
		"detail": detail,
		"memories": [],
	}


func get_binding_info_text(binding: String) -> String:
	match binding:
		"mac", "mac_art", "mac_reading":
			var m: Dictionary = status_summary["mac"]
			return "数据源：本机 Mac\n状态：%s\n画作目录：%s\n阅读目录：%s" % [
				str(m.get("detail", "")),
				str(m.get("art_dir", "")),
				str(m.get("reading_dir", "")),
			]
		"mem0", "mem0_sleep":
			var mem: Dictionary = status_summary["mem0"]
			var lines: Array = mem.get("memories", [])
			var preview := ""
			for i in range(mini(lines.size(), 3)):
				preview += "\n• " + str(lines[i])
			var life: Dictionary = status_summary.get("home_life", {})
			if not life.get("last_saved", "").is_empty():
				preview += "\n生活小结已存 " + str(life["last_saved"]).replace("T", " ")
			if not life.get("wish", "").is_empty():
				preview += "\n新愿望：" + str(life["wish"])
			return "数据源：NAS · Mem0\n状态：%s\n近期记忆：%s" % [str(mem.get("detail", "")), preview]
		"nas", "nas_photos", "nas_saves":
			var n: Dictionary = status_summary["nas"]
			return "数据源：NAS 收藏室\n状态：%s\n挂载路径：%s" % [
				str(n.get("detail", "")),
				str(n.get("mount_path", "")),
			]
		"world":
			var dt := Time.get_datetime_dict_from_system()
			return "数据源：本机真实时钟与天气意象\n当前时间：%02d:%02d\n窗外景色随一天中的时段自动变化。" % [
				int(dt["hour"]), int(dt["minute"])
			]
		_:
			return "数据源：房间自由装饰（矿泉水可通过编辑 room_layout.json 随时增删改造）"


func _expand_home(path: String) -> String:
	if path.begins_with("~/"):
		var home := OS.get_environment("HOME")
		if not home.is_empty():
			return home + path.substr(1)
	return path


func _list_files_brief(abs_dir: String, limit: int = 8) -> Array[String]:
	var out: Array[String] = []
	if not DirAccess.dir_exists_absolute(abs_dir):
		return out
	var dir := DirAccess.open(abs_dir)
	if dir == null:
		return out
	dir.list_dir_begin()
	var fname := dir.get_next()
	while fname != "":
		if not dir.current_is_dir() and not fname.begins_with(".") and not fname.begins_with("#"):
			out.append(fname)
			if out.size() >= limit:
				break
		fname = dir.get_next()
	dir.list_dir_end()
	out.sort()
	return out


func _count_files(abs_dir: String) -> int:
	if not DirAccess.dir_exists_absolute(abs_dir):
		return 0
	var dir := DirAccess.open(abs_dir)
	if dir == null:
		return 0
	var count := 0
	dir.list_dir_begin()
	var fname := dir.get_next()
	while fname != "":
		if not dir.current_is_dir() and not fname.begins_with("."):
			count += 1
		fname = dir.get_next()
	dir.list_dir_end()
	return count


func _get_file_mtime(res_path: String) -> int:
	var abs_path := ProjectSettings.globalize_path(res_path)
	if FileAccess.file_exists(abs_path):
		return int(FileAccess.get_modified_time(abs_path))
	return 0


func _read_json(res_path: String) -> Dictionary:
	var abs_path := ProjectSettings.globalize_path(res_path)
	if not FileAccess.file_exists(abs_path):
		return {}
	var f := FileAccess.open(abs_path, FileAccess.READ)
	if f == null:
		return {}
	var text := f.get_as_text()
	f.close()
	var parsed = JSON.parse_string(text)
	if parsed is Dictionary:
		return parsed
	return {}


func _write_json(res_path: String, data: Dictionary) -> bool:
	var abs_path := ProjectSettings.globalize_path(res_path)
	var f := FileAccess.open(abs_path, FileAccess.WRITE)
	if f == null:
		return false
	f.store_string(JSON.stringify(data, "  "))
	f.close()
	return true
