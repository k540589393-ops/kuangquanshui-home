extends Control
## The local guest can only answer a specific request or arrange their own plate.
## All visible progress comes from the host. Browsing never emits an order.
signal order_requested(order: Dictionary)

enum { HELP, MINE, BOOK }
const NAV := ["备餐邀请", "我的摆盘", "食谱对照"]
const STYLES := ["家常", "花环", "双拼"]
const TASKS := {"deliver":"递菜", "wash":"洗菜", "split":"分碟", "plate":"摆盘"}
const HINTS := {
	"deliver":"从冰箱一次递出这一篮，数量按份数计算。",
	"wash":"点一种食材洗净，洗到一半也能停下。",
	"split":"点一种食材放进小碟，其余留在主锅。",
	"plate":"点选摆法，只调整她邀请你摆的那一盘。",
}
const ERRORS := {
	"stale_revision":"备餐情况有变，请重新选择。", "missing_request":"这份邀请已结束。",
	"invalid_choice":"这个选项已经不可用。", "insufficient_stock":"食材不足，可以去冰箱补给。",
	"write_failed":"暂时无法保存，本次没有送达。", "kitchen_busy":"她正在操作，稍后再试。",
}
const ENDINGS := {"done":"已完成", "decline":"你已谢绝", "cancel":"她已撤回", "expired":"已过期", "closed":"已结束"}

var _tab := HELP
var _collab := {}
var _prep := {}
var _plate := {}
var _pictures:={}
var _covers:=[]
var _book := []
var _current := 0
var _compare := 0
var _labels := {}
var _buttons := {}
var _foods := {}
var _paper := RichTextLabel.new()
var _orders := {}
var _pressed := {}
var _pending := ""


func setup(skin) -> void:
	mouse_force_pass_scroll_events = false
	_paper.bbcode_enabled = false
	_paper.context_menu_enabled = false
	_paper.selection_enabled = false
	_paper.mouse_force_pass_scroll_events = false
	_paper.add_theme_font_override("normal_font", skin._font)
	_paper.add_theme_font_size_override("normal_font_size", 15)
	_paper.add_theme_color_override("default_color", Color("#5b4231"))
	var sheet: StyleBoxFlat = skin._box(Color("#fff0c9"), Color("#f2d598"), 9)
	sheet.set_content_margin_all(10)
	_paper.add_theme_stylebox_override("normal", sheet)
	add_child(_paper)
	for food in skin.FOODS:
		_foods[food] = skin._buttons[food].icon
	for key in ["heading","detail","hint","status","a","b","name0","name1","pot0","pot1","side0","side1"]:
		var strong: bool = key in ["heading","a","b","name0","name1"]
		var label: Label = skin.make_label(15 if strong else 14, skin.GREEN if strong else skin.MUTED, strong)
		if key in ["hint","status"]:
			label.add_theme_font_size_override("font_size",13)
			label.horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
		if key == "status":
			label.add_theme_color_override("font_color",skin.AMBER)
		_labels[key] = label
		add_child(label)
	var titles := {"deliver":"递出这一篮", "decline":"谢绝邀请", "prev0":"上一个", "next0":"下一个", "prev1":"上一个", "next1":"下一个"}
	for key in NAV + STYLES:
		titles[key] = key
	for i in 4:
		titles["food%d" % i] = ""
	for i in 2:
		var image:=TextureRect.new()
		image.expand_mode=TextureRect.EXPAND_IGNORE_SIZE
		image.stretch_mode=TextureRect.STRETCH_KEEP_ASPECT_CENTERED
		image.mouse_filter=MOUSE_FILTER_IGNORE
		add_child(image)
		_covers.append(image)
	for key in titles:
		var b: Button = skin.make_button(titles[key],_click.bind(key),key == "deliver")
		b.toggle_mode = key in NAV
		b.button_down.connect(_remember.bind(key))
		if key in STYLES or key.begins_with("food"):
			b.texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
			b.icon_alignment = HORIZONTAL_ALIGNMENT_CENTER
			b.vertical_icon_alignment = VERTICAL_ALIGNMENT_TOP
			for state in ["normal","hover","pressed","disabled"]:
				b.get_theme_stylebox(state).content_margin_top = 6
			if key in STYLES:
				b.icon = _icon(key)
		_buttons[key] = b
		add_child(b)
	clear()


