extends RefCounted
## Door thresholds share their grid cells with the room graph. North/west
## walls are cut out, south/east walls are shown in dollhouse cutaway.
const FloorBoards := preload("res://scripts/voxel/zone_floor.gd")
const CREAM := Color("#FFF0D3")
const HONEY := Color("#DA965C")
const WOOD := Color("#9D5C40")
const LEAF := Color("#448763")
const ACCENTS := {
	"study":"#487D99", "library":"#89AF62", "studio":"#DD8062",
	"gallery":"#CB8F47", "main_room":"#2C998D", "workshop":"#779E8B",
	"bedroom":"#7291CE", "kitchen":"#E39944", "bathroom":"#52ACC2",
}


static func color_of(rid: String) -> Color:
	return Color(ACCENTS.get(rid, "#488C8A"))


static func build(layout: Dictionary, width: int, depth: int) -> Node3D:
	var root := Node3D.new()
	root.name = "SuiteShell"
	var room_id := str(layout.get("room_id"))
	var color := color_of(room_id)
	var doors := {}
	for door in layout.get("doorways", []):
		doors[door.side] = door
	var v := VoxelMeshBuilder.new(0.25)
	var w := width * 4
	var d := depth * 4
	v.fill_box(-1,-2,-1,w,-2,d,color.darkened(0.14))
	v.fill_box(-1,-1,-1,w,-1,d,CREAM)
	var tiled := room_id in ["kitchen","bathroom"]
	if tiled:
		for x in w:
			for z in d:
				var shade := 0.64 if (x / 2 + z / 2) % 2 else 0.40
				v.set_voxel(x,-1,z, color.lightened(shade))
	else:
		root.add_child(FloorBoards.build(width, depth, layout.items))
	for side in ["north","west"]:
		var north: bool = side == "north"
		var n: int = w if north else d
		var gap := -12
		if doors.has(side):
			gap = int(doors[side].cell[0 if north else 1]) * 4
		for i in range(-1, n + 1):
			for y in 11:
				if i >= gap and i < gap + 4 and y < 9:
					continue
				var wall := CREAM.lerp(color, 0.06)
				if y == 10:
					wall = color.darkened(0.12)
				elif y < 3:
					wall = color.lightened(0.31 if i % 2 else 0.34)
				if tiled and y < 7 and y > 0:
					wall = color.lightened(0.62 if (i + y) % 2 else 0.75)
				v.set_voxel(i if north else -1, y, -1 if north else i, wall)
	root.add_child(v.build_mesh_node("Cutaway"))
	var detail := VoxelMeshBuilder.new(0.05)
	for axis in 2:
		var side := "north" if axis == 0 else "west"
		var length := (width if axis == 0 else depth) * 20
		var jamb := int(doors[side].cell[axis]) * 20 if doors.has(side) else -40
		for n in length:
			var x := n if axis == 0 else 0
			var z := 0 if axis == 0 else n
			detail.set_voxel(x,49,z,HONEY)
			if n >= jamb and n < jamb + 20:
				continue
			detail.set_voxel(x,14,z,CREAM)
			detail.set_voxel(x,0,z,color.darkened(0.25))
			if n % 10 == 0 and not tiled:
				detail.fill_box(x,1,z,x,13,z,color.lightened(0.50))
	for side in doors:
		_threshold(detail, doors[side], width, depth)
	_decorate(detail, room_id, width * 20, depth * 20, doors)
	root.add_child(detail.build_mesh_node("Frames"))
	return root


static func _threshold(v: VoxelMeshBuilder, door: Dictionary, w: int, d: int) -> void:
	var side: String = door.side
	var wall := side == "north" or side == "west"
	var horizontal := side == "north" or side == "south"
	var start := int(door.cell[0 if horizontal else 1]) * 20
	var tint := color_of(door.room_id)
	for i in range(-2,22):
		var x := start + i if horizontal else (0 if wall else w * 20)
		var z := (0 if wall else d * 20) if horizontal else start + i
		var a := 0 if horizontal else 1
		var b := 1 if horizontal else 0
		if i < 0 or i >= 20:
			v.fill_box(x-a*5,0,z-b*5,x+a,45 if wall else 6,z+b,WOOD)
			v.fill_box(x-a*5,44 if wall else 6,z-b*5,x+2*a,46 if wall else 7,z+2*b,HONEY)
		else:
			v.fill_box(x-a*4,0,z-b*4,x+3*a,0,z+3*b,tint)
			v.set_voxel(x,0,z,CREAM)
			if wall:
				v.fill_box(x-5*a,44,z-5*b,x+2*a,46,z+2*b,HONEY)
				v.fill_box(x+a,47,z+b,x+a,48,z+b,tint)
		if not wall and i in [2, 17]:
			v.fill_box(x,0,z,x,3,z,tint)
	# Inset jambs by one small voxel so they never share a face with the wall.
	if wall:
		for i in [0,19]:
			var t: int = start + i
			if horizontal:
				v.fill_box(t,0,-5,t,43,0,WOOD)
			else:
				v.fill_box(-5,0,t,0,43,t,WOOD)
	# Small woven arrow points through the opening, tinted for the next room.
	for i in range(-7,8):
		for j in range(1,11):
			var x := start+10+i if horizontal else (j if wall else w*20-j)
			var z := (j if wall else d*20-j) if horizontal else start+10+i
			var arrow := absi(i) < 5 and j-absi(i) in [3,4]
			v.set_voxel(x,0,z,CREAM if arrow or j == 10 else tint)


