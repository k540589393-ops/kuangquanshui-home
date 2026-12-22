extends RefCounted

const Finish := preload("res://scripts/voxel/furniture_finish.gd")

## Local furniture coordinates. Each cell is 5 cm, with +Z toward the foot
## of the bed and +X facing out from the gallery wall.
const CELL := 0.05
const NUT := Color("#93563D")
const OAK := Color("#C68151")
const HONEY := Color("#ECB87A")
const MILK := Color("#FFF5DF")
const PEARL := Color("#D3E6E1")
const MELON := Color("#F58970")
const SUN := Color("#FFC650")
const MINT := Color("#91D3C0")
const TEAL := Color("#368789")
const SEA := Color("#22618E")
const SKY := Color("#5AAEE7")
const INK := Color("#183D65")

const THREAD := {
	"n": INK, "b": SEA, "s": SKY, "w": MILK, "p": MELON, "y": SUN,
	"g": TEAL, "m": MINT, "o": OAK, "t": Color("#A8E1F2"),
}
const WHALE := [
	"........w....w..........",
	".......www..www.........",
	"..........ww............",
	"..........ww............",
	"......bbbbbbbbb....bb..b",
	"....bbsssssssssbb..bsbbs",
	"...bsstttssssssssb..bssb",
	"..bsstsssssssssssb...bb.",
	"..bsssssssssssssssbbbb..",
	"..bssnnsssssssssssssb...",
	"..bssnnssssbbssssssb....",
	"..bsssssppssbbswwbb.....",
	"...bwwwwwwwwssbwb.......",
	"....bbwwwwwwbbwb........",
	"......bbbbbbbbb.........",
]