# Visible swatches are examples of the three layouts, never extra servings.
func _icon(style: String) -> Texture2D:
	var im := Image.create(24,16,false,Image.FORMAT_RGBA8)
	var rim := [Color("#265952"),Color("#92cfc4"),Color("#fff8de")]
	for i in 3:
		im.fill_rect(Rect2i(1+i,4+i,22-i*2,8-i*2),rim[i])
		im.fill_rect(Rect2i(3+i,2+i,18-i*2,12-i*2),rim[i])
	var palette := [Color("#eb6045"),Color("#efae33"),Color("#65a949")]
	var pieces := [[7,6,0],[10,5,1],[13,6,2],[6,8,2],[9,8,1],[12,8,0],[15,8,1]]
	if style == "花环":
		pieces = [[5,7,0],[7,5,2],[10,4,1],[13,5,0],[16,7,2],[13,9,1],[10,10,0],[7,9,2]]
	elif style == "双拼":
		pieces = [[5,6,0],[8,5,0],[5,8,0],[8,8,0],[13,5,1],[16,6,1],[13,8,1],[16,8,1]]
	for p in pieces:
		im.fill_rect(Rect2i(p[0],p[1],3,2),palette[p[2]])
	im.resize(72,48,Image.INTERPOLATE_NEAREST)
	return ImageTexture.create_from_image(im)


func clear() -> void:
	_pictures={}
	for c in _covers: c.texture=null
	hide()
	_tab = HELP
	_collab = {}
	_prep = {}
	_plate = {}
	_book = []
	_current = 0
	_compare = 0
	_pending = ""
	_pressed = {}
	_orders.clear()
	_paper.text = ""
	for label in _labels.values():
		label.text = ""
	for i in 4:
		var b: Button = _buttons["food%d" % i]
		b.text = ""
		b.icon = null


func update_view(view: Dictionary, published: Array,pictures:Dictionary={}) -> void:
	_pictures=pictures.duplicate()
	for c in _covers: c.texture=null
	var collab: Dictionary = view.get("collab",{})
	if collab.get("rev") != _collab.get("rev"):
		_labels.status.text = ""
	_collab = collab.duplicate(true)
	_prep = view.get("prep",{}).duplicate(true)
	_plate = view.get("dining",{}).get("plate",{}).duplicate(true)
	if published != _book:
		_book = published
		_current = maxi(_book.size()-1,0)
		_choose_reference()
	# An invitation may have been withdrawn while another page was open.
	if not invited() or _tab != HELP:
		_paper.text = ""
	for label in _labels.values():
		if label != _labels.status or _tab == BOOK:
			label.text = ""


func _choose_reference() -> void:
	_compare = maxi(_current-1,0)
	if _book.size() < 2:
		return
	if _current == 0:
		_compare = 1
	for i in _book.size():
		if i != _current and _book[i].recipe_id != "" and _book[i].recipe_id == _book[_current].parent_id:
			_compare = i
			return


func _remember(key: String) -> void:
	_pressed = _orders.get(key,{}).duplicate()


func _input(event: InputEvent) -> void:
	# Washing a vegetable can reveal a different task under the same cursor.
	if is_visible_in_tree() and event is InputEventMouseButton and event.double_click and event.pressed:
		if get_global_rect().has_point(event.position):
			get_viewport().set_input_as_handled()


func _click(key: String) -> void:
	if not is_visible_in_tree() or _pending != "" or _buttons[key].disabled or not _buttons[key].visible:
		return
	_labels.status.text = ""
	if key in NAV:
		_tab = NAV.find(key)
	elif key in ["prev0","next0","prev1","next1"] and _book.size() > 1:
		var step := -1 if key.begins_with("prev") else 1
		if key.ends_with("0"):
			_current = posmod(_current+step,_book.size())
			_choose_reference()
		else:
			_compare = posmod(_compare+step,_book.size())
			if _compare == _current:
				_compare = posmod(_compare+step,_book.size())
	elif _orders.has(key):
		if _pressed != _orders[key]:
			_labels.status.text = ERRORS.stale_revision
		elif _tab == HELP and not invited():
			_labels.status.text = ERRORS.missing_request
		else:
			_pending = _pressed.action
			order_requested.emit(_pressed.duplicate())
			return
	sync()


