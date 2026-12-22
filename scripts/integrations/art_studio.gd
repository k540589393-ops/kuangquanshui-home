extends RefCounted

## One replaceable inspiration card. No source path, image file, EXIF or
## owner's prompt is persisted in the resident's artwork or public room state.
const Store := preload("res://scripts/integrations/lounge_store.gd")
const Surface := preload("res://scripts/voxel/canvas_surface.gd")
const REFERENCE := Surface.REFERENCE
const PATH := "res://data/.art_studio/inspiration.json"
const CANVASES := "res://data/works/canvases"
var _home
var _store := Store.new()
var _card := {}
var ready := false


func setup(home) -> void:
	_home = home
	var saved = _store.load_state(PATH)
	if not saved is Dictionary:
		return
	if not saved.is_empty():
		if saved.get("version") != 1 or not saved.get("card") is Dictionary:
			return
		var card: Dictionary = saved.card
		if not card.is_empty() and (not card.get("topic") is String or card.topic.length() > 120
				or not card.get("grid") is Array or (not card.grid.is_empty() and not Surface.valid_grid(card.grid))):
			return
		_card = card
	ready = true


func available() -> bool:
	return ready and _home != null and _home._is_live_mode and not _home.autonomy.is_paused \
			and _home.autonomy.recording_allowed and not _home.character._private_use \
			and not _home._public_view and not _home.privacy_veil.active


static func sample(img: Image) -> Array:
	if img == null or img.is_empty():
		return []
	var ratio := float(REFERENCE)/maxi(img.get_width(),img.get_height())
	var w := maxi(1,roundi(img.get_width()*ratio))
	var h := maxi(1,roundi(img.get_height()*ratio))
	img.convert(Image.FORMAT_RGBA8)
	img.resize(w,h,Image.INTERPOLATE_LANCZOS)
	var grid := []
	for y in REFERENCE:
		var row := []
		for x in REFERENCE:
			var sx := x-floori((REFERENCE-w)*0.5)
			var sy := y-floori((REFERENCE-h)*0.5)
			var c := img.get_pixel(sx,sy) if sx>=0 and sx<w and sy>=0 and sy<h else Color.TRANSPARENT
			row.append("#"+c.to_html(false).to_upper() if c.a>0.2 else "")
		grid.append(row)
	return grid


func guest() -> Dictionary:
	return _card.duplicate(true) if available() else {}


func save_card(topic: String, grid: Array, withdraw := false) -> bool:
	if not available() or topic.length() > 120 or (not grid.is_empty() and not Surface.valid_grid(grid)):
		return false
	var card := {}
	if not withdraw:
		if topic.strip_edges().is_empty() and grid.is_empty():
			return false
		card = {"topic":topic.strip_edges(),"grid":grid.duplicate(true)}
	if not _store.save({"version":1,"card":card}):
		return false
	_card = card
	return true


func context() -> Dictionary:
	if not available() or _home.autonomy.is_silent() or _card.is_empty() or not _store.current():
		return {}
	var info := {"available":true}
	var room = _home.room_builder
	var actor = _home.character
	var item: String = _home.autonomy.current_item_id
	if not actor._is_walking and not item.is_empty() \
			and room.get_item_config(item).get("type") == "easel":
		var cell: Vector2i = room.get_item_interact_cell(item)
		if actor.global_position.distance_to(Vector3(cell.x+0.5,0,cell.y+0.5)) < 0.1:
			info.topic = _card.topic
			info.token = JSON.stringify(_card).sha256_text()
			info.grid = _card.grid.duplicate(true)
	return info


func paintings(private_access:=false) -> Array:
	var result := []
	if not available():
		return result
	var dir := DirAccess.open("res://")
	for name in ["data","works","canvases"]:
		if dir == null or dir.is_link(name) or dir.change_dir(name) != OK:
			return []
	for name in dir.get_files():
		if name == "active_canvas.json" or not name.ends_with(".json") or dir.is_link(name):
			continue
		var f := FileAccess.open(CANVASES.path_join(name),FileAccess.READ)
		if f == null or f.get_length() > 8388608:
			continue
		var parser := JSON.new()
		if parser.parse(f.get_as_text()) != OK or not parser.data is Dictionary:
			continue
		var art: Dictionary = parser.data
		if not Surface.valid_grid(art.get("pixels")) or not art.get("strokes") is Array or not art.get("artwork_id") is String:
			continue
		if art.artwork_id==_home.objects.clipped(): continue
		if not private_access and _home.resident_screen.hidden(str(art.get("updated_at",""))): continue
		result.append({"id":art.artwork_id,"title":str(art.get("title","无题")).left(64),
				"grid":art.pixels,"strokes":art.strokes,"status":art.get("status",""),
				"updated":str(art.get("updated_at",""))})
	result.sort_custom(func(a,b): return a.updated > b.updated)
	return result
