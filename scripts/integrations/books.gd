extends RefCounted

# An edition is immutable. Replacing a book, even with identical pages, never
# transfers private reading progress. The guest and resident have separate marks.
const LIMIT := 12
const PAGES := 24
const SIDE := 96
const LABELS := {"open_book":"从书架取书","resume_book":"按书签续读","turn_page":"翻到另一页",
	"seat_read":"坐下读书","clip_page":"夹好书签","jot":"记下摘记","join_page":"翻看共读页",
	"shelve":"合书归架","pick_color":"收藏书中颜色"}
const FIRST := "shore_01"
const START := {"title":"潮水留下的颜色","edition":"shore_01","source":"home","pages":[
	{"text":"天亮前，潮水退下去。石头上有一道深色的线，线下面的沙子还湿着。","ink":["#27445B","#698E99","#D8C0A1","#F5E1BD"]},
	{"text":"日光移过来，一枚贝壳投下蓝灰色的影子。把它翻过来，里面藏着一点浅粉。","ink":["#91A9BF","#FFD5C4","#FFF6EB","#BF8772"]},
	{"text":"傍晚再回到石头旁，那条线已经干了。海面上的橙色只停了一小会儿。","ink":["#274B64","#4F8A95","#F59D68","#FCE3AC"]}]}


static func empty() -> Dictionary:
	return {"catalog":{FIRST:START.duplicate(true)},"held":"","reading":{},"marks":{},"together":{},"colors":[]}


static func valid_page(n,count:int) -> bool:
	return (n is float or n is int) and n>=1 and n<=count and n==int(n)


static func bitmap(page:Dictionary) -> Image:
	if not page.has("png"):
		return null
	var image:=Image.new()
	if image.load_png_from_buffer(Marshalls.base64_to_raw(page.png))!=OK or image.get_size()!=Vector2i(SIDE,SIDE):
		return null
	return image


static func illustrate(image: Image) -> Dictionary:
	var art:=image.duplicate() as Image
	art.convert(Image.FORMAT_RGBA8)
	var scale:=float(SIDE)/maxi(art.get_width(),art.get_height())
	art.resize(maxi(1,roundi(art.get_width()*scale)),maxi(1,roundi(art.get_height()*scale)),Image.INTERPOLATE_LANCZOS)
	var thumb:=Image.create(SIDE,SIDE,false,Image.FORMAT_RGBA8)
	thumb.fill(Color("#fff8ed"))
	thumb.blend_rect(art,Rect2i(Vector2i.ZERO,art.get_size()),(thumb.get_size()-art.get_size())/2)
	var ink:=[]
	for y in 4:
		for x in 4:
			var c:="#"+thumb.get_pixel(12+x*24,12+y*24).to_html(false).to_upper()
			if c not in ink and c!="#FFF8ED":
				ink.append(c)
	return {"png":Marshalls.raw_to_base64(thumb.save_png_to_buffer()),"ink":ink}


static func guest(data:Dictionary,id:String,page:int) -> Dictionary:
	var view:={"catalog":[]}
	var ids:Array=data.catalog.keys()
	ids.sort_custom(func(a,b): return data.catalog[a].get("added",0)<data.catalog[b].get("added",0))
	for key in ids:
		var b:Dictionary=data.catalog[key]
		view.catalog.append({"edition":key,"title":b.title,"count":b.pages.size(),"source":b.source})
	if data.catalog.has(id) and valid_page(page,data.catalog[id].pages.size()):
		view.content=data.catalog[id].pages[page-1].duplicate(true)
		view.mark=data.marks.get(id,{}).duplicate(true)
		view.together=data.together.get(id,{}).duplicate(true)
	return view


