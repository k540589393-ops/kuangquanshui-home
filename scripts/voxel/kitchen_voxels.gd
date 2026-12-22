extends RefCounted

## Pure presentation. Keep only visible food, container and cooking properties.
const KINDS := ["fridge", "kitchen_sink", "stove", "dining_table"]
const PALETTE := {
	"米饭": Color("#FFFAE2"), "面条": Color("#FFCF62"),
	"鸡蛋": Color("#FFAA24"), "豆腐": Color("#F7ECD0"), "蘑菇": Color("#A56548"),
	"番茄": Color("#E85231"), "草莓": Color("#F23956"), "香蕉": Color("#FFE552"),
	"牛奶": Color("#DDF7FD"), "奶酪": Color("#F69626"),
	"辣椒": Color("#C92021"), "巧克力": Color("#63352A"),
}
const WHITE := Color("#FCFFF9")
const GREEN := Color("#4D953F")
const MINT := Color("#88C8B3")
const JADE := Color("#297A73")
const INK := Color("#344964")
const LIGHT := Color("#FFDA78")
const METHODS := ["拌", "煮", "炒", "煎"]
const STYLES := ["家常", "花环", "双拼"]


static func _foods(batch: Dictionary) -> Array:
	var selected := []
	for food in batch.get("ingredients", []):
		if PALETTE.has(food) and food not in selected:
			selected.append(food)
		if selected.size() == 4:
			break
	return selected


static func _motif(raw) -> Dictionary:
	if not raw is Dictionary or raw.get("form") not in ["小碗","浅盘"] or raw.get("pattern") not in ["素面","青点","双线","花瓣"]:
		return {}
	for key in ["color","rim"]:
		if not raw.get(key) is String or raw[key].length()!=7 or not raw[key].begins_with("#") or not raw[key].is_valid_html_color():
			return {}
	return {"form":raw.form,"pattern":raw.pattern,"color":raw.color,"rim":raw.rim}


static func empty_vessel(ware:Dictionary) -> Node3D:
	return plate({"vessel":ware,"empty":true,"foods":[],"method":"","quality":"","style":"家常","half":false,"side":""},0)


static func _dish(dish: Dictionary) -> Dictionary:
	return {"bread":dish.get("origin")=="bread","vessel":_motif(dish.get("vessel")), "foods": _foods(dish), "method": dish.method if dish.get("method") in METHODS else "",
		"quality": dish.quality if dish.get("quality") in ["小失手", "出色"] else "",
		"side": dish.side if PALETTE.has(dish.get("side")) else "",
		"style": dish.style if dish.get("style") in STYLES else "家常", "half": dish.get("halves", 2) == 1}


