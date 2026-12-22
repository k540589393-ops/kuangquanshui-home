extends RefCounted
## Pure voxel geometry. Neither room view runs its own simulation.
## +X is the nose. One local transform drives the body, all paws and contact points.

const FUR := Color("#F59D4D")
const STRIPE := Color("#C76537")
const CREAM := Color("#FFF2D3")
const ROSE := Color("#F88C89")
const INK := Color("#412F38")
const MINT := Color("#59BEB2")
const VS := 0.025
const CENTER := Vector3(0.5, 0.0, 0.5)


static func build() -> Node3D:
	var root := Node3D.new()
	root.name = "SunnyCat"
	var pivot := Node3D.new()
	pivot.name = "Tabby"
	pivot.position = CENTER + Vector3.UP * 0.07
	root.add_child(pivot)
	_shadow(pivot)
	_nest(root)
	var coat := VoxelMeshBuilder.new(VS)
	coat.fill_box(-9, 2,-4, 6, 9, 3, FUR)
	coat.fill_box(-8,10,-3, 5,10, 2, FUR)
	coat.fill_box(-7, 1,-3, 6, 2, 2, CREAM)
	coat.fill_box( 5, 2,-3, 7, 7, 2, CREAM)
	for x in [-7, -3, 1]:
		coat.fill_box(x, 6,-4, x, 9, 3, STRIPE)
		coat.fill_box(x,10,-3, x,10, 2, STRIPE)
		coat.fill_box(x+1, 8,-4, x+1, 9, 3, STRIPE)
	root.add_child(coat.build_mesh_node("CatBody"))
	_head(root)
	for i in 4:
		var paw := VoxelMeshBuilder.new(VS)
		paw.fill_box(-1,-5,-1, 1,0,1, FUR)
		paw.fill_box(-1,-6,-1, 2,-5,1, CREAM)
		root.add_child(paw.build_mesh_node("Paw%d" % i))
	var tail := VoxelMeshBuilder.new(VS)
	tail.fill_box(-3, 0,-1, 0, 9, 1, FUR)
	tail.fill_box(-3, 3,-1, 0, 4, 1, STRIPE)
	tail.fill_box(-3, 7,-1, 0, 8, 1, STRIPE)
	tail.fill_box(-2,10,-1, 1,12, 1, CREAM)
	tail.fill_box( 1,11,-1, 3,12, 1, CREAM)
	root.add_child(tail.build_mesh_node("CatTail"))
	pose(root, "doze", 0.0, 0.0, 0.0)
	return root


static func _shadow(pivot: Node3D) -> void:
	var patch := MeshInstance3D.new()
	var plane := PlaneMesh.new()
	plane.size = Vector2(0.86,0.49)
	patch.mesh = plane
	patch.position.y = 0.008
	patch.cast_shadow = GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	var falloff := GradientTexture2D.new()
	falloff.width = 32
	falloff.height = 24
	falloff.fill = GradientTexture2D.FILL_RADIAL
	falloff.fill_from = Vector2(0.5,0.5)
	falloff.fill_to = Vector2(0.5,0)
	falloff.gradient = Gradient.new()
	falloff.gradient.colors = PackedColorArray([Color(0.20,0.11,0.08,0.42),Color(0.20,0.11,0.08,0)])
	var material := StandardMaterial3D.new()
	material.shading_mode = BaseMaterial3D.SHADING_MODE_UNSHADED
	material.transparency = BaseMaterial3D.TRANSPARENCY_ALPHA
	material.albedo_texture = falloff
	patch.material_override = material
	pivot.add_child(patch)


static func _head(root: Node3D) -> void:
	var face := VoxelMeshBuilder.new(VS)
	face.fill_box(-4,-4,-5, 4,4,4, FUR)
	face.fill_box(-3,-3,-6, 3,2,5, FUR)
	face.fill_box(-3, 5,-4, 3,5,3, FUR)
	for z in [-3, 0, 2]:
		face.fill_box(-2,5,z, 3,5,z, STRIPE)
		face.fill_box(4,3,z, 4,4,z, STRIPE)
	face.fill_box(3,-4,-3, 4,-2,2, CREAM)
	face.fill_box(5,-3,-2, 5,-2,1, CREAM)
	face.fill_box(5,-1,-1, 5,-1,0, ROSE)
	var eyes := VoxelMeshBuilder.new(VS)
	var closed := VoxelMeshBuilder.new(VS)
	for side in [-1,1]:
		var z: int = 3 * side
		var edge := -1 if side < 0 else 0
		face.fill_box(-2,4,z+edge, 1,6,z+side+edge, FUR)
		face.fill_box(-2,7,z+side+edge, 1,8,z+side+edge, FUR)
		face.fill_box(2,5,z+edge, 2,6,z+side+edge, ROSE)
		face.fill_box(0,-1,5*side+edge, 2,-1,5*side+edge, STRIPE)
		face.fill_box(-2,1,5*side+edge, 1,1,5*side+edge, STRIPE)
		face.set_voxel(5,-2,z+side+edge, ROSE)
		eyes.fill_box(5,0,z+edge, 5,2,z+edge-side, INK)
		eyes.set_voxel(5,2,z+edge, Color.WHITE)
		eyes.set_voxel(5,0,z+edge-side, Color("#88A97C"))
		closed.fill_box(5,0,z+edge, 5,0,z+edge-side, INK)
		closed.set_voxel(5,1,z+edge+side, INK)
	var head := face.build_mesh_node("CatHead")
	root.add_child(head)
	head.add_child(eyes.build_mesh_node("Eyes"))
	head.add_child(closed.build_mesh_node("Closed"))


