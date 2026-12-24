extends Node3D

## Main controller for 矿泉水的家 (Kuangquanshui's Home).
## Implements the Bright Daylight Voxel Art Bible:
## - Mobile + Metal + Filmic + 64px 1D LUT + warm-cream ProceduralSkyMaterial
## - 20-degree Telephoto Perspective Isometric Camera (clean shadows, zero ortho clipping)
## - Live hot-reload of room_layout.json, Time Rewind, AI Room Redesign, and macOS Desktop mode.

var room_builder: RoomBuilder
var pathfinder: RoomGridPathfinder
var character: VoxelCharacter
var autonomy: AutonomyController
var data_bridge: DataBridge
var http_bridge: RoomHTTPBridge
var desktop_mode: MacOSDesktopMode
var hud: RoomHUD
var _status_indicator: StatusIndicator
var _tray_menu: PopupMenu
var _zone_tray: PopupMenu
const ChildProcess := preload("res://scripts/integrations/child_process.gd")
const HomeZones := preload("res://scripts/voxel/home_zones.gd")
const HouseView := preload("res://scripts/voxel/house_view.gd")
var _house: HouseView
var _house_zoom := 1.0
var _view_room := ""
var _zone_views: Array[Dictionary] = []
var _zone_anchor := ""
var showcase := preload("res://scripts/ui/work_showcase.gd").new()
var activity_view := preload("res://scripts/ui/activity_view.gd").new()

var home_clock := preload("res://scripts/ui/home_clock.gd").new()
var _next_clock_poll := 0
var cottage_views := preload("res://scripts/ui/cottage_views.gd").new()
var audience_panel := preload("res://scripts/ui/audience_panel.gd").new()
var resident_screen:=preload("res://scripts/ui/resident_screen.gd").new()
var privacy_veil := preload("res://scripts/ui/privacy_veil.gd").new()
var _veil_layer := CanvasLayer.new()
var _detail_layer := CanvasLayer.new()
var _gallery := CanvasLayer.new()
var _public_view := false
var _wallpaper_active := false
var spot := preload("res://scripts/integrations/spot_invite.gd").new()
var handplay := preload("res://scripts/ui/handplay.gd").new()
var fixture_bubble:=preload("res://scripts/ui/fixture_bubble.gd").new()
var play_dock:=preload("res://scripts/ui/play_dock.gd").new()
var spot_card := preload("res://scripts/ui/spot_card.gd").new()
var life_sidebar := preload("res://scripts/ui/life_sidebar.gd").new()
var desktop_toolbar := preload("res://scripts/ui/desktop_toolbar.gd").new()
var _need_reserve := 0.0
const ART_MENU := 28
const WORKSHOP_MENU := 29
const DESK_MENU := 30
const BOOKS_MENU := 31
const HOME_MENU := 32
var workshop_panel := preload("res://scripts/ui/workshop_panel.gd").new()
var art_studio := preload("res://scripts/integrations/art_studio.gd").new()
var invitation := preload("res://scripts/integrations/work_invitation.gd").new()
var art_panel := preload("res://scripts/ui/art_panel.gd").new()
const FOYER_MENU := 26
const UI_SCALE_MENU := 27
var objects := preload("res://scripts/integrations/living_objects.gd").new()
var foyer := preload("res://scripts/integrations/foyer.gd").new()
var doorstep := preload("res://scripts/desktop/doorstep.gd").new()
var company := preload("res://scripts/integrations/quiet_company.gd").new()
var company_panel := preload("res://scripts/ui/company_panel.gd").new()
var goal_panel := preload("res://scripts/ui/goal_panel.gd").new()
var api_panel := preload("res://scripts/ui/api_panel.gd").new()
var foyer_panel := preload("res://scripts/ui/foyer_panel.gd").new()
const NEED_STRIP_MENU := 21
const KITCHEN_MENU := 22
const BUBBLE_MENU := 23
const APPEARANCE_MENU := 25
const Looks := preload("res://scripts/integrations/appearance.gd")
var _fitting_camera := {}
var _fitting_clock := ""
var _fitting_classic := false
var appearance := Looks.new()
var appearance_panel := preload("res://scripts/ui/appearance_panel.gd").new()
var appearance_view := preload("res://scripts/voxel/appearance_view.gd").new()
const LoungeRoom := preload("res://scripts/integrations/lounge_room.gd")
var lounge: LoungeRoom
var lounge_panel := preload("res://scripts/ui/lounge_panel.gd").new()
var life_bubble := preload("res://scripts/ui/life_bubble.gd").new()
const KitchenSession := preload("res://scripts/integrations/kitchen_session.gd")
var kitchen_panel := preload("res://scripts/ui/kitchen_panel.gd").new()
var _return_to_wallpaper := false
var _invite_until := 0
var _inspected_room := ""
var _inspected_visit_until := 0
var _visual_style: String = "upgraded" # "upgraded" (default sea-salt daylight) | "classic" (original fallback)
var _night_backdrop := -1.0
var _night_weight := 0.0
var _evening := false
var _backdrop_mesh: MeshInstance3D = null

var _camera_pivot: Node3D
var _camera: Camera3D
var _sun_light: DirectionalLight3D
var _fill_light: DirectionalLight3D
var _room_lamp: OmniLight3D
var _world_env: WorldEnvironment
var _sky_mat: ProceduralSkyMaterial

var _orbit_yaw: float = 45.0
var _orbit_pitch: float = -35.264
var _cam_distance: float = 34.0 # Telephoto FOV=20° distance framing 10x10 room + north terrace
var camera_follow_character: bool = false # Free room view by default; toggle to smoothly follow character without teleporting!
var _orbit_button := MOUSE_BUTTON_NONE
var _is_panning := false
var _pan_reserve := false
var _is_dragging_window: bool = false
var _drag_window_offset: Vector2i = Vector2i.ZERO

const LOCAL_TIME := 3
var _lighting_mode := LOCAL_TIME # 0 day, 1 dawn, 2 dusk, 3 local time, 4 night
var _redesign_preset: int = 0
var _snapshots: Array[Dictionary] = []
var _is_live_mode: bool = true
var _live_layout: Dictionary = {}


func _ready() -> void:
	randomize()
	home_clock.read_local(Time.get_datetime_dict_from_system(false))
	_setup_environment_and_lights()
	_setup_camera()
	_setup_systems()
	hud.add_child(life_bubble)
	hud.move_child(life_bubble,0)
	life_bubble.setup(self)
	character.use_screen_bubble()
	_detail_layer.layer = 4
	add_child(_detail_layer)
	_detail_layer.add_child(activity_view)
	activity_view.setup(character, autonomy, room_builder)
	activity_view.expanded_changed.connect(func(is_exp: bool) -> void:
		if _tray_menu != null:
			var exp_idx := _tray_menu.get_item_index(19)
			if exp_idx >= 0:
				_tray_menu.set_item_checked(exp_idx, is_exp)
	)
	_gallery.layer = 3
	add_child(_gallery)
	_gallery.add_child(showcase)
	showcase.setup(autonomy, hud)
	var audience := CanvasLayer.new()
	audience.layer = 2
	add_child(audience)
	audience.add_child(audience_panel)
	audience_panel.setup(autonomy, hud)
	_veil_layer.layer = 100
	add_child(_veil_layer)
	_veil_layer.add_child(privacy_veil)
	privacy_veil.setup(audience_panel)
	privacy_veil.visibility_changed.connect(_check_need_panel)
	character.visibility_changed.connect(_check_need_panel)
	hud.need_panel.visibility_changed.connect(_sync_need_menu)
	var kitchen_layer := CanvasLayer.new()
	kitchen_layer.layer = 6
	add_child(kitchen_layer)
	kitchen_layer.add_child(desktop_toolbar)
	desktop_toolbar.selected.connect(_desktop_action)
	kitchen_layer.add_child(home_clock)
	home_clock.resume_requested.connect(_resume_local_light)
	kitchen_layer.add_child(cottage_views)
	cottage_views.selected.connect(_cottage_action)
	life_sidebar.live_view=preload("res://scripts/ui/life_now.gd").new()
	life_sidebar.add_child(life_sidebar.live_view)
	kitchen_layer.add_child(life_sidebar)
	kitchen_layer.add_child(play_dock)
	kitchen_layer.add_child(fixture_bubble)
	kitchen_layer.add_child(spot_card)
	kitchen_layer.add_child(handplay)
	life_sidebar.selected.connect(_side_action)
	kitchen_layer.add_child(kitchen_panel)
	kitchen_panel.dismiss()
	kitchen_panel.order_requested.connect(_on_kitchen_order)
	kitchen_panel.visibility_changed.connect(_on_kitchen_visibility)
	kitchen_layer.add_child(lounge_panel)
	lounge_panel.dismiss()
	lounge_panel.order_requested.connect(_on_lounge_order)
	lounge_panel.visibility_changed.connect(_on_lounge_visibility)
	kitchen_layer.add_child(workshop_panel)
	workshop_panel.visibility_changed.connect(_on_studio_visibility)
	workshop_panel.view_requested.connect(_view_workshop_room)
	kitchen_layer.add_child(art_panel)
	art_panel.visibility_changed.connect(_on_studio_visibility)
	art_panel.view_requested.connect(_view_easel)
	art_panel.gallery_requested.connect(_open_gallery)
	objects.wall_changed.connect(workshop_panel.gallery.refresh)
	for panel in [goal_panel,api_panel,company_panel]:
		kitchen_layer.add_child(panel)
		panel.visibility_changed.connect(_on_foyer_visibility)
	kitchen_layer.add_child(foyer_panel)
	foyer_panel.visibility_changed.connect(_on_foyer_visibility)
	kitchen_layer.add_child(appearance_panel)
	appearance_panel.preview_requested.connect(_preview_appearance)
	appearance_panel.closed.connect(_close_appearance)
	appearance_panel.frame_requested.connect(_frame_appearance)
	appearance_panel.turned.connect(func(delta:float):
		if _fitting_camera.is_empty() or not _can_offer_appearance(): return
		_orbit_yaw=wrapf(_orbit_yaw+delta,-180.,180.)
		_update_camera_transform())
	_set_public_view("--audience" in OS.get_cmdline_user_args())
	_visual_style = "classic" if "--classic" in OS.get_cmdline_user_args() else "upgraded"
	VoxelFurnitureLibrary.visual_style = _visual_style
	_setup_macos_menu_bar()
	_setup_backdrop_plane()
	_load_initial_room()
	_setup_kitchen()
	_setup_lounge()
	if room_builder.current_layout.get("home_suite") == 1:
		appearance.setup()
		appearance.allowed = _can_offer_appearance
		appearance.changed.connect(_on_appearance_change)
		if autonomy.kitchen != null:
			autonomy.kitchen.appearance = appearance
			art_studio.setup(self)
			autonomy.kitchen.art_studio = art_studio
			objects.setup(self)
			autonomy.kitchen.objects = objects
			var screen_layer:=CanvasLayer.new()
			screen_layer.layer=125
			add_child(screen_layer)
			screen_layer.add_child(resident_screen)
			resident_screen.setup(self)
			autonomy.kitchen.resident_screen=resident_screen
			invitation.setup(self)
			autonomy.kitchen.invitation=invitation
			company.setup(self)
			spot.setup(self)
			doorstep.setup(self)
			autonomy.kitchen.doorstep=doorstep
			autonomy.kitchen.company=company
			workshop_panel.objects=objects
			foyer.setup(self)
			autonomy.kitchen.foyer = foyer
	set_visual_style(_visual_style, false)
	# Launch directly into true macOS Desktop Wallpaper mode (covers entire desktop at kCGDesktopWindowLevel)
	if _house.active and _visual_style == "upgraded" and DisplayServer.get_name() != "headless":
		_focus_zone(1)
	call_deferred("_enter_initial_wallpaper_mode")


