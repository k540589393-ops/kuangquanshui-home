extends RefCounted

# Reserve supplies at the rack. A completed, observed shower alone uses a kit.
# All optional stock stays with its rack even if it moves across rooms.
const LABELS := {"take_linen":"挑选用品","return_linen":"放回用品","hang_linen":"晾好毛巾"}
const TOWELS := ["薄荷方巾","杏色浴巾"]
const WASH := ["柑橘皂","燕麦皂"]
const BASIC := "基础"
const DRY_SECONDS := 1800


static func empty() -> Dictionary:
	return {"racks":{},"held":{}}


static func valid(data) -> bool:
	if not data is Dictionary or not data.get("racks") is Dictionary or not data.get("held") is Dictionary: return false
	for stock in data.racks.values():
		if not stock is Dictionary or not stock.get("drying") is Array or not stock.get("supply") is Dictionary: return false
		for kind in stock.supply:
			var n=stock.supply[kind]
			if kind not in TOWELS+WASH or typeof(n) not in [TYPE_INT,TYPE_FLOAT] or int(n)!=n or n<0 or n>6: return false
		for row in stock.drying:
			if not row is Dictionary or row.get("towel") not in TOWELS+[BASIC] or typeof(row.get("until")) not in [TYPE_INT,TYPE_FLOAT]: return false
	var h:Dictionary=data.held
	return h.is_empty() or (data.racks.has(h.get("uid")) and h.get("towel") in TOWELS+[BASIC] and h.get("wash") in WASH+[BASIC] and h.get("used") is bool and h.get("token") is String)


static func _stock(data:Dictionary,uid:String,now:int) -> Dictionary:
	var stock:Dictionary=data.racks.get(uid,{"supply":{},"drying":[]})
	var wet:=[]
	for row in stock.drying:
		if now<row.until: wet.append(row)
		elif row.towel!=BASIC: stock.supply[row.towel]=int(stock.supply.get(row.towel,0))+1
	stock.drying=wet
	data.racks[uid]=stock
	return stock


static func context(data:Dictionary,places:Dictionary,now:int) -> Dictionary:
	var copy:=data.duplicate(true)
	var options:={}
	for f in places.values():
		if f.role!="linen": continue
		var stock:=_stock(copy,f.uid,now)
		var towels:=[BASIC]
		var wash:=[BASIC]
		for kind in TOWELS:
			if stock.supply.get(kind,0)>0: towels.append(kind)
		for kind in WASH:
			if stock.supply.get(kind,0)>0: wash.append(kind)
		options[f.uid]={"towels":towels,"wash":wash,"drying":stock.drying}
	return {"options":options,"held":copy.held}


static func supply(data:Dictionary,uid:String,kind:String,now:int) -> bool:
	if kind not in TOWELS+WASH: return false
	var stock:=_stock(data,uid,now)
	var count:=int(stock.supply.get(kind,0))
	var reserved:=0
	if data.held.get("uid")==uid and (data.held.towel==kind or (not data.held.used and data.held.wash==kind)): reserved=1
	for row in stock.drying:
		if row.towel==kind: reserved+=1
	if count+reserved>=(2 if kind in TOWELS else 6): return false
	stock.supply[kind]=count+1
	return true


static func change(data:Dictionary,f:Dictionary,o:Dictionary,now:int) -> bool:
	if f.role!="linen" or o.get("share",false)!=false: return false
	var held:Dictionary=data.held
	var stock:=_stock(data,f.uid,now)
	if o.op=="take_linen":
		if not held.is_empty() or o.get("towel") not in TOWELS+[BASIC] or o.get("wash") not in WASH+[BASIC]: return false
		for kind in [o.towel,o.wash]:
			if kind!=BASIC and stock.supply.get(kind,0)<1: return false
		for kind in [o.towel,o.wash]:
			if kind!=BASIC: stock.supply[kind]-=1
		data.held={"uid":f.uid,"token":Crypto.new().generate_random_bytes(8).hex_encode(),
			"towel":o.towel,"wash":o.wash,"used":false}
		return true
	if held.get("uid")!=f.uid or o.get("token")!=held.token: return false
	if o.op=="return_linen" and not held.used:
		for kind in [held.towel,held.wash]:
			if kind!=BASIC: stock.supply[kind]+=1
	elif o.op=="hang_linen" and held.used:
		# The regular linen service has spare basics even while a sheet dries.
		if held.towel==BASIC:
			stock.drying=stock.drying.filter(func(row):return row.towel!=BASIC)
		stock.drying.append({"towel":held.towel,"until":now+DRY_SECONDS})
	else: return false
	data.held={}
	return true


static func _basket() -> Node3D:
	var v:=VoxelMeshBuilder.new(0.025)
	var honey:=Color("#E6AD64")
	var wicker:=Color("#B47140")
	v.fill_box(2,2,0,22,9,7,honey)
	for i in [2,5,8]:
		v.fill_box(1,i,0,23,i,8,wicker)
	for i in [3,9,15,21]:
		v.fill_box(i,3,8,i+1,8,8,honey)
	v.fill_box(1,10,0,23,11,8,Color("#FFE0A0"))
	v.fill_box(4,12,1,13,13,6,Color("#86D7C7"))
	v.fill_box(4,14,1,13,15,6,Color("#FFF4D6"))
	v.fill_box(16,12,2,20,16,6,Color("#E88463"))
	v.fill_box(17,17,3,19,18,5,Color("#FCE7BB"))
	v.fill_box(10,5,9,14,8,9,Color("#FFF8DF"))
	v.fill_box(11,6,10,13,6,10,Color("#2A887E"))
	var node:=Node3D.new()
	var mesh:=v.build_mesh_node("Wicker")
	mesh.position.x=-0.3125
	node.add_child(mesh)
	return node


# Place the basket against the outside of the nearest jamb, off the door cell.
# It never owns a path cell or displaces the doorway.
static func sync(home) -> void:
	var house=home._house
	var neighbors=house.neighbors
	var holder:Node3D=house.get_node_or_null("DoorBaskets")
	if holder==null:
		holder=Node3D.new()
		holder.name="DoorBaskets"
		house.add_child(holder)
	var seen:={}
	for rid in neighbors.layouts:
		var layout:Dictionary=neighbors.layouts[rid]
		for item in layout.items:
			if item.type!="linen_rack": continue
			var closest:={}
			var dist:=INF
			for door in layout.get("doorways",[]):
				var d:=Vector2(item.grid[0],item.grid[1]).distance_squared_to(Vector2(door.cell[0],door.cell[1]))
				if d<dist:
					dist=d
					closest=door
			if closest.is_empty(): continue
			var side:String=closest.side
			var axis:=0 if side in ["north","south"] else 1
			var step: int=1 if closest.cell[axis]+1<layout.grid_size[axis] else -1
			var outward:Vector3={"north":Vector3.FORWARD,"south":Vector3.BACK,"east":Vector3.RIGHT,"west":Vector3.LEFT}[side]
			var along:=Vector3.RIGHT if axis==0 else Vector3.BACK
			var key:String="Basket_"+item.id.validate_node_name()
			seen[key]=true
			var node:Node3D=holder.get_node_or_null(key)
			if node==null:
				node=_basket()
				node.name=key
				node.set_meta("rack","fixture_"+item.id)
				holder.add_child(node)
			node.position=neighbors.origins[rid]+Vector3(closest.cell[0]+0.5,1.12,closest.cell[1]+0.5)+outward*0.59+along*step*0.95
			node.rotation.y=atan2(outward.x,outward.z)
	for child in holder.get_children():
		if not seen.has(child.name):
			holder.remove_child(child)
			child.queue_free()