static func _nest(root: Node3D) -> void:
	var bed := VoxelMeshBuilder.new(VS)
	for x in range(-16,16):
		for z in range(-13,13):
			var r := Vector2((x+0.5)/16.0, (z+0.5)/13.0).length()
			if r <= 1.0:
				bed.set_voxel(x,0,z,Color("#A96749"))
				bed.set_voxel(x,1,z,Color("#F2AD58") if r > 0.85 else Color("#FFE5AF"))
				if r > 0.85 and x < 6:
					bed.set_voxel(x,2,z,CREAM if (x+z)%4 == 0 else Color("#FBC06A"))
	var cushion := bed.build_mesh_node("CatCushion")
	root.add_child(cushion)
	cushion.position = CENTER + Vector3.UP * 0.02
	var bowl := VoxelMeshBuilder.new(VS)
	bowl.fill_box(-4,0,-4, 3,2,3, MINT)
	bowl.fill_box(-4,3,-4, 3,3,3, CREAM)
	bowl.clear_box(-3,2,-3, 2,3,2)
	var dish := bowl.build_mesh_node("Dish")
	cushion.add_child(dish)
	dish.position = Vector3(0.32,0.01,-0.21)
	var snack := VoxelMeshBuilder.new(VS)
	for i in [-2, 0, 2]:
		snack.fill_box(i-1,2,i-1, i,4,i, Color("#BD694A"))
		snack.fill_box(i-1,2,-i-1, i,3,-i, Color("#EDAD60"))
	dish.add_child(snack.build_mesh_node("Snack"))
	var wand := VoxelMeshBuilder.new(VS)
	wand.fill_box(0,-5,0, 0,13,0, Color("#89513D"))
	wand.fill_box(0,-5,0, 1,0,1, MINT)
	wand.fill_box(0,13,-11, 0,13,0, CREAM)
	wand.fill_box(0,-4,-11, 0,13,-11, CREAM)
	wand.fill_box(-1,-6,-12, 1,-4,-10, ROSE)
	wand.fill_box(-2,-7,-13, -1,-6,-11, MINT)
	var toy := wand.build_mesh_node("Wand")
	cushion.add_child(toy)
	toy.position = Vector3(0.375,0.426,0.145)


static func pose(root: Node3D, mode: String, t: float, stride: float, wave: float) -> void:
	var frame: Transform3D = root.get_node("Tabby").transform
	var walk := mode == "walk"
	var play := mode == "play"
	var sleep := mode in ["sleep","nest"]
	var purr := mode == "purr"
	var eat := mode == "eat"
	var low := sleep or mode=="doze" or eat
	var breath := sin(t * (1.4 if sleep else 2.5))
	var bounce := absf(sin(stride)) * 0.025 if walk else 0.0
	var lift := 0.01 if low else 0.075
	var swat := maxf(0.0,sin(t*6.0)) if play else 0.0
	var body: Node3D = root.get_node("CatBody")
	body.transform = frame.translated_local(Vector3.UP * (lift + bounce + 0.024 * swat))
	body.scale.y = 1.0 + breath * 0.035
	var head: Node3D = root.get_node("CatHead")
	var nod := 0.0
	if eat:
		nod = -0.44 + 0.14 * sin(6.0*t)
	elif purr:
		nod = 0.25 + 0.08 * sin(3.2*t)
	elif play:
		nod = 0.16 * swat
	elif low:
		nod = -0.16
	var yaw := 0.24 * sin(t*3.2) if play or purr else 0.05 * sin(t*1.8)
	if mode=="perch":
		yaw=.50*sin(t*.98)
		nod=.085*sin(t*1.3)
	var height := (0.17 + nod*0.05 if low else 0.29) + bounce + swat*0.04
	head.transform = frame.translated_local(Vector3(0.20,height+breath*0.004,0.0))
	if sleep:
		head.transform = frame.translated_local(Vector3(0.146,0.145+breath*0.003,0.065))
		yaw -= 0.82
	head.rotate_object_local(Vector3.UP, yaw)
	head.rotate_object_local(Vector3.BACK, nod)
	var shut := sleep or purr or (low and not eat and fmod(t,8.5) > 1.5) or fmod(t,4.6) > 4.43
	head.get_node("Eyes").visible = not shut
	head.get_node("Closed").visible = shut
	for i in 4:
		var paw: Node3D = root.get_node("Paw%d" % i)
		var step := sin(stride) * (1.0 if i == 0 or i == 3 else -1.0) if walk else 0.0
		var reach := swat if i == 0 else 0.0
		if mode=="leap": reach=.52 if i<2 else -.30
		paw.transform = frame.translated_local(Vector3(0.115 if i < 2 else -0.15,
				0.15 + maxf(0,step)*0.055 + reach*0.10, -0.074 if i%2 == 0 else 0.074))
		paw.rotate_object_local(Vector3.BACK, step*0.45 + reach*1.84)
	var tail: Node3D = root.get_node("CatTail")
	tail.transform = frame.translated_local(Vector3(-0.19,lift+0.10,0.0))
	if sleep:
		tail.transform = frame.translated_local(Vector3(-0.186,0.042,0.096))
		tail.rotate_object_local(Vector3.UP,1.28)
	tail.rotate_object_local(Vector3.RIGHT, (1.48 if low else 0.24) + sin(t*2.0)*(0.035 if low else 0.26))
	tail.rotate_object_local(Vector3.BACK, 0.1 + sin(t*4.0)*(0.24 if play or purr else 0.055))
	var wand: Node3D = root.get_node("CatCushion/Wand")
	wand.visible = wave > 0.0 or play
	wand.rotation.x = 0.35 * sin(t*3.2)
	wand.rotation.z = 0.18 * cos(t*3.2)
