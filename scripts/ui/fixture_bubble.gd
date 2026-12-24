extends Control
## A visitor's local actions. No resident orders, private slots, or model messages.
const Icons := preload("bubble_icons.gd")
const Study := preload("../integrations/study_folders.gd")
const Goods := preload("../integrations/soft_goods.gd")
const Still := preload("../integrations/still_life.gd")
var pocket_page:=0
const Controls := preload("../integrations/furniture_controls.gd")
const Garden := preload("../integrations/garden.gd")
const INK := Color("#214859")
const TEAL := Color("#12695f")
const TONES := ["#ffcb81","#86ddff","#ff9fa6","#b3ffcc"]
const NAMES := ["暖杏","海盐","莓粉","薄荷"]
# Interaction follows the item even when it is moved or installed in another room.
const ITEMS := {
	"lounge_sofa":["sofa","客厅沙发","客厅"],
	"reading_sofa":["sofa","阅读沙发","座位"],
	"bookshelf":["book","书架","翻书"],
	"window":["window","窗边","窗台"],
	"potted_plant":["flower","窗台花园","花园"],
	"fridge":["fridge","冰箱","食材"],
	"stove":["cook","灶台","厨房"],
	"kitchen_sink":["wash","水槽","备餐"],
	"dining_table":["table","餐桌","餐垫"],
	"computer":["code","电脑桌","书房"],
	"archive_cabinet":["box","档案柜","项目夹"],
	"souvenir_shelf":["look","纪念品架","陈列"],
	"easel":["paint","画架","画室"],
	"paint_bench":["paint","调色台","画室"],
	"storage_box":["box","储物箱","收纳"],
	"tool_wall":["box","工具台","工坊"],
	"display_case":["fish","展台","展品"],
	"photo_wall":["paint","照片墙","画廊"],
	"bed":["sleep","床头","床头灯"],
	"diary":["book","日记桌","分享页"],
	"wardrobe":["dress","衣柜","衣柜"],
	"linen_rack":["wash","门外用品篮","用品"],
	"custom":["box","手作","详情"],
}
const HELP := {"fridge":"deliver","kitchen_sink":"wash","stove":"split","dining_table":"plate"}
const VERBS := {"deliver":"递菜","wash":"洗","split":"分","plate":"摆"}
var home
var room:=""
var item:={}
var uid:=""
var kind:=""
var title:=""
var detail:=""
var icon:=""
var actions:=[]
var order:={}
var rev:=-1
var tone:=0
var born:=0
var anchor:=Vector3.ZERO
var pin:=Vector2.ZERO
var paper:=StyleBoxFlat.new()
var chip:=StyleBoxFlat.new()
var previous:=Rect2()
var mark:=Rect2()
var light:OmniLight3D
var fitting:Node3D
var original_level:=0.
var page:=0
var last_frame:=-1
var next_tap:=0

func _ready()->void:
	hide()
	size=Vector2(316,114)
	mouse_default_cursor_shape=CURSOR_POINTING_HAND
	paper.bg_color=Color("#fffcf4")
	paper.set_corner_radius_all(17)
	paper.set_border_width_all(2)
	paper.border_color=Color("#56958e")
	paper.shadow_size=5
	paper.shadow_color=Color("#24405940")
	chip.set_corner_radius_all(10)
	RenderingServer.frame_post_draw.connect(_remember)

func _remember()->void:
	previous=get_global_rect() if is_visible_in_tree() else Rect2()
	mark=Rect2(get_global_transform()*pin-Vector2(42,42),Vector2(84,84)) if previous.has_area() else Rect2()

func mask_preview(image:Image)->void:
	var ratio:=Vector2(image.get_size())/get_viewport_rect().size
	for r in [previous,mark]:
		if r.has_area():
			image.fill_rect(Rect2i(r.position*ratio,r.size*ratio).grow(8).intersection(Rect2i(Vector2i.ZERO,image.get_size())),Color("#ebf4ef"))

# A spring-loaded demonstration never writes the physical fitting state.
func _release()->void:
	if is_instance_valid(fitting) and home.character.fitting!=fitting:
		Controls.set_level(fitting,1. if home.objects._state.get("fittings",{}).get(uid,false) else 0.)
	fitting=null

