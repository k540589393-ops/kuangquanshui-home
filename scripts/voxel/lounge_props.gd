extends RefCounted

const MILK := Color("#fff3d8")
const JADE := Color("#4ebdb7")
const OAK := Color("#b97857")
const HONEY := Color("#eca854")


static func cup(guest: bool, water := false) -> Node3D:
	var v := VoxelMeshBuilder.new(0.022)
	var glaze := Color("#f58e71") if guest else JADE
	v.fill_box(-2,0,-2,2,0,2,glaze.darkened(0.22))
	v.fill_box(-3,1,-2,3,5,2,glaze)
	v.fill_box(-2,1,-3,2,5,3,glaze)
	v.fill_box(-3,5,-2,3,5,2,MILK)
	v.fill_box(-2,5,-3,2,5,3,MILK)
	v.fill_box(-2,5,-2,2,5,2,Color("#92ddff") if water else Color("#b7632e"))
	v.fill_box(-1,5,1,0,5,1,MILK if water else HONEY)
	v.fill_box(4,1,0,5,4,0,MILK)
	v.clear_box(4,2,0,4,3,0)
	v.set_voxel(-1,3,3,MILK)
	v.set_voxel(-2,2,3,MILK)
	return v.build_mesh_node("CoralCup" if guest else "JadeCup")


func sync(room: RoomBuilder, neighbors: Node, view: Dictionary, holding_cup: bool) -> void:
	var wrapper: Node3D
	for id in room.get_all_item_ids():
		if room.get_item_config(id).get("type") == "lounge_sofa":
			wrapper = room._item_nodes[id]
			break
	if wrapper == null and neighbors != null:
		for rid in neighbors.layouts:
			wrapper = neighbors.get_node_or_null("View_"+str(rid)+"/Item_lounge_sofa")
			if wrapper != null:
				break
	if wrapper == null:
		return
	var tray := wrapper.get_node_or_null("TeaTray")
	if tray == null:
		tray = _make_tray()
		wrapper.add_child(tray)
	tray.get_node("JadeCup").visible = view.resident_tea and not holding_cup
	tray.get_node("CoralCup").visible = view.guest_tea
	tray.get_node("GuestThrow").visible = view.guest_seated


func _make_tray() -> Node3D:
	var tray := Node3D.new()
	tray.name = "TeaTray"
	var v := VoxelMeshBuilder.new(0.03125)
	v.fill_box(-10,18,-1,9,18,11,OAK)
	v.fill_box(-9,19,0,8,19,10,Color("#eab988"))
	for x in [-10,9]:
		v.fill_box(x,19,-1,x,20,11,OAK)
	for x in [-5,4]:
		v.fill_box(x-3,20,2,x+2,20,8,MILK)
	tray.add_child(v.build_mesh_node("Oak"))
	for guest in [false,true]:
		var mug := cup(guest)
		mug.position = Vector3(0.125 if guest else -0.15625,0.65625,0.17)
		tray.add_child(mug)
	v.clear()
	for i in range(22,39):
		var tint := MILK if i%7 < 2 else JADE
		v.fill_box(i,18,5,i,18,14,tint)
		v.fill_box(i,10,15,i,18,15,tint)
		if i%2 == 0:
			v.fill_box(i,8,15,i,9,15,HONEY)
	tray.add_child(v.build_mesh_node("GuestThrow"))
	return tray
