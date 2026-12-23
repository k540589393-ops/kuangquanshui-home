extends RefCounted

## A short-lived projection of an explicit choice. Never cache images, models,
## shelf contents or recipe notes in the invitation or in the public feed.
signal invalidated
const Store := preload("lounge_store.gd")
const PATH := "res://data/.art_studio/invitation.json"
var _store := Store.new()
var _home
var _doc := {}
var _ready := false
var _until := 0
var _next_check := 0
var _stale := false


func setup(home) -> void:
	_home = home
	var saved = _store.load_state(PATH)
	if not saved is Dictionary:
		return
	if not saved.is_empty():
		if saved.get("version")!=1 or not saved.get("id") is String or not saved.get("rev") is float \
				or saved.get("state") not in ["open","answered","withdrawn","expired"] \
				or not saved.get("keys") is Array or saved.keys.size() not in [1,2] \
				or not saved.get("text") is String or not saved.get("answer") is Dictionary:
			return
		saved.rev = int(saved.rev)
		_doc = saved
	_ready = true
	invalidated.connect(_dismiss_bubble)
	home.objects.public_sources_changed.connect(recheck)
	home.autonomy.kitchen.ledger.changed.connect(recheck)
	recheck()


func _dismiss_bubble() -> void:
	if _home.life_bubble._target.get("route")=="share":
		_home.life_bubble.clear()


func _allowed() -> bool:
	return _ready and not _stale and _home.art_studio._allowed()


static func _add(catalog: Dictionary, origin: Array, item: Dictionary) -> void:
	var key := JSON.stringify([origin,item]).sha256_text().left(32)
	catalog[key] = item


func _catalog() -> Dictionary:
	var out := {}
	var objects = _home.objects
	if not objects.available():
		return out
	var places: Dictionary = objects.fixtures()
	for uid in places:
		var f: Dictionary = places[uid]
		if f.role=="gallery":
			for frame in objects.exhibit(uid).get("frames",[]):
				var rim: String = {"oak":"木色","mint":"薄荷绿","night":"深蓝"}.get(frame.rim,"")
				_add(out,[uid,frame.id],{"kind":"画作","title":frame.title,"png":frame.png,"rim":frame.rim,
						"detail":f.location+" · "+f.name+" · "+rim+"框"})
	for obj in objects.visible_items():
		if places.get(obj.uid,{}).get("role")!="display" or obj.withdraw:
			continue
		_add(out,[obj.uid,obj.id,obj.slot,objects.display_token(obj.id)],
				{"kind":"展架","title":obj.name,"sample":obj.kind,"detail":"%s · 第%d格 · %s"%[obj.where,obj.slot,obj.kind]})
	var ledger = _home.autonomy.kitchen.ledger
	for recipe in ledger.public_recipes():
		var side: String = recipe.side
		_add(out,[recipe.recipe_id],{"kind":"食谱","title":recipe.name,"detail":"第%d版 · %s · %s"%[recipe.version,recipe.style,recipe.method],
				"ingredients":"、".join(recipe.ingredients)+("  配 "+side if not side.is_empty() else "")})
	for room in _home._house.neighbors.layouts.values():
		for item in room.items:
			if item.get("type")!="custom" or not item.get("workshop_design") is String or not item.get("voxels") is Array:
				continue
			if item.voxels.is_empty() or item.voxels.size()>3072 or item.get("private",false):
				continue
			_add(out,[item.workshop_design,item.get("source_sha256",""),item.get("piece_id",item.id)],
					{"kind":"家具","title":str(item.get("name",item.id)).left(48),"voxels":item.voxels,
					"detail":"%s · %d 个体素"%[room.room_name,item.voxels.size()]})
	return out


func _save(next: Dictionary) -> bool:
	next.rev = _doc.get("rev",0)+1
	if not _store.save(next):
		return false
	_doc = next
	_until = 0
	invalidated.emit()
	return true


func _check(options: Dictionary) -> bool:
	if _doc.get("state") not in ["open","answered"]:
		return true
	for key in _doc.keys:
		if not options.has(key):
			var next := _doc.duplicate(true)
			next.state = "expired"
			next.answer = {}
			next.text = ""
			if not _save(next):
				_stale = true
				invalidated.emit()
			return false
	return true


func recheck() -> void:
	if not _ready or _doc.get("state") not in ["open","answered"]:
		return
	if _home.objects.available():
		_check(_catalog())
	elif not _allowed():
		_until = 0
		invalidated.emit()


func pending() -> bool:
	return _doc.get("state")=="open" and _allowed()


