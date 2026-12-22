extends Control
## Public read-only audience overlay.
## Default-deny: NEVER renders free text from character internal thoughts, owner chat, or raw workspace files.
## Subscribes strictly to sanitized `res://data/audience_live.json` + allowlisted `studio_history.jsonl` receipts.

const HISTORY := "res://data/studio_history.jsonl"
const LIVE_FEED := "res://data/audience_live.json"
const CARD := Vector2(296, 134)
const INK := Color("#183d49")
const TEAL := Color("#146e69")
const MUTED := Color("#5b7d85")
const PLACES := {
	"computer": ["电脑桌", "在电脑前"],
	"easel": ["画架", "在画架前创作"],
	"bookshelf": ["书架", "正在看书"],
	"window": ["窗边", "在看窗外的风景"],
	"diary": ["日记本", "正在翻日记"],
	"bed": ["床边", "在床上休息"],
	"photo_wall": ["照片墙", "在看照片"],
	"storage_box": ["储物箱", "正在翻储物箱"],
	"sunny_cat": ["小橘猫", "在陪小橘猫"],
	"souvenir_shelf": ["收藏架", "在看纪念品"],
	"giant_fish_tank": ["鱼缸", "在看小鱼"],
}
const RESULTS := {
	"read_workspace": {"tool_inspected":"翻看工具卡","read":"已查阅工作区"},
	"code_workspace": {"tool_reused":"已调用自制工具","tool_call_failed":"工具调用未通过","executed_passed": "命令运行成功", "written_untested": "文件已写入，未运行",
		"written_unverified_other_ran": "文件已写入，当前版本未验证",
		"executed_failed": "命令运行出错", "write_failed": "文件写入失败"},
	"save_reusable_tool": {"tool_restored":"恢复了工具版本","regression_failed":"用例未通过，保留原版","tool_verified_saved": "自制工具已验证入库", "draft_saved_unverified": "工具草稿未验证"},
	"write_scene_code": {"draft_collision_error": "试放时位置冲突", "collision_error": "试放时位置冲突",
		"draft_previewed": "已预览草稿", "previewed": "已预览模型", "draft_code_error": "草稿代码报错", "code_error": "代码报错"},
	"scene_draft_tool": {"preview_verified": "已独立渲染草稿模型", "placement_ok": "新位置试摆通过",
		"placement_collision": "该位置仍有冲突", "draft_abandoned": "已放弃草稿"},
	"install_project": {"installed": "作品已放进小屋"},
	"preview_world": {"preview_verified": "场景预览通过", "preview_failed": "场景预览失败"},
	"blender_model": {"blender_preview_verified": "模型预览通过", "blender_exported_preview_failed": "模型预览失败"},
	"inspect_visual": {"visual_inspected": "已查看预览图"},
	"deploy_preview": {"deployed_verified": "场景已部署并核验", "deploy_failed_rolled_back": "部署失败已自动回滚"},
	"evaluate_project": {"kept": "评估满意并保留", "undone": "已撤销改造"},
	"move_furniture": {"moved": "已调整家具位置"},
	"remove_furniture": {"removed": "已撤下物件"},
	"world_expand": {
		"world_expanded": "新空间已部署到小屋",
		"expansion_deployed": "新空间已部署到小屋",
		"expansion_previewed": "新空间预览通过",
		"entered_room": "已走入目标房间",
		"world_rolled_back": "已回滚空间扩建",
	},
}

var enabled := true
var resident_blocked:=false
var resident_cutoff:=""
var privacy_veil := false
var _life: AutonomyController
var _hud: RoomHUD
var _card := StyleBoxFlat.new()
var _badge := StyleBoxFlat.new()
var _veil_box := StyleBoxFlat.new()
var _font := SystemFont.new()
var _bold := SystemFont.new()
var _mono := SystemFont.new()
var _headline := ""
var _result := ""
var _phase := "idle"
var _feed: Dictionary = {}
var _feed_active := false
var _tool_active := false
var _mind_active := false
var _preview_tex: Texture2D = null
var _preview_tex_path := ""
var _prev_compare_tex: Texture2D = null
var _prev_compare_path := ""
var _stamp := -1
var _feed_stamp := -1
var _day := ""
var _poll := 0.0
var _refresh := 0.0
var _ui_scale := 1.0
var _mind_collapsed := false
var _mind_toggle_btn: Button
var _mind_toggle_rect := Rect2()


