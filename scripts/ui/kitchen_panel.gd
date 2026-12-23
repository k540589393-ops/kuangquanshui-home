extends Control
## Local player view. The host validates every request and owns the kitchen state.
signal order_requested(order: Dictionary)

const FOODS := ["米饭", "面条", "鸡蛋", "豆腐", "蘑菇", "番茄", "草莓", "香蕉", "牛奶", "奶酪", "辣椒", "巧克力"]
const METHODS := ["拌", "煮", "炒", "煎"]
const TABS := ["冰箱补给", "配方建议", "餐桌与食谱", "餐桌互动", "一起备餐"]
const INK := Color("#214550")
const GREEN := Color("#146d61")
const DARK := Color("#16554f")
const MUTED := Color("#506d70")
const AMBER := Color("#91491c")
const CREAM := Color("#fffdf6")
const HONEY := Color("#ffdb90")
const XP := [0,40,90,150,220,300,390,490,600,720]
const ERRORS := {
	"kitchen_unavailable": "厨房暂不可用，稍后再试。", "invalid_supply": "请重新选择食材和数量。",
	"stale_recipe": "食谱或库存已变，预选已清除。",
	"stock_full": "有食材已达库存上限，请减少数量。", "fridge_full": "熟食区已满，稍后再送餐吧。",
	"invalid_recipe": "请选择一至四种不同食材和一种做法。",
	"write_failed": "暂时无法保存，本次没有送达。", "invalid_operation": "这次操作未生效。",
}
# The same ten-pixel ingredient illustrations as the offline design sheet.
const PIXELS := [
	"...dd.d.../..dhWhdd../.dWWWWWhd./dWhWWWhWhd/dhhhhhhhhd/dbbbbbbbbd/.dttbbttd./..dbbbbd../...dddd...",
	"......d..d/....dd.dd./..dd.dd.../.dyYyYyYd./dYyYyYyYyd/dbbbbbbbbd/.dtbbttbd./..dbbbbd../...dddd...",
	"....ddd.../..ddwwwd../.dwwwWwwd./.dwwYYywd./dwwYYYYywd/dwwyYYywwd/.dwwywwwd./..ddwwdd../....dd....",
	".....dd.../...ddwwdd./.ddwwwwwwd/dwwwwwwhhd/dhhwwwWhhd/dWWhhWWhhd/dWWWWWhhd./.ddWWWdd../...ddd....",
	"...dddd.../..drrRrd../.drwrRwwd./drwwrrrrRd/drrrwwrRRd/.dddddddd./...dwwd.../...dwWd.../..dwwWWd../...dddd...",
	".....g..g./...ggGgg../..ddgGgdd./.drorgrrRd/droorrrrRd/drrrrrrRRd/drrrRrrRRd/.drrRRRRd./..dddddd..",
	"..g..g..g./...ggGgg../.ddGGgGGd./drrrRrrrrd/dryrrryrRd/.drryrRRd./.dryrrRRd./..drRyRd../...dRRd.../....dd....",
	"......dg../......dYd./......dYd./.....dwyyd/....dwwyyd/...dwwyyyd/dddwyyyyd./dyyyyyod../.dyoood.../..dddd....",
	"..dddddd../..dbbbbd../.dtwtttbd./dwwwwwwbbd/dwwwwwWttd/dbbbbbbbtd/dbbwwbbttd/dwbbbbWttd/dwwwwwWttd/.dddddddd.",
	".......dd./.....ddYd./...ddYYYyd/..dYYwYYYd/ddYYYyyyyd/dyyyyoyyyd/dyoyyyyoyd/dyyyyoyyyd/.dddddddd.",
	"......ggg./.....g..G./....drRRd./....drorRd/...drrorRd/...drrrRd./..drrRRd../.drRRdd.../drdd....../dd........",
	"....dddd../...dcCOCd./..dcCOcOd./.ddOdCOCd./.dcCOdOd../dcOOccCd../dOgdcccd../.dgggdd.../..ddd.....",
]
const COLORS := {
	"d":"#684536", "w":"#fffefa", "h":"#e2d4ad", "W":"#eed9b8", "b":"#3e939e", "t":"#85c5c2",
	"Y":"#ffdf53", "y":"#f2b932", "r":"#fc6450", "R":"#c6342a", "o":"#ff9c42", "g":"#6ba842",
	"G":"#43814c", "O":"#59392a", "c":"#a7603a", "C":"#cf8757",
}

