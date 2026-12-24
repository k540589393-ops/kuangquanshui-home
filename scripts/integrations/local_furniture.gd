extends RefCounted
## A player-directed action never takes ownership of a studio decision.
const Kitchen:=preload("local_kitchen.gd")
const Controls:=preload("furniture_controls.gd")
const Garden:=preload("garden.gd")
var order:={}
var order_id:=""
var meal:Kitchen
var result_until:=0
var result_label:=[]

const ACTIONS := {
	"bed":["sleep","sleep","睡觉中",30.0],
	"bookshelf":["read","book","翻书中",5.0],
	"lounge_sofa":["lounge_sit","sofa","在沙发上小坐",15.0],
	"reading_sofa":["lounge_sit","sofa","在沙发上小坐",15.0],
	"dining_table":["table_sit","table","在餐桌旁坐下",10.0],
	"window":["window_gaze","window","看窗外",8.0],
	"computer":["computer_mouse","code","浏览电脑",7.0],
	"easel":["paint_inspect","paint","看看画布",6.0],
	"diary":["diary_read","book","翻看日记",6.0],
	"photo_wall":["window_gaze","paint","欣赏照片",6.0],
	"potted_plant":["inspect_low","flower","查看盆栽",5.0],
	"fridge":["inspect_low","fridge","查看食材",5.0],
	"stove":["inspect_low","cook","查看灶台",5.0],
	"kitchen_sink":["inspect_low","wash","查看备餐台",5.0],
	"paint_bench":["inspect_low","paint","试试配色",5.0],
	"tool_wall":["inspect_low","box","挑选工具",5.0],
	"display_case":["inspect_low","fish","端详展品",5.0],
	"souvenir_shelf":["window_gaze","box","看看纪念品",5.0],
	"archive_cabinet":["inspect_low","box","查看档案柜",5.0],
	"storage_box":["inspect_low","box","查看收纳箱",5.0],
	"wardrobe":["inspect_low","dress","挑选衣服",5.0],
	"custom":["inspect_low","box","查看手作",5.0],
}

var target:={}
var action:=[]
var decision:=""
# Local animation only. It never enters a command or starts a model turn.
const DESK := ["computer_mouse","computer_type","computer_observe"]
const DESK_LABELS := ["移动鼠标","敲几下键盘","看屏幕"]
var desk_stage := 0
var deadline:=0
var after:={}

func active()->bool:
	return not target.is_empty()

func caption(actor)->Array:
	if not active():return result_label if Time.get_ticks_msec()<result_until and actor._current_pose=="idle" and not actor._is_walking else []
	if action[0]=="computer_mouse":
		return ["code",DESK_LABELS[desk_stage]]
	if meal!=null:
		var step:=meal.caption(actor._anim_time-actor._counter_started)
		if not step.is_empty():return step
	if action[0]=="sleep":
		var step:Array=actor.bed_motion.caption()
		if not step.is_empty():return step
		if not actor.bed_motion.contact:return []
	if action[0]=="lounge_sit" and not actor.household_contact:return ["sofa","坐下来"]
	return [action[1],action[2]]

func prepare_object(home,cfg:Dictionary)->Dictionary:
	var objects=home.objects
	if not objects.available():return {}
	var uid:String=objects.describe(cfg).get("uid","")
	var f:Dictionary=objects.fixtures().get(uid,{})
	if f.is_empty():return {}
	var change:={}
	if cfg.type=="custom" and not f.get("controls",[]).is_empty():
		change.op=f.controls.front()
	elif cfg.type=="potted_plant":
		var plant:Dictionary=Garden.pot(objects._state.garden,uid,int(Time.get_unix_time_from_system())).plant
		if plant.get("can_water",false):
			change={"op":"water_plant","plant":plant.id,"source":"清水"}
	if change.is_empty():return {}
	change.merge({"uid":uid,"install_id":f.install_id,"rev":objects._state.rev})
	var key:="tap-"+Crypto.new().generate_random_bytes(16).hex_encode()
	if objects.test_order(target.room,target.item,change,key,"inspect_low").is_empty():return {}
	order_id=key
	order=change
	action=["inspect_low","flower" if change.op=="water_plant" else "box",objects.label(change.op),5.]
	return {"facility":order}

