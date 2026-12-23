extends Control
## A local fitting sheet. Until Save, every click re-renders a candidate from
## the same revision. Closing, losing privacy or a newer choice drops the draft.
signal preview_requested(state: Dictionary)
signal closed
signal turned(delta:float)
signal frame_requested(room_id: String)

const Looks := preload("res://scripts/integrations/appearance.gd")
const NAMES := {"architecture":"建筑","furniture":"家具","person":"人物","outfit":"服装","light":"光照"}
const INKS := {"architecture":["墙面","梁柱","地板"],"furniture":["木料","软装","点缀"],
	"person":["头发","发梢","发饰"],"outfit":["主色","拼色","滚边"],"light":["主光","补光","环境"]}
const TINTS := ["#273951","#3a6497","#4ba3b7","#80ccb8","#cae8d1","#fff4da","#ffce74","#d98153",
	"#59374e","#88568c","#b7a9ec","#d76b8a","#ffb1b4","#ead1b3","#ae764b","#5d453a"]
const MOTIFS := ["素色","条纹","海浪","星星"]
const INK := Color("#183951")
const TEAL := Color("#176d70")
const SOFT := Color("#e4f3ee")
const SUB := Color("#537078")
const PAPER := Color("#fffaf0")
const BORDER := Color("#dee3d9")
const CORAL := Color("#af553a")
const CARD := Vector2(414,664)

var capture_blocked := false
var _model: Looks
var _base := {}
var _room := ""
var _changes := {}
var _draft := {}
var _slot := ""
var _colors := []
var _pattern := 0
var _brush := 0
var _edited := false
var _font := SystemFont.new()
var _bold := SystemFont.new()
var _sheet := Panel.new()
var _buttons := {}
var _status: Label
var _editor := Control.new()
var _hint := Control.new()
var _closet := Panel.new()
var _fitting := false
var _quick:=Panel.new()
var _page:=0
var _turning:=false
var _rng:=RandomNumberGenerator.new()
const SETS := [
	[
		["发型",["晴蓝","齐刘海","蓝鲸","缎带"],["8fb8e4","afd8ce","5579ac","eca695"],
			[{"person":"sea","hair":"base"},{"person":"sea","hair":"bob156"},{"person":"moonhair","hair":"base"},{"person":"sketch","hair":"base"}]],
		["衣裙",["围裙","浅紫","木扣","披肩"],["8abadd","c6ade1","c7a576","768bc9"],
			[{"outfit":"apron","blouse":"base","skirt":"base"},{"outfit":"apron","blouse":"puff155","skirt":"wrap155"},{"outfit":"toggle","blouse":"base","skirt":"base"},{"outfit":"cape","blouse":"base","skirt":"base"}]],
		["鞋子",["原款","藏蓝","海沫","蓝扣"],["d4ae89","546789","91decf","709ebc"],
			[{"shoes":"base","anklet":"base"},{"shoes":"navy","anklet":"base"},{"shoes":"base","anklet":"foam154"},{"shoes":"navy","anklet":"foam154"}]]
	],[
		["建筑",["海盐","藏画仓","暖杏","和室"],["91ccbf","b68463","f2bd86","ab885b"],
			[{"architecture":"sea"},{"architecture":"barn"},{"architecture":"alcove"},{"architecture":"lattice"}]],
		["家具",["原木","胡桃","薄荷","星夜"],["efc185","916951","9ad8bf","616f99"],
			[{"furniture":"sea"},{"furniture":"walnut"},{"furniture":"sherbet"},{"furniture":"midnight"}]],
		["地毯",["随家具","胡桃","薄荷","星夜"],["e8cca0","916951","9ad8bf","616f99"],
			[{"rug":"match"},{"rug":"walnut"},{"rug":"sherbet"},{"rug":"midnight"}]],
		["全屋光照",["白昼","晨曦","落日","月光"],["ffe1a4","f4b9be","ef9657","758dcc"],
			[{"light":"sea"},{"light":"dawn"},{"light":"sunset"},{"light":"moon"}]]
	]
]
var _captions:Array[Label]=[]


func _box(color: Color, edge: Color, radius := 10) -> StyleBoxFlat:
	var box := StyleBoxFlat.new()
	box.bg_color = color
	box.set_corner_radius_all(radius)
	box.border_color = edge
	box.set_border_width_all(1)
	return box


func _place(node: Control, parent: Control, x: int, y: int, w: int, h: int) -> void:
	parent.add_child(node)
	node.position = Vector2(x,y)
	node.size = Vector2(w,h)


