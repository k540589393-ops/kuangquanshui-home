extends VBoxContainer

const Cards := preload("res://scripts/integrations/postcards.gd")
var board := preload("sticker_landscape.gd").new()
var host
var book
var palette := {}
var actions := {}
var status: Label
var rev := -1
var index := -1
var title: Label


func build(panel) -> void:
	host=panel
	add_theme_constant_override("separation",9)
	var row:=HBoxContainer.new()
	add_child(row)
	_button(row,"prev","上一张")
	title=host._label("",18,Color("#146861"))
	title.horizontal_alignment=HORIZONTAL_ALIGNMENT_CENTER
	row.add_child(title)
	_button(row,"next","下一张")
	add_child(board)
	board.picked.connect(_put)
	var choices:=GridContainer.new()
	choices.columns=3
	add_child(choices)
	for key in Cards.STAMPS:
		var btn: Button=host._button(Cards.STAMPS[key])
		btn.custom_minimum_size.x=56
		btn.size_flags_horizontal=SIZE_EXPAND_FILL
		btn.pressed.connect(_pick.bind(key))
		choices.add_child(btn)
		palette[key]=btn
	_pick("cat")
	status=host._label("",17)
	add_child(status)
	var ops:=HBoxContainer.new()
	add_child(ops)
	for k in ["scene","undo","keep","invite","withdraw","back"]:
		_button(ops,k,{"scene":"换景","undo":"撤一步","keep":"收进册子","invite":"递给她","withdraw":"撤回","back":"回到桌上"}[k])


func _button(row: HBoxContainer, key: String, text: String) -> void:
	var b: Button=host._button(text,key in ["invite","back"])
	b.pressed.connect(_act.bind(key))
	actions[key]=b
	row.add_child(b)


func _pick(kind: String) -> void:
	board.stamp=kind
	for k in palette: palette[k].text=("✓ " if k==kind else "")+Cards.STAMPS[k]
	board.queue_redraw()


func start(cards) -> void:
	book=cards
	book.until=0
	index=-1
	rev=-1
	show()
	sync()


func _put(cell: int) -> void:
	_act("put",cell)


func _act(op: String, cell:=0) -> void:
	if not is_visible_in_tree() or not host.visible or not book.ready: return
	host._hint.text=""
	if op=="prev":
		index=book.doc.album.size()-1 if index==-1 else maxi(0,index-1)
	elif op=="next" and index>=0:
		index=index+1 if index+1<book.doc.album.size() else -1
	elif op=="back": index=-1
	elif index>=0: return
	elif op=="invite" and host._home.company.mode=="dnd":
		host._hint.text="勿扰中，可以先把画留在桌上"
	elif not book.edit(rev,op,cell,board.stamp):
		host._hint.text="请换一个空位" if op=="put" and rev==book.doc.rev else "状态有变化，请重新查看"
	elif op=="keep": host._hint.text="已收藏，点上一张可以翻看"
	rev=-1
	sync(cell)


func sync(pop:=0) -> void:
	if not visible or book==null: return
	if not book.ready:
		for child in get_children(): child.visible=child==status
		status.text="贴纸册暂时无法读取，已保留原件"
		return
	if rev==book.doc.rev: return
	var doc: Dictionary=book.doc
	var page: Dictionary=doc.page if index<0 else doc.album[index]
	if rev>=0 and index<0 and page.state=="paired":
		pop=page.marks.back().cell
		host._hint.text=""
	rev=doc.rev
	var draft: bool=index<0 and page.state=="draft"
	var count: int=page.marks.size()
	title.text=("%s  ·  "%("桌上" if index<0 else "第 %d 张"%(index+1)))+Cards.SCENES[page.scene]
	actions.prev.disabled=doc.album.is_empty() or index==0
	actions.next.disabled=index<0
	actions.back.visible=index>=0
	actions.scene.visible=draft
	actions.undo.visible=draft
	actions.undo.disabled=count==0
	actions.invite.visible=draft
	actions.invite.disabled=count==0 or count==18
	actions.withdraw.visible=index<0 and page.state=="waiting"
	actions.keep.visible=index<0 and page.state!="waiting"
	actions.keep.disabled=count==0
	palette.cat.get_parent().visible=draft
	board.show_page(page,draft,pop)
	match page.state:
		"waiting": status.text="画留在桌上了。她可以慢慢想，随时可以撤回。"
		"declined": status.text="她这次想跳过。你可以把这张画收进册子。"
		"paired": status.text="金圈里是她添的%s。  ·  %s"%[Cards.STAMPS[page.marks.back().stamp],page.finished]
		_: status.text=("选一枚贴纸，点白点贴上去。给她留一格就能邀请。" if count<18 else "贴满啦！可以收藏，也可以撤一步留给她。") if draft else "你的独作"