func close()->void:
	_release()
	hide()
	if is_instance_valid(light):
		light.hide()
		light.queue_free()
	light=null
	item={}
	actions=[]
	order={}

func _allowed()->bool:
	return (home.play_dock.visible and home.handplay.allowed() and not home.autonomy.is_silent()
		and home.handplay.state=="closed" and not home._public_view)

func _current()->bool:
	for it in home._house.neighbors.layouts.get(room,{}).get("items",[]):
		if it.id==item.id:return it==item
	return false

func _center(rid:String,cfg:Dictionary)->Vector3:
	var origin:Vector3=home._house.neighbors.origins[rid]-home._house.origin
	var grid:Array=cfg.grid
	var span:Array=cfg.get("footprint",[1,1])
	return origin+Vector3(grid[0]+span[0]*.5,.82,grid[1]+span[1]*.5)

func _focus()->void:
	if home.room_builder.active_room_id!=room or not home.spot._free(false) or not home.play_dock._can_notice():return
	var point:=_center(room,item)
	if home.character.global_position.distance_to(point)>3.1:return
	var pose:="lean" if kind in ["bed","storage_box","dining_table","potted_plant","kitchen_sink","reading_sofa","lounge_sofa"] else "point"
	home.character.notice_touch(pose,point)

func arrived(doc:Dictionary)->void:
	if home==null or not _allowed() or not doc.has("item") or not home.spot.valid(doc):return
	for cfg in home._house.neighbors.layouts[doc.room].items:
		if cfg.id==doc.item:
			if cfg.type in ["custom","wardrobe","paint_bench"]:tap(doc.room,cfg)
			else:present(doc.room,cfg)
			return

func tap(rid:String,cfg:Dictionary)->bool:
	if home==null or not home.play_dock.visible:return false
	home.handplay.dismiss_light()
	if not present(rid,cfg):return false
	# Only reversible previews and a public read-only query run on first touch.
	if visible and not actions.is_empty() and actions[0][0] in ["fit","light","trial","dress"]:
		act(actions[0][0])
	return true

func present(rid:String,cfg:Dictionary,basket:=false)->bool:
	if home==null or not ITEMS.has(cfg.type) or (rid=="bathroom" and not basket):return false
	if not _allowed():return false
	if cfg.type=="linen_rack" and not basket:
		home._open_desk("linen")
		return true
	close()
	room=rid
	item=cfg.duplicate(true)
	kind=cfg.type
	var f:Dictionary=home.objects.describe(item)
	uid=f.get("uid","")
	title=ITEMS[kind][1]
	icon=ITEMS[kind][0]
	if kind=="custom":
		title=str(item.get("name",title)).strip_edges().left(10)
		if f.get("part")=="lamp":icon="lamp"
	tone=0
	page=0
	next_tap=0
	if not basket:_focus()
	_refresh()
	show()
	sync(home)
	return true