func _setup_environment_and_lights() -> void:
	_world_env = WorldEnvironment.new()
	var env := Environment.new()
	env.background_mode = Environment.BG_COLOR
	env.background_color = Color("#D6EAF4") # Sea-salt sky blue canvas

	# ProceduralSkyMaterial with warm cream ground bounce so undersides stay bright & clean
	_sky_mat = ProceduralSkyMaterial.new()
	_sky_mat.sky_top_color = Color("#8CC5F2")
	_sky_mat.sky_horizon_color = Color("#E7F2F8")
	_sky_mat.ground_horizon_color = Color("#F4EDE2")
	_sky_mat.ground_bottom_color = Color("#E8DFD1")
	var sky := Sky.new()
	sky.sky_material = _sky_mat
	env.sky = sky
	env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
	env.ambient_light_sky_contribution = 0.85
	env.ambient_light_energy = 0.52

	# Filmic Tonemap + 64px 1D LUT (anti-graying recipe for Mobile + Metal)
	env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
	env.tonemap_exposure = 0.72
	env.tonemap_white = 1.8

	env.glow_enabled = true
	env.glow_hdr_threshold = 1.15
	env.glow_intensity = 0.25
	env.glow_bloom = 0.03
	env.glow_blend_mode = Environment.GLOW_BLEND_MODE_SCREEN

	env.adjustment_enabled = true
	env.adjustment_brightness = 1.03
	env.adjustment_contrast = 1.04
	env.adjustment_saturation = 1.08
	var lut_grad := Gradient.new()
	lut_grad.offsets = PackedFloat32Array([0.0, 0.5, 1.0])
	lut_grad.colors = PackedColorArray([Color("#1C2538"), Color("#828280"), Color("#FFFDF7")])
	var lut_tex := GradientTexture1D.new()
	lut_tex.width = 64
	lut_tex.gradient = lut_grad
	env.adjustment_color_correction = lut_tex

	_world_env.environment = env
	add_child(_world_env)

	# Primary crisp warm afternoon sun angled through the north-east window
	_sun_light = DirectionalLight3D.new()
	_sun_light.name = "SunLight"
	_sun_light.rotation_degrees = Vector3(-44.0, 38.0, 0.0)
	_sun_light.light_color = Color("#FFF6E5")
	_sun_light.light_energy = 1.35
	_sun_light.shadow_enabled = true
	_sun_light.shadow_bias = 0.04
	_sun_light.shadow_opacity = 0.55 # Soft, airy shadows — never black!
	add_child(_sun_light)

	# Subtle cool sky bounce fill from opposite side (no shadow)
	_fill_light = DirectionalLight3D.new()
	_fill_light.name = "SkyBounceFill"
	_fill_light.rotation_degrees = Vector3(-30.0, -135.0, 0.0)
	_fill_light.light_color = Color("#D6ECFA")
	_fill_light.light_energy = 0.32
	_fill_light.shadow_enabled = false
	add_child(_fill_light)

	# Gentle warm interior lamp (subtle boost for Golden Afternoon)
	_room_lamp = OmniLight3D.new()
	_room_lamp.name = "WarmRoomLamp"
	_room_lamp.position = Vector3(5.0, 3.0, 5.0)
	_room_lamp.omni_range = 10.0
	_room_lamp.light_color = Color("#FFE6B8")
	_room_lamp.light_energy = 0.18
	_room_lamp.shadow_enabled = false
	add_child(_room_lamp)


func _setup_camera() -> void:
	_camera_pivot = Node3D.new()
	_camera_pivot.name = "CameraPivot"
	_camera_pivot.position = Vector3(5.0, 0.9, 4.6)
	add_child(_camera_pivot)

	# 20-degree Telephoto Perspective Isometric Rig (clean miniature look + crisp shadows)
	_camera = Camera3D.new()
	_camera.name = "TelephotoIsoCamera"
	_camera.projection = Camera3D.PROJECTION_PERSPECTIVE
	_camera.fov = 20.0
	_camera.near = 4.0
	_camera.far = 90.0
	_camera_pivot.add_child(_camera)
	_update_camera_transform()
	get_viewport().size_changed.connect(_on_camera_resize)


func _process(delta: float) -> void:
	# Poll using monotonic ticks, but always read a fresh local civil date.
	# A wake or time-zone jump must not replay any missed minutes.
	var ticks := Time.get_ticks_msec()
	if ticks >= _next_clock_poll:
		_next_clock_poll = ticks + 1000
		_refresh_clock(Time.get_datetime_dict_from_system(false))
		home_clock.ambience.listen(home_clock.sky,not _is_live_mode or autonomy.is_silent() or company.mode!="available" or audience_panel.privacy_veil)
	objects.sync_wall(delta)
	if doorstep.active(): doorstep.tick(delta)
	if objects._ready: objects.friend.tick(self,objects._state.get("friend",{}),delta)
	if company.ready:
		company.tick()
	if lounge != null:
		lounge.tick(delta)
	if hud.need_panel.visible or kitchen_panel.visible or lounge_panel.visible or appearance_panel.visible or workshop_panel.visible or art_panel.visible or api_panel.visible or company_panel.visible or goal_panel.visible or foyer_panel.visible:
		_check_need_panel()
	if kitchen_panel.visible and _invite_until > 0 and Time.get_unix_time_from_system() >= _invite_until:
		_refresh_kitchen()
	if hud.need_panel.pinned or _need_reserve > 0:
		var reserve := 0.0
		if hud.need_panel.pinned:
			hud.need_panel.avoid_cards(audience_panel.bottom_margins())
			var height := get_viewport().get_visible_rect().size.y
			reserve = clampf(1.0 - hud.need_panel.position.y / maxf(1, height), 0.0, 0.45)
		if not is_equal_approx(_need_reserve, reserve):
			_need_reserve = reserve
			_update_camera_transform()
	if _house != null and _house.changed(delta):
		_refresh_neighbors()
	if not resident_screen.blocked and not _wallpaper_active and get_window().has_focus() and not (Input.is_key_pressed(KEY_CTRL)
			or Input.is_key_pressed(KEY_ALT) or Input.is_key_pressed(KEY_META)):
		var keys := Vector2(float(Input.is_physical_key_pressed(KEY_D))-float(Input.is_physical_key_pressed(KEY_A)),
				float(Input.is_physical_key_pressed(KEY_S))-float(Input.is_physical_key_pressed(KEY_W)))
		if not keys.is_zero_approx():
			_pan_view(keys,delta)
	if camera_follow_character and character != null and _camera_pivot != null:
		var target := _follow_target()
		_camera_pivot.position = _camera_pivot.position.lerp(target, 1.0 - exp(-6.5 * delta))
		if _house != null and _house.active:
			var distance := maxf(28.0, _house_zoom * 18.5) if character._private_use else _house_zoom * 18.5
			if not is_equal_approx(_cam_distance, distance):
				_cam_distance = distance
				_update_camera_transform()
	_cut_walls()
	_sync_desktop_toolbar()
	if _wallpaper_active and ClassDB.class_exists(&"MacWallpaperBridge"):
		if ClassDB.class_has_method(&"MacWallpaperBridge", &"poll_desktop_scroll"):
			var steps := int(ClassDB.class_call_static(&"MacWallpaperBridge", &"poll_desktop_scroll"))
			if steps != 0:
				_zoom_camera(clampf(-steps/1024.0,-4,4))
		if ClassDB.class_has_method(&"MacWallpaperBridge", &"poll_desktop_drag"):
			var motion := int(ClassDB.class_call_static(&"MacWallpaperBridge", &"poll_desktop_drag"))
			if motion != 0:
				_wallpaper_drag(motion)
		if ClassDB.class_has_method(&"MacWallpaperBridge", &"poll_desktop_orbit"):
			var rotation_delta := int(ClassDB.class_call_static(&"MacWallpaperBridge", &"poll_desktop_orbit"))
			if rotation_delta != 0:
				_wallpaper_drag(rotation_delta, true)
		if ClassDB.class_has_method(&"MacWallpaperBridge", &"poll_desktop_click"):
			var packed := int(ClassDB.class_call_static(&"MacWallpaperBridge", &"poll_desktop_click"))
			if packed >= 0:
				_wallpaper_click(packed)


func _sync_desktop_toolbar() -> void:
	var allowed := _can_view_need_panel(true) and character.visible and not _return_to_wallpaper \
			and not kitchen_panel.visible and not lounge_panel.visible and not appearance_panel.visible and not workshop_panel.visible and not art_panel.visible and not company_panel.visible and not goal_panel.visible and not api_panel.visible and not foyer_panel.visible \
			and not (activity_view.visible and activity_view.expanded) and not (hud.need_panel.visible and not hud.need_panel.pinned)
	life_sidebar.sync(allowed,self)
	play_dock.sync(self,allowed)
	hud.compact(play_dock.visible or appearance_panel.visible)
	desktop_toolbar.sync(allowed and not play_dock.visible, _wallpaper_active)
	spot_card.sync(self)
	handplay.sync(self)
	fixture_bubble.sync(self)
	cottage_views.sync(allowed and not play_dock.visible,self)
	home_clock.sync(play_dock if play_dock.visible else cottage_views, _uses_local_light())


func _cottage_action(choice: String) -> void:
	_sync_desktop_toolbar()
	if not cottage_views.visible: return
	match choice:
		"门厅": _view_entry()
		"跟随": _focus_zone(1)
		"全屋": _focus_zone(0)
		"左转": _rotate_view(30.0, 0.0)
		"右转": _rotate_view(-30.0, 0.0)
		"夜景","日景":
			appearance_view.use_clock(self)
			_lighting_mode = 4 if choice == "夜景" else 0
			_apply_lighting()
			_cut_walls()
	_sync_desktop_toolbar()


func _desktop_action(index: int) -> void:
	_sync_desktop_toolbar()
	if desktop_toolbar.visible and index==7:
		play_dock.simple=true
		_sync_desktop_toolbar()
		return
	if desktop_toolbar.visible and index in [0,1,2,3,4,5,6]:
		_on_tray_menu_id_pressed([KITCHEN_MENU,FOYER_MENU,ART_MENU,WORKSHOP_MENU,DESK_MENU,BOOKS_MENU,HOME_MENU][index])
		_sync_desktop_toolbar()


func _side_action(action: String) -> void:
	_sync_desktop_toolbar()
	if not life_sidebar.visible:
		return
	match action:
		"mode": _on_tray_menu_id_pressed(1 if _wallpaper_active else 0)
		"size": _toggle_ui_size()
		"目标": _open_private_panel(goal_panel)
		"安静共处": _open_private_panel(company_panel)
		"贴纸":
			_open_private_panel(company_panel)
			if company_panel.visible: company_panel.play()
		"她的请求": _toggle_art()
		"她的分享": _toggle_art(true)
		"同桌","客厅","礼物":
			if action not in life_sidebar._letters: return
			if autonomy.kitchen==null or lounge==null: return
			var current:Dictionary=autonomy.kitchen.ledger._state
			if action not in life_sidebar._waiting(current,lounge.ledger._state,Time.get_unix_time_from_system()): return
			match action:
				"同桌":
					_toggle_kitchen()
					if kitchen_panel.visible: kitchen_panel.show_notice("invite")
				"客厅": _toggle_lounge(true)
				"礼物":
					var uid:String=current.market.outgoing.uid
					_toggle_workshop(uid)
					if workshop_panel.visible: workshop_panel.browser.show_parcel(uid)
		"通用 OpenAI 接口": _open_private_panel(api_panel)
		"外观": _toggle_appearance()
		"固定需求": _toggle_need_strip()
		"需求":
			if _can_view_need_panel(true):
				if hud.need_panel.pinned: hud.need_panel.dismiss()
				hud.need_panel.toggle()
		"气泡": _on_tray_menu_id_pressed(BUBBLE_MENU)
		"光照": _on_lighting_cycle_pressed()
		"跟随": _focus_zone(1)
		"全屋": _focus_zone(0)
		"左转": _rotate_view(30.0, 0.0)
		"右转": _rotate_view(-30.0, 0.0)
	_sync_desktop_toolbar()


func _wallpaper_click(packed: int) -> void:
	if resident_screen.blocked or not _wallpaper_active or kitchen_panel.visible or lounge_panel.visible or appearance_panel.visible or workshop_panel.visible or art_panel.visible or api_panel.visible or company_panel.visible or goal_panel.visible or foyer_panel.visible or privacy_veil.active:
		return
	var point := Vector2((packed >> 16) & 0xFFFF, packed & 0xFFFF) * get_viewport().get_visible_rect().size / 10000.0
	if hud.need_panel.consume(point):
		return
	if handplay.activate(point) or spot_card.activate(point) or fixture_bubble.activate(point) or play_dock.activate(point) or desktop_toolbar.activate(point) or life_sidebar.activate(point) or cottage_views.activate(point) or home_clock.activate(point):
		return
	if audience_panel.visible and audience_panel.handle_desktop_click(point):
		return
	if activity_view.visible and (activity_view.expanded or activity_view._card_rect.has_point(point)):
		activity_view._handle_click_at(point)
		return
	fixture_bubble.close()
	var armed:=play_dock.disarm()
	if _hit_cat(point):
		_tap_cat()
		return
	if _open_entry_at(point): return
	if _open_basket_at(point): return
	if life_bubble.activate(point,true): return
	if character.hit_character(point) and handplay.tap(): return
	if not armed and spot.pick_fixture(point,true): return
	spot.select_at(point,not armed)


