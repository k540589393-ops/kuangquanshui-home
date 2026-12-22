extends RefCounted
## A view of existing furniture. No coordinates or assignments are written to a save.
## Views are relative to the actual furniture pivot, even when a room is rearranged.

const ZONES := {
	"stove": {"title": "烹饪台", "yaw": 30, "pitch": -28, "height": 0.96, "distance": 10.9},
	"kitchen_sink": {"title": "清洗区", "yaw": 22, "pitch": -36, "height": 0.85, "distance": 9.8},
	"dining_table": {"title": "餐桌", "yaw": 28, "pitch": -36, "height": 0.56, "distance": 10.5},
	"washbasin": {"title": "洗漱台", "yaw": 25, "pitch": -25, "height": 0.99, "distance": 11.8},
	"computer": {"title": "电脑工作区", "yaw": 24, "pitch": -27, "height": 1.0, "distance": 11.8},
	"bookshelf": {"title": "窗边阅读区", "yaw": 25, "pitch": -26, "height": 1.1, "distance": 13.4},
	"easel": {"title": "绘画区", "yaw": 31, "pitch": -26, "height": 0.85, "distance": 10.4},
	"sunny_cat": {"title": "猫咪客厅", "yaw": 100, "pitch": -30, "height": 0.66, "distance": 9.8},
	"bed": {"title": "休息与日记", "yaw": 30, "pitch": -40, "height": 0.67, "distance": 13.9},
	"photo_wall": {"title": "照片廊", "yaw": 70, "pitch": -20, "height": 1.32, "distance": 10.8},
	"storage_box": {"title": "手作收纳区", "yaw": 25, "pitch": -32, "height": 0.56, "distance": 10.5},
}


static func center(item: Dictionary) -> Vector2:
	var grid: Array = item.get("grid", [0, 0])
	var fp: Array = item.get("footprint", [1, 1])
	return Vector2(grid[0] + fp[0] * 0.5, grid[1] + fp[1] * 0.5)


static func views(layout: Dictionary) -> Array[Dictionary]:
	var result: Array[Dictionary] = []
	var items: Array = layout.get("items", [])
	for kind in ZONES:
		var count := 0
		for item in items:
			if not item is Dictionary or item.get("type") != kind:
				continue
			count += 1
			var view: Dictionary = ZONES[kind].duplicate()
			var point := center(item)
			if kind == "bookshelf":
				# Only include a window when it is actually near the books.
				view.title = "阅读区"
				for other in items:
					if other is Dictionary and other.get("type") == "window" and point.distance_to(center(other)) <= 3.5:
						view.title = "窗边阅读区"
						point = point.lerp(center(other), 0.36)
						break
			elif kind == "bed":
				view.title = "休息区"
				for other in items:
					if other is Dictionary and other.get("type") == "diary" and point.distance_to(center(other)) <= 3.2:
						view.title = "休息与日记"
						point = point.lerp(center(other), 0.35)
						break
			elif kind == "sunny_cat":
				for other in items:
					if other is Dictionary and other.get("type") == "rug" and point.distance_to(center(other)) <= 2.0:
						point = point.lerp(center(other), 0.64)
						break
			view.item_id = str(item.get("id", ""))
			view.kind = kind
			view.position = Vector3(point.x, view.height, point.y)
			view.yaw = wrapf(float(view.yaw) + float(item.get("rotation", 0)), -180.0, 180.0)
			if count > 1:
				view.title += " %d" % count
			result.append(view)
	return result
