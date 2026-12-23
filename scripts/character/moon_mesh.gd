extends VoxelMeshBuilder

## 133 units from the soles to the crown. These generators only draw opaque
## boxes. Contiguous depth runs of the same colour can share one side quad.
const UNIT := 1.373 / 133.0
const STRIDE := 128
const ROW := STRIDE * STRIDE
const NEIGHBORS := [STRIDE, -STRIDE, ROW, -ROW, 1, -1]
const OFFSET := 56 * ROW + 64 * STRIDE + 64
const Hair := preload("res://scripts/character/moon_hair.gd")
const Dress := preload("res://scripts/character/moon_dress.gd")
const StudioBob := preload("res://scripts/character/studio_bob.gd")
const TideHair := preload("res://scripts/character/tide_hair.gd")
const TideDress := preload("res://scripts/character/tide_dress.gd")
const Lilac:=preload("lilac.gd")
static var _cache := {}
static var _paint: Material
var _cells := PackedInt32Array()
var _bounds := {}
var _vertices := PackedVector3Array()
var _normals := PackedVector3Array()
var _colors := PackedColorArray()
var _indices := PackedInt32Array()


static func part(kind: String, side := 0, tide := false, studio := false, special := "") -> Node3D:
	var key := kind + str(side) + str(tide) + str(studio) + special
	var hair = StudioBob if studio else (TideHair if tide else Hair)
	var dress = TideDress if tide else Dress
	if not _cache.has(key):
		var b = new(UNIT)
		b._cells.resize(ROW * 144)
		if special=="bob" and kind in ["head","back"]: hair=Lilac
		if special=="wrap" or special=="puff": dress=Lilac
		match kind:
			"head": hair.head(b)
			"ear": hair.ear(b,side)
			"tuft": hair.tuft(b)
			"back": hair.back(b)
			"torso": dress.torso(b)
			"shoe":
				if special.begins_with("navy"): Lilac.shoe(b)
				else: dress.shoe(b,side)
				if special.ends_with("strap"): Lilac.strap(b,side)
			"strap": Lilac.strap(b,side)
			"arm": dress.arm(b,side)
		_cache[key] = b._surface(kind,side,tide and special not in ["wrap","strap","navystrap","basestrap"])
	# Share immutable mesh data only. Motion replaces each instance's mesh
	# when assigning bone weights. Never cache nodes, poses or player data.
	if _paint == null:
		var sample := VoxelMeshBuilder.new(UNIT)
		sample.set_voxel(0,0,0,Color.WHITE)
		var model := sample.build_mesh_node()
		_paint = model.get_child(0).material_override
		model.free()
	var node := Node3D.new()
	var mesh := MeshInstance3D.new()
	mesh.name = "MatteMesh"
	mesh.mesh = _cache[key]
	mesh.material_override = _paint
	node.add_child(mesh)
	return node


func set_voxel(x:int, y:int, z:int, c:Color, glow:=false) -> void:
	fill_box(x,y,z,x,y,z,c,glow)


func fill_box(x:int, y:int, z:int, x1:int, y1:int, z1:int, c:Color, glow:=false) -> void:
	var lo := mini(z,z1)
	var hi := maxi(z,z1)
	assert(not glow and lo > -64 and hi < 63 and mini(x,x1) > -64 and maxi(x,x1) < 63)
	assert(mini(y,y1) > -56 and maxi(y,y1) < 87)
	var value := c.to_rgba32()
	for j in range(mini(y,y1), maxi(y,y1)+1):
		for i in range(mini(x,x1), maxi(x,x1)+1):
			var k := OFFSET + j*ROW + i*STRIDE
			var bounds: Vector2i = _bounds.get(k, Vector2i(lo,hi))
			_bounds[k] = Vector2i(mini(lo,bounds.x),maxi(hi,bounds.y))
			for index in range(k+lo,k+hi+1):
				_cells[index] = value


func _quad(x:int,y:int,z:int,length:int,face:int,rgba:int) -> void:
	var base := _vertices.size()
	var v := Vector3(x,y,z)
	var tint := Color.hex(rgba)
	var shade:float = FACE_SHADE[face]
	tint = Color(tint.r*shade,tint.g*shade,tint.b*shade).clamp().srgb_to_linear()
	for corner:Vector3 in FACE_VERTS[face]:
		corner.z *= length
		_vertices.append((v+corner)*UNIT)
		_normals.append(DIRS[face])
		_colors.append(tint)
	for p in [0,3,2,0,2,1]:
		_indices.append(base+p)