func _can_move_camera() -> bool:
	var focus := get_viewport().gui_get_focus_owner()
	return not (resident_screen.blocked or focus is TextEdit or focus is LineEdit or privacy_veil.active or _public_view
			or not _is_live_mode or character._private_use or _is_dragging_window
			or kitchen_panel.visible or lounge_panel.visible or appearance_panel.visible or workshop_panel.visible or art_panel.visible or api_panel.visible or company_panel.visible or goal_panel.visible or foyer_panel.visible
			or (activity_view.visible and activity_view.expanded))


func _can_pan() -> bool:
	return _orbit_button == MOUSE_BUTTON_NONE and _can_move_camera()


func _rotate_view(yaw: float, pitch: float) -> void:
	if not _can_move_camera(): return
	_orbit_yaw = wrapf(_orbit_yaw + yaw, -180.0, 180.0)
	var connected := room_builder.use_connected_shell
	_orbit_pitch = clampf(_orbit_pitch + pitch, -82.0 if connected else -58.0, -18.0 if connected else -20.0)
	_update_camera_transform()


func _wallpaper_drag(packed: int, rotate := false) -> void:
	if not _wallpaper_active: return
	# Signed 16-bit dx/dy in units of 1/10000 screen, including on Retina.
	var dx := (((packed >> 16) & 0xffff) ^ 0x8000) - 0x8000
	var dy := ((packed & 0xffff) ^ 0x8000) - 0x8000
	var motion := Vector2(dx,dy) * get_viewport().get_visible_rect().size / 10000.0
	if rotate:
		_rotate_view(-motion.x * 0.35, -motion.y * 0.25)
	else:
		_drag_view(motion)


func _drag_view(motion: Vector2) -> void:
	if motion.is_zero_approx() or not _can_pan(): return
	# Move the floor under the pointer, keeping the current zoom and heading.
	var scale_y := 2.0 * _cam_distance * tan(deg_to_rad(_camera.fov * 0.5)) / maxf(1.0, get_viewport().get_visible_rect().size.y)
	var slope := maxf(0.3, absf(sin(deg_to_rad(_orbit_pitch))))
	var offset := Vector3(-motion.x, 0, -motion.y / slope).rotated(Vector3.UP, deg_to_rad(_orbit_yaw))
	_set_pan_target(_camera_pivot.position + offset * scale_y)


func _pan_view(keys: Vector2, delta: float) -> void:
	if _wallpaper_active or keys.is_zero_approx() or not _can_pan():
		return
	# Flatten the camera axes onto the floor, so W follows screen-up after orbit.
	var heading := Vector3(keys.x,0,keys.y).normalized().rotated(Vector3.UP,deg_to_rad(_orbit_yaw))
	var step := clampf(_cam_distance*0.22,2.0,16.0)*minf(delta,0.06)
	_set_pan_target(_camera_pivot.position + heading*step)


func _set_pan_target(target: Vector3) -> void:
	if _zone_anchor != "@pan":
		_pan_reserve = _zone_anchor.is_empty() or not _view_room.is_empty()
	var low := Vector3.ZERO
	var high := Vector3(room_builder.grid_w,0,room_builder.grid_d)
	if _house != null and _house.active:
		low = _house._bounds.position - _house.origin
		high = _house._bounds.end - _house.origin
	target.x = clampf(target.x,low.x+0.3,high.x-0.3)
	target.z = clampf(target.z,low.z+0.3,high.z-0.3)
	camera_follow_character = false
	_view_room = ""
	_zone_anchor = "@pan"
	_camera_pivot.position = target
	_update_camera_transform()


func _zoom_camera(amount: float) -> void:
	if kitchen_panel.visible or lounge_panel.visible or appearance_panel.visible or workshop_panel.visible or art_panel.visible or api_panel.visible or company_panel.visible or goal_panel.visible or foyer_panel.visible or privacy_veil.active \
			or character._private_use or (activity_view.visible and activity_view.expanded):
		return
	if room_builder.use_connected_shell and (_zone_anchor.is_empty() or camera_follow_character or not _view_room.is_empty()):
		var limit := 0.49 if camera_follow_character else 0.18
		_house_zoom = clampf(_house_zoom * pow(1.12, amount), limit, 1.8)
		if camera_follow_character:
			_cam_distance = _house_zoom * 18.5
	else:
		if _zone_anchor == "@pan" and _house != null and _house.active:
			_cam_distance = clampf(_cam_distance * pow(1.12, amount),9.0,180.0)
		else:
			_cam_distance = clampf(_cam_distance + amount*1.8, 18.0 if _zone_anchor.is_empty() else 9.0, 52.0)
	_update_camera_transform()


func _update_camera_transform() -> void:
	var reserve := 0.0
	if _house != null and _house.active:
		if _zone_anchor.is_empty() or not _view_room.is_empty():
			var size := get_viewport().get_visible_rect().size
			var distance := _house.fit(_orbit_yaw, _orbit_pitch, size.x/maxf(1.0, size.y), _camera.fov, _view_room)
			reserve = _need_reserve
			_cam_distance = maxf(11.0, distance * _house_zoom / (1.0 - reserve))
		elif _zone_anchor == "@pan" and _pan_reserve:
			reserve = _need_reserve
		_camera.far = maxf(120.0, _cam_distance + 60.0)
		_sun_light.directional_shadow_max_distance = _cam_distance + 24.0
	_camera_pivot.rotation_degrees = Vector3(_orbit_pitch, _orbit_yaw, 0.0)
	_camera.position = Vector3(0.0, 0.0, _cam_distance)
	_camera.h_offset = 0
	_camera.v_offset = 0
	_apply_safe_area_camera_offset()
	if appearance_panel.visible and not _fitting_camera.is_empty():
		var viewport_size := get_viewport().get_visible_rect().size
		var span := _cam_distance * tan(deg_to_rad(_camera.fov*0.5))
		_camera.h_offset += span * viewport_size.x / maxf(viewport_size.y,1) * appearance_panel.width_ratio()
	if reserve > 0.0:
		# The pinned bar already accounts for the Dock. Keep the chosen camera and zoom.
		_camera.v_offset = -0.85 * reserve * _cam_distance * tan(deg_to_rad(_camera.fov / 2.0))
	_cut_walls()


func _cut_walls() -> void:
	if _house != null and _house.active:
		var overview := _zone_anchor.is_empty()
		var target := character.global_position if overview else _camera_pivot.position
		_house.cutaway(_camera, target, overview)
		_house.shell.set_evening(_evening, _night_weight)
	_update_backdrop(_night_weight)


func _update_backdrop(night: float) -> void:
	if _backdrop_mesh == null or _night_backdrop == night: return
	_night_backdrop = night
	var mat := _backdrop_mesh.material_override as ShaderMaterial
	mat.set_shader_parameter("night", night)


func _follow_target() -> Vector3:
	if character._private_use:
		return room_builder.get_room_center()
	return character.global_position + Vector3(0.0, 1.045, 0.0)


func _on_camera_resize() -> void:
	if _house != null and _house.active:
		_update_camera_transform()


func _apply_safe_area_camera_offset() -> void:
	if _camera == null or DisplayServer.get_name() == "headless":
		return
	var screen := DisplayServer.window_get_current_screen()
	var full_size := DisplayServer.screen_get_size(screen)
	var usable := DisplayServer.screen_get_usable_rect(screen)
	if full_size.x <= 0 or full_size.y <= 0:
		return
	var screen_pos := DisplayServer.screen_get_position(screen)
	var full_center := Vector2(screen_pos) + Vector2(full_size) * 0.5
	var usable_center := Vector2(usable.position) + Vector2(usable.size) * 0.5
	var norm_delta := (usable_center - full_center) / Vector2(full_size)
	# Subtle optical shift so diorama sits cleanly centered between Menu Bar and Dock
	var frustum_h := 2.0 * _cam_distance * tan(deg_to_rad(_camera.fov * 0.5))
	var aspect := float(full_size.x) / maxf(float(full_size.y), 1.0)
	_camera.h_offset = -norm_delta.x * frustum_h * aspect * 0.85
	_camera.v_offset = norm_delta.y * frustum_h * 0.85


func _setup_systems() -> void:
	_house = HouseView.new()
	_house.name = "HouseView"
	add_child(_house)
	room_builder = RoomBuilder.new()
	room_builder.name = "RoomBuilder"
	add_child(room_builder)

	pathfinder = RoomGridPathfinder.new()

	character = VoxelCharacter.new()
	character.name = "Kuangquanshui"
	character.position = Vector3(5.5, 0.0, 5.5)
	add_child(character)

	autonomy = AutonomyController.new()
	autonomy.name = "AutonomyController"
	add_child(autonomy)
	data_bridge = DataBridge.new()
	data_bridge.name = "DataBridge"
	add_child(data_bridge)
	data_bridge.layout_hot_reloaded.connect(_on_layout_hot_reloaded)
	data_bridge.integrations_updated.connect(_on_integrations_updated)

	autonomy.setup(room_builder, pathfinder, character, data_bridge)

	http_bridge = RoomHTTPBridge.new()
	http_bridge.name = "RoomHTTPBridge"
	add_child(http_bridge)
	http_bridge.setup(room_builder, character, autonomy, data_bridge)
	http_bridge.house_neighbors = _house.neighbors
	http_bridge.layout_mutated.connect(func(new_layout: Dictionary) -> void:
		_refresh_live_layout(new_layout)
	)
	http_bridge.world_room_switched.connect(func(new_layout: Dictionary, char_grid: Array, _rid: String, _fl: int) -> void:
		var switched := room_builder.active_room_id != _rid
		_refresh_live_layout(new_layout, switched)
		if _is_live_mode and switched:
			if char_grid.size() == 2:
				var target_cell := pathfinder.find_nearest_walkable(Vector2i(int(char_grid[0]), int(char_grid[1])))
				character.global_position = Vector3(float(target_cell.x) + 0.5, 0.0, float(target_cell.y) + 0.5)
			# A local walk already updates world_index. Never attribute its
			# doorway or destination to an earlier completed creative turn.
			if spot.local_token.is_empty():autonomy._persist_active_decision()
	)
	if DisplayServer.get_name() != "headless":
		http_bridge.start_server()

	desktop_mode = MacOSDesktopMode.new()
	desktop_mode.name = "MacOSDesktopMode"
	add_child(desktop_mode)
	desktop_mode.mode_changed.connect(_on_desktop_mode_changed)

	hud = RoomHUD.new()
	hud.name = "RoomHUD"
	add_child(hud)
	hud.ui_size_pressed.connect(_toggle_ui_size)
	hud.zone_selected.connect(_focus_zone)
	hud.snapshot_selected.connect(_on_snapshot_selected)
	hud.return_live_pressed.connect(_on_return_live_pressed)
	hud.save_snapshot_pressed.connect(_on_save_snapshot_pressed)
	hud.invite_to_item_pressed.connect(_on_invite_to_item)
	hud.owner_message_submitted.connect(_on_owner_message_submitted)
	hud.owner_presence_cycled.connect(_on_owner_presence_cycled)

	var dlg_timer := Timer.new()
	dlg_timer.wait_time = 2.5
	dlg_timer.autostart = true
	dlg_timer.timeout.connect(_refresh_dialogue_hud)
	add_child(dlg_timer)
	call_deferred("_refresh_dialogue_hud")

	autonomy.activity_changed.connect(func(info: Dictionary) -> void:
		hud.set_activity(str(info.get("label", "")), autonomy.activity_log)
	)
	autonomy.log_appended.connect(func(_entry: String) -> void:
		hud.set_activity(autonomy.current_activity_name, autonomy.activity_log)
	)


func _load_initial_room() -> void:
	var ws := http_bridge.load_active_world_state()
	if bool(ws.get("ok", false)) and ws.get("layout") is Dictionary and not (ws["layout"] as Dictionary).is_empty():
		_live_layout = ws["layout"]
		_apply_layout(_live_layout, true)
		var cg = ws.get("character_grid", [])
		if cg is Array and cg.size() == 2:
			var sc := pathfinder.find_nearest_walkable(Vector2i(int(cg[0]), int(cg[1])))
			character.global_position = Vector3(float(sc.x) + 0.5, 0.0, float(sc.y) + 0.5)
	else:
		_live_layout = data_bridge.load_room_layout()
		_apply_layout(_live_layout, true)
	autonomy.restore_after_layout_ready()
	_snapshots = data_bridge.list_snapshots()
	hud.set_snapshots(_snapshots, true)
	hud.set_integration_status(data_bridge.status_summary)
	_apply_lighting()


