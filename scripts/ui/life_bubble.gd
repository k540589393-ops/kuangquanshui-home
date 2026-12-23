extends Control

## One screen-space bubble. Its only command is navigation to an existing panel.
## The kitchen owns invitations, consent and expiry. This view owns no timers in
## the simulation, and discards messages as soon as their display context ends.
const Content := preload("bubble_content.gd")
const Icons := preload("bubble_icons.gd")
const EDGE := Color("#184b53")
const CREAM := Color("#fffdf3")
const MINT := Color("#98e1d4")
const GOLD := Color("#ffcd6a")
const INK := Color("#183b49")
const HALF := 26.0
const POP := 0.26
const GUEST_LIFE := 2.4

var enabled := true
var capture_blocked := false
var _home
var _font := SystemFont.new()
var _notes: Array = []
var _lounge_note := {}
var _silenced := {}
var _cat_bubble
var _target := {}
var _receipt := ""
var _fixture := ""
var _left := 0.0
var _title := ""
var _icon := ""
var _shown := ""
var _age := 0.0
var _phase := 0
var _full := false
var _hover := false
var _tail := 0
var _tip := 0
var _private := false
var _pop := 0
var _zoom := 1.0
var _last_width := 0.0
var _wallpaper_hint := false


func setup(home) -> void:
	_home = home
	name = "LifeBubble"
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	process_priority = 50
	_font.font_names = ["PingFang SC","Noto Sans CJK SC","Microsoft YaHei","Arial"]
	_font.font_weight = 620
	hide()


func setup_cat() -> void:
	_cat_bubble = preload("res://scripts/ui/cat_bubble.gd").new()
	get_parent().add_child(_cat_bubble)
	get_parent().move_child(_cat_bubble,0)
	_cat_bubble.setup(_home,self)


func _lounge_notice(view: Dictionary) -> Dictionary:
	var inv: Dictionary = view.get("invite",{})
	if inv.get("author") == "resident" and inv.get("status") == "pending":
		return {"route":"lounge","id":inv.id,"until":int(inv.until)}
	return {}


func silence_invitations() -> void:
	for item in _notes+[_lounge_note]:
		if item.has("id"):
			_silenced[item.id] = true
	_notes = []
	_lounge_note = {}
	if not _target.is_empty():
		clear()


func sync_lounge(view: Dictionary) -> void:
	_lounge_note = _lounge_notice(view)
	if _home.company.mode!="available":
		silence_invitations()
	elif _silenced.has(_lounge_note.get("id")):
		_lounge_note = {}
	if _target.get("route") == "lounge" and _target != _lounge_note:
		clear()


func sync_kitchen(view: Dictionary) -> void:
	_notes = Content.notices(view)
	if _home.company.mode!="available":
		silence_invitations()
	elif not _silenced.is_empty():
		_notes = _notes.filter(func(item): return not _silenced.has(item.id))
	if _target.get("route") not in ["art_request","share","postcard"] and not _target.is_empty() and _target != _lounge_note and not _notes.has(_target):
		clear()


func feedback(order: Dictionary, gesture: String) -> void:
	if not _allowed() or not _home.kitchen_panel.visible:
		return
	_receipt = Content.receipt(order, gesture)
	_fixture = {"wash":"kitchen_sink","split":"stove","deliver":"stove","plate":"dining_table"}.get(gesture,
		"dining_table" if order.get("op") == "dining" else "fridge")
	_left = GUEST_LIFE
	_age = 0.0


func _allowed() -> bool:
	if _home.doorstep.active() or _home.appearance_panel.visible: return false
	var visiting: bool = _home.kitchen_panel.visible or (_cat_bubble != null and _home.lounge_panel.visible)
	if _home.workshop_panel.visible or _home.art_panel.visible or _home.company_panel.visible or _home.goal_panel.visible or _home.api_panel.visible or _home.foyer_panel.visible or not enabled or not (_home._can_view_need_panel(true) or (visiting and _home._can_use_kitchen())):
		return false
	var actor: VoxelCharacter = _home.character
	return (actor.is_visible_in_tree() and not actor._silent_display and not _home.autonomy.is_silent()
		and actor._current_pose != "shower" and not (_home.activity_view.visible and _home.activity_view.expanded))


