extends Control

const Books:=preload("res://scripts/integrations/books.gd")
const INK:=Color("#193e4b")
const MUTED:=Color("#496d72")
const TEAL:=Color("#176860")
const GOLD:=Color("#c88135")
var panel
var ledger
var uid:=""
var view:={}
var index:=0
var edition:=""
var page:=1
var composing:=false
var remove_armed:=false
var pending:=[]
var illustration:={}
var caption:=""
var elapsed:=0.0
var cover:=TextureRect.new()
var switch_art:Button
var show_page:=false
var note:=LineEdit.new()
var title:=LineEdit.new()
var body:=TextEdit.new()
var copy:=RichTextLabel.new()
var picker:=FileDialog.new()
var reading:=[]
var editing:=[]
var remove:Button
var mark:Button
var prev:Button
var next:Button
var turn_left:Button
var turn_right:Button
var join_text:=Label.new()


func _button(x:int,y:int,w:int,text:String,callback:Callable,primary:=false) -> Button:
	var b:Button=panel._button(x,y,w,text,callback,primary)
	b.reparent(self,false)
	return b


func _place(c:Control,x:int,y:int,w:int,h:int) -> void:
	add_child(c)
	c.position=Vector2(x,y)
	c.size=Vector2(w,h)
	c.add_theme_font_override("font",panel._font)
	c.add_theme_font_size_override("font_size",17)
	for k in ["font_color","caret_color","font_readonly_color"]:
		c.add_theme_color_override(k,INK)
	c.add_theme_color_override("font_placeholder_color",MUTED)
	c.add_theme_stylebox_override("normal",panel._style(Color("#ffffff"),9))


func setup(owner_panel) -> void:
	panel=owner_panel
	size=panel._card.size
	hide()
	_button(741,17,91,"关闭",panel.dismiss)
	_button(602,17,126,"家具图册",panel.back)
	_button(457,17,132,"看书架",_locate)
	switch_art=_button(154,338,117,"看插图",_switch_art)
	prev=_button(36,419,94,"上一本",_turn.bind(-1))
	next=_button(178,419,94,"下一本",_turn.bind(1))
	var add:=_button(36,473,236,"放一本图文册",_compose,true)
	turn_left=_button(329,340,94,"上一页",_flip.bind(-1))
	turn_right=_button(728,340,94,"下一页",_flip.bind(1))
	remove=_button(453,340,128,"取回此书",_remove)
	mark=_button(673,468,149,"夹共读书签",_mark,true)
	_place(note,329,468,331,38)
	note.max_length=80
	note.placeholder_text=" 可选 · 给这页留句话"
	_place(copy,329,142,492,146)
	copy.add_theme_font_override("normal_font",panel._font)
	copy.add_theme_font_size_override("normal_font_size",20)
	copy.add_theme_color_override("default_color",INK)
	copy.add_theme_constant_override("line_separation",9)
	copy.bbcode_enabled=false
	copy.add_theme_stylebox_override("normal",StyleBoxEmpty.new())
	_place(join_text,329,401,490,60)
	join_text.add_theme_font_size_override("font_size",16)
	join_text.autowrap_mode=TextServer.AUTOWRAP_WORD_SMART
	join_text.max_lines_visible=2
	join_text.text_overrun_behavior=TextServer.OVERRUN_TRIM_ELLIPSIS
	reading=[prev,next,add,turn_left,turn_right,remove,mark,note,copy,join_text]
	_place(title,329,96,490,40)
	title.placeholder_text=" 书名 · 最多 32 字"
	title.max_length=32
	_place(body,329,156,490,205)
	body.wrap_mode=TextEdit.LINE_WRAPPING_BOUNDARY
	body.placeholder_text="写下这一页，也可以只放一张你有权分享的插图。"
	var pick:=_button(36,350,236,"本页选图",func(): picker.popup_centered_ratio(0.72))
	var reset:=_button(36,402,236,"移除本页插图",_clear_image)
	var append:=_button(329,379,150,"写下一页",_append)
	var undo:=_button(496,379,157,"返回上一页",_undo)
	var done:=_button(670,466,150,"整本上架",_publish,true)
	var cancel:=_button(329,466,120,"取消",_cancel)
	editing=[title,body,pick,reset,append,undo,done,cancel]
	picker.file_mode=FileDialog.FILE_MODE_OPEN_FILE
	picker.access=FileDialog.ACCESS_FILESYSTEM
	picker.use_native_dialog=true
	picker.title="选一张插图"
	picker.filters=PackedStringArray(["*.png,*.jpg,*.jpeg,*.webp ; PNG、JPEG、WebP"])
	add_child(picker)
	picker.file_selected.connect(import_picture)
	add_child(cover)
	cover.position=Vector2(58,138)
	cover.size=Vector2(192,192)
	cover.stretch_mode=TextureRect.STRETCH_KEEP_ASPECT_CENTERED
	cover.expand_mode=TextureRect.EXPAND_IGNORE_SIZE