var capture_blocked := false
var _card := Panel.new()
var _font := SystemFont.new()
var _bold := SystemFont.new()
var _buttons := {}
var _labels := {}
var _selected: Array[String] = []
var _tab := 0
var _amount := 1
var _method := "炒"
var _pending := ""
var _available := false
var _stock := {}
var _lines: Array[String] = []
var _page := 0
var _progress := ProgressBar.new()
var _dining := preload("dining_panel.gd").new()
var _prep := preload("prep_panel.gd").new()
var _tab_idle: StyleBox
var _tab_invited: StyleBox
var _sources := {}
var _published := {}
var _pictures := {}
var _thumbnails := []
var _refill := {}


func _box(fill: Color, edge: Color, radius := 8) -> StyleBoxFlat:
	var sb := StyleBoxFlat.new()
	sb.bg_color = fill
	sb.border_color = edge
	sb.set_border_width_all(1)
	sb.set_corner_radius_all(radius)
	return sb


func _icon(sprite: String) -> Texture2D:
	var image := Image.create(10, 10, false, Image.FORMAT_RGBA8)
	var rows := sprite.split("/")
	for y in rows.size():
		for x in rows[y].length():
			var ch: String = rows[y][x]
			if ch != ".":
				image.set_pixel(x, y, Color(COLORS[ch]))
	image.resize(30, 30, Image.INTERPOLATE_NEAREST)
	return ImageTexture.create_from_image(image)


func _label(key: String, pt: int, ink := INK, bold := false) -> Label:
	var label := make_label(pt, ink, bold)
	_card.add_child(label)
	_labels[key] = label
	return label


func make_label(pt: int, ink := INK, bold := false) -> Label:
	var label := Label.new()
	label.mouse_filter = MOUSE_FILTER_IGNORE
	label.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	label.clip_text = true
	label.text_overrun_behavior = TextServer.OVERRUN_TRIM_ELLIPSIS
	label.add_theme_color_override("font_color", ink)
	label.add_theme_font_override("font", _bold if bold else _font)
	label.add_theme_font_size_override("font_size", pt)
	return label


func _button(key: String, title: String, action: Callable, primary := false) -> Button:
	var b := make_button(title, action, primary)
	_card.add_child(b)
	_buttons[key] = b
	return b


func make_button(title: String, action: Callable, primary := false) -> Button:
	var b := Button.new()
	b.text = title
	b.focus_mode = FOCUS_NONE
	b.mouse_force_pass_scroll_events = false
	b.clip_text = true
	b.add_theme_font_override("font", _bold if primary else _font)
	b.add_theme_font_size_override("font_size", 14)
	b.add_theme_stylebox_override("normal", _box(GREEN, GREEN) if primary else _box(CREAM, Color("#cddcd5")))
	b.add_theme_stylebox_override("hover", _box(DARK, DARK) if primary else _box(Color("#ecf6ef"), GREEN))
	b.add_theme_stylebox_override("pressed", _box(Color("#d9f1e6"), GREEN))
	b.add_theme_stylebox_override("disabled", _box(Color("#ecf0ea"), Color("#d8dfd8")))
	b.add_theme_stylebox_override("hover_pressed", b.get_theme_stylebox("pressed"))
	for state in ["font_color","font_hover_color","font_hover_pressed_color","font_pressed_color","font_disabled_color"]:
		b.add_theme_color_override(state, CREAM if primary else INK)
	b.add_theme_color_override("font_pressed_color", DARK)
	b.add_theme_color_override("font_hover_pressed_color", DARK)
	b.add_theme_color_override("font_disabled_color", MUTED)
	b.pressed.connect(action)
	return b