func show_result(result: Dictionary) -> void:
	if result.get("ok") == true:
		_labels.status.text = {"help":"这一步已完成。", "decline":"已谢绝这次邀请。", "arrange":"你的盘子已摆好。"}.get(_pending,"")
	else:
		_labels.status.text = ERRORS.get(result.get("error",""),"这次没有完成，请稍后再试。")
	_pending = ""


func invited() -> bool:
	var request: Dictionary = _collab.get("request",{})
	return request.get("kind") in TASKS and int(request.get("until",0)) > Time.get_unix_time_from_system()


func _place(c: Control, y: float, h: float, x := 0.0, w := -1.0) -> void:
	c.position = Vector2(x,y)
	c.size = Vector2(size.x-x if w < 0 else w,h)
	c.show()


func _line(key: String, value: String, y: float, x := 0.0, w := -1.0) -> void:
	_labels[key].text = value
	_place(_labels[key],y,25,x,w)


func _row(names: Array, y: float, h: float) -> void:
	var w := (size.x - (names.size()-1)*6.0) / names.size()
	for i in names.size():
		_place(_buttons[names[i]],y,h,i*(w+6.0),w)


func _enable(key: String, action: String, id: String, value := "") -> void:
	if id.is_empty() or not _collab.has("rev"):
		return
	var order := {"op":"prep", "action":action, "id":id, "rev":int(_collab.rev)}
	if not value.is_empty():
		order.value = value
	_orders[key] = order
	_buttons[key].disabled = not _pending.is_empty()


func sync() -> void:
	for child in get_children():
		child.hide()
	for b in _buttons.values():
		b.disabled = not _pending.is_empty()
	_orders.clear()
	_row(NAV,0,33)
	for i in NAV.size():
		_buttons[NAV[i]].set_pressed_no_signal(i == _tab)
	_place(_labels.status,size.y-25,25)
	match _tab:
		HELP: _invitation()
		MINE: _mine()
		BOOK: _versions()


func _message(text: String) -> void:
	if _paper.text != text:
		_paper.text = text
		_paper.scroll_to_line(0)
	_place(_paper,107,size.y-312)


func _invitation() -> void:
	if not invited():
		_line("heading","备餐台 · 暂无邀请",48)
		var last: Dictionary = _collab.get("last",{})
		var detail := "矿泉水需要帮忙时，会在这里留一张纸条。"
		if last.get("kind") in TASKS and last.get("action") in ENDINGS:
			detail = "上一次 · %s　%s　%s" % [TASKS[last.kind],ENDINGS[last.action],last.get("value","")]
		_line("detail",detail,75)
		var foods: Array = _prep.get("ingredients",[])
		if foods.is_empty():
			_message("这里可以帮忙递菜、清洗、分碟和摆盘。\n你也可以给自己接过来的菜挑一种摆法。")
			_row(STYLES,size.y-196,98)
			for key in STYLES:
				_buttons[key].disabled = true
			_line("hint","去「我的摆盘」查看自己的盘子。",size.y-92)
		else:
			_message("备餐台上 · " + str(_prep.get("stage","备料中")) + "\n她可以自行完成，也可以邀请你来帮忙。")
			_ingredients(foods,{})
		return
	var req: Dictionary = _collab.request
	var deadline := int(req.until)+int(Time.get_time_zone_from_system().bias)*60
	var clock := Time.get_datetime_dict_from_unix_time(deadline)
	var day := "明天 " if Time.get_date_string_from_unix_time(deadline) != Time.get_date_string_from_system() else ""
	_line("heading","矿泉水邀你%s　·　%s%02d:%02d 前" % [TASKS[req.kind],day,clock.hour,clock.minute],48)
	_line("detail","%d 份　%s" % [int(req.servings),req.get("name","") if req.get("name","") != "" else "、".join(req.ingredients)],75)
	var note: String = req.get("note","")
	_message(note if note != "" else HINTS[req.kind])
	if req.kind == "plate":
		_styles(req.id,req.options,"help")
	else:
		_ingredients(req.ingredients,req)
	_line("hint",HINTS[req.kind] if note != "" else "你可以只帮这一步。",size.y-94)
	if req.kind == "deliver":
		_row(["decline","deliver"],size.y-65,38)
		_enable("deliver","help",req.id)
	else:
		_place(_buttons.decline,size.y-65,38)
	_enable("decline","decline",req.id)