func begin(home,place:Dictionary)->void:
	var room=home.room_builder
	var actor=home.character
	var cfg:Dictionary=room.get_item_config(place.item)
	var kind:String=cfg.get("type","")
	if not ACTIONS.has(kind) or not home.spot._free() or not home.spot.valid(place):return
	if room.active_room_id!=place.room or not room._item_nodes.has(place.item):return
	if room.get_item_interact_cell(place.item)!=Vector2i(floori(actor.global_position.x),floori(actor.global_position.z)):return
	target=place
	action=ACTIONS[kind]
	desk_stage=0
	result_until=0
	var extra:={}
	if Kitchen.Session.MODES.has(kind):
		meal=Kitchen.new()
		action=meal.begin(home,target,kind)
		if meal.token!="":extra.cooking=meal.spec
	elif kind in ["custom","potted_plant"]:
		extra=prepare_object(home,cfg)
	if extra.is_empty() and kind in ["wardrobe","paint_bench","tool_wall","storage_box","archive_cabinet","souvenir_shelf","display_case","potted_plant","custom"]:
		extra.facility={"op":"local_reach"}
	decision=home.autonomy.active_decision_id
	deadline=Time.get_ticks_msec()+int((action[3]+3.)*1000)
	actor.attention_kind=""
	actor._has_look_target=action[0] not in ["sleep","lounge_sit"]
	actor._look_target=room.get_item_world_center(place.item)
	if meal!=null and meal.token!="":
		var point:Dictionary=room.get_item_interaction_point(place.item,"use")
		if point.get("ok",false):actor._look_target=point.position
	actor.set_interaction_context(room,place.item,"local_"+action[0],extra)
	actor.set_activity_pose(action[0],"")
	if kind=="bed" and not actor.bed_motion.bound():
		finish(home)
		home.play_dock.receipt("床的位置变了")
		return
	if order.is_empty() and (meal==null or meal.token=="") and kind not in ["bed","bookshelf","lounge_sofa","reading_sofa"]:
		home.fixture_bubble.arrived(place)

func _pose()->String:
	return DESK[desk_stage] if action[0]=="computer_mouse" else action[0]

func owns(actor)->bool:
	return active() and actor._interact_item_id==target.item and actor._interact_mode=="local_"+action[0]

func finish(home,complete:=false)->void:
	var actor=home.character
	var next:Dictionary=after
	var restore_control:=false
	if not order.is_empty():
		var ok:bool=(complete and owns(actor) and actor.facility_contact and actor.facility_op==order.op
			and home.autonomy.recording_allowed and home.spot.valid(target) and home.room_builder.active_room_id==target.room
			and [floori(actor.global_position.x),floori(actor.global_position.z)]==target.cell
			and home.objects.finish(target.room,target.item,order,order_id,action[0]))
		restore_control=not ok and order.op in Controls.LABELS
		if complete:
			result_label=[action[1],("浇好水了" if order.op=="water_plant" else action[2]+"了") if ok else "物件有变化，未完成"]
			result_until=Time.get_ticks_msec()+2300
		order={}
		order_id=""
	if meal!=null:
		var outcome:=meal.close(home,target,complete)
		meal=null
		if not outcome.is_empty():
			result_label=[action[1],outcome.label]
			result_until=Time.get_ticks_msec()+2500
			next=outcome.get("next",{})
			if outcome.get("meal",false):
				var script:=ProjectSettings.globalize_path("res://brain/local_meal.py")
				if FileAccess.file_exists(script):
					OS.create_process("/usr/bin/python3",PackedStringArray(["-B",script]),false)
	if owns(actor) and not actor._is_walking:
		actor._has_look_target=false
		actor.set_interaction_context(null,"")
		if actor._current_pose==_pose():actor.set_activity_pose("idle","")
	if restore_control:Controls.sync(home,home.objects.fixtures())
	target={}
	after={}
	action=[]
	if not next.is_empty() and home.spot.permitted() and home.autonomy.active_decision_id==decision:
		home.spot._offer(next)

func redirect(home,place:Dictionary)->void:
	var actor=home.character
	if not owns(actor) or home.autonomy.active_decision_id!=decision:return
	if place.get("item")==target.item and place.room==target.room and not actor.bed_motion.leaving:
		home.fixture_bubble.arrived(target)
		return
	if meal!=null and meal.token!="":
		home.play_dock.receipt("这一步已取消")
	after=place
	if actor.bed_motion.bound():
		actor.bed_motion.leaving=true
	else:tick(home)

func tick(home)->void:
	if not active():return
	var actor=home.character
	var life=home.autonomy
	if not owns(actor) or life.active_decision_id!=decision or actor._is_walking or not life._active_event_id.is_empty() or life._waiting_for_arrival:
		after={}
		finish(home)
		return
	if life.is_paused:return
	var room=home.room_builder
	if (room.active_room_id!=target.room or not room._item_nodes.has(target.item)
			or room.current_layout.get("layout_version",0)!=target.layout or life.is_silent()
			or home.company.mode!="available" or home.doorstep.active() or home.privacy_veil.active or home._public_view or home.resident_screen.blocked):
		after={}
		finish(home)
		return
	if actor._current_pose==_pose() and after.is_empty() and actor._anim_time-actor._counter_started<action[3] and Time.get_ticks_msec()<deadline:
		if action[0]=="computer_mouse":
			var t:float=actor._anim_time-actor._counter_started
			var stage:=0 if t<2. else (1 if t<5. else 2)
			if stage!=desk_stage:
				desk_stage=stage
				actor.set_activity_pose(_pose(),"")
		return
	if actor.bed_motion.bound():
		actor.bed_motion.leaving=true
		return
	var done:bool=after.is_empty() and actor._current_pose==_pose() and actor._anim_time-actor._counter_started>=action[3]
	finish(home,done)