func setup(life: AutonomyController, hud: RoomHUD) -> void:
	_life = life
	_hud = hud
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	set_anchors_preset(Control.PRESET_FULL_RECT)
	visible = false # Zero first-frame leak before visibility & privacy check
	_font.font_names = PackedStringArray(["PingFang SC", "Noto Sans CJK SC"])
	_bold.font_names = _font.font_names
	_bold.font_weight = 650
	_mono.font_names = PackedStringArray(["Menlo", "Monaco", "monospace"])
	_card.bg_color = Color("#fffcf3")
	_card.set_corner_radius_all(20)
	_card.shadow_color = Color("#183d4925")
	_card.shadow_size = 10
	_card.shadow_offset = Vector2(0, 4)
	_badge.bg_color = Color("#daf4e9")
	_badge.set_corner_radius_all(12)
	_veil_box.bg_color = Color("#eef6f4")
	_veil_box.border_color = Color("#bfe2db")
	_veil_box.set_border_width_all(2)
	_veil_box.set_corner_radius_all(24)
	_mind_toggle_btn = Button.new()
	_mind_toggle_btn.flat = true
	_mind_toggle_btn.focus_mode = Control.FOCUS_NONE
	_mind_toggle_btn.mouse_filter = Control.MOUSE_FILTER_STOP
	_mind_toggle_btn.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
	var empty := StyleBoxEmpty.new()
	for st in [&"normal", &"hover", &"pressed", &"focus", &"disabled"]:
		_mind_toggle_btn.add_theme_stylebox_override(st, empty)
	_mind_toggle_btn.visible = false
	_mind_toggle_btn.pressed.connect(func() -> void:
		_mind_collapsed = not _mind_collapsed
		queue_redraw()
	)
	add_child(_mind_toggle_btn)


func set_privacy_veil(active: bool) -> void:
	privacy_veil = active
	if active:
		_clear_cached_state()
	queue_redraw()


func sync_veil_from_overlay(active: bool) -> void:
	privacy_veil = active
	if active:
		_clear_cached_state()
	queue_redraw()


func handle_desktop_click(pos: Vector2) -> bool:
	if not visible or privacy_veil or _mind_toggle_rect.size.x <= 0.0:
		return false
	if _mind_toggle_rect.has_point(pos):
		_mind_collapsed = not _mind_collapsed
		queue_redraw()
		return true
	return false


func _clear_cached_state() -> void:
	_feed = {}
	_feed_active = false
	_tool_active = false
	_mind_active = false
	_phase = "veiled" if privacy_veil else "idle"
	_result = ""
	_preview_tex = null
	_preview_tex_path = ""
	_prev_compare_tex = null
	_prev_compare_path = ""
	if _mind_toggle_btn != null:
		_mind_toggle_btn.visible = false


func _activity() -> String:
	if privacy_veil:
		return "隐私保护中"
	if _life.is_paused:
		return "小屋已暂停"
	if _life.character.greeting_active():
		return "在打招呼"
	var walking := _life._waiting_for_arrival
	var item := _life.active_target_item_id if walking else _life.current_item_id
	if item.is_empty():
		return "在屋里走动" if walking or _life.character._is_walking else "在屋里"
	var kind = _life.room_builder.get_item_config(item).get("type", "")
	if not walking and not _life._active_event_id.is_empty() and _life._active_reached_target:
		var actor=_life.character
		if not actor.facility_op.is_empty() or not actor.paint_step.is_empty() or not _life._kitchen_decision.is_empty():
			var bubble:=preload("res://scripts/ui/bubble_content.gd").activity(actor,_life,kind)
			if bubble.size()==2: return bubble[1]
	if not PLACES.has(kind):
		return "在屋里走动" if walking else "在看屋里的摆件"
	return "走向" + PLACES[kind][0] if walking else PLACES[kind][1]


