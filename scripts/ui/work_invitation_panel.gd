extends PanelContainer

const Display := preload("res://scripts/integrations/display_items.gd")
const Atelier := preload("res://scripts/integrations/atelier.gd")
const Showcase := preload("res://scripts/ui/work_showcase.gd")
const INK := Color("#183e4c")
const TEAL := Color("#16685f")
var host
var source
var view := {}
var index := -1
var point := Vector2(-1,-1)
var pictures := []
var note: LineEdit
var hint: Label
var _poll := 0.0
var _body: VBoxContainer


func setup(panel) -> void:
	host = panel
	hide()
	add_theme_stylebox_override("panel",host._style(Color("#fffdf4"),20,20))
	host.add_child(self)


func reset() -> void:
	hide()
	if source!=null and source.invalidated.is_connected(host.dismiss):
		source.invalidated.disconnect(host.dismiss)
	source = null
	for picture in pictures:
		picture.texture = null
	pictures.clear()
	view = {}
	if is_instance_valid(note):
		note.clear()
	if _body!=null:
		remove_child(_body)
		_body.queue_free()
		_body = null


func present(invitation) -> bool:
	reset()
	view = invitation.open()
	if view.is_empty():
		return false
	source = invitation
	source.invalidated.connect(host.dismiss)
	index = 0 if view.cards.size()==1 else -1
	point = Vector2(-1,-1)
	_body = VBoxContainer.new()
	_body.add_theme_constant_override("separation",12)
	add_child(_body)
	var header: HBoxContainer = host._row(_body)
	host._label(header,"她的分享   /   "+("一起看看" if index==0 else "两件作品"),24)
	host._button(header,"收起",host.dismiss)
	if not view.text.is_empty():
		var line: Label = host._label(_body,view.text,18,TEAL)
		line.autowrap_mode = TextServer.AUTOWRAP_WORD_SMART
		line.custom_minimum_size.y = 54
	var row: HBoxContainer = host._row(_body)
	row.size_flags_vertical = SIZE_EXPAND_FILL
	for i in view.cards.size():
		var c: Dictionary = view.cards[i]
		var col: VBoxContainer = host._column(row,Color("#edf5f0") if i==0 else Color("#f8edda"))
		var tag := "" if view.cards.size()==1 else ("甲   " if i==0 else "乙   ")
		host._label(col,tag+c.kind+"  ·  "+c.title,20,TEAL)
		var pic: TextureRect = host._preview(col,235)
		pictures.append(pic)
		pic.mouse_filter = Control.MOUSE_FILTER_STOP
		pic.mouse_default_cursor_shape = Control.CURSOR_POINTING_HAND
		pic.gui_input.connect(_pick.bind(i))
		if c.kind=="画作":
			var img := Atelier.picture(c.png)
			if img==null:
				reset()
				return false
			pic.texture = ImageTexture.create_from_image(img)
		if c.kind=="展架":
			var model := VoxelMeshBuilder.new()
			Display._mini(model,c.sample,0,0,0)
			c.voxels = []
			for p in model._voxels:
				c.voxels.append([p.x,p.y,p.z,"#"+model._voxels[p].color.to_html(false)])
		pic.draw.connect(_draw_work.bind(i))
		host._label(col,c.detail,16)
	hint = host._label(_body,"点作品选择留言对象，点画面可标注位置。评价只交给她。",16,TEAL)
	note = LineEdit.new()
	note.max_length = 80
	note.placeholder_text = "想和她说点什么？可留空，最多 80 字"
	note.add_theme_font_override("font",host._font)
	note.add_theme_font_size_override("font_size",18)
	note.add_theme_color_override("font_color",INK)
	note.add_theme_color_override("font_placeholder_color",Color("#657776"))
	note.add_theme_color_override("caret_color",TEAL)
	note.add_theme_stylebox_override("normal",host._style(Color.WHITE))
	note.custom_minimum_size.y = 42
	_body.add_child(note)
	var actions: HBoxContainer = host._row(_body)
	var choices := ["甲","乙","都喜欢"] if view.cards.size()==2 else ["喜欢"]
	for choice in choices+["暂不评价","留言"]:
		var caption: String = {"甲":"选甲","乙":"选乙","留言":"只留言"}.get(choice,choice)
		var b: Button = host._button(actions,caption,_send.bind(choice),choice in choices)
		b.size_flags_horizontal = SIZE_EXPAND_FILL
	show()
	return true


func _area(pic: TextureRect) -> Rect2:
	if pic.texture!=null:
		return preload("res://scripts/voxel/canvas_surface.gd").fit(Rect2(Vector2.ZERO,pic.size),pic.texture)
	var edge := minf(pic.size.x,pic.size.y)
	return Rect2((pic.size-Vector2.ONE*edge)*0.5,Vector2.ONE*edge)


func _draw_work(i: int) -> void:
	if i>=pictures.size():
		return
	var pic: TextureRect = pictures[i]
	var card: Dictionary = view.cards[i]
	var center := pic.size*0.5
	var area := _area(pic)
	match card.kind:
		"家具","展架":
			Showcase.paint_model(pic,card.voxels,center,area.size.x*0.78)
		"食谱":
			pic.draw_circle(center-Vector2(0,24),78,Color("#fefbf0"))
			pic.draw_arc(center-Vector2(0,24),68,0,TAU,64,TEAL,3,true)
			pic.draw_string(host._font,Vector2(0,center.y-13),card.title,HORIZONTAL_ALIGNMENT_CENTER,pic.size.x,19,INK)
			pic.draw_string(host._font,Vector2(0,pic.size.y-18),card.ingredients,HORIZONTAL_ALIGNMENT_CENTER,pic.size.x,17,TEAL)
		"画作":
			if i==index and point.x>=0:
				pic.draw_arc(area.position+area.size*point,8,0,TAU,32,Color("#e68346"),3,true)
	if index==i and pictures.size()>1:
		pic.draw_rect(Rect2(Vector2.ZERO,pic.size).grow(-2),TEAL,false,2)


func _pick(event: InputEvent, i: int) -> void:
	if not event is InputEventMouseButton or event.button_index!=MOUSE_BUTTON_LEFT or not event.pressed:
		return
	var area := _area(pictures[i])
	if view.cards[i].kind=="画作" and not area.has_point(event.position):
		return
	index = i
	point = (event.position-area.position)/area.size if view.cards[i].kind=="画作" else Vector2(-1,-1)
	hint.text = "留言给  ·  "+view.cards[i].title
	for pic in pictures:
		pic.queue_redraw()


func _send(choice: String) -> void:
	if not visible or source==null:
		return
	if choice=="留言" and note.text.strip_edges().is_empty():
		hint.text = "请先写下留言"
		return
	if not note.text.strip_edges().is_empty() and index<0:
		hint.text = "点一下要留言的作品"
		return
	if not source.answer(view.id,view.rev,choice,note.text,index,point) and visible:
		hint.text = "没有送出，请重新打开分享核对"


func _process(delta: float) -> void:
	if not visible:
		return
	_poll -= delta
	if not source.pending():
		host.dismiss()
	elif _poll<=0:
		_poll = 0.5
		var latest: Dictionary = source.current()
		if latest.is_empty() or latest.id!=view.id or latest.rev!=view.rev:
			host.dismiss()
