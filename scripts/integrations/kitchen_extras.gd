extends RefCounted

const Book := preload("cookbook.gd")
const Ware := preload("tableware.gd")
const Dining := preload("dining.gd")
const LABELS := {"mark_recipe":"贴菜谱记号","take_loaf":"取出面包","halve_loaf":"切开面包","pour_water":"倒一段水","carry_plate":"端走浅盘"}
const ICONS := {"偏稠":"◉","清淡":"○","酥脆":"✧","香甜":"♡"}


static func initial() -> Dictionary:
	return {"revision":0,"marks":{},"cup":{"id":"measure","amount":8},
		"basin":{"id":"mix","amount":0},"pours":[],"cuts":[]}


static func valid(state:Dictionary) -> bool:
	if not state.has("extras"): return true
	var x=state.extras
	if not x is Dictionary or not x.get("marks") is Dictionary or not x.get("pours") is Array or not x.get("cuts") is Array: return false
	if not x.get("cup") is Dictionary or not x.get("basin") is Dictionary or not Ware._integer(x.get("revision"),0,2147483647): return false
	if not Ware._integer(x.cup.get("amount"),0,8) or not Ware._integer(x.basin.get("amount"),0,8): return false
	return x.cup.amount+x.basin.amount==8 and x.cup.get("id")=="measure" and x.basin.get("id")=="mix"


static func context(state:Dictionary,out:Dictionary) -> void:
	out.extras=state.get("extras",initial()).duplicate(true)
	out.extras.icons=ICONS
	out.extras.cuts=out.extras.cuts.slice(-4)
	for recipe in out.recipe_index:
		var mark:Dictionary=out.extras.marks.get(recipe.recipe_id,{})
		if mark.get("version")==recipe.version and mark.get("dish")==recipe.id:
			recipe.mark=mark.icon


static func _id() -> String:
	return Crypto.new().generate_random_bytes(10).hex_encode()


static func _mark(state:Dictionary,x:Dictionary,s:Dictionary) -> bool:
	if not s.get("icon") in ICONS: return false
	for i in state.recipes.size():
		var entry:Dictionary=state.recipes[i]
		var id:=Book._recipe_id(entry,i)
		if s.get("recipe_id")!=id: continue
		var version:int=entry.get("version",1)
		if s.get("version")!=version or s.get("dish")!=entry.id: return false
		if x.marks.get(id,{}).get("icon")==s.icon: return false
		x.marks[id]={"dish":entry.id,"version":version,"icon":s.icon,"glyph":ICONS[s.icon]}
		return true
	return false


static func _bread(state:Dictionary,x:Dictionary,s:Dictionary) -> bool:
	if s.op=="take_loaf":
		if state.plates.size()>=2: return false
		var id:=_id()
		state.plates.append({"id":id,"name":"小面包","ingredients":[],"method":"","quality":"",
			"halves":2,"origin":"bread","loaf":id})
		return true
	if state.plates.size()!=1: return false
	var original:Dictionary=state.plates[0]
	var id:String=original.id
	if id!=s.get("id") or original.get("loaf")!=id or original.get("origin")!="bread" or original.halves!=2: return false
	if Dining.is_offered(state,id) or not Ware.at_dish(state,id).is_empty(): return false
	var parts:=[]
	var ids:=[]
	for i in 2:
		var part:=original.duplicate(true)
		part.id=_id()
		if part.id==id or part.id in ids: return false
		part.halves=1
		part.name="半块面包"
		parts.append(part)
		ids.append(part.id)
	if parts[0].halves+parts[1].halves!=original.halves: return false
	state.plates=parts
	x.cuts.append({"whole":id,"parts":ids,"before":2,"after":[1,1]})
	return true


static func _pour(x:Dictionary,s:Dictionary) -> bool:
	if s.get("cup")!=x.cup.id or s.get("basin")!=x.basin.id or not Ware._integer(s.get("amount"),1,x.cup.amount): return false
	var before:=[x.cup.amount,x.basin.amount]
	x.cup.amount-=s.amount
	x.basin.amount+=s.amount
	x.pours.append({"cup":x.cup.id,"basin":x.basin.id,"amount":s.amount,
		"before":before,"after":[x.cup.amount,x.basin.amount]})
	return before[0]-x.cup.amount==x.basin.amount-before[1]


# Validation and actual contact compute from separate copies, with the same revision.
static func change(next:Dictionary,s:Dictionary) -> bool:
	var x:Dictionary=next.get("extras",initial())
	if s.get("revision")!=x.revision: return false
	match s.op:
		"take_loaf","halve_loaf":
			if not _bread(next,x,s): return false
		"pour_water":
			if not _pour(x,s): return false
		"mark_recipe":
			if not _mark(next,x,s): return false
		_: return false
	x.revision+=1
	next.extras=x
	return valid(next)


static func confirm(saved:Dictionary,expected:Dictionary) -> bool:
	expected=JSON.parse_string(JSON.stringify(expected))
	if not valid(saved) or saved.get("extras")!=expected.get("extras"): return false
	return saved.get("plates")==expected.get("plates") and saved.get("used")==expected.get("used")
