extends RefCounted

const REFERENCE := 64
const CANVAS := 128


static func valid_grid(grid) -> bool:
	if not grid is Array or grid.size() not in [8, REFERENCE, CANVAS]:
		return false
	for row in grid:
		if not row is Array or row.size() != grid.size():
			return false
		for c in row:
			if not c is String or (c != "" and (c.length() != 7 or not c.begins_with("#") or not c.substr(1).is_valid_hex_number())):
				return false
	return true


static func texture(grid: Array, side := 8, progress := 1.0) -> ImageTexture:
	var n := grid.size() if not grid.is_empty() else side
	var img := Image.create(n,n,false,Image.FORMAT_RGB8)
	img.fill(Color("#fffcf5"))
	var count := roundi(n*n*progress)
	for y in grid.size():
		for x in n:
			if y*n+x < count and grid[y][x] != "":
				img.set_pixel(x,y,Color.from_string(grid[y][x],Color("#fffcf5")))
	return ImageTexture.create_from_image(img)


static func shift(base:Node3D,offset:float) -> void:
	base.set_meta("paper_offset",offset)
	for key in ["MatteMesh","EmissiveMesh","Artwork","HeightLatch","PaintTray"]:
		var part:=base.get_node_or_null(key) as Node3D
		if part: part.position.y=(1.1 if key=="Artwork" else 0.0)+offset


static func mount(base:Node3D,grid:Array,progress:=1.0) -> void:
	var art:=base.get_node_or_null("Artwork") as MeshInstance3D
	if art==null:
		art=MeshInstance3D.new()
		art.name="Artwork"
		var quad:=QuadMesh.new()
		quad.size=Vector2.ONE*0.8
		art.mesh=quad
		art.position=Vector3(0.5,1.1+float(base.get_meta("paper_offset",0.0)),0.8025)
		art.cast_shadow=GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
		base.add_child(art)
	var mat:=StandardMaterial3D.new()
	mat.shading_mode=BaseMaterial3D.SHADING_MODE_UNSHADED
	mat.texture_filter=BaseMaterial3D.TEXTURE_FILTER_NEAREST
	mat.albedo_texture=texture(grid,8,progress)
	art.material_override=mat