# Tiny framed mosaics hang above the wainscot. No furnishing, extra walk
# target, or simulated observation is created by these architectural details.
const PRINTS := {
	"study": [".........","..+++++..",".+.....+.",".+.X.X.+.",".+.....+.","..+++++..","....+....","..+++++..","........."],
	"library": ["....+....","....++++.",".++.+.++.",".++++++..","..+++....","....+....","..XXXXX..","...XXX...","........."],
	"studio": [".....XX..","....XX...","...XX....","..XX.....",".++......","+++..XXX.","++..XXXXX","....XXXXX",".....XXX."],
	"gallery": [".........",".....XX..",".....XX..","..+......",".+++..+..","++++.+++.","+++++++++","XXXXXXXXX","........."],
	"main_room": [".+.....+.",".++...++.",".+++++++.","+++++++++","++X+++X++","++++X++++",".+++++++.","..+++++..","........."],
	"workshop": ["..++++...","..+XX+...","++++++++.","..+XX+.+.","..++++...","...XX....","...XX....","...XX....","...XX...."],
	"bedroom": ["...+++...","..++.....",".++....X.",".++...XXX",".++....X.",".+++.....","..++++..+","...+++++.","........."],
	"kitchen": ["..+..+...","...+..+..","..+..+...",".........","+++++++XX","+++++++.X","+++++++XX",".+++++...","XXXXXXXXX"],
	"bathroom": ["....+....","...+++...","..+++++..","..+++++..",".+++++++.","++X++++++","++XX+++++",".+++++++.","..+++++.."],
}
const Trim := preload("res://scripts/voxel/veranda.gd")


# Free spans in 5 cm voxels. Leave both jambs clear, including on a short wall.
static func _span(doors: Dictionary, side: String, length: int, far_end: bool) -> Vector2i:
	var span := Vector2i(6, length - 6)
	if doors.has(side):
		var axis := 0 if side in ["north","south"] else 1
		var gap := int(doors[side].cell[axis]) * 20
		if far_end:
			span.x = gap + 25
		else:
			span.y = gap - 5
	return span


static func _planter(v: VoxelMeshBuilder, span: Vector2i, edge: int, turn: bool, far_end: bool = false) -> void:
	var length := mini(30, span.y - span.x)
	if length >= 14:
		Trim._flowers(v, span.y - length if far_end else span.x, edge, length, turn)


