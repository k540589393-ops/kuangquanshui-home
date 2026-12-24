extends RefCounted

## Local receipt projection. Never display free text from any log.
const EVENTS := {
	"watch_cat":"看小橘猫","pet_cat":"摸了摸小橘猫","cat_play":"陪小橘猫玩",
	"lounge_sit":"坐在沙发上","tea_sip":"喝了茶","water_sip":"喝了水","window_gaze":"看窗外",
	"read":"读书","sleep":"睡觉","diary_read":"翻看日记","diary_write":"写日记",
	"computer_type":"在电脑前打字","computer_observe":"查看电脑",
	"paint_inspect":"看画架","cook":"做饭","wash_food":"洗菜","eat":"吃饭",
	"wash_dishes":"洗碗","plate":"摆盘","split":"分碟","water_plant":"给植物浇水",
}
const ROOMS := {"main_room":"客厅","study":"书房","bedroom":"卧室","library":"书库",
	"gallery":"照片廊","kitchen":"厨房","workshop":"工坊","studio":"画室"}
const OBJECTS := {"tool_wall":"查看工具台","potted_plant":"看盆栽","fridge":"查看冰箱","souvenir_shelf":"看纪念品",
	"photo_wall":"看照片","giant_fish_tank":"看鱼缸","storage_box":"查看收纳箱"}
const WORK := {
	"save_reusable_tool:tool_verified_saved":"验证并保存了工具","save_reusable_tool:draft_saved_unverified":"保存了工具草稿",
	"save_reusable_tool:tool_restored":"恢复了工具版本","read_workspace:tool_inspected":"翻看工具卡",
	"code_workspace:tool_reused":"复用了自制工具",
	"workshop:workshop_survey":"查看空位","workshop:workshop_read":"读回设计",
	"workshop:workshop_make":"制作家具","workshop:workshop_preview":"试摆家具",
	"workshop:workshop_apply":"调整房间布置","workshop:workshop_undo":"撤销布置",
	"code_workspace:executed_passed":"运行程序成功","code_workspace:written_untested":"写了代码",
	"read_workspace:read":"查看工作区","scene_draft_tool:preview_verified":"验证场景预览",
	"write_scene_code:draft_previewed":"预览场景草稿","update_long_project:project_saved":"更新长期项目",
	"scene_draft_tool:draft_read":"查看场景草稿","scene_draft_tool:layer_inspected":"检查场景图层",
	"inspect_visual:visual_inspected":"查看预览","respond_owner:expressed":"回应主人",
	"chat_owner:sent":"发出消息"
}
const ROOT := "res://data/"
const LIMIT := 262144
var _files := {}
var _stamp := []
var rows := []
var _closed:=false
var _periods:=[]


func set_private_periods(closed:bool,periods:Array) -> void:
	_closed=closed
	_periods=periods.duplicate(true)
	_files.clear()
	rows.clear()
	_stamp.clear()


func _masked(stamp:String) -> bool:
	for period in _periods:
		if stamp>=period[0] and stamp<=period[1]: return true
	return false