func _refresh(result:="")->void:
	actions=[]
	order={}
	born=Time.get_ticks_msec()
	var objects=home.objects
	rev=int(objects._state.get("rev",-1))
	detail="点亮小灯，看看细节"
	if kind in HELP and home.autonomy.kitchen!=null:
		var scene:Dictionary=home.autonomy.kitchen.ledger.snapshot()
		if scene.available:
			match kind:
				"fridge":
					detail="鸡蛋 %d  ·  番茄 %d  ·  冷藏 %d 份"%[scene.stock.get("鸡蛋",0),scene.stock.get("番茄",0),scene.stored.size()]
					actions.append(["supply","补鸡蛋"])
				"kitchen_sink":detail=scene.prep.get("stage","水槽空着，等备餐邀请")
				"stove":detail=scene.pot.get("stage","灶台空着")+"  ·  共享食谱 %d 份"%scene.recipes.size()
				"dining_table":detail="桌上 %d 份  ·  %s"%[scene.plates.size(),"待收拾" if scene.dining.get("dirty",false) else "餐桌整洁"]
			var req:Dictionary=scene.collab.get("request",{})
			if req.get("kind")==HELP[kind] and req.get("until",0)>Time.get_unix_time_from_system():
				order={"op":"prep","action":"help","id":req.id,"rev":int(scene.collab.rev)}
				var verb:String=VERBS[req.kind]
				if req.kind!="deliver":order.value=req.options[0]
				actions=[["help",verb+order.get("value","")]]
				detail="她邀请你帮忙  ·  "+verb+order.get("value","")
	if objects.available():
		match kind:
			"bed":
				detail="床头灯 · "+str(objects._state.bedside.lamps.get(uid,"关"))
				actions.append(["light","试夜灯"])
			"window":
				var sky:Dictionary=home.home_clock.sky
				if not sky.is_empty():
					var outside:Dictionary=objects.Outside.view(objects._state,objects.fixtures(),sky,int(Time.get_unix_time_from_system()))
					detail="%s季 · %s · %s"%[outside.season,outside.weather,"窗边有小鸟" if outside.bird!="" else home.home_clock.time_text]
			"bookshelf":
				var books:Array=objects.browse_book(uid,"",1).get("catalog",[])
				detail="书架上还没有共享读物"
				if not books.is_empty():
					var book:Dictionary=books[page%books.size()]
					detail="%s · %d 页"%[str(book.title).left(10),book.count]
					if books.size()>1:actions.append(["next","换一本"])
			"computer","archive_cabinet":
				var releases:=Study.public_versions(objects._state.folders)
				detail="暂无公开工具"
				if not releases.is_empty():
					var release:Dictionary=releases[page%releases.size()]
					detail="已分享 · "+str(release.title).left(10)
					actions.append(["trial","试用"])
			"tool_wall":
				detail="可以查看手作，制作由她决定"
			"easel":
				detail="查看画作或留下参考素材"
			"display_case":
				var rows:Array=objects.visible_items().filter(func(row):return row.uid==uid)
				detail="展台上还没有展品"
				if not rows.is_empty():
					detail="展品 · "+str(rows[page%rows.size()].name).left(11)
					if rows.size()>1:actions.append(["next","下一件"])
			"potted_plant":
				var g:=Garden.pot(objects._state.garden,uid,int(Time.get_unix_time_from_system()))
				detail="还没有播种" if g.plant.is_empty() else "%s · %s · %s"%[g.plant.seed,g.plant.stage,"缺水" if g.plant.dry else "水分充足"]
				if not g.bottle:actions.append(["water","留水瓶"])
				elif g.seeds.size()<3:actions.append(["seeds","留种子"])
			"linen_rack":
				detail="用品留在门外，由她取用"
				actions=[["towel","放方巾"],["soap","放香皂"]]
			"diary":detail="暂时没有分享页" if objects.shared_page(uid).is_empty() else "有一页公开的日记"
			"photo_wall":detail="已公开 %d 幅作品"%objects.exhibit(uid).get("frames",[]).size()
			"wardrobe":
				detail="自由试搭，保存后才生效"
				actions.append(["dress","试穿"])
			"storage_box","custom":
				var f:Dictionary=objects.fixtures().get(uid,{})
				if f.get("role")=="cabinet" and f.shared:actions.append(["wood","留木料"])
				if f.has("controls"):
					actions.push_front(["fit",{"lamp":"试灯","door":"试柜门","drawer":"试抽屉"}[f.part]])
					detail="台灯已亮" if f.get("lit",false) else ("台灯未亮" if f.part=="lamp" else ("已拉开" if f.opened else "已合上"))
	if kind=="lounge_sofa":actions.append(["tea","添茶"])
	if kind=="paint_bench":
		detail="试色灯  ·  "+NAMES[tone]+"  ·  不改画布"
	if actions.is_empty():actions.append(["light","换色" if kind=="paint_bench" or is_instance_valid(light) else "打光"])
	if (kind in Still.TYPES or kind=="custom") and objects.available() and actions.size()<2:
		if objects.fixtures().get(uid,{}).has("surface"):actions.append(["pocket","摆小物"])
	actions.append(["open",ITEMS[kind][2]])
	if kind!="linen_rack" and room!="bathroom" and item.has("interact_cell") and actions.size()<3 and not home.spot.furniture.active():
		actions.append(["visit","走过去"])
	if result!="":detail=result
	queue_redraw()