static func public_result(record: Dictionary, day: String) -> String:
	if record.get("trigger_source") != "scheduled_heartbeat":
		return ""
	var stamp := str(record.get("timestamp", ""))
	if not stamp.begins_with(day + "T") or stamp.length() < 16 or stamp[13] != ":":
		return ""
	var hour := stamp.substr(11, 2)
	var minute := stamp.substr(14, 2)
	if not (hour + minute).is_valid_int() or hour.to_int() < 0 or hour.to_int() >= 24 or minute.to_int() >= 60:
		return ""
	var action = record.get("action")
	var status = record.get("execution_status")
	var result: String = RESULTS.get(action, {}).get(status, "")
	if action == "paint_canvas" and status == "accepted":
		var outcome = record.get("outcome")
		var receipt = outcome.get("canvas_receipt") if outcome is Dictionary else null
		if receipt is Dictionary and receipt.get("ok") == true:
			var count = receipt.get("stroke_count")
			if (count is float or count is int) and count >= 1 and count <= 99999 and count == floor(count):
				result = "画布累计 %d 笔" % int(count)
	return "%02d:%02d   %s" % [hour.to_int(), minute.to_int(), result] if result else ""


func _latest(day: String) -> String:
	var file := FileAccess.open(HISTORY, FileAccess.READ)
	if file == null:
		return ""
	var length := file.get_length()
	file.seek(maxi(0, length - 65536))
	var tail := file.get_buffer(mini(65536, length))
	if length > 65536:
		var boundary := tail.find(10)
		if boundary < 0:
			return ""
		tail = tail.slice(boundary + 1)
	var lines := tail.get_string_from_utf8().split("\n", false)
	for index in range(lines.size() - 1, -1, -1):
		var event = JSON.parse_string(lines[index])
		if event is Dictionary:
			if resident_cutoff!="" and str(event.get("timestamp","")).left(19)<=resident_cutoff: continue
			var value := public_result(event, day)
			if not value.is_empty():
				return value
	return ""


func _is_safe_img_path(p: String) -> bool:
	if p.is_empty():
		return false
	var norm := p.replace("\\", "/")
	var allowed := (
		norm.find("/preview_world/bundles/") != -1
		or norm.find("/preview_world/captures/") != -1
		or norm.find("/data/works/showcase/") != -1
	)
	return allowed and FileAccess.file_exists(p)


func _load_tex_cached(path_str: String, is_compare: bool) -> void:
	if not _is_safe_img_path(path_str):
		if is_compare:
			_prev_compare_tex = null
			_prev_compare_path = ""
		else:
			_preview_tex = null
			_preview_tex_path = ""
		return
	if is_compare and path_str == _prev_compare_path:
		return
	if (not is_compare) and path_str == _preview_tex_path:
		return
	var img := Image.new()
	if img.load(path_str) == OK and img.get_width() >= 32 and img.get_height() >= 32:
		var tex := ImageTexture.create_from_image(img)
		if is_compare:
			_prev_compare_tex = tex
			_prev_compare_path = path_str
		else:
			_preview_tex = tex
			_preview_tex_path = path_str
	else:
		if is_compare:
			_prev_compare_tex = null
			_prev_compare_path = ""
		else:
			_preview_tex = null
			_preview_tex_path = ""


func _refresh_live_feed() -> void:
	if not FileAccess.file_exists(LIVE_FEED):
		_feed = {}
		_feed_active = false
		_phase = "idle"
		return
	var txt := FileAccess.get_file_as_string(LIVE_FEED)
	var parsed = JSON.parse_string(txt)
	if not (parsed is Dictionary):
		# Fail closed on corrupted feed!
		privacy_veil = true
		_clear_cached_state()
		return
	if resident_cutoff!="" and str(parsed.get("updated_at","")).left(19)<=resident_cutoff:
		_clear_cached_state()
		return
	_feed = parsed
	if typeof(_feed.get("privacy_veil")) == TYPE_BOOL and _feed.get("privacy_veil") == true:
		privacy_veil = true
		_clear_cached_state()
		return
	var exp_str := str(_feed.get("expires_at", ""))
	var tool_exp_str := str(_feed.get("tool_expires_at", ""))
	if tool_exp_str.is_empty() and not _feed.has("tool_expires_at"):
		tool_exp_str = exp_str
	var mind_obj = _feed.get("mind_card", {})
	var mind_exp_str := str(_feed.get("mind_expires_at", ""))
	if mind_exp_str.is_empty() and mind_obj is Dictionary:
		mind_exp_str = str(mind_obj.get("expires_at", ""))
	var now_str := Time.get_datetime_string_from_system(false, false)
	_tool_active = (not tool_exp_str.is_empty()) and (now_str <= tool_exp_str)
	_mind_active = (not mind_exp_str.is_empty()) and (now_str <= mind_exp_str)
	_feed_active = _tool_active or _mind_active
	_phase = str(_feed.get("phase", "idle")) if _tool_active else "idle"
	if _tool_active and not privacy_veil:
		var prev_card = _feed.get("preview_card", {})
		if prev_card is Dictionary:
			_load_tex_cached(str(prev_card.get("image_path", "")), false)
			_load_tex_cached(str(prev_card.get("previous_image_path", "")), true)
	else:
		_preview_tex = null
		_preview_tex_path = ""
		_prev_compare_tex = null
		_prev_compare_path = ""