static func _decorate(v: VoxelMeshBuilder, rid: String, w: int, d: int, doors: Dictionary) -> void:
	var color := color_of(rid)
	var pattern: Array = PRINTS.get(rid, PRINTS.main_room)
	var left := _span(doors, "north", w, false)
	var right := _span(doors, "north", w, true)
	var cx := right.y - 16 if rid == "study" else mini(left.y - 13, left.x + 22)
	v.fill_box(cx-12,19,1,cx+12,43,2,WOOD)
	v.fill_box(cx-11,20,3,cx+11,42,3,CREAM)
	v.fill_box(cx-10,21,3,cx+10,41,3,color.darkened(0.23))
	for row in pattern.size():
		for col in pattern[row].length():
			var dot: String = pattern[row][col]
			if dot == ".":
				continue
			var ink := Color("#FFCD66") if dot == "+" else Color("#F0FEFC")
			var px: int = cx-9+col*2
			v.fill_box(px,38-row*2,4,px+1,39-row*2,4,ink)
	# Bright open sky in the dry rooms, frosted glass in the bathroom.
	var near_wall := _span(doors, "west", d, false)
	var far_wall := _span(doors, "west", d, true)
	if rid == "bedroom":
		Trim._moon(v, d - 23)
	elif rid in ["kitchen", "workshop", "bathroom"]:
		# High glazing clears the cooker hood, mirror and tools along the west wall.
		_high_window(v, near_wall, rid == "bathroom")
	elif rid != "gallery":
		var prefer_far := rid in ["main_room", "study"]
		var span := far_wall if prefer_far and far_wall.y - far_wall.x >= 42 else near_wall
		if span.y - span.x >= 42:
			_window(v, span.y - 22 if prefer_far else span.x + 22, color)
	var shelf := left.x + 24 if rid == "study" else right.y - 22
	if rid != "library" and right.y - right.x >= 38 and absi(shelf - cx) > 32:
		v.fill_box(shelf-18,25,1,shelf+17,26,5,HONEY)
		for offset in [-14,11]:
			v.fill_box(shelf+offset,22,1,shelf+offset+1,24,3,WOOD)
		for i in 5:
			var x := shelf-15+i*4
			var h := 32+(i*3)%5
			var tone: Color = [Trim.DEEP,Trim.PEACH,Trim.INK,Trim.MINT,Trim.GOLD][i]
			v.fill_box(x,27,1,x+2,h,4,tone)
			v.fill_box(x,29,4,x+2,29,4,CREAM)
		v.fill_box(shelf+8,27,1,shelf+13,31,5,Trim.PEACH)
		v.fill_box(shelf+7,31,1,shelf+14,32,5,CREAM)
		for i in 4:
			v.fill_box(shelf+6+2*i,33,2,shelf+9+2*i,35+(i*5)%4,5,LEAF if i%2 else Trim.LEAF)
	var cord_end := 0 if rid in ["kitchen","workshop","bathroom"] else mini(63, near_wall.y)
	for i in range(2, cord_end):
		var h := 48-roundi(5*sin(PI*i/float(cord_end)))
		v.set_voxel(2,h,i,WOOD)
		if i%8 == 3:
			v.fill_box(2,h-2,i,3,h-1,i+1,Color("#FFCB69").srgb_to_linear(), true)
	Trim._vine(v, 3, 3)
	Trim._vine(v, 2, d-3)
	if rid != "library":
		Trim._vine(v, w-3, 2)
	# Planters stay on the outer edge and stop short of both exit sills.
	_planter(v, _span(doors, "south", w, false), d, false)
	if rid == "studio":
		Trim._paint_rail(v, w, 42)
	else:
		_planter(v, _span(doors, "east", d, false), w, true)
	if rid in ["main_room", "bedroom", "library", "gallery"]:
		_planter(v, _span(doors, "east", d, true), w, true, true)


static func _high_window(v: VoxelMeshBuilder, span: Vector2i, frosted: bool) -> void:
	var left := span.x + 3
	var right := span.y - 2
	var middle := (left + right) / 2
	v.fill_box(1,36,left,2,47,right,WOOD)
	v.fill_box(2,37,left+1,2,46,right-1,CREAM)
	v.fill_box(2,38,left+2,2,45,right-2,Color("#A1DDE5") if frosted else Color("#74C6EA"))
	v.fill_box(2,38,middle,2,45,middle+1,CREAM)
	v.fill_box(2,36,left-1,3,37,right+1,HONEY)
	for i in range(left+3,right-7,10):
		for j in 4:
			v.set_voxel(2,39+j,i+j,Color("#D1F3EF"))


static func _window(v: VoxelMeshBuilder, center: int, color: Color) -> void:
	v.fill_box(1,18,center-17,2,42,center+17,WOOD)
	v.fill_box(3,19,center-16,3,41,center+16,CREAM)
	v.fill_box(3,20,center-15,3,40,center+15,Color("#8ED9E7"))
	v.fill_box(3,20,center-15,3,25,center+15,Color("#3FA2BD"))
	v.fill_box(3,25,center-15,3,25,center+15,CREAM)
	v.fill_box(3,32,center+6,3,37,center+11,Trim.GOLD)
	v.fill_box(3,30,center-12,3,31,center-3,Color.WHITE)
	v.fill_box(3,32,center-10,3,33,center-6,Color.WHITE)
	for k in range(-12,12,8):
		for j in 3:
			v.set_voxel(3,22+j,center+k+j,Color("#D1F3EF"))
	v.fill_box(4,19,center-1,4,41,center,CREAM)
	v.fill_box(4,34,center-15,4,34,center+15,CREAM)
	v.fill_box(2,17,center-19,5,18,center+19,HONEY)
	v.fill_box(2,43,center-20,5,44,center+20,HONEY)
	for edge in [-1,1]:
		for y in range(18,43):
			var span := 2+absi(y-27)/3
			v.fill_box(4,y,center+edge*18,5,y,center+edge*(18-span),Trim.GOLD if y == 27 else color)
