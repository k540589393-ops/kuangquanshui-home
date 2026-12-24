class_name VoxelCharacter
extends Node3D

## Procedural articulated voxel character for 矿泉水 (Kuangquanshui).
## Both character styles use the same movement, activity and expression controllers.

const WhaleLook := preload("res://scripts/character/whale_look.gd")
const WhaleTail := preload("res://scripts/character/whale_tail.gd")
const WhaleOutfit := preload("res://scripts/character/whale_outfit.gd")
const Gesture:=preload("gesture.gd")
const Motion := preload("res://scripts/character/whale_motion.gd")
const Moon := preload("res://scripts/character/moon_mesh.gd")
var _bell_skirt := false
var _long_hair := false
var _bob := false
var _pieces:Dictionary={}
var _studio_bob := false
var _linen := false
const CELL := 0.013
var _motion: Motion
var bed_motion:=preload("bed_motion.gd").new()
var quiet_rest:=false
var rest_weight:=0.
var frozen_motion:=false

signal walked_center
var joinery_result:={}
signal arrived_at_destination

@export var move_speed: float = 2.15

var _path: Array[Vector3] = []
var _path_idx: int = 0
var desktop_display
var desktop_distance := 0.0
var _is_walking: bool = false
var _anim_time: float = 0.0
var _current_pose: String = "idle" # idle, walk, paint, work, read, sleep
var _look_target: Vector3 = Vector3.ZERO
var _has_look_target: bool = false

var _person := "sea"
var _outfit := "apron"
var _person_design := {}
var _outfit_design := {}
var _torso: Node3D
var _body_root: Node3D
var _head_pivot: Node3D
var _left_arm: Node3D
var _right_arm: Node3D
var _left_leg: Node3D
var _right_leg: Node3D
var _tail_pivot: Node3D
var _tail_fin_pivot: Node3D
var _hair_back_pivot: Node3D
var _ahoge_pivot: Node3D
var _left_ear_pivot: Node3D
var _right_ear_pivot: Node3D
var _blink_eyelids: Node3D
var _face_mesh: MeshInstance3D
var _face_mat: ShaderMaterial
var _face_override: String = ""
var _lip_sync_amp: float = 0.0
var _brush_prop: Node3D
var _reference_frame: Node3D
var _held_picture: Sprite3D
var _brush_tip_mat: StandardMaterial3D
var _book_prop: Node3D
var _leaf: Node3D
var _reading_seat:=false
var _quill_prop: Node3D
var _mouth_open_node: Node3D
var _lip_sync_frames: Array = []
var _lip_sync_rate_hz: float = 20.0
var _lip_sync_elapsed: float = 0.0
var _lip_sync_active: bool = false
var _blink_timer: float = 2.8
var _blink_phase: float = 0.0
var _thought_label: Label3D
var _style_mode: String = "upgraded" # "upgraded" (blue whale) | "classic"
var _normal_text := ""
var _wave_left := 0.0
var _wave_duration := 3.2
var _express_mode := "none" # "glance" | "nod" | "tilt" | "wave" | "showcase" | "none"
var _before_wave_yaw := 0.0
var _wave_started := 0.0
var last_greeting: Dictionary = {}
const WAVE_SECONDS := 3.4

# Grounded interaction context (local world-space targets, real stroke queue, cat contact guard)
var _interact_room: RoomBuilder = null
var _interact_item_id: String = ""
var _interact_mode: String = ""
var _counter_started := 0.0
var _bite:=0.
var _kitchen_op := ""
var _cooking_method := ""
var _utensils := {}
const UTENSIL_LENGTH := 0.312
var household_contact := false
const TOOL_STEPS := {
	"inspect":["computer_observe","翻看工具卡"], "draft":["computer_type","整理工具草稿"],
	"verify":["computer_type","整理验证结果"], "reuse":["computer_mouse","查看调用结果"],
	"failure":["computer_observe","查看未通过的检查"], "restore":["computer_mouse","查看恢复的版本"]}
var tool_step := ""
var desk_feedback := preload("desk_feedback.gd").new()
var desk_contact := false
var mouse_hand := 1
var tool_targets: Array[Vector3] = [Vector3.ZERO,Vector3.ZERO]
var paint_step := ""
var painting_low:=false
var _paint_seat:Node3D
var _brush_miss:=INF
var facility_op := ""
var facility_contact := false
var stool_occupied:=false
var _turn_to:=""
var _seat_seen:=false
var _stool:Node3D
var _forming := {}
var _tray: Node3D
var _private_use := false
var private_frame := false
var _visible_before_private := true
var _stroke_queue: Array = []
var _stroke_cursor: int = 0
var _stroke_timer: float = 0.0
var _lounge_actions := preload("res://scripts/character/lounge_actions.gd").new()
var _cat_contact_active: bool = false
var _crouch_blend: float = 0.0
var _contact_offset: Vector3 = Vector3.ZERO

# Rich idle micro-animation variety (presentation layer only; never alters decisions/state/silence)
const IDLE_SUB_ACTIONS: Array[String] = [
	"breathe_sway",
	"curious_look",
	"stretch_yawn",
	"happy_hum_bounce",
	"fin_ear_flutter",
	"tail_peek",
	"hands_clasp_shy",
]
var _idle_sub_action: String = "breathe_sway"
var _idle_sub_elapsed: float = 0.0
var _idle_sub_duration: float = 4.5
var _idle_last_picked: String = ""
# A visual timer, independent of the shared simulation RNG and greeting state.
# A brief visual reflex, separate from greeting history, navigation and decisions.
var attention_kind:=""
var _attention_target:=Vector3.ZERO
var _attention_age:=0.0
var _attention_next:={}
var _glance_wait := 38.0
var _glance_time := 0.0
var _glance_pose := ""
var _glance_rng := RandomNumberGenerator.new()
var _idle_face_happy: float = 0.0
var _idle_face_sleep: float = 0.0
var _idle_face_mouth: float = 0.0


func _ready() -> void:
	_glance_rng.randomize()
	_build_voxel_character()


## Only swap the surface on each joint. The arms, tools, expression controller,
## current motion, contact targets and the actor's privacy stay in place.
func set_appearance(person: String, outfit: String, person_design: Dictionary = {}, outfit_design: Dictionary = {}, pieces: Dictionary = {}) -> void:
	if person not in ["sea", "pixel", "clay","moonhair","sketch"] or outfit not in ["apron", "toggle", "cape","moonlace"]:
		return
	var change_person: bool = pieces.get("hair")!=_pieces.get("hair") or person != _person or person_design != _person_design
	var change_outfit := outfit != _outfit or outfit_design != _outfit_design
	for slot in ["blouse","skirt","shoes","anklet"]:
		if pieces.get(slot,"base")!=_pieces.get(slot,"base"): change_outfit=true
	if _style_mode == "upgraded" and not change_person and not change_outfit:
		return
	_pieces=pieces.duplicate()
	_person = person
	_outfit = outfit
	_person_design = person_design.duplicate(true)
	_outfit_design = outfit_design.duplicate(true)
	if _style_mode == "classic":
		set_character_style("upgraded")
	elif _body_root != null:
		_dress(change_person, change_outfit)


func _mount(joint: Node3D, model: Node3D) -> void:
	var previous := joint.get_node_or_null("Limb")
	if previous != null:
		previous.free()
	model.name = "Limb"
	joint.add_child(model)


func _dress(change_person: bool, change_outfit: bool) -> void:
	if change_person:
		var look := WhaleLook.new(CELL, "sea" if _person in ["moonhair","sketch"] else _person, _person_design)
		var bob:="" if _pieces.get("hair")!="bob156" else "bob"
		_studio_bob = not bob.is_empty() or _person=="sketch" and _person_design.is_empty()
		_bob = _studio_bob or (_person=="sea" and _person_design.is_empty())
		_long_hair = _bob or (_person=="moonhair" and _person_design.is_empty())
		_mount(_head_pivot, Moon.part("head",0,_bob,_studio_bob,bob) if _long_hair else look.head())
		_mount(_left_ear_pivot, Moon.part("ear",-1,_bob,_studio_bob) if _long_hair else look.ear(-1))
		_mount(_right_ear_pivot, Moon.part("ear",1,_bob,_studio_bob) if _long_hair else look.ear(1))
		_mount(_hair_back_pivot, Moon.part("back",0,_bob,_studio_bob,bob) if _long_hair else look.hair())
		_mount(_ahoge_pivot, Moon.part("tuft",0,_bob,_studio_bob) if _long_hair else look.spout())
		var fin := Vector3(38,21,15)*Moon.UNIT if _long_hair else Vector3(18,19,2)*CELL
		if _bob: fin=Vector3(33,22,-1)*Moon.UNIT
		if _studio_bob: fin=Vector3(6,47,-23)*Moon.UNIT
		if not bob.is_empty(): fin=Vector3(3,35,-31)*Moon.UNIT
		for loop in [_left_ear_pivot,_right_ear_pivot]:
			loop.scale=Vector3.ONE*(.49 if not bob.is_empty() else 1.)
		_left_ear_pivot.position = fin * Vector3(-1,1,1)
		_right_ear_pivot.position = fin
		_hair_back_pivot.rotation.y = 0.0
		_hair_back_pivot.scale = Vector3.ONE
		_hair_back_pivot.position = Vector3.ZERO if _long_hair else Vector3(0,10,-16)*CELL
		_ahoge_pivot.position = Vector3.UP*(54 if _bob else 69)*Moon.UNIT if _long_hair else Vector3(0,38,1)*CELL
		if not bob.is_empty(): _ahoge_pivot.position=Vector3(0,40,-10)*Moon.UNIT
		_mount(_tail_pivot, look.tail(false))
		_mount(_tail_fin_pivot, look.tail(true))
		if not _long_hair:
			look.fit_face(_face_mesh, _face_mat)
		else:
			_face_mesh.visible=true
			_face_mesh.mesh=QuadMesh.new()
			_face_mesh.mesh.size = Vector2(55,46)*Moon.UNIT
			_face_mesh.position = Vector3(0,15.5,28.1)*Moon.UNIT
			_face_mat.shader = preload("res://shaders/moon_face.gdshader")
			if _bob:
				_face_mesh.mesh.size=Vector2(44,36)*Moon.UNIT
				_face_mesh.position=Vector3(0,13.3,23.1)*Moon.UNIT
				_face_mat.shader=preload("res://shaders/tide_face.gdshader")
		_update_face_expression()
	if change_outfit:
		var clothes := WhaleLook.new(CELL, "apron" if _outfit=="moonlace" else _outfit, _outfit_design)
		var wrap:bool=_pieces.get("skirt")=="wrap155"
		var puff:bool=_pieces.get("blouse")=="puff155"
		var navy:bool=_pieces.get("shoes")=="navy"
		var strap:bool=_pieces.get("anklet")=="foam154"
		_linen = wrap or _outfit == "apron" and _outfit_design.is_empty()
		_bell_skirt = _linen or (_outfit=="moonlace" and _outfit_design.is_empty())
		_mount(_torso, Moon.part("torso",0,_linen,false,"wrap" if wrap else "") if _bell_skirt else clothes.torso())
		for side:int in [-1,1]:
			var arm:=_left_arm if side<0 else _right_arm
			var leg:=_left_leg if side<0 else _right_leg
			var sleeve:=Moon.part("arm",side,_linen,false,"puff" if puff else "") if _bell_skirt or puff else clothes.arm(side)
			_mount(arm,sleeve)
			var style:=("navy" if navy else "base")+("strap" if strap else "")
			var boot:=Moon.part("shoe",side,_linen,false,style) if _bell_skirt or navy else clothes.leg(side)
			if strap and not (_bell_skirt or navy):
				var extra:=Moon.part("strap",side)
				extra.get_child(0).reparent(boot,false)
				extra.free()
			_mount(leg,boot)
		_motion.fit(self)
		if _long_hair and not _bell_skirt:
			_hair_back_pivot.rotation.y=0.
			_hair_back_pivot.position.z=0.
			_hair_back_pivot.scale.y=1.
	# Keep crown and feet at the same heights when mixing the two proportions.
	var factor := 1.0 if _long_hair == _bell_skirt else (0.714 if _long_hair else 1.40)
	if _bob:
		factor=1.12 if _linen else (1.25 if _bell_skirt else 0.96)
	elif _linen:
		factor=0.86 if _long_hair else 1.16
	_tail_pivot.visible = not _bob
	_head_pivot.scale = Vector3.ONE * factor
	_tail_pivot.scale = Vector3.ONE * (0.63 if _bell_skirt else 1.0)
	_head_pivot.position.y = (74 if _linen else 64)*Moon.UNIT if _bell_skirt else 0.87


func set_character_style(mode: String) -> void:
	var m := "classic" if mode == "classic" else "upgraded"
	if m == _style_mode and _body_root != null:
		return
	_style_mode = m
	if _body_root == null:
		return
	_body_root.free()
	_body_root = null
	_torso = null
	_tail_pivot = null
	_tail_fin_pivot = null
	_hair_back_pivot = null
	_ahoge_pivot = null
	_left_ear_pivot = null
	_right_ear_pivot = null
	_blink_eyelids = null
	_face_mesh = null
	_face_mat = null
	_brush_prop = null
	_book_prop = null
	_quill_prop = null
	_utensils.clear()
	_mouth_open_node = null
	_build_body_meshes()
	_update_prop_visibility()
	_update_face_expression()
	if _thought_label != null:
		_thought_label.position.y = 1.68 if _style_mode == "classic" else 1.88


func _build_voxel_character() -> void:
	_build_body_meshes()

	# Soft cool-blue grounded contact shadow beneath Kuangquanshui's feet
	var shadow_mesh := MeshInstance3D.new()
	shadow_mesh.name = "ContactShadow"
	var quad := PlaneMesh.new()
	quad.size = Vector2(0.76, 0.76)
	shadow_mesh.mesh = quad
	shadow_mesh.position = Vector3(0.0, 0.012, 0.0)
	shadow_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var grad_tex := GradientTexture2D.new()
	grad_tex.width = 64
	grad_tex.height = 64
	grad_tex.fill = GradientTexture2D.FILL_RADIAL
	grad_tex.fill_from = Vector2(0.5, 0.5)
	grad_tex.fill_to = Vector2(0.5, 0.0)
	var sgrad := Gradient.new()
	sgrad.offsets = PackedFloat32Array([0.0, 0.55, 1.0])
	sgrad.colors = PackedColorArray([
		Color(0.38, 0.50, 0.66, 0.44),
		Color(0.38, 0.50, 0.66, 0.22),
		Color(0.38, 0.50, 0.66, 0.0),
	])
	grad_tex.gradient = sgrad
	var smat := StandardMaterial3D.new()
	smat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	smat.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	smat.albedo_texture = grad_tex
	smat.depth_draw_mode = BaseMaterial3D.DEPTH_DRAW_DISABLED
	shadow_mesh.material_override = smat
	add_child(shadow_mesh)

	# Floating thought / status bubble (clean deep-teal text with soft cream outline)
	_thought_label = Label3D.new()
	_thought_label.name = "ThoughtBubble"
	_thought_label.layers = 2
	_thought_label.position = Vector3(0.0, 1.68 if _style_mode == "classic" else 1.88, 0.0)
	_thought_label.billboard = BaseMaterial3D.BILLBOARD_ENABLED
	_thought_label.font_size = 34
	_thought_label.pixel_size = 0.0055
	_thought_label.modulate = Color("#1E3A4C")
	_thought_label.outline_modulate = Color("#FAF7F0")
	_thought_label.outline_size = 10
	_thought_label.no_depth_test = true
	set_thought("💧 刚醒来，看看今天想做什么...")
	add_child(_thought_label)


