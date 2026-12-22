extends RefCounted

# An independent grant for each physical use of an immutable picture.
const Atelier:=preload("atelier.gd")
const LABELS:={"file_recipe":"把食谱卡放上书架","collect_recipe":"取回食谱卡","book_cover":"换上书封","recipe_cover":"装饰食谱卡","print_piece":"印上家具图案",
	"uncover_book":"取下书封","uncover_recipe":"取下食谱封面","clear_piece":"取下家具图案",
	"list_missing":"在冰箱留缺料单","cancel_list":"取回缺料单"}
const FACES:={"front":Vector3.BACK,"back":Vector3.FORWARD,"top":Vector3.UP,
	"left":Vector3.LEFT,"right":Vector3.RIGHT}
const PIECES:=["cabinet","seat","display"]


static func empty() -> Dictionary:
	return {"cards":{},"books":{},"recipes":{},"pieces":{}}


static func _bind(target:Dictionary,key:String,order:Dictionary,face:="",remove:=false) -> bool:
	if remove:
		return target.has(key) and target[key].frame==order.frame and target.erase(key)
	if not order.get("share") is bool or not order.share: return false
	var grant:={"frame":order.frame}
	if face!="": grant.face=face
	if target.get(key)==grant: return false
	target[key]=grant
	return true


# Recipe pages exist only in a live reading view. The book ledger persists
# the edition link and reader's own notes, never a copy of withdrawn text.
static func reading(state:Dictionary,kitchen) -> Dictionary:
	var library:Dictionary=state.library.duplicate(true)
	if not state.prints.cards.is_empty():
		for recipe in kitchen.snapshot().recipes:
			var id:String=recipe.recipe_id
			if not state.prints.cards.has(id): continue
			var edition:String=state.prints.cards[id].edition
			var text:String="主料　"+"、".join(recipe.ingredients)+"\n做法　"+recipe.method
			if recipe.side!="": text+="\n小碟　"+recipe.side
			text+="\n摆盘　"+recipe.style
			var page:={"text":text,"ink":[]}
			var png:=image(state,"recipes",id)
			if png!="":
				page.ink=preload("books.gd").illustrate(Atelier.picture(png)).ink
			library.catalog[edition]={"edition":edition,"added":state.prints.cards[id].added,"recipe_id":id,
				"title":"%s · 第 %d 版"%[recipe.name,recipe.version],"source":"recipe","pages":[page]}
	if not library.catalog.has(library.held): library.held=""
	return library


static func commit_reading(state:Dictionary,library:Dictionary) -> void:
	for id in state.prints.cards:
		library.catalog.erase(state.prints.cards[id].edition)
	state.library=library


static func change(state:Dictionary,f:Dictionary,order:Dictionary,kitchen) -> bool:
	var data:Dictionary=state.prints
	if order.op in ["file_recipe","collect_recipe"]:
		var id=order.get("recipe_id")
		if f.role!="shelf" or not id is String: return false
		if order.op=="collect_recipe":
			if not data.cards.has(id): return false
			var key:String=data.cards[id].edition
			if state.library.held==key: state.library.held=""
			state.library.marks.erase(key)
			state.library.together.erase(key)
			return data.cards.erase(id)
		if data.cards.has(id) or data.cards.size()>=12 or not order.get("share") is bool or not order.share: return false
		for recipe in kitchen.snapshot().recipes:
			if recipe.recipe_id==id:
				data.cards[id]={"edition":"card_"+Crypto.new().generate_random_bytes(8).hex_encode(),"added":Time.get_unix_time_from_system()}
				return true
		return false
	if not order.get("frame") is String or not state.atelier.frames.has(order.frame): return false
	match order.op:
		"book_cover","uncover_book":
			var id=order.get("edition")
			if f.role!="shelf" or not id is String or not state.library.catalog.has(id): return false
			return _bind(data.books,id,order,"",order.op=="uncover_book")
		"recipe_cover","uncover_recipe":
			var id=order.get("recipe_id")
			if f.role!="cookbook" or not id is String: return false
			if order.op=="uncover_recipe": return _bind(data.recipes,id,order,"",true)
			for recipe in kitchen.snapshot().recipes:
				if recipe.recipe_id==id: return _bind(data.recipes,id,order)
		"print_piece","clear_piece":
			if f.role not in PIECES: return false
			if order.op=="clear_piece": return _bind(data.pieces,f.uid,order,"",true)
			if order.get("face") not in FACES: return false
			return _bind(data.pieces,f.uid,order,order.face)
	return false


static func image(state:Dictionary,category:String,key:String) -> String:
	var ref:Dictionary=state.prints[category].get(key,{})
	if ref.is_empty(): return ""
	return state.atelier.frames.get(ref.frame,{}).get("png","")