func _panel()->void:
	match kind:
		"stove","fridge","dining_table","kitchen_sink":
			home._toggle_kitchen()
			if kind=="kitchen_sink" or not order.is_empty():home.kitchen_panel.show_notice("prep")
			elif kind=="dining_table":home.kitchen_panel.show_notice("offer")
		"lounge_sofa":home._toggle_lounge()
		"easel","paint_bench":home._toggle_art()
		"tool_wall":home._toggle_workshop()
		_:
			if uid!="":home._toggle_workshop(uid)
			else:home._toggle_workshop()

func act(op:String)->void:
	if not visible:return
	home.company.sync_mode()
	if not _allowed() or not _current() or Time.get_ticks_msec()-born>9000:
		close()
		return
	if not actions.any(func(row):return row[0]==op) or Time.get_ticks_msec()<next_tap:return
	next_tap=Time.get_ticks_msec()+240
	_release()
	var objects=home.objects
	var ok:=false
	var msg:=""
	match op:
		"pocket","pocket_next","pocket_do","pocket_pack":
			if not objects.available() or objects._state.rev!=rev:
				_refresh("桌面有变化，请重新选")
				return
			if op=="pocket":pocket_page=0
			if op=="pocket_next":pocket_page=(pocket_page+1)%Still.NAMES.size()
			if op in ["pocket_do","pocket_pack"]:
				var selected:Dictionary=order.duplicate(true)
				if op=="pocket_pack":selected.op="pack_keepsake"
				if not objects.guest_keepsake(uid,rev,selected):
					_refresh("正在使用或位置有变")
					return
			_pocket()
			return
		"visit":
			var cfg:=item
			close()
			home.spot.by_fixture(room,cfg)
			return
		"open","dress":
			if op=="dress":home._toggle_appearance(true)
			else:_panel()
			close()
			return
		"fit":
			if not objects.available() or objects._state.rev!=rev or not home.character.facility_op.is_empty():
				_refresh("正在使用或状态有变")
				return
			var f:Dictionary=objects.fixtures().get(uid,{})
			if f.has("controls"):
				for base in Goods._nodes(home,f):
					var node=base.get_node_or_null("Fitting") if base else null
					if node and node.is_visible_in_tree() and node.get_meta("uid")==uid and home.character.fitting!=node:
						fitting=node
						original_level=1. if f.get("opened",f.get("lit",false)) else 0.
						ok=true
						break
			msg="试开合 · 随即复位" if f.get("part")!="lamp" else "试灯 · 随即复位"
		"next":
			page+=1
			_refresh()
			return
		"trial":
			if objects.available() and objects._state.rev==rev:
				var versions:=Study.public_versions(objects._state.folders)
				if not versions.is_empty():
					# The same fixed, read-only filter as the desk. No code execution.
					msg=Study.run(versions[page%versions.size()],objects.visible_items(),"").replace("\n"," · ").left(15)
					ok=true
			if not ok:
				_refresh("公开版本有变，请重新选择")
				return
		"light":
			if is_instance_valid(light):tone=(tone+1)%TONES.size()
			else:
				light=OmniLight3D.new()
				light.omni_range=2.6
				light.shadow_enabled=false
				home.add_child(light)
			light.light_color=Color(TONES[tone])
			ok=true
			msg=NAMES[tone]+("试色 · 不改画布" if kind=="paint_bench" else "试光 · 收起后恢复")
		"tea":
			home.play_dock.choose(2)
			close()
			return
		"supply","help":
			if home.autonomy.kitchen!=null and home._can_view_need_panel(true):
				var ledger=home.autonomy.kitchen.ledger
				var step:String=HELP[kind]
				var scene:Dictionary=ledger.snapshot()
				var slot:=0
				if op=="help" and step=="plate" and scene.plates.size()==2 and scene.plates[1].id==scene.collab.get("request",{}).get("dish"):slot=1
				if op=="supply" or not order.is_empty():
					ok=ledger.supply({"op":"supply","items":{"鸡蛋":1}} if op=="supply" else order).get("ok",false)
				if ok and op=="help":VoxelFurnitureLibrary.Amenities.play_collab(home.room_builder,home._house.neighbors,step,slot)
				msg="已补一枚鸡蛋" if op=="supply" else "你帮忙完成了"+VERBS[step]+order.get("value","")
		"water","seeds":
			var gift:="蓄水瓶" if op=="water" else "矢车菊"
			ok=objects.leave_garden(uid,rev,gift)
			msg="已留下"+gift
		"soap","towel":
			var gift:="薄荷方巾" if op=="towel" else "柑橘皂"
			ok=objects.leave_supply(uid,rev,gift)
			msg="门外已放好"+gift
		"wood":
			ok=objects.available() and rev==objects._state.rev and objects.guest(uid,"offer","木料","一小块木料")
			msg="已把木料放进共享格"
		_:return
	_refresh(msg if ok else "已放满或状态有变，本次未提交")
	# A synchronous ledger write or a slow frame may outlast the initial guard.
	next_tap=Time.get_ticks_msec()+240

