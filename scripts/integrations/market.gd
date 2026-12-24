extends RefCounted

## Local currency only. All mutations share the pantry's atomic save,
## including the purchase receipt, the lot and the balance.
const Gifts := preload("gifts.gd")
const Ware := preload("tableware.gd")
const Pantry := preload("pantry.gd")
const LABELS := {"shop_note":"记入购物单","shop_cross":"划掉购物项","shop_buy":"在小店选购",
	"shop_save":"存下零花钱","shop_take":"取出零花钱","shop_accept":"接下小店委托",
	"shop_cancel":"退回小店委托","shop_claim":"领取委托报酬","shop_display":"摆出小店物件","shop_store":"收好小店物件"}
const GOODS := {"木料":4,"贝壳挂饰":6,"蓝鲸摆件":8,"花纹纸":2}
const START := 30


static func empty() -> Dictionary:
	return {"rev":0,"cash":START,"savings":0,"list":[],"items":{},"job":"","paid":{},"spent":0,"log":[]}


static func prices(state:Dictionary) -> Dictionary:
	var catalog:=GOODS.duplicate()
	for name in state.stock: catalog[name]=2
	return catalog


static func valid(m,stock:Dictionary) -> bool:
	if not m is Dictionary: return false
	for key in ["cash","savings","rev","spent"]:
		if not Ware._integer(m.get(key),0,10000000): return false
	if not m.get("job") is String or not m.get("list") is Array or not m.get("items") is Dictionary \
			or not m.get("paid") is Dictionary or not m.get("log") is Array or m.log.size()>24: return false
	if m.cash+m.savings+m.spent!=START+m.paid.size()*6: return false
	for k in m.list:
		if k not in GOODS and not stock.has(k): return false
	var positions:={}
	for item in m.items.values():
		if not item is Dictionary or (item.get("kind") not in GOODS and item.get("kind") not in Gifts.CRAFT.values()) or not item.get("at") is String or not Ware._integer(item.get("slot"),1,8): return false
		var key:=str(item.at,"/",item.slot)
		if positions.has(key): return false
		positions[key]=true
	return true


static func view(state:Dictionary) -> Dictionary:
	if state.is_empty(): return {}
	var m=state.get("market",empty())
	if not valid(m,state.stock): return {}
	var copy:Dictionary=m.duplicate(true)
	copy.erase("paid")
	copy.prices=prices(state)
	copy.log=copy.log.slice(-4)
	if copy.has("incoming"):
		copy.incoming.erase("note")
		copy.incoming.erase("kind")
	if copy.has("receipts"): copy.receipts=copy.receipts.slice(-3)
	return copy


static func _free(objects,state:Dictionary,f:Dictionary,slot) -> bool:
	return Ware._integer(slot,1,f.slots) and objects._slot(objects._state,f.uid,int(slot))=="" and not Ware.occupied(state,f.uid,int(slot))


static func _change(objects,next:Dictionary,m:Dictionary,f:Dictionary,o:Dictionary,decision:String) -> bool:
	if f.role!="cabinet" or not f.shared or f.get("opened",true)==false: return false
	if o.op in Gifts.LABELS: return Gifts.change(objects,next,m,f,o)
	if o.has("object_id") and o.object_id==m.get("outgoing",{}).get("item",""): return false
	var amount=o.get("amount")
	var product=o.get("kind")
	var catalog:=prices(next)
	if o.op in ["shop_note","shop_cross","shop_buy"] and not catalog.has(product): return false
	match o.op:
		"shop_note":
			if product in m.list: return false
			m.list.append(product)
		"shop_cross":
			if product not in m.list: return false
			m.list.erase(product)
		"shop_buy":
			var cost:int=catalog[product]
			if m.cash<cost: return false
			if next.stock.has(product):
				var held:int=next.prep.get("servings",0) if product in next.prep.get("ingredients",[]) else 0
				if next.stock[product]+held>=99: return false
				next.stock[product]+=1
				next.lots[product].append(Pantry._lot(decision.sha256_text().left(20),"shop",1,int(Time.get_unix_time_from_system())))
			else:
				if not _free(objects,next,f,o.get("slot")) or o.slot==1: return false
				var id:=decision.sha256_text().left(20)
				if m.items.has(id): return false
				m.items[id]={"kind":product,"at":f.uid,"slot":o.slot,
						"origin":{"from":"shop","material":product,"received":Time.get_datetime_string_from_system()}}
			m.cash-=cost
			m.spent+=cost
			m.list.erase(product)
		"shop_store","shop_display":
			var item:Dictionary=m.items.get(o.get("object_id"),{})
			if item.is_empty() or item.at!=f.uid or not _free(objects,next,f,o.get("slot")): return false
			if o.op=="shop_display":
				if o.slot!=1 or o.get("share")!=true: return false
			elif o.slot==1: return false
			item.slot=o.slot
		"shop_save","shop_take":
			if not Ware._integer(amount,1,999): return false
			if o.op=="shop_take": amount=-amount
			if m.cash<amount or m.savings< -amount: return false
			m.cash-=amount
			m.savings+=amount
		"shop_accept":
			if m.job!="": return false
			m.job=Time.get_datetime_string_from_system()
		"shop_cancel":
			if m.job=="": return false
			m.job=""
		"shop_claim":
			var src=o.get("verified_source",{})
			if m.job=="" or not src is Dictionary or src.get("action")!="code_workspace" or src.get("tested")!=true: return false
			if not src.get("timestamp") is String or src.timestamp<=m.job or not src.get("source_sha256") is String: return false
			var version:String=src.source_sha256
			if version.length()!=16 or m.paid.has(version): return false
			m.paid[version]=true
			m.job=""
			m.cash+=6
		_: return false
	return true


static func transact(objects,ledger,f:Dictionary,o:Dictionary,decision:String,commit:bool) -> bool:
	if ledger._state.is_empty() or decision.is_empty() or ledger.already_used(decision) or ledger._awaiting_receipt or not ledger._active.is_empty(): return false
	var next:Dictionary=ledger._state.duplicate(true)
	var m=next.get("market",empty())
	if not valid(m,next.stock) or o.get("market_rev")!=m.rev: return false
	next.market=m
	if o.op=="gift_send" and o.has("occasion"):
		if not objects.Anniversaries.mark(objects._home,objects._state,m,o,m): return false
	if not _change(objects,next,m,f,o,decision): return false
	m.rev+=1
	m.log.append({"op":o.op,"balance":m.cash,"saved":m.savings,"at":Time.get_datetime_string_from_system()})
	m.log=m.log.slice(-24)
	if not valid(m,next.stock): return false
	if not commit: return true
	next.used[decision.sha256_text()]=true
	return ledger._save(next).ok
