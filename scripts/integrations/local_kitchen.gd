extends RefCounted

# One kitchen reservation per physical use. Local clicks don't create studio turns.
const Session:=preload("kitchen_session.gd")
const ERRORS:={
	"table_full":"餐桌已满","no_food":"没有现成的饭，点灶台做一份吧",
	"no_stock":"食材不够，可以补货了","prep_occupied":"食材已取好，可以洗菜或做饭",
	"washed":"已经洗好了，点灶台就能做饭","dish_missing":"这份饭已经不在了",
	"dish_offered":"这份餐食已递出","kitchen_busy":"厨房正在使用中",
	"request":"正在等你帮忙备餐","avoided_ingredient":"含避用食材",
	"unreachable":"没有碰到家具，这一步没完成","write_failed":"厨房记录有变，未确认完成",
}
var token:=""
var spec:={}
var dish:=""
var kind:=""
var ledger
var started:=""

static func edible(view:Dictionary,plates:Array,id:="")->Dictionary:
	for plate in plates:
		if id!="" and plate.id!=id:continue
		if view.dining.get("offer",{}).get("id")==plate.id:continue
		if plate.get("side","") in view.avoid or plate.ingredients.any(func(food):return food in view.avoid):continue
		return plate
	return {}

# Fetch the exact stored plate, even if the fridge and dining table are moved apart.
static func route(home,table:Dictionary)->Dictionary:
	if not home.spot.valid(table) or not home.autonomy.kitchen.available():return table
	var view:Dictionary=home.autonomy.kitchen.ledger.context()
	if not view.available or view.plates.size()>=2 or not edible(view,view.plates).is_empty():return table
	var plate:=edible(view,view.stored)
	var need:String="fridge" if not plate.is_empty() else "stove"
	if need=="stove" and (not view.collab.get("request",{}).is_empty() or not view.dining.get("offer",{}).is_empty()):return table
	var layouts:Dictionary=home._house.neighbors.layouts
	for rid in [table.room]+layouts.keys():
		if rid=="bathroom":continue
		for cfg in layouts[rid].items:
			if cfg.type!=need or not cfg.has("interact_cell"):continue
			var stop:Dictionary=home.spot.fixture_target(rid,cfg)
			if not home.spot.valid(stop):continue
			stop.table=table.duplicate(true)
			if need=="fridge":
				stop.dish_id=plate.id
				stop.table.dish_id=plate.id
			return stop
	return table

# Existing preparations take priority. Only choose ingredients actually on hand.
func recipe(view:Dictionary)->Dictionary:
	var choices:Array=[]
	if not view.suggestion.is_empty():choices.append(view.suggestion)
	for entry in view.recipes:choices.append(entry)
	for key in ledger.CLASSICS:
		var pair:Array=key.split(":")
		choices.append({"ingredients":Array(pair[1].split(",")),"method":pair[0]})
	var held:Array=view.prep.get("ingredients",[])
	var best:={}
	var score:=-INF
	for entry in choices:
		var parts:Array=entry.ingredients.duplicate()
		if entry.get("side","")!="" and entry.side not in parts:parts.append(entry.side)
		parts=ledger._parts(parts)
		if parts.is_empty() or (not held.is_empty() and parts!=held):continue
		if parts.any(func(food):return food in view.avoid or (held.is_empty() and view.stock.get(food,0)<1)):continue
		var prediction:Dictionary=ledger._prediction(entry)
		var value:=0.
		for flavor in ledger.FLAVORS:value+=int(prediction.flavors[flavor])*int(view.preferences[flavor])
		if entry.has("recipe_id"):value+=3
		if value>score:
			score=value
			best={"ingredients":parts,"method":entry.method}
	if not best.is_empty():return best
	if not held.is_empty():return {"ingredients":held,"method":"煮"}
	for food in ["米饭","面条","鸡蛋","豆腐","蘑菇","番茄","香蕉","草莓","牛奶","奶酪","巧克力"]:
		if food not in view.avoid and view.stock.get(food,0)>=1:
			return {"ingredients":[food],"method":"煎" if food=="鸡蛋" else "煮"}
	return {}