func clear() -> void:
	if _home!=null and _target.get("route") in ["art_request","share"]:
		_home.character.show_reference_frame(-1)
	hide()
	if _cat_bubble != null:
		_cat_bubble.hide()
	_title = ""
	_icon = ""
	_shown = ""
	_target = {}
	_receipt = ""
	_left = 0
	_private = false
	_hover = false
	_capture_guard()


func _capture_guard() -> void:
	# A preview reads the last drawn frame, including during rapid open/close.
	if _private and visible:
		capture_blocked = true
	elif capture_blocked and not RenderingServer.frame_post_draw.is_connected(_after_draw):
		RenderingServer.frame_post_draw.connect(_after_draw, CONNECT_ONE_SHOT)


func _after_draw() -> void:
	capture_blocked = visible and _private


func hit(point: Vector2) -> bool:
	return (is_visible_in_tree() and get_global_rect().has_point(point) and not _home.kitchen_panel.visible
			and (_cat_bubble == null or not _home.lounge_panel.visible))


func activate(point: Vector2, wallpaper := false) -> bool:
	if not hit(point):
		return false
	if not _allowed() or wallpaper != _home._wallpaper_active or _home.character.greeting_active():
		return true
	if _target.is_empty() or wallpaper:
		# Native wallpaper events are passive. Never focus a window on a Finder click.
		_age = 0
		return true
	if _target.get("route")=="postcard":
		if _target==_home.company.card_notice():
			_home._side_action("贴纸")
		return true
	if _target.get("route")=="share":
		if _target == _home.invitation.notice():
			_home._toggle_art(true)
		return true
	if _target.get("route")=="art_request":
		if _target == _home.art_studio.request_notice():
			_home._toggle_art()
		return true
	if _home.autonomy.kitchen == null:
		return true
	if _target.get("route") == "lounge":
		var fresh_lounge := _lounge_notice(_home.lounge.ledger.snapshot())
		if _target == fresh_lounge and Time.get_unix_time_from_system() < _target.until:
			_home._toggle_lounge(true)
		else:
			clear()
		return true
	var fresh := Content.notices(_home.autonomy.kitchen.ledger.snapshot())
	if _target != Content.current(fresh,Time.get_unix_time_from_system()):
		_notes = fresh
		clear()
		return true
	var route: String = _target.route
	_home._toggle_kitchen()
	if _home.kitchen_panel.visible:
		_home.kitchen_panel.show_notice(route)
	return true


