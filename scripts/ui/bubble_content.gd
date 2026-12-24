extends RefCounted

## A bubble describes something visible. It never reads the private thought
## label, personal notes, memories, motives, or the contents of the fridge.
const EVERYDAY := {
	"lounge_sit":["sofa","沙发小坐"], "tea_sip":["tea","捧杯喝茶"], "water_sip":["tea","捧杯喝水"],
	"cat_play":["wand","挥动逗猫棒"], "cat_feed":["bowl","往碗里放猫零食"],
	"watch_cat":["cat","看小橘猫"], "pet_cat":["cat","摸摸小橘猫"],
	"read":["book","翻书中"], "diary_read":["book","翻看日记"], "diary_write":["book","写日记"],
	"computer_type":["code","敲键盘"], "computer_mouse":["code","操作鼠标"],
	"computer_observe":["code","看屏幕"], "paint":["paint","画画中"],
	"paint_inspect":["paint","看画布"], "window_gaze":["window","望向窗外"],
	"sleep":["sleep","休息中"], "wash_hands":["wash","洗手中"],
}
const KITCHEN := {
	"mark_recipe":["book","贴菜谱记号"],"take_loaf":["plate","取出面包"],"halve_loaf":["plate","切开面包"],
	"pour_water":["wash","倒一段水"],"carry_plate":["plate","端走浅盘"],
	"park_bowl":["plate","放好餐具"], "lift_bowl":["plate","收回餐具"], "wash_bowl":["wash","清洗餐具"],
	"take":["fridge","取食材"], "return":["fridge","收回备料"], "store":["fridge","收好余餐"],
	"serve":["fridge","取出餐盒"], "discard_dish":["plate","收拾余餐"],
	"wash":["wash","洗菜中"], "split":["split","分小碟"], "discard":["cook","收拾灶台"],
	"arrange":["plate","摆盘中"], "sit":["table","在餐桌旁小坐"],
	"eat":["eat","吃饭中"], "simple":["eat","吃简餐"],
}
const ASK := {"wash":["wash","邀你洗菜"], "deliver":["fridge","邀你递菜"],
	"split":["split","邀你分碟"], "plate":["plate","邀你摆盘"]}
const HELPED := {"wash":"你洗好了食材","deliver":"你递了一篮菜","split":"你分好了小碟","plate":"你摆好了餐盘"}
const GUEST := {"take":"你接过了餐盘","pack":"你打包了余餐","unpack":"你打开了餐盒",
	"card":"你留下了试吃卡","note":"你留下了便签","invite":"你发出了邀约","accept":"你接受了邀约",
	"counter":"你提议了新时间","sit":"你入座了","bite":"你尝了半份","wash":"你洗好了盘子"}


