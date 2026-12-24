extends RefCounted

const REFERENCE := 64
const CANVAS := 128


static func valid_grid(grid) -> bool:
	if not grid is Array or grid.is_empty() or not grid[0] is Array:
		return false
	var w:int=grid[0].size()
	if not (w==8 and grid.size()==8) and (mini(w,grid.size())<16 or maxi(w,grid.size())>256):
		return false
	for row in grid:
		if not row is Array or row.size() != w:
			return false
		for c in row:
			if not c is String or (c != "" and (c.length() != 7 or not c.begins_with("#") or not c.substr(1).is_valid_hex_number())):
				return false
	return true


static func fit(box:Rect2, tex:Texture2D) -> Rect2:
	var dims:=tex.get_size()
	var scaled:=dims*minf(box.size.x/dims.x,box.size.y/dims.y)
	return Rect2(box.get_center()-scaled*.5,scaled)


static func texture(grid: Array, side := 8, progress := 1.0, blank_width:=0) -> ImageTexture:
	var n := grid.size() if not grid.is_empty() else side
	var w:int = grid[0].size() if not grid.is_empty() else (blank_width if blank_width>0 else n)
	var img := Image.create(w,n,false,Image.FORMAT_RGB8)
	img.fill(Color("#fffcf5"))
	var count := roundi(w*n*progress)
	for y in grid.size():
		for x in w:
			if y*w+x < count and grid[y][x] != "":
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
	var dims:=mat.albedo_texture.get_size()
	art.mesh.size=dims*(.8/maxf(dims.x,dims.y))
	art.material_override=mat