static func parts(view: Dictionary) -> Dictionary:
	if not view.get("available", false):
		return {}
	var stock := {}
	for food in PALETTE:
		stock[food] = clampi(int(view.get("stock", {}).get(food, 0)), 0, 3)
	var prep: Dictionary = view.get("prep", {})
	var pot: Dictionary = view.get("pot", {})
	var last: Dictionary = view.get("last", {})
	var request = view.get("collab", {}).get("request", {}).get("kind")
	var washing: bool = prep.get("stage") == "清洗中" or request == "wash"
	var cut: bool = prep.get("stage") == "已清洗"
	var board := []
	var sink := []
	var cleaned := []
	var side := ""
	for food in _foods(prep):
		if washing and not cut and food not in prep.get("washed", []):
			sink.append(food)
		elif food == prep.get("side"):
			side = food
		else:
			board.append(food)
			if food in prep.get("washed", []):
				cleaned.append(food)
	# The delivery request alone contains no food. The basket fills only
	# after the kitchen has committed the actual tray.
	var basket: bool = (request == "deliver" and prep.is_empty()) or (
			not washing and not cut and cleaned.is_empty() and side.is_empty() and not board.is_empty())
	# A stopped batch may coexist with a later tray. Keep their portions separate.
	var parked := not prep.is_empty() and not pot.is_empty()
	var pot_side: String = pot.side if PALETTE.has(pot.get("side")) else ""
	var eating: Dictionary = view.get("eating", {})
	var plates := []
	for dish in view.get("plates", []).slice(0, 2):
		if not eating.is_empty() and eating.get("id") == dish.get("id"):
			plates.push_front(_dish(dish))
		else:
			plates.append(_dish(dish))
	if not eating.is_empty() and (plates.is_empty() or eating.get("id") == "simple"):
		if not plates.is_empty():
			plates.pop_front()
		plates.push_front(_dish(eating))
	# Only physical objects enter room/neighbor meshes. Never copy card text,
	# opinions, plate IDs or invitation content into the renderer.
	var dining: Dictionary = view.get("dining", {})
	var guest: Dictionary = dining.get("plate", {})
	var packed: bool = guest.get("packed", false)
	var place := {"used_bowl":_motif(dining.get("used_bowl")), "seated":dining.get("guest_seated") == true, "dirty":dining.get("dirty") == true,
			"plate":{} if packed or guest.is_empty() else _dish(guest)}
	return {
		"fridge": {"stock": stock, "boxes": mini(view.get("stored", []).size(), 12), "guest_box":packed},
		"kitchen_sink": {"foods": sink},
		"stove": {"board": board, "cut": cut, "cleaned": cleaned, "basket": basket,
			"side": side if pot.is_empty() or parked else pot_side, "parked": parked, "pot_side": pot_side if parked else "",
			"foods": _foods(pot), "method": pot.method if pot.get("method") in METHODS else "",
			"hot": pot.get("stage") == "烹饪中" and pot.get("method") != "拌",
			"burnt": pot.is_empty() and prep.is_empty() and last.get("quality") == "失败" and last.get("method") in ["炒", "煎"]},
		"dining_table": {"corner":_motif(view.get("corner")), "plates": plates, "eating": not eating.is_empty(), "guest":place},
	}


# Four slots fit the board, the sink basket and the middle of a pot.
static func ingredients(v: VoxelMeshBuilder, foods: Array, x: int, y: int, z: int, cut := false, cleaned := []) -> void:
	for i in foods.size():
		var food: String = foods[i]
		var cx := x + (0 if foods.size() == 1 else (-2 if i % 2 == 0 else 2))
		var cz := z + (0 if foods.size() < 3 else (-2 if i < 2 else 2))
		var tint: Color = PALETTE[food]
		if cut or food in cleaned:
			for j in 3:
				var offset := i % 2 if j % 2 == 0 else 0
				v.fill_box(cx-1+j,y,cz-1+offset,cx-1+j,y+(j%2),cz+offset,tint.lightened(0.13*j))
		else:
			_piece(v, food, cx, y, cz)


static func _piece(v: VoxelMeshBuilder, food: String, x: int, y: int, z: int) -> void:
	var color: Color = PALETTE[food]
	match food:
		"番茄", "草莓":
			v.fill_box(x-1,y,z-1,x+1,y+1,z+1,color)
			v.fill_box(x-1,y+2,z,x+1,y+2,z,GREEN)
			v.set_voxel(x,y+2,z-1,GREEN)
			v.set_voxel(x-1,y+1,z+1,LIGHT if food == "草莓" else color.lightened(.45))
		"辣椒", "香蕉":
			v.fill_box(x-1,y,z-1,x,y+1,z+1,color)
			v.set_voxel(x+1,y+1,z+1,color)
			v.set_voxel(x-1,y+2,z-1,GREEN)
		"蘑菇":
			v.fill_box(x,y,z,x,y+1,z,Color("#FFE3B1"))
			v.fill_box(x-1,y+1,z-1,x+1,y+1,z+1,color)
			v.fill_box(x-1,y+2,z,x+1,y+2,z,color.lightened(0.18))
		"鸡蛋":
			v.fill_box(x-1,y,z-1,x+1,y,z+1,WHITE)
			v.fill_box(x,y+1,z,x+1,y+1,z+1,color)
		"面条":
			for i in 3:
				v.fill_box(x-1+i,y,z-1,x-1+i,y+(i%2),z+1,color.lightened(0.2*i))
		_:
			v.fill_box(x-1,y,z-1,x+1,y+1,z+1,color)
			if food == "巧克力":
				for dx in [-1, 1]:
					v.fill_box(x+dx,y+2,z-1,x+dx,y+2,z+1,color.lightened(0.17))
			elif food == "牛奶":
				v.fill_box(x-1,y+2,z-1,x+1,y+3,z+1,Color("#5297CB"))
				v.fill_box(x-1,y+4,z,x+1,y+4,z,WHITE)
			elif food == "奶酪":
				v.set_voxel(x,y+1,z+1,Color("#CA681E"))
			else:
				v.set_voxel(x,y+2,z,WHITE)