func _build_body_meshes() -> void:
	_motion = null if _style_mode == "classic" else Motion.new()
	_body_root = Node3D.new()
	_body_root.name = "BodyRoot"
	add_child(_body_root)
	if _style_mode == "classic":
		_build_classic_body()
		return

	# The high-detail body uses a quarter of the original limb cell. Keep the
	# shoulder, hip and tool anchors in world units for the existing animation rig.
	_left_leg = Node3D.new()
	_right_leg = Node3D.new()
	_left_leg.position = Vector3(-0.085, 0.42, 0.0)
	_right_leg.position = Vector3(0.085, 0.42, 0.0)
	_body_root.add_child(_left_leg)
	_body_root.add_child(_right_leg)

	_torso = Node3D.new()
	_torso.name = "Torso"
	_torso.position = Vector3(0.0, 0.43, 0.0)
	_body_root.add_child(_torso)

	_tail_pivot = Node3D.new()
	_tail_pivot.position = Vector3(0.02, 0.44, -0.13)
	_body_root.add_child(_tail_pivot)
	_tail_fin_pivot = Node3D.new()
	_tail_fin_pivot.position = Vector3(WhaleTail.TIP) * CELL
	_tail_pivot.add_child(_tail_fin_pivot)

	_left_arm = Node3D.new()
	_right_arm = Node3D.new()
	_left_arm.position = Vector3(-0.21, 0.82, 0.0)
	_right_arm.position = Vector3(0.21, 0.82, 0.0)
	_body_root.add_child(_left_arm)
	_body_root.add_child(_right_arm)

	_head_pivot = Node3D.new()
	_head_pivot.position = Vector3(0.0, 0.87, 0.0)
	_body_root.add_child(_head_pivot)

	_face_mesh = MeshInstance3D.new()
	_face_mesh.name = "KawaiiAnimeFace"
	_face_mesh.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	_face_mat = ShaderMaterial.new()
	_face_mesh.material_override = _face_mat
	_head_pivot.add_child(_face_mesh)

	_left_ear_pivot = Node3D.new()
	_right_ear_pivot = Node3D.new()
	_left_ear_pivot.position = Vector3(-18, 19, 2) * CELL
	_right_ear_pivot.position = Vector3(18, 19, 2) * CELL
	_head_pivot.add_child(_left_ear_pivot)
	_head_pivot.add_child(_right_ear_pivot)

	_hair_back_pivot = Node3D.new()
	_hair_back_pivot.position = Vector3(0, 10, -16) * CELL
	_head_pivot.add_child(_hair_back_pivot)
	_ahoge_pivot = Node3D.new()
	_ahoge_pivot.position = Vector3(0, 38, 1) * CELL
	_head_pivot.add_child(_ahoge_pivot)

	# Existing blink and lip-sync controllers use these nodes as state flags.
	_blink_eyelids = Node3D.new()
	_blink_eyelids.name = "BlinkState"
	_blink_eyelids.visible = false
	_head_pivot.add_child(_blink_eyelids)
	_mouth_open_node = Node3D.new()
	_mouth_open_node.name = "MouthSyncState"
	_mouth_open_node.visible = false
	_head_pivot.add_child(_mouth_open_node)
	_dress(true, true)
	if _bell_skirt:
		_left_arm.position = Vector3(-0.19,0.69 if _linen else 0.59,0.026)
		_right_arm.position = Vector3(0.19,0.69 if _linen else 0.59,0.026)
		_tail_pivot.position = Vector3(0,20,-15)*Moon.UNIT
		_tail_pivot.rotation_degrees = Vector3(-8,42,0)
	_build_handheld_props(4.0 * CELL)


func set_held_picture(texture: Texture2D) -> void:
	if not is_instance_valid(_held_picture):
		return
	_held_picture.texture = texture
	_held_picture.visible = texture!=null
	if texture!=null:
		_held_picture.pixel_size = 0.165 / texture.get_width()


func show_reference_frame(age: float) -> void:
	# A presentation only. No change to the resident's pose, destination or decision.
	if not is_instance_valid(_reference_frame):
		return
	_reference_frame.visible = age>=0 and _current_pose=="idle" and not _is_walking and not greeting_active()
	if not _reference_frame.visible:
		set_held_picture(null)
		return
	var lift := smoothstep(0.0,0.4,age)
	var center := (_left_arm.position+_right_arm.position)*0.5
	var sway := 0.012*sin(age*3.1)
	_reference_frame.position = center + Vector3(0,lerpf(-0.22,-0.075,lift)+sway,lerpf(0.18,0.28,lift))
	_reference_frame.rotation.z = sway*2.0
	for arm: Node3D in [_left_arm,_right_arm]:
		var grip := Vector3(signf(arm.position.x)*0.148,-0.04,-0.015)
		_aim_arm_at_world(arm,_reference_frame.to_global(grip))


func _build_handheld_props(vs: float) -> void:
	var frame := VoxelMeshBuilder.new(CELL)
	for edge in [-1,1]:
		frame.fill_box(-12,edge*8-1,0,12,edge*8,1,Color("#efc388"))
		frame.fill_box(edge*11-1,-8,0,edge*11,8,1,Color("#c48756"))
	frame.fill_box(-9,-7,0,9,6,0,Color("#fff9e7"))
	frame.fill_box(5,6,2,8,8,2,Color("#3bada8"))
	_reference_frame = frame.build_mesh_node("ReferenceFrame")
	_reference_frame.hide()
	_held_picture = Sprite3D.new()
	_held_picture.position = Vector3(0,0,CELL*1.1)
	_held_picture.texture_filter = BaseMaterial3D.TEXTURE_FILTER_NEAREST
	_held_picture.hide()
	_reference_frame.add_child(_held_picture)
	_body_root.add_child(_reference_frame)
	# Rigid voxel tools use the palm as a pivot. No scaling the arm to reach the pot.
	for pose in ["split_food","plate_food","cook","eat"]:
		var mesh := VoxelMeshBuilder.new(0.013)
		var wood := Color("#A55D32")
		var steel := Color("#78A4B3")
		if pose in ["split_food","plate_food"]:
			for x in [-2,1]:
				mesh.fill_box(x,-1,-4,x+1,0,12,wood)
				mesh.fill_box(x,-1,1,x+1,0,3,Color("#59DAC5"))
				mesh.fill_box(x,0,13,x,0,23,Color("#653C2D"))
		else:
			mesh.fill_box(-1,-1,-4,1,1,11,wood)
			mesh.fill_box(-1,-1,1,1,1,3,Color("#59DAC5"))
			mesh.fill_box(0,0,12,0,0,18,steel)
			var width := 4 if pose == "cook" else 2
			mesh.fill_box(-width,0,17,width,0,22,steel)
			mesh.fill_box(-width+1,0,23,width-1,0,23,Color("#C9E5E7"))
			for x in [-width,width]:
				mesh.fill_box(x,1,17,x,1,21,Color("#AFD1D7"))
		var tool := mesh.build_mesh_node("Utensil_" + pose)
		tool.hide()
		_body_root.add_child(tool)
		_utensils[pose] = tool
	# Keep the prop anchors and paint contact point independent of mesh detail.
	var detailed := _style_mode == "upgraded"
	_brush_prop = Node3D.new()
	_brush_prop.name = "PaintbrushProp"
	_brush_prop.position = Vector3(0.5 * vs, -4.6 * vs, 0.0)
	var b_vb := VoxelMeshBuilder.new(CELL if detailed else vs * 0.62)
	if detailed:
		WhaleOutfit.brush(b_vb)
	else:
		b_vb.fill_box(0, -6, 0, 0, 0, 0, Color("#C99764"))
		b_vb.set_voxel(0, -7, 0, Color("#CFD8DC"))
	_brush_prop.add_child(b_vb.build_mesh_node("BrushHandle"))
	var tip_mi := MeshInstance3D.new()
	var tip_box := BoxMesh.new()
	tip_box.size = Vector3(vs * 0.72, vs * 1.45, vs * 0.72)
	tip_mi.mesh = tip_box
	tip_mi.position = Vector3(0.0, -8.2 * vs * 0.62, 0.0)
	_brush_tip_mat = StandardMaterial3D.new()
	_brush_tip_mat.albedo_color = Color("#48C9F5")
	_brush_tip_mat.roughness = 0.45
	tip_mi.material_override = _brush_tip_mat
	_brush_prop.add_child(tip_mi)
	_brush_prop.visible = false
	_right_arm.add_child(_brush_prop)

	# 2. Visible Open Book held in left hand during reading
	_book_prop = Node3D.new()
	_book_prop.name = "BookProp"
	_book_prop.position = Vector3(0.5 * vs, -4.5 * vs, 1.8 * vs)
	_book_prop.set_meta("grip",_book_prop.position)
	var bk_vb := VoxelMeshBuilder.new(CELL if detailed else vs * 0.68)
	if detailed:
		WhaleOutfit.book(bk_vb)
	else:
		bk_vb.fill_box(-2, 0, -1, 2, 0, 2, Color("#2E86AB"))
		bk_vb.fill_box(-2, 1, -1, 0, 1, 2, Color("#FFFDF5"))
		bk_vb.fill_box(1, 1, -1, 2, 1, 2, Color("#FAF4E6"))
	_book_prop.add_child(bk_vb.build_mesh_node("OpenBook"))
	_book_prop.visible = false
	_left_arm.add_child(_book_prop)
	_leaf=Node3D.new()
	var paper:=VoxelMeshBuilder.new(CELL)
	paper.fill_box(0,0,-4,7,0,5,Color("#fff4dc"))
	for r in [-2,0,2]:
		paper.fill_box(2,0,r,5,0,r,Color("#b7ccd4"))
	_leaf.add_child(paper.build_mesh_node("TurningPage"))
	_leaf.position.y=4*CELL
	_book_prop.add_child(_leaf)
	_leaf.hide()

	# 3. Visible Diary Quill Pen attached to right hand during diary_write
	_quill_prop = Node3D.new()
	_quill_prop.name = "QuillProp"
	_quill_prop.position = Vector3(0.5 * vs, -4.6 * vs, 0.5 * vs)
	var q_vb := VoxelMeshBuilder.new(CELL if detailed else vs * 0.55)
	if detailed:
		WhaleOutfit.pen(q_vb)
	else:
		q_vb.fill_box(0, 0, 0, 0, 0, 4, Color("#4A6FA5"))
		q_vb.set_voxel(0, 0, 5, Color("#E2B35D"))
	_quill_prop.add_child(q_vb.build_mesh_node("DiaryPen"))
	_quill_prop.visible = false
	_right_arm.add_child(_quill_prop)


func _clear_props_and_contact() -> void:
	_lounge_actions.clear()
	for utensil in _utensils.values():
		utensil.hide()
	if _brush_prop != null:
		_brush_prop.visible = false
	if _book_prop != null:
		_book_prop.visible = false
	if _quill_prop != null:
		_quill_prop.visible = false
	if _cat_contact_active and _interact_room != null:
		_interact_room.set_cat_pet_reaction(false)
	_cat_contact_active = false
	_stroke_queue.clear()
	_stroke_cursor = 0


func set_interaction_context(room: RoomBuilder, item_id: String, mode: String = "", extra: Dictionary = {}) -> void:
	household_contact = false
	if _cat_contact_active and _interact_room != null:
		_interact_room.set_cat_pet_reaction(false)
		_cat_contact_active = false
	desk_feedback.clear()
	desk_contact=false
	_interact_room = room
	_interact_item_id = item_id
	_interact_mode = mode
	clear_facility()
	_brush_miss=INF
	tool_step = str(extra.get("tool_step",""))
	paint_step = str(extra.get("paint_step","")) if mode in ["paint_strokes","paint_inspect"] else ""
	piece_order=extra.get("facility",{})
	facility_op = str(extra.get("facility",{}).get("op",""))
	_turn_to=str(extra.get("facility",{}).get("face",""))
	_forming = extra.facility if facility_op=="make_bowl" else {}
	if mode=="read" and not facility_op.is_empty() and room!=null:
		var cfg:=room.get_item_config(item_id)
		_reading_seat=cfg.get("type")=="reading_sofa" or cfg.get("purpose")=="seat"
	_counter_started = _anim_time
	_kitchen_op = str(extra.get("cooking",{}).get("op",""))
	_cooking_method = str(extra.get("cooking",{}).get("method",""))
	_stroke_queue.clear()
	_stroke_cursor = 0
	_stroke_timer = 0.0
	if mode == "paint_strokes":
		var cells = extra.get("stroke_cells", [])
		if cells is Array and not cells.is_empty():
			_stroke_queue = cells.duplicate(true)
			var col_hex := str(extra.get("stroke_color", "#48C9F5"))
			if _brush_tip_mat != null:
				_brush_tip_mat.albedo_color = Color.from_string(col_hex, Color("#48C9F5"))
	_update_prop_visibility()


func _update_prop_visibility() -> void:
	for utensil in _utensils.values():
		utensil.hide()
	if _brush_prop != null:
		_brush_prop.visible = (not _is_walking) and (_current_pose in ["paint", "paint_inspect"]) and facility_op not in ["watch_bird","keep_first","finish_day","inspect_pen","store_pen","restore_pen","keep_pen","adjust_easel","clip_draft","take_draft","hang_art","remove_art","frame_art","reply_art","print_piece","clear_piece"]
	if _book_prop != null:
		_book_prop.visible = (not _is_walking) and (_current_pose == "read")
	if _quill_prop != null:
		_quill_prop.visible = (not _is_walking) and (_current_pose == "diary_write")