func _label(parent: Control, value: String, x: int, y: int, w: int, pt := 14, ink := INK, bold := false) -> Label:
	var text := Label.new()
	text.text = value
	text.mouse_filter = MOUSE_FILTER_IGNORE
	text.add_theme_font_override("font", _bold if bold else _font)
	text.add_theme_font_size_override("font_size",pt)
	text.add_theme_color_override("font_color",ink)
	text.vertical_alignment = VERTICAL_ALIGNMENT_CENTER
	_place(text,parent,x,y,w,30)
	return text


func _paint(b: Button, fill: Color, ink: Color, edge: Color) -> void:
	b.add_theme_stylebox_override("normal",_box(fill,edge))
	b.add_theme_stylebox_override("hover",_box(fill.lerp(Color("#69bbaa"),0.17),TEAL))
	b.add_theme_stylebox_override("pressed",_box(fill.darkened(0.08),TEAL))
	b.add_theme_stylebox_override("focus",StyleBoxEmpty.new())
	for key in ["font_color","font_hover_color","font_focus_color","font_pressed_color"]:
		b.add_theme_color_override(key,ink)


func _button(parent: Control, id: String, value: String, action: Callable, x: int, y: int, w: int, h := 36, pt := 15) -> Button:
	var b := Button.new()
	b.add_theme_font_override("font",_bold)
	b.add_theme_font_size_override("font_size",pt)
	b.mouse_default_cursor_shape = CURSOR_POINTING_HAND
	b.text = value
	_paint(b,Color.WHITE,INK,BORDER)
	b.add_theme_stylebox_override("disabled",_box(BORDER,BORDER))
	b.add_theme_color_override("font_disabled_color",SUB)
	b.pressed.connect(action)
	_buttons[id] = b
	_place(b,parent,x,y,w,h)
	return b


func _ready() -> void:
	hide()
	set_anchors_and_offsets_preset(PRESET_FULL_RECT)
	mouse_filter = MOUSE_FILTER_STOP
	_font.font_names = PackedStringArray(["PingFang SC","Noto Sans CJK SC"])
	_bold.font_names = _font.font_names
	_bold.font_weight = 680
	var card := _box(PAPER,Color.WHITE,22)
	card.shadow_size = 18
	card.shadow_color = Color(0.06,0.18,0.24,0.22)
	_sheet.add_theme_stylebox_override("panel",card)
	add_child(_sheet)
	_sheet.size = CARD
	_label(_sheet,"自由搭配",24,20,150,24,INK,true)
	_button(_sheet,"closet","打开衣柜",_toggle_closet,200,18,137,36,16)
	_button(_sheet,"close","×",dismiss,355,18,36,34,22)
	_button(_sheet,"prev","‹",_scope.bind(-1),23,67,36,36,22)
	_paint(_button(_sheet,"scope","",_scope.bind(1),65,67,181),SOFT,TEAL,SOFT)
	_button(_sheet,"next","›",_scope.bind(1),252,67,36,36,22)
	_button(_sheet,"focus","看房间",_frame,298,67,93)
	_label(_sheet,"空间   /   切换房间会把试搭移到新房间",24,112,345,13,SUB,true)
	_label(_sheet,"全局   /   人物、服装与光照随她跨房间",24,247,362,13,SUB,true)
	var i := 0
	for key in NAMES:
		var top := 147 + i*48 + (41 if i >= 2 else 0)
		_label(_sheet,NAMES[key],25,top+4,53,16,INK,true)
		_button(_sheet,key+"-","‹",_step.bind(key,-1),79,top,32,38,21)
		_button(_sheet,key,"",_step.bind(key,1),116,top,150,38)
		_button(_sheet,key+"+","›",_step.bind(key,1),271,top,32,38,21)
		_button(_sheet,key+"*","调色",_edit.bind(key),313,top,78,38,14)
		i += 1
	_place(_hint,_sheet,22,440,370,108)
	var pad := Panel.new()
	pad.add_theme_stylebox_override("panel",_box(SOFT,SOFT,13))
	_place(pad,_hint,0,0,370,107)
	_label(_hint,"试一套搭配",15,7,165,14,TEAL,true)
	_label(_hint,"也能逐项调色和选纹样",155,7,202,13,SUB)
	for j in 3:
		_button(_hint,"set"+str(j),["画室晨光","杏色午后","月下和室"][j],_preset.bind(j),14+116*j,49,110,40)
	_place(_editor,_sheet,23,438,368,127)
	for j in 3:
		_button(_editor,"tone"+str(j),"",_pick_brush.bind(j),j*82,0,75,32,14)
	_button(_editor,"pattern","",_motif,248,0,119,32,14)
	for j in TINTS.size():
		var swatch := _button(_editor,"ink"+str(j),"",_tint.bind(j),j%8*47,40+36*int(j/8),39,31)
		swatch.tooltip_text = TINTS[j]
	_closet.add_theme_stylebox_override("panel",_box(PAPER,PAPER))
	_place(_closet,_sheet,16,60,382,497)
	_label(_closet,"单件试穿",10,11,270,19,TEAL,true)
	_label(_closet,"单独搭配，也能跟随原来的人物和服装",10,48,355,14,SUB)
	var labels:=["发型","内搭","裙装","鞋子","鞋饰"]
	for j in Looks.PIECES.size():
		var part:String=Looks.PIECES.keys()[j]
		var y:=96+56*j
		_label(_closet,labels[j],12,y+6,62,17,INK,true)
		_button(_closet,part+"-","‹",_piece.bind(part,-1),77,y,38,43,22)
		_button(_closet,part,"",_piece.bind(part,1),121,y,198,43,17)
		_button(_closet,part+"+","›",_piece.bind(part,1),326,y,38,43,22)
	_label(_closet,"搭配灵感",12,380,290,15,SUB,true)
	_button(_closet,"lilac","浅紫与海沫",_ensemble.bind(true),10,422,170,46,17)
	_button(_closet,"original","跟随原款",_ensemble.bind(false),190,422,174,46,17)
	_status = _label(_sheet,"",24,559,368,13,SUB)
	_button(_sheet,"undo","还原",_reset,23,599,92,42)
	_button(_sheet,"portrait","看人物",_portrait,123,599,96,42)
	_paint(_button(_sheet,"save","保存搭配",_save,227,599,164,42,16),TEAL,Color.WHITE,TEAL)
	_build_quick()
	resized.connect(_fit)
	_fit()


