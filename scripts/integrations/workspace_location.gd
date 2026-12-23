extends RefCounted

static func root(home: String) -> String:
	var parent := home.path_join("Library/Application Support/KuangquanshuiHome")
	if FileAccess.file_exists(parent.path_join("resident.ready")):
		return parent.path_join("resident")
	return home.path_join("Documents/Kuangquanshui")