func _build_classic_body() -> void:
	const VS := 0.065
	var skin := Color("#ffe5d9")
	var hair := Color("#48cae4")
	var hair_hi := Color("#90e0ef")
	var hairpin := Color("#ffd166")
	var hoodie := Color("#f8f9fa")
	var hoodie_trim := Color("#0096c7")
	var pants := Color("#3d5a80")
	var shoe := Color("#2b2d42")
	var eye := Color("#1d3557")

	_left_leg = _make_limb(VS, func(vb: VoxelMeshBuilder) -> void:
		vb.fill_box(-1, -5, -1, 0, -2, 0, pants)
		vb.fill_box(-1, -6, -1, 0, -6, 1, shoe)
	)
	_left_leg.position = Vector3(-0.08, 0.42, 0.0)
	_body_root.add_child(_left_leg)

	_right_leg = _make_limb(VS, func(vb: VoxelMeshBuilder) -> void:
		vb.fill_box(0, -5, -1, 1, -2, 0, pants)
		vb.fill_box(0, -6, -1, 1, -6, 1, shoe)
	)
	_right_leg.position = Vector3(0.08, 0.42, 0.0)
	_body_root.add_child(_right_leg)

	var torso_vb := VoxelMeshBuilder.new(VS)
	torso_vb.fill_box(-2, 0, -1, 2, 5, 1, hoodie)
	torso_vb.fill_box(-2, 0, -1, 2, 0, 1, hoodie_trim)
	torso_vb.fill_box(-1, 2, 2, 1, 3, 2, hoodie_trim)
	var torso_node := torso_vb.build_mesh_node("Torso")
	torso_node.position = Vector3(0.0, 0.42, 0.0)
	_body_root.add_child(torso_node)

	_left_arm = _make_limb(VS, func(vb: VoxelMeshBuilder) -> void:
		vb.fill_box(-1, -4, -1, 0, 0, 0, hoodie)
		vb.fill_box(-1, -5, -1, 0, -5, 0, skin)
	)
	_left_arm.position = Vector3(-0.22, 0.78, 0.0)
	_body_root.add_child(_left_arm)

	_right_arm = _make_limb(VS, func(vb: VoxelMeshBuilder) -> void:
		vb.fill_box(0, -4, -1, 1, 0, 0, hoodie)
		vb.fill_box(0, -5, -1, 1, -5, 0, skin)
	)
	_right_arm.position = Vector3(0.22, 0.78, 0.0)
	_body_root.add_child(_right_arm)

	_head_pivot = _make_limb(VS, func(vb: VoxelMeshBuilder) -> void:
		vb.fill_box(-3, 0, -3, 3, 5, 2, skin)
		vb.fill_box(-3, 4, -3, 3, 6, 3, hair)
		vb.fill_box(-3, 0, -3, 3, 5, -2, hair)
		vb.fill_box(-3, 1, -2, -3, 5, 2, hair)
		vb.fill_box(3, 1, -2, 3, 5, 2, hair)
		vb.fill_box(-2, 4, 3, 2, 5, 3, hair)
		vb.set_voxel(-1, 6, 2, hair_hi)
		vb.set_voxel(0, 6, 2, hair_hi)
		vb.set_voxel(2, 5, 3, hairpin, true)
		vb.set_voxel(-1, 2, 3, eye)
		vb.set_voxel(1, 2, 3, eye)
		vb.set_voxel(-2, 1, 3, Color("#ffafcc"))
		vb.set_voxel(2, 1, 3, Color("#ffafcc"))
	)
	_head_pivot.position = Vector3(0.0, 0.84, 0.0)
	_body_root.add_child(_head_pivot)
	_build_handheld_props(VS)


func _make_limb(vs: float, build_fn: Callable) -> Node3D:
	var pivot := Node3D.new()
	var vb := VoxelMeshBuilder.new(vs)
	build_fn.call(vb)
	pivot.add_child(vb.build_mesh_node("Limb"))
	return pivot


func clear_room_path() -> void:
	bed_motion.clear(self)
	quiet_rest=false
	# Switching rooms invalidates coordinates. Do not emit a false arrival.
	set_private_use(false)
	_path = []
	_path_idx = 0
	_is_walking = false
	_has_look_target = false
	_current_pose = "idle"
	_clear_props_and_contact()


func walk_along_path(world_path: Array[Vector3], final_look_target: Vector3 = Vector3.ZERO, has_look: bool = false) -> void:
	set_private_use(false)
	_path = world_path
	_path_idx = 0
	_look_target = final_look_target
	_has_look_target = has_look
	quiet_rest=false
	if bed_motion.bound() and bed_motion.phase>0.:
		bed_motion.leaving=true
		_is_walking=true
		_clear_props_and_contact()
		return
	bed_motion.clear(self)
	if _path.is_empty():
		_is_walking = false
		_current_pose = "idle"
		_clear_props_and_contact()
		arrived_at_destination.emit()
	else:
		_is_walking = true
		_current_pose = "walk"
		_clear_props_and_contact()


var _silent_display: bool = false


func set_lip_sync_envelope(frames: Array, rate_hz: float = 20.0) -> void:
	if _silent_display or _current_pose == "sleep":
		stop_lip_sync()
		return
	_lip_sync_frames = frames.duplicate()
	_lip_sync_rate_hz = maxf(rate_hz, 1.0)
	_lip_sync_elapsed = 0.0
	_lip_sync_active = not _lip_sync_frames.is_empty()


func stop_lip_sync() -> void:
	_lip_sync_active = false
	_lip_sync_frames.clear()
	_lip_sync_elapsed = 0.0
	_lip_sync_amp = 0.0
	if _mouth_open_node != null:
		_mouth_open_node.visible = false


func _update_lip_sync(delta: float) -> void:
	if _mouth_open_node == null:
		return
	if not _lip_sync_active or _lip_sync_frames.is_empty() or _silent_display or _current_pose == "sleep":
		_lip_sync_amp = 0.0
		_mouth_open_node.visible = false
		return
	_lip_sync_elapsed += delta
	var idx := int(floor(_lip_sync_elapsed * _lip_sync_rate_hz))
	if idx >= _lip_sync_frames.size():
		stop_lip_sync()
		return
	var amp := clampf(float(_lip_sync_frames[idx]), 0.0, 1.0)
	_lip_sync_amp = amp
	if amp < 0.08:
		_mouth_open_node.visible = false
	else:
		_mouth_open_node.visible = true
		_mouth_open_node.scale = Vector3(1.0 + amp * 0.25, 0.65 + amp * 0.95, 1.0)


func _update_face_expression() -> void:
	if _face_mat == null:
		return
	if not _face_override.is_empty():
		_face_mat.set_shader_parameter("blink_amount", 1.0 if _face_override == "blink" else 0.0)
		_face_mat.set_shader_parameter("sleep_amount", 1.0 if _face_override == "sleep" else 0.0)
		_face_mat.set_shader_parameter("happy_amount", 1.0 if _face_override == "happy" else 0.0)
		_face_mat.set_shader_parameter("puff_cheeks", _face_override == "puff")
		_face_mat.set_shader_parameter("mouth_open", 0.75 if _face_override == "speak" else 0.0)
		return
	var is_sleep := (_current_pose == "sleep")
	var is_blink := (_blink_eyelids != null and _blink_eyelids.visible and not is_sleep)
	var is_happy := (not is_sleep) and ((greeting_active() and _express_mode in ["wave", "showcase", "nod"]) or (_current_pose == "pet_cat" and _cat_contact_active))
	var idle_ok := (_current_pose == "idle" and not _is_walking and not greeting_active() and not _silent_display and not _lip_sync_active)
	var eff_sleep:float = (bed_motion.eyelids if bed_motion.bound() else 1.0) if is_sleep else (clampf(_idle_face_sleep, 0.0, 1.0) if idle_ok else 0.0)
	var eff_blink := 1.0 if is_blink else 0.0
	if is_blink and _blink_phase > 0.0:
		eff_blink = smoothstep(0.0,0.065,_blink_phase)*smoothstep(0.0,0.038,0.14-_blink_phase)
	var eff_happy := 1.0 if is_happy else (clampf(_idle_face_happy, 0.0, 1.0) if idle_ok else 0.0)
	var eff_mouth := (clampf(_lip_sync_amp, 0.0, 1.0) if _lip_sync_active else (clampf(_idle_face_mouth, 0.0, 1.0) if idle_ok else 0.0)) if not is_sleep else 0.0
	if not _lip_sync_active and not _is_walking and not greeting_active() and not _private_use:
		var t := _anim_time-_counter_started
		if _current_pose=="eat":
			eff_mouth=.42*_bite
			eff_blink=maxf(eff_blink,.35*_bite)
		elif _current_pose in ["tea_sip","water_sip"]:
			var sip := smoothstep(2.65,3.25,t)*(1.-smoothstep(4.,4.55,t))
			eff_blink=maxf(eff_blink,.86*sip)
			eff_mouth=.21*sip
		elif _current_pose=="wash_hands":
			eff_blink=maxf(eff_blink,.48*smoothstep(.85,1.,sin(t*3.)))
		elif _current_pose=="cat_play" and household_contact:
			eff_happy=maxf(eff_happy,.68)
		elif _current_pose in ["inspect_low","table_sit"] and _interact_mode.begins_with("local_"):
			var glance := smoothstep(.2,.7,t)*(1.-smoothstep(.95,1.5,t))
			eff_blink=maxf(eff_blink,.32*glance)
			eff_mouth=maxf(eff_mouth,.12*glance)
		elif _current_pose=="paint_inspect":
			eff_blink=maxf(eff_blink,.23*smoothstep(.65,1.,sin(_anim_time*2.)))
		elif _current_pose in ["paint","computer_type","read"]:
			eff_blink=maxf(eff_blink,.19*smoothstep(.5,1.,sin(t*1.8)))
		elif quiet_rest and _current_pose=="lounge_sit":
			eff_sleep=maxf(eff_sleep,rest_weight*.72)
	_face_mat.set_shader_parameter("sleep_amount", eff_sleep)
	_face_mat.set_shader_parameter("blink_amount", eff_blink)
	_face_mat.set_shader_parameter("happy_amount", eff_happy)
	_face_mat.set_shader_parameter("puff_cheeks", idle_ok and _idle_sub_action == "hands_clasp_shy")
	_face_mat.set_shader_parameter("mouth_open", eff_mouth)


func set_face_expression_override(expr: String) -> void:
	_face_override = expr
	_update_face_expression()


func get_idle_sub_actions() -> Array[String]:
	return IDLE_SUB_ACTIONS.duplicate()


func set_idle_sub_action(action_name: String, duration: float = 4.2) -> void:
	if action_name in IDLE_SUB_ACTIONS:
		_idle_sub_action = action_name
		_idle_sub_elapsed = 0.0
		_idle_sub_duration = maxf(duration, 1.0)
		_idle_last_picked = action_name


func _reset_idle_sub_action() -> void:
	_idle_sub_action = "breathe_sway"
	_idle_sub_elapsed = 0.0
	_idle_sub_duration = randf_range(3.2, 5.5)
	_idle_face_happy = 0.0
	_idle_face_sleep = 0.0
	_idle_face_mouth = 0.0


func _advance_idle_sub_action(delta: float) -> void:
	if _current_pose != "idle" or _is_walking or greeting_active():
		_idle_face_happy = 0.0
		_idle_face_sleep = 0.0
		_idle_face_mouth = 0.0
		if _idle_sub_action != "breathe_sway":
			_idle_sub_action = "breathe_sway"
			_idle_sub_elapsed = 0.0
		return
	_idle_sub_elapsed += delta
	if _idle_sub_elapsed >= _idle_sub_duration:
		_idle_sub_elapsed = 0.0
		if _idle_sub_action != "breathe_sway":
			# Always settle briefly in calm breathe_sway between expressive micro-actions
			_idle_sub_action = "breathe_sway"
			_idle_sub_duration = randf_range(3.5, 6.5)
		else:
			var choices: Array[String] = []
			for act in IDLE_SUB_ACTIONS:
				if act != "breathe_sway" and act != _idle_last_picked:
					choices.append(act)
			if choices.is_empty():
				_idle_sub_action = "curious_look"
			else:
				_idle_sub_action = choices[randi() % choices.size()]
			_idle_last_picked = _idle_sub_action
			match _idle_sub_action:
				"stretch_yawn":
					_idle_sub_duration = 3.8
				"fin_ear_flutter":
					_idle_sub_duration = 2.8
				"happy_hum_bounce":
					_idle_sub_duration = 4.6
				"tail_peek":
					_idle_sub_duration = 4.0
				"hands_clasp_shy":
					_idle_sub_duration = 4.4
				_:
					_idle_sub_duration = 4.2


func use_screen_bubble() -> void:
	# Main uses a screen-space projection. Keep the standalone viewer's label
	# available there, but don't let style or silence changes reveal it here.
	_thought_label.layers = 0


func set_silent_display(silent: bool) -> void:
	_silent_display = silent
	if silent:
		stop_lip_sync()
	if _thought_label != null:
		_thought_label.visible = not silent


func _clear_private_frame() -> void:
	private_frame=_private_use


func set_private_use(active: bool) -> void:
	# Hide the entire actor, including props, thought bubble and shadows, from
	# every viewport. Restoring a style while the door is shut cannot expose her.
	if active == _private_use:
		return
	_private_use = active
	private_frame=true
	if not active and not RenderingServer.frame_post_draw.is_connected(_clear_private_frame):
		RenderingServer.frame_post_draw.connect(_clear_private_frame,CONNECT_ONE_SHOT)
	if active:
		_visible_before_private = visible
		finish_greeting()
		hide()
	else:
		visible = _visible_before_private


func set_activity_pose(pose: String, bubble_text: String) -> void:
	if _private_use and pose != "shower":
		return
	if pose != "pet_cat" and _cat_contact_active and _interact_room != null:
		_interact_room.set_cat_pet_reaction(false)
		_cat_contact_active = false
	_lounge_actions.clear()
	if pose!="sleep":
		bed_motion.clear(self)
	elif _interact_room!=null and not bed_motion.bound():
		bed_motion.begin(self,_interact_room,_interact_item_id)
	if pose not in ["idle","lounge_sit"]: quiet_rest=false
	_current_pose = pose
	_update_prop_visibility()
	if _silent_display:
		if _thought_label != null:
			_thought_label.visible = false
	else:
		set_thought(bubble_text)


func greeting_active() -> bool:
	return _wave_left > 0.0


func can_greet() -> bool:
	return not _private_use and not _is_walking and _current_pose != "sleep" and not greeting_active()


func observer_view() -> Dictionary:
	if _private_use:
		return {"in_frame": false, "greeting": false}
	var cam := get_viewport().get_camera_3d()
	if cam == null:
		return {}
	var line := cam.global_position - (global_position + Vector3.UP)
	var angle := rad_to_deg(atan2(line.x, line.z))
	var side := str(["南", "东南", "东", "东北", "北", "西北", "西", "西南"][posmod(roundi(angle / 45.0), 8)])
	var screen := cam.unproject_position(global_position + Vector3.UP)
	var visible_here := not cam.is_position_behind(global_position) and get_viewport().get_visible_rect().has_point(screen)
	return {"from": side, "elevation": roundi(rad_to_deg(atan2(line.y, Vector2(line.x,line.z).length()))),
		"distance": snappedf(line.length(), 0.1), "in_frame": visible_here, "greeting": greeting_active()}


func hit_character(pos: Vector2) -> bool:
	if _private_use:
		return false
	var cam := get_viewport().get_camera_3d()
	if cam == null or cam.is_position_behind(global_position):
		return false
	var top := cam.unproject_position(global_position + Vector3.UP * 1.06)
	var feet := cam.unproject_position(global_position + Vector3.UP * 0.18)
	var radius := top.distance_to(cam.unproject_position(global_position + Vector3.UP * 1.06 + cam.global_basis.x * 0.32))
	return Geometry2D.get_closest_point_to_segment(pos, top, feet).distance_to(pos) <= maxf(radius, 14.0)