func _fit() -> void:
	var ratio := clampf(minf((size.x-24)/CARD.x,(size.y-24)/CARD.y),0.1,1.13)
	_sheet.scale = Vector2.ONE * ratio
	_sheet.position = Vector2(size.x-CARD.x*ratio-18,(size.y-CARD.y*ratio)*0.5).round()


func width_ratio() -> float:
	return clampf((_sheet.size.x*_sheet.scale.x + 18) / maxf(1.0,size.x),0.0,0.60)


func present(model: Looks, room: String) -> void:
	_quick.hide()
	_turning=false
	_fitting=false
	_model = model
	_base = model.snapshot()
	_room = room if room in Looks.ROOMS else "main_room"
	capture_blocked = true
	show()
	_fit()
	_reset()


func dismiss() -> void:
	if not visible:
		return
	hide()
	_base = {}
	_draft = {}
	_model = null
	_changes.clear()
	_colors.clear()
	_slot = ""
	closed.emit()
	if not RenderingServer.frame_post_draw.is_connected(_after_draw):
		RenderingServer.frame_post_draw.connect(_after_draw,CONNECT_ONE_SHOT)


func _after_draw() -> void:
	capture_blocked = visible


func _input(event: InputEvent) -> void:
	if visible and _quick.visible:
		if event is InputEventMouseButton and event.button_index==MOUSE_BUTTON_LEFT:
			_turning=event.pressed and event.position.x<_sheet.position.x
		if _turning and event is InputEventMouseMotion and event.button_mask & MOUSE_BUTTON_MASK_LEFT:
			turned.emit(event.relative.x*0.35)
			get_viewport().set_input_as_handled()
	if visible and event is InputEventKey and event.pressed and not event.echo and event.keycode in [KEY_ESCAPE,KEY_B] and event.get_modifiers_mask() == 0:
		get_viewport().set_input_as_handled()
		dismiss()


func _reset() -> void:
	_slot = ""
	_changes.clear()
	_refresh()


func _frame() -> void:
	frame_requested.emit(_room)


func _portrait() -> void:
	frame_requested.emit("@portrait")


func _toggle_closet() -> void:
	if _quick.visible:
		_quick.hide()
		_refresh()
		return
	_fitting=not _fitting
	_refresh()
	if _fitting: _portrait()


func _piece(key:String,delta:int) -> void:
	var ids:Array=Looks.PIECES[key].keys()
	_changes[key]=ids[posmod(ids.find(_changes.get(key,_base.pieces[key]))+delta,ids.size())]
	_refresh()


