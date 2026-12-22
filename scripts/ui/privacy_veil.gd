extends Control
## Independent top-layer (CanvasLayer 100) 100%-opaque Privacy Veil.
## Completely decoupled from audience_panel.enabled, HUD visibility, and --audience mode.
## Fail-closed: corrupted veil/feed JSON or persistent privacy_veil=true immediately engages opaque veil on frame 0.

const VEIL_FILE := "res://data/audience_veil.json"
const LIVE_FEED := "res://data/audience_live.json"
const OPAQUE_BG := Color(0.902, 0.949, 0.941, 1.0) # Strict alpha=1.0 (zero bleed-through!)
const INK := Color("#183d49")
const MUTED := Color("#5b7d85")

var active := false
var _audience_panel = null
var _box := StyleBoxFlat.new()
var _font := SystemFont.new()
var _bold := SystemFont.new()
var _poll := 0.0
var _veil_stamp := -1
var _feed_stamp := -1


func setup(audience_panel) -> void:
	_audience_panel = audience_panel
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	set_anchors_preset(Control.PRESET_FULL_RECT)
	_font.font_names = PackedStringArray(["PingFang SC", "Noto Sans CJK SC"])
	_bold.font_names = _font.font_names
	_bold.font_weight = 650
	_box.bg_color = Color(0.965, 0.988, 0.984, 1.0)
	_box.border_color = Color(0.749, 0.886, 0.859, 1.0)
	_box.set_border_width_all(2)
	_box.set_corner_radius_all(24)
	# Sync immediately before first rendered frame (zero startup flash!)
	_sync_from_disk()


func _read_veil_flag_fail_closed() -> bool:
	if FileAccess.file_exists(VEIL_FILE):
		var parsed = JSON.parse_string(FileAccess.get_file_as_string(VEIL_FILE))
		if not (parsed is Dictionary) or not parsed.has("privacy_veil") or typeof(parsed.get("privacy_veil")) != TYPE_BOOL:
			return true # Missing/non-bool/corrupted -> fail closed!
		if parsed.get("privacy_veil") == true:
			return true
	if FileAccess.file_exists(LIVE_FEED):
		var fp = JSON.parse_string(FileAccess.get_file_as_string(LIVE_FEED))
		if not (fp is Dictionary):
			return true # Corrupted JSON -> fail closed!
		if fp.has("privacy_veil") and typeof(fp.get("privacy_veil")) != TYPE_BOOL:
			return true # Non-bool string "true"/"false" -> fail closed!
		if fp.get("privacy_veil") == true:
			return true
	return false


func _atomic_write_json(res_path: String, data: Dictionary) -> void:
	var abs_path := ProjectSettings.globalize_path(res_path)
	var tmp_path := abs_path + ".tmp." + str(OS.get_process_id())
	var f := FileAccess.open(tmp_path, FileAccess.WRITE)
	if f != null:
		f.store_string(JSON.stringify(data, "  "))
		f.close()
		DirAccess.rename_absolute(tmp_path, abs_path)