func express_to_observer(mode: String, text: String = "", trigger: String = "model_choice", duration: float = 2.6) -> bool:
	## Non-blocking expressive response overlay driven by Kuangquanshui's own decision.
	## Never wakes a sleeping character, never drops props, and never cancels walking or active work!
	if _private_use or _current_pose == "sleep":
		return false
	var m := mode.strip_edges().to_lower()
	if m.is_empty() or m == "none":
		last_greeting = {"at": Time.get_datetime_string_from_system(), "trigger": trigger, "mode": "none", "text": "", "view": observer_view()}
		return false
	_express_mode = m
	_before_wave_yaw = rotation.y
	_wave_started = _anim_time
	_wave_duration = clampf(duration, 1.2, 4.5)
	_wave_left = _wave_duration
	if not text.is_empty() and not _silent_display and _thought_label != null:
		_thought_label.text = text
	last_greeting = {"at": Time.get_datetime_string_from_system(), "trigger": trigger, "mode": m, "text": text, "view": observer_view()}
	return true


func greet(text: String, trigger: String) -> void:
	if greeting_active():
		return
	express_to_observer("wave", text, trigger, WAVE_SECONDS)


func finish_greeting() -> void:
	if not greeting_active():
		return
	_wave_left = 0.0
	_express_mode = "none"
	if _thought_label != null:
		_thought_label.text = _normal_text if not _silent_display else ""


func _apply_express_overlay(delta: float) -> void:
	var cam := get_viewport().get_camera_3d()
	if cam == null or _wave_left <= delta or _current_pose == "sleep":
		finish_greeting()
		return
	_wave_left -= delta
	var t := _anim_time - _wave_started
	var mix := smoothstep(0.0, 0.35, t) * smoothstep(0.0, 0.45, _wave_left)
	var head_world := global_position + Vector3.UP * 1.05
	var line := cam.global_position - head_world
	var desired_yaw := atan2(line.x, line.z)
	var rel_yaw := clampf(wrapf(desired_yaw - rotation.y, -PI, PI), -1.05, 1.05)
	var pitch := -atan2(line.y, maxf(Vector2(line.x, line.z).length(), 0.1))

	# Smoothly overlay gaze + optional gesture on top of current pose without disrupting feet/props!
	_head_pivot.rotation.y = lerpf(_head_pivot.rotation.y, rel_yaw, mix)
	_head_pivot.rotation.x = lerpf(_head_pivot.rotation.x, clampf(pitch, -0.55, 0.25), mix)
	match _express_mode:
		"weary":
			_head_pivot.rotation.x = lerpf(_head_pivot.rotation.x,0.18,mix)
			_head_pivot.rotation.z = lerpf(_head_pivot.rotation.z,-0.12,mix)
			if _face_mat != null:
				_face_mat.set_shader_parameter("blink_amount",mix * smoothstep(-0.1,0.6,sin(t*2.3)))
		"glance":
			_head_pivot.rotation.z = lerpf(_head_pivot.rotation.z, 0.06 * sin(t * 2.4), mix)
		"nod":
			_head_pivot.rotation.x += sin(t * 7.5) * 0.16 * mix
		"tilt":
			_head_pivot.rotation.z = lerpf(_head_pivot.rotation.z, 0.22, mix)
		"wave":
			_head_pivot.rotation.z = lerpf(_head_pivot.rotation.z, 0.08 * sin(t * 3.0), mix)
			if not _is_walking and not (_current_pose in ["paint", "pet_cat"]):
				_right_arm.rotation.x = lerpf(_right_arm.rotation.x, -0.26, mix)
				_right_arm.rotation.z = lerpf(_right_arm.rotation.z, 2.35 + 0.26 * sin(t * 8.0), mix)
		"showcase":
			# Subtle side-turn & open presenting gesture toward current work
			_head_pivot.rotation.z = lerpf(_head_pivot.rotation.z, 0.08, mix)
			if not _is_walking:
				_left_arm.rotation.x = lerpf(_left_arm.rotation.x, -0.85, mix)
				_left_arm.rotation.z = lerpf(_left_arm.rotation.z, -0.45, mix)


func set_thought(bubble_text: String) -> void:
	_normal_text = bubble_text
	if _thought_label != null and not greeting_active():
		_thought_label.text = bubble_text if not _silent_display else ""


func _attention_allowed()->bool:
	return (_current_pose in ["idle","lounge_sit","inspect_low","window_gaze","computer_observe"] and not _is_walking and not quiet_rest
		and not _private_use and not _silent_display and not _lip_sync_active and not greeting_active()
		and not frozen_motion and not bed_motion.bound() and desktop_display==null
		and facility_op.is_empty() and tool_step.is_empty() and _kitchen_op.is_empty()
		and is_visible_in_tree() and rest_weight<=0 and _glance_time<=0)


func notice_touch(kind:String,target:Vector3)->bool:
	if not _attention_allowed() or not target.is_finite():return false
	# Follow quick pointing changes without replaying or extending the gesture.
	if not attention_kind.is_empty() and kind==attention_kind:
		_attention_target=target
		return true
	if kind not in ["floor","wave","touch","lean","point"] or _anim_time<_attention_next.get(kind,0.):return false
	_attention_next[kind]=_anim_time+1.65
	_attention_target=target
	attention_kind=kind
	_attention_age=0
	return true


func _touch_pose(delta:float)->void:
	_attention_age+=delta
	if _attention_age>=1.32 or not _attention_allowed():
		attention_kind=""
		return
	var t:=_attention_age
	var amount:=smoothstep(0,.17,t)*(1.-smoothstep(.81,1.32,t))
	var line:=_head_pivot.get_parent_node_3d().global_basis.inverse()*(_attention_target-_head_pivot.global_position)
	var yaw:=clampf(atan2(line.x,line.z),-1.1,1.1)
	var pitch:=clampf(-atan2(line.y,maxf(.01,Vector2(line.x,line.z).length())),-.49,.53)
	var floor_touch:=attention_kind=="floor"
	var tilt:=(-.08*yaw if floor_touch else .16*sin(3.2*t))
	_head_pivot.rotation=_head_pivot.rotation.lerp(Vector3(pitch,yaw*.85,tilt),amount)
	_body_root.rotation.y+=yaw*.15*amount
	if floor_touch:
		_body_root.rotation.x+=.07*amount
	elif attention_kind in ["lean","point"] and _current_pose=="idle" and not (is_instance_valid(_held_picture) and _held_picture.visible):
		var bend:=attention_kind=="lean"
		_body_root.rotation.x+=(.18 if bend else .04)*amount
		var arm:=_right_arm if line.x>=0 else _left_arm
		var angle:=.48 if bend else 1.16
		arm.rotation=arm.rotation.lerp(Vector3(-angle,yaw,.23 if line.x>=0 else -.23),amount)
	elif attention_kind=="wave" and _current_pose!="lounge_sit" and not (is_instance_valid(_held_picture) and _held_picture.visible):
		var lift:=smoothstep(.06,.31,t)*(1.-smoothstep(.74,1.21,t))
		_right_arm.rotation=_right_arm.rotation.lerp(Vector3(-.25,0,2.05+.22*sin(12*t)),lift)


func _screen_glance(delta: float) -> void:
	if quiet_rest: return
	_glance_wait -= delta
	if _glance_wait > 0.0 and _glance_time <= 0.0:
		return
	if _is_walking or _private_use or not is_visible_in_tree() or _silent_display or _lip_sync_active \
			or greeting_active() or _current_pose not in ["idle","watch_cat","lounge_sit","window_gaze"] \
			or (_glance_time > 0 and _glance_pose != _current_pose):
		_glance_time = 0.0
		_glance_wait = maxf(4.0,_glance_wait)
		return
	if _glance_time <= 0.0 and _current_pose == "idle" and (_idle_sub_action != "breathe_sway" or _idle_sub_duration-_idle_sub_elapsed < 2.0):
		return
	var cam := get_viewport().get_camera_3d()
	if cam == null or _head_pivot == null:
		return
	var line := _head_pivot.get_parent_node_3d().global_basis.inverse() * (cam.global_position - _head_pivot.global_position)
	var yaw := atan2(line.x,line.z)
	if _glance_time <= 0.0:
		if absf(yaw) > 1.85:
			_glance_wait = 7.0
			return
		_glance_pose = _current_pose
		_glance_wait = _glance_rng.randf_range(48,102)
	_glance_time += delta
	var blend := smoothstep(0,0.46,_glance_time) * (1.0-smoothstep(1.24,1.96,_glance_time))
	var pitch := -atan2(line.y,maxf(0.01,Vector2(line.x,line.z).length()))
	var target := Vector3(clampf(pitch,-0.56,-0.18),clampf(yaw,-0.88,0.88),0.065)
	_head_pivot.rotation = _head_pivot.rotation.lerp(target,blend)
	if _glance_time >= 1.96:
		_glance_time = 0.0


# Writing global_position decomposes the rotated basis every step. Over long
# walks this makes the avatar shrink and invalidates unchanged passage proofs.
func _place_walk_step(point: Vector3) -> void:
	var parent := get_parent_node_3d()
	position = point if top_level or parent == null else parent.to_local(point)


func _process(delta: float) -> void:
	if frozen_motion and (bed_motion.bound() or not facility_op.is_empty() or not tool_step.is_empty() or not _kitchen_op.is_empty()): return
	if bed_motion.leaving:
		_anim_time+=delta
		_animate_limbs(delta)
		_update_face_expression()
		if not bed_motion.bound():
			_is_walking=_path_idx<_path.size()
			_current_pose="walk" if _is_walking else "idle"
			if not _is_walking: arrived_at_destination.emit()
		return
	var previous_yaw := rotation.y
	var travelled := 0.0
	_anim_time += delta
	# Natural blinking cadence (and softly closed eyes when sleeping)
	if _blink_eyelids != null:
		if _current_pose == "sleep":
			_blink_eyelids.visible = not bed_motion.bound() or bed_motion.eyelids>.65
		else:
			if _blink_phase > 0.0:
				_blink_phase -= delta
				_blink_eyelids.visible = _blink_phase > 0.0
			else:
				_blink_eyelids.visible=false
				_blink_timer -= delta
				if _blink_timer <= 0.0:
					_blink_phase = 0.14
					_blink_timer = randf_range(2.8, 4.8)
					_blink_eyelids.visible = true

	if _is_walking and _path_idx < _path.size():
		var target := _path[_path_idx]
		target.y = global_position.y
		var to_target := target - global_position
		var dist := to_target.length()
		if dist < 0.06:
			travelled = dist
			_place_walk_step(target)
			walked_center.emit()
			_path_idx += 1
			if _path_idx >= _path.size():
				_is_walking = false
				_current_pose = "idle"
				arrived_at_destination.emit()
		else:
			var dir := to_target / dist
			travelled = minf(move_speed * delta, dist)
			_place_walk_step(global_position + dir * travelled)
			var target_yaw := atan2(dir.x, dir.z)
			rotation.y = lerp_angle(rotation.y, target_yaw, clampf(delta * 10.0, 0.0, 1.0))
	elif _current_pose in ["pet_cat","watch_cat"] and _interact_room != null:
		var head := _interact_room.get_item_interaction_point(_interact_item_id,"pet_head")
		if head.get("ok",false):
			var dir: Vector3 = head.position - global_position
			rotation.y = lerp_angle(rotation.y,atan2(dir.x,dir.z),minf(delta*7.0,1))
	elif _has_look_target and _current_pose not in ["lounge_sit","tea_sip","water_sip","cat_play","cat_feed"]:
		var look_dir := _look_target - global_position
		look_dir.y = 0.0
		if look_dir.length_squared() > 0.01:
			var target_yaw := atan2(look_dir.x, look_dir.z)
			rotation.y = lerp_angle(rotation.y, target_yaw, clampf(delta * 7.0, 0.0, 1.0))

	_update_lip_sync(delta)
	_advance_idle_sub_action(delta)
	if desktop_display!=null and _current_pose=="idle" and desktop_display.activity=="stroll":
		_current_pose = "walk"
		_animate_limbs(delta,desktop_distance,0)
		_current_pose = "idle"
	else:
		_animate_limbs(delta,travelled,wrapf(rotation.y-previous_yaw,-PI,PI))
	_update_face_expression()
	if attention_kind.is_empty(): _screen_glance(delta)
	else: _touch_pose(delta)
	if greeting_active():
		_apply_express_overlay(delta)
	if desktop_display!=null and _current_pose=="idle":
		desktop_display.pose(self)


func _aim_arm_at_world(arm: Node3D, target_world: Vector3) -> void:
	if arm == null:
		return
	var shoulder_world := arm.global_position
	var local_dir := global_transform.basis.inverse() * (target_world - shoulder_world)
	if local_dir.length_squared() < 0.00001:
		return
	# Default arm hangs along local -Y (0, -1, 0).
	# Rotate arm so its -Y axis points directly along local_dir!
	var d := local_dir.normalized()
	# First yaw/roll Z from X vs (-Y, Z), then pitch X from Z vs -Y
	var pitch := -atan2(d.z, -d.y)
	var cos_p := cos(pitch)
	var sin_p := sin(pitch)
	var y_after := -d.y * cos_p + d.z * sin_p
	var roll := atan2(d.x, maxf(y_after, 0.05))
	arm.rotation = Vector3(clampf(pitch, -2.55, 0.65), 0.0, clampf(roll, -0.95, 0.95))


func _step_body_for_contact(target_world: Vector3, desired_shoulder_dist: float, crouch_y: float, delta: float) -> void:
	## Smoothly steps _body_root closer to target_world so chibi arms genuinely reach the contact surface
	## without stretching limbs or moving global_position off the interact cell!
	var local_target := global_transform.affine_inverse() * target_world
	var horiz := Vector2(local_target.x, local_target.z)
	var dist_xz := horiz.length()
	var sc := maxf(scale.x, 0.01)
	var max_step := (0.96 if _at_board() else 0.72) / sc
	var desired_local := desired_shoulder_dist / sc
	var step_dist := clampf(dist_xz - desired_local, 0.0, max_step)
	var target_off := Vector3(0.0, crouch_y, 0.0)
	if dist_xz > 0.01 and step_dist > 0.0:
		var dir_xz := horiz / dist_xz
		target_off.x = dir_xz.x * step_dist
		target_off.z = dir_xz.y * step_dist
	_contact_offset = _contact_offset.lerp(target_off, clampf(delta * 10.0, 0.0, 1.0))
	_body_root.position = _contact_offset


var fitting:Node3D
var fitting_target:=Vector3.ZERO


var bath_stool:Node3D
var bath_feet:Array[Node3D]=[]
var piece_order:Dictionary={}
var pocket_item:Node3D
var pocket_original:Node3D
var pocket_label:=""