func _process(delta: float) -> void:
	if not _allowed():
		if visible or _left > 0:
			clear()
		return
	_age += delta
	_left = maxf(0, _left - delta)
	var actor: VoxelCharacter = _home.character
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		clear()
		return
	var screen := get_viewport_rect().size
	var anchor: Vector2
	var radius := 0.0
	var label: Array = []
	var notice := {}
	var speaking := false
	var guest: bool = _home.kitchen_panel.visible
	if guest:
		if _left <= 0 or _receipt == "":
			if visible:
				clear()
			return
		anchor = _feedback_point(cam, screen)
		label = ["done",_receipt]
	else:
		_left = 0
		_receipt = ""
		var head := actor._head_pivot.global_position + Vector3.UP * 0.20
		if cam.is_position_behind(head):
			clear()
			return
		anchor = cam.unproject_position(head)
		if not Rect2(Vector2.ZERO,screen).has_point(anchor):
			clear()
			return
		radius = maxf(14.0,anchor.distance_to(cam.unproject_position(head + cam.global_basis.y * 0.57)))
		# Only an explicit, current outward expression can be displayed verbatim.
		if actor.greeting_active() and actor.last_greeting.get("mode") != "none":
			var words := str(actor.last_greeting.get("text","")).strip_edges().replace("\t"," ").replace("\n"," ").replace("\r"," ")
			if not words.is_empty():
				speaking = true
				label = ["look",words.left(80)]
		var gesture=_home.handplay
		if label.is_empty() and gesture.visible and gesture.state=="reply" and Time.get_ticks_msec()-gesture.burst<3000 and not gesture.spoken.is_empty():
			speaking=true
			label=["look",gesture.spoken]
		if label.is_empty() and gesture.visible and not gesture.answer_hand.is_empty() and not actor._is_walking:
			var caption: String={"heart":"比心","five":"击掌","accept":"小纸花","paper":"布","scissors":"剪刀","rock":"石头"}.get(gesture.answer_hand,"")
			if not caption.is_empty():label=["flower" if gesture.answer_hand in ["heart","accept"] else "wave",caption]
		if label.is_empty() and not actor.attention_kind.is_empty() and _home.handplay.allowed():
			label=["look","望向那边" if actor.attention_kind=="floor" else "抬头看你"]
			if actor.attention_kind=="point":label=["look","指向那边"]
			if actor.attention_kind=="lean":label=["look","俯身看看"]
			if actor.attention_kind=="wave" and actor._current_pose!="lounge_sit":label=["wave","挥挥手"]
		if label.is_empty():label=_home.spot.furniture.caption(actor)
		if label.is_empty() and actor._is_walking and _home.spot.moving():
			label=["look","走过去"]
		if label.is_empty() and actor._is_walking and _home.spot.doc.state=="walking" and _home.spot.permitted():
			label=["invite","正在赴约"]
		if label.is_empty() and _home.company.mode=="available" and actor._current_pose != "sleep" and (_cat_bubble == null or not _home.lounge_panel.visible):
			notice = Content.current(_notes,Time.get_unix_time_from_system())
			if not _lounge_note.is_empty() and Time.get_unix_time_from_system() < _lounge_note.until:
				if notice.is_empty() or int(Time.get_unix_time_from_system()/9.0)%2 == 0:
					notice = _lounge_note
			if not notice.is_empty():
				label = Content.caption(notice)
			elif not actor._is_walking and actor._current_pose in ["idle","stand",""]:
				notice = _home.art_studio.request_notice()
				if not notice.is_empty():
					label = ["paint","她的请求 · 参考图"]
				else:
					notice = _home.invitation.notice()
					if not notice.is_empty():
						label = ["book","她的分享 · 看作品"]
					else:
						notice = _home.company.card_notice()
						if not notice.is_empty(): label = ["paint","她添了一枚贴纸"]
		if label.is_empty() and actor._current_pose=="idle" and not actor._is_walking and _home.company.notice():
			label = ["sofa","安静共处中"]
		if label.is_empty():
			var life: AutonomyController = _home.autonomy
			var kind := str(_home.room_builder.get_item_config(life.current_item_id).get("type",""))
			label = Content.activity(actor,life,kind)
	if label.is_empty():
		if visible:
			clear()
		return
	var invite := not notice.is_empty()
	if _title != label[1] or _icon != label[0] or _target != notice or not visible:
		_age = 0.0
		_title = label[1]
		_icon = label[0]
		if notice!=_target:
			actor.set_held_picture(_home.invitation.held_picture() if notice.get("route")=="share" else null)
		_target = notice
		_last_width = 0.0
		_hover = false
		queue_redraw()
	var hover: bool = not guest and not _home._wallpaper_active and hit(get_viewport().get_mouse_position())
	var full: bool = speaking or guest or hover or _age < (6.0 if invite else 3.6)
	var zoom := clampf(minf(screen.x / 1100, screen.y / 730) * get_window().content_scale_factor,0.86,1.5)
	var width_limit := minf(330, (screen.x - 30) / zoom)
	var phase := int(_age * 1.6) % 2
	if _phase != phase or _hover != hover:
		_phase = phase
		_hover = hover
		queue_redraw()
	_pop = roundi(7.0 * pow(1.0 - clampf(_age / POP,0,1),2))
	var wallpaper_hint: bool = invite and _home._wallpaper_active
	if _last_width != width_limit or _full != full or _zoom != zoom or wallpaper_hint != _wallpaper_hint:
		_measure(full, zoom, width_limit, wallpaper_hint)
	if not _place(anchor, radius, screen, guest):
		# A narrow window may fit an icon alongside her but not the full label.
		if full and not guest and not speaking:
			_measure(false, zoom, width_limit, wallpaper_hint)
		if not full or guest or speaking or not _place(anchor, radius, screen, guest):
			clear()
			return
	actor.show_reference_frame(_age if notice.get("route") in ["art_request","share"] else -1.0)
	_private = speaking or invite or guest or _home.company.notice() or _home.spot.furniture.active() or Time.get_ticks_msec()<_home.spot.furniture.result_until or _home.spot.moving() or _home.spot.doc.state=="walking" or not actor.attention_kind.is_empty() or not _home.handplay.answer_hand.is_empty()
	show()
	_capture_guard()


