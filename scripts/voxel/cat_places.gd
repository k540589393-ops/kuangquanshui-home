extends RefCounted

# One record per physical piece. A second copy of a design starts at zero.
const KIND := {"cat_bed":"猫窝","cat_perch":"跳台"}
var spots := {}
var uses := {}
var recent := []


func scan(items:Array, nav:RoomGridPathfinder, home:Vector2i) -> void:
	spots.clear()
	for item in items:
		if item.get("type")!="custom" or item.get("purpose") not in KIND: continue
		var uid=item.get("piece_id")
		if not uid is String or not uid.is_valid_identifier() or spots.has(uid): continue
		var surface:=height(item)
		if surface<=0: continue
		var at:=Vector2i(item.grid[0],item.grid[1])
		var entry:Array[Vector2i]=[]
		for step in [Vector2i.LEFT,Vector2i.RIGHT,Vector2i.UP,Vector2i.DOWN]:
			var cell:Vector2i=at+step
			if nav.is_walkable(cell) and not nav.astar.get_id_path(home,cell).is_empty():
				entry.append(cell)
		spots[uid]={"at":at,"entry":entry,"height":surface,"kind":KIND[item.purpose],
			"name":str(item.get("name","")).left(24).replace("\n"," ").replace("\r"," ")}


static func height(item:Dictionary) -> float:
	var size:Array=item.get("footprint",[1,1])
	if size.size()!=2 or size[0]!=1 or size[1]!=1: return -1
	var top:={}
	var high:=-1
	for v in item.get("voxels",[]):
		if not v is Array or v.size()<4: return -1
		var key:=Vector2i(v[0],v[2])
		if key.x<0 or key.y<0 or key.x>=10 or key.y>=10 or v[1]<0: return -1
		high=maxi(high,int(v[1]))
		top[key]=maxi(top.get(key,-1),int(v[1]))
	var y:int=top.get(Vector2i(5,5),-1)
	if y<0 or y>10 or high>y+1 or (y<=3)!=(item.purpose=="cat_bed"): return -1
	for x in range(2,8):
		for z in range(2,8):
			if top.get(Vector2i(x,z),-1)!=y: return -1
	return (y+1)*.1


func load_counts(doc:Dictionary) -> bool:
	var counts=doc.get("visits",{})
	var logbook=doc.get("recent",[])
	if not counts is Dictionary or not logbook is Array or logbook.size()>16: return false
	for uid in counts:
		var n=counts[uid]
		if not uid is String or not uid.is_valid_identifier() or typeof(n) not in [TYPE_INT,TYPE_FLOAT] or n!=int(n) or n<1:
			return false
	for row in logbook:
		if not row is Dictionary or not counts.has(row.get("uid")) or row.get("kind") not in KIND.values(): return false
		if not row.get("name") is String or row.name.length()>24: return false
		if typeof(row.get("at")) not in [TYPE_INT,TYPE_FLOAT] or row.at<=0: return false
		if row.has("left") and typeof(row.left) not in [TYPE_INT,TYPE_FLOAT]: return false
	uses=counts.duplicate()
	recent=logbook.duplicate(true)
	return true


func arrive(uid:String) -> void:
	var piece:Dictionary=spots[uid]
	uses[uid]=int(uses.get(uid,0))+1
	recent.push_front({"uid":uid,"name":piece.name,"kind":piece.kind,"at":int(Time.get_unix_time_from_system())})
	if recent.size()>16: recent.pop_back()


func leave(uid:String) -> void:
	if not recent.is_empty() and recent[0].uid==uid and not recent[0].has("left"):
		recent[0].left=int(Time.get_unix_time_from_system())


func view() -> Array:
	var rows:=[]
	for uid in spots:
		var p:Dictionary=spots[uid]
		rows.append({"uid":uid,"kind":p.kind,"name":p.name,"uses":int(uses.get(uid,0)),
			"reachable":not p.entry.is_empty()})
	return rows