func clear_facility() -> void:
	if is_instance_valid(pocket_original):pocket_original.show()
	if is_instance_valid(pocket_item):
		pocket_item.hide()
		pocket_item.queue_free()
	pocket_original=null
	pocket_item=null
	pocket_label=""
	if is_instance_valid(bath_stool): bath_stool.position=preload("res://scripts/voxel/home_pieces.gd").STORED
	bath_stool=null
	for limb in bath_feet:
		if not is_instance_valid(limb): continue
		var boot:=limb.get_parent().get_node_or_null("Limb")
		if boot: boot.show()
		limb.hide()
		limb.queue_free()
	bath_feet.clear()
	piece_order={}
	tool_step=""
	fitting=null
	joinery_result={}
	if is_instance_valid(_stool):
		_stool.rotation.y=preload("res://scripts/integrations/exhibit_room.gd").YAW if _stool.get_meta("face")=="鲸鱼" else 0.0
	_stool=null
	stool_occupied=false
	_seat_seen=false
	_reading_seat=false
	if is_instance_valid(_leaf):
		_leaf.hide()
		_leaf.rotation.z=0.0
	if is_instance_valid(_book_prop):
		_book_prop.position=_book_prop.get_meta("grip")
		_book_prop.scale=Vector3.ONE
		_book_prop.rotation=Vector3.ZERO
	facility_op=""
	_forming={}
	facility_contact=false
	if is_instance_valid(_tray):
		_tray.hide()
		_tray.queue_free()
	_tray=null


func _drawer_part(dim: Vector3, offset: Vector3, color: Color) -> void:
	var part := MeshInstance3D.new()
	var block := BoxMesh.new()
	block.size=dim
	var material := StandardMaterial3D.new()
	material.albedo_color=color
	block.material=material
	part.mesh=block
	_tray.add_child(part)
	part.position=offset


func _painting_stance() -> void:
	painting_low=not _is_walking and _current_pose=="paint" and _interact_room!=null and _interact_room.easel_height(_interact_item_id)<0
	if not painting_low:
		if is_instance_valid(_paint_seat): _paint_seat.hide()
		return
	if not is_instance_valid(_paint_seat):
		var v:=VoxelMeshBuilder.new(.02)
		for x in [-9,7]:
			for z in [-7,5]:
				v.fill_box(x,0,z,x+1,8,z+1,Color("#A06C49"))
		v.fill_box(-10,9,-8,9,10,7,Color("#EAB979"))
		v.fill_box(-9,11,-7,8,12,6,Color("#438782"))
		_paint_seat=v.build_mesh_node("PaintingStool")
		add_child(_paint_seat)
	_paint_seat.show()
	# Place the stool once for this paper height, independent of stroke coordinates.
	var center:=_interact_room.get_item_interaction_point(_interact_item_id,"canvas_cell",{})
	var offset:=0.
	if center.get("ok",false) and is_instance_valid(_brush_prop):
		var tip:Node3D=_brush_prop.get_child(1)
		var reach:=(_brush_prop.transform*tip.position).length()
		var shoulder:=_right_arm.position+Vector3.DOWN*.16
		var to_paper:=to_local(center.position)-shoulder
		var forward:=sqrt(maxf(.0,reach*reach-to_paper.x*to_paper.x-to_paper.y*to_paper.y))
		offset=clampf(to_paper.z-forward,0.,.22)
	_paint_seat.position=Vector3(0,0,offset-.015)
	_left_leg.rotation.x=-1.07
	_right_leg.rotation.x=-1.07


func _aim_brush(target:Vector3,contact:bool) -> void:
	if not is_instance_valid(_brush_prop): return
	var tip:Node3D=_brush_prop.get_child(1)
	var vector:=_brush_prop.transform*tip.position
	var local:=_body_root.to_local(target)-_right_arm.position
	if local.length()<.01: return
	_right_arm.quaternion=Quaternion(vector.normalized(),local.normalized())
	if contact: _brush_miss=minf(_brush_miss,tip.global_position.distance_to(target))


func _read_page(delta:float) -> void:
	var t:=clampf((_anim_time-_counter_started)/5.0,0.0,1.0)
	var hold:=smoothstep(0.0,0.20,t)*(1.0-smoothstep(0.84,1.0,t))
	var turn:=smoothstep(0.34,0.64,t)
	var reach:=sin(turn*PI)
	if facility_op in ["celebrate_day","greet_guest","admit_guest","see_off"]:
		_book_prop.visible=false
		_right_arm.rotation=Vector3(-1.84,.08,-.74+.35*sin(t*TAU*3))*hold
		_left_arm.rotation=Vector3(-.4,0,.46 if facility_op=="admit_guest" else .12)*hold
		if facility_op=="celebrate_day": _left_arm.rotation=Vector3(-1.84,-.08,.68)*hold
		if facility_op=="admit_guest":
			_right_arm.rotation=Vector3(-1.13,.19,-.34-.62*turn)*hold
			_head_pivot.rotation.y=.54*turn*hold
		elif facility_op=="see_off":
			_right_arm.rotation.z+=.28*reach
			_head_pivot.rotation.y=-.37*turn*hold
		_head_pivot.rotation.x=.16*reach
		if hold>.9 and t>.55: facility_contact=true
		return
	if _reading_seat:
		var toward:=_interact_room.get_item_world_center(_interact_item_id)-global_position
		_step_body_for_contact(global_position+toward.limit_length(0.82)*hold,0,-0.16*hold,delta)
		_left_leg.rotation.x=-1.14*hold
		_right_leg.rotation.x=-1.14*hold
	else:
		_body_root.position.y=0.01*sin(t*TAU)
	_left_arm.rotation=Vector3(-1.1*hold,-0.24,0.26)
	_right_arm.rotation=Vector3(-hold*(0.75+0.47*reach),0.18,-0.3-reach*0.36)
	_head_pivot.rotation.x=0.25*hold
	_head_pivot.rotation.y=0.12*sin(TAU*t)
	_book_prop.scale=Vector3.ONE*maxf(0.05,hold)
	_book_prop.rotation.x=0.87*hold
	_leaf.visible=t>0.18 and t<0.85
	if facility_op in preload("res://scripts/integrations/study_aids.gd").SHELF:
		_body_root.position.y=-.16*hold
		_head_pivot.rotation.x=.45*hold
		var slide:=.38*turn if facility_op!="free_books" else .38*(1.-turn)
		_left_arm.rotation.z=(.48-slide)*hold
		_right_arm.rotation.z=-_left_arm.rotation.z
		_book_prop.scale*=.08 if facility_op.ends_with("books") else .74
	if facility_op in preload("res://scripts/integrations/soft_goods.gd").MAIL:
		_book_prop.scale*=.72
		_right_arm.rotation.x-=.27*reach
		_head_pivot.rotation.y=.24*sin(TAU*t)
	_leaf.rotation.z=turn*PI
	Gesture.reading(self,t,hold,turn)
	if hold>0.95 and t>=0.57 and _book_prop.visible and _leaf.visible:
		facility_contact=true


func _tend_pot(delta:float) -> void:
	var elapsed:=_anim_time-_counter_started
	var reach:=smoothstep(.2,1.4,elapsed)*(1.0-smoothstep(3.5,4.7,elapsed))
	var tilt:=smoothstep(1.35,2.1,elapsed)*(1.0-smoothstep(2.9,3.45,elapsed))
	var ahead:=(_interact_room.get_item_world_center(_interact_item_id)-global_position)*Vector3(1,0,1)
	ahead=ahead.normalized()
	var side:=global_basis.x.normalized()
	var hand:=global_position+ahead*(.28+.26*reach)+Vector3.UP*.82
	_step_body_for_contact(hand,.34,-.06*reach,delta)
	_head_pivot.rotation.x=.2*reach
	if facility_op=="plant_seed":
		_aim_arm_at_world(_left_arm,hand-side*.12)
		_aim_arm_at_world(_right_arm,hand+ahead*(.08+.12*tilt)+side*.09+Vector3.UP*(.06*sin(elapsed*7)-.13*tilt))
	else:
		var water:=facility_op=="water_plant"
		if not is_instance_valid(_tray):
			_tray=Node3D.new()
			_interact_room.add_child(_tray)
			if water:
				_drawer_part(Vector3(.23,.20,.18),Vector3.ZERO,Color("#49A995"))
				_drawer_part(Vector3(.08,.08,.23),Vector3(0,.04,.17),Color("#8ED6C7"))
				for i in 3: _drawer_part(Vector3(.025,.025,.025),Vector3.ZERO,Color("#68BDE1"))
			else:
				_drawer_part(Vector3(.28,.16,.06),Vector3.ZERO,Color("#354F62"))
				_drawer_part(Vector3(.095,.095,.04),Vector3(0,0,.05),Color("#83C4D4"))
				_drawer_part(Vector3(.065,.03,.03),Vector3(.08,.09,0),Color("#FFF2CC"))
		if not water: hand+=Vector3.UP*.37*reach
		_tray.global_transform=Transform3D(global_basis.orthonormalized()*Basis(Vector3.RIGHT,.64*tilt if water else .12),hand)
		_tray.visible=reach>.04
		if water:
			for i in 3:
				var drop:Node3D=_tray.get_child(i+2)
				drop.visible=tilt>.6
				var nozzle:=_tray.to_global(Vector3(0,.04,.28))
				var wrapper:Node3D=_interact_room._item_nodes.get(_interact_item_id)
				var pot:=wrapper.get_node_or_null("SeedPot") if wrapper else null
				var soil:Vector3=pot.to_global(Vector3(.072,.5,.03)) if pot else nozzle+ahead*.06-Vector3.UP*.25
				var fall:=fmod(elapsed*2.5+i/3.,1.)
				drop.global_position=nozzle.lerp(soil,fall)+Vector3.UP*.115*fall*(1.-fall)
		_aim_arm_at_world(_left_arm,hand-side*.13)
		_aim_arm_at_world(_right_arm,hand+side*.13)
	if elapsed>2.2 and reach>.8: facility_contact=true


func _by_whale(delta:float) -> void:
	var gallery=preload("res://scripts/integrations/exhibit_room.gd")
	var elapsed:=_anim_time-_counter_started
	var enter:=smoothstep(.1,1.3,elapsed)*(1.-smoothstep(3.4,4.6,elapsed))
	var base:Node3D=gallery._base(_interact_room._item_nodes.get(_interact_item_id))
	if base==null or not base.has_node("TurnSeat"): return
	_stool=base.get_node("TurnSeat")
	if not _stool.position.is_equal_approx(gallery.AXIS): return
	var center:=_stool.global_position
	var from:float=gallery.YAW if _stool.get_meta("face")=="鲸鱼" else 0.0
	if facility_op=="turn_stool":
		var end:float=gallery.YAW if _turn_to=="鲸鱼" else 0.0
		_stool.rotation.y=lerp_angle(from,end,smoothstep(.8,2.8,elapsed))
		_step_body_for_contact(center,.32,-.15*enter,delta)
		_head_pivot.rotation.x=.4*enter
		var grip:=center+Vector3.UP*.35+_stool.global_basis.z*.13
		_aim_arm_at_world(_right_arm,grip)
		_left_arm.rotation.x=-.9*enter
		if elapsed>2.8 and is_equal_approx(_stool.rotation.y,end) and not is_equal_approx(from,end):
			facility_contact=true
	else:
		_step_body_for_contact(global_position.lerp(center,enter),0,-.16*enter,delta)
		_body_root.rotation.y=wrapf(_stool.global_rotation.y-global_rotation.y,-PI,PI)*enter
		_left_leg.rotation.x=-1.24*enter
		_right_leg.rotation.x=-1.24*enter
		_left_arm.rotation.x=-.57*enter
		_right_arm.rotation.x=-.57*enter
		_head_pivot.rotation.x=-.14*enter
		stool_occupied=enter>.12
		var error:=(_body_root.global_position-center)*Vector3(1,0,1)
		if enter>.98 and error.length()<.06: _seat_seen=true
		if _seat_seen and enter<.02 and elapsed>4.5 and _contact_offset.length()<.08: facility_contact=true


func _browse_furniture(delta:float)->void:
	if _interact_room==null:return
	var kind:String=_interact_room.get_item_config(_interact_item_id).get("type","")
	var t:=_anim_time-_counter_started
	if kind=="wardrobe":
		Gesture.dressing(self,t,delta)
		return
	var weight:=smoothstep(.15,1.18,t)*(1.-smoothstep(3.5,4.8,t))
	var aim:=_interact_room.get_item_world_center(_interact_item_id)-global_position
	var reach:=Vector3(aim.x,0,aim.z).limit_length(.71)
	var height:float={"tool_wall":1.04,"display_case":.91,"paint_bench":.76,"potted_plant":.53,"storage_box":.46}.get(kind,.75)
	var arc:=sin(PI*smoothstep(1.32,3.27,t))
	var sweep:=sin(4.*t)*.063 if kind=="paint_bench" else .12*arc
	var point:=global_position+reach+Vector3.UP*(height+.048*arc)+global_basis.x.normalized()*sweep
	Gesture.reach(self,point,weight,delta,kind in ["storage_box","custom"])
	_head_pivot.rotation.y=-.15*arc
	if kind=="paint_bench":_right_arm.rotation.z+=.095*cos(4.*t)*weight