static func _event(entry: Dictionary, work: bool) -> Dictionary:
	if work and entry.get("outcome") is Dictionary and entry.outcome.get("private_period")==true: return {}
	if entry.get("isolated",false) or entry.get("test",false) or entry.get("is_test",false):
		return {}
	var stamp = entry.get("timestamp" if work else "ended")
	if not stamp is String or stamp.length() < 19 or not stamp.left(19).match("????-??-??T??:??:??"):
		return {}
	for i in [0,1,2,3,5,6,8,9,11,12,14,15,17,18]:
		if not stamp[i].is_valid_int():
			return {}
	var text := ""
	var place := ""
	if not work:
		if entry.get("source") != "autonomous_studio" or entry.get("status") != "completed" or entry.get("reached_target") != true:
			return {}
		if entry.get("item")=="shower" or entry.get("actual")=="shower": return {}
		if entry.get("item")=="linen_rack" and entry.get("facility_op") in ["take_linen","return_linen","hang_linen"] and entry.get("contact")==true:
			place="起居"
		elif entry.get("item")=="washbasin" and entry.get("actual")=="wash_hands" and entry.get("contact")==true and entry.get("facility_op") in ["swap_cups","rinse_tip","fresh_rinse"]:
			place="画具"
		else:
			place = ROOMS.get(entry.get("room_id"),"")
		if place.is_empty():
			return {}
		var actual = entry.get("actual")
		text = OBJECTS.get(entry.get("object_id"),"") if actual == "inspect_low" else EVENTS.get(actual,"")
		if entry.get("item")=="custom" and actual=="inspect_low" and not entry.has("facility_op"):
			text="查看自制家具"
		if entry.has("facility_op") and entry.get("contact") is bool and entry.contact:
			text={"celebrate_day":"庆祝纪念日","day_letter":"写了一封纪念信","greet_guest":"在玄关打招呼","admit_guest":"邀请访客进玄关","offer_water":"为访客端水","take_parcel":"签收明信片","see_off":"送客",
				"watch_bird":"在窗边看小鸟","gift_send":"送出一份礼物","gift_accept":"收下礼物","gift_decline":"婉拒礼物","shop_note":"记下想买的东西","shop_cross":"调整购物单","shop_buy":"在小店选购","shop_save":"存下零花钱","shop_take":"取出零花钱",
				"shop_accept":"接下小店委托","shop_cancel":"退回小店委托","shop_claim":"领取委托报酬","shop_display":"摆出小店物件","shop_store":"收好小店物件",
				"trial_drip":"试调滴灌器","verify_drip":"核对滴灌试验","install_drip":"装上滴灌器","fill_drip":"装入清水",
				"enable_drip":"打开滴灌阀","stop_drip":"关闭滴灌阀","repair_drip":"检修滴灌器","remove_drip":"卸下滴灌器",
				"make_friend":"从画中做出小伙伴","pause_friend":"让画中伙伴休息","wake_friend":"唤起画中伙伴",
				"desktop_friend":"允许画中伙伴同行","home_friend":"让画中伙伴留在屋里","retire_friend":"收起画中伙伴",
				"unlink_source":"移除成果引用","plant_seed":"播下花种","water_plant":"给盆栽浇水","plant_photo":"给花盆留影","share_plant":"分享花照",
				"hide_plant":"收回花照","study_plant":"在画架看花照","clear_study":"收好花照","make_bowl":"制作餐具","shelve_bowl":"收进餐边柜","fetch_bowl":"取出餐具",
				"mark_recipe":"给菜谱贴记号","take_loaf":"取出一块面包","halve_loaf":"把面包切成两半","pour_water":"往盆里倒了一段水","carry_plate":"把浅盘端到洗区",
				"park_bowl":"把餐具放在桌角","lift_bowl":"收回餐具","wash_bowl":"洗净餐具","arrange_bowl":"用自制餐具摆盘",
				"resize":"调整分格","preview":"试用工具","take":"取出物品","put":"收好物品","show":"布置展架","sit":"坐了一会儿","craft":"制作小物",
				"open_book":"从书架取书","resume_book":"按书签续读","turn_page":"翻了一页书","seat_read":"坐下读书","clip_page":"夹好书签",
				"jot":"记下摘记","join_page":"翻看共读页","shelve":"把书放回书架","pick_color":"收藏书中颜色",
				"file_recipe":"把食谱卡放上书架","collect_recipe":"取回食谱卡","book_cover":"换上书封","recipe_cover":"装饰食谱卡","print_piece":"印上家具图案","uncover_book":"取下书封",
				"uncover_recipe":"取下食谱封面","clear_piece":"取下家具图案","list_missing":"在冰箱留缺料单","cancel_list":"取回缺料单",
				"sample_pair":"从旧画取两色","trial_pen":"试制画笔","inspect_pen":"看试纸","keep_pen":"留下这支笔","store_pen":"收起画笔","restore_pen":"取回画笔","prove_pen":"在新纸试笔","trace_tip":"试画细线","fit_tip":"换笔尖",
				"flip_save":"翻看保存回执","shut_save":"合上回执板","desk_copy":"摊开资料与副本","erase_detail":"修改草图副本","keep_first":"留下原画","finish_day":"今天就到这里",
				"write_tag":"写一行展签","place_tag":"摆上展签","lift_tag":"收回展签","show_relief":"摆上一块浮纹","hide_relief":"收回浮纹","note_place":"记下旧位置","turn_stool":"转动矮凳","sit_stool":"坐下看鲸",
				"flip_cushion":"翻转鲸纹抱枕","lift_throw":"取回薄毯","lay_throw":"铺好薄毯","cover_throw":"披上薄毯","take_apron":"取下备用围裙","hang_apron":"挂起围裙","wear_apron":"系上备用围裙","remove_apron":"解下围裙","browse_mail":"在玄关整理信件","take_letter":"在玄关整理信件","read_tray":"在玄关整理信件",
				"lower_book":"往低处放书","pair_books":"把两册书摆在一起","brace_books":"推近书挡","free_books":"退开书挡","pin_corner":"压住纸角","unpin_corner":"移开压纸板","raise_sheet":"抬起夹图臂","lower_sheet":"放低夹图臂","file_copy":"收好桌上副本","unfile_copy":"取回收好的副本",
				"swap_cups":"调换两只水杯","rinse_tip":"用洗笔杯涮笔","fresh_rinse":"换洗笔水","take_rule":"取床尾短尺","move_case":"移动床尾尺套","measure_test":"比量试纸上的笔迹","return_rule":"把短尺放回床尾","lift_pot":"双手捧起花盆","place_pot":"放稳花盆","cast_paper":"试一张镂空纸","remove_paper":"收起镂空纸",
				"cut_pad":"裁一片薄垫","fit_pad":"抬脚垫上再松手","pull_pad":"抽走防晃垫","try_window":"预演窗边木台","clear_window":"收起木台预演","save_lane":"私记留空通路","recheck_lane":"重新量这段路","try_case":"比对画箱与桌下空间","push_case":"把画箱推入桌下","pull_case":"把画箱取回桌上","guess_lane":"私记画箱旁的猜测","revise_lane":"核对走过的路",
				"test_ink":"在试纸上试笔","keep_palette":"收藏色板","compare_ink":"对照两组配色","frame_art":"装裱画稿",
				"take_linen":"整理用品","return_linen":"整理用品","hang_linen":"整理用品",
				"begin_page":"写下一页日记","append_page":"续写日记","read_page":"翻看日记","share_page":"分享一页日记","hide_page":"收回日记页",
				"keep_look":"收藏穿搭","wear_look":"换上收藏穿搭","drop_look":"整理衣柜","bed_light":"调整床头灯","quiet_card":"翻转免打扰牌",
				"adjust_easel":"调节画架","clip_draft":"夹起画稿","take_draft":"取回画稿","note_light":"记录窗光",
				"hang_art":"挂上画框","remove_art":"收回画框","reply_art":"回复观展留言","file":"整理项目夹","publish":"发布工具","review":"查看反馈","retire":"撤回工具"}.get(entry.facility_op,"")
			# Keep the history reader independent of the renderer and private object ledger.
			var controls={"open_drawer":"拉开抽屉","close_drawer":"推回抽屉","open_door":"打开柜门",
				"close_door":"关上柜门","switch_on":"点亮台灯","switch_off":"关掉台灯"}
			if entry.facility_op in controls:
				if entry.get("effect_verified")!=true: return {}
				text=controls[entry.facility_op]
			if entry.facility_op=="take":
				text={"色卡":"取出一张色卡","书签":"取出一枚书签","便签":"取出一张便签","木料":"取出一块木料"}.get(entry.get("public_kind"),text)
	else:
		if entry.get("decided_by") != "kuangquanshui_llm" or entry.get("degraded",false) or entry.get("trigger_source") not in ["scheduled_heartbeat","focus_continuation"]:
			return {}
		var action = entry.get("action")
		var status = entry.get("execution_status")
		if entry.get("ok")!=true:
			if entry.get("ok")==false and ((action=="code_workspace" and status=="tool_call_failed")
					or (action=="save_reusable_tool" and status in ["regression_failed","verify_failed"])):
				return {"stamp":stamp.left(19),"text":"工具检查未通过","place":"创作","count":1,"work":true}
			return {}
		if action=="code_workspace" and status=="tool_reused":
			var result=entry.get("outcome",{})
			var calls=result.get("run",{}).get("reused_tools",[])
			if (calls.size()!=1 or calls[0].get("id")!=entry.get("work_id")
					or not calls[0].get("invoked",false) or not calls[0].get("loaded_from_tools",false)
					or not calls[0].get("verified",false) or not calls[0].get("actual_sha256")
					or calls[0].actual_sha256!=result.get("source_sha256")): return {}
		if action=="workshop" and status in ["workshop_apply","workshop_undo"]:
			var receipt=entry.get("outcome")
			if not receipt is Dictionary or receipt.get("verified")!=true: return {}
		if action in ["rest","keep_current","do_nothing"] and status == "no_op_respected":
			var result = entry.get("outcome")
			if not result is Dictionary or not result.get("voluntary_sleep") is Dictionary:
				return {}
			var minutes = result.voluntary_sleep.get("duration_minutes")
			if typeof(minutes) not in [TYPE_FLOAT,TYPE_INT] or minutes <= 0:
				return {}
			# A scheduled pause can end early. Don't claim a duration actually elapsed.
			text = "选择休息"
			place = "日常"
		elif action=="world_expand" and status=="spot_arrived":
			var receipt=entry.get("outcome")
			if not receipt is Dictionary or receipt.get("op")!="visit_spot" or receipt.get("ok")!=true: return {}
			place=ROOMS.get(receipt.get("room_id"),"")
			if place.is_empty(): return {}
			text="应邀走到约定位置"
		elif action == "paint_canvas" and status in ["accepted","canvas_saved"]:
			var out = entry.get("outcome")
			if not out is Dictionary or not out.get("canvas_receipt") is Dictionary:
				return {}
			var receipt: Dictionary = out.canvas_receipt
			if receipt.get("ok") != true:
				return {}
			var strokes = receipt.get("executed_strokes",0)
			if receipt.get("status")=="paused":
				text="暂存画稿"
			elif receipt.get("continued")==true and int(strokes)>0 and receipt.has("saved_version"):
				text="续画了 %d 笔" % int(strokes)
			elif receipt.get("new_subject") in ["idea","other"] and int(strokes)>0 and receipt.has("saved_version"):
				text="换了题材作画" if receipt.new_subject=="idea" else "从旧画另作一张"
			elif receipt.get("drawing_tool") in ["sample","pen"] and int(strokes)>0 and receipt.has("saved_version"):
				text="用旧画取色作画" if receipt.drawing_tool=="sample" else "用自制画笔作画"
			elif receipt.get("meal_sketch")==true and int(strokes)>0 and receipt.has("saved_version"):
				text="保存餐桌速写"
			elif receipt.get("status") == "completed":
				text = "完成一幅画"
			elif typeof(strokes) in [TYPE_FLOAT,TYPE_INT] and strokes >= 1 and strokes <= 256:
				text = "画了 %d 笔" % int(strokes)
			place = "绘画"
		else:
			text = WORK.get(str(action)+":"+str(status),"")
			place = "交流" if action in ["respond_owner","chat_owner"] else "创作"
	if text.is_empty():
		return {}
	return {"stamp":stamp.left(19),"text":text,"place":place,"count":1,"work":work}


