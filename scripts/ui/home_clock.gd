extends Control
## Local civil time for presentation only. Never simulate elapsed life after a
## suspend, a daylight-saving transition, or a manual change to the Mac clock.
signal resume_requested
const WEEK := ["周日","周一","周二","周三","周四","周五","周六"]
const Outside := preload("res://scripts/integrations/outside.gd")
var sky := {}
var sky_source := Callable()

# Recheck only the current civil slot on a commit. No timer or missed events.
func current_sky() -> Dictionary:
	if sky_source.is_valid():return sky_source.call()
	return Outside.forecast(Time.get_datetime_dict_from_system())
var ambience:=preload("window_sound.gd").new()
var save_failed:=false
var minute := -1
var date := ""
var time_text := ""
var period := ""
var synced := true
var _font := SystemFont.new()
var _plate := StyleBoxFlat.new()
var _button := StyleBoxFlat.new()


func _ready() -> void:
	hide()
	add_child(ambience)
	mouse_filter = MOUSE_FILTER_STOP
	mouse_default_cursor_shape = CURSOR_POINTING_HAND
	tooltip_text="点左边的天气图标开关窗边环境音。天气是小屋本地模拟。"
	_font.font_names = PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	_font.font_weight = 600
	_plate.bg_color = Color("#fffaf0fa")
	_plate.set_corner_radius_all(19)
	_plate.shadow_size = 5
	_plate.shadow_color = Color("#33211c30")
	_button.bg_color = Color("#d9f1e9")
	_button.set_corner_radius_all(13)
	size = Vector2(306,54)


func read_local(stamp: Dictionary) -> bool:
	var value := int(stamp.hour)*60 + int(stamp.minute)
	var day := "%02d月%02d日  %s" % [stamp.month,stamp.day,WEEK[stamp.weekday]]
	var current := Outside.forecast(stamp)
	if value == minute and date == day and sky == current: return false
	sky = current
	minute = value
	date = day
	time_text = "%02d:%02d" % [stamp.hour,stamp.minute]
	period = phase(minute)
	queue_redraw()
	return true


static func phase(m: int) -> String:
	if m < 360 or m >= 1200: return "night"
	if m < 600: return "morning"
	if m < 960: return "sunny"
	return "golden"


# The middle of each transition is the boundary used by the wall lamps.
static func light_mix(m: int) -> Array:
	for pair in [[360,"night","morning"],[600,"morning","sunny"],[960,"sunny","golden"],[1200,"golden","night"]]:
		var center := int(pair[0])
		if abs(m-center) <= 30:
			return [pair[1],pair[2],smoothstep(center-30,center+30,m)]
	var key := phase(m)
	return [key,key,0.0]


func sync(strip: Control, automatic: bool) -> void:
	visible = strip.visible
	if not visible: return
	if automatic != synced:
		synced = automatic
		queue_redraw()
	scale = strip.scale
	var bounds := strip.get_global_rect()
	position = Vector2(bounds.position.x, bounds.position.y - size.y * scale.y - 10).round()


func activate(point: Vector2) -> bool:
	if not is_visible_in_tree() or not get_global_rect().has_point(point): return false
	if (get_global_transform().affine_inverse()*point).x<48:
		save_failed=not ambience.toggle()
		queue_redraw()
	elif not synced: resume_requested.emit()
	return true


func _gui_input(event: InputEvent) -> void:
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_LEFT and event.pressed:
		activate(event.global_position)
		accept_event()


func _draw() -> void:
	draw_style_box(_plate,Rect2(Vector2.ZERO,size))
	var center := Vector2(25,18)
	var sound:String="声开" if ambience.enabled else "声关"
	draw_string(_font,Vector2(4,48),"只读" if save_failed else sound,HORIZONTAL_ALIGNMENT_CENTER,42,13,Color("#137671") if ambience.enabled else Color("#516983"))
	if sky.get("weather","晴")!="晴":
		var cloud:=Color("#7695b4" if period!="night" else "#65749d")
		draw_circle(center+Vector2(-8,-1),6,cloud,true,-1,true)
		draw_circle(center+Vector2(0,-5),9,cloud,true,-1,true)
		draw_circle(center+Vector2(8,-1),6,cloud,true,-1,true)
		draw_rect(Rect2(center+Vector2(-8,-3),Vector2(16,8)),cloud)
		for dx in [-7,0,7]:
			var drop:=center+Vector2(dx,8)
			if sky.weather=="雨": draw_line(drop,drop+Vector2(-2,5),Color("#417fae"),2,true)
			if sky.weather=="雪": draw_circle(drop+Vector2(0,2),2,Color("#74b9d6"),true,-1,true)
	elif period == "night":
		draw_circle(center,12,Color("#6476ac"),true,-1,true)
		draw_circle(center+Vector2(5,-4),10,_plate.bg_color,true,-1,true)
		draw_circle(center+Vector2(8,-6),2,Color("#e2a441"))
	else:
		var tint := Color("#ed9851") if period != "sunny" else Color("#e5ad37")
		draw_circle(center,8,tint,true,-1,true)
		for i in 8:
			var axis := Vector2.RIGHT.rotated(i*PI/4)
			draw_line(center+axis*11,center+axis*14,tint,2,true)
	draw_string(_font,Vector2(48,36),time_text,HORIZONTAL_ALIGNMENT_CENTER,76,25,Color("#24425c"))
	var subtitle:String=date if sky.get("holiday","").is_empty() else date.left(6)+" "+sky.holiday
	draw_string(_font,Vector2(131,33),subtitle,HORIZONTAL_ALIGNMENT_CENTER,108,15,Color("#325564"))
	if synced:
		var phase_name: String = {"morning":"晨光","sunny":"白天","golden":"黄昏","night":"夜晚"}.get(period,"")
		if not sky.is_empty(): phase_name=sky.season+"·"+sky.weather
		draw_string(_font,Vector2(244,33),phase_name,HORIZONTAL_ALIGNMENT_CENTER,48,15,Color("#137671"))
	else:
		draw_style_box(_button,Rect2(244,12,52,30))
		draw_string(_font,Vector2(244,33),"同步",HORIZONTAL_ALIGNMENT_CENTER,52,15,Color("#116862"))