func _ready() -> void:
	hide()
	mouse_filter = MOUSE_FILTER_STOP
	mouse_force_pass_scroll_events = false
	_font.font_names = PackedStringArray(["PingFang SC", "Noto Sans CJK SC"])
	_bold.font_names = _font.font_names
	_bold.font_weight = 650
	var outer := _box(CREAM, Color("#d3e1d6"), 16)
	outer.shadow_size = 12
	outer.shadow_color = Color(0.05,0.14,0.16,0.2)
	outer.shadow_offset = Vector2(0,5)
	_card.add_theme_stylebox_override("panel", outer)
	_card.mouse_filter = MOUSE_FILTER_IGNORE
	add_child(_card)
	var banner := Panel.new()
	banner.name = "Banner"
	var style := _box(DARK, DARK, 16)
	style.corner_radius_bottom_left = 0
	style.corner_radius_bottom_right = 0
	banner.add_theme_stylebox_override("panel", style)
	banner.mouse_filter = MOUSE_FILTER_IGNORE
	_card.add_child(banner)
	_label("title",20,CREAM,true).text = "矿泉水的厨房"
	_label("level",15,HONEY,true)
	_label("xp",13,CREAM).horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_progress.show_percentage = false
	_progress.mouse_filter = MOUSE_FILTER_IGNORE
	_progress.add_theme_stylebox_override("background", _box(Color("#43766b"), Color("#43766b"),3))
	_progress.add_theme_stylebox_override("fill", _box(HONEY,HONEY,3))
	_card.add_child(_progress)
	_button("close", "关闭", dismiss)
	for i in TABS.size():
		_button(TABS[i], TABS[i], _select_tab.bind(i)).toggle_mode = true
	_tab_idle = _buttons[TABS[4]].get_theme_stylebox("normal")
	_tab_invited = _box(Color("#fff0c9"),Color("#e8ba69"))
	for i in FOODS.size():
		var food: String = FOODS[i]
		var b := _button(food, food, _choose.bind(food))
		b.toggle_mode = true
		b.texture_filter = CanvasItem.TEXTURE_FILTER_NEAREST
		b.icon = _icon(PIXELS[i])
		b.add_theme_constant_override("h_separation", 6)
		for variant_name in ["normal","hover","pressed","disabled"]:
			b.get_theme_stylebox(variant_name).content_margin_left = 9
	for method in METHODS:
		_button(method, method, _select_method.bind(method)).toggle_mode = true
	_button("less","−",_adjust.bind(-1))
	_button("more","＋",_adjust.bind(1))
	_button("meal","留一份简餐",_submit.bind("meal"))
	_button("cancel_refill","取消预选",_cancel_refill)
	_button("send","送到冰箱",_send,true)
	_button("before","上一页",_flip.bind(-1))
	_button("after","下一页",_flip.bind(1))
	_label("info",14,GREEN,true)
	_label("count",13,MUTED).horizontal_alignment = HORIZONTAL_ALIGNMENT_RIGHT
	_label("amount",15,INK,true).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	_label("status",13,AMBER)
	_label("help",13,MUTED).horizontal_alignment = HORIZONTAL_ALIGNMENT_CENTER
	for i in 4:
		var thumb:=TextureRect.new()
		thumb.expand_mode=TextureRect.EXPAND_IGNORE_SIZE
		thumb.stretch_mode=TextureRect.STRETCH_KEEP_ASPECT_CENTERED
		thumb.mouse_filter=MOUSE_FILTER_IGNORE
		_card.add_child(thumb)
		_thumbnails.append(thumb)
		_label("head%d" % i,14,GREEN,true)
		_label("detail%d" % i,14)
		_button("refill%d" % i,"照这版补料",_preview_refill.bind(i))
	_card.add_child(_dining)
	_dining.setup(self)
	_dining.order_requested.connect(_submit_interaction.bind(3))
	_card.add_child(_prep)
	_prep.setup(self)
	_prep.order_requested.connect(_submit_interaction.bind(4))
	get_viewport().size_changed.connect(_arrange)
	visibility_changed.connect(_visibility)