func _refresh_live_layout(layout: Dictionary, switched: bool = false) -> void:
	_live_layout = layout
	if _is_live_mode and (switched or room_builder.current_layout != layout):
		if switched:
			autonomy.leave_room()
		_apply_layout(layout, true, not switched)


func _apply_layout(layout: Dictionary, live: bool, refresh: bool = false) -> void:
	_is_live_mode = live
	if not live:
		life_bubble.clear()
		kitchen_panel.dismiss()
		lounge_panel.dismiss()
		appearance_panel.dismiss()
	var preserved := {}
	if refresh:
		for item in layout.get("items", []):
			var iid := str(item.get("id", ""))
			if room_builder.get_item_config(iid) == item:
				preserved[iid] = room_builder.get_item_state(iid).duplicate(true)
	if not refresh:
		character.finish_greeting()
	var target_id := str(autonomy._pending_task.get("item_id", autonomy.current_item_id))
	if not refresh or not preserved.has(target_id):
		autonomy.cancel_experience()
	autonomy.recording_allowed = live and layout == _live_layout
	autonomy.is_paused = not live
	_refresh_kitchen()
	if live and http_bridge != null:
		room_builder.active_room_id = http_bridge.active_room_id
		room_builder.active_floor = http_bridge.active_floor
	if not appearance_view.light.is_empty() and not live:
		appearance_view.show_in(self,{})
		character.set_appearance("sea","apron")
	var keep_camera := _sync_house(layout, autonomy.recording_allowed)
	room_builder.build_from_layout(layout, preserved)
	if live and _visual_style == "upgraded" and appearance_view.light.is_empty() and appearance.available():
		appearance_view.show_in(self,appearance.snapshot())
	if lounge != null:
		lounge.refresh_layout()
	pathfinder.rebuild_from_layout(layout)
	_refresh_zone_views(layout, keep_camera or (refresh and not room_builder.use_connected_shell))

	var theme_name := str(layout.get("theme", "cozy_wood"))
	_world_env.environment.background_color = VoxelFurnitureLibrary.get_theme_bg_color(theme_name)

	# Keep Kuangquanshui on a valid walkable cell after layout rebuild
	var cur_cell := Vector2i(int(floor(character.global_position.x)), int(floor(character.global_position.z)))
	if not refresh or not pathfinder.is_walkable(cur_cell):
		var safe_cell := pathfinder.find_nearest_walkable(cur_cell)
		character.global_position = Vector3(float(safe_cell.x) + 0.5, 0.0, float(safe_cell.y) + 0.5)
	_apply_lighting()


func _sync_house(layout: Dictionary, live: bool, force := false) -> bool:
	var was_connected := _house.active
	var previous := _house.origin
	room_builder.use_connected_shell = _house.sync(room_builder.active_room_id, layout, live, force)
	if _house.active:
		_room_lamp.position = _house.center() + Vector3.UP * 1.8
		if was_connected:
			# All visible rooms and the camera change origin by the identical amount.
			_camera_pivot.position += previous - _house.origin
			if previous != _house.origin and not _zone_anchor.is_empty() and _zone_anchor != "@pan" and _view_room.is_empty() and not camera_follow_character:
				# Keep a close-up fixed on the old furniture even when it leaves the local item list.
				_zone_anchor = "@fixed"
	else:
		_room_lamp.position = Vector3(5, 3, 5)
		_camera.far = 90.0
		_sun_light.directional_shadow_max_distance = 48.0
	invitation.recheck()
	return was_connected and _house.active


func _refresh_neighbors(force := false) -> void:
	var before := room_builder.use_connected_shell
	var keep := _sync_house(room_builder.current_layout, _is_live_mode and autonomy.recording_allowed, force)
	if before != room_builder.use_connected_shell:
		room_builder._refresh_shell()
	_refresh_zone_views(room_builder.current_layout, keep)
	if lounge != null:
		lounge.refresh_layout()


func _refresh_zone_views(layout: Dictionary, keep_view: bool) -> void:
	var connected := room_builder.use_connected_shell
	_zone_views = _house.views() if connected else HomeZones.views(layout)
	if connected:
		for detail in HomeZones.views(layout):
			detail.title = "本屋 · " + str(detail.title)
			_zone_views.append(detail)
	hud.set_room_title(layout)
	if _backdrop_mesh != null:
		var mat := _backdrop_mesh.material_override as ShaderMaterial
		_backdrop_mesh.position = Vector3(_house.center().x, -0.55, _house.center().z) if connected else Vector3(5,-0.55,5)
		_backdrop_mesh.scale = Vector3(7, 1, 7) if connected else Vector3.ONE
		mat.set_shader_parameter("whole_house", connected)
		if connected:
			mat.set_shader_parameter("rooms", _house.rectangles())
		mat.set_shader_parameter("floor_center", Vector2(room_builder.grid_w, room_builder.grid_d) * 0.5)
		mat.set_shader_parameter("floor_extent", Vector2(room_builder.grid_w, room_builder.grid_d) * 0.5 + Vector2(0.16, 0.16))
	hud.set_zone_views(_zone_views)
	if _zone_tray != null:
		_zone_tray.clear()
		_zone_tray.add_item("全屋俯瞰    V" if connected else "全屋视角", 0)
		for i in _zone_views.size():
			_zone_tray.add_item(_zone_views[i].title, i + 1)
	if keep_view:
		if connected and (_zone_anchor in ["", "@fixed", "@pan"] or camera_follow_character or not _view_room.is_empty()):
			_update_camera_transform()
			return
		if _zone_anchor.is_empty():
			return
		for i in _zone_views.size():
			if _zone_views[i].item_id == _zone_anchor:
				_focus_zone(i + 1)
				return
	_focus_zone(0)


func _focus_zone(index: int) -> void:
	# View controls never send an invitation or touch a pending action.
	if index < 0 or index > _zone_views.size():
		return
	camera_follow_character = false
	_view_room = ""
	_house_zoom = 1.0
	if room_builder.use_connected_shell:
		var choice := _zone_views[index - 1] if index > 0 else {}
		_zone_anchor = choice.get("item_id", "")
		_view_room = choice.get("room_id", "")
		if index == 0 or not _view_room.is_empty():
			_camera_pivot.position = _house.center() if index == 0 else _house.room_box(_view_room).get_center() - _house.origin
			_orbit_pitch = HouseView.FULL_PITCH if index == 0 else -42.0
			_orbit_yaw = HouseView.FULL_YAW if index == 0 else 32.0
			_update_camera_transform()
			return
		if _zone_anchor == "@entry" and _house.shell.entry != null:
			_camera_pivot.position = _house.shell.entry.global_position + Vector3(.56,.10,.82)
			_orbit_pitch = -18.0
			_orbit_yaw = 75.0
			_cam_distance = 10.8
			_update_camera_transform()
			return
		if _zone_anchor == HouseView.FOLLOW:
			camera_follow_character = true
			_camera_pivot.position = _follow_target()
			_orbit_pitch = -21.0
			_orbit_yaw = 13.0
			_house_zoom = .61
			_cam_distance = 28.0 if character._private_use else 18.5 * _house_zoom
			_update_camera_transform()
			return
	if index == 0:
		_zone_anchor = ""
		var center := room_builder.get_room_center()
		var upgraded := _visual_style == "upgraded"
		_camera_pivot.position = center + (Vector3(0, -0.04, 0) if upgraded else Vector3(0, 0.3, -0.4))
		_orbit_pitch = -32.5 if upgraded else -35.264
		_orbit_yaw = 45.0
		var span := (room_builder.grid_w + room_builder.grid_d) / 20.0
		if room_builder.current_layout.get("home_suite") == 1:
			# The walls and character stay life-sized even in the smallest room.
			_cam_distance = 10.0 + span * 26.4
		else:
			_cam_distance = (36.4 if upgraded else 34.0) * maxf(1.0, span)
	else:
		var view := _zone_views[index - 1]
		_zone_anchor = view.item_id
		_camera_pivot.position = view.position
		_orbit_pitch = view.pitch
		_orbit_yaw = view.yaw
		_cam_distance = view.distance
	_update_camera_transform()


func _uses_local_light() -> bool:
	var look: Dictionary = appearance_view.light
	return _lighting_mode == LOCAL_TIME and (appearance_view.old_clock or look.is_empty()
			or (look.get("base") == "sea" and not look.has("colors")))


func _fixed_look() -> bool:
	return not appearance_view.old_clock and not appearance_view.light.is_empty() and not _uses_local_light()


func _light_period() -> String:
	if _uses_local_light(): return home_clock.period if DAYLIGHT.has(home_clock.period) else "sunny"
	if _fixed_look():
		match appearance_view.light.get("base"):
			"moon": return "night"
			"dawn": return "morning"
			"sunset": return "golden"
		return "sunny"
	match _lighting_mode:
		1: return "morning"
		2: return "golden"
		4: return "night"
	return "sunny"


func _refresh_clock(local: Dictionary) -> void:
	if home_clock.read_local(local) and _uses_local_light() and _is_live_mode:
		_apply_lighting()
		_cut_walls()


func _resume_local_light() -> void:
	if not _can_view_need_panel(true) or not home_clock.visible or appearance_panel.visible: return
	home_clock.read_local(Time.get_datetime_dict_from_system(false))
	appearance_view.use_clock(self)
	_lighting_mode = LOCAL_TIME
	_apply_lighting()
	_cut_walls()
	_sync_desktop_toolbar()


# Key color, power, shadow, fill color/power, lamp, ambient color/power,
# sky top, horizon, outside background and the window's painted sky.
const DAYLIGHT := {
	"night": [Color("#93b4fc"),.35,.74,Color("#ffdbb0"),.32,.95,Color("#99abe7"),.27,Color("#1e2956"),Color("#566099"),Color("#36456a"),Color("#33406c")],
	"morning": [Color("#fff0d4"),1.24,.56,Color("#f8e5d8"),.34,.18,Color("#d8e6fc"),.64,Color("#a8d5f2"),Color("#f7ecd5"),Color("#ede0be"),Color("#cbe8f6")],
	"sunny": [Color("#ffedce"),1.10,.80,Color("#fff2ed"),.19,.11,Color("#d8e6fc"),.64,Color("#8cc5f2"),Color("#e7f2f8"),Color("#a1d5ed"),Color("#9fd8fa")],
	"golden": [Color("#ffd6a5"),1.22,.62,Color("#d4dff5"),.34,.30,Color("#d8e6fc"),.64,Color("#9ab8e0"),Color("#f9d8b8"),Color("#e4d3bc"),Color("#fbc698")]
}


func _apply_lighting() -> void:
	var period := _light_period()
	_evening = period == "night"
	_night_weight = 1.0 if _evening else 0.0
	if _fixed_look():
		appearance_view.apply_light(self)
	else:
		var mix_keys := home_clock.light_mix(home_clock.minute) if _uses_local_light() and home_clock.minute>=0 else [period,period,0.0]
		var a: Array = DAYLIGHT[mix_keys[0]]
		var b: Array = DAYLIGHT[mix_keys[1]]
		var t: float = mix_keys[2]
		_night_weight = lerpf(1.0 if mix_keys[0] == "night" else 0.0, 1.0 if mix_keys[1] == "night" else 0.0,t)
		var env := _world_env.environment
		_sun_light.light_color = a[0].lerp(b[0],t)
		_sun_light.light_energy = lerpf(a[1],b[1],t)
		_sun_light.shadow_opacity = lerpf(a[2],b[2],t)
		_fill_light.light_color = a[3].lerp(b[3],t)
		_fill_light.light_energy = lerpf(a[4],b[4],t)
		_room_lamp.light_energy = lerpf(a[5],b[5],t)
		env.ambient_light_color = a[6].lerp(b[6],t)
		env.ambient_light_energy = lerpf(a[7],b[7],t)
		_sky_mat.sky_top_color = a[8].lerp(b[8],t)
		_sky_mat.sky_horizon_color = a[9].lerp(b[9],t)
		env.background_color = a[10].lerp(b[10],t)
		if _uses_local_light() and not home_clock.sky.is_empty():
			var weather:Dictionary=home_clock.sky
			var cloud:float={"晴":0.0,"云":.10,"雨":.22,"雪":.16}[weather.weather]
			_sun_light.light_energy*=1.-cloud
			_sun_light.light_color=_sun_light.light_color.lerp(Color(home_clock.Outside.LEAVES[weather.season]),.08)
			_sky_mat.sky_top_color=_sky_mat.sky_top_color.lerp(Color("#94adc3"),cloud*(1.-_night_weight))
		if _visual_style == "upgraded":
			_sun_light.rotation_degrees = Vector3(-42,110,0)
	# Updating this decorative window rebuilds its mesh. Limit it to phase changes.
	var sky: Color = DAYLIGHT[period][11]
	if room_builder != null and not room_builder.get_item_config("window").is_empty() and room_builder.get_item_state("window").get("sky_color") != sky:
		room_builder.update_item_state("window", {"sky_color":sky})


