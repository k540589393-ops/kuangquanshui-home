extends RefCounted

# Transient desk pixels. No editor buffer, memory text or project data enters this view.
const POSES := ["computer_mouse","computer_type","computer_observe"]
const INK := Color("#164468")
const SKY := Color("#81DFFF")
const PEACH := Color("#FFAC80")
const CREAM := Color("#FFF3CE")
const MINT := Color("#78ECC9")

var layer: MultiMeshInstance3D
var _tick := -1
var _pose := ""
var _count := 0
var _size := Vector2.ONE
var _center := Vector3.ZERO

func clear() -> void:
	if is_instance_valid(layer):
		layer.hide()
		layer.queue_free()
	layer = null
	_tick = -1
	_pose = ""

func _mount(pivot: Node3D) -> void:
	var mat := StandardMaterial3D.new()
	mat.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.vertex_color_use_as_albedo = true
	var voxel := BoxMesh.new()
	voxel.material = mat
	var batch := MultiMesh.new()
	batch.transform_format = MultiMesh.TRANSFORM_3D
	batch.use_colors = true
	batch.mesh = voxel
	batch.instance_count = 48
	batch.visible_instance_count = 0
	layer = MultiMeshInstance3D.new()
	layer.name = "DeskFeedback"
	layer.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	layer.multimesh = batch
	pivot.add_child(layer)

func _block(pos: Vector3, size: Vector3, color: Color) -> void:
	layer.multimesh.set_instance_transform(_count,Transform3D(Basis.from_scale(size),pos))
	layer.multimesh.set_instance_color(_count,color)
	_count += 1

func _pixel(x: float, y: float, w: float, h: float, color: Color, depth:=1) -> void:
	_block(_center+Vector3(x*_size.x,y*_size.y,.005*depth),Vector3(w*_size.x,h*_size.y,.003),color)

func update(actor) -> void:
	var pose: String = actor._current_pose
	var room = actor._interact_room
	var id: String = actor._interact_item_id
	var t: float = actor._anim_time-actor._counter_started
	if (pose not in POSES or actor._is_walking or actor._private_use or actor._silent_display
			or t>12. or not is_instance_valid(room) or not room._item_nodes.has(id)
			or room.get_item_config(id).get("type")!="computer"):
		if layer!=null:clear()
		return
	var pivot: Node3D = room._item_nodes[id].get_node_or_null("MeshPivot")
	if pivot==null:
		clear()
		return
	if not is_instance_valid(layer) or layer.get_parent()!=pivot:
		clear()
		_mount(pivot)
	var tick := int(t*20.)
	if tick==_tick and pose==_pose:return
	_tick=tick
	_pose=pose
	_count=0
	var classic := VoxelFurnitureLibrary.visual_style=="classic"
	_size=Vector2(1.,.5) if classic else Vector2(1.1,.65)
	_center=Vector3(1.,1.35,.406) if classic else Vector3(1.,1.325,.606)
	_pixel(0,0,1,1,INK,0)
	_pixel(0,.415,1,.17,SKY)
	for i in 3:_pixel(-.44+i*.06,.415,.032,.055,[PEACH,CREAM,MINT][i],2)
	var typing := pose=="computer_type"
	var moving := pose=="computer_mouse"
	var local: bool = actor._interact_mode=="local_computer_mouse"
	var elapsed := maxf(0.,t-(2. if typing and local else 0.))
	var reveal := mini(24,1+int(elapsed*9.)) if typing else 24
	for i in 24:
		if i>=reveal:break
		var row := i/6
		var col := i%6
		if col>= [5,6,4,5][row]:continue
		_pixel(-.39+.122*col+.09*(row%2),.208-.174*row,.104,.073,[CREAM,PEACH,MINT,SKY][(row+col/3)%4])
	if moving:
		var x := .23*sin(t*2.1)
		var y := .19*cos(t*2.7)-.07
		_pixel(x,y,.055,.135,Color.WHITE,3)
		_pixel(x+.025,y-.047,.09,.046,Color.WHITE,3)
		_pixel(x+.06,y-.096,.028,.055,Color.WHITE,3)
		var mouse := pivot.to_local(actor.tool_targets[actor.mouse_hand])
		_block(mouse-Vector3.UP*.016,Vector3(.115,.028,.14),SKY)
	elif typing:
		for i in 2:
			var press := pivot.to_local(actor.tool_targets[i])
			_block(Vector3(press.x,.906,press.z),Vector3(.085,.012,.065),PEACH if press.y<.94 else MINT)
	else:
		_pixel(0,-.433,.83,.036,PEACH if actor.tool_step=="failure" else MINT)
	layer.multimesh.visible_instance_count=_count