static func activity(actor, life, kind: String) -> Array:
	var pose: String = actor._current_pose
	if actor._private_use or actor.frozen_motion: return []
	if pose=="sleep" and (actor.bed_motion.bound() or actor.bed_motion.invalid):
		return actor.bed_motion.caption()
	if actor._is_walking or pose == "walk":
		return []
	# A restored or finished activity can retain the last pose for a long time.
	var live: bool = not life._active_event_id.is_empty() and life._active_reached_target
	if pose in ["tea_sip","water_sip"]:
		if not live: return []
		var time: float = actor._anim_time-actor._counter_started
		if time<1.25: return ["tea","双手捧杯"]
		if time>5.45: return ["tea","放下杯子"]
		return EVERYDAY[pose]
	if live and kind=="computer" and not actor.tool_step.is_empty():
		var step:Array=actor.TOOL_STEPS[actor.tool_step]
		if pose==step[0]: return ["book" if actor.tool_step=="inspect" else "code",step[1]]
	if live and pose in ["paint","paint_inspect"] and life._active_requested_action in ["paint_strokes","paint_inspect"]:
		if pose=="paint" and actor.paint_step=="wide": return ["paint","横幅起稿"]
		if pose=="paint" and actor.paint_step=="tall": return ["paint","竖幅起稿"]
		if actor.paint_step=="pause": return ["paint","暂存画稿"]
		if actor.paint_step=="continue": return ["paint","接着画"]
		if actor.paint_step=="idea": return ["paint","另起题材"]
		if actor.paint_step=="other": return ["paint","另画一张"]
		if actor.paint_step=="sample": return ["paint","用旧画的颜色"]
		if actor.paint_step=="pen": return ["paint","用自制画笔"]
		if actor.paint_step=="meal": return ["paint","餐桌速写"]
		if pose=="paint": return ["paint","坐着画" if actor.painting_low else "站着画"]
	if live and not actor.facility_op.is_empty():
		var op: String = actor.facility_op
		var icon := "sofa" if op=="sit" else ("code" if op in ["preview","publish","review","retire","file","unlink_source"] else "box")
		var library=preload("res://scripts/integrations/living_objects.gd")
		if library.pose(op) in ["read","diary_read","diary_write"]: icon="book"
		if op in library.Pieces.LABELS: icon="lamp" if op.begins_with("pendant_") else "wash"
		if op in ["wear_look","keep_look","drop_look"]: icon="box"
		if op in library.Controls.LABELS: icon="lamp" if op.begins_with("switch_") else "box"
		if op in library.Market.Gifts.LABELS or op in library.Market.LABELS: icon="box"
		if op in library.Visitors.LABELS: icon="box" if op=="take_parcel" else "invite"
		if op in library.Friend.LABELS: icon="paint"
		if op in library.Dripper.LABELS: icon="wash"
		if op in library.Garden.LABELS: icon="paint" if op!="water_plant" else "wash"
		if op in library.SmallTools.LABELS:
			icon="wash" if op in ["swap_cups","rinse_tip","fresh_rinse"] else "paint"
		if op in library.Joinery.LABELS: icon="book" if op.ends_with("lane") else "box"
		if op in library.Ware.LABELS: icon="plate"
		if op in ["take_linen","hang_linen","return_linen"]: icon="wash"
		if op in ["bed_light","quiet_card"]: icon="sofa"
		if op in library.Textiles.MAIL: icon="invite"
		elif op in library.Textiles.LABELS: icon="sofa" if op.ends_with("throw") or op=="flip_cushion" else "box"
		if op in library.ExhibitRoom.LABELS: icon="sofa" if op in ["turn_stool","sit_stool"] else "paint"
		if op in library.Folio.LABELS or (op in library.StudyAids.LABELS and op not in library.StudyAids.SHELF): icon="code"
		if op in library.Still.LABELS:
			var id:String=actor.piece_order.get("object_id","")
			if library.Still.NAMES.has(id):
				if actor.pocket_label!="":return [library.Still.ICONS[id],actor.pocket_label]
				var verb:String={"pack_keepsake":"收回","place_keepsake":"放下","use_keepsake":"使用","tidy_keepsake":"整理"}[op]
				return [library.Still.ICONS[id],verb+library.Still.NAMES[id]]
		if library.pose(op)=="paint_inspect": icon="paint"
		if op=="watch_bird": icon="sofa"
		var elapsed:float=actor._anim_time-actor._counter_started
		if actor.facility_contact and elapsed>3.84 and op in ["jot","append_page","day_letter","begin_page","shop_note","shop_cross"]:
			return [icon,"收笔"]
		if actor.facility_contact and elapsed>3.84 and op in ["clip_page","turn_page","shelve","resume_book","seat_read","read_page"]:
			return [icon,"收起书页"]
		return [icon,library.label(op)]
	if live and life._active_requested_action == "check_mail" and pose == "read":
		return ["invite","在玄关翻看信箱"]
	if live and not life._kitchen_decision.is_empty():
		if actor._kitchen_op=="resume" and actor._anim_time-actor._counter_started<1.1:
			return ["cook","查看锅里的菜"]
		if actor._kitchen_op in ["cook","resume"] and pose == "cook":
			return ["cook", {"炒":"翻炒中","煎":"煎制中","煮":"煮食中","拌":"凉拌中"}.get(actor._cooking_method,"做饭中")]
		if KITCHEN.has(actor._kitchen_op):
			return KITCHEN[actor._kitchen_op]
	if pose == "table_sit" and live:
		return ["table","在餐桌旁小坐"]
	if pose in ["eat","cook","wash_food","plate_food","split_food"]:
		return []
	if pose == "window_gaze" and kind == "giant_fish_tank":
		return ["fish","看小鱼"]
	if pose == "inspect_low" and live:
		if kind == "tool_wall":
			return ["box","查看工具台"]
		if kind=="custom": return ["look","查看自制家具"]
		return ["box","查看收纳箱"] if kind == "storage_box" else ["look","俯身查看"]
	if pose == "pet_cat" and not actor._cat_contact_active:
		return EVERYDAY.watch_cat
	return EVERYDAY.get(pose, [])


# Only keep navigation keys. An order, free text, or recipe can never come
# back out of this view. Expiry is checked even when the panel is closed.
static func notices(view: Dictionary) -> Array:
	var result := []
	if not view.get("available",false):
		return result
	var req: Dictionary = view.get("collab",{}).get("request",{})
	if ASK.has(req.get("kind","")):
		result.append({"route":"prep","id":req.id,"until":int(req.until),"kind":req.kind})
	var dining: Dictionary = view.get("dining",{})
	var inv: Dictionary = dining.get("invite",{})
	if inv.get("author") == "resident" and inv.get("status") == "pending":
		result.append({"route":"invite","id":inv.id,"until":int(inv.until)})
	var offer: Dictionary = dining.get("offer",{})
	if not offer.is_empty():
		result.append({"route":"offer","id":offer.id})
	return result


static func current(list: Array, now: float) -> Dictionary:
	for notice in list:
		if not notice.has("until") or now < notice.until:
			return notice
	return {}


static func caption(notice: Dictionary) -> Array:
	match notice.route:
		"prep": return ASK[notice.kind]
		"lounge": return ["sofa","邀你来客厅"]
		"invite": return ["invite","邀你同桌"]
		"offer": return ["offer","有一盘给你"]
	return []


static func receipt(order: Dictionary, gesture: String) -> String:
	match order.get("op",""):
		"prep": return HELPED.get(gesture,"")
		"dining": return GUEST.get(order.get("action",""),"")
		"supply": return "食材已入冰箱"
		"suggest": return "配方建议已送到"
		"meal": return "简餐已放好"
	return ""