func sync(main)->void:
	home=main
	if not visible:return
	var age:=Time.get_ticks_msec()-born
	if age>9000 or not _allowed() or not _current():
		close()
		return
	anchor=_center(room,item)
	if kind=="linen_rack":
		var holder=home._house.get_node_or_null("DoorBaskets")
		var found:=false
		if holder:
			for basket in holder.get_children():
				if basket.get_meta("rack","")==uid and basket.is_visible_in_tree():
					anchor=basket.global_position+Vector3.UP*.4
					found=true
					break
		if not found:
			close()
			return
	if home._camera.is_position_behind(anchor):
		close()
		return
	var point:Vector2=home._camera.unproject_position(anchor)
	var screen:=get_viewport_rect().size
	if not Rect2(Vector2.ZERO,screen).has_point(point):
		close()
		return
	if is_instance_valid(fitting):
		if age>1480 or home.objects._state.rev!=rev or not home.character.facility_op.is_empty():
			_release()
		else:
			var u:=smoothstep(0.,440.,age)*(1.-smoothstep(875.,1450.,age))
			Controls.set_level(fitting,lerpf(original_level,1.-original_level,u))
	if is_instance_valid(light):
		light.global_position=anchor+Vector3.UP*.56+home._camera.global_basis.z*.72
		light.light_energy=(.65 if kind=="bed" else 2.4)*smoothstep(0,180,age)
	var edge:float=home.life_sidebar.get_global_rect().position.x-12
	var bottom:float=home.play_dock.position.y-14
	if home.home_clock.visible:bottom=minf(bottom,home.home_clock.position.y-8)
	scale=Vector2.ONE*minf(home.life_sidebar.scale.x,minf((edge-16)/size.x,(bottom-14)/size.y))
	var extent:=size*scale
	var x:=clampf(point.x-extent.x*.5,10,maxf(10,edge-extent.x))
	var y:=point.y-extent.y-52
	if y<24:y=point.y+46
	# Keep the monitor and hands visible. Use the side away from the
	# character when space permits, including after orbiting the camera.
	if kind=="computer" and home.spot.furniture.active() and home.character._interact_item_id==item.id:
		var camera:Camera3D=home._camera
		var gap:=maxf(54.,point.distance_to(camera.unproject_position(anchor+camera.global_basis.x*.84)))
		var left:=point.x-gap-extent.x
		var right:=point.x+gap
		var prefer_right:=camera.unproject_position(home.character.global_position).x<=point.x
		if right+extent.x<=edge and (prefer_right or left<10):x=right
		elif left>=10:x=left
		else:x=10. if point.x>edge*.5 else maxf(10,edge-extent.x)
		y=point.y-extent.y*.5
	position=Vector2(x,clampf(y,12,maxf(12,bottom-extent.y))).round()
	if home.spot_card.visible and home.spot_card.get_global_rect().intersects(get_global_rect()):
		position.x=maxf(8,home.spot_card.position.x-extent.x-10)
	var next_pin:=get_global_transform().affine_inverse()*point
	var frame:=int(age/250.)
	if age<1100 or frame!=last_frame or next_pin!=pin:
		last_frame=frame
		pin=next_pin
		queue_redraw()