func _ingredients(foods: Array, req: Dictionary) -> void:
	var keys := []
	for i in mini(foods.size(),4):
		var food: String = foods[i]
		var key := "food%d" % i
		keys.append(key)
		var b: Button = _buttons[key]
		b.icon = _foods.get(food)
		b.disabled = true
		var caption := "已洗" if food in _prep.get("washed",[]) or _prep.get("stage") == "已清洗" else "备料"
		if food == _prep.get("side"):
			caption = "小碟"
		if req.get("kind") == "deliver":
			caption = "× %d" % int(req.servings)
		elif req.get("kind") in ["wash","split"] and food in req.options:
			caption = "洗净" if req.kind == "wash" else "分碟"
			_enable(key,"help",req.id,food)
		b.text = food + "\n" + caption
	if not keys.is_empty():
		_row(keys,size.y-196,98)


func _styles(id: String, options: Array, action: String) -> void:
	_row(STYLES,size.y-196,98)
	for style in STYLES:
		_buttons[style].disabled = true
		if style in options:
			_enable(style,action,id,style)


func _mine() -> void:
	var empty := _plate.is_empty()
	var packed: bool = _plate.get("packed",false)
	_line("heading",_plate.get("name","我的盘子"),48)
	var side: String = _plate.get("side","")
	var style: String = _plate.get("style","家常")
	_line("detail","还没有接过餐点。" if empty else "当前摆法 · %s　小碟 · %s" % [style,side if side != "" else "无"],75)
	if empty or packed:
		_message("在「餐桌互动」里接过她递来的菜后，可以在这里摆盘。" if empty else "这份菜还在餐盒里。去「餐桌互动」取出后再摆盘。")
		_styles("",[],"arrange")
	else:
		_message("选一种摆法装点自己的盘子。食材、分量和她的食谱都会保留。")
		_styles(_plate.id,STYLES,"arrange")
		_buttons.get(style,_buttons["家常"]).disabled = true
		_line("hint","点一下就能换摆法。",size.y-94)


func _versions() -> void:
	if _book.is_empty():
		_labels.status.text = ""
		_line("heading","还没有公开食谱",48)
		_line("detail","她分享过的食谱会出现在这里。",75)
		return
	var step := (size.y-87)/2
	for i in mini(2,_book.size()):
		var idx := _current if i == 0 else _compare
		var r: Dictionary = _book[idx]
		var y := 46+i*step
		var role := "查看"
		var pad:=0
		if _pictures.has(r.recipe_id):
			_covers[i].texture=_pictures[r.recipe_id]
			pad=72
			_place(_covers[i],y+46,62,0,62)
		if i == 1:
			role = "上版" if r.recipe_id != "" and r.recipe_id == _book[_current].parent_id else "对照"
		_line("a" if i == 0 else "b","%s　%d / %d" % [role,idx+1,_book.size()],y+4,0,size.x-159)
		if _book.size() > i+1:
			_place(_buttons["prev%d" % i],y,33,size.x-152,73)
			_place(_buttons["next%d" % i],y,33,size.x-73,73)
		_line("name%d" % i,"第 %d 版　%s" % [r.version,r.name],y+40,pad)
		_line("pot%d" % i,"主锅 · %s　%s" % [r.method,"、".join(r.ingredients)],y+69,pad)
		_line("side%d" % i,"小碟 · %s　　摆盘 · %s" % [r.side if r.side != "" else "无",r.style],y+97,pad)
	if _book.size() == 1:
		_labels.status.text = "只有一份公开食谱，暂时没有对照。"
		return
	var differences := []
	var fields := {"ingredients":"主料","method":"做法","side":"小碟","style":"摆盘"}
	for key in fields:
		if _book[_current][key] != _book[_compare][key]:
			differences.append(fields[key])
	_labels.status.text = "食材、做法与摆盘相同。" if differences.is_empty() else "差别在" + "、".join(differences) + "。"
