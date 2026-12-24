extends RefCounted

# A receipt can outlive unpacking. A live piece always takes precedence.
const PATH := "res://data/works/workshop/.packed/"
const NAMES := {"table":"小桌","cabinet":"收纳柜","display":"展架","seat":"座椅","cat_perch":"猫跳台","cat_bed":"猫窝",
	"computer":"电脑","archive_cabinet":"档案柜","storage_box":"收纳柜","display_case":"展架",
	"reading_sofa":"阅读座椅","potted_plant":"盆栽","linen_rack":"浴巾架","bookshelf":"书柜"}


static func _folder() -> DirAccess:
	var dir:=DirAccess.open("res://")
	for key in ["data","works","workshop",".packed"]:
		if dir==null or dir.is_link(key) or not dir.dir_exists(key) or dir.change_dir(key)!=OK: return null
	return dir


static func _entry(dir:DirAccess,file:String,used:Dictionary,layouts:Dictionary) -> Dictionary:
	var uid:=file.get_basename()
	if not file.ends_with(".json") or not uid.is_valid_identifier() or used.has(uid) or dir.is_link(file): return {}
	var handle:=FileAccess.open(PATH+file,FileAccess.READ)
	if handle==null or handle.get_length()>4194304: return {}
	var row=JSON.parse_string(handle.get_as_text())
	if not row is Dictionary or not layouts.has(row.get("room_id")) or not row.get("item") is Dictionary: return {}
	var it:Dictionary=row.item
	if not it.get("type") is String or not it.get("id") is String: return {}
	var custom:bool=it.type=="custom"
	if (it.get("piece_id") if custom else "fixture_"+it.id)!=uid: return {}
	var grid=it.get("grid")
	var rid:String=row.room_id
	if not grid is Array or grid.size()!=2: return {}
	for i in 2:
		if typeof(grid[i]) not in [TYPE_INT,TYPE_FLOAT] or grid[i]!=int(grid[i]) or grid[i]<0 or grid[i]>=layouts[rid].grid_size[i]: return {}
	var kind:String=NAMES.get(it.get("purpose",it.type),"家具")
	var name:String=str(it.get("name",kind)).left(24).replace("\n"," ").replace("\r"," ")
	return {"uid":uid,"kind":kind,"name":name,"location":layouts[rid].room_name,"room":rid,
		"grid":Vector2i(grid[0],grid[1]),"design":str(it.get("workshop_design","")).left(48)}


static func catalog(layouts:Dictionary,objects:Dictionary) -> Array:
	var dir:=_folder()
	var rows:=[]
	if dir==null: return rows
	var used:={}
	for layout in layouts.values():
		for it in layout.items:
			used[it.get("piece_id","")]=true
			if it.get("type")!="custom": used["fixture_"+str(it.get("id",""))]=true
	var files:=dir.get_files()
	files.sort()
	for file in files:
		var row:=_entry(dir,file,used,layouts)
		if row.is_empty(): continue
		# Only the guest's own unclaimed deposit survives in this view.
		# In particular, never trust a packed file's shared flag to expose a slot.
		for id in objects:
			var p:Dictionary=objects[id]
			if p.at==row.uid and p.slot==1 and p.owner=="guest" and p.offered==true:
				row.offer={"id":id,"name":p.name,"kind":p.kind}
				break
		rows.append(row)
	return rows