func _button(i:int)->Rect2:
	var w:=(size.x-20)/actions.size()
	return Rect2(12+i*w,66,w-4,37)

func activate(point:Vector2)->bool:
	if not is_visible_in_tree() or not get_global_rect().has_point(point):return false
	var p:=get_global_transform().affine_inverse()*point
	if p.x>size.x-42 and p.y<46:close()
	else:
		for i in actions.size():
			if _button(i).has_point(p):
				act(actions[i][0])
				break
	return true

func _gui_input(event:InputEvent)->void:
	if event is InputEventMouseButton and event.button_index==MOUSE_BUTTON_LEFT and event.pressed:
		if not event.double_click:activate(event.global_position)
		accept_event()

func _draw()->void:
	var t:=float(Time.get_ticks_msec()-born)/1000.
	var font:Font=home.play_dock.font
	var r:=Rect2(Vector2.ZERO,size)
	if not r.has_point(pin):
		var start:=Vector2(clampf(pin.x,14,size.x-14),clampf(pin.y,10,size.y-10))
		draw_line(start,pin,Color("#fdf7d6"),3,true)
		draw_circle(pin,6,TEAL)
		draw_circle(pin,3,Color("#ffe597"))
		if t<1.:draw_arc(pin,9+23*t,0,TAU,40,Color(TEAL,1.-t),3,true)
	draw_style_box(paper,r)
	draw_circle(Vector2(33,32),22,Color(TONES[tone],.48))
	Icons.draw(self,icon,Vector2(17,16-4*sin(minf(1.,t)*TAU)),2.,int(t*4)%2)
	draw_string(font,Vector2(63,28),title,HORIZONTAL_ALIGNMENT_LEFT,208,18,TEAL)
	draw_string(font,Vector2(63,51),detail,HORIZONTAL_ALIGNMENT_LEFT,244,15,INK)
	draw_string(font,Vector2(283,31),"×",HORIZONTAL_ALIGNMENT_LEFT,26,23,TEAL)
	for i in actions.size():
		var rect:=_button(i)
		chip.bg_color=TEAL if i==0 else Color("#e2f1ec")
		draw_style_box(chip,rect)
		draw_string(font,rect.position+Vector2(0,25),actions[i][1],HORIZONTAL_ALIGNMENT_CENTER,rect.size.x,17,Color.WHITE if i==0 else TEAL)



func _pocket()->void:
	var objects=home.objects
	var places:Dictionary=objects.fixtures()
	var data=objects._state.get("keepsakes",{})
	if not Still.valid(data) or not places.get(uid,{}).has("surface"):
		close()
		return
	rev=int(objects._state.rev)
	born=Time.get_ticks_msec()
	var id:String=Still.NAMES.keys()[pocket_page]
	var row:Dictionary=data.get(Still.PLAYER+id,Still.start(id))
	var slots:Array=Still.view(objects._state,places).free[uid]
	title="我的"+Still.NAMES[id]
	icon=Still.ICONS[id]
	detail=Still.label(id,int(row.level))
	order={"object_id":id}
	actions=[["pocket_next","下一件"]]
	if row.at==uid:
		order.op="use_keepsake"
		if id!="tin" or row.level>0:actions.push_front(["pocket_do",Still.action(id,int(row.level))])
		actions.append(["pocket_pack","收起来"])
	elif row.at=="":
		if slots.is_empty():detail+=" · 桌面已满"
		else:
			order.op="place_keepsake"
			order.slot=slots[0]
			actions.push_front(["pocket_do","摆在这里"])
	elif places.get(row.at,{}).has("surface"):
		detail+=" · 在"+str(places[row.at].name).left(8)
	else:
		actions.append(["pocket_pack","找回"])
	queue_redraw()