func _measure(full: bool, zoom: float, limit: float, hint: bool) -> void:
	_zoom = zoom
	_full = full
	_last_width = limit
	_wallpaper_hint = hint
	scale = Vector2.ONE * zoom
	_shown = ""
	size = Vector2(54,2*HALF)
	if full:
		var inset := 68 if _target.is_empty() else 100
		var destination := "  ·  菜单栏客厅" if _target.get("route") == "lounge" else "  ·  菜单栏厨房"
		if _target.get("route")=="art_request": destination = "  ·  侧栏画室"
		if _target.get("route")=="postcard": destination = "  ·  侧栏贴纸"
		if _target.get("route")=="share": destination = "  ·  侧栏分享"
		var caption := _title + (destination if hint else "")
		var width := _font.get_string_size(caption,HORIZONTAL_ALIGNMENT_LEFT,-1,17).x
		if width + inset > limit:
			# Fit by measured glyph widths, including mixed Chinese and Latin text.
			var lo := 0
			var hi := caption.length()
			while hi - lo > 1:
				var mid := (lo + hi) >> 1
				if _font.get_string_size(caption.left(mid)+"…",HORIZONTAL_ALIGNMENT_LEFT,-1,17).x + inset <= limit:
					lo = mid
				else:
					hi = mid
			caption = caption.left(lo) + "…"
			width = _font.get_string_size(caption,HORIZONTAL_ALIGNMENT_LEFT,-1,17).x
		_shown = caption
		size.x = ceilf(width) + inset
	queue_redraw()


func _feedback_point(cam: Camera3D, screen: Vector2) -> Vector2:
	var fixture := VoxelFurnitureLibrary.Amenities._fixture(_home.room_builder,_home._house.neighbors,_fixture)
	if fixture != null and fixture.is_visible_in_tree():
		var world := fixture.global_position + Vector3.UP
		if not cam.is_position_behind(world):
			var projected := cam.unproject_position(world)
			if Rect2(Vector2.ZERO,screen).has_point(projected):
				return projected
	return Vector2(-1,-1)


func _place(point: Vector2, radius: float, screen: Vector2, guest: bool) -> bool:
	var extent := size * scale
	var margin := 12.0
	var area := Rect2(Vector2(margin,margin),screen-2*Vector2(margin,margin))
	if _home._wallpaper_active or _home._return_to_wallpaper:
		area.position.y += 30
		area.size.y -= 70
	if not area.has_area() or area.size.x<extent.x or area.size.y<extent.y: return false
	var obstacles := _occluders(guest)
	return _try_place(point,radius,guest,extent,area,obstacles)


func _occluders(guest: bool) -> Array:
	var obstacles := []
	var hud: RoomHUD = _home.hud
	for overlay in [_home.play_dock,_home.play_dock.tooltip,_home.spot_card,_home.fixture_bubble,_home.handplay]:
		if overlay.is_visible_in_tree():obstacles.append(overlay.get_global_rect())
	if _home.desktop_toolbar.is_visible_in_tree():
		obstacles.append(_home.desktop_toolbar.get_global_rect())
	if _home.home_clock.is_visible_in_tree():
		obstacles.append(_home.home_clock.get_global_rect())
	if _home.cottage_views.is_visible_in_tree():
		obstacles.append(_home.cottage_views.get_global_rect())
	if _home.life_sidebar.is_visible_in_tree():
		obstacles.append(_home.life_sidebar.get_global_rect())
	if hud.need_panel.is_visible_in_tree():
		obstacles.append(hud.need_panel.get_global_rect())
	if hud._root_control.is_visible_in_tree():
		for card in hud._root_control.get_children():
			if card is PanelContainer and card.is_visible_in_tree():
				obstacles.append(card.get_global_rect())
	if _home.activity_view.visible:
		obstacles.append(_home.activity_view._card_rect)
	if _home.showcase.is_visible_in_tree() and not _home.showcase._record.is_empty():
		obstacles.append(_home.showcase.get_global_rect())
	if _home.audience_panel.visible:
		var panel = _home.audience_panel
		var span := 330 * float(panel._ui_scale)
		obstacles.append(Rect2(0,0,span,maxf(span,panel._mind_toggle_rect.end.y + 36 * panel._ui_scale)))
	if _cat_bubble != null and _home.lounge_panel.visible:
		obstacles.append(_home.lounge_panel._card.get_global_rect())
	if guest:
		obstacles.append(_home.kitchen_panel.get_global_rect())
	return obstacles