func _use_piece(delta: float) -> void:
	var elapsed := _anim_time-_counter_started
	if facility_op in preload("res://scripts/integrations/still_life.gd").LABELS:
		preload("res://scripts/integrations/still_life.gd").animate(self,elapsed,delta)
		return
	if preload("res://scripts/integrations/furniture_controls.gd").animate(self,elapsed,delta): return
	var progress := clampf(elapsed/5.0,0.0,1.0)
	var enter := smoothstep(0.02,0.28,progress)*(1.0-smoothstep(0.77,0.98,progress))
	var center := _interact_room.get_item_world_center(_interact_item_id)
	var toward := (center-global_position)*Vector3(1,0,1)
	var front := global_position+toward.normalized()*0.51
	if facility_op.ends_with("_drip"):
		Gesture.irrigate(self,elapsed,delta,enter)
		return
	if facility_op.begins_with("shop_") or facility_op in ["craft","show","shelve_bowl","fetch_bowl","resize"]:
		Gesture.counter(self,elapsed,delta,enter)
		return
	if facility_op in preload("res://scripts/integrations/soft_goods.gd").LABELS:
		var roll:=smoothstep(.95,2.9,elapsed)
		var lift:=sin(PI*roll)
		if facility_op in ["take_apron","remove_apron","lift_throw"]: roll=1.-roll
		var high:=facility_op.ends_with("apron") or facility_op=="cover_throw"
		_head_pivot.rotation.x=enter*(.10 if high else .36)
		_left_arm.rotation=Vector3(-.9-roll*(.85 if high else .28)-lift*.24,0,.17+.36*lift)*enter
		_right_arm.rotation=Vector3(_left_arm.rotation.x,0,-_left_arm.rotation.z)
		if facility_op=="flip_cushion":
			_right_arm.rotation.z+=.62*lift
			_left_arm.rotation.x-=.38*lift
		if elapsed>2.85 and enter>.72: facility_contact=true
		return
	if facility_op in ["turn_stool","sit_stool"]:
		_by_whale(delta)
		return
	if facility_op in ["write_tag","note_place","place_tag","lift_tag","show_relief","hide_relief"]:
		var slide:=smoothstep(.9,3.,elapsed)
		if facility_op in ["lift_tag","hide_relief"]: slide=1.-slide
		_head_pivot.rotation.x=.26*enter
		_left_arm.rotation.x=-1.08*enter
		_right_arm.rotation=Vector3(-.85-.48*slide,0,.34-.62*slide)*enter
		if facility_op in ["write_tag","note_place"]:
			_right_arm.rotation.z=.16*sin(9.*elapsed)*enter
		if elapsed>2.65 and enter>.8: facility_contact=true
		return
	if facility_op=="make_bowl":
		if not is_instance_valid(_tray):
			_tray=preload("res://scripts/voxel/kitchen_voxels.gd").empty_vessel(_forming)
			_interact_room.add_child(_tray)
		var at:=front+Vector3.UP*.84
		_tray.global_position=at
		_tray.rotation.y=elapsed*1.7
		_tray.scale=Vector3(.74,.32+progress*.53,.74)
		_tray.visible=enter>.05
		_step_body_for_contact(front,.26,0,delta)
		_head_pivot.rotation.x=.18*enter
		var side:=global_basis.x.normalized()*.16
		_aim_arm_at_world(_left_arm,at-side+Vector3.UP*.04)
		_aim_arm_at_world(_right_arm,at+side+Vector3.UP*(.06+.044*sin(elapsed*4)))
	elif facility_op=="sit":
		var perch := global_position+toward.limit_length(0.84)*enter
		_step_body_for_contact(perch,0.0,-0.17*enter,delta)
		_left_leg.rotation.x = -1.16*enter
		_right_leg.rotation.x = -1.16*enter
		_left_arm.rotation.x = -0.66*enter
		_right_arm.rotation.x = -0.66*enter
		_head_pivot.rotation.x = enter*(0.07+sin(elapsed*2)*0.05)
	else:
		var slide := 0.18*enter
		if not is_instance_valid(_tray):
			_tray=Node3D.new()
			_interact_room.add_child(_tray)
			_drawer_part(Vector3(0.43,0.045,0.21),Vector3(0,0,0.105),Color("#a96c41"))
			_drawer_part(Vector3(0.44,0.125,0.045),Vector3.ZERO,Color("#dd9a5e"))
			_drawer_part(Vector3(0.09,0.038,0.04),Vector3(0,0,-0.04),Color("#ffd589"))
			_drawer_part(Vector3(0.21,0.05,0.14),Vector3(0,0.058,0.11),Color("#8cd6c0"))
		_tray.global_transform = Transform3D(global_basis.orthonormalized(),front+Vector3.UP*0.43-toward.normalized()*slide)
		_tray.visible=enter>0.1
		_tray.get_child(3).visible = progress<0.5 if facility_op in ["take","fetch_bowl"] else progress>0.5
		_step_body_for_contact(front,0.22+slide,-0.085*enter,delta)
		_head_pivot.rotation.x=0.04+0.09*enter if _bob else 0.20+0.14*enter
		for arm in [_left_arm,_right_arm]:
			var hand:=drawer_grip(arm==_right_arm)
			var local: Vector3=_body_root.to_local(hand)-arm.position
			arm.quaternion=Quaternion.IDENTITY.slerp(Quaternion(Vector3.DOWN,local.normalized()),minf(1,enter*1.6))
	if progress>0.35 and progress<0.85:
		facility_contact=true


func drawer_grip(right:bool) -> Vector3:
	var anchor:=Vector3(0.147,0.065,0.015) if right else Vector3(-0.012,0.018,-0.063)
	return _tray.to_global(anchor)


func _at_board() -> bool:
	return _current_pose == "split_food" or (_current_pose == "cook" and _cooking_method == "拌")


func _use_counter(delta: float) -> void:
	if _interact_room == null or _interact_item_id.is_empty():
		return
	var point := _interact_room.get_item_interaction_point(_interact_item_id, "board" if _at_board() else "use")
	if not point.get("ok", false):
		return
	var target: Vector3 = point.position
	var side := global_basis.x.normalized()
	var ahead := global_basis.z.normalized()
	var hand := target + side * 0.08
	var brace := target - side * 0.14
	var elapsed := _anim_time - _counter_started
	var cycle := elapsed * 3.45
	var lift_arc := maxf(0.0, sin(cycle))
	var tool: Node3D = _utensils.get(_current_pose) if _kitchen_op != "" else null
	var reach := 0.50 if tool != null else (0.30 if _kitchen_op != "" else 0.22)
	_step_body_for_contact(target, reach, -0.06 if _current_pose == "inspect_low" else 0.0, delta)
	_head_pivot.rotation.x = 0.13 if tool != null else 0.21
	match _current_pose:
		"inspect_low":
			# Both hands slide a tray out of the shelf or put it back.
			var slide:=smoothstep(.56,2.42,elapsed)
			if _kitchen_op=="serve": slide=smoothstep(.94,2.96,elapsed)
			if _kitchen_op=="take_loaf": slide=smoothstep(.5,2.2,elapsed)
			if _kitchen_op=="mark_recipe":
				slide=.35+.09*sin(8.*elapsed)
			if _kitchen_op in ["store","discard_dish"]:
				slide = 1.0 - slide
			var tray := target - ahead * (0.12 * slide) + Vector3.UP * (0.08 * slide)
			hand = tray + side * 0.11
			brace = tray - side * 0.11
			_head_pivot.rotation.x += 0.08 * slide
		"split_food":
			# Lift a portion from the board, move sideways and release it into a saucer.
			var move := -cos(cycle) * 0.12
			hand = target + side * (0.09 + move) + Vector3.UP * (0.10 * lift_arc)
			brace = target - side * 0.17 - ahead * 0.025
			_head_pivot.rotation.y = 0.9 * move
		"plate_food":
			# The free hand follows the rim. Neither hand travels towards the mouth.
			hand = target + side * (0.09 + 0.085 * cos(cycle)) + ahead * (0.07 * sin(cycle))
			hand.y += 0.065 * lift_arc
			brace = target - side * 0.17 + ahead * (0.035 * cos(cycle))
			_head_pivot.rotation.z = 0.06 * sin(cycle)
			if _kitchen_op=="halve_loaf":
				var cut:=smoothstep(1.1,3.2,elapsed)
				var spread:=smoothstep(3.25,4.5,elapsed)
				hand=target+Vector3.UP*(.04+.10*(1.-cut))+side*.12*spread+ahead*.035*sin(cycle*2.)
				brace=target-side*(.13+.12*spread)
				if not is_instance_valid(_tray):
					_tray=Node3D.new()
					_interact_room.add_child(_tray)
					for i in 2:
						_drawer_part(Vector3(.135,.09,.19),Vector3.ZERO,Color("#D18547"))
						_drawer_part(Vector3(.108,.026,.155),Vector3.ZERO,Color("#F4BA5E"))
				_tray.global_position=target+Vector3.UP*.055
				for i in 4:
					_tray.get_child(i).global_position=_tray.global_position+side*(.068+.09*spread)*(-1. if i<2 else 1.)+Vector3.UP*.055*(i%2)
			if _kitchen_op in ["park_bowl","lift_bowl","carry_plate"]:
				var shift := smoothstep(.7,4.6,elapsed)
				if _kitchen_op in ["lift_bowl","carry_plate"]: shift=1.0-shift
				var center := target-side*.17*shift+Vector3.UP*.11*sin(shift*PI)
				hand=center+side*.13
				brace=center-side*.13
		"cook":
			if _kitchen_op == "discard":
				hand += side * sin(cycle) * 0.11
			elif _cooking_method=="炒":
				hand+=ahead*cos(cycle)*.09+Vector3.UP*lift_arc*.102
				brace+=Vector3.UP*.027*lift_arc
			elif _cooking_method=="煎":
				var flip:=smoothstep(.67,.98,sin(cycle*.54))
				hand+=side*.058*sin(cycle*.54)+Vector3.UP*.128*flip
				_head_pivot.rotation.z=.073*flip
			elif _cooking_method=="拌":
				hand+=(side*sin(cycle*1.36)+ahead*cos(cycle*1.36))*.083
			else:
				hand+=(side*sin(cycle*.62)+ahead*cos(cycle*.62))*.067
				hand.y+=.071*maxf(0.,cos(cycle*.84))
			if _kitchen_op=="resume": _head_pivot.rotation.x+=.14*(1.-smoothstep(.0,1.1,elapsed))
			brace -= side * 0.1
		"wash_food", "wash_hands":
			var rub := sin(_anim_time * 7.5) * 0.039
			hand = target + side * 0.054 + ahead * rub
			brace = target - side * 0.054 - ahead * rub
			if facility_op in ["swap_cups","rinse_tip","fresh_rinse"]:
				var phase:=sin(PI*smoothstep(.6,3.4,elapsed))
				if facility_op=="swap_cups":
					hand+=side*.24*phase+Vector3.UP*.1*phase
					brace-=side*.24*phase
				else:
					hand+=Vector3.UP*absf(rub)*3.+side*rub
				if household_contact and elapsed>2.8: facility_contact=true
			if _current_pose == "wash_food":
				var rinse := Vector3.UP * (0.09 * smoothstep(0.25,0.95,sin(elapsed*2.3)))
				hand += rinse
				brace += rinse
				if _kitchen_op=="pour_water":
					var tilt:=smoothstep(.7,1.7,elapsed)*(1.-smoothstep(3.1,4.,elapsed))
					hand=target+side*.10+Vector3.UP*.16*tilt
					brace=target-side*.13
					if not is_instance_valid(_tray):
						_tray=Node3D.new()
						_interact_room.add_child(_tray)
						_drawer_part(Vector3(.14,.18,.14),Vector3.ZERO,Color("#9FD8DD"))
						_drawer_part(Vector3(.13,.013,.13),Vector3.UP*.092,Color("#348BC1"))
						_drawer_part(Vector3(.022,.18,.023),Vector3.ZERO,Color("#5DC5EC"))
					_tray.global_transform=Transform3D(global_basis.orthonormalized(),hand)
					_tray.rotate_object_local(Vector3.BACK,tilt*1.43)
					var stream:Node3D=_tray.get_child(2)
					stream.visible=tilt>.84
					stream.global_basis=Basis.IDENTITY
					stream.global_position=hand-side*.10-Vector3.UP*.085
				if _kitchen_op=="return":
					hand-=ahead*.137*smoothstep(.8,2.4,elapsed)
					brace-=ahead*.137*smoothstep(.8,2.4,elapsed)
				if _kitchen_op=="wash_bowl":
					hand+=.055*(side*cos(cycle)+ahead*sin(cycle))
					brace-=side*.07
		"eat":
			var beat:=fposmod(elapsed,2.98)
			var lift:=smoothstep(.4,1.36,beat)*(1.-smoothstep(1.6,2.4,beat))
			_bite=smoothstep(1.02,1.36,beat)*(1.-smoothstep(1.51,1.76,beat))
			hand=hand.lerp(_head_pivot.global_position+ahead*.23+Vector3.UP*.085,lift)
			_head_pivot.rotation.x-=.09*lift+.024*sin(beat*14.)*smoothstep(1.52,1.8,beat)
			_head_pivot.rotation.z=.043*lift
		"table_sit":
			# Hands rest beside the plate. No motion toward the mouth.
			_head_pivot.rotation.x = 0.11 + 0.025 * sin(_anim_time * 1.35)
	for arm: Node3D in [_left_arm, _right_arm]:
		var destination := hand if arm == _right_arm else brace
		if tool != null and arm == _right_arm:
			destination += Vector3.UP * 0.085
			if _current_pose == "eat":
				destination += side * 0.22 - Vector3.UP * 0.09
		var local := _body_root.to_local(destination) - arm.position
		if local.length_squared() < 0.00001:
			continue
		arm.quaternion = Quaternion(Vector3.DOWN, local.normalized())
		if arm == _right_arm:
			var palm := arm.to_global(Vector3.DOWN * (0.29 if _style_mode == "classic" else 18.0 * CELL))
			var tip := palm
			if tool != null:
				var direction := palm.direction_to(hand)
				if direction.is_zero_approx():
					continue
				tool.visible = true
				tool.global_transform = Transform3D(Basis(Quaternion(Vector3.BACK,direction)),palm)
				tip = tool.to_global(Vector3.BACK * UTENSIL_LENGTH)
			if tip.distance_to(target) < 0.18:
				household_contact = true


func _animate_limbs(delta: float = 0.016, travelled := 0.0, turn := 0.0) -> void:
	if _body_root == null:
		return
	if _motion != null:
		_motion.prepare(self)
	desk_contact=false
	_pose_targets(delta)
	if _current_pose in desk_feedback.POSES or desk_feedback.layer!=null:
		desk_feedback.update(self)
	if _motion != null:
		_motion.pose(self,delta,travelled,turn)
	if _book_prop and _book_prop.visible and (not facility_op.is_empty() or _interact_mode=="local_read") and _current_pose in ["read","diary_read"]:
		Gesture.align_pages(self)
	var resting:=quiet_rest and not _is_walking and not greeting_active() and _current_pose in ["idle","lounge_sit"]
	rest_weight=move_toward(rest_weight,1. if resting else 0.,delta*1.75)
	if rest_weight>0. and _current_pose in ["idle","lounge_sit"]:
		var breath:=sin(_anim_time*1.48)
		_head_pivot.rotation.x=lerpf(_head_pivot.rotation.x,.17+.025*breath,rest_weight)
		_head_pivot.rotation.y*=1.-rest_weight
		_idle_face_sleep=maxf(_idle_face_sleep,rest_weight*.78)
		if _current_pose=="idle":
			_body_root.position.y=lerpf(_body_root.position.y,.006*breath-.017,rest_weight)
			for arm in [_left_arm,_right_arm]:
				arm.rotation.x=lerpf(arm.rotation.x,-.09+.032*breath,rest_weight)