func _visibility() -> void:
	if not is_visible_in_tree():
		dismiss()


func present(view: Dictionary) -> void:
	if not visible:
		_tab = 0
		_page = 0
		_amount = 1
		_method = "炒"
		capture_blocked = true
		show()
	update_view(view)


func show_notice(route: String) -> void:
	# Navigation only. Opening an invitation never accepts it or seats a guest.
	if not visible or not _available:
		return
	match route:
		"prep":
			_select_tab(4)
			_prep._click("备餐邀请")
		"invite", "offer":
			_select_tab(3)
			_dining._click("邀约" if route == "invite" else "我的餐垫")


func dismiss() -> void:
	_available = false
	_published.clear()
	_pictures.clear()
	for thumb in _thumbnails: thumb.texture=null
	_refill = {}
	_sources.clear()
	_dining.clear()
	_prep.clear()
	_buttons[TABS[4]].add_theme_stylebox_override("normal",_tab_idle)
	_selected.clear()
	_stock.clear()
	_lines.clear()
	_pending = ""
	for key in ["level","xp","status","info","count","amount","help"]:
		_labels[key].text = ""
	for i in 4:
		_labels["head%d" % i].text = ""
		_labels["detail%d" % i].text = ""
	for food in FOODS:
		_buttons[food].text = food
		_buttons[food].set_pressed_no_signal(false)
	_progress.value = 0
	if visible:
		hide()
		# The previous frame can still be captured until the renderer draws again.
		if not RenderingServer.frame_post_draw.is_connected(_after_draw):
			RenderingServer.frame_post_draw.connect(_after_draw, CONNECT_ONE_SHOT)


func _after_draw() -> void:
	capture_blocked = visible


func _input(event: InputEvent) -> void:
	if visible and event is InputEventKey and event.pressed and event.keycode == KEY_ESCAPE:
		get_viewport().set_input_as_handled()
		dismiss()


func _place(c: Control, x: float, y: float, w: float, h: float) -> void:
	c.position = Vector2(x,y)
	c.size = Vector2(w,h)


func _arrange() -> void:
	if not visible:
		return
	var screen := get_viewport_rect().size
	var compact := screen.x < 520 and screen.y > screen.x
	var width := 352 if compact else 560
	var height := 612 if compact else 546
	var unit := clampf(minf((screen.x-18)/width, (screen.y-28)/height), 0.1, maxf(1.0,screen.y/1140.0))
	_card.scale = Vector2.ONE * unit
	_card.size = Vector2(width,height)
	size = (_card.size * unit).ceil()
	position = ((screen - size) / 2).floor()
	if screen.x > 2 * size.x + 64:
		position.x = floorf(screen.x - size.x - 28)
	_place(_card.get_node("Banner"),0,0,width,76)
	_place(_labels.title,18,7,width-102,32)
	_place(_buttons.close,width-76,8,58,30)
	_place(_labels.level,18,40,100,25)
	_place(_labels.xp,width-142,41,124,24)
	_place(_progress,120,50,width-264,7)
	var inner := width - 36
	for i in TABS.size():
		var w := (inner - 6.0*(TABS.size()-1)) / TABS.size()
		_buttons[TABS[i]].text = "餐桌食谱" if compact and i == 2 else TABS[i]
		_buttons[TABS[i]].add_theme_font_size_override("font_size", 13 if compact else 14)
		_place(_buttons[TABS[i]],18+i*(w+6),88,w,36)
	_place(_dining,18,136,inner,height-152)
	_place(_prep,18,136,inner,height-152)
	_place(_labels.info,18,132,inner-90,26)
	_place(_labels.count,width-108,132,90,26)
	var cols := 3 if compact else 4
	var cell := (inner-8.0*(cols-1))/cols
	for i in FOODS.size():
		_place(_buttons[FOODS[i]],18+(i%cols)*(cell+8),164+floori(float(i)/cols)*66,cell,58)
	var y := height - 180
	for i in METHODS.size():
		var w := (inner-18)/4.0
		_place(_buttons[METHODS[i]],18+i*(w+6),y,w,36)
	_place(_buttons.less,18,y,38,36)
	_place(_labels.amount,56,y,86,36)
	_place(_buttons.more,142,y,38,36)
	_place(_buttons.meal,width-151,y,133,36)
	_place(_buttons.cancel_refill,width-151,y,133,36)
	_place(_labels.status,18,y+44,inner,26)
	_place(_buttons.send,18,y+78,inner,42)
	_place(_labels.help,12,height-48,width-24,34)
	for i in 4:
		var top := 164 + i * (78 if compact else 64)
		_place(_thumbnails[i],18,top+4,46,46)
		_place(_labels["head%d" % i],18,top,inner,24)
		_place(_labels["detail%d" % i],18,top+24,inner,46 if compact else 35)
		_place(_buttons["refill%d" % i],width-110,top+11,92,36)
	_place(_buttons.before,18,y+78,inner/2.0-4,40)
	_place(_buttons.after,width/2.0+4,y+78,inner/2.0-4,40)
	_sync()