func _persist_veil_state(flag: bool) -> void:
	var now_str := Time.get_datetime_string_from_system(false, false)
	var prev_epoch := 0
	if FileAccess.file_exists(VEIL_FILE):
		var vp = JSON.parse_string(FileAccess.get_file_as_string(VEIL_FILE))
		if vp is Dictionary:
			prev_epoch = maxi(prev_epoch, int(vp.get("veil_epoch", 0)))
	var feed: Dictionary = {}
	if FileAccess.file_exists(LIVE_FEED):
		var parsed = JSON.parse_string(FileAccess.get_file_as_string(LIVE_FEED))
		if parsed is Dictionary:
			feed = parsed
			prev_epoch = maxi(prev_epoch, int(feed.get("veil_epoch", 0)))
	var new_epoch := prev_epoch + 1
	_atomic_write_json(VEIL_FILE, {"privacy_veil": flag, "veil_epoch": new_epoch, "updated_at": now_str})
	# Increment veil_epoch & wipe active_run_id/last_receipt/execution_status/cards so in-flight & old tasks NEVER replay!
	feed["schema_version"] = 4
	feed["event_seq"] = int(feed.get("event_seq", 0)) + 1
	feed["veil_epoch"] = new_epoch
	feed["privacy_veil"] = flag
	feed["updated_at"] = now_str
	feed["expires_at"] = ""
	feed["phase"] = "veiled" if flag else "idle"
	feed["active_run_id"] = ""
	feed["tool_run_id"] = ""
	feed["execution_status"] = ""
	feed["status_label"] = ""
	feed["last_receipt"] = ""
	feed["version_tag"] = ""
	feed["process_card"] = {}
	feed["preview_card"] = {}
	feed["project_card"] = {}
	feed["public_quote"] = ""
	_atomic_write_json(LIVE_FEED, feed)
	_veil_stamp = FileAccess.get_modified_time(VEIL_FILE) if FileAccess.file_exists(VEIL_FILE) else 0
	_feed_stamp = FileAccess.get_modified_time(LIVE_FEED) if FileAccess.file_exists(LIVE_FEED) else 0


func set_active(flag: bool, persist: bool = true) -> void:
	active = flag
	visible = active
	if _audience_panel != null:
		_audience_panel.sync_veil_from_overlay(active)
	if persist:
		_persist_veil_state(active)
	queue_redraw()


func _sync_from_disk() -> void:
	_veil_stamp = FileAccess.get_modified_time(VEIL_FILE) if FileAccess.file_exists(VEIL_FILE) else 0
	_feed_stamp = FileAccess.get_modified_time(LIVE_FEED) if FileAccess.file_exists(LIVE_FEED) else 0
	var disk_flag := _read_veil_flag_fail_closed()
	if disk_flag != active:
		set_active(disk_flag, false)
	else:
		visible = active
		if _audience_panel != null:
			_audience_panel.sync_veil_from_overlay(active)


func _process(delta: float) -> void:
	size = get_viewport_rect().size
	position = Vector2.ZERO
	_poll -= delta
	if _poll > 0.0:
		return
	_poll = 0.5
	var vs := FileAccess.get_modified_time(VEIL_FILE) if FileAccess.file_exists(VEIL_FILE) else 0
	var fs := FileAccess.get_modified_time(LIVE_FEED) if FileAccess.file_exists(LIVE_FEED) else 0
	if vs != _veil_stamp or fs != _feed_stamp:
		_sync_from_disk()
	if active:
		visible = true
		queue_redraw()


func _draw() -> void:
	if not active:
		return
	var screen := size
	if screen.x <= 0 or screen.y <= 0:
		screen = get_viewport_rect().size
	# 100% OPAQUE background (alpha = 1.0) — completely hides room, HUD, and all layers!
	draw_rect(Rect2(Vector2.ZERO, screen), OPAQUE_BG)
	var sc := clampf(minf(screen.x / 1280.0, screen.y / 800.0), 0.65, 1.5)
	var vw := roundf(420.0 * sc)
	var vh := roundf(128.0 * sc)
	var vr := Rect2((screen.x - vw) * 0.5, (screen.y - vh) * 0.5, vw, vh)
	draw_style_box(_box, vr)
	draw_string(_bold, (vr.position + Vector2(36.0 * sc, 54.0 * sc)).round(), "🛡️ 隐私保护遮挡中", HORIZONTAL_ALIGNMENT_LEFT, -1, maxi(14, roundi(24.0 * sc)), INK)
	draw_string(_font, (vr.position + Vector2(36.0 * sc, 92.0 * sc)).round(), "当前观众画面已暂停展示 · 稍后回来", HORIZONTAL_ALIGNMENT_LEFT, -1, maxi(11, roundi(15.0 * sc)), MUTED)