func _setup_kitchen() -> void:
	var world := data_bridge._read_json("res://data/world_index.json")
	if world.get("home_suite") != 1:
		return
	var brain := data_bridge._read_json("res://data/brain_config.json")
	var initial: Dictionary = {}
	if brain.get("kitchen_initial") is Dictionary:
		initial = brain.kitchen_initial.duplicate(true)
	if not initial.has("seed"):
		initial.seed = ("矿泉水/1/" + str(brain.get("persona_summary", ""))).sha256_text()
	autonomy.kitchen = KitchenSession.new()
	# A confirmed, completed meal may still have a valid resident seat.
	var item:=room_builder.get_item_config(autonomy.current_item_id)
	var keep:bool=(item.get("type")=="dining_table" and autonomy.active_decision_status=="completed"
		and spot._same_cell(item.get("interact_cell"),[floori(character.global_position.x),floori(character.global_position.z)]))
	autonomy.kitchen.setup(initial,keep)
	autonomy.kitchen.ledger.changed.connect(_refresh_kitchen, CONNECT_DEFERRED)
	_refresh_kitchen()


func _refresh_kitchen() -> void:
	if autonomy.kitchen == null:
		return
	var view: Dictionary = autonomy.kitchen.ledger.snapshot() if _is_live_mode and autonomy.recording_allowed else {}
	life_bubble.sync_kitchen(view)
	if workshop_panel.visible and workshop_panel.bookshelf.visible:
		workshop_panel.bookshelf._refresh()
	room_builder.set_kitchen_view(view)
	_house.neighbors.set_kitchen_view(view)
	if kitchen_panel.visible:
		var paper: Dictionary = view.get("dining", {}).get("invite", {})
		_invite_until = int(paper.until) if paper.get("status") in ["pending","accepted"] else 0
		var help_until := int(view.get("collab",{}).get("request",{}).get("until",0))
		if help_until > 0 and (_invite_until == 0 or help_until < _invite_until):
			_invite_until = help_until
		objects.illustrate_menu(view)
		kitchen_panel.update_view(view)


func _setup_lounge() -> void:
	if autonomy.kitchen == null or not autonomy.kitchen.available():
		return
	lounge = LoungeRoom.new()
	add_child(lounge)
	lounge.setup(self)
	autonomy.kitchen.lounge = lounge
	life_bubble.setup_cat()


func _can_offer_appearance() -> bool:
	return (_is_live_mode and _visual_style == "upgraded" and _house.active
			and not _public_view and not privacy_veil.active and not character._private_use and character.visible
			and not autonomy.is_paused and autonomy.recording_allowed)


func _open_desk(role: String = "desk") -> void:
	if not objects.available():
		return
	var registry := objects.fixtures()
	for key in registry:
		if registry[key].role==role:
			_toggle_workshop(key)
			return


func _toggle_workshop(uid: String = "") -> void:
	if workshop_panel.visible:
		workshop_panel.dismiss()
		return
	if kitchen_panel.visible or lounge_panel.visible or appearance_panel.visible or api_panel.visible or company_panel.visible or goal_panel.visible or foyer_panel.visible or art_panel.visible \
			or not _can_view_need_panel(true) or not _house.active:
		return
	if _wallpaper_active:
		_return_to_wallpaper = true
		desktop_mode.set_mode(MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE)
	_orbit_button = MOUSE_BUTTON_NONE
	_is_dragging_window = false
	life_bubble.clear()
	workshop_panel.present(_house, http_bridge.world_version)
	if not uid.is_empty():
		workshop_panel.browse(uid)


func _view_workshop_room(rid: String) -> void:
	if not workshop_panel.visible:
		return
	workshop_panel.dismiss()
	for i in _zone_views.size():
		if _zone_views[i].get("room_id") == rid:
			_focus_zone(i+1)
			return


func _open_gallery() -> void:
	if not art_panel.visible or not objects.available() or _find_fixture("photo_wall").is_empty(): return
	art_panel.dismiss()
	_open_desk("gallery")


func _toggle_art(sharing := false) -> void:
	if workshop_panel.visible:
		return
	if art_panel.visible:
		art_panel.dismiss()
		return
	if kitchen_panel.visible or lounge_panel.visible or appearance_panel.visible or api_panel.visible or company_panel.visible or goal_panel.visible or foyer_panel.visible \
			or not _can_view_need_panel(true) or not art_studio.available() or (not sharing and _find_fixture("easel").is_empty()):
		return
	if sharing and not art_panel.share.present(invitation):
		return
	if _wallpaper_active:
		_return_to_wallpaper = true
		desktop_mode.set_mode(MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE)
	_orbit_button = MOUSE_BUTTON_NONE
	_is_dragging_window = false
	life_bubble.clear()
	if sharing:
		art_panel.present_share()
	else:
		art_panel.present(art_studio)


func _find_fixture(kind: String) -> String:
	if _house != null and _house.active:
		for rid in _house.neighbors.layouts:
			for item in _house.neighbors.layouts[rid].items:
				if item.type == kind:
					return rid
	return ""


func _view_easel() -> void:
	if not art_panel.visible or not art_studio.available() or not _house.active:
		return
	var rid := _find_fixture("easel")
	if rid.is_empty():
		return
	var studio: Dictionary = _house.neighbors.layouts[rid]
	for item in studio.get("items",[]):
		if item.get("type") != "easel":
			continue
		var offset := Vector3(item.grid[0]+0.5,1.0,item.grid[1]+0.5)
		art_panel.dismiss()
		camera_follow_character = false
		_view_room = ""
		_zone_anchor = "@pan"
		_camera_pivot.position = _house.neighbors.origins[rid] - _house.origin + offset
		_orbit_yaw = float(item.get("rotation",0)) - 24.0
		_orbit_pitch = -21.0
		_cam_distance = 9.5
		_update_camera_transform()
		return


func _on_studio_visibility() -> void:
	if not workshop_panel.visible and not art_panel.visible and _return_to_wallpaper:
		_return_to_wallpaper = false
		if is_inside_tree() and desktop_mode.current_mode == MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE:
			desktop_mode.set_mode(MacOSDesktopMode.Mode.WALLPAPER_PINNED)


func _open_entry_at(point: Vector2) -> bool:
	if not _house.active or not _can_view_need_panel(true) or not _house.shell.hit_entry(_camera,point):
		return false
	_toggle_foyer()
	return foyer_panel.visible


func _view_entry() -> void:
	if not _house.active or character._private_use or privacy_veil.active or resident_screen.blocked: return
	for i in _zone_views.size():
		if _zone_views[i].item_id == "@entry" or (_house.shell.entry == null and _zone_views[i].get("room_id") == "gallery"):
			_focus_zone(i+1)
			return


func _open_private_panel(panel: Control) -> void:
	if not life_sidebar.visible or not _can_view_need_panel(true): return
	if _wallpaper_active:
		_return_to_wallpaper = true
		desktop_mode.set_mode(MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE)
	_orbit_button = MOUSE_BUTTON_NONE
	_is_dragging_window = false
	life_bubble.clear()
	panel.present(self)


func _toggle_foyer() -> void:
	if company_panel.visible or goal_panel.visible or api_panel.visible or art_panel.visible or workshop_panel.visible:
		return
	if foyer_panel.visible:
		foyer_panel.dismiss()
		return
	if kitchen_panel.visible or lounge_panel.visible or appearance_panel.visible or not _can_view_need_panel(true) or not foyer.available() or _find_fixture("photo_wall").is_empty():
		return
	if _wallpaper_active:
		_return_to_wallpaper = true
		desktop_mode.set_mode(MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE)
	_orbit_button = MOUSE_BUTTON_NONE
	_is_dragging_window = false
	life_bubble.clear()
	foyer_panel.present(foyer)


func _on_foyer_visibility() -> void:
	if not company_panel.visible and not goal_panel.visible and not api_panel.visible and not foyer_panel.visible and _return_to_wallpaper:
		_return_to_wallpaper = false
		if is_inside_tree() and desktop_mode.current_mode == MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE:
			desktop_mode.set_mode(MacOSDesktopMode.Mode.WALLPAPER_PINNED)


func _toggle_ui_size() -> void:
	var window := get_window()
	var enlarge := not hud.reading_mode
	var physical := Vector2(window.size)
	var limit := minf(physical.x/1024,physical.y/575)
	window.content_scale_factor = clampf(limit,1.0,1.4) if enlarge else 1.0
	hud.set_reading_mode(enlarge)
	if _tray_menu != null:
		_tray_menu.set_item_checked(_tray_menu.get_item_index(UI_SCALE_MENU),enlarge)


func _toggle_appearance(quick:=false) -> void:
	if company_panel.visible or goal_panel.visible or api_panel.visible or foyer_panel.visible or art_panel.visible or workshop_panel.visible:
		return
	if appearance_panel.visible:
		appearance_panel.dismiss()
		return
	if kitchen_panel.visible or lounge_panel.visible or not appearance.available() or not _can_view_need_panel(true):
		return
	if not _house.active or not character.visible:
		return
	_fitting_clock = appearance.snapshot().light if appearance_view.old_clock else ""
	_fitting_classic = _visual_style == "classic"
	if _fitting_classic:
		set_visual_style("upgraded")
		if _tray_menu:
			_tray_menu.set_item_checked(_tray_menu.get_item_index(18),true)
	if _wallpaper_active:
		_return_to_wallpaper = true
		desktop_mode.set_mode(MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE)
	_orbit_button = MOUSE_BUTTON_NONE
	_is_dragging_window = false
	appearance_panel.present(appearance, _view_room if _view_room in Looks.ROOMS else room_builder.active_room_id)
	if quick: appearance_panel.fast_open()


func _frame_appearance(rid: String) -> void:
	if not appearance_panel.visible or not _can_offer_appearance():
		return
	if _fitting_camera.is_empty():
		_fitting_camera = {"center":_camera_pivot.position+_house.origin,"origin":_house.origin,"yaw":_orbit_yaw,
				"pitch":_orbit_pitch,"distance":_cam_distance,"follow":camera_follow_character,
				"anchor":_zone_anchor,"room":_view_room,"zoom":_house_zoom}
	if rid == "@portrait":
		camera_follow_character = true
		_zone_anchor = HouseView.FOLLOW
		_view_room = ""
		_house_zoom = 8.1 / 18.5
		_cam_distance = 8.1
		_camera_pivot.position = _follow_target()
		_orbit_pitch = -15
		_orbit_yaw = rad_to_deg(character.rotation.y) + 9
	else:
		_focus_zone(0 if rid == "*" else HouseView.ROOMS.find(rid)+2)
		_house_zoom = 1.0 / (1.0 - appearance_panel.width_ratio())
	_update_camera_transform()


func _restore_fitting_camera() -> void:
	if _fitting_camera.is_empty():
		return
	var saved := _fitting_camera
	_fitting_camera = {}
	if not _house.active:
		_camera.h_offset = 0
		return
	_orbit_pitch = saved.pitch
	_orbit_yaw = saved.yaw
	_cam_distance = saved.distance
	camera_follow_character = saved.follow
	_view_room = saved.room
	_house_zoom = saved.zoom
	_zone_anchor = saved.anchor
	if saved.origin != _house.origin and not camera_follow_character and not _zone_anchor.is_empty() and _view_room.is_empty():
		_zone_anchor = "@fixed"
	_camera_pivot.position = _follow_target() if camera_follow_character else saved.center - _house.origin
	_update_camera_transform()


func _preview_appearance(state: Dictionary) -> void:
	if appearance_panel.visible and _can_offer_appearance():
		appearance_view.show_in(self,state)