func _select_tab(index: int) -> void:
	if _tab != index:
		_tab = index
		_refill = {}
		_page = 0
		_selected.clear()
		_labels.status.text = ""
	_sync()


func _choose(food: String) -> void:
	if not _refill.is_empty():
		return
	_labels.status.text = ""
	if food in _selected:
		_selected.erase(food)
	elif _tab == 1 and _selected.size() >= 4:
		_labels.status.text = "一份建议最多四种食材，先点掉一种再换。"
	else:
		_selected.append(food)
	_sync()


func _select_method(method: String) -> void:
	_method = method
	_labels.status.text = ""
	_sync()


func _adjust(by: int) -> void:
	_amount = clampi(_amount + by, 1, 99)
	_labels.status.text = ""
	_sync()


func _flip(by: int) -> void:
	_page += by
	_sync()


# A single serving needs one unit of each different ingredient. The preview
# keeps only the public recipe identity and never reads private notes.
func _public_recipe(recipe: Dictionary) -> Dictionary:
	var row:={
		"name":recipe.get("name",""), "ingredients":recipe.get("ingredients",[]).duplicate(),
		"method":recipe.get("method",""), "side":recipe.get("side",""), "style":recipe.get("style","家常"),
		"recipe_id":recipe.get("recipe_id",""), "parent_id":recipe.get("parent_id",""), "version":int(recipe.get("version",1)),
	}
	if recipe.has("shopping"):
		row.shopping_token=recipe.shopping.token
		row.listed=recipe.shopping.missing.duplicate()
	return row


func _missing(recipe: Dictionary, stock: Dictionary) -> Array[String]:
	var missing: Array[String] = []
	for food in recipe.get("listed",recipe.ingredients + [recipe.side]):
		if food in FOODS and stock.get(food,0) == 0 and food not in missing:
			missing.append(food)
	return missing


func _preview_refill(row: int) -> void:
	var recipe: Dictionary = _published.get(_page*4+row,{})
	if _tab != 2 or recipe.is_empty() or not _pending.is_empty():
		return
	var missing := _missing(recipe,_stock)
	if missing.is_empty():
		return
	_refill = recipe
	_tab = 0
	_amount = 1
	_selected = missing
	_labels.status.text = "缺 " + "、".join(missing) + "，各补 1 份。"
	_sync()


func _cancel_refill() -> void:
	_refill = {}
	_selected.clear()
	_labels.status.text = ""
	_sync()