static func bed(state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(CELL)
	var sleeping := bool(state.get("active", false))
	# Recessed plinth, two drawers at the foot and a slatted privacy screen.
	vb.fill_box(4, 0, 4, 35, 2, 55, NUT)
	vb.fill_box(2, 3, 2, 37, 7, 57, OAK)
	vb.fill_box(2, 7, 2, 37, 7, 57, HONEY)
	for x in [4, 21]:
		vb.fill_box(x, 3, 58, x + 14, 6, 58, HONEY)
		vb.fill_box(x + 5, 5, 59, x + 9, 5, 59, NUT)
	vb.fill_box(1, 0, 1, 38, 19, 4, OAK)
	vb.fill_box(3, 14, 5, 36, 18, 5, MINT)
	for x in range(1, 38, 4):
		vb.fill_box(x, 20, 1, x + 1, 33, 2, OAK)
		vb.fill_box(x, 20, 3, x, 33, 3, HONEY)
	vb.fill_box(0, 33, 0, 39, 34, 4, NUT)
	vb.fill_box(0, 35, 0, 39, 35, 4, HONEY)
	vb.fill_box(1, 19, 1, 38, 19, 5, HONEY)
	# Lights are part of the screen, not independent room objects.
	for x in [5, 12, 19, 26, 33]:
		var y := 28 if x in [5, 33] else (26 if x == 19 else 30)
		vb.fill_box(x, y + 1, 4, x, 32, 4, NUT)
		vb.fill_box(x - 1, y - 1, 4, x + 1, y, 5, SUN)
		vb.fill_box(x, y - 2, 4, x, y + 1, 5, SUN)
		vb.fill_box(x, y - 1, 5, x, y, 5, MILK.srgb_to_linear() if sleeping else MILK, sleeping)

	# Keep the mattress and quilt top at 0.6 m and 0.8 m respectively.
	vb.fill_box(3, 8, 6, 36, 11, 56, MILK)
	vb.fill_box(3, 9, 6, 36, 9, 56, PEARL)
	for x in [5, 21]:
		var cloth := MILK if x == 5 else Color("#FFB99C")
		vb.fill_box(x, 12, 7, x + 13, 14, 15, PEARL if x == 5 else MELON)
		vb.fill_box(x + 1, 15, 8, x + 12, 16, 14, cloth)
		vb.fill_box(x + 2, 17, 9, x + 11, 17, 13, cloth)
	vb.fill_box(3, 12, 18, 36, 14, 55, TEAL)
	vb.fill_box(4, 15, 18, 35, 15, 54, Color("#68CACA"))
	vb.fill_box(3, 13, 18, 36, 15, 21, PEARL)
	vb.fill_box(4, 16, 18, 35, 16, 20, MILK)
	for row in WHALE.size():
		for col in WHALE[row].length():
			var symbol: String = WHALE[row][col]
			if symbol != ".":
				vb.set_voxel(8 + col, 15, 26 + row, THREAD[symbol])
	for p in [Vector2i(9, 26), Vector2i(29, 25), Vector2i(8, 40), Vector2i(30, 42)]:
		vb.fill_box(p.x - 1, 15, p.y, p.x + 1, 15, p.y, MILK)
		vb.fill_box(p.x, 15, p.y - 1, p.x, 15, p.y + 1, MILK)
		vb.set_voxel(p.x, 15, p.y, SUN)
	# Folded throw and tassels.
	vb.fill_box(3, 14, 47, 36, 16, 53, SUN)
	for z in [48, 52]:
		vb.fill_box(3, 16, z, 36, 16, z, MILK)
	for x in range(4, 36, 3):
		vb.set_voxel(x, 16, 54, SUN)
		vb.fill_box(x, 13, 55, x, 15, 55, HONEY)
	for z in [24, 32]:
		vb.fill_box(38, 0, z, 39, 0, z + 5, SEA)
		vb.fill_box(38, 1, z, 39, 1, z + 2, SKY)
	return Finish.new(style).mesh(vb, "Bed")


static func diary(state: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(CELL)
	var active := bool(state.get("active", false))
	for x in [3, 15]:
		for z in [3, 15]:
			vb.fill_box(x, 0, z, x + 1, 3, z + 1, NUT)
	vb.fill_box(2, 3, 2, 17, 11, 16, TEAL)
	for y in [4, 8]:
		vb.fill_box(3, y, 17, 16, y + 2, 17, MINT)
		vb.fill_box(8, y + 1, 18, 11, y + 1, 18, SUN)
	vb.fill_box(1, 12, 1, 18, 13, 18, HONEY)
	# Open pages centred on the hand target (0.5, 0.78, 0.5).
	vb.fill_box(3, 14, 8, 16, 14, 16, SEA)
	for x in [4, 10]:
		vb.fill_box(x, 15, 9, x + 5, 15, 15, MILK.srgb_to_linear() if active else MILK, active)
		for z in [10, 12]:
			vb.fill_box(x + 1, 15, z, x + 4, 15, z, PEARL)
	vb.fill_box(9, 15, 12, 9, 15, 17, MELON)
	# Mushroom lamp at the back of the writing surface.
	vb.fill_box(12, 14, 3, 16, 14, 6, OAK)
	vb.fill_box(13, 15, 4, 15, 20, 5, MILK)
	vb.fill_box(11, 20, 2, 17, 20, 7, Color("#FFEAB1").srgb_to_linear() if active else SUN, active)
	vb.fill_box(10, 21, 1, 18, 22, 8, MELON)
	vb.fill_box(11, 23, 2, 17, 24, 7, MELON)
	vb.fill_box(12, 25, 3, 16, 25, 6, MELON)
	vb.fill_box(12, 23, 7, 13, 24, 7, MILK)
	vb.fill_box(16, 21, 8, 17, 22, 8, MILK)
	return Finish.new(style).mesh(vb, "Diary")


# Frame positions use the top left as seen from +X. A one-cell mat
# separates the print from its wood border.
static func _print(vb: VoxelMeshBuilder, z: int, y: int, rows: Array, rim: Color) -> void:
	var w: int = rows[0].length()
	var h := rows.size()
	vb.fill_box(0, y - h - 1, z - w - 1, 2, y + 2, z + 2, rim)
	vb.fill_box(2, y - h, z - w, 2, y + 1, z + 1, MILK)
	for row in h:
		for col in w:
			vb.set_voxel(2, y - row, z - col, THREAD[rows[row][col]])


static func gallery(item_data: Dictionary, style: Dictionary = {}) -> Node3D:
	var vb := VoxelMeshBuilder.new(CELL)
	# The pathfinder treats this wall tile as walkable. Even the floating
	# drawers, foliage and shelf stay within 0.20 m of the wall.
	vb.fill_box(0, 8, 4, 2, 13, 55, OAK)
	for z in [5, 22, 39]:
		vb.fill_box(3, 9, z, 3, 12, z + 15, MILK)
		vb.fill_box(3, 11, z + 6, 3, 11, z + 9, NUT)
	vb.fill_box(0, 14, 3, 3, 14, 56, HONEY)
	vb.fill_box(0, 15, 50, 3, 18, 54, MELON)
	vb.fill_box(1, 19, 49, 3, 21, 55, TEAL)
	vb.fill_box(1, 22, 51, 3, 24, 53, MINT)
	vb.fill_box(2, 17, 48, 3, 20, 48, TEAL)
	vb.fill_box(0, 15, 6, 3, 15, 13, SKY)
	vb.fill_box(0, 16, 7, 3, 16, 14, SUN)
	var prints:=VoxelMeshBuilder.new(CELL)
	var count := clampi(int(item_data.get("photo_count", 4)), 0, 4)
	if count >= 1:
		_print(prints, 38, 37, [
			"ttttttttttttttttt",
			"ttwwtttttttttyytt",
			"twwwwtttnttttyytt",
			"tttttttnnnttttttt",
			"ttttttnnynntttttt",
			"ttttttnnnnntttttt",
			"tttttttpppttttttt",
			"tttttttwwwttttttt",
			"tmmmmttpppttttttt",
			"mmgggggwwwgtttttt",
			"ggggggggggggmmmmm",
			"bbbbbbbbgggggggbb",
			"sswwwssssssssssss",
			"ssssssssssswwwsss",
		], NUT)
	if count >= 2:
		_print(prints, 15, 41, [
			"tttttyytt", "tttttyytt", "ttwtttttt", "tswwttwtt",
			"ssbswwwst", "sbbssssss", "bbbbbssbb",
		], HONEY)
	if count >= 3:
		_print(prints, 55, 37, [
			"mmmmmmmmmm", "mommwmmwom", "moowwwwoom", "mppppppppm",
			"mppppppppm", "mpnwwwwnpm", "mpwwwowwpm", "mmwwwwwwmm",
		], OAK)
	if count >= 4:
		_print(prints, 16, 28, [
			"ttttptttttt", "tttwptttttt", "ttwwppttttt", "twwwppptttt",
			"wwwwppppttt", "ttttptttttt", "tooooooooot", "ssbbbbbbbss",
		], TEAL)
	# Entryway below the photographs. This is a permanent enamel envelope
	# emblem, never a public indicator of mail, its sender or reading status.
	vb.fill_box(0,15,19,3,22,35,Color("#ab4b43"))
	vb.fill_box(3,16,20,3,21,34,MELON)
	vb.fill_box(0,23,18,3,23,36,Color("#d15248"))
	vb.fill_box(3,21,22,3,21,32,INK)
	vb.fill_box(3,16,24,3,19,30,MILK)
	for i in 4:
		vb.set_voxel(3,19-i,24+i,HONEY)
		vb.set_voxel(3,19-i,30-i,HONEY)
	vb.set_voxel(3,17,32,SUN)
	# Brass key and a ribbed porch light alongside the little print.
	vb.fill_box(0,23,41,2,24,46,NUT)
	vb.fill_box(2,20,43,2,23,45,SUN)
	vb.set_voxel(2,21,44,INK)
	vb.fill_box(2,17,44,2,19,44,HONEY)
	vb.set_voxel(2,17,45,SUN)
	vb.fill_box(0,47,25,2,48,31,NUT)
	vb.fill_box(1,41,26,3,46,30,Color("#ffe5a0"))
	vb.fill_box(1,40,26,3,40,30,TEAL)
	for z in [26,30]:
		vb.fill_box(3,41,z,3,46,z,HONEY)
	# A low slatted shoe rack with two pairs of slippers facing the hall.
	vb.fill_box(0,1,6,3,1,51,OAK)
	for z in [6,26,51]:
		vb.fill_box(0,2,z,3,7,z,NUT)
	for z in [11,17,32,38]:
		vb.fill_box(0,2,z,3,2,z+3,MILK)
		vb.fill_box(1,3,z,3,4,z+3,SKY if z<25 else MINT)
		vb.fill_box(3,3,z+1,3,3,z+2,TEAL)
	var wall:=Finish.new(style).mesh(vb, "PhotoWall")
	if count>0: wall.add_child(Finish.new(style).mesh(prints,"HousePhotos"))
	return wall
