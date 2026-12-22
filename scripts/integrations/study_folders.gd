extends RefCounted

# Published tools are small queries over the shared items projection only.
static func _text(value, size: int) -> bool:
	return value is String and value.length()<=size and not value.strip_edges().is_empty() and not value.contains("\n")


static func change(folders: Dictionary, role: String, order: Dictionary) -> bool:
	var id = order.get("folder")
	var op = order.get("op")
	if not _text(id,40) or not id.is_valid_identifier():
		return false
	if op=="file":
		if not _text(order.get("title"),28) or not _text(order.get("next"),120) or not _text(order.get("note"),160):
			return false
		var f: Dictionary = folders.get(id,{"drafts":[],"releases":[]})
		f.drafts.append({"title":order.title,"note":order.note,"next":order.next,
			"source":order.get("verified_source",{}),"at":Time.get_datetime_string_from_system()})
		folders[id]=f
		return true
	if not folders.has(id):
		return false
	if op=="unlink_source":
		var draft=order.get("draft")
		var rows:Array=folders[id].drafts
		if typeof(draft) not in [TYPE_INT,TYPE_FLOAT] or draft!=int(draft) or draft<1 or draft>rows.size(): return false
		var row:Dictionary=rows[int(draft)-1]
		if not _text(order.get("linked_id"),128) or row.source.get("decision_id")!=order.linked_id: return false
		row.source={}
		return true
	var versions: Array = folders[id].releases
	if op=="publish" and role=="desk":
		var query = order.get("query")
		if not _text(order.get("title"),28) or not query is Dictionary or query.get("mode") not in ["find","count","group"]:
			return false
		if query.get("kind","") not in ["","色卡","书签","木料","便签"] or query.get("sort","") not in ["","name","where"]:
			return false
		versions.append({"id":id+"."+str(versions.size()+1),"title":order.title,
			"draft":folders[id].drafts.size(),"mode":query.mode,"kind":query.get("kind",""),
			"sort":query.get("sort",""),"feedback":[],"shared":true,"seen":0})
		return true
	for v in versions:
		if v.id==order.get("version"):
			if op=="retire" and v.shared:
				v.shared=false
				return true
			if op=="review":
				v.seen=v.feedback.size()
				return true
	return false


static func feedback(folders: Dictionary,id: String,text: String) -> bool:
	if not _text(text,100):
		return false
	for f in folders.values():
		for v in f.releases:
			if v.id==id and v.shared and v.feedback.size()<32 and not text in v.feedback:
				v.feedback.append(text)
				return true
	return false


static func public_versions(folders: Dictionary) -> Array:
	var out := []
	for f in folders.values():
		for v in f.releases:
			if v.shared:
				out.append({"id":v.id,"title":v.title,"mode":v.mode,"kind":v.kind,"sort":v.sort,"count":v.feedback.size()})
	return out


static func run(version: Dictionary, visible_items: Array, text: String) -> String:
	var rows := []
	for row in visible_items:
		if version.kind!="" and version.kind!=row.kind:
			continue
		if text.is_empty() or (row.name+" "+row.kind+" "+row.where).containsn(text):
			rows.append(row)
	if version.mode=="count":
		return "找到 %d 件共享物品" % rows.size()
	if rows.is_empty():
		return "没有匹配的共享物品"
	if version.sort!="":
		rows.sort_custom(func(a,b): return a[version.sort]<b[version.sort])
	var lines := PackedStringArray()
	var counts := {}
	for row in rows:
		counts[row.kind]=counts.get(row.kind,0)+1
		if version.mode=="find":
			lines.append("%s   /   %s   第 %d 格" % [row.name,row.where,row.slot])
	if version.mode=="group":
		for kind in counts:
			lines.append("%s   ×   %d" % [kind,counts[kind]])
	return "\n".join(lines)
