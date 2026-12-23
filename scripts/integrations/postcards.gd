extends RefCounted

# One invitation per page. A page can always be kept as a solo illustration.
const PATH := "res://data/.company/postcards.json"
const STAMPS := {"moon":"月牙","cloud":"云朵","cat":"橘猫","fish":"小鱼","bloom":"花朵","heart":"爱心"}
const SCENES := ["海边晚霞","薄荷草地","星夜湖畔"]
var store := preload("lounge_store.gd").new()
var doc := {"version":1,"rev":0,"album":[],"page":{"scene":0,"state":"draft","marks":[]}}
var ready := false
var until := 0


func setup() -> void:
	var saved = store.load_state(PATH)
	if not saved is Dictionary: return
	if not saved.is_empty():
		if saved.get("version")!=1 or not saved.get("album") is Array or not saved.get("rev") is float or saved.rev<1 or int(saved.rev)!=saved.rev: return
		if not _valid(saved.get("page")): return
		for p in saved.album:
			if not _valid(p) or p.state=="waiting": return
		doc=saved
		doc.rev=int(doc.rev)
	ready=true


func _valid(p) -> bool:
	if not p is Dictionary or p.get("state") not in ["draft","waiting","declined","paired"]: return false
	if not p.get("scene") is float or int(p.scene)!=p.scene or int(p.scene) not in [0,1,2]: return false
	if not p.get("marks") is Array or p.marks.size()>18: return false
	if p.state=="paired" and (not p.get("finished") is String or p.marks.size()<2 or not p.marks.back() is Dictionary or p.marks.back().get("by")!="her"): return false
	if p.state!="draft" and p.marks.is_empty(): return false
	p.scene=int(p.scene)
	var used := {}
	var replies := 0
	for mark in p.marks:
		if not mark is Dictionary or not STAMPS.has(mark.get("stamp")) or mark.get("by") not in ["you","her"]: return false
		var n = mark.get("cell")
		if not n is float or n!=int(n) or n<1 or n>18 or used.has(int(n)): return false
		mark.cell=int(n)
		used[mark.cell]=true
		if mark.by=="her": replies+=1
	return replies==(1 if p.state=="paired" else 0)


func _save(next: Dictionary) -> bool:
	next.rev=doc.rev+1
	if not store.save(next):
		ready=false
		until=0
		return false
	doc=next
	until=0
	return true


func edit(rev: int, op: String, cell:=0, stamp:="") -> bool:
	if not ready or rev!=doc.rev: return false
	var next := doc.duplicate(true)
	var page: Dictionary=next.page
	if op=="withdraw" and page.state=="waiting":
		page.state="draft"
	elif op=="keep" and not page.marks.is_empty() and page.state!="waiting":
		next.album.append(page)
		next.page={"scene":(int(page.scene)+1)%3,"state":"draft","marks":[]}
	elif page.state!="draft": return false
	elif op=="scene": page.scene=(int(page.scene)+1)%3
	elif op=="invite" and page.marks.size() in range(1,18): page.state="waiting"
	elif op=="undo" and not page.marks.is_empty(): page.marks.pop_back()
	elif op=="put" and cell in range(1,19) and STAMPS.has(stamp):
		for m in page.marks:
			if m.cell==cell: return false
		page.marks.append({"cell":cell,"stamp":stamp,"by":"you"})
	else: return false
	return _save(next)


func context() -> Dictionary:
	if not ready or doc.page.state!="waiting" or not store.current(): return {}
	var free := range(1,19)
	for m in doc.page.marks: free.erase(m.cell)
	return {"rev":doc.rev,"scene":SCENES[doc.page.scene],"marks":doc.page.marks.duplicate(true),"free":free,"stamps":STAMPS.duplicate()}


func reply(order: Dictionary, decision: String, notify: bool) -> bool:
	var ticket := context()
	if decision.is_empty() or ticket.is_empty() or order.get("rev")!=ticket.rev: return false
	var next := doc.duplicate(true)
	if order.get("op")=="decline":
		next.page.state="declined"
	elif (order.get("op")=="put" and STAMPS.has(order.get("stamp"))
			and typeof(order.get("cell")) in [TYPE_INT,TYPE_FLOAT] and order.cell==int(order.cell)
			and int(order.cell) in ticket.free):
		next.page.marks.append({"by":"her","stamp":order.stamp,"cell":int(order.cell)})
		next.page.state="paired"
	else: return false
	next.page.finished=Time.get_date_string_from_system()
	if not _save(next): return false
	if notify and doc.page.state=="paired": until=Time.get_ticks_msec()+45000
	return true