func _pose_targets(delta: float) -> void:
	_body_root.rotation = Vector3.ZERO
	_head_pivot.rotation.x = 0.0
	_head_pivot.rotation.y = 0.0
	_head_pivot.rotation.z = 0.0
	_right_arm.rotation = Vector3.ZERO
	_left_arm.rotation = Vector3.ZERO
	_left_leg.rotation = Vector3.ZERO
	_right_leg.rotation = Vector3.ZERO

	_painting_stance()
	var is_contact_pose := (not _is_walking) and (_current_pose in ["lounge_sit","tea_sip","water_sip","cat_play","cat_feed","pet_cat", "computer_type", "computer_mouse", "paint", "cook", "wash_food", "wash_hands", "eat", "table_sit","split_food","plate_food"]
			or _reading_seat or (_current_pose == "inspect_low" and (_kitchen_op != "" or not facility_op.is_empty())))
	if not is_contact_pose:
		_contact_offset = _contact_offset.lerp(Vector3.ZERO, clampf(delta * 8.0, 0.0, 1.0))
		_body_root.position.x = _contact_offset.x
		_body_root.position.z = _contact_offset.z

	if not facility_op.is_empty() and _current_pose in ["diary_read","diary_write"] and _anim_time-_counter_started>2.0:
		facility_contact=true
	if not facility_op.is_empty() and _current_pose in ["computer_type","computer_mouse","computer_observe"] and _anim_time-_counter_started>(2.1 if facility_op in preload("res://scripts/integrations/study_aids.gd").LABELS or facility_op in ["flip_save","shut_save","desk_copy","erase_detail"] else .65):
		facility_contact=true
	var want_crouch := 1.0 if (_current_pose in ["pet_cat", "watch_cat", "inspect_low"] and not _is_walking) else 0.0
	_crouch_blend = lerpf(_crouch_blend, want_crouch, clampf(delta * 8.5, 0.0, 1.0))

	if _tail_pivot != null:
		var t_spd := 6.5 if _current_pose == "walk" else 2.2
		var t_amp := 0.24 if _current_pose == "walk" else 0.12
		_tail_pivot.rotation.y = sin(_anim_time * t_spd) * t_amp
		_tail_pivot.rotation.x = sin(_anim_time * t_spd * 0.6) * 0.06
		if _tail_fin_pivot != null:
			_tail_fin_pivot.rotation.y = sin(_anim_time * t_spd - 0.85) * (t_amp * 1.15)
			_tail_fin_pivot.rotation.x = sin(_anim_time * t_spd * 0.6 - 0.5) * 0.08
	if _hair_back_pivot != null:
		var h_spd := 5.8 if _current_pose == "walk" else 1.8
		var h_amp := 0.14 if _current_pose == "walk" else 0.045
		_hair_back_pivot.rotation.x = 0.06 + sin(_anim_time * h_spd) * h_amp
		_hair_back_pivot.rotation.z = sin(_anim_time * h_spd * 0.7 - 0.4) * (h_amp * 0.75)
	if _ahoge_pivot != null:
		var a_spd := 7.2 if _current_pose == "walk" else 2.4
		_ahoge_pivot.rotation.z = sin(_anim_time * a_spd) * (0.14 if _current_pose == "walk" else 0.06)
		_ahoge_pivot.rotation.x = cos(_anim_time * a_spd * 0.8) * 0.05
	if _left_ear_pivot != null and _right_ear_pivot != null:
		var e_spd := 6.0 if (_current_pose == "walk" or greeting_active()) else 1.9
		var e_amp := 0.11 if (_current_pose == "walk" or greeting_active()) else 0.04
		var flutter := sin(_anim_time * e_spd) * e_amp
		_left_ear_pivot.rotation.z = flutter
		_right_ear_pivot.rotation.z = -flutter

	match _current_pose:
		"lounge_sit","tea_sip","water_sip","cat_play","cat_feed":
			_lounge_actions.animate(self,delta)
		"cook", "wash_food", "eat", "wash_hands", "table_sit", "split_food", "plate_food":
			_use_counter(delta)
		"shower":
			# Private activity is represented solely by the occupied stall.
			_body_root.position = Vector3.ZERO
		"walk":
			if _motion != null:
				return
			var swing := sin(_anim_time * 10.0) * 0.55
			_left_leg.rotation.x = swing
			_right_leg.rotation.x = -swing
			_left_arm.rotation.x = -swing * 0.8
			_right_arm.rotation.x = swing * 0.8
			_body_root.position.y = absf(sin(_anim_time * 10.0)) * 0.05
			_head_pivot.rotation.z = sin(_anim_time * 5.0) * 0.05
		"pet_cat":
			# Real reachability guard: NEVER air-pet if the cat was moved away!
			var pet_ok := false
			var pet_pt := Vector3.ZERO
			if _interact_room != null and not _interact_item_id.is_empty():
				var info := _interact_room.get_item_interaction_point(_interact_item_id, "pet_back")
				if info.get("ok", false):
					pet_pt = info["position"]
					var d_xz := Vector2(pet_pt.x - global_position.x, pet_pt.z - global_position.z).length()
					pet_ok = d_xz <= 1.38
			if not pet_ok:
				if _cat_contact_active and _interact_room != null:
					_interact_room.set_cat_pet_reaction(false)
					_cat_contact_active = false
				_current_pose = "watch_cat"
				_body_root.position.y = -0.14 * _crouch_blend
				_head_pivot.rotation.x = 0.32
			else:
				# Smooth step-in + crouch + gentle horizontal petting RIGHT ON cat's back surface (gap -> 0.000!)
				var stroke_off := Vector3(sin(_anim_time * 3.4) * 0.04, -0.02, cos(_anim_time * 3.4) * 0.025)
				var aim_pt := pet_pt + stroke_off
				_step_body_for_contact(aim_pt, 0.14, -0.37 * _crouch_blend, delta)
				_left_leg.rotation.x = -0.44 * _crouch_blend
				_right_leg.rotation.x = -0.44 * _crouch_blend
				_head_pivot.rotation.x = 0.45
				_head_pivot.rotation.z = sin(_anim_time * 1.8) * 0.05
				_left_arm.rotation.x = -0.32
				_aim_arm_at_world(_right_arm, aim_pt)
				var palm := _right_arm.to_global(Vector3.DOWN*(0.29 if _style_mode == "classic" else 18.0*CELL))
				var distance := palm.distance_to(pet_pt)
				if _cat_contact_active and distance > 0.31:
					_interact_room.set_cat_pet_reaction(false)
					_cat_contact_active = false
				if not _cat_contact_active and _crouch_blend > 0.85 and distance < 0.26:
					_cat_contact_active = true
					_interact_room.set_cat_pet_reaction(true, false)
		"watch_cat":
			_body_root.position.y = -0.14 * _crouch_blend
			_left_leg.rotation.x = -0.20 * _crouch_blend
			_right_leg.rotation.x = -0.20 * _crouch_blend
			_left_arm.rotation.x = -0.18
			_right_arm.rotation.x = -0.18
			_head_pivot.rotation.x = 0.36
			_head_pivot.rotation.z = sin(_anim_time * 1.4) * 0.06
		"paint":
			# Real stroke-driven brushwork: moves visible brush tip to exact canvas_cell world position!
			_body_root.position.y = sin(_anim_time * 2.2) * 0.012
			_left_arm.rotation.x = -0.32
			if _stroke_queue.is_empty() or _stroke_cursor >= _stroke_queue.size():
				# Finished queued strokes -> transition cleanly to paint_inspect (never fake infinite painting!)
				_current_pose = "paint_inspect"
				_right_arm.rotation.x = -0.25
				_head_pivot.rotation.z = 0.05
			else:
				_stroke_timer += delta
				var cell = _stroke_queue[_stroke_cursor]
				if cell is Array and cell.size() >= 3 and _brush_tip_mat != null:
					_brush_tip_mat.albedo_color = Color.from_string(str(cell[2]),Color("#48C9F5"))
				var col := int(cell[0]) if (cell is Array and cell.size() >= 2) else 3
				var row := int(cell[1]) if (cell is Array and cell.size() >= 2) else 3
				var aim_ok := false
				if _interact_room != null and not _interact_item_id.is_empty():
					var pt_info := _interact_room.get_item_interaction_point(_interact_item_id, "canvas_cell", {"col": col, "row": row})
					if pt_info.get("ok", false):
						var in_contact := (_stroke_timer >= 0.14 and _stroke_timer <= 0.56)
						var lift: float = 0.0 if in_contact else 0.08
						var target_pt: Vector3 = pt_info["position"] + pt_info["normal"] * lift
						# Match shoulder height & approach distance so brush tip reaches the actual pixel center.
						var desired_y_off := clampf((target_pt.y - 0.96) / maxf(scale.y, 0.01), -0.14, 0.16)
						if painting_low:
							_body_root.position=Vector3(0,-.16,_paint_seat.position.z+.015)
						else:
							_step_body_for_contact(target_pt, 0.5, desired_y_off, delta)
						_aim_brush(target_pt,in_contact)
						aim_ok = true
				if not aim_ok:
					_current_pose = "paint_inspect"
					_stroke_timer = 0.0
					_right_arm.rotation.x = -0.25
				_head_pivot.rotation.x = -0.05
				_head_pivot.rotation.z = sin(_anim_time * 2.2) * 0.04 + (.025 if paint_step=="wide" else 0.)
				if _stroke_timer >= 0.70:
					_stroke_timer = 0.0
					_stroke_cursor += 1
		"paint_inspect":
			# Viewing an existing/completed canvas: brush lowered, gentle head-tilt admiring work
			_body_root.position.y = sin(_anim_time * 1.8) * 0.012
			_left_arm.rotation.x = -0.15
			_right_arm.rotation.x = -0.28
			_head_pivot.rotation.x = -0.06
			_head_pivot.rotation.z = sin(_anim_time * 1.3) * 0.07
			if not facility_op.is_empty():
				var elapsed:=_anim_time-_counter_started
				var reach:=smoothstep(0.0,0.9,elapsed)*(1.0-smoothstep(3.3,4.7,elapsed))
				if facility_op=="watch_bird":
					_head_pivot.rotation.x=-.18*reach
					_head_pivot.rotation.y=.24*sin(elapsed*1.8)*reach
					_right_arm.rotation=Vector3(-1.65,.24,-.22)*reach
					if elapsed>2.4 and reach>.8: facility_contact=true
					return
				if facility_op.ends_with("_friend") or facility_op in ["test_ink","keep_palette","compare_ink","reply_art"]:
					Gesture.art(self,elapsed,reach,delta)
				elif facility_op=="adjust_easel":
					var latch:Dictionary=_interact_room.get_item_interaction_point(_interact_item_id,"height_latch")
					if latch.get("ok",false):
						var dy:=.19 if _interact_room.easel_height(_interact_item_id)<0 else -.19
						var lift:=smoothstep(1.55,2.8,elapsed)
						var at:Vector3=latch.position+Vector3.UP*dy*lift
						_step_body_for_contact(at,.38,-.08*reach,delta)
						_aim_arm_at_world(_right_arm,at)
						_left_arm.rotation=Vector3(-1.18-.25*lift,.12,.18)*reach
						_head_pivot.rotation.x=.22*reach
						if elapsed>2.6 and reach>.8: facility_contact=true
					return
				elif facility_op in ["keep_first","finish_day"]:
					var lower:=smoothstep(.9,2.6,elapsed)
					_left_arm.rotation.x=(-1.23+.7*lower)*reach
					_right_arm.rotation.x=_left_arm.rotation.x
					_head_pivot.rotation.x=.27*sin(PI*lower)*reach
				elif facility_op in ["trial_pen","prove_pen","trace_tip","sample_pair","inspect_pen","fit_tip","keep_pen","store_pen","restore_pen"]:
					var sweep:=smoothstep(1.0,2.8,elapsed)
					_left_arm.rotation=Vector3(-1.03,.04,.19)*reach
					_head_pivot.rotation.x=.34*reach
					_head_pivot.rotation.y=(.15-.3*sweep)*reach
					if facility_op=="fit_tip":
						_left_arm.rotation=Vector3(-1.28,-.12,-.37)*reach
						_right_arm.rotation=Vector3(-1.26,.17,.42+.1*cos(elapsed*8))*reach
					elif facility_op in ["store_pen","restore_pen","keep_pen"]:
						if facility_op=="restore_pen": sweep=1.0-sweep
						_right_arm.rotation=Vector3(-1.32+.68*sweep,.15,.34-.62*sweep)*reach
					elif facility_op=="inspect_pen":
						_right_arm.rotation.x=-.48*reach
						_head_pivot.rotation.z=.17*reach
					else:
						var taps:=0.0 if facility_op=="trace_tip" else .11*cos(6*elapsed)
						_right_arm.rotation=Vector3(-1.04+taps,.05,.3-.65*sweep)*reach
				elif facility_op in ["study_plant","clear_study"]:
					_head_pivot.rotation.x=reach*(.25+.09*cos(elapsed*2))
					_head_pivot.rotation.y=-.16*sin(elapsed*2)*reach
					_left_arm.rotation=Vector3(-1.23,.1,.28)*reach
					_right_arm.rotation=Vector3(-1.33+.08*sin(3*elapsed),0,-.21)*reach
				elif facility_op=="note_light":
					var jot:=smoothstep(1.2,2.0,elapsed)*reach
					_head_pivot.rotation.x=0.3*jot-0.16*reach
					_head_pivot.rotation.y=-0.24*(reach-jot)
					_right_arm.rotation.x=-(1.04+0.07*sin(6*elapsed))*jot
					_right_arm.rotation.z=0.19*sin(4*elapsed)*jot
				elif facility_op in ["print_piece","clear_piece"]:
					# Brace the piece with one hand and smooth or lift the print with the other.
					var stroke:=smoothstep(0.85,3.45,elapsed)
					if facility_op=="clear_piece": stroke=1.0-stroke
					_body_root.position.y-=0.08*reach
					_head_pivot.rotation.x=0.28*reach
					_left_arm.rotation=Vector3(-1.03,0.16,0.22)*reach
					_right_arm.rotation=Vector3(-1.08+0.35*stroke,0.13,0.36-stroke*0.67)*reach
				elif facility_op in ["clip_draft","take_draft","hang_art","remove_art","frame_art"]:
					var lift:=smoothstep(1.1,2.7,elapsed)
					if facility_op in ["take_draft","remove_art"]: lift=1.0-lift
					if facility_op=="frame_art": lift=0.25
					_left_arm.rotation.x=-(0.91+0.95*lift)*reach
					_right_arm.rotation.x=_left_arm.rotation.x
					_head_pivot.rotation.x=(0.21-lift*0.45)*reach
				else:
					_head_pivot.rotation.x=0.26*reach
					_right_arm.rotation.x=-(0.91+0.08*sin(5.0*elapsed))*reach
					_right_arm.rotation.z=0.24*sin(3.5*elapsed)*reach
				if elapsed>2.6 and reach>0.8: facility_contact=true
		"computer_type", "work":
			var kb_ok := false
			if _interact_room != null and not _interact_item_id.is_empty():
				var kb_info := _interact_room.get_item_interaction_point(_interact_item_id, "keyboard")
				if kb_info.get("ok", false):
					var kb_pt: Vector3 = kb_info["position"]
					var t:=_anim_time-_counter_started
					_step_body_for_contact(kb_pt,.40,0.,delta)
					var across: Vector3 = Vector3.UP.cross(kb_info.normal).normalized()
					if across.dot(global_basis.x)<0:across=-across
					for hand in 2:
						var side:=float(2*hand-1)
						var stroke:=side*sin(15.*t)
						tool_targets[hand]=kb_pt+across*(side*.15+.052*sin(4.2*t+hand)) \
							+Vector3.UP*(.04+.025*stroke)+kb_info.normal*.032*cos(t*5.+hand)
						_aim_arm_at_world(_left_arm if hand==0 else _right_arm,tool_targets[hand])
					desk_contact=true
					kb_ok = true
			if not kb_ok:
				_body_root.position.y = 0.0
				_left_arm.rotation.x = -0.88 + sin(_anim_time * 13.0) * 0.10
				_right_arm.rotation.x = -0.88 - sin(_anim_time * 13.0) * 0.10
			_head_pivot.rotation.x = 0.08
		"computer_mouse":
			if _interact_room != null and not _interact_item_id.is_empty():
				var m_info := _interact_room.get_item_interaction_point(_interact_item_id, "mouse")
				if m_info.get("ok", false):
					var m_pt: Vector3 = m_info["position"]
					var t:=_anim_time-_counter_started
					var across: Vector3 = Vector3.UP.cross(m_info.normal).normalized()
					_step_body_for_contact(m_pt,.40,0.,delta)
					var click:=.022*(exp(-pow((t-1.2)/.13,2.0))+exp(-pow((t-1.55)/.13,2.0)))
					_head_pivot.rotation.x=.06-.14*smoothstep(1.6,2.4,t)
					mouse_hand=1 if across.dot(global_basis.x)>=0. else 0
					tool_targets[mouse_hand]=m_pt+across*.047*sin(t*2.1)+m_info.normal*.03*cos(t*2.7)+Vector3.UP*(.039-click)
					desk_contact=true
					_aim_arm_at_world(_right_arm if mouse_hand else _left_arm,tool_targets[mouse_hand])
					var other := _left_arm if mouse_hand else _right_arm
					other.rotation = Vector3(-.45,0,0)
					_head_pivot.rotation.z = sin(_anim_time * 1.6) * 0.04
					return
			_body_root.position.y = 0.0
			_left_arm.rotation.x = -0.45
			_right_arm.rotation.x = -0.82
			_right_arm.rotation.z = -0.18 + sin(_anim_time * 3.8) * 0.08
			_head_pivot.rotation.x = 0.05
			_head_pivot.rotation.z = sin(_anim_time * 1.6) * 0.04
		"computer_observe":
			# Hands off keyboard/mouse: genuinely reading results / waiting / inspecting preview!
			_body_root.position.y = sin(_anim_time * 1.8) * 0.01
			_left_arm.rotation.x = -0.18
			_right_arm.rotation.x = -0.22
			_head_pivot.rotation.x = -0.04
			_head_pivot.rotation.z = sin(_anim_time * 1.4) * 0.06
			if tool_step=="failure":
				var review:=smoothstep(.2,1.5,_anim_time-_counter_started)
				_head_pivot.rotation.z=-.13*review
				_head_pivot.rotation.x=.07*review
			elif tool_step=="inspect" or facility_op in ["preview","review"]:
				_head_pivot.rotation.y=.14*sin(2.*(_anim_time-_counter_started))
			if facility_op in preload("res://scripts/integrations/study_aids.gd").LABELS:
				var elapsed:=_anim_time-_counter_started
				var reach:=smoothstep(.0,.6,elapsed)*(1.-smoothstep(2.3,3.,elapsed))
				var travel:=smoothstep(.65,1.95,elapsed)
				if facility_op in ["unpin_corner","lower_sheet","unfile_copy"]: travel=1.-travel
				var arm:=facility_op.ends_with("sheet")
				_head_pivot.rotation.x=reach*(.33-(.52 if arm else .08)*travel)
				_left_arm.rotation=Vector3(-1.-(.83*travel if arm else .0),0,.33)*reach
				_right_arm.rotation=Vector3(-1.28+(.37 if not arm else -.51)*travel,.08,-.4+.28*travel)*reach
			if facility_op in ["flip_save","shut_save","desk_copy","erase_detail"]:
				var elapsed:=_anim_time-_counter_started
				var reach:=smoothstep(0,.7,elapsed)*(1.-smoothstep(2.4,3.,elapsed))
				var flip:=smoothstep(.65,1.9,elapsed)
				if facility_op=="shut_save": flip=1.-flip
				_head_pivot.rotation.x=.25*reach
				_right_arm.rotation=Vector3(-1.05-.38*flip,0,-.26)*reach
				if facility_op in ["desk_copy","erase_detail"]:
					_left_arm.rotation=Vector3(-1.04,0,.24)*reach
					_right_arm.rotation.z=.18*sin(elapsed*8)*reach
		"read":
			if not facility_op.is_empty() or _interact_mode=="local_read":
				_read_page(delta)
				return
			# Holding visible open BookProp with periodic gentle page turn
			_body_root.position.y = sin(_anim_time * 2.0) * 0.01
			_left_arm.rotation.x = -0.78
			var turn_pulse := maxf(0.0, sin(_anim_time * 1.1) - 0.72) * 2.2
			_right_arm.rotation.x = -0.68 - turn_pulse * 0.25
			_right_arm.rotation.z = turn_pulse * 0.35
			_head_pivot.rotation.x = 0.24
		"diary_write":
			_body_root.position.y = sin(_anim_time * 1.9) * 0.008
			_left_arm.rotation.x = -0.58
			_right_arm.rotation.x = -0.88 + sin(_anim_time * 8.5) * 0.06
			_right_arm.rotation.z = sin(_anim_time * 5.2) * 0.12
			_head_pivot.rotation.x = 0.28
			if facility_op in ["begin_page","append_page","day_letter"]:
				var t:=_anim_time-_counter_started
				var mark:=smoothstep(.53,1.,t)*(1.-smoothstep(3.54,4.8,t))
				_left_arm.rotation.x=-.58-.48*mark
				_right_arm.rotation.z=mark*(.145*sin(t*9.)+.22*sin(t*3.6))
				_right_arm.rotation.x+=.13*mark if facility_op=="append_page" else -.09*mark
				_head_pivot.rotation.y=.12*sin(t*3.6)*mark
				_quill_prop.visible=mark>.11
		"diary_read":
			_body_root.position.y = sin(_anim_time * 1.8) * 0.01
			_left_arm.rotation.x = -0.45
			_right_arm.rotation.x = -0.45
			_head_pivot.rotation.x = 0.26
			_head_pivot.rotation.z = sin(_anim_time * 1.5) * 0.05
			if not facility_op.is_empty():
				var t:=_anim_time-_counter_started
				var lift:=smoothstep(0.,1.2,t)*(1.-smoothstep(3.55,4.75,t))
				var side:=1. if facility_op=="share_page" else (-1. if facility_op=="hide_page" else 0.)
				_book_prop.visible=lift>.09
				_book_prop.scale=Vector3.ONE*maxf(.02,lift)
				_book_prop.rotation.x=.83*lift
				_left_arm.rotation=Vector3(-1.05,0,.26+.13*side)*lift
				_right_arm.rotation.x=-(.86+.28*side)*lift
				_head_pivot.rotation.y=.17*sin(3.*t)*lift
		"window_gaze":
			_body_root.position.y = sin(_anim_time * 1.6) * 0.014
			_left_arm.rotation.x = -0.12
			_right_arm.rotation.x = -0.12
			_head_pivot.rotation.x = -0.16
			_head_pivot.rotation.y = sin(_anim_time * 0.9) * 0.14
		"inspect_low":
			if facility_op=="local_reach":
				_browse_furniture(delta)
				return
			if facility_op in preload("res://scripts/integrations/home_pieces.gd").LABELS:
				preload("res://scripts/integrations/home_pieces.gd").animate(self,_anim_time-_counter_started,delta)
				return
			if facility_op in ["plant_seed","water_plant","plant_photo","share_plant","hide_plant"]:
				_tend_pot(delta)
				return
			if facility_op in ["offer_water","take_parcel"] or facility_op.begins_with("gift_"):
				Gesture.offering(self,_anim_time-_counter_started,delta)
				return
			if facility_op in Gesture.LINEN or facility_op in Gesture.CLOSET or facility_op in ["bed_light","quiet_card"]:
				Gesture.dressing(self,_anim_time-_counter_started,delta)
				return
			if facility_op in preload("res://scripts/integrations/joinery.gd").LABELS:
				preload("res://scripts/integrations/joinery.gd").animate(self,_anim_time-_counter_started,delta)
				return
			if facility_op in preload("res://scripts/integrations/small_tools.gd").LABELS:
				var t:=_anim_time-_counter_started
				var reach:=smoothstep(.25,1.35,t)*(1.-smoothstep(3.6,4.9,t))
				var sweep:=smoothstep(1.1,3.25,t)
				var lift:=0.
				var slide:=.0
				match facility_op:
					"lift_pot","take_rule": lift=.62*sweep
					"place_pot","return_rule": lift=.62*(1.-sweep)
					"cast_paper","remove_paper": lift=.68
					"measure_test","move_case": slide=.4*sweep
				_body_root.position.y=-.12*reach
				_head_pivot.rotation.x=(.34-lift*.62)*reach
				_left_arm.rotation=Vector3(-.95-lift,.12,.32-slide)*reach
				_right_arm.rotation=Vector3(-1.03-lift+.13*sin(6*t),-.12,-.33+slide)*reach
				if t>3.2 and reach>.90: facility_contact=true
				return
			if not facility_op.is_empty():
				_use_piece(delta)
				return
			if _kitchen_op != "":
				_use_counter(delta)
				return
			_body_root.position.y = -0.10 * _crouch_blend
			_left_arm.rotation.x = -0.35
			_right_arm.rotation.x = -0.42
			_head_pivot.rotation.x = 0.30
			_head_pivot.rotation.z = sin(_anim_time * 1.5) * 0.05
		"sleep":
			if bed_motion.bound():
				bed_motion.update(self,delta)
				if bed_motion.invalid: _current_pose="idle"
			else:
				_body_root.position.y = sin(_anim_time * 1.4) * 0.008
				_head_pivot.rotation.x = 0.19
		_:
			_apply_idle_micro_animation()