static func edit(data:Dictionary,op:String,id:String,page:int,body:Dictionary) -> bool:
	if op=="add":
		var title=body.get("title")
		var pages=body.get("pages")
		if not title is String or title.strip_edges().is_empty() or title.length()>32 or not pages is Array or pages.size()>PAGES or pages.is_empty() or data.catalog.size()>=LIMIT:
			return false
		var clean:=[]
		for entry in pages:
			if not entry is Dictionary or not entry.get("text") is String or entry.text.length()>720:
				return false
			var doc:={"text":entry.text.strip_edges(),"ink":[]}
			if entry.has("png"):
				if not entry.png is String or entry.png.length()>60000:
					return false
				var img:=bitmap(entry)
				if img==null: return false
				doc.merge(illustrate(img),true)
			elif doc.text.is_empty():
				return false
			clean.append(doc)
		var edition:="book_"+Crypto.new().generate_random_bytes(8).hex_encode()
		data.catalog[edition]={"edition":edition,"added":Time.get_unix_time_from_system(),"title":title.strip_edges(),"source":"guest","pages":clean}
		return true
	if not data.catalog.has(id) or not valid_page(page,data.catalog[id].pages.size()):
		return false
	if op=="remove" and data.catalog[id].source=="guest":
		data.catalog.erase(id)
		data.marks.erase(id)
		data.together.erase(id)
		if data.held==id: data.held=""
		# An off-shelf edition retains the resident's own notes, never its pages.
		return true
	if op=="unmark":
		data.together.erase(id)
		return data.marks.erase(id)
	if op=="mark" and body.get("note") is String and body.note.length()<=80:
		data.marks[id]={"page":page,"note":body.note.strip_edges(),"token":Crypto.new().generate_random_bytes(6).hex_encode()}
		data.together.erase(id)
		return true
	return false


static func context(data:Dictionary,at_shelf:bool) -> Dictionary:
	var view:={"titles":[],"held":data.held,"colors":data.colors.duplicate(true),"unavailable":[]}
	for id in data.catalog:
		if not at_shelf and id!=data.held: continue
		var b:Dictionary=data.catalog[id]
		var progress:Dictionary=data.reading.get(id,{})
		var row:={"edition":id,"title":b.title,"count":b.pages.size(),"page":progress.get("page",0),
			"bookmark":progress.get("bookmark",0),"shared_mark":data.marks.get(id,{}).duplicate(true)}
		view.titles.append(row)
		if data.held==id and row.page>0:
			var p:Dictionary=b.pages[int(row.page)-1]
			view.current={"page":row.page,"text":p.text,"ink":p.ink.duplicate(),"notes":progress.notes.slice(-8)}
			var img:=bitmap(p)
			if img!=null:
				img.resize(12,12,Image.INTERPOLATE_LANCZOS)
				var rows:=[]
				for y in 12:
					var line:=[]
					for x in 12: line.append(img.get_pixel(x,y).to_html(false))
					rows.append(" ".join(line))
				view.current.image=rows
	for id in data.reading:
		if not data.catalog.has(id):
			view.unavailable.append({"edition":id,"page":data.reading[id].page})
	return view


static func change(data:Dictionary,role:String,order:Dictionary) -> bool:
	var id=order.get("edition")
	var op=order.get("op")
	if not id is String or not data.catalog.has(id) or not LABELS.has(op):
		return false
	var b:Dictionary=data.catalog[id]
	var progress:Dictionary=data.reading.get(id,{"page":0,"bookmark":0,"notes":[]})
	var page=order.get("page",progress.page)
	if role not in ["shelf","seat"] or (role=="seat" and data.held!=id):
		return false
	if op in ["open_book","resume_book"]:
		if role!="shelf" or (not data.held.is_empty() and data.held!=id): return false
		if op=="resume_book":
			page=progress.bookmark if progress.bookmark>0 else progress.page
		else:
			page=order.get("page",1)
		data.held=id
	elif op=="join_page":
		var mark:Dictionary=data.marks.get(id,{})
		if mark.is_empty() or mark.token!=order.get("token") or not order.get("share") is bool or not order.share:
			return false
		if data.held not in ["",id]: return false
		page=mark.page
		var response=order.get("response","")
		if not response is String or response.length()>100: return false
		data.together[id]={"page":page,"response":response.strip_edges(),"token":mark.token}
		data.held=id
	elif data.held!=id:
		return false
	elif op=="turn_page":
		if not valid_page(page,b.pages.size()) or absf(float(page)-progress.page)!=1: return false
	elif page!=progress.page:
		return false
	elif op=="seat_read":
		if role!="seat": return false
	elif op=="clip_page":
		progress.bookmark=page
	elif op=="jot":
		var note=order.get("note")
		if not note is String or note.strip_edges().is_empty() or note.length()>200 or progress.notes.size()>=200:
			return false
		progress.notes.append({"page":page,"text":note.strip_edges()})
	elif op=="shelve":
		if role!="shelf": return false
		data.held=""
	elif op=="pick_color":
		var ink:Array=b.pages[int(progress.page)-1].ink
		var c=order.get("color")
		if c not in ink or data.colors.size()>=48: return false
		var swatch:={"edition":id,"page":page,"color":c}
		if swatch in data.colors: return false
		data.colors.append(swatch)
	else:
		return false
	if not valid_page(page,b.pages.size()): return false
	progress.page=int(page)
	data.reading[id]=progress
	return true