# The host also calls this immediately before supply. A deferred view refresh
# must not let a stale selection buy duplicates after stock or sharing changes.
func matches_refill(snapshot: Dictionary) -> bool:
	if _refill.is_empty():
		return true
	if snapshot.get("available") != true or _amount != 1 or not snapshot.get("stock") is Dictionary:
		return false
	if _missing(_refill,snapshot.stock) != _selected:
		return false
	for recipe in snapshot.get("recipes",[]):
		if _public_recipe(recipe) == _refill:
			return true
	return false


func _send() -> void:
	_submit("supply" if _tab == 0 else "suggest")


func _submit(op: String) -> void:
	if not is_visible_in_tree() or not _pending.is_empty() or not _available:
		return
	var order := {"op":op}
	match op:
		"supply":
			if _tab != 0 or _selected.is_empty():
				return
			var items := {}
			for food in _selected:
				items[food] = _amount
			order["items"] = items
			if _refill.has("shopping_token"): order.shopping_token=_refill.shopping_token
		"suggest":
			if _tab != 1 or _selected.is_empty() or _selected.size() > 4:
				return
			order["ingredients"] = _selected.duplicate()
			order["method"] = _method
		"meal":
			if _tab != 0:
				return
		_:
			return
	_pending = op
	_sync()
	order_requested.emit(order)


func _submit_interaction(order: Dictionary, tab: int) -> void:
	if _tab == tab and is_visible_in_tree() and _available and _pending.is_empty():
		_pending = order.op
		_sync()
		order_requested.emit(order)


func show_result(result: Dictionary) -> void:
	if _pending.is_empty() or not visible:
		return
	var op := _pending
	_pending = ""
	if op == "supply" and not _refill.is_empty():
		_refill = {}
		_selected.clear()
	if op == "dining":
		_dining.show_result(result)
	elif op == "prep":
		_prep.show_result(result)
	elif result.get("ok") == true:
		if op != "meal":
			_selected.clear()
		_labels.status.text = {"meal":"家常简餐已放进冰箱。","supply":"食材已放进冰箱。","suggest":"配方建议已留下。"}[op]
	else:
		_labels.status.text = ERRORS.get(result.get("error",""), "没有送达，请稍后再试。")
	_sync()


func _mix(info: Dictionary) -> String:
	var foods: Array = info.get("ingredients", [])
	var method := str(info.get("method",""))
	var side := str(info.get("side",""))
	var main := foods.duplicate()
	main.erase(side)
	var mix := (method + " · " if method in METHODS else "") + "、".join(main)
	return mix if side.is_empty() else mix + "　小碟 " + side


func _recipes(view: Dictionary) -> void:
	_lines.clear()
	var prep: Dictionary = view.get("prep", {})
	var pot: Dictionary = view.get("pot", {})
	var last: Dictionary = view.get("last", {})
	var eating: Dictionary = view.get("eating", {})
	if not prep.is_empty():
		_lines.append("备餐台　%s\n%s" % [prep.get("stage",""), _mix(prep)])
	if not pot.is_empty():
		_lines.append("灶台　%s\n%s" % [pot.get("stage",""), _mix(pot)])
	if not eating.is_empty():
		_lines.append("用餐中\n" + str(eating.get("name","")))
	if not last.is_empty():
		_lines.append("最近出锅　%s　＋%d 经验\n%s　%s" % [
			last.get("quality",""),int(last.get("xp_gain",0)),last.get("name",""),last.get("reason","")])
	if view.has("corner"):
		_lines.append("桌角留着一只%s%s" % [view.corner.pattern,view.corner.form])
	for key in ["plates", "stored"]:
		var dishes: Array = view.get(key, [])
		var place := "餐桌" if key == "plates" else "冰箱熟食"
		if dishes.is_empty():
			_lines.append(place + "\n暂无餐点")
		for dish in dishes:
			var halves := int(dish.get("halves", 0))
			var portions := "半份" if halves == 1 else ("%d 份" % (halves * 0.5))
			var origin: String = {"guest":"你留的", "resident":"她做的", "legacy":"原有", "simple":"简餐"}.get(dish.get("origin",""), "")
			var detail: String = dish.get("name","")
			if dish.get("side","") != "":
				detail += "　小碟 " + dish.side
			if dish.has("vessel"):
				detail += "　" + dish.vessel.pattern + dish.vessel.form
			if dish.has("style"):
				detail += "　" + dish.style + "摆盘"
			_lines.append("%s　%s　%s　%s\n%s" % [place, portions, origin, dish.get("quality",""), detail])
	var suggestion: Dictionary = view.get("suggestion", {})
	if not suggestion.is_empty():
		var source := "你留下的建议" if suggestion.get("author") == "guest" else "原有配方建议"
		_lines.append(source + "\n" + _mix(suggestion))
	var recipes: Array = view.get("recipes", [])
	if recipes.is_empty():
		_lines.append("分享的食谱\n还没有公开的食谱。")
	for recipe in recipes:
		if recipe.get("method") in METHODS and recipe.get("ingredients") is Array:
			_published[_lines.size()] = _public_recipe(recipe)
			if recipe.has("cover"):
				var img:=Image.new()
				if img.load_png_from_buffer(Marshalls.base64_to_raw(recipe.cover))==OK:
					_pictures[recipe.recipe_id]=ImageTexture.create_from_image(img)
		var tag := "第 %d 版" % int(recipe.version) if recipe.has("version") else "分享的食谱"
		if recipe.has("shopping"): tag="缺料单 · "+tag
		_lines.append("%s　%s\n%s" % [tag,recipe.get("name",""),_mix(recipe)])