func _ensemble(lilac:bool) -> void:
	for key in Looks.PIECES:
		_changes[key]=Looks.PIECES[key].keys()[1 if lilac else 0]
	_refresh()


func _scope(delta: int) -> void:
	var ids := Looks.ROOMS.keys() + ["*"]
	_room = ids[posmod(ids.find(_room)+delta,ids.size())]
	_refresh()
	_frame()


func _selected(key: String) -> String:
	if key in _changes:
		return _changes[key]
	if key in Looks.GLOBAL:
		return _base[key]
	if key in Looks.PIECES: return _base.pieces[key]
	var current: String = _base.rooms.main_room.get(key,"match")
	if _room == "*":
		for room in _base.rooms.values():
			if room.get(key,"match") != current:
				return ""
		return current
	return _base.rooms[_room].get(key,"match")


func _step(key: String, delta: int) -> void:
	var options: Array = Looks.CATALOG[key].keys()
	for id in _base.designs:
		if _base.designs[id].slot == key:
			options.append(id)
	_changes[key] = options[posmod(options.find(_selected(key))+delta,options.size())]
	if key == _slot:
		_slot = ""
	_refresh()


func _preset(i: int) -> void:
	var ids: Array = [["barn","walnut","pixel","toggle","dawn"],["alcove","sherbet","clay","apron","sunset"],
			["lattice","midnight","sea","cape","moon"]][i]
	_slot = ""
	for j in NAMES.size():
		_changes[NAMES.keys()[j]] = ids[j]
	_refresh()


func _edit(key: String) -> void:
	if _slot == key:
		_slot = ""
	else:
		_slot = key
		if _selected(key).is_empty():
			_changes[key] = Looks.CATALOG[key].keys()[0]
		var d := Looks.resolve(_base,_selected(key))
		_colors = preload("res://scripts/voxel/appearance_view.gd").palette(key,d)
		_edited = false
		_pattern = Looks.PATTERNS.find(d.get("pattern","plain"))
		_brush = 0
	_refresh()


func _pick_brush(index: int) -> void:
	_brush = index
	_palette()


func _motif() -> void:
	_edited = true
	_pattern = (_pattern+1)%Looks.PATTERNS.size()
	_refresh()


func _tint(index: int) -> void:
	_edited = true
	_colors[_brush] = TINTS[index]
	_refresh()


func _palette() -> void:
	for i in 3:
		var color := Color(_colors[i])
		var button: Button = _buttons["tone"+str(i)]
		button.text = ("• " if _brush == i else "") + INKS[_slot][i]
		_paint(button,color,INK if color.get_luminance()>0.5 else Color.WHITE,TEAL if i == _brush else BORDER)
	for i in TINTS.size():
		var color := Color(TINTS[i])
		var b: Button = _buttons["ink"+str(i)]
		b.text = "✓" if _colors[_brush] == TINTS[i] else ""
		_paint(b,color,INK if color.get_luminance()>0.5 else Color.WHITE,BORDER)
	_buttons.pattern.visible = _slot != "light"
	_buttons.pattern.text = "纹样 · " + MOTIFS[_pattern]


func _refresh() -> void:
	_closet.visible=_fitting
	_buttons.quick.visible=not _quick.visible and not _fitting
	_buttons.closet.text="返回外观册" if _fitting else "打开衣柜"
	for part in Looks.PIECES:
		_buttons[part].text=Looks.PIECES[part][_changes.get(part,_base.pieces[part])]
	if _quick.visible:_refresh_quick()
	_buttons.scope.text = Looks.ROOMS.get(_room,"全部九间")
	_buttons.focus.text = "看全屋" if _room == "*" else "看房间"
	for key in NAMES:
		var id := _selected(key)
		_buttons[key].text = "各有搭配" if id.is_empty() else Looks.title(key,id)
		var b: Button = _buttons[key+"*"]
		b.text = "取消" if key == _slot else "调色"
		_paint(b,TEAL if key == _slot else SOFT,Color.WHITE if key == _slot else TEAL,SOFT)
	_editor.visible = not _slot.is_empty()
	_hint.visible = _slot.is_empty()
	_draft = {"action":"apply","rev":_base.rev,"room_id":_room,"changes":_changes.duplicate()}
	_status.text = "正在试搭，关闭或按 Esc 放弃本次更改"
	if _editor.visible:
		_palette()
	if _editor.visible and _edited:
		_draft.changes.erase(_slot)
		_draft.merge({"action":"create","apply":true,"slot":_slot,"base":Looks.resolve(_base,_selected(_slot)).base,
				"colors":_colors.duplicate(),"pattern":Looks.PATTERNS[_pattern]},true)
		_status.text = "为" + NAMES[_slot] + "新建一款，每次可保存一个自定义款"
	_buttons.save.text = "收藏并使用" if _editor.visible else "保存搭配"
	_buttons.save.disabled = (_changes.is_empty() and _slot.is_empty()) or (_editor.visible and not _edited)
	_status.add_theme_color_override("font_color",SUB)
	if _editor.visible and not _edited:
		_status.text = "先选上面的部位，再点色块替换这一种颜色"
	if _draft.action == "apply" and _changes.is_empty():
		if not _editor.visible:
			_status.text = "点击试搭 · 在左侧拖动旋转 · Esc 退出" if _quick.visible else "点击左右箭头试搭，按 Esc 退出"
		preview_requested.emit(_base)
		return
	var result := _model.submit("guest",_draft,true)
	if result.ok:
		preview_requested.emit(result.state)
	else:
		_failed(result)


