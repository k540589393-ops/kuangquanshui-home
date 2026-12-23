extends SceneTree
const Overlay := preload("res://scripts/desktop/companion_window.gd")

func _initialize():
	call_deferred("probe")
	create_timer(7).timeout.connect(func(): quit(1))

func probe():
	assert(not Overlay.bounds(Rect2i(0,0,30,45),Vector2i(128,150)).has_area())
	var neg := Overlay.bounds(Rect2i(-1600,-900,1600,880),Vector2i(128,150))
	assert(neg.position==Vector2i(-1588,-888) and neg.end==Vector2i(-140,-182))
	var area := Rect2i(-1600,-900,1600,880)
	var extent := Vector2i(128,150)
	var valid := (2500<<32)|(7500<<16)|5000
	assert(Overlay.perch(valid,area,extent)==Vector2i(-864,-575))
	assert(Overlay.perch(0,area,extent).y==neg.end.y)
	assert(Overlay.perch((2500<<32)|(7500<<16)|100,area,extent).y==neg.end.y)
	assert(GDExtensionManager.load_extension("res://native/mac_wallpaper_bridge.gdextension")==OK)
	assert(ClassDB.class_has_method(&"MacWallpaperBridge",&"desktop_window_edge"))
	var overlay := Overlay.new()
	assert(overlay.prepare(DisplayServer.get_primary_screen()))
	root.add_child(overlay)
	var actor = load("res://scripts/character/voxel_character.gd").new()
	root.add_child(actor)
	actor.set_appearance("sketch","moonlace")
	overlay.show()
	var ready := overlay.secure()
	var avatar = actor._body_root
	avatar.reparent(overlay.stage,false)
	for i in 5: await process_frame
	await RenderingServer.frame_post_draw
	var image := overlay.get_texture().get_image()
	var clear := image!=null and image.get_pixel(0,0).a==0
	print("window ",overlay.get_window_id()," clear ",clear," pass ",overlay.mouse_passthrough," focus ",overlay.has_focus()," secure ",overlay.secure()," safe ",overlay.safe.has_area())
	var pixels := image.get_used_rect()
	print("rig ",pixels," view ",image.get_size()," ready ",ready)
	var success := ready and clear and overlay.secure() and pixels.size.y>image.get_height()*.48 and Rect2i(Vector2i.ONE,image.get_size()-Vector2i(2,2)).encloses(pixels)
	actor.desktop_display = overlay
	var start := overlay.position
	for mode in ["stroll","sit","idle"]:
		overlay.select(mode)
		for i in 10:
			actor.desktop_distance = overlay.advance(.045,true)
			await process_frame
			success = success and overlay.secure()
		if mode=="stroll": success = success and overlay.position.x<start.x
		if mode=="sit": success = success and actor._left_leg.rotation.x<-.9
		print(mode," safe ",success)
	actor.desktop_display = null
	avatar.reparent(actor,false)
	success = success and actor._body_root==avatar and actor==avatar.get_parent()
	overlay.hide()
	overlay.queue_free()
	quit(0 if success else 1)