func update_view(view: Dictionary) -> void:
	if not visible:
		return
	if not _available:
		_labels.status.text = ""
	_available = view.get("available") == true
	_stock.clear()
	_lines.clear()
	_sources.clear()
	_published.clear()
	_pictures.clear()
	for thumb in _thumbnails: thumb.texture=null
	if not matches_refill(view):
		_refill = {}
		_selected.clear()
		_labels.status.text = ERRORS.stale_recipe
	if _available:
		_sources = view.get("stock_sources", {}).duplicate(true)
		_dining.update_view(view.get("dining", {}))
		var level := clampi(int(view.get("level",1)), 1, 10)
		var xp := int(view.get("xp",0))
		var next := int(view.get("next_xp",XP[mini(level,9)]))
		var start := int(XP[level-1])
		_labels.level.text = "厨艺  Lv. %d" % level
		_labels.xp.text = "已满级" if level == 10 else "%d / %d 经验" % [xp,next]
		_progress.value = 100.0 if level == 10 else 100.0 * (xp-start) / maxi(next-start,1)
		for food in FOODS:
			_stock[food] = int(view.get("stock",{}).get(food,0))
		_recipes(view)
		_prep.update_view(view, _published.values(),_pictures)
	else:
		_dining.clear()
		_prep.clear()
		_selected.clear()
		_tab = 0
		_pending = ""
		_labels.level.text = "厨房未连接"
		_labels.xp.text = ""
		_progress.value = 0
		_labels.status.text = ERRORS.kitchen_unavailable
	_arrange()