func open(key:String) -> void:
	ledger=panel.objects
	uid=key
	edition=""
	show_page=false
	page=1
	index=0
	show()
	_cancel()


func close() -> void:
	picker.hide()
	hide()
	view.clear()
	pending.clear()
	illustration={}
	body.clear()
	title.clear()
	note.clear()
	copy.clear()
	join_text.text=""
	cover.texture=null
	ledger=null
	composing=false


func _locate() -> void:
	var f:Dictionary=ledger.fixtures().get(uid,{})
	if not f.is_empty(): panel.view_requested.emit(f.room_id)


func _process(delta:float) -> void:
	if not visible: return
	elapsed-=delta
	if elapsed>0: return
	elapsed=0.65
	if not ledger.available() or not ledger.fixtures().has(uid):
		panel.dismiss()
	elif view.get("rev")!=ledger._state.rev:
		_refresh()


func _switch_art() -> void:
	show_page=not show_page
	_refresh()


func _refresh() -> void:
	var fresh:Dictionary=ledger.browse_book(uid,edition,page)
	if fresh.is_empty():
		panel.dismiss()
		return
	view=fresh
	if not view.has("content"):
		index=clampi(index,0,view.catalog.size()-1)
		edition=view.catalog[index].edition
		page=1
		note.clear()
		view=ledger.browse_book(uid,edition,page)
	for i in view.catalog.size():
		if view.catalog[i].edition==edition:
			index=i
			break
	for c in reading: c.visible=not composing
	for c in editing: c.visible=composing
	remove_armed=false
	remove.text="取回此书"
	var current:Dictionary=view.catalog[index]
	if not composing:
		prev.disabled=index==0
		next.disabled=index+1>=view.catalog.size()
		turn_left.disabled=page==1
		turn_right.disabled=page==current.count
		remove.visible=current.source=="guest"
		copy.text=view.content.text if not view.content.text.is_empty() else "这一页是插图。"
		copy.scroll_to_line(0)
		var shared:bool=view.mark.get("page")==page
		mark.text="收回书签" if shared else ("移书签到此页" if not view.mark.is_empty() else "夹共读书签")
		note.visible=not shared
		join_text.text="留下共读邀请，由她决定何时翻看。"
		if shared:
			join_text.text="共读书签   ·   "+(view.mark.note if view.mark.note!="" else "已留在这一页")
			if view.together.get("token")==view.mark.token:
				join_text.text+="\n她翻过这页了  "+view.together.response
		elif not view.mark.is_empty():
			join_text.text="你的共读书签在第 %d 页。"%view.mark.page
	var image:=Books.bitmap(illustration if composing else view.content)
	switch_art.visible=not composing and view.has("cover") and image!=null
	if not composing and view.has("cover") and (not show_page or image==null):
		image=preload("../integrations/atelier.gd").picture(view.cover)
		switch_art.text="看插图"
	else: switch_art.text="看书封"
	cover.texture=ImageTexture.create_from_image(image) if image!=null else null
	queue_redraw()


func _turn(by:int) -> void:
	show_page=false
	index=clampi(index+by,0,view.catalog.size()-1)
	edition=view.catalog[index].edition
	page=1
	note.clear()
	caption=""
	_refresh()


func _flip(by:int) -> void:
	show_page=true
	page=clampi(page+by,1,view.catalog[index].count)
	note.clear()
	caption=""
	_refresh()


func _mark() -> void:
	var undo:bool=view.mark.get("page")==page
	if ledger.edit_book(uid,view.rev,"unmark" if undo else "mark",edition,page,{"note":note.text}):
		caption="已收回" if undo else "已夹好，不会打断她"
		note.clear()
	else: caption="信息已变化，请核对"
	_refresh()


func _remove() -> void:
	if not remove_armed:
		remove_armed=true
		remove.text="确认取回"
		caption="取回后此版本下架"
		queue_redraw()
		return
	if ledger.edit_book(uid,view.rev,"remove",edition,page,{}):
		caption="已取回"
	else: caption="未取回，请核对"
	_refresh()