func _on_appearance_change() -> void:
	# A new resident choice wins over any unconfirmed local preview.
	_fitting_classic = false
	if appearance_panel.visible:
		appearance_panel.dismiss()
	elif _is_live_mode and _visual_style == "upgraded":
		appearance_view.show_in(self,appearance.snapshot())


func _close_appearance() -> void:
	_restore_fitting_camera()
	if _fitting_classic:
		_fitting_classic = false
		set_visual_style("classic")
		if _tray_menu:
			_tray_menu.set_item_checked(_tray_menu.get_item_index(18),false)
	elif _is_live_mode and _visual_style == "upgraded":
		var current := appearance.snapshot()
		appearance_view.show_in(self,current)
		if _fitting_clock == current.light:
			appearance_view.use_clock(self)
			_apply_lighting()
	_fitting_clock = ""
	if _return_to_wallpaper:
		_return_to_wallpaper = false
		if is_inside_tree() and desktop_mode.current_mode == MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE:
			desktop_mode.set_mode(MacOSDesktopMode.Mode.WALLPAPER_PINNED)


func _toggle_lounge(notice := false) -> void:
	if company_panel.visible or goal_panel.visible or api_panel.visible or foyer_panel.visible or art_panel.visible or workshop_panel.visible:
		return
	if appearance_panel.visible:
		return
	if lounge_panel.visible:
		lounge_panel.dismiss()
		return
	if kitchen_panel.visible or lounge == null or not lounge.available() or not _can_view_need_panel(true):
		return
	if _wallpaper_active:
		_return_to_wallpaper = true
		desktop_mode.set_mode(MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE)
	_orbit_button = MOUSE_BUTTON_NONE
	_is_dragging_window = false
	lounge_panel.present(lounge.view_for_guest())
	if notice:
		lounge_panel.show_notice()


func _on_lounge_visibility() -> void:
	life_bubble.clear()
	if not lounge_panel.visible and lounge != null:
		lounge.ledger.depart("guest")
		if _return_to_wallpaper:
			_return_to_wallpaper = false
			if is_inside_tree() and desktop_mode.current_mode == MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE:
				desktop_mode.set_mode(MacOSDesktopMode.Mode.WALLPAPER_PINNED)


func _on_lounge_order(order: Dictionary) -> void:
	if not lounge_panel.visible or not _can_use_kitchen() or lounge == null or not lounge.available():
		lounge_panel.dismiss()
		return
	var result := lounge.guest(order)
	if not result.get("ok"):
		lounge.refresh()
	lounge_panel.show_result(result)


func _toggle_kitchen() -> void:
	if company_panel.visible or goal_panel.visible or api_panel.visible or foyer_panel.visible or art_panel.visible or workshop_panel.visible:
		return
	if appearance_panel.visible or lounge_panel.visible:
		return
	if kitchen_panel.visible:
		kitchen_panel.dismiss()
		return
	if autonomy.kitchen == null or not _can_view_need_panel(true):
		return
	if _find_fixture("fridge").is_empty() and _find_fixture("stove").is_empty() and _find_fixture("dining_table").is_empty() and _find_fixture("kitchen_sink").is_empty():
		return
	if _wallpaper_active:
		_return_to_wallpaper = true
		desktop_mode.set_mode(MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE)
	_orbit_button = MOUSE_BUTTON_NONE
	_is_dragging_window = false
	kitchen_panel.present(autonomy.kitchen.ledger.snapshot())
	_refresh_kitchen()


func _on_kitchen_visibility() -> void:
	life_bubble.clear()
	if not kitchen_panel.visible and autonomy.kitchen != null:
		autonomy.kitchen.ledger.depart("guest")
	if not kitchen_panel.visible and _return_to_wallpaper:
		_return_to_wallpaper = false
		if is_inside_tree() and desktop_mode.current_mode == MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE:
			desktop_mode.set_mode(MacOSDesktopMode.Mode.WALLPAPER_PINNED)


func _on_kitchen_order(order: Dictionary) -> void:
	if kitchen_panel.visible and _can_use_kitchen():
		var ledger = autonomy.kitchen.ledger
		var result: Dictionary
		var gesture := ""
		var slot := 0
		if order.get("op") == "prep" and order.get("action") in ["help","arrange"]:
			var scene: Dictionary = ledger.snapshot()
			var request: Dictionary = scene.get("collab",{}).get("request",{})
			gesture = request.get("kind","")
			if order.action == "arrange":
				gesture = "plate"
				slot = 2
			elif gesture == "plate" and scene.plates.size() == 2 and scene.plates[1].id == request.dish:
				slot = 1
		# A cook can use the last ingredient or unshare a recipe in the same frame.
		if order.get("op") == "supply" and not kitchen_panel.matches_refill(ledger.snapshot()):
			result = {"ok":false,"error":"stale_recipe"}
		else:
			result = ledger.supply(order)
		_refresh_kitchen()
		kitchen_panel.show_result(result)
		if result.get("ok") == true:
			life_bubble.feedback(order,gesture)
			if gesture != "":
				VoxelFurnitureLibrary.Amenities.play_collab(room_builder, _house.neighbors, gesture, slot)
		else:
			life_bubble.clear()
	else:
		kitchen_panel.dismiss()


func _can_use_kitchen() -> bool:
	return (not resident_screen.blocked and autonomy.kitchen != null and not _public_view and not privacy_veil.active
			and hud.visible and (_return_to_wallpaper or not hud.is_hud_hidden())
			and _is_live_mode and not autonomy.is_paused and autonomy.recording_allowed and not character._private_use)


func _can_view_need_panel(pinned := false) -> bool:
	return (not resident_screen.blocked and not _public_view and not privacy_veil.active and hud.visible
			and (not hud.is_hud_hidden() or (pinned and _wallpaper_active))
			and _is_live_mode and not autonomy.is_paused and autonomy.recording_allowed and not character._private_use)


func _check_need_panel() -> void:
	if not _can_use_kitchen() or not character.visible:
		if api_panel.visible: api_panel.dismiss()
		if company_panel.visible: company_panel.dismiss()
		if goal_panel.visible: goal_panel.dismiss()
	if workshop_panel.visible and (not _can_use_kitchen() or not character.visible or not _house.active):
		workshop_panel.dismiss()
	if art_panel.visible and (not _can_use_kitchen() or not character.visible or not art_studio.available()):
		art_panel.dismiss()
	if foyer_panel.visible and (not _can_use_kitchen() or not character.visible or not foyer.available()):
		foyer_panel.dismiss()
	if _public_view or privacy_veil.active or character._private_use or not character.visible:
		life_bubble.clear()
		# Visibility changes can occur after this frame's main UI update.
		desktop_toolbar.hide()
		play_dock.hide()
		cottage_views.hide()
		home_clock.hide()
		life_sidebar.hide()
		if character._private_use:
			activity_view.hide()
			activity_view.set_expanded(false)
	if appearance_panel.visible and (not _can_offer_appearance() or not hud.visible or (hud.is_hud_hidden() and not _return_to_wallpaper)):
		appearance_panel.dismiss()
	if lounge_panel.visible and not _can_use_kitchen():
		lounge_panel.dismiss()
	if kitchen_panel.visible and not _can_use_kitchen():
		kitchen_panel.dismiss()
	if not _can_view_need_panel(hud.need_panel.pinned or hud.need_panel.visible):
		hud.need_panel.dismiss()


func _sync_need_menu() -> void:
	if _tray_menu != null:
		_tray_menu.set_item_checked(_tray_menu.get_item_index(NEED_STRIP_MENU), hud.need_panel.pinned)


func _toggle_need_strip() -> void:
	if hud.need_panel.pinned:
		hud.need_panel.dismiss()
	elif _can_view_need_panel(true):
		hud.need_panel.pin(hud.is_hud_hidden())
	_sync_need_menu()


func _notification(what: int) -> void:
	if what in [NOTIFICATION_APPLICATION_PAUSED,NOTIFICATION_WM_CLOSE_REQUEST] and doorstep!=null:
		doorstep.restore()
	if what == NOTIFICATION_APPLICATION_FOCUS_OUT:
		_is_panning = false
		_orbit_button = MOUSE_BUTTON_NONE
		_is_dragging_window = false


func _input(event: InputEvent) -> void:
	# Capture through release even if the pointer crosses a Control.
	if _orbit_button != MOUSE_BUTTON_NONE:
		if event is InputEventMouseButton and event.button_index == _orbit_button and not event.pressed:
			_orbit_button = MOUSE_BUTTON_NONE
		elif event is InputEventMouseMotion:
			var mask := MOUSE_BUTTON_MASK_RIGHT if _orbit_button == MOUSE_BUTTON_RIGHT else MOUSE_BUTTON_MASK_MIDDLE
			if not (event.button_mask & mask) or not _can_move_camera():
				_orbit_button = MOUSE_BUTTON_NONE
				return
			_rotate_view(-event.relative.x * 0.35, -event.relative.y * 0.25)
			get_viewport().set_input_as_handled()
		return
	if not _is_panning: return
	if event is InputEventMouseButton and event.button_index == MOUSE_BUTTON_MIDDLE and not event.pressed:
		_is_panning = false
	elif event is InputEventMouseMotion:
		if not (event.button_mask & MOUSE_BUTTON_MASK_MIDDLE) or not _can_pan():
			_is_panning = false
			return
		_drag_view(event.relative)
		get_viewport().set_input_as_handled()


func _unhandled_input(event: InputEvent) -> void:
	if company_panel.visible or goal_panel.visible or api_panel.visible or foyer_panel.visible or art_panel.visible or workshop_panel.visible:
		return
	if event is InputEventKey and event.pressed and not event.echo and event.keycode in [KEY_C,KEY_K,KEY_B,KEY_M,KEY_P,KEY_T] and event.get_modifiers_mask() == 0:
		var focus := get_viewport().gui_get_focus_owner()
		if not (focus is LineEdit or focus is TextEdit):
			if event.keycode == KEY_T:
				_toggle_workshop()
			elif event.keycode == KEY_P:
				_toggle_art()
			elif event.keycode == KEY_M:
				_toggle_foyer()
			elif event.keycode == KEY_B:
				_toggle_appearance()
			elif event.keycode == KEY_C:
				_toggle_lounge()
			else:
				_toggle_kitchen()
			get_viewport().set_input_as_handled()
			return
	if kitchen_panel.visible or lounge_panel.visible or appearance_panel.visible or workshop_panel.visible or art_panel.visible or api_panel.visible or company_panel.visible or goal_panel.visible or foyer_panel.visible:
		return
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_H:
			hud.toggle_hud_visibility()
		elif event.keycode == KEY_N and event.get_modifiers_mask() == KEY_MASK_SHIFT:
			var focused := get_viewport().gui_get_focus_owner()
			if not (focused is LineEdit or focused is TextEdit):
				_toggle_need_strip()
				get_viewport().set_input_as_handled()
		elif event.keycode in [KEY_V, KEY_F, KEY_N, KEY_G] and event.get_modifiers_mask() == 0:
			var focused := get_viewport().gui_get_focus_owner()
			if focused is LineEdit or focused is TextEdit:
				return
			if event.keycode == KEY_G and room_builder.use_connected_shell:
				_view_entry()
				get_viewport().set_input_as_handled()
			elif event.keycode == KEY_N and _can_view_need_panel(true):
				hud.need_panel.toggle()
				get_viewport().set_input_as_handled()
			elif event.keycode != KEY_N and room_builder.use_connected_shell:
				_focus_zone(1 if event.keycode == KEY_F and not camera_follow_character else 0)
				get_viewport().set_input_as_handled()

	if event is InputEventMouseButton:
		var mb := event as InputEventMouseButton
		if mb.button_index in [MOUSE_BUTTON_WHEEL_UP, MOUSE_BUTTON_WHEEL_DOWN] and mb.pressed:
			if mb.get_modifiers_mask() == 0:
				_zoom_camera((-1.0 if mb.button_index == MOUSE_BUTTON_WHEEL_UP else 1.0) * (mb.factor if mb.factor > 0 else 1.0))
				get_viewport().set_input_as_handled()
		elif mb.button_index in [MOUSE_BUTTON_MIDDLE, MOUSE_BUTTON_RIGHT]:
			if mb.pressed and not _wallpaper_active and _can_move_camera():
				_is_panning = mb.button_index == MOUSE_BUTTON_MIDDLE and not mb.shift_pressed
				_orbit_button = MOUSE_BUTTON_NONE if _is_panning else mb.button_index
				get_viewport().set_input_as_handled()
		elif mb.button_index == MOUSE_BUTTON_LEFT:
			if mb.alt_pressed:
				_is_dragging_window = mb.pressed
				if mb.pressed:
					var mouse_screen := DisplayServer.mouse_get_position()
					_drag_window_offset = mouse_screen - DisplayServer.window_get_position()
			elif mb.pressed:
				if hud.need_panel.consume(mb.position):
					get_viewport().set_input_as_handled()
					return
				if mb.double_click and play_dock.visible: return
				if _hit_cat(mb.position):
					if not mb.double_click:
						_tap_cat()
					get_viewport().set_input_as_handled()
					return
				if life_bubble.hit(mb.position):
					if not mb.double_click:
						life_bubble.activate(mb.position)
					get_viewport().set_input_as_handled()
					return
				if _is_live_mode and autonomy.recording_allowed and character.hit_character(mb.position):
					if not mb.double_click and not handplay.tap() and not _house.active:
						autonomy.greet_viewer(true)
					get_viewport().set_input_as_handled()
				else:
					_try_pick_item(mb.position)

	elif event is InputEventMouseMotion and _is_dragging_window:
		var mouse_screen := DisplayServer.mouse_get_position()
		DisplayServer.window_set_position(mouse_screen - _drag_window_offset)