func _read(path: String) -> Array:
	var file := FileAccess.open(path,FileAccess.READ)
	if file == null:
		_files.erase(path)
		return []
	var length:=file.get_length()
	var modified:=FileAccess.get_modified_time(path)
	var prior:Dictionary=_files.get(path,{})
	# Recheck same-second replacements once after the timestamp is stable.
	var stable:=Time.get_unix_time_from_system()-modified>=2.
	if stable and prior.get("stable",false) and prior.tag[1]==length and prior.tag[2]==modified:
		return prior.items
	var start:=maxi(0,length-LIMIT-1)
	file.seek(start)
	var tail:=file.get_buffer(length-start)
	if tail.size()!=length-start:
		_files.erase(path)
		return []
	if start>0 or length>LIMIT:
		var boundary:=tail.find(10)
		tail=tail.slice(boundary+1) if boundary>=0 else PackedByteArray()
	var tag:=[path,length,modified,hash(tail)]
	if prior.get("tag",[])==tag:
		prior.stable=stable
		return prior.items
	var items:=[]
	var json:=JSON.new()
	for line in tail.get_string_from_utf8().split("\n",false):
		if line.length() > 65536 or line.contains('"local_idle_fallback"'):
			continue
		if json.parse(line) == OK and json.data is Dictionary:
			var event := _event(json.data,path.ends_with("/studio_history.jsonl"))
			if not event.is_empty():
				items.append(event)
	_files[path] = {"items":items,"tag":tag,"stable":stable}
	return items


