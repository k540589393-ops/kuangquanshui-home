extends Window

## This viewport borrows the resident's rig. It never loads a second scene,
## reads another application's contents or takes keyboard/mouse focus.
var stage := Node3D.new()
var caption := Label.new()
var safe := Rect2i()
var display := -1


static func bounds(area: Rect2i, extent: Vector2i) -> Rect2i:
	var available := area.grow(-12)
	if extent.x<1 or extent.y<1 or available.size.x<=extent.x or available.size.y<=extent.y:
		return Rect2i()
	return Rect2i(available.position,available.size-extent)


func prepare(screen: int) -> bool:
	if screen<0 or screen>=DisplayServer.get_screen_count():
		return false
	display = screen
	visible = false
	force_native = true
	transient = false
	borderless = true
	unfocusable = true
	mouse_passthrough = true
	transparent = true
	transparent_bg = true
	always_on_top = true
	own_world_3d = true
	unresizable = true
	var scale_factor := clampf(DisplayServer.screen_get_scale(screen),1,2)
	size = Vector2i(Vector2(146,186)*scale_factor)
	safe = bounds(DisplayServer.screen_get_usable_rect(screen),size)
	if not safe.has_area():
		return false
	position = safe.end
	add_child(stage)
	var camera := Camera3D.new()
	camera.projection = Camera3D.PROJECTION_ORTHOGONAL
	camera.size = 1.98
	camera.position = Vector3(0,.93,4)
	camera.environment = Environment.new()
	camera.environment.background_mode = Environment.BG_CLEAR_COLOR
	camera.environment.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
	camera.environment.ambient_light_color = Color("#fff3ec")
	camera.environment.ambient_light_energy = .8
	add_child(camera)
	var sun := DirectionalLight3D.new()
	sun.rotation_degrees = Vector3(-36,-27,0)
	sun.light_energy = .85
	add_child(sun)
	caption.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	caption.add_theme_font_size_override("font_size",roundi(14*scale_factor))
	caption.add_theme_color_override("font_outline_color",Color("#293252"))
	caption.add_theme_constant_override("outline_size",roundi(6*scale_factor))
	caption.size = Vector2(size.x,30*scale_factor)
	add_child(caption)
	return true


func secure() -> bool:
	var id := get_window_id()
	if not visible or id<=0 or is_embedded() or has_focus() or current_screen!=display:
		return false
	for flag in [DisplayServer.WINDOW_FLAG_NO_FOCUS,DisplayServer.WINDOW_FLAG_MOUSE_PASSTHROUGH,
			DisplayServer.WINDOW_FLAG_TRANSPARENT,DisplayServer.WINDOW_FLAG_BORDERLESS]:
		if not DisplayServer.window_get_flag(flag,id):
			return false
	return display<DisplayServer.get_screen_count() and safe==bounds(DisplayServer.screen_get_usable_rect(display),size) \
			and position==position.clamp(safe.position,safe.end)


var activity := "idle"
var _direction := -1
var _along := 0.0
var _perch := Vector2i.ZERO
var _next_sample := 0
var _age := 0.0
var _gaze := Vector2.ZERO


static func perch(edge: int, area: Rect2i, extent: Vector2i) -> Vector2i:
	var limits := bounds(area,extent)
	var fallback := Vector2i(limits.get_center().x,limits.end.y)
	if edge<=0: return fallback
	var x1 := (edge>>32)&65535
	var x2 := (edge>>16)&65535
	var y := edge&65535
	if x2>10000 or x1>=x2 or y>10000 or (x2-x1)*area.size.x<extent.x*10000:
		return fallback
	var point := area.position+Vector2i(roundi((x1+x2)*area.size.x*.00005-extent.x*.5),
			roundi(y*area.size.y*.0001-extent.y*.77))
	return point if point==point.clamp(limits.position,limits.end) else fallback


func select(value: String) -> void:
	activity = value
	_age = 0.0
	_next_sample = 0
	_along = position.x
	_direction = -1 if position.x>safe.get_center().x else 1


func advance(delta: float, bubbles: bool) -> float:
	_age += delta
	var old := position
	var speed := size.y*.56
	var target := Vector2i(old.x,safe.end.y)
	if activity=="stroll":
		_along = clampf(_along+speed*delta*_direction,safe.position.x,safe.end.x)
		target.x = roundi(_along)
		if _along==safe.end.x or _along==safe.position.x: _direction *= -1
	elif activity=="sit":
		if Time.get_ticks_msec()>=_next_sample:
			_next_sample = Time.get_ticks_msec()+200
			var edge := 0
			if display>=0 and ClassDB.class_exists(&"MacWallpaperBridge") and ClassDB.class_has_method(&"MacWallpaperBridge",&"desktop_window_edge"):
				edge = ClassDB.class_call_static(&"MacWallpaperBridge",&"desktop_window_edge")
			var area := DisplayServer.screen_get_usable_rect(display) if display>=0 else Rect2i(safe.position-Vector2i(12,12),safe.size+size+Vector2i(24,24))
			_perch = perch(edge,area,size)
		target = _perch
	if target!=old: position = target
	var yaw := _direction*.98 if activity=="stroll" else -.09
	stage.rotation.y = lerp_angle(stage.rotation.y,yaw,minf(delta*8,1))
	var aim := Vector2.ZERO
	if display>=0:
		var offset := Vector2(DisplayServer.mouse_get_position()-position)/Vector2(size)-Vector2(.5,.41)
		if offset.length()<1.4: aim = offset.limit_length(1.0)
	_gaze = _gaze.lerp(aim,1-exp(-7*delta))
	caption.text = {"idle":"在桌面歇一会","stroll":"沿着屏幕散步","sit":"坐一会儿","show":"给你看看这幅画"}[activity] if bubbles and _age<3.0 else ""
	return absf(position.x-old.x)*1.98/size.y if activity=="stroll" else 0.0


func pose(actor) -> void:
	actor._head_pivot.rotation.y += _gaze.x*.42
	actor._head_pivot.rotation.x += _gaze.y*.26
	if activity=="sit":
		var swing := sin(_age*3.45)
		for i in 2:
			var hip: Node3D = actor._left_leg if i==0 else actor._right_leg
			hip.rotation = Vector3(-1.28+.04*swing,0,0)
			if actor._motion!=null:
				var boot: Skeleton3D = actor._motion.boots[i]
				boot.set_bone_pose_rotation(1,Quaternion(Vector3.RIGHT,1.24+swing*(.33 if i else -.33)))
				boot.set_bone_pose_rotation(2,Quaternion(Vector3.RIGHT,.07))
			else:
				hip.rotation.x += .14*swing*(1 if i else -1)
	elif activity=="show":
		actor.show_reference_frame(_age)