func _sync() -> void:
	var browsing := _tab == 2
	var dining := _tab == 3
	var preview := not _refill.is_empty()
	_dining.visible = dining
	if dining:
		_dining.sync()
	_buttons[TABS[4]].add_theme_stylebox_override("normal",_tab_invited if _prep.invited() else _tab_idle)
	_prep.visible = _tab == 4
	if _prep.visible:
		_prep.sync()
	var locked := not _pending.is_empty() or not _available
	for i in TABS.size():
		var b: Button = _buttons[TABS[i]]
		b.set_pressed_no_signal(i == _tab)
		b.disabled = locked
	for food in FOODS:
		var b: Button = _buttons[food]
		b.visible = _tab < 2
		b.text = food + ("\n× %d" % _stock[food] if _available else "\n—")
		b.set_pressed_no_signal(food in _selected)
		b.disabled = locked or (preview and food not in _selected)
		b.mouse_filter = MOUSE_FILTER_IGNORE if preview else MOUSE_FILTER_STOP
	for method in METHODS:
		var b: Button = _buttons[method]
		b.visible = _tab == 1
		b.set_pressed_no_signal(method == _method)
		b.disabled = locked
	for key in ["meal","less","more"]:
		_buttons[key].visible = _tab == 0 and not preview
	_buttons.cancel_refill.visible = preview
	_buttons.cancel_refill.disabled = locked
	_buttons.meal.disabled = locked
	_buttons.less.disabled = locked or _amount <= 1
	_buttons.more.disabled = locked or _amount >= 99
	_labels.amount.visible = _tab == 0
	_labels.amount.text = "各 %d 份" % _amount
	_labels.status.visible = _tab < 2
	_buttons.send.visible = _tab < 2
	_buttons.send.disabled = locked or _selected.is_empty()
	_buttons.send.text = "把食材放进冰箱" if _tab == 0 else "留下这份配方建议"
	if preview:
		_buttons.send.text = "确认补齐 %d 种食材（各 1 份）" % _selected.size()
	if not locked and not _selected.is_empty() and _labels.status.text.is_empty():
		if _tab == 0:
			_labels.status.text = "准备补给 %d 种，共 %d 份。" % [_selected.size(),_selected.size()*_amount]
		else:
			_labels.status.text = _method + " · " + "、".join(_selected)
	for key in ["info", "count", "help"]:
		_labels[key].visible = _tab < 3
	if _tab < 3:
		_labels.info.text = ["点选要补充的食材","选一至四种食材和做法","厨房近况与分享"][_tab]
	_labels.count.text = "已选 %d 种" % _selected.size()
	if _tab < 3:
		_labels.help.text = ["数字为现有库存，每种上限 99 份。","建议不会开火，是否采纳由她决定。","一起备餐里可以对照她分享的食谱。"][_tab]
	if preview:
		_labels.info.text = "一份 · " + str(_refill.name)
		_labels.help.text = "只补冰箱里缺少的食材。"
	elif _tab == 0 and _selected.size() == 1 and _sources.has(_selected[0]):
		var source: Dictionary = _sources[_selected[0]]
		_labels.help.text = "%s · 初始 %d  你补给 %d  原有 %d" % [_selected[0],source.get("initial",0),source.get("guest",0),source.get("legacy",0)]
		if source.get("shop",0)>0: _labels.help.text+="  小店 %d"%source.shop
	_buttons.before.visible = browsing
	_buttons.after.visible = browsing
	var pages := maxi(ceili(_lines.size()/4.0), 1)
	_page = clampi(_page, 0, pages - 1)
	if browsing:
		_labels.count.text = "%d / %d 页" % [_page+1,pages]
	_buttons.before.disabled = _page == 0
	_buttons.after.disabled = _page >= pages - 1
	for i in 4:
		var idx := _page*4+i
		var head: Label = _labels["head%d" % i]
		var detail: Label = _labels["detail%d" % i]
		head.visible = browsing and idx < _lines.size()
		detail.visible = head.visible
		var refill: Button = _buttons["refill%d" % i]
		refill.visible = head.visible and _published.has(idx)
		var thumb:TextureRect=_thumbnails[i]
		thumb.texture=_pictures.get(_published.get(idx,{}).get("recipe_id",""))
		thumb.visible=refill.visible and thumb.texture!=null
		var pad:=54 if thumb.visible else 0
		head.position.x=18+pad
		detail.position.x=18+pad
		var width := _card.size.x - 36 - pad - (100 if refill.visible else 0)
		head.size.x = width
		detail.size.x = width
		if refill.visible:
			var enough := _missing(_published[idx],_stock).is_empty()
			refill.text = "食材已齐" if enough else ("查看缺料单" if _published[idx].has("listed") else "照这版补料")
			refill.disabled = locked or enough
		if head.visible:
			var fields := _lines[idx].split("\n",true,1)
			head.text = fields[0]
			detail.text = fields[1]
		else:
			head.text = ""
			detail.text = ""