func refresh() -> bool:
	if _closed: return false
	var root := DirAccess.open("res://")
	var paths := []
	if root != null and not root.is_link("data") and root.change_dir("data") == OK:
		if not root.is_link("studio_history.jsonl") and root.file_exists("studio_history.jsonl"):
			paths.append(ROOT+"studio_history.jsonl")
		if not root.is_link(".home_life") and root.change_dir(".home_life") == OK:
			var names := root.get_files()
			names.sort()
			names.reverse()
			for file in names:
				if file.match("????-??-??.jsonl") and not root.is_link(file):
					paths.append(ROOT+".home_life/"+file)
					if paths.size() >= 8:
						break
	for key in _files.keys():
		if key not in paths:
			_files.erase(key)
	for path in paths:
		_read(path)
	var stamp := _files.values().map(func(file): return file.tag)
	if stamp == _stamp:
		return false
	_stamp = stamp
	var events:=[]
	for path in paths:
		if _files.has(path): events.append_array(_files[path].items)
	events.sort_custom(func(a,b): return a.stamp > b.stamp)
	rows.clear()
	for event in events:
		if _masked(event.stamp): continue
		if not rows.is_empty() and (not event.work or event.text in ["查看空位","读回设计"]):
			var prev: Dictionary = rows.back()
			if prev.text == event.text and prev.place == event.place and prev.stamp.left(10) == event.stamp.left(10):
				prev.count += 1
				continue
		if rows.size() == 64:
			break
		rows.append(event.duplicate())
	return true
