extends RefCounted

const Art := preload("atelier.gd")
const LABELS := {"sample_pair":"从旧画取两色","trial_pen":"试制画笔","inspect_pen":"看试纸","keep_pen":"留下这支笔","store_pen":"收起画笔","restore_pen":"取回画笔","prove_pen":"在新纸试笔","trace_tip":"试画细线","fit_tip":"换笔尖"}

static func empty() -> Dictionary:
	return {"pairs":{}, "trial":{}, "pens":{}}


static func _point(a) -> bool:
	if not a is Array or a.size()!=2: return false
	for n in a:
		if typeof(n) not in [TYPE_INT,TYPE_FLOAT] or n!=int(n) or n<0 or n>15: return false
	return true


# Store small sparse sheets. Render from the recipe afresh, never from a previous trial.
static func _draw(recipe,nib:String) -> Dictionary:
	if not recipe is Array or recipe.size() not in [2,3]: return {}
	var marks:={}
	for part in recipe:
		if not part is Dictionary or not Art._color(part.get("color")): return {}
		if part.get("op") not in ["dot","line"] or not _point(part.get("at")): return {}
		var line:bool=part.op=="line"
		if part.size()!=(4 if line else 3) or (line and not _point(part.get("to"))): return {}
		var a:=Vector2(part.at[0],part.at[1])
		var b:=Vector2(part.to[0],part.to[1]) if line else a
		var steps:=int((b-a).abs()[(b-a).abs().max_axis_index()])
		if line and steps==0: return {}
		var changed:=false
		for i in steps+1:
			var at:=Vector2i(a.lerp(b,float(i)/maxi(1,steps)).round())
			for dy in ([-1,0,1] if nib=="round" else [0]):
				if at.y+dy<0 or at.y+dy>15: continue
				var key:=str(at.x+16*(at.y+dy))
				if marks.get(key)!=part.color.to_upper(): changed=true
				marks[key]=part.color.to_upper()
		if not changed: return {}
	return marks


static func _sheet(p:Dictionary) -> Dictionary:
	var dots:=_draw(p.recipe,p.nib)
	if dots.is_empty(): return {}
	return {"id":Art._id(),"version":p.version,"marks":dots}


static func _sample(home,box:Dictionary,o:Dictionary) -> bool:
	var colors=o.get("colors")
	if box.pairs.size()>=24 or not colors is Array or colors.size()!=2 or colors[0]==colors[1]: return false
	for src in home.art_studio.paintings(true):
		if src.id!=o.get("art") or Art._version(src)!=o.get("version"): continue
		var ink:=Art._inks(src.grid)
		if colors[0] not in ink or colors[1] not in ink: return false
		var sample:={"art":src.id,"version":o.version,"colors":colors}
		if sample in box.pairs.values(): return false
		box.pairs[Art._id()]=sample
		return true
	return false


static func _proof(p:Dictionary,o:Dictionary) -> bool:
	var key:String=p.version
	if not p.proofs.has(key):
		var note=o.get("note")
		if not note is String or note.strip_edges().is_empty() or note.length()>80 or o.has("token"): return false
		p.proofs[key]={"purpose":note.strip_edges(),"sheets":[],"repeatable":false}
	var proof:Dictionary=p.proofs[key]
	var sheet:=_sheet(p)
	if sheet.is_empty() or proof.sheets.size()>=2: return false
	if not proof.sheets.is_empty():
		var first:Dictionary=proof.sheets[0]
		if o.get("token")!=first.id or first.id==sheet.id or first.version!=key or first.marks!=sheet.marks: return false
		proof.repeatable=true
	proof.sheets.append(sheet)
	return true


static func _trace(p:Dictionary,o:Dictionary,uid:String) -> bool:
	var old:Dictionary=p.get("strip",{})
	if o.op=="fit_tip":
		if o.get("nib") not in ["round","fine"] or o.nib==p.nib: return false
		if not old.is_empty() and old.uid!=uid: return false
		if not old.is_empty(): old.fine_verified=false
		p.nib=o.nib
		p.version=Art._id()
		p.seen=false
		p.test={}
		return true
	var ink=p.recipe[0].color
	if old.is_empty() or old.lines.size()==2:
		if o.has("token"): return false
		old={"uid":uid,"id":Art._id(),"ink":ink,"lines":[]}
	elif old.uid!=uid or old.id!=o.get("token") or old.ink!=ink or old.lines[0].version==p.version:
		return false
	var y:int=3+8*old.lines.size()
	var recipe:=[{"op":"line","at":[1,y],"to":[7,y],"color":ink},{"op":"line","at":[8,y],"to":[14,y],"color":ink}]
	var dots:=_draw(recipe,p.nib)
	if dots.is_empty(): return false
	old.lines.append({"version":p.version,"marks":dots})
	old.fine_verified=old.lines.size()==2 and dots.size()==14
	p.strip=old
	return true


static func change(home,next:Dictionary,f:Dictionary,o:Dictionary) -> bool:
	var box:Dictionary=next.atelier.get("penbox",empty())
	next.atelier.penbox=box
	if o.op=="sample_pair": return f.role=="palette" and _sample(home,box,o)
	if f.role!="test": return false
	if o.op=="trial_pen":
		if not box.trial.is_empty() and box.trial.id!=o.get("token"): return false
		var trial:={"id":Art._id(),"version":Art._id(),"uid":f.uid,"recipe":o.get("recipe"),
			"nib":"fine","seen":false,"stored":false,"proofs":{}}
		trial.test=_sheet(trial)
		if trial.test.is_empty(): return false
		box.trial=trial
		return true
	var id=o.get("pen")
	if not id is String: return false
	var pending:bool=box.trial.get("id")==id
	var p:Dictionary=box.trial if pending else box.pens.get(id,{})
	if p.is_empty() or p.uid!=f.uid or p.version!=o.get("version"): return false
	if o.op=="restore_pen":
		if not p.stored: return false
		p.stored=false
		return true
	if p.stored: return false
	if o.op=="inspect_pen":
		if p.test.is_empty(): p.test=_sheet(p)
		if p.test.is_empty() or p.test.version!=p.version: return false
		p.seen=true
		return true
	if pending:
		if o.op!="keep_pen" or not p.seen or box.pens.size()>=12: return false
		box.pens[id]=p
		box.trial={}
		return true
	match o.op:
		"store_pen":
			if not p.seen: return false
			p.stored=true
			return true
		"prove_pen": return _proof(p,o)
		"trace_tip","fit_tip": return _trace(p,o,f.uid)
	return false


static func context(box:Dictionary) -> Dictionary:
	var out:=box.duplicate(true)
	for p in out.get("pens",{}).values():
		var proof:Dictionary=p.proofs.get(p.version,{})
		p.erase("proofs")
		if not proof.is_empty():
			for sheet in proof.sheets: sheet.erase("marks")
			p.proof=proof
		if p.has("strip"):
			for line in p.strip.lines:
				line.cells=line.marks.size()
				line.erase("marks")
	return out