func _process(delta: float) -> void:
	if resident_blocked:
		hide()
		return
	visible = enabled and _life.recording_allowed and (not _hud.visible or _hud.is_hud_hidden())
	if not visible:
		_refresh = 0.0
		return
	_poll -= delta
	_refresh -= delta
	if _refresh > 0.0:
		return
	_refresh = 0.15
	var screen := get_viewport_rect().size
	size = screen
	position = Vector2.ZERO
	var factor := clampf(minf(screen.x/1150.0,minf(screen.x / 1280.0, screen.y / 800.0) * get_window().content_scale_factor), 0.62, 1.65)
	if not is_equal_approx(_ui_scale, factor):
		_ui_scale = factor
		queue_redraw()
	var headline := _activity()
	if headline != _headline:
		_headline = headline
		queue_redraw()
	if _poll > 0:
		return
	_poll = 1.5
	var day := Time.get_date_string_from_system()
	var stamp := FileAccess.get_modified_time(HISTORY) if FileAccess.file_exists(HISTORY) else 0
	var fstamp := FileAccess.get_modified_time(LIVE_FEED) if FileAccess.file_exists(LIVE_FEED) else 0
	if _day != day or _stamp != stamp:
		_day = day
		_stamp = stamp
		_result = _latest(day) if stamp else ""
		queue_redraw()
	if _feed_stamp != fstamp or _feed_active:
		_feed_stamp = fstamp
		_refresh_live_feed()
		queue_redraw()


func _s(v: float) -> float:
	return roundf(v * _ui_scale)


func bottom_margins() -> Vector2:
	# Keep private overlays outside the public process and preview cards.
	if not visible or not _tool_active or size.y < 420:
		return Vector2.ZERO
	var margins := Vector2.ZERO
	var proc = _feed.get("process_card")
	if proc is Dictionary and not proc.is_empty():
		margins.x = _s(24 + (392 if proc.get("kind") in ["code", "scene_code", "blender"] else 328))
	var prev = _feed.get("preview_card")
	if prev is Dictionary and not prev.is_empty():
		margins.y = _s(24 + (336 if _prev_compare_tex != null and _preview_tex != null else 256))
	return margins


func _rect_s(x: float, y: float, w: float, h: float) -> Rect2:
	return Rect2(roundf(x), roundf(y), roundf(w * _ui_scale), roundf(h * _ui_scale))


func _text_at(font: Font, at: Vector2, value: String, px: int, color: Color) -> void:
	draw_string(font, at.round(), value, HORIZONTAL_ALIGNMENT_LEFT, -1, maxi(10, roundi(px * _ui_scale)), color)


func _phase_badge_info() -> Array:
	match _phase:
		"tool_running":
			return ["执行中", Color("#fff0cc"), Color("#9a5b00"), Color("#f59e0b")]
		"tool_unverified":
			return ["未验证", Color("#eef2f6"), Color("#475569"), Color("#64748b")]
		"tool_succeeded":
			return ["已核验", Color("#daf4e9"), TEAL, Color("#16a34a")]
		"tool_failed":
			return ["报错待修", Color("#fde8e8"), Color("#9b1c1c"), Color("#dc2626")]
		"rolled_back":
			return ["已回滚", Color("#efe7ff"), Color("#5b21b6"), Color("#7c3aed")]
		_:
			return ["此刻", Color("#daf4e9"), TEAL, Color("#239a78")]


