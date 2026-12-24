extends RefCounted

## A package reserves its original slot until accepted. Only a delivered
## package can be opened. A draft lives solely in the private ledger.
const LABELS := {"gift_craft":"制作礼物","gift_wrap":"包好礼物","gift_send":"把礼物放进共享柜",
	"gift_cancel":"收回礼物","gift_accept":"收下礼物","gift_decline":"婉拒礼物"}
const PAPER := ["鲸蓝","薄荷","暖杏"]
const CRAFT := {"木料":"木雕鲸","花纹纸":"折纸星"}
const PLAYER := ["贝壳挂饰","蓝鲸摆件","花纹纸","木料"]


static func note_ok(note) -> bool:
	return note is String and note.length()<=60 and not note.contains("\n") and not note.contains("://") and not note.contains("/Users/") and not note.contains("sk-")


static func _new(uid:String,kind:String,wrap:String,note:String,status:String) -> Dictionary:
	return {"id":Crypto.new().generate_random_bytes(10).hex_encode(),"uid":uid,"kind":kind,"wrap":wrap,
			"note":note.strip_edges(),"state":status,"created":Time.get_datetime_string_from_system()}


static func _finish(m:Dictionary,key:String,status:String) -> void:
	var parcel:Dictionary=m[key]
	var record:={"id":parcel.id,"uid":parcel.uid,"state":status,"direction":key,
		"delivered":parcel.get("delivered",""),"finished":Time.get_datetime_string_from_system()}
	if status=="accepted":
		record.merge({"kind":parcel.kind,"wrap":parcel.wrap,"note":parcel.note})
		if key=="outgoing":
			var source:Dictionary=m.items.get(parcel.item,{}).get("origin",{})
			var material:String=source.get("material","")
			if source.get("from")=="guest" and CRAFT.get(material)==parcel.kind:
				record.shared_material=material
	if not m.has("receipts"): m.receipts=[]
	m.receipts.append(record)
	m.receipts=m.receipts.slice(-64)
	m.erase(key)


static func guest_view(m:Dictionary,uid:String) -> Dictionary:
	var result:={"incoming":{},"sent":{},"receipts":[]}
	var out:Dictionary=m.get("outgoing",{})
	if out.get("uid")==uid and out.state=="delivered":
		result.incoming={"id":out.id,"wrap":out.wrap}
	var gift:Dictionary=m.get("incoming",{})
	if gift.get("uid")==uid: result.sent={"id":gift.id,"kind":gift.kind}
	for row in m.get("receipts",[]):
		if row.uid==uid and not row.delivered.is_empty(): result.receipts.append(row.duplicate())
	return result


static func change(objects,state:Dictionary,m:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var out:Dictionary=m.get("outgoing",{})
	var gift:Dictionary=m.get("incoming",{})
	var item:Dictionary=m.items.get(o.get("object_id"),{})
	match o.op:
		"gift_craft","gift_wrap":
			if item.get("at")!=f.uid or item.slot==1 or not out.is_empty(): return false
			if o.op=="gift_craft":
				if not CRAFT.has(item.kind): return false
				item.kind=CRAFT[item.kind]
				return true
			if o.get("wrap") not in PAPER or not note_ok(o.get("note","")): return false
			m.outgoing=_new(f.uid,item.kind,o.wrap,o.get("note",""),"draft")
			m.outgoing.item=o.object_id
		"gift_send","gift_cancel":
			if out.get("uid")!=f.uid or o.get("token")!=out.id: return false
			if o.op=="gift_cancel": _finish(m,"outgoing","withdrawn")
			else:
				if out.state!="draft" or o.get("share")!=true: return false
				out.state="delivered"
				out.delivered=Time.get_datetime_string_from_system()
		"gift_accept","gift_decline":
			if gift.get("uid")!=f.uid or gift.id!=o.get("token") or gift.state!="delivered": return false
			if o.op=="gift_accept":
				if not objects.Market._free(objects,state,f,o.get("slot")) or o.slot==1 or m.items.has(gift.id): return false
				m.items[gift.id]={"kind":gift.kind,"slot":o.slot,"at":f.uid,
					"origin":{"from":"guest","material":gift.kind,"received":Time.get_datetime_string_from_system()}}
				_finish(m,"incoming","accepted")
			else:
				_finish(m,"incoming","declined")
		_: return false
	return true


static func guest(objects,uid:String,op:String,id:String,kind:="",wrap:="",note:="") -> bool:
	if not objects.available() or objects._home.resident_screen.closed: return false
	var f:Dictionary=objects.fixtures().get(uid,{})
	if f.get("role")!="cabinet" or not f.shared or not f.get("opened",true): return false
	var ledger=objects._home.autonomy.kitchen.ledger
	if ledger._state.is_empty() or not ledger._active.is_empty() or ledger._awaiting_receipt: return false
	var next:Dictionary=ledger._state.duplicate(true)
	var m=next.get("market",objects.Market.empty())
	if not objects.Market.valid(m,next.stock): return false
	next.market=m
	var out:Dictionary=m.get("outgoing",{})
	match op:
		"send":
			if m.has("incoming") or kind not in PLAYER or wrap not in PAPER or not note_ok(note): return false
			m.incoming=_new(uid,kind,wrap,note,"delivered")
			m.incoming.delivered=m.incoming.created
		"withdraw":
			var g:Dictionary=m.get("incoming",{})
			if g.get("uid")!=uid or g.id!=id: return false
			_finish(m,"incoming","withdrawn")
		"accept","decline":
			if out.get("uid")!=uid or out.id!=id or out.state!="delivered": return false
			if op=="accept":
				if not m.items.has(out.item): return false
				_finish(m,"outgoing","accepted")
				m.items.erase(out.item)
			else:
				_finish(m,"outgoing","declined")
		_: return false
	m.rev+=1
	return objects.Market.valid(m,next.stock) and ledger._save(next).ok