func _tap_cat()->void:
	if play_dock.visible:
		fixture_bubble.close()
		handplay.dismiss_light()
		play_dock.choose(1)
	else:_toggle_lounge()


func _hit_cat(screen_pos: Vector2) -> bool:
	if lounge == null or not lounge.available() or not _can_view_need_panel(true) or not character.visible:
		return false
	var anchor := lounge.cat.anchor()
	if anchor == null:
		return false
	var point := anchor.global_position + Vector3.UP * 0.22
	if _camera.is_position_behind(point):
		return false
	var center := _camera.unproject_position(point)
	var radius := center.distance_to(_camera.unproject_position(point+_camera.global_basis.y*0.36))
	return screen_pos.distance_to(center) <= maxf(radius,9)


func _open_basket_at(point:Vector2) -> bool:
	if not _house.active or not _can_view_need_panel(true) or not objects.available(): return false
	var holder:=_house.get_node_or_null("DoorBaskets")
	if holder==null: return false
	var start:=_camera.project_ray_origin(point)
	var ray:=_camera.project_ray_normal(point)
	for basket in holder.get_children():
		if not basket.is_visible_in_tree(): continue
		var local:Vector3=basket.to_local(start)
		var direction:Vector3=basket.global_basis.inverse()*ray
		if direction.z>=0 or local.z<=0: continue
		var bounds:=AABB(Vector3(-0.30,0.04,0),Vector3(0.60,0.45,0.23))
		if bounds.intersects_ray(local,direction)==null: continue
		var uid:String=basket.get_meta("rack","")
		var f:Dictionary=objects.fixtures().get(uid,{})
		if f.get("role")!="linen": continue
		for it in _house.neighbors.layouts[f.room_id].items:
			if it.id==f.item_id and fixture_bubble.present(f.room_id,it,true):return true
		_toggle_workshop(uid)
		return true
	return false


func _try_pick_item(screen_pos: Vector2) -> void:
	fixture_bubble.close()
	var armed:=play_dock.disarm()
	if _hit_cat(screen_pos):
		_tap_cat()
		return
	if _open_entry_at(screen_pos): return
	if _open_basket_at(screen_pos): return
	if armed:
		spot.select_at(screen_pos,false)
		return
	var from := _camera.project_ray_origin(screen_pos)
	var dir := _camera.project_ray_normal(screen_pos)
	var space := get_world_3d().direct_space_state
	var query := PhysicsRayQueryParameters3D.create(from, from + dir * _camera.far)
	var hit := space.intersect_ray(query)
	if hit.is_empty():
		if spot.pick_fixture(screen_pos):return
		if spot.select_at(screen_pos,true):return
		if room_builder.use_connected_shell and _zone_anchor.is_empty():
			var rid := _house.floor_at(from, dir)
			if not rid.is_empty():
				for i in _zone_views.size():
					if _zone_views[i].get("room_id") == rid:
						_focus_zone(i + 1)
						break
		return
	var collider = hit.get("collider")
	if collider != null and collider.has_meta("item_id"):
		var item_id := str(collider.get_meta("item_id"))
		var cfg := room_builder.get_item_config(item_id)
		if spot.can_use(room_builder.active_room_id,cfg):
			spot.by_fixture(room_builder.active_room_id,cfg)
			return
		if cfg.get("type")=="rug":
			spot.select_at(screen_pos,true)
			return
		if fixture_bubble.tap(room_builder.active_room_id,cfg):return
		if cfg.get("type") in ["shower","washbasin"]:
			_open_desk("linen")
			return
		var facility := objects.describe(cfg)
		if not facility.is_empty() and facility.role not in ["easel","palette","test","gallery","cookbook"] and objects.available():
			_toggle_workshop(facility.uid)
			return
		if cfg.get("type") == "tool_wall":
			_toggle_workshop()
			return
		if cfg.get("type") in ["easel","paint_bench"] and art_studio.available():
			_toggle_art()
			return
		if cfg.get("type") == "photo_wall":
			var z:float = collider.to_local(hit.position).z + float(cfg.get("footprint",[1,3])[1])*0.5
			if foyer.available() and z >= 0.85 and z <= 1.9 and hit.position.y >= 0.6 and hit.position.y <= 1.3:
				_toggle_foyer()
				return
			if objects.available():
				_toggle_workshop(facility.uid)
				return
		if cfg.get("type") == "sunny_cat":
			return # The cat can walk away from its original furniture collider.
		if lounge != null and lounge.available() and cfg.get("type") == "lounge_sofa":
			_toggle_lounge()
			return
		if _is_live_mode and autonomy.kitchen != null and cfg.get("type") in KitchenSession.MODES:
			_toggle_kitchen()
			return
		var binding_text := data_bridge.get_binding_info_text(str(cfg.get("binding", "decor")))
		hud.show_item_inspector(item_id, cfg, binding_text)
		_inspected_room = room_builder.active_room_id
		_show_invitation_state(item_id)


func _on_layout_hot_reloaded(new_layout: Dictionary) -> void:
	if str(new_layout.get("room_id", http_bridge.active_room_id)) == http_bridge.active_room_id:
		_refresh_live_layout(new_layout)


func _on_integrations_updated(summary: Dictionary) -> void:
	hud.set_integration_status(summary)


func _on_desktop_mode_changed(mode_idx: int, _mode_label: String) -> void:
	doorstep.restore()
	_is_panning = false
	_orbit_button = MOUSE_BUTTON_NONE
	_is_dragging_window = false
	_wallpaper_active = mode_idx == MacOSDesktopMode.Mode.WALLPAPER_PINNED
	_world_env.environment.background_mode = Environment.BG_COLOR
	if mode_idx == MacOSDesktopMode.Mode.WALLPAPER_PINNED:
		if not hud.is_hud_hidden():
			hud.toggle_hud_visibility(true)
	elif not _return_to_wallpaper:
		if hud.is_hud_hidden():
			hud.toggle_hud_visibility()
	_apply_lighting()


func _enter_initial_wallpaper_mode() -> void:
	if DisplayServer.get_name() == "headless":
		return
	await get_tree().process_frame
	desktop_mode.set_mode(MacOSDesktopMode.Mode.WALLPAPER_PINNED)


# Only affects the room's presentation. HUD, detail camera and gallery can
# update their own visibility, so mask their entire layers in audience mode.
func _set_public_view(active: bool) -> void:
	_public_view = active
	if active:
		play_dock.hide()
		cottage_views.hide()
		home_clock.hide()
		life_sidebar.hide()
		desktop_toolbar.hide()
	_check_need_panel()
	hud.visible = not active
	_detail_layer.visible = not active
	_gallery.visible = not active
	_camera.set_cull_mask_value(2, not active) # ThoughtBubble


func _setup_macos_menu_bar() -> void:
	if DisplayServer.get_name() == "headless":
		return
	_tray_menu = PopupMenu.new()
	_tray_menu.name = "MacTrayMenu"
	_tray_menu.add_item("🖼️ 动态壁纸置底（顶部工具栏 · 滚轮缩放）", 0)
	_tray_menu.add_item("🖱️ 桌面交互模式（WASD 移动视角 · 滚轮缩放）", 1)
	_tray_menu.add_item("🪟 切回普通窗口", 2)
	_tray_menu.add_separator()
	_zone_tray = PopupMenu.new()
	_zone_tray.name = "ZoneViews"
	_zone_tray.id_pressed.connect(_focus_zone)
	_tray_menu.add_child(_zone_tray)
	_tray_menu.add_submenu_item("观察视角", _zone_tray.name, 20)
	_tray_menu.add_item("画室 · 灵感和作品（P）", ART_MENU)
	_tray_menu.add_item("工具区 · 家具和布置（T）", WORKSHOP_MENU)
	_tray_menu.add_item("电脑 · 公开工具", DESK_MENU)
	_tray_menu.add_item("书架 · 图文与共读", BOOKS_MENU)
	_tray_menu.add_item("起居 · 门外用品篮", HOME_MENU)
	_tray_menu.add_item("玄关信箱（M）", FOYER_MENU)
	_tray_menu.add_check_item("UI＋ 放大界面和聊天", UI_SCALE_MENU)
	_tray_menu.add_item("自由搭配 · 外观与光照（B）", APPEARANCE_MENU)
	_tray_menu.add_item("厨房 · 食材与厨艺（K）", KITCHEN_MENU)
	_tray_menu.add_check_item("显示生活气泡（仅本机）", BUBBLE_MENU)
	_tray_menu.set_item_checked(_tray_menu.get_item_index(BUBBLE_MENU), life_bubble.enabled)
	_tray_menu.add_check_item("显示底部需求栏（仅本机）", NEED_STRIP_MENU)
	_tray_menu.add_check_item("展示当前活动特写", 14)
	_tray_menu.set_item_checked(_tray_menu.get_item_index(14), true)
	_tray_menu.add_check_item("🔍 放大右上角活动页面", 19)
	_tray_menu.set_item_checked(_tray_menu.get_item_index(19), activity_view.expanded)
	_tray_menu.add_check_item("显示左上角活动面板", 15)
	_tray_menu.set_item_checked(_tray_menu.get_item_index(15), audience_panel.enabled)
	_tray_menu.add_check_item("直播简洁模式（仅小屋）", 16)
	_tray_menu.set_item_checked(_tray_menu.get_item_index(16), _public_view)
	_tray_menu.add_check_item("🛡️ 一键隐私遮挡（观众画面）", 17)
	_tray_menu.set_item_checked(_tray_menu.get_item_index(17), privacy_veil.active)
	_tray_menu.add_check_item("🎨 精致海盐光影（取消可切回原版）", 18)
	_tray_menu.set_item_checked(_tray_menu.get_item_index(18), _visual_style == "upgraded")
	var ai_tools := PopupMenu.new()
	ai_tools.name = "AITools"
	ai_tools.add_item("改造演示（鱼缸、海景、太空站）",10)
	ai_tools.add_item("立即唤醒自主思考一次",13)
	ai_tools.id_pressed.connect(_on_tray_menu_id_pressed)
	_tray_menu.add_child(ai_tools)
	_tray_menu.add_submenu_item("AI 工具",ai_tools.name)
	_tray_menu.add_item("☀️ 切换光影时段（晴朗/晨光/暖阳）", 11)
	_tray_menu.add_item("📄 打开当前房间配置", 12)
	_tray_menu.add_separator()
	_tray_menu.add_item("❌ 退出矿泉水的家", 99)
	_tray_menu.id_pressed.connect(_on_tray_menu_id_pressed)
	add_child(_tray_menu)

	_status_indicator = StatusIndicator.new()
	_status_indicator.name = "MacMenuBarIcon"
	_status_indicator.tooltip = "矿泉水的家 · macOS 动态桌面"
	var icon_tex: Texture2D = load("res://icon.svg")
	if icon_tex != null:
		var img := icon_tex.get_image()
		if img != null:
			img.resize(18, 18, Image.INTERPOLATE_LANCZOS)
			_status_indicator.icon = ImageTexture.create_from_image(img)
	add_child(_status_indicator)
	_status_indicator.menu = _tray_menu.get_path()