func _wrap_cn(text: String, per_line: int, max_lines: int) -> Array[String]:
	var out: Array[String] = []
	var s := text.strip_edges()
	var pos := 0
	while pos < s.length() and out.size() < max_lines:
		var chunk := s.substr(pos, per_line)
		pos += per_line
		if out.size() == max_lines - 1 and pos < s.length():
			chunk = chunk.left(maxi(1, per_line - 1)) + "…"
		out.append(chunk)
	return out


func _draw() -> void:
	var screen := size
	if screen.x <= 0 or screen.y <= 0:
		return
	var pad := roundf(24.0 * _ui_scale)
	var top_pad := maxf(44.0, roundf(30.0 * _ui_scale))

	# One-click Privacy Veil fallback (primary 100%-opaque veil lives on independent CanvasLayer 100)
	if privacy_veil:
		draw_rect(Rect2(Vector2.ZERO, screen), Color(0.902, 0.949, 0.941, 1.0))
		var vw := _s(420)
		var vh := _s(128)
		var vr := Rect2((screen.x - vw) * 0.5, (screen.y - vh) * 0.5, vw, vh)
		draw_style_box(_veil_box, vr)
		_text_at(_bold, vr.position + Vector2(_s(36), _s(54)), "🛡️ 隐私保护遮挡中", 24, INK)
		_text_at(_font, vr.position + Vector2(_s(36), _s(92)), "当前观众画面已暂停展示 · 稍后回来", 15, MUTED)
		return

	# 1. Top-Left Activity Card (always clean, preserves Codex aesthetic)
	var live_receipt := str(_feed.get("last_receipt", "")) if _tool_active else ""
	var shown_result := live_receipt if not live_receipt.is_empty() else _result
	var full := not shown_result.is_empty()
	var tl_rect := _rect_s(pad, top_pad, CARD.x, CARD.y if full else 94.0)
	draw_style_box(_card, tl_rect)
	var icon := ["   xx   ", "  xxxx  ", " xxxxxx ", "xxoxxxxx", "xxxxxxxx", "xx*xx*xx", " xxxxxx ", "  xxxx  "]
	var px3 := maxf(2.0, roundf(3.0 * _ui_scale))
	for y in icon.size():
		for x in icon[y].length():
			var pixel: String = icon[y][x]
			if pixel != " ":
				var color := INK if pixel == "*" else (Color.WHITE if pixel == "o" else Color("#52c7c7"))
				draw_rect(Rect2(tl_rect.position.x + _s(20) + x * px3, tl_rect.position.y + _s(15) + y * px3, px3, px3), color)
	_text_at(_bold, tl_rect.position + Vector2(_s(53), _s(34)), "矿泉水", 18, TEAL)
	var binfo := _phase_badge_info()
	_badge.bg_color = binfo[1]
	draw_style_box(_badge, Rect2(tl_rect.position.x + _s(192), tl_rect.position.y + _s(15), _s(84), _s(24)))
	draw_circle(tl_rect.position + Vector2(_s(206), _s(27)), maxf(3.0, _s(4)), binfo[3])
	_text_at(_bold, tl_rect.position + Vector2(_s(216), _s(32)), str(binfo[0]), 13, binfo[2])
	_text_at(_bold, tl_rect.position + Vector2(_s(19), _s(77)), _headline, 25, INK)
	if full:
		draw_line(tl_rect.position + Vector2(_s(20), _s(92)), tl_rect.position + Vector2(_s(276), _s(92)), Color("#d8e5df"), 1.0)
		_text_at(_bold, tl_rect.position + Vector2(_s(20), _s(118)), "进展", 15, TEAL)
		_text_at(_font, tl_rect.position + Vector2(_s(64), _s(118)), shown_result.left(26), 14, INK)

	# Collapsible「矿泉水在想什么」(strictly voluntary sanitized public_note + verified tool_fact; auto-clears on expiry/veil!)
	var mind = _feed.get("mind_card", {}) if _mind_active else {}
	var mind_valid := false
	if mind is Dictionary and not mind.is_empty():
		var m_exp := str(mind.get("expires_at", ""))
		var now_s := Time.get_datetime_string_from_system(false, false)
		var not_expired := m_exp.is_empty() or (now_s <= m_exp)
		var has_voice := (
			not str(mind.get("intent", "")).is_empty()
			or not str(mind.get("reflection", "")).is_empty()
			or not str(mind.get("next_plan", "")).is_empty()
		)
		mind_valid = not_expired and has_voice
	var m_top := tl_rect.end.y + _s(10)
	var m_w := 348.0
	if mind_valid:
		var m_intent := str(mind.get("intent", ""))
		var m_refl := str(mind.get("reflection", ""))
		var m_fact := str(mind.get("tool_fact", ""))
		var m_fstatus := str(mind.get("fact_status", "idle"))
		var m_next := str(mind.get("next_plan", ""))
		if _mind_collapsed:
			var mh_c := _s(38)
			var mr_c := Rect2(pad, m_top, _s(m_w), mh_c)
			draw_style_box(_card, mr_c)
			_text_at(_bold, mr_c.position + Vector2(_s(16), _s(24)), "💭 矿泉水在想什么", 13, TEAL)
			_text_at(_font, mr_c.position + Vector2(_s(m_w - 64.0), _s(24)), "▸ 展开", 12, MUTED)
			_mind_toggle_rect = mr_c
		else:
			var intent_lines := _wrap_cn(m_intent, 21, 3)
			var refl_lines := _wrap_cn(m_refl, 22, 2)
			var next_lines := _wrap_cn("下一步 · " + m_next, 23, 2) if not m_next.is_empty() else ([] as Array[String])
			var mh := 48.0 + intent_lines.size() * 20.0 + refl_lines.size() * 19.0 + next_lines.size() * 18.0
			if not m_fact.is_empty():
				mh += 32.0
			if not refl_lines.is_empty():
				mh += 6.0
			var mr := _rect_s(pad, m_top, m_w, mh)
			draw_style_box(_card, mr)
			_text_at(_bold, mr.position + Vector2(_s(16), _s(25)), "💭 矿泉水在想什么", 14, TEAL)
			_text_at(_font, mr.position + Vector2(_s(m_w - 64.0), _s(25)), "▾ 收起", 12, MUTED)
			_mind_toggle_rect = Rect2(mr.position.x, mr.position.y, mr.size.x, _s(36))
			var cy := mr.position.y + _s(48)
			for ln in intent_lines:
				_text_at(_font, Vector2(mr.position.x + _s(16), cy), ln, 14, INK)
				cy += _s(20)
			if not refl_lines.is_empty():
				cy += _s(2)
				for ln in refl_lines:
					_text_at(_font, Vector2(mr.position.x + _s(16), cy), ln, 13, MUTED)
					cy += _s(19)
			if not m_fact.is_empty():
				var fbg := Color("#eef2f6")
				var fink := Color("#475569")
				var fmark := "○ "
				match m_fstatus:
					"succeeded":
						fbg = Color("#daf4e9"); fink = TEAL; fmark = "✓ "
					"failed":
						fbg = Color("#fde8e8"); fink = Color("#9b1c1c"); fmark = "✕ "
					"rolled_back":
						fbg = Color("#efe7ff"); fink = Color("#5b21b6"); fmark = "↺ "
				var fpill := StyleBoxFlat.new()
				fpill.bg_color = fbg
				fpill.set_corner_radius_all(8)
				draw_style_box(fpill, Rect2(mr.position.x + _s(14), cy - _s(12), _s(m_w - 28.0), _s(24)))
				_text_at(_bold, Vector2(mr.position.x + _s(22), cy + _s(4)), fmark + m_fact.left(28), 12, fink)
				cy += _s(28)
			for ln in next_lines:
				_text_at(_font, Vector2(mr.position.x + _s(16), cy + _s(2)), ln, 12, TEAL)
				cy += _s(18)
	else:
		_mind_toggle_rect = Rect2()
	if _mind_toggle_btn != null:
		_mind_toggle_btn.visible = mind_valid
		_mind_toggle_btn.position = _mind_toggle_rect.position
		_mind_toggle_btn.size = _mind_toggle_rect.size

	if not _tool_active:
		return

	# 2. Top-Right Public Project Card (ONLY when she explicitly set public_shareable=true!)
	var proj = _feed.get("project_card", {})
	if proj is Dictionary and not proj.is_empty():
		var pw := _s(276)
		var ph := _s(88)
		var tr_rect := Rect2(screen.x - pad - pw, top_pad, pw, ph)
		draw_style_box(_card, tr_rect)
		_text_at(_bold, tr_rect.position + Vector2(_s(18), _s(28)), "公开长期项目", 13, TEAL)
		_text_at(_bold, tr_rect.position + Vector2(_s(18), _s(54)), str(proj.get("title", "")).left(18), 16, INK)
		var psub := str(proj.get("stage", "推进中")) + " · 关联 " + str(int(proj.get("linked_count", 0))) + " 项作品"
		_text_at(_font, tr_rect.position + Vector2(_s(18), _s(76)), psub, 13, MUTED)

	# 3. Bottom-Left Filtered Process Card (crisp dark code/modeling screen + canvas view, auto-collapses when empty!)
	var proc = _feed.get("process_card", {})
	if proc is Dictionary and not proc.is_empty() and screen.y >= 420:
		var pkind := str(proc.get("kind", ""))
		var is_code_view := pkind in ["code", "scene_code", "blender"]
		var bw := _s(392 if is_code_view else 328)
		var bh := _s(188 if is_code_view else 146)
		var bl_rect := Rect2(pad, screen.y - pad - bh, bw, bh)
		draw_style_box(_card, bl_rect)
		_text_at(_bold, bl_rect.position + Vector2(_s(18), _s(26)), str(proc.get("title", "实时创作")), 14, TEAL)
		_text_at(_font, bl_rect.position + Vector2(_s(18), _s(46)), str(proc.get("summary", "")).left(36), 13, INK)
		if pkind == "canvas" and preload("res://scripts/voxel/canvas_surface.gd").valid_grid(proc.get("pixels")):
			var art := preload("res://scripts/voxel/canvas_surface.gd").texture(proc.pixels)
			draw_texture_rect(art,Rect2(bl_rect.position+Vector2(_s(18),_s(58)),Vector2.ONE*_s(80)),false)
		elif is_code_view:
			var code_box := Rect2(bl_rect.position.x + _s(14), bl_rect.position.y + _s(56), bw - _s(28), bh - _s(70))
			draw_rect(code_box, Color("#162c38"))
			var lines = proc.get("lines", [])
			if lines is Array:
				for i in range(mini(6, lines.size())):
					_text_at(_mono, code_box.position + Vector2(_s(10), _s(18 + i * 18)), str(lines[i]).left(44), 12, Color("#aef2d6"))
		else:
			var lines = proc.get("lines", [])
			if lines is Array:
				for i in range(mini(4, lines.size())):
					_text_at(_font, bl_rect.position + Vector2(_s(18), _s(74 + i * 18)), str(lines[i]).left(36), 12, MUTED)

	# 4. Bottom-Right Verified Preview / Version Comparison Card (auto-collapses when empty!)
	var prev = _feed.get("preview_card", {})
	if prev is Dictionary and not prev.is_empty() and screen.y >= 420:
		var has_cmp := _prev_compare_tex != null and _preview_tex != null
		var rw := _s(336 if has_cmp else 256)
		var rh := _s(194 if _preview_tex != null else 84)
		var br_rect := Rect2(screen.x - pad - rw, screen.y - pad - rh, rw, rh)
		draw_style_box(_card, br_rect)
		_text_at(_bold, br_rect.position + Vector2(_s(16), _s(26)), str(prev.get("title", "作品预览")), 14, TEAL)
		if _preview_tex != null:
			if has_cmp:
				draw_texture_rect(_prev_compare_tex, Rect2(br_rect.position.x + _s(16), br_rect.position.y + _s(36), _s(146), _s(110)), false)
				draw_texture_rect(_preview_tex, Rect2(br_rect.position.x + _s(174), br_rect.position.y + _s(36), _s(146), _s(110)), false)
			else:
				draw_texture_rect(_preview_tex, Rect2(br_rect.position.x + _s(16), br_rect.position.y + _s(36), _s(224), _s(126)), false)
			_text_at(_font, br_rect.position + Vector2(_s(16), br_rect.size.y - _s(14)), str(prev.get("caption", "")).left(28), 12, MUTED)
		else:
			_text_at(_font, br_rect.position + Vector2(_s(16), _s(58)), str(prev.get("caption", "")).left(26), 13, INK)