func context() -> Dictionary:
	if not _allowed() or not _store.current() or not _home.objects.available():
		return {}
	var options := _catalog()
	_check(options)
	if _stale:
		return {}
	var state: String = _doc.get("state","empty")
	var view := {"rev":_doc.get("rev",0),"state":state,"choices":[]}
	if state in ["open","answered"]:
		view.selected = _doc.keys.duplicate()
		view.text = _doc.text
		view.answer = _doc.answer.duplicate(true)
	for key in options:
		var card: Dictionary = options[key]
		if view.choices.size()<32 or key in view.get("selected",[]):
			view.choices.append({"key":key,"kind":card.kind,"title":card.title,"detail":card.detail})
	return view


func change(order: Dictionary, decision: String) -> bool:
	var view := context()
	if view.is_empty() or order.get("rev")!=view.rev or decision.is_empty() or decision==_doc.get("decision"):
		return false
	if order.get("op")=="withdraw" and view.state in ["open","answered"]:
		var next := _doc.duplicate(true)
		next.merge({"state":"withdrawn","decision":decision,"text":"","answer":{}},true)
		return _save(next)
	var picks = order.get("keys")
	if order.get("op")!="show" or view.state=="open" or not picks is Array or picks.size() not in [1,2] \
			or not order.get("text") is String or order.text.length()>60:
		return false
	if picks.size()==2 and picks[0]==picks[1]:
		return false
	var allowed: Array = view.choices.map(func(c): return c.key)
	for key in picks:
		if not key is String or key not in allowed:
			return false
	var signature: Array = picks.duplicate()
	signature.sort()
	var seen: Array = _doc.get("seen",[]).duplicate()
	var fingerprint := JSON.stringify(signature).sha256_text()
	if fingerprint in seen:
		return false
	seen.append(fingerprint)
	if not _save({"version":1,"id":Crypto.new().generate_random_bytes(16).hex_encode(),
			"state":"open","keys":picks.duplicate(),"seen":seen.slice(-64),"text":order.text,"answer":{},
			"decision":decision,"at":Time.get_datetime_string_from_system()}):
		return false
	if _home.art_studio._notify_allowed() and not _home.art_panel.visible:
		_until = Time.get_ticks_msec()+6500
	return true


func dismiss_notice() -> void:
	_until = 0


func notice() -> Dictionary:
	if _until<=Time.get_ticks_msec():
		return {}
	if not pending() or _home.art_panel.visible:
		_until = 0
	elif Time.get_ticks_msec()>=_next_check:
		_next_check = Time.get_ticks_msec()+250
		if not _home.art_studio._notify_allowed() or current().is_empty():
			_until = 0
	return {"route":"share","id":_doc.id} if _until>0 else {}


func current() -> Dictionary:
	if not pending() or not _store.current() or not _home.objects.available():
		return {}
	var options := _catalog()
	if not _check(options):
		return {}
	var cards := []
	for key in _doc.keys:
		cards.append(options[key].duplicate(true))
	return {"id":_doc.id,"rev":_doc.rev,"text":_doc.text,"cards":cards}


func held_picture() -> Texture2D:
	var view := current()
	if view.is_empty() or view.cards[0].kind!="画作":
		return null
	var image := preload("atelier.gd").picture(view.cards[0].png)
	return ImageTexture.create_from_image(image) if image!=null else null


func open() -> Dictionary:
	_until = 0
	return current()


func answer(id: String, rev: int, choice: String, note: String, index: int, point: Vector2) -> bool:
	var view := current()
	if view.is_empty() or id!=view.id or rev!=view.rev or note.length()>80:
		return false
	var pair: bool = view.cards.size()==2
	var choices := ["甲","乙","都喜欢","暂不评价","留言"] if pair else ["喜欢","暂不评价","留言"]
	if choice not in choices or (choice=="留言" and note.strip_edges().is_empty()):
		return false
	var feedback := {"choice":choice,"at":Time.get_datetime_string_from_system()}
	if choice in ["甲","乙"]:
		feedback.preferred = _doc.keys[0 if choice=="甲" else 1]
	if not note.strip_edges().is_empty():
		if index<0 or index>=view.cards.size():
			return false
		feedback.note = note.strip_edges()
		feedback.on = _doc.keys[index]
		if point!=Vector2(-1,-1):
			if not point.is_finite() or point!=point.clamp(Vector2.ZERO,Vector2.ONE) or view.cards[index].kind!="画作":
				return false
			feedback.point = [point.x,point.y]
	var next := _doc.duplicate(true)
	next.state = "answered"
	next.answer = feedback
	return _save(next)
