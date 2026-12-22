extends RefCounted

## A single local file, independent of kitchen stock, room layouts and memories
## owned by other systems. Corruption or a concurrent edit never starts a new home.
const LIMIT := 8 * 1024 * 1024
var _path := ""
var _digest := ""


func _safe(create: bool) -> bool:
	var folder := _path.get_base_dir()
	if folder.get_base_dir() == ProjectSettings.globalize_path("res://data"):
		var project := DirAccess.open("res://")
		if project == null or project.is_link("data"):
			return false
		if not project.dir_exists("data") and (not create or project.make_dir("data") != OK):
			return false
	var parent := DirAccess.open(folder.get_base_dir())
	if parent == null or parent.is_link(folder.get_file()):
		return false
	if not parent.dir_exists(folder.get_file()):
		if not create or DirAccess.make_dir_absolute(folder) != OK:
			return false
		if OS.get_name() in ["macOS","Linux"] and FileAccess.set_unix_permissions(folder,448) != OK:
			return false
	var dir := DirAccess.open(folder)
	return dir != null and not dir.is_link(_path.get_file()) and not dir.dir_exists(_path.get_file())


# Empty dictionary means absent. An unreadable, damaged or linked file returns
# null and must never be replaced. Godot parses JSON integers as floats.
func load_state(path: String) -> Variant:
	_path = ProjectSettings.globalize_path(path)
	_digest = ""
	if not _safe(true):
		return null
	if not FileAccess.file_exists(_path):
		return {}
	var file := FileAccess.open(_path,FileAccess.READ)
	if file == null or file.get_length() > LIMIT:
		return null
	var text := file.get_as_text()
	file.close()
	var parser := JSON.new()
	if parser.parse(text) != OK or not parser.data is Dictionary:
		return null
	var state: Dictionary = parser.data
	var checksum = state.get("_checksum")
	state.erase("_checksum")
	if state.is_empty() or not checksum is String or checksum != JSON.stringify(state).sha256_text():
		return null
	_digest = text.sha256_text()
	return state


func current() -> bool:
	if not _safe(false):
		return false
	if not FileAccess.file_exists(_path):
		return _digest.is_empty()
	return not _digest.is_empty() and FileAccess.get_sha256(_path) == _digest


func save(state: Dictionary) -> bool:
	if not current():
		return false
	var doc: Dictionary = JSON.parse_string(JSON.stringify(state))
	doc["_checksum"] = JSON.stringify(doc).sha256_text()
	var text := JSON.stringify(doc)
	if text.to_utf8_buffer().size() > LIMIT:
		return false
	var tmp := _path + "." + Crypto.new().generate_random_bytes(12).hex_encode() + ".tmp"
	var file := FileAccess.open(tmp,FileAccess.WRITE)
	if file == null:
		return false
	var ok := OS.get_name() not in ["macOS","Linux"] or FileAccess.set_unix_permissions(tmp,384) == OK
	if ok:
		file.store_string(text)
		file.flush()
		ok = file.get_error() == OK
	file.close()
	var digest := text.sha256_text()
	if not ok or FileAccess.get_sha256(tmp) != digest or not current() or DirAccess.rename_absolute(tmp,_path) != OK:
		DirAccess.remove_absolute(tmp)
		return false
	_digest = digest
	return true