func _on_tray_menu_id_pressed(id: int) -> void:
	if id in [0,1,2] and (company_panel.visible or goal_panel.visible or api_panel.visible):
		_return_to_wallpaper = false
		goal_panel.dismiss()
		company_panel.dismiss()
		api_panel.dismiss()
	if id in [0, 1, 2] and workshop_panel.visible:
		_return_to_wallpaper = false
		workshop_panel.dismiss()
	if id in [0, 1, 2] and art_panel.visible:
		_return_to_wallpaper = false
		art_panel.dismiss()
	if id in [0, 1, 2] and foyer_panel.visible:
		_return_to_wallpaper = false
		foyer_panel.dismiss()
	if id in [0, 1, 2] and appearance_panel.visible:
		_return_to_wallpaper = false
		appearance_panel.dismiss()
	if id in [0, 1, 2] and lounge_panel.visible:
		_return_to_wallpaper = false
		lounge_panel.dismiss()
	if id in [0, 1, 2] and kitchen_panel.visible:
		_return_to_wallpaper = false
		kitchen_panel.dismiss()
	match id:
		HOME_MENU:
			_open_desk("linen")
		BOOKS_MENU:
			_open_desk("shelf")
		DESK_MENU:
			_open_desk()
		WORKSHOP_MENU:
			_toggle_workshop()
		ART_MENU:
			_toggle_art()
		FOYER_MENU:
			_toggle_foyer()
		UI_SCALE_MENU:
			_toggle_ui_size()
		APPEARANCE_MENU:
			_toggle_appearance()
		KITCHEN_MENU:
			_toggle_kitchen()
		BUBBLE_MENU:
			life_bubble.enabled = not life_bubble.enabled
			life_bubble.clear()
			if _tray_menu != null:
				_tray_menu.set_item_checked(_tray_menu.get_item_index(BUBBLE_MENU),life_bubble.enabled)
		NEED_STRIP_MENU:
			_toggle_need_strip()
		0:
			desktop_mode.set_mode(MacOSDesktopMode.Mode.WALLPAPER_PINNED)
		1:
			desktop_mode.set_mode(MacOSDesktopMode.Mode.DESKTOP_INTERACTIVE)
		2:
			desktop_mode.set_mode(MacOSDesktopMode.Mode.WINDOWED)
		10:
			_on_redesign_demo_pressed()
		11:
			_on_lighting_cycle_pressed()
		12:
			_on_open_layout_json()
		13:
			var engine_path := ProjectSettings.globalize_path("res://brain/life_engine.py")
			ChildProcess.launch(get_tree(), "/usr/bin/python3", PackedStringArray([engine_path, "--once"]))
		14:
			activity_view.enabled = not activity_view.enabled
			_tray_menu.set_item_checked(_tray_menu.get_item_index(14), activity_view.enabled)
		19:
			activity_view.toggle_expanded()
			_tray_menu.set_item_checked(_tray_menu.get_item_index(19), activity_view.expanded)
		15:
			audience_panel.enabled = not audience_panel.enabled
			_tray_menu.set_item_checked(_tray_menu.get_item_index(15), audience_panel.enabled)
		16:
			_set_public_view(not _public_view)
			_tray_menu.set_item_checked(_tray_menu.get_item_index(16), _public_view)
		17:
			privacy_veil.set_active(not privacy_veil.active)
			_tray_menu.set_item_checked(_tray_menu.get_item_index(17), privacy_veil.active)
		18:
			set_visual_style("classic" if _visual_style == "upgraded" else "upgraded", true)
			_tray_menu.set_item_checked(_tray_menu.get_item_index(18), _visual_style == "upgraded")
		99:
			get_tree().quit()


func _setup_backdrop_plane() -> void:
	var sh: Shader = load("res://shaders/room_backdrop.gdshader")
	if sh == null:
		return
	_backdrop_mesh = MeshInstance3D.new()
	_backdrop_mesh.name = "SeaSaltBackdrop"
	var pm := PlaneMesh.new()
	pm.size = Vector2(64.0, 64.0)
	_backdrop_mesh.mesh = pm
	_backdrop_mesh.position = Vector3(5.0, -0.55, 5.0)
	_backdrop_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var sm := ShaderMaterial.new()
	sm.shader = sh
	_backdrop_mesh.material_override = sm
	add_child(_backdrop_mesh)


func set_visual_style(style: String, rebuild_room: bool = true) -> void:
	appearance_panel.dismiss()
	_visual_style = "classic" if style == "classic" else "upgraded"
	VoxelFurnitureLibrary.visual_style = _visual_style
	if character != null:
		character.set_character_style(_visual_style)
		character.scale = Vector3.ONE * (1.14 if _visual_style == "upgraded" else 1.0)
	var env: Environment = _world_env.environment
	if _visual_style == "upgraded":
		env.tonemap_mode = Environment.TONE_MAPPER_LINEAR
		env.tonemap_exposure = 0.96
		env.adjustment_enabled = false
		env.glow_enabled = false
		env.ambient_light_source = Environment.AMBIENT_SOURCE_COLOR
		env.ambient_light_color = Color("#D8E6FC")
		env.ambient_light_energy = 0.64
		_sun_light.rotation_degrees = Vector3(-42.0, 110.0, 0.0)
		_sun_light.light_energy = 1.10
		_sun_light.light_color = Color("#FFEDCE")
		_sun_light.shadow_opacity = 0.80
		_sun_light.shadow_blur = 2.0
		_sun_light.directional_shadow_max_distance = 48.0
		_sun_light.directional_shadow_mode = DirectionalLight3D.SHADOW_ORTHOGONAL
		_sun_light.shadow_normal_bias = 0.65
		_fill_light.rotation_degrees = Vector3(-20.0, -16.0, 0.0)
		_fill_light.light_color = Color("#FFF2ED")
		_fill_light.light_energy = 0.19
		_room_lamp.light_energy = 0.11
		if _backdrop_mesh != null:
			_backdrop_mesh.visible = true
	else:
		env.tonemap_mode = Environment.TONE_MAPPER_FILMIC
		env.tonemap_exposure = 0.72
		env.adjustment_enabled = true
		env.glow_enabled = true
		env.ambient_light_source = Environment.AMBIENT_SOURCE_SKY
		env.ambient_light_energy = 0.52
		_sun_light.rotation_degrees = Vector3(-44.0, 38.0, 0.0)
		_sun_light.light_energy = 1.35
		_sun_light.light_color = Color("#FFF6E5")
		_sun_light.shadow_opacity = 0.55
		_sun_light.shadow_blur = 1.0
		_fill_light.rotation_degrees = Vector3(-30.0, -135.0, 0.0)
		_fill_light.light_color = Color("#D6ECFA")
		_fill_light.light_energy = 0.32
		_room_lamp.light_energy = 0.18
		if _backdrop_mesh != null:
			_backdrop_mesh.visible = false
	if room_builder != null and room_builder.use_connected_shell:
		if rebuild_room:
			# The connected shell has its own architecture. Only style-sensitive props change.
			_refresh_neighbors()
		else:
			_update_camera_transform()
	elif _zone_anchor.is_empty():
		_focus_zone(0)
	if appearance.available():
		var active := _is_live_mode and _visual_style == "upgraded"
		appearance_view.show_in(self,appearance.snapshot() if active else {})
	if rebuild_room and room_builder != null and not room_builder.current_layout.is_empty():
		room_builder.refresh_visuals()
	_apply_lighting()
	_cut_walls()


func _on_lighting_cycle_pressed() -> void:
	if appearance_panel.visible:
		return
	appearance_view.use_clock(self)
	_lighting_mode = (_lighting_mode + 1) % 5
	_apply_lighting()
	_cut_walls()


func _on_redesign_demo_pressed() -> void:
	_redesign_preset = (_redesign_preset + 1) % 4
	var demo_layout := _live_layout.duplicate(true)
	match _redesign_preset:
		0:
			_apply_layout(_live_layout, true)
			character.set_thought("💧 回到海盐薄荷奶油小屋")
		1:
			var items: Array = demo_layout.get("items", [])
			for i in range(items.size()):
				if str(items[i].get("id", "")) == "bed":
					items[i]["id"] = "giant_fish_tank"
					items[i]["type"] = "giant_fish_tank"
					items[i]["name"] = "🐠 巨型体素鱼缸"
					items[i]["description"] = "矿泉水嫌弃原本的床，自己拆掉换成了一座晴蓝清透的巨型鱼缸！"
			_apply_layout(demo_layout, true)
			autonomy.direct_to_item("giant_fish_tank", false)
		2:
			demo_layout["theme"] = "underwater_cabin"
			_apply_layout(demo_layout, true)
			character.set_thought("🌊 把房间改造成了明朗海景小屋！")
		3:
			demo_layout["theme"] = "space_station"
			_apply_layout(demo_layout, true)
			character.set_thought("🚀 今天决定住在纯白轨道空间站！")


func _on_snapshot_selected(idx: int) -> void:
	if idx < 0 or idx >= _snapshots.size():
		return
	var snap: Dictionary = _snapshots[idx]
	var is_latest := (idx == _snapshots.size() - 1)
	if is_latest:
		_apply_layout(_live_layout, true)
		hud.show_snapshot_info(snap, true)
	else:
		_apply_layout(snap, false)
		character.set_thought("⏳ 历史快照：" + str(snap.get("date", "")))
		hud.show_snapshot_info(snap, false)


func _on_return_live_pressed() -> void:
	_apply_layout(_live_layout, true)
	hud.set_snapshots(_snapshots, true)
	character.set_thought("💧 回到现在的阳光时光啦")


func _on_save_snapshot_pressed() -> void:
	var date_str := data_bridge.save_today_snapshot(room_builder.current_layout)
	_snapshots = data_bridge.list_snapshots()
	hud.set_snapshots(_snapshots, true)
	character.set_thought("📸 已保存 %s 的房间快照！" % date_str)


func _show_invitation_state(item_id: String, message := "") -> void:
	var allowed := (_can_use_kitchen() and autonomy.kitchen.available()
			and room_builder.active_room_id == _inspected_room and _inspected_room != "bathroom")
	var card: Dictionary = autonomy.kitchen.ledger.visit() if allowed else {}
	var pending: bool = card.get("room_id") == _inspected_room and card.get("item_id") == item_id
	_inspected_visit_until = int(card.until) if pending else 0
	hud.show_invitation_state(allowed, pending, message)


func _on_invite_to_item(item_id: String) -> void:
	if not _can_use_kitchen() or _inspected_room != room_builder.active_room_id or _inspected_room == "bathroom":
		return
	if room_builder.get_item_config(item_id).is_empty():
		return
	if autonomy.kitchen != null and room_builder.get_item_config(item_id).get("type") in KitchenSession.MODES:
		if _is_live_mode:
			_toggle_kitchen()
		return
	# A stale “withdraw” click must never turn into a fresh invitation.
	var paper: Dictionary = autonomy.kitchen.ledger.visit()
	var current: int = int(paper.until) if paper.get("room_id") == _inspected_room and paper.get("item_id") == item_id else 0
	if current != _inspected_visit_until:
		_show_invitation_state(item_id)
		return
	var result: Dictionary = autonomy.kitchen.ledger.suggest_visit(_inspected_room, item_id)
	var failure := "已有其他邀请，请先撤回或等到期" if result.get("error") == "existing_visit" else "未保存，请稍后重试"
	_show_invitation_state(item_id, "" if result.get("ok") else failure)


func _on_open_layout_json() -> void:
	var abs_path := ProjectSettings.globalize_path(data_bridge.active_layout_path)
	OS.shell_open("file://" + abs_path)


func _refresh_dialogue_hud() -> void:
	if hud == null or http_bridge == null:
		return
	var state := http_bridge._handle_get_dialogue()
	var msgs: Array = state.get("messages", [])
	var projs: Array = state.get("projects", [])
	var pres := str(state.get("owner_presence", {}).get("mode", "available"))
	hud.set_dialogue_state(msgs, projs, pres)


func _on_owner_presence_cycled(mode: String) -> void:
	if http_bridge != null:
		http_bridge._handle_set_owner_presence({ "mode": mode })
	_refresh_dialogue_hud()


func _on_owner_message_submitted(text: String) -> void:
	var script_path := ProjectSettings.globalize_path("res://brain/dialogue_projects.py")
	var pid := ChildProcess.launch(get_tree(), "python3", PackedStringArray(["-B", script_path, "--owner-message="+text]))
	if pid <= 0:
		hud.chat_launch_failed(text)
		return
	call_deferred("_refresh_dialogue_hud")