func _compose() -> void:
	composing=true
	title.clear()
	body.clear()
	illustration={}
	pending.clear()
	caption=""
	_refresh()
	title.grab_focus()


func _cancel() -> void:
	composing=false
	title.clear()
	body.clear()
	pending.clear()
	illustration={}
	caption=""
	_refresh()


func import_picture(path:String) -> void:
	if not visible or not composing or not ledger.available(): return
	var img=preload("art_panel.gd").load_picture(path)
	if img==null:
		caption="请选择 12 MB 以内的图片"
		queue_redraw()
		return
	illustration=Books.illustrate(img)
	caption=""
	_refresh()


func _clear_image() -> void:
	illustration={}
	_refresh()


func _entry() -> Dictionary:
	var info:=illustration.duplicate(true)
	info.text=body.text.strip_edges()
	return info


func _append() -> void:
	var entry:=_entry()
	if (entry.text.is_empty() and not entry.has("png")) or entry.text.length()>720 or pending.size()+1>=Books.PAGES:
		caption="每页须有图或文字，最多 720 字、24 页"
		queue_redraw()
		return
	pending.append(entry)
	body.clear()
	illustration={}
	caption=""
	_refresh()


func _undo() -> void:
	if pending.is_empty() or not body.text.strip_edges().is_empty() or not illustration.is_empty():
		caption="仅空白页可返回上一页编辑"
		queue_redraw()
		return
	illustration=pending.pop_back()
	body.text=illustration.text
	illustration.erase("text")
	caption=""
	_refresh()


func _publish() -> void:
	var pages:=pending.duplicate(true)
	var entry:=_entry()
	if not entry.text.is_empty() or entry.has("png"): pages.append(entry)
	if title.text.strip_edges().is_empty() or pages.is_empty() or entry.text.length()>720:
		caption="请填写书名和内容，每页最多 720 字"
	elif ledger.edit_book(uid,view.rev,"add","",1,{"title":title.text,"pages":pages}):
		index=view.catalog.size()
		edition=""
		_cancel()
		caption="已上架"
	else:
		caption="未保存，请核对书架或可用容量"
	_refresh()


func _text(x:int,y:int,w:int,text:String,pt:=17,color:=INK) -> void:
	draw_string(panel._font,Vector2(x,y),text,HORIZONTAL_ALIGNMENT_LEFT,w,pt,color)


func _draw() -> void:
	if view.is_empty(): return
	draw_style_box(panel._style(Color("#fffaf1"),20),Rect2(Vector2.ZERO,size))
	draw_style_box(panel._style(Color("#e7f0e9"),16),Rect2(16,72,274,455))
	draw_style_box(panel._style(Color("#fffefd"),14),Rect2(305,72,536,455))
	_text(31,46,403,"上架图文册" if composing else "书架   /   共读",24)
	_text(43,111,235,"第 %d 页的插图"%(pending.size()+1) if composing else "藏书   %02d / %02d"%[index+1,view.catalog.size()],18,TEAL)
	if cover.texture==null:
		draw_style_box(panel._style(Color("#306579"),8),Rect2(75,138,158,192))
		draw_rect(Rect2(85,138,4,192),Color("#417d88"))
		draw_rect(Rect2(194,136,14,49),Color("#e7af6e"))
		preload("bubble_icons.gd").draw(self,"book",Vector2(115,196),5)
	if composing:
		_text(36,485,236,"仅保存缩小的插图和文字",16,MUTED)
		_text(329,446,490,caption if caption!="" else "最多 24 页，书中文字和插图可供她翻阅。",16,TEAL)
	else:
		var source:String=view.catalog[index].source
		var kind:String={"guest":"本机图文册","recipe":"食谱卡","home":"小屋读本"}.get(source,"图文册")
		if view.has("cover") and (not show_page or not view.content.has("png")): kind="她的封面" if source!="recipe" else "食谱封面"
		_text(37,363,114,kind,16,MUTED)
		_text(37,393,240,caption,15,TEAL)
		_text(329,118,368,view.catalog[index].title,21,TEAL)
		_text(704,117,119,"第 %d / %d 页"%[page,view.catalog[index].count],16,MUTED)
		for i in mini(view.content.ink.size(),8):
			draw_style_box(panel._style(Color(view.content.ink[i]),4),Rect2(330+i*32,300,27,18))