func _apply_idle_micro_animation() -> void:
	# Smooth ease-in / ease-out envelope so every idle micro-action blends without snapping
	var dur := maxf(_idle_sub_duration, 0.5)
	var t := clampf(_idle_sub_elapsed, 0.0, dur)
	var p := t / dur
	var env := smoothstep(0.0, 0.16, p) * smoothstep(1.0, 0.84, p)
	_idle_face_happy = 0.0
	_idle_face_sleep = 0.0
	_idle_face_mouth = 0.0

	# Calm default base breathing
	_body_root.position.y = sin(_anim_time * 2.2) * 0.016
	_left_arm.rotation.x = sin(_anim_time * 1.8) * 0.06
	_right_arm.rotation.x = -sin(_anim_time * 1.8) * 0.06
	_head_pivot.rotation.z = sin(_anim_time * 1.5) * 0.04

	match _idle_sub_action:
		"curious_look":
			# Cute head tilt & looking gently left then right around her cozy room
			var sweep := sin(p * TAU)
			_head_pivot.rotation.y = sweep * 0.50 * env
			_head_pivot.rotation.z = -sweep * 0.16 * env
			_head_pivot.rotation.x = -0.06 * env
			_left_arm.rotation.z = -0.10 * env
			_right_arm.rotation.z = 0.10 * env
			if _left_ear_pivot != null and _right_ear_pivot != null:
				_left_ear_pivot.rotation.z += (0.14 + maxf(0.0, sweep) * 0.14) * env
				_right_ear_pivot.rotation.z -= (0.14 + maxf(0.0, -sweep) * 0.14) * env
		"stretch_yawn":
			# Adorable big chibi overhead stretch + soft drowsy yawn at peak!
			var stretch := sin(p * PI)
			var peak := pow(maxf(0.0, stretch), 1.3)
			_body_root.position.y = peak * 0.048
			_body_root.rotation.x = -0.07 * peak
			_left_arm.rotation.x = -2.42 * peak
			_right_arm.rotation.x = -2.42 * peak
			_left_arm.rotation.z = -0.26 * peak
			_right_arm.rotation.z = 0.26 * peak
			_head_pivot.rotation.x = -0.18 * peak
			_head_pivot.rotation.z = sin(p * TAU) * 0.08 * peak
			if _ahoge_pivot != null:
				_ahoge_pivot.rotation.z += sin(_anim_time * 11.0) * 0.16 * peak
			if peak > 0.55:
				_idle_face_sleep = 1.0
				_idle_face_mouth = 0.55
		"happy_hum_bounce":
			# Cheerful humming rhythm: gentle heel bounce, cute arm swing, joyful tail & ◠ ◠ smile!
			var beat := sin(_anim_time * 5.2)
			var bounce := absf(beat)
			_body_root.position.y = bounce * 0.042 * env
			_body_root.rotation.z = beat * 0.065 * env
			_head_pivot.rotation.z = -beat * 0.13 * env
			_head_pivot.rotation.x = -0.04 * env
			_left_arm.rotation.x = (-0.42 + beat * 0.34) * env
			_right_arm.rotation.x = (-0.42 - beat * 0.34) * env
			_left_arm.rotation.z = -0.22 * env
			_right_arm.rotation.z = 0.22 * env
			if _tail_pivot != null:
				_tail_pivot.rotation.y = sin(_anim_time * 6.8) * 0.30 * env
				if _tail_fin_pivot != null:
					_tail_fin_pivot.rotation.y = sin(_anim_time * 6.8 - 0.7) * 0.38 * env
			if _ahoge_pivot != null:
				_ahoge_pivot.rotation.z += beat * 0.16 * env
			_idle_face_happy = 1.0 if env > 0.35 else 0.0
		"fin_ear_flutter":
			# Quick double water-drop shake and fin-ear flutter.
			var burst := sin(p * PI)
			var shake := sin(_anim_time * 22.0) * burst
			_head_pivot.rotation.y = shake * 0.22
			_head_pivot.rotation.z = shake * 0.12
			_left_arm.rotation.z = -0.18 * burst
			_right_arm.rotation.z = 0.18 * burst
			if _left_ear_pivot != null and _right_ear_pivot != null:
				var flap := sin(_anim_time * 26.0) * 0.32 * burst
				_left_ear_pivot.rotation.z = 0.12 * burst + flap
				_right_ear_pivot.rotation.z = -0.12 * burst - flap
			if _ahoge_pivot != null:
				_ahoge_pivot.rotation.z = shake * 0.34
			if _tail_pivot != null:
				_tail_pivot.rotation.y = sin(_anim_time * 12.0) * 0.26 * burst
		"tail_peek":
			# Look toward the whale flukes on the +X side.
			_body_root.rotation.y = 0.34 * env
			_head_pivot.rotation.y = 0.68 * env
			_head_pivot.rotation.x = 0.24 * env
			_head_pivot.rotation.z = -0.10 * env
			_left_arm.rotation.x = -0.42 * env
			_left_arm.rotation.z = -0.22 * env
			_right_arm.rotation.x = -0.24 * env
			_right_arm.rotation.z = 0.16 * env
			if _tail_pivot != null:
				# Curl tail playfully forward toward +X into her gaze and flick the fin!
				_tail_pivot.rotation.y = (0.42 + sin(_anim_time * 6.0) * 0.16) * env
				if _tail_fin_pivot != null:
					_tail_fin_pivot.rotation.y = (0.34 + sin(_anim_time * 7.2) * 0.26) * env
		"hands_clasp_shy":
			# Neatly clasps both hands cleanly in front of her apron with a sweet shy head tilt
			var sway := sin(_anim_time * 2.0)
			_body_root.rotation.z = sway * 0.045 * env
			_left_arm.rotation.x = -0.88 * env
			_right_arm.rotation.x = -0.88 * env
			_left_arm.rotation.z = 0.34 * env
			_right_arm.rotation.z = -0.34 * env
			_head_pivot.rotation.z = (0.14 + sway * 0.05) * env
			_head_pivot.rotation.x = 0.08 * env
			if _left_ear_pivot != null and _right_ear_pivot != null:
				_left_ear_pivot.rotation.z -= 0.08 * env
				_right_ear_pivot.rotation.z += 0.08 * env
		_:
			pass
