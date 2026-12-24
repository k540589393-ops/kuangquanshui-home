extends Control

# Derived from the visible cat, with no copy of the invitation or any notes.
const Icons := preload("bubble_icons.gd")
const ICON := {"roll":"cat","perch":"cat","nest":"sleep","leap":"cat","walk":"cat","idle":"cat","purr":"cat","eat":"bowl","play":"wand","near":"sofa","sleep":"sleep","doze":"sleep"}
var _home
var _speech
var _mode := ""
var _age := 0.0
var _font := SystemFont.new()
var _label := ""
var _phase := 0
var _edge := Color("#79452f")


func setup(home, speech) -> void:
	name = "CatBubble"
	_home = home
	_speech = speech
	mouse_filter = Control.MOUSE_FILTER_IGNORE
	process_priority = 51
	_font.font_names = ["PingFang SC","Noto Sans CJK SC","Microsoft YaHei","Arial"]
	_font.font_weight = 620
	hide()


func _process(delta: float) -> void:
	visible = _place(delta)


func _place(delta: float) -> bool:
	if not _speech._allowed() or _home.kitchen_panel.visible or not _home.lounge.available():
		return false
	var cat = _home.lounge.cat
	var node: Node3D = cat.anchor()
	var cam := get_viewport().get_camera_3d()
	if node == null or cam == null:
		return false
	var world := node.global_position + Vector3.UP * 0.62
	if cam.is_position_behind(world):
		return false
	var anchor := cam.unproject_position(world)
	var screen := get_viewport_rect().size
	if screen.x < 80 or screen.y < 116 or not Rect2(Vector2.ZERO,screen).has_point(anchor):
		return false
	var v: Dictionary = cat.view(false)
	var cue:String="roll" if cat.yarn.age<1.25 else v.mode
	if cue != _mode:
		_mode = cue
		_age = 0
	_age += delta
	var phase := int(_age * 2.0)%2
	var label: String = v.label if _age < 3.2 else ""
	if cat.play_notice!="" and _mode not in ["sleep","roll","play","eat"]:
		label=cat.play_notice
	elif _age > 6.8 and _mode != "sleep":
		return false
	if _phase != phase or _label != label or not visible:
		_phase = phase
		_label = label
		queue_redraw()
	var zoom := clampf(screen.y/860.0,0.78,1.2)
	scale = Vector2.ONE*zoom
	size = Vector2(38 if label.is_empty() else 50+_font.get_string_size(label,HORIZONTAL_ALIGNMENT_LEFT,-1,15).x,36)
	var extent := size * zoom
	var obstacles: Array = _speech._occluders(false)
	var head_world: Vector3 = _home.character._head_pivot.global_position + Vector3.UP*0.20
	var head := cam.unproject_position(head_world)
	var radius := maxf(22,head.distance_to(cam.unproject_position(head_world+cam.global_basis.y*0.48)))
	if _home.character.visible and not cam.is_position_behind(_home.character.global_position):
		var feet := cam.unproject_position(_home.character.global_position)
		obstacles.append(Rect2(head,Vector2.ZERO).expand(feet).grow_individual(radius*.82,0,radius*.82,4))
	var safe := Rect2(Vector2(6,34),screen-Vector2(12,68))
	for x in [0.5,0.05,0.95]:
		position = (anchor-Vector2(extent.x*x,extent.y+10)).round()
		var rect := get_global_rect().grow(5)
		if not safe.encloses(rect) or _speech._blocked(rect,obstacles):
			continue
		if _speech.visible and _speech.get_global_rect().grow(7).intersects(rect):
			continue
		if rect.grow(radius).has_point(head):
			continue
		return true
	return false


func _draw() -> void:
	for inset in [0,2]:
		var fill := _edge if inset == 0 else Color("#fff3d7")
		draw_rect(Rect2(5,inset,size.x-10,size.y-inset*2),fill)
		draw_rect(Rect2(inset,5,size.x-inset*2,size.y-10),fill)
		draw_rect(Rect2(inset+2,inset+2,size.x-inset*2-4,size.y-inset*2-4),fill)
	Icons.draw(self,ICON.get(_mode,"cat"),Vector2(4,4),1.85,_phase)
	if not _label.is_empty():
		draw_string(_font,Vector2(38,24),_label,HORIZONTAL_ALIGNMENT_LEFT,-1,15,_edge)
