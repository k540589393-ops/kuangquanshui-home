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
var _write_failed:=false
var _disk_closed:=false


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


# Both JSON snapshots are small. Recheck their content even if the filesystem
# timestamp has not advanced since the last toggle.
static func _snapshot(path:String) -> Dictionary:
	var root:=DirAccess.open("res://")
	if root==null or root.is_link("data"): return {"privacy_veil":true}
	if not FileAccess.file_exists(path): return {}
	if root.change_dir("data")!=OK or root.is_link(path.get_file()): return {"privacy_veil":true}
	var stream:=FileAccess.open(path,FileAccess.READ)
	var parser:=JSON.new()
	if (stream==null or stream.get_length()>262144 or parser.parse(stream.get_as_text())!=OK
			or not parser.data is Dictionary):
		return {"privacy_veil":true}
	var data:Dictionary=parser.data
	if path==VEIL_FILE and not data.has("privacy_veil"): return {"privacy_veil":true}
	if data.has("privacy_veil") and not data.privacy_veil is bool: return {"privacy_veil":true}
	for key in ["veil_epoch","event_seq"]:
		var value=data.get(key,0)
		if typeof(value) not in [TYPE_INT,TYPE_FLOAT] or value<0 or value>9007199254740990 or value!=floor(value):
			return {"privacy_veil":true}
	return data


static func read_feed() -> Dictionary:
	var gate:=_snapshot(VEIL_FILE)
	if gate.get("privacy_veil",false): return {"privacy_veil":true}
	var feed:=_snapshot(LIVE_FEED)
	if not feed.is_empty() and int(feed.get("veil_epoch",0))<int(gate.get("veil_epoch",0)):
		return {"privacy_veil":true}
	return feed


func _read_veil_flag_fail_closed() -> bool:
	return read_feed().get("privacy_veil",false)


func _atomic_write_json(res_path: String, data: Dictionary) -> bool:
	var abs_path := ProjectSettings.globalize_path(res_path)
	var tmp_path := abs_path + ".tmp." + str(OS.get_process_id())
	var f := FileAccess.open(tmp_path, FileAccess.WRITE)
	if f == null: return false
	f.store_string(JSON.stringify(data, "  "))
	f.flush()
	var ok:=f.get_error()==OK
	f.close()
	if ok and DirAccess.rename_absolute(tmp_path,abs_path)==OK: return true
	DirAccess.remove_absolute(tmp_path)
	return false


func _persist_veil_state(flag: bool) -> bool:
	var root:=DirAccess.open("res://")
	if root==null or root.is_link("data") or root.change_dir("data")!=OK: return false
	if root.is_link(VEIL_FILE.get_file()) or root.is_link(LIVE_FEED.get_file()): return false
	var now_str:=Time.get_datetime_string_from_system(false,false)
	var prev:=_snapshot(LIVE_FEED)
	var gate:=_snapshot(VEIL_FILE)
	var epoch:=1+maxi(int(prev.get("veil_epoch",0)),int(gate.get("veil_epoch",0)))
	# Replace the entire card instead of carrying arbitrary fields across
	# a privacy boundary. Keep the gate closed until the blank feed exists.
	var header:={"privacy_veil":flag,"veil_epoch":epoch,"updated_at":now_str}
	var feed:=header.duplicate()
	feed.merge({"schema_version":5,"event_seq":int(prev.get("event_seq",0))+1,
		"phase":"veiled" if flag else "idle","danmaku_slot_reserved":true})
	for key in ["expires_at","mind_expires_at","tool_expires_at","action","active_run_id",
			"tool_run_id","decision_id","tool_decision_id","mind_decision_id","execution_status",
			"status_label","last_receipt","version_tag","public_quote"]:
		feed[key]=""
	for key in ["process_card","preview_card","project_card","mind_card"]:
		feed[key]={}
	if flag:
		var closed:=_atomic_write_json(VEIL_FILE,header)
		return _atomic_write_json(LIVE_FEED,feed) and closed
	return _atomic_write_json(LIVE_FEED,feed) and _atomic_write_json(VEIL_FILE,header)


func set_active(flag: bool, persist: bool = true) -> void:
	if persist:
		_write_failed=not _persist_veil_state(flag)
		_disk_closed=flag or _write_failed
	active=flag or _write_failed
	visible=active
	if _audience_panel!=null: _audience_panel.sync_veil_from_overlay(active)
	queue_redraw()


func _sync_from_disk() -> void:
	var closed:=_write_failed or _read_veil_flag_fail_closed()
	if closed!=_disk_closed or (closed and not active):
		_disk_closed=closed
		set_active(closed,false)
	else:
		visible=active
		if _audience_panel!=null and _audience_panel.privacy_veil!=active:
			_audience_panel.sync_veil_from_overlay(active)


func _process(delta: float) -> void:
	size=get_viewport_rect().size
	position=Vector2.ZERO
	_poll-=delta
	if _poll>0.: return
	_poll=.5
	_sync_from_disk()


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
