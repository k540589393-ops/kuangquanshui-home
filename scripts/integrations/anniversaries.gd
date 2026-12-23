extends RefCounted

const Bedside := preload("bedside.gd")
const LABELS := {"celebrate_day":"在照片墙前庆祝","day_letter":"写一封纪念信"}
const KINDS := ["搬进九室小屋","首次制作家具","首次做饭成功","首份礼物交接","首次合作画作"]


# Both ledgers run on the main thread. Compare both on arrival and save only
# with the action's own atomic transaction. A failed delivery consumes no date.
static func mark(home,state:Dictionary,market:Dictionary,o:Dictionary,target:Dictionary) -> bool:
	var proof:Dictionary=o.get("occasion_proof",{})
	var day:String=Time.get_date_string_from_system()
	var kind=proof.get("kind")
	if kind not in KINDS or proof.get("day")!=day or not proof.get("origin") is String or not proof.get("event_id") is String: return false
	if proof.origin>day or proof.origin.substr(4)!=day.substr(4) or proof.event_id.is_empty(): return false
	var token:=("%s/%s/%s/%s"%[kind,proof.origin,proof.event_id,day.left(4)]).sha256_text()
	if token!=o.get("occasion" if o.op=="gift_send" else "token"): return false
	if not home._can_view_need_panel(true) or home.resident_screen.closed or home.company.mode=="dnd" or home.objects.quiet() or home.autonomy.is_silent(): return false
	for ledger in [state,market]:
		if ledger.get("occasions",{}).get(kind,{}).get("day","").left(4)>=day.left(4): return false
	if not target.has("occasions"): target.occasions={}
	target.occasions[kind]={"day":day,"origin":proof.origin,"event_id":proof.event_id,"op":o.op}
	return true


static func change(home,s:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	if o.get("share",false)!=false: return false
	if o.op=="day_letter":
		if not Bedside.change(home,s.bedside,f,{"op":"begin_page","note":o.get("note")}): return false
	elif f.role!="gallery": return false
	return mark(home,s,home.autonomy.kitchen.ledger._state.get("market",{}),o,s)