func _try_place(point: Vector2, radius: float, guest: bool, extent: Vector2, area: Rect2, obstacles: Array) -> bool:
	var rise := 15.0 * _zoom + radius
	var x := clampf(point.x - extent.x/2, area.position.x,area.end.x-extent.x)
	for side in [0,1,-1]:
		var p := Vector2(x,point.y - rise - extent.y + _pop)
		if side != 0:
			p = point + Vector2(rise if side > 0 else -rise-extent.x, -extent.y/2+_pop)
		var rect := Rect2(p.round(),extent)
		if not area.encloses(rect) or _blocked(rect,obstacles):
			continue
		var tip := roundi(clampf((point.x - p.x)/_zoom,16,size.x-16))
		if side != _tail or tip != _tip:
			_tip = tip
			_tail = side
			queue_redraw()
		position = rect.position
		return true
	# Keep successful guest feedback separate from her head, even when the
	# camera is looking at a different room. The panel also has a result line.
	if guest:
		var gap := Rect2(Vector2(_home.kitchen_panel.position.x - extent.x - 18,
			_home.kitchen_panel.position.y + 26 + _pop),extent)
		if area.encloses(gap) and not _blocked(gap,obstacles):
			position = gap.position.round()
			if _tail != 2:
				_tail = 2
				queue_redraw()
			return true
	return false


func _blocked(rect: Rect2, obstacles: Array) -> bool:
	for obstacle: Rect2 in obstacles:
		if rect.grow(6).intersects(obstacle):
			return true
	return false


func _box(rect: Rect2, color: Color) -> void:
	# Three steps of four pixels keep the silhouette crisp at desktop scale.
	for i in 3:
		var offset := Vector2(4*i,8-4*i)
		draw_rect(Rect2(rect.position + offset,rect.size - 2*offset),color)


func _draw() -> void:
	var invite := not _target.is_empty()
	var accent := GOLD if invite else MINT
	var face := Color("#fff6d9") if invite else CREAM
	var line := Color("#178474") if _hover else EDGE
	var frame := Rect2(Vector2.ZERO,size)
	_box(Rect2(Vector2(2,4),size),Color(0.06,0.2,0.26,0.23))
	_box(frame,line)
	_box(frame.grow(-2),accent)
	_box(Rect2(Vector2(2,2),size - Vector2(4,8)),face)
	if _tail == 0:
		for i in 3:
			var at := Vector2(_tip-8+i*2,size.y-3+i*4)
			draw_rect(Rect2(at,Vector2(16-4*i,5)),line)
			draw_rect(Rect2(at+Vector2(2,-2),Vector2(12-4*i,5)),accent)
	elif _tail in [-1,1]:
		for i in 3:
			var at := Vector2(-4*i-3 if _tail > 0 else size.x+4*i-2,HALF-8+i*2)
			draw_rect(Rect2(at,Vector2(5,16-i*4)),line)
			draw_rect(Rect2(at+Vector2(_tail*2,2),Vector2(5,12-i*4)),accent)
	Icons.draw(self,_icon,Vector2(11,9),2,_phase)
	if not _shown.is_empty():
		draw_string(_font,Vector2(52,31),_shown,HORIZONTAL_ALIGNMENT_LEFT,-1,17,INK)
	if invite:
		if _full:
			var left := size.x-36
			draw_rect(Rect2(left,13,23,23),accent)
			for i in 5:
				draw_rect(Rect2(left+12-abs(i-2)*2+int(_hover),18+i*3,4,3),EDGE)
		else:
			draw_rect(Rect2(40,-3,14,18),EDGE)
			draw_rect(Rect2(42,-1,10,14),GOLD)
			draw_rect(Rect2(46,1,2,6),EDGE)
			draw_rect(Rect2(46,9,2,2),EDGE)