# A small recessed cup stays within the rim of its own plate, including
# the smaller third place setting. It shares the main dish's half portion.
static func _side_cup(v: VoxelMeshBuilder, side: String, half: bool, top: int, ring: bool) -> void:
	var x := 0 if ring else 5
	var z := 0 if ring else 3
	for dx in range(-2, 3):
		for dz in range(-2, 3):
			if dx*dx + dz*dz > 5:
				continue
			v.clear_box(x+dx, 2, z+dz, x+dx, top+6, z+dz)
			if absi(dx) == 2 or absi(dz) == 2:
				v.fill_box(x+dx, 2, z+dz, x+dx, top+1, z+dz, JADE)
				v.set_voxel(x+dx, top+2, z+dz, MINT)
			else:
				v.fill_box(x+dx, 2, z+dz, x+dx, top, z+dz, WHITE)
				if not half or dz < 0 or (dz == 0 and dx <= 0):
					var tint: Color = PALETTE[side]
					v.fill_box(x+dx, top+1, z+dz, x+dx, top+2, z+dz, tint.lightened(.15*(1+dx)))


# A plate gets its own finer mesh. A smaller helping changes the portion on
# that plate, not just its color. Nothing is spawned for unused place settings.
static func plate(dish: Dictionary, index: int) -> Node3D:
	var v := VoxelMeshBuilder.new(0.025)
	var foods: Array = dish.foods
	var method: String = dish.method
	var half: bool = dish.half
	var ring: bool = dish.style == "花环"
	var pair: bool = dish.style == "双拼"
	var scorched: bool = dish.quality == "小失手" and method in ["炒", "煎"]
	var liquid: bool = method == "煮" or (method == "拌" and dish.quality == "小失手")
	var rim := LIGHT if dish.quality == "出色" else JADE
	var base: Color = PALETTE.get(foods[0], WHITE) if not foods.is_empty() else WHITE
	if "米饭" in foods:
		base = PALETTE["米饭"]
	elif "面条" in foods:
		base = PALETTE["面条"]
	if liquid:
		base = Color("#F5B558").lerp(base, .48)
		if "牛奶" in foods:
			base = PALETTE["牛奶"]
		elif "番茄" in foods:
			base = PALETTE["番茄"].lightened(.25)
	var ware := _motif(dish.get("vessel"))
	var glaze := WHITE
	var top := 4 if liquid else 2
	if not ware.is_empty():
		glaze = Color(ware.color)
		rim = Color(ware.rim)
		if ware.form=="小碗": top=5
	for dx in range(-9,10):
		for dz in range(-9,10):
			var r2 := dx*dx + dz*dz
			if r2 > 90:
				continue
			if r2 > 56:
				var low := 2 if top==5 and r2>72 else 1
				v.fill_box(dx,low,dz,dx,top,dz,glaze)
				if not ware.is_empty():
					var phase := absf(sin(atan2(dz,dx)*5.0))
					match ware.pattern:
						"青点":
							if phase<.30: v.set_voxel(dx,top-1,dz,Color("#4786BD"))
						"双线": v.set_voxel(dx,maxi(low,top-2),dz,rim)
						"花瓣":
							if phase>.65: v.set_voxel(dx,top-1,dz,rim.lightened(.3))
				if r2 > 72:
					v.set_voxel(dx,top,dz,rim)
			else:
				v.fill_box(dx,0,dz,dx,1,dz,Color("#DCEDEB") if ware.is_empty() else glaze.lightened(.18))
				if dish.get("empty",false):
					if ware.get("pattern")=="双线" and r2 in [34,36,37,40,41]: v.set_voxel(dx,1,dz,rim)
					continue
				if dish.get("bread",false): continue
				if ring and r2 < 14:
					if r2 >= 9:
						v.set_voxel(dx,2,dz,MINT)
					continue
				if pair and dx == 0:
					v.fill_box(dx,2,dz,dx,top+1,dz,WHITE)
					v.set_voxel(dx,top+1,dz,MINT)
					continue
				if r2 < 50 and (not half or dz <= 0):
					var crust: bool = scorched and r2 >= 32 and (dz + dx) % 3 != 0
					var fleck := (dx * dx + dz * 7 + dx) % 5 == 0
					var c := base.lightened(.2) if fleck else base
					if pair and dx > 0 and not foods.is_empty():
						c = c.lerp(PALETTE[foods[-1]], .6).lightened(.15)
					if method == "煎" and (r2 >= 36 or (dx + dz) % 5 == 0):
						c = base.lerp(Color("#CB6C29"), .6)
					if ring and not foods.is_empty():
						var sector := floori((PI + atan2(dz, dx)) * 4.0 / PI)
						c = c.lerp(PALETTE[foods[sector % foods.size()]], .72)
					v.fill_box(dx,2,dz,dx,top+(1 if fleck and not liquid else 0),dz,
						Color("#7D3720") if crust else c)
	if dish.get("empty",false):
		pass
	elif dish.get("bread",false):
		var left:=-3 if half else -6
		var right:=2 if half else 5
		v.fill_box(left,2,-3,right,4,3,Color("#B25B26"))
		v.fill_box(left,4,-3,right,5,3,Color("#E99642"))
		v.fill_box(left+1,6,-2,right-1,6,2,Color("#F5AC55"))
		for x in range(left+1,right,3):
			v.fill_box(x,7,-1,x,7,1,Color("#FFE49B"))
		if half:
			v.fill_box(left+1,3,3,right-1,4,3,Color("#FFDE9B"))
	elif foods.is_empty():
		# House meal. A rice ball wrapped in nori, with a single plum on top.
		var z := -3 if half else 0
		for i in 4:
			v.fill_box(i-4,3+i,z-2,4-i,3+i,z+2,WHITE)
		v.fill_box(-2,3,z+2,2,5,z+2,INK)
		v.fill_box(-1,7,z-1,1,7,z,PALETTE["番茄"])
	elif ring:
		var petals := [Vector2i(-5,-1), Vector2i(-2,-5), Vector2i(2,-5), Vector2i(5,-1),
			Vector2i(4,3), Vector2i(0,5), Vector2i(-4,3)]
		for i in (4 if half else petals.size()):
			var at: Vector2i = petals[i]
			ingredients(v, [foods[i % foods.size()]], at.x, top+1, at.y, true)
	else:
		var count := maxi(2, foods.size()) if pair else foods.size()
		for i in count:
			var food: String = foods[i % foods.size()]
			var dx := 0 if count==1 else (-3 if i%2==0 else 3)
			var dz := (-4 if i < 2 else -1) if half else (0 if count<3 else (-3 if i<2 else 3))
			if food in ["蘑菇", "面条", "鸡蛋"] or (method == "拌" and food not in ["牛奶", "米饭"]):
				_piece(v, food, dx, top+1, dz)
			else:
				ingredients(v, [food], dx, top+1, dz, true)
			if method == "炒":
				v.set_voxel(dx+1, top+2, dz-1, PALETTE[food].darkened(.13))
			if not half and not pair:
				# A second garnish in the original ingredient's color.
				v.fill_box(-dz-1, top+1, dx, -dz, top+1, dx+1, PALETTE[food])
	if not dish.side.is_empty():
		_side_cup(v, dish.side, half, top, ring)
	var mesh := v.build_mesh_node("Plate%d" % (index + 1))
	mesh.position = Vector3(0.50 if index == 0 else 1.45, 0.85, 0.61)
	return mesh