func plan(view:Dictionary,target:Dictionary)->String:
	if not view.available:return "kitchen_busy"
	var id:String=target.get("dish_id","")
	if not view.collab.get("request",{}).is_empty() and kind!="dining_table" and id=="":return "request"
	if kind in ["fridge","dining_table"]:
		var serving:=kind=="fridge"
		var plate:=edible(view,view.stored if serving else view.plates,id)
		if not plate.is_empty() and (not serving or view.plates.size()<2):
			spec={"op":"serve" if serving else "eat","id":plate.id}
			dish=plate.name
			return ""
		if not plate.is_empty():return "table_full"
		# A missing id alone cannot tell us who moved a dish.
		var offered:=false
		var avoided:=false
		for candidate in (view.stored if serving else view.plates):
			if id!="" and id!=candidate.id:continue
			if candidate.id==view.dining.get("offer",{}).get("id"):
				offered=true
			elif candidate.get("side","") in view.avoid or candidate.ingredients.any(func(food):return food in view.avoid):
				avoided=true
		if offered:return "dish_offered"
		if avoided and (id!="" or not serving):return "avoided_ingredient"
		if id!="":return "dish_missing"
		if not serving:return "no_food"
		if not view.prep.is_empty():return "prep_occupied"
	if kind=="stove" and not view.pot.is_empty():
		spec={"op":"resume","method":view.pot.method}
		dish="、".join(view.pot.ingredients)
		return ""
	if kind=="kitchen_sink" and view.prep.get("stage")=="已清洗":return "washed"
	var chosen:=recipe(view)
	if chosen.is_empty():return "no_stock"
	spec={"op":{"stove":"cook","kitchen_sink":"wash","fridge":"take"}[kind],"ingredients":chosen.ingredients}
	if kind=="stove":spec.method=chosen.method
	dish="、".join(chosen.ingredients)
	return ""

func begin(home,target:Dictionary,type:String)->Array:
	kind=type
	ledger=home.autonomy.kitchen.ledger
	var error:=plan(ledger.context(),target) if home.autonomy.kitchen.available() else "kitchen_busy"
	if error=="":
		var key:="tap-"+Crypto.new().generate_random_bytes(16).hex_encode()
		var accepted:Dictionary=ledger.begin(kind,spec,key)
		if accepted.ok:
			token=key
			started=Time.get_datetime_string_from_system()
			home.autonomy._set_item_active(target.item,true)
		else:error=accepted.error
	if error!="":
		return ["table_sit" if kind=="dining_table" else "inspect_low","table" if kind=="dining_table" else "box",ERRORS.get(error,"厨房状态有变化，请稍后再试"),3.]
	var pose:=Session.pose_for(kind,spec)
	match spec.op:
		"serve":return [pose,"fridge","取出"+dish,3.8]
		"take":return [pose,"fridge","取出"+dish,3.4]
		"wash":return [pose,"wash","清洗"+dish,4.8]
		"eat":return [pose,"eat","吃"+dish,7.5]
		_:return [pose,"cook",("继续" if spec.op=="resume" else "")+spec.method+dish.left(12),8.]

func caption(elapsed:float)->Array:
	if token=="":return []
	match spec.op:
		"cook","resume":
			if elapsed<1.4:return ["cook","准备拌菜" if spec.method=="拌" else ("开火下锅" if spec.op=="cook" else "重新开火")]
			if elapsed>6.5:return ["cook","准备装盘"]
		"eat":
			if elapsed<1.3:return ["table","坐下开饭"]
			if elapsed>5.9:return ["eat","吃最后几口"]
		"take","serve":
			if elapsed<1.1:return ["fridge","打开冰箱"]
		"wash":
			if elapsed>3.5:return ["wash","沥干水分"]
	return []

func close(home,target:Dictionary,complete:bool)->Dictionary:
	if token=="":return {}
	var actor=home.character
	var room=home.room_builder
	var at:=[floori(actor.global_position.x),floori(actor.global_position.z)]
	var result:={}
	var here:bool=room.active_room_id==target.room and room.get_item_config(target.item).get("type")==kind
	if (complete and here and at==target.cell and actor.household_contact and actor._kitchen_op==spec.op
			and actor._current_pose==Session.pose_for(kind,spec) and room.get_item_state(target.item).get("active")==true
			and home.spot.valid(target) and not actor._is_walking and home.autonomy.recording_allowed):
		result=ledger.finish(token,{"source":"player_click","decision_id":token,"event_id":token,
			"room_id":target.room,"object_id":target.item,"item":kind,"requested":actor._current_pose,
			"actual":actor._current_pose,"started":started,"ended":Time.get_datetime_string_from_system(),
			"landed":at,"target":target.cell,"contact":true,"reached_target":true})
	if not result.get("ok",false):ledger.interrupt(token)
	if here and home.autonomy._active_event_id.is_empty():home.autonomy._set_item_active(target.item,false)
	if kind=="dining_table" and result.get("ok",false):ledger.depart("resident")
	token=""
	if not complete:return {}
	if not result.get("ok",false):return {"label":ERRORS.get(result.get("error","unreachable"),"厨房状态已变化")}
	match spec.op:
		"cook","resume":
			var view:Dictionary=ledger.snapshot()
			var last:Dictionary=view.last
			if last.quality=="失败":return {"label":"这次没做好 · "+last.reason}
			var next:Dictionary=target.get("table",{})
			if not next.is_empty():next.dish_id=view.plates.back().id
			return {"label":last.name+" · "+last.quality,"next":next}
		"serve":return {"label":"餐盒已上桌","next":target.get("table",{})}
		"eat":return {"label":"吃完了"+dish,"meal":true}
		"wash":return {"label":"食材洗好了"}
		_:return {"label":"食材已放上备餐台"}