# Use the existing voxel triangles, including cutouts and recessed handles.
# The decorative layer has no collision or shadows, and leaves the source mesh intact.
static func _project(mesh:Mesh,direction:Vector3,img:Image,storage:bool) -> MeshInstance3D:
	var down:=Vector3.BACK if direction==Vector3.UP else Vector3.DOWN
	var right:=direction.cross(down)
	# Work only on one panel. Props, pulls and legs often face in the same
	# direction but sit at different depths from the drawer itself.
	var planes:={}
	var depth:=0
	var most:=0
	for surface in mesh.get_surface_count():
		var arr:=mesh.surface_get_arrays(surface)
		var vertices:PackedVector3Array=arr[Mesh.ARRAY_VERTEX]
		var normals:PackedVector3Array=arr[Mesh.ARRAY_NORMAL]
		var indices=arr[Mesh.ARRAY_INDEX]
		for i in (indices.size() if indices!=null else vertices.size()):
			var j:int=indices[i] if indices!=null else i
			if normals[j].dot(direction)<0.99: continue
			var v:=vertices[j]
			var mm:=roundi(v.dot(direction)*1000.0)
			if not planes.has(mm): planes[mm]=[]
			planes[mm].append(v)
			if planes[mm].size()>most:
				depth=mm
				most=planes[mm].size()
	if most==0: return null
	var bounds:=AABB(planes[depth][0],Vector3.ZERO)
	for point in planes[depth]: bounds=bounds.expand(point)
	var span:=Vector2(absf(bounds.size.dot(right)),absf(bounds.size.dot(down)))
	var center:=bounds.get_center()
	var side:=minf(span.x,span.y)
	# The low workbench's two drawers share a face with the wicker basket.
	if storage and direction.z!=0 and mesh.get_aabb().size.y>1.0:
		depth=600 if direction.z>0 else -100
		if not planes.has(depth): return null
		center=Vector3(1.0,0.425,0.0)
		side=0.45
	if side<0.001: return null
	var st:=SurfaceTool.new()
	st.begin(Mesh.PRIMITIVE_TRIANGLES)
	for point:Vector3 in planes[depth]:
		var delta:=point-center
		st.set_uv(Vector2(delta.dot(right),delta.dot(down))/side+Vector2(0.5,0.5))
		st.set_normal(direction)
		st.add_vertex(point+direction*0.002)
	# A transparent gutter lets the old finish show outside the print.
	img.convert(Image.FORMAT_RGBA8)
	var paper:=Image.create(img.get_width()+4,img.get_height()+4,false,Image.FORMAT_RGBA8)
	paper.fill(Color.TRANSPARENT)
	paper.blit_rect(img,Rect2i(Vector2i.ZERO,img.get_size()),Vector2i(2,2))
	var mat:=StandardMaterial3D.new()
	mat.albedo_texture=ImageTexture.create_from_image(paper)
	mat.texture_filter=BaseMaterial3D.TEXTURE_FILTER_NEAREST
	mat.texture_repeat=false
	mat.transparency=BaseMaterial3D.TRANSPARENCY_ALPHA_SCISSOR
	mat.alpha_scissor_threshold=0.5
	mat.roughness=1.0
	var layer:=MeshInstance3D.new()
	layer.mesh=st.commit()
	layer.material_override=mat
	layer.cast_shadow=GeometryInstance3D.SHADOW_CASTING_SETTING_OFF
	return layer


static func _mount(wrapper:Node3D,ref:Dictionary,frames:Dictionary) -> void:
	var pivot:=wrapper.get_node_or_null("MeshPivot")
	var base:=pivot.get_child(0) if pivot!=null else wrapper.get_child(0)
	var mesh:=base.get_node_or_null("MatteMesh") as MeshInstance3D
	if mesh==null: mesh=base.get_node_or_null("EmissiveMesh") as MeshInstance3D
	var prev:=base.get_node_or_null("ArtworkPrint")
	var stamp:="" if ref.is_empty() or mesh==null else "%s/%s/%s"%[ref.frame,ref.face,mesh.mesh.get_instance_id()]
	if prev!=null:
		if prev.get_meta("stamp")==stamp: return
		base.remove_child(prev)
		prev.queue_free()
	if stamp=="" or not frames.has(ref.frame): return
	var img:=Atelier.picture(frames[ref.frame].png)
	if img==null: return
	var print_mesh:=_project(mesh.mesh,FACES[ref.face],img,base.name=="StorageBox")
	if print_mesh==null: return
	print_mesh.name="ArtworkPrint"
	print_mesh.set_meta("stamp",stamp)
	base.add_child(print_mesh)


static func sync(home,state:Dictionary,places:Dictionary) -> void:
	var neighbors=home._house.neighbors
	var room=home.room_builder
	for rid in neighbors.layouts:
		for item in neighbors.layouts[rid].items:
			if item.type not in ["storage_box","reading_sofa","display_case","custom"]: continue
			var uid:String=item.get("piece_id","") if item.type=="custom" else "fixture_"+item.id
			var ref:Dictionary=state.prints.pieces.get(uid,{}) if places.has(uid) else {}
			if rid==room.active_room_id and room._item_nodes.has(item.id):
				_mount(room._item_nodes[item.id],ref,state.atelier.frames)
			var view:Node3D=neighbors._views.get(rid)
			if view!=null:
				var node:=view.get_node_or_null("Item_"+item.id.validate_node_name())
				if node: _mount(node,ref,state.atelier.frames)
