extends RefCounted

const Garden := preload("garden.gd")
const DAYS := {"01-01":"元旦","03-12":"植树节","05-01":"劳动节","06-01":"儿童节",
	"10-01":"国庆节","12-24":"平安夜","12-25":"圣诞节","12-31":"跨年夜"}
const LABELS := {"watch_bird":"在窗边看小鸟"}
const LEAVES := {"春":"#f3afa9","夏":"#5ab797","秋":"#dc8c4d","冬":"#b2d4e6"}


# One local landscape per civil day. No timer, network or catch-up queue.
static func forecast(t:Dictionary) -> Dictionary:
	var day := "%04d-%02d-%02d" % [t.get("year",2000),t.month,t.day]
	var season:String = ["冬","春","夏","秋"][int(t.month%12/3.0)]
	var weather:String = ["晴","晴","云","雪" if season=="冬" else "雨"][day.hash()%4]
	return {"day":day,"season":season,"weather":weather,"hour":int(t.hour),"holiday":DAYS.get(day.right(5),"")}


static func view(s:Dictionary,places:Dictionary,w:Dictionary,now:int) -> Dictionary:
	var out := {"date":w.day,"season":w.season,"weather":w.weather,"holiday":w.get("holiday",""),"bird":""}
	if w.hour<7 or w.hour>=18 or w.weather in ["雨","雪"]: return out
	var last:Dictionary=s.get("bird",{})
	if last.get("date","")>=w.day or now-int(last.get("at",0))<72000: return out
	for uid in s.garden.pots:
		if places.get(uid,{}).get("role")!="planter": continue
		var moved:Dictionary=s.get("small_tools",{}).get("pot",{})
		if moved.get("home")==uid and moved.get("at")!=uid: continue
		var plant:=Garden.state(s.garden.pots[uid],now)
		if plant.dry or plant.age<10800: continue
		var chance:=2 if plant.stage=="开花" or s.garden.supply.get(uid,{}).has("蓄水瓶") else 1
		if (w.day+plant.id).hash()%3>=chance: continue
		for f in places.values():
			if f.role=="sill":
				out.bird=w.day
				return out
	return out


static func change(home,s:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	if f.role!="sill": return false
	var now:=int(Time.get_unix_time_from_system())
	var bird:String=view(s,home.objects.fixtures(),home.home_clock.current_sky(),now).bird
	if bird.is_empty() or bird!=o.get("token"): return false
	s.bird={"date":bird,"at":now}
	return true


static func street(w:Dictionary,night:bool,bird:bool) -> Node3D:
	var v:=VoxelMeshBuilder.new(.05)
	var snow:bool=w.weather=="雪"
	var roof:=Color("#f7f5ef" if snow else "#c95f48")
	var leaf:=Color(LEAVES[w.season])
	var light:=Color("#ffc565" if night else "#659aaa")
	var shade:=.55 if night else .0
	for x in [5,12,23]:
		var y:=22 if x==12 else 20
		v.fill_box(x,17,0,x+5,y,0,Color("#ffe2af").darkened(shade).srgb_to_linear(),true)
		v.fill_box(x-1,y+1,0,x+6,y+1,0,roof.darkened(shade).srgb_to_linear(),true)
		v.fill_box(x+1,y+2,0,x+4,y+2,0,roof.darkened(shade).srgb_to_linear(),true)
		for i in [1,4]: v.fill_box(x+i,19,0,x+i,20,0,light.srgb_to_linear(),true)
	v.fill_box(32,17,0,32,24,0,Color("#725852").srgb_to_linear(),true)
	for y in range(21,28):
		var r:=3-absi(24-y)/2
		v.fill_box(32-r,y,0,32+r,y,0,leaf.darkened(shade).srgb_to_linear(),true)
	if not w.get("holiday","").is_empty():
		# A little paper garland. It never counts as a gift or a celebration.
		for x in range(6,35):
			var y:=38+roundi(pow((x-20)/9.0,2))
			v.set_voxel(x,y,0,Color("#d89a53").srgb_to_linear(),true)
			if x%4==0:
				var color:String=["#ff946e","#ffe7a0","#78cab8"][int(x/4.0)%3]
				v.fill_box(x,y-2,0,x+1,y-1,0,Color(color).srgb_to_linear(),true)
	if bird:
		v.fill_box(24,28,0,28,30,0,Color("#455683").srgb_to_linear(),true)
		v.fill_box(24,30,0,26,32,0,Color("#34436b").srgb_to_linear(),true)
		v.fill_box(24,28,0,26,29,0,Color("#fff2cf").srgb_to_linear(),true)
		v.set_voxel(25,31,0,Color.WHITE,true)
		v.set_voxel(23,30,0,Color.ORANGE,true)
		v.set_voxel(29,31,0,Color("#34436b").srgb_to_linear(),true)
	var node:=v.build_mesh_node("Street")
	node.scale.z=.08
	node.position.z=.051
	var drift:=preload("res://scripts/voxel/window_drift.gd").new()
	drift.configure(w,night)
	if drift.kind.is_empty(): drift.free()
	else: node.add_child(drift)
	return node


static func sync(home,s:Dictionary,places:Dictionary) -> void:
	var w:Dictionary=home.home_clock.sky
	if w.is_empty(): return
	var current:=view(s,places,w,int(Time.get_unix_time_from_system()))
	var stamp:String=w.day+current.bird+str(home._evening)+home._visual_style
	for f in places.values():
		if f.role!="sill" or f.item_id!="window": continue
		var wrapper:Node3D
		if f.room_id==home.room_builder.active_room_id:
			wrapper=home.room_builder._item_nodes.get(f.item_id)
			if wrapper: wrapper=wrapper.get_node_or_null("MeshPivot")
		else:
			wrapper=home._house.neighbors.get_node_or_null("View_"+f.room_id+"/Item_window")
		if not wrapper or not wrapper.get_child_count(): continue
		var base:=wrapper.get_child(0)
		var old:=base.get_node_or_null("Street")
		if old and old.get_meta("stamp")==stamp: continue
		if old:
			base.remove_child(old)
			old.queue_free()
		var scene:=street(w,home._evening,current.bird!="")
		if home._visual_style!="upgraded": scene.position.z=.201
		scene.set_meta("stamp",stamp)
		base.add_child(scene)