func _dense() -> void:
	for k:int in _bounds:
		var bounds:Vector2i = _bounds[k]
		var x := k / STRIDE % STRIDE - 64
		var y := k / ROW - 56
		for face in 6:
			var neighbor:int = k + NEIGHBORS[face]
			var z := bounds.x
			while z <= bounds.y:
				var tint := _cells[k+z]
				if tint == 0 or _cells[neighbor+z] != 0:
					z += 1
					continue
				var start := z
				z += 1
				while face<4 and z<=bounds.y and _cells[k+z]==tint and _cells[neighbor+z]==0:
					z += 1
				_quad(x,y,start,z-start,face,tint)
# Sample broad blocks around the same joint origins. Only exposed faces
# enter each plane, then merge runs across both axes of a flat colour.
func _blocks(kind:String) -> void:
	var pitch:=3 if kind in ["head","back"] else 2
	var dz:=-1 if kind=="head" else 0
	var solid:={}
	for k:int in _bounds:
		var x:=k/STRIDE%STRIDE-64
		var y:=k/ROW-56
		if posmod(x,pitch)!=pitch/2 or posmod(y,pitch)!=pitch/2:
			continue
		var bounds:Vector2i=_bounds[k]
		var first:=bounds.x+posmod(pitch/2+dz-bounds.x,pitch)
		for z in range(first,bounds.y+1,pitch):
			var value:=_cells[k+z]
			if value!=0:
				var at:=Vector3i(x-pitch/2,y-pitch/2,z-pitch/2-dz)/pitch
				solid[at]=value
	for face in 6:
		var normal:=DIRS[face]
		var u:=Vector3i.BACK if face<4 else Vector3i.RIGHT
		var v:=Vector3i.RIGHT if face in [2,3] else Vector3i.UP
		var plane:={}
		for at:Vector3i in solid:
			if not solid.has(at+normal):
				plane[at]=solid[at]
		for at:Vector3i in plane.keys():
			if not plane.has(at): continue
			var tint:int=plane[at]
			var w:=1
			var h:=1
			while plane.get(at+u*w,0)==tint:
				w+=1
			# Limit vertical runs in deforming fabric at the joints.
			var limit:=2 if kind in ["arm","torso","shoe"] and v==Vector3i.UP else 64
			while h<limit:
				var end:=false
				for j in w:
					if plane.get(at+v*h+u*j,0)!=tint:
						end=true
						break
				if end: break
				h+=1
			for j in w:
				for i in h: plane.erase(at+u*j+v*i)
			var size:=Vector3(Vector3i.ONE+u*(w-1)+v*(h-1))*pitch
			var start:=Vector3(at*pitch+Vector3i(0,0,dz))
			var base:=_vertices.size()
			var c:=Color.hex(tint)
			var light:=lerpf(1.0,FACE_SHADE[face],0.58)
			var dye:=Color(c.r*light,c.g*light,c.b*light).clamp().srgb_to_linear()
			for corner:Vector3 in FACE_VERTS[face]:
				_vertices.append((start+corner*size)*UNIT)
				_normals.append(normal)
				_colors.append(dye)
			for i in [0,3,2,0,2,1]: _indices.append(base+i)


func _surface(kind:String,side:int,tide:bool) -> ArrayMesh:
	if tide:
		_blocks(kind)
	else:
		_dense()
	# Bind around existing joints so gear, palms and shoe contact stay in
	# the same space as the motion solver. Sleeves are straight at bind time.
	for i in _vertices.size():
		var p := _vertices[i]
		match kind:
			"torso": p.y -= 0.43
			"shoe","strap": p.y -= 32.0*0.013
			"arm":
				var t := clampf(-p.y/(21.0*UNIT),0.0,1.0)
				p.x -= side*(9.0*UNIT-0.026)*t
				p.y *= 0.234/(21.0*UNIT)
				p.z -= 12.0*UNIT*t
		_vertices[i] = p
	var surface := []
	surface.resize(Mesh.ARRAY_MAX)
	surface[Mesh.ARRAY_VERTEX] = _vertices
	surface[Mesh.ARRAY_NORMAL] = _normals
	surface[Mesh.ARRAY_COLOR] = _colors
	surface[Mesh.ARRAY_INDEX] = _indices
	var mesh := ArrayMesh.new()
	mesh.add_surface_from_arrays(Mesh.PRIMITIVE_TRIANGLES,surface)
	return mesh