func _failed(result: Dictionary) -> void:
	_buttons.save.disabled = true
	_status.text = "收藏已满，仍可使用已有款" if result.error == "full" else "暂时无法保存，请关闭后重新打开"
	_status.add_theme_color_override("font_color",CORAL)


func _save() -> void:
	if _model == null or _buttons.save.disabled or not _model.allowed.call():
		return
	var result := _model.submit("guest",_draft)
	if result.ok:
		dismiss()
	else:
		_failed(result)


func _build_quick()->void:
	_rng.randomize()
	_button(_sheet,"quick","试搭",fast_open,130,18,60,36,14)
	_quick.add_theme_stylebox_override("panel",_box(PAPER,PAPER))
	_place(_quick,_sheet,16,60,382,497)
	for i in 2:
		_button(_quick,"tab"+str(i),["矿泉水","小屋"][i],_switch.bind(i),8+130*i,8,122,40,17)
	_button(_quick,"random","随机搭配",_shuffle,268,8,106,40)
	_button(_quick,"prevRoom","‹",_scope.bind(-1),8,58,46,36,21)
	_button(_quick,"room","",_frame,62,58,258,36)
	_button(_quick,"nextRoom","›",_scope.bind(1),328,58,46,36,21)
	for i in 4:
		_captions.append(_label(_quick,"",10,100+i*95,350,15,TEAL,true))
		for j in 4:
			_button(_quick,"option%d%d"%[i,j],"",_try_on.bind(i,j),8+92*j,135+i*95,88,48,15)
	_quick.hide()

func fast_open()->void:
	if not visible:return
	_slot=""
	_fitting=false
	_quick.show()
	_switch(0)

func _switch(page:int)->void:
	_page=page
	_turning=false
	_refresh()
	if page==0:_portrait()
	else:_frame()

func _try_on(row:int,col:int)->void:
	_changes.merge(SETS[_page][row][3][col],true)
	_refresh()

func _shuffle()->void:
	for row in SETS[_page]:
		_changes.merge(row[3][_rng.randi_range(0,3)],true)
	_refresh()

func _refresh_quick()->void:
	_buttons.closet.text="精细调色"
	for i in 2:
		_paint(_buttons["tab"+str(i)],TEAL if i==_page else SOFT,Color.WHITE if i==_page else TEAL,SOFT)
	for key in ["prevRoom","room","nextRoom"]:_buttons[key].visible=_page==1
	_buttons.room.text=Looks.ROOMS.get(_room,"全部九间")+"  ·  查看"
	for i in 4:
		var used:bool=i<SETS[_page].size()
		var y:=100+i*95 if _page==1 else 74+i*121
		_captions[i].position.y=y
		_captions[i].text=SETS[_page][i][0] if used else "左右拖动看侧面 · 可与小屋一起保存"
		if _page==1 and i==2:_captions[i].text+="  ·  仅替换已有地毯"
		for j in 4:
			var b:Button=_buttons["option%d%d"%[i,j]]
			b.visible=used
			if not used:continue
			b.position.y=y+34
			var row:Array=SETS[_page][i]
			var patch:Dictionary=row[3][j]
			var picked:=true
			for key in patch:
				if _selected(key)!=patch[key]:picked=false
			var tint:=Color("#"+str(row[2][j])).lerp(Color.WHITE,0.64)
			b.text=("✓ " if picked else "")+str(row[1][j])
			_paint(b,TEAL if picked else tint,Color.WHITE if picked else INK,TEAL if picked else tint)
