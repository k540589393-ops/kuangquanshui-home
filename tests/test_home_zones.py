"""Room views and decoration must leave furniture, navigation and live mode alone."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

PROBE = r'''extends SceneTree

# Deliberately don't create the life engine, HTTP bridge or desktop controller.
class Viewer extends "res://scripts/main.gd":
	func _ready() -> void:
		_setup_environment_and_lights()
		_setup_camera()
		room_builder = RoomBuilder.new()
		add_child(room_builder)
		room_builder.set_process(false)
		hud = RoomHUD.new()
		add_child(hud)
		hud.zone_selected.connect(_focus_zone)
		_zone_tray = PopupMenu.new()
		add_child(_zone_tray)
		_zone_tray.id_pressed.connect(_focus_zone)
	func _process(_delta: float) -> void: pass
	func _unhandled_input(_event: InputEvent) -> void: pass

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var v := Viewer.new()
	root.add_child(v)
	var layout := {"grid_size":[10,10], "theme":"cozy_wood", "items":[
		{"id":"pc","type":"computer","grid":[2,1],"footprint":[2,1],"interact_cell":[2,2]},
		{"id":"shelf","type":"bookshelf","grid":[5,1],"footprint":[2,1],"interact_cell":[5,2]},
		{"id":"window","type":"window","grid":[8,0],"footprint":[2,1],"interact_cell":[8,1]},
		{"id":"canvas","type":"easel","grid":[8,3],"rotation":270,"interact_cell":[7,3]},
		{"id":"bed","type":"bed","grid":[1,7],"footprint":[2,3],"interact_cell":[3,7]},
		{"id":"paper","type":"diary","grid":[4,8],"rotation":180,"interact_cell":[4,7]},
		{"id":"sunny_cat","type":"sunny_cat","grid":[6,5],"rotation":220,"interact_cell":[5,5]},
		{"id":"rug","type":"rug","grid":[4,4],"footprint":[3,3],"walkable":true},
		{"id":"wall","type":"photo_wall","grid":[0,3],"footprint":[1,3],"interact_cell":[1,4]},
		{"id":"case","type":"storage_box","grid":[8,8],"rotation":180,"footprint":[2,1],"interact_cell":[8,7]},
		{"id":"test","type":"custom","grid":[6,2],"voxels":[[0,0,0,"#FEDBAA"]],"interact_cell":[6,3]}
	]}
	var original := layout.duplicate(true)
	var room := v.room_builder
	v._live_layout = layout
	room.build_from_layout(layout)
	room.update_item_state("pc", {"active":false})
	var cat_state := room.get_environment_object_raw_state("sunny_cat").duplicate(true)
	var custom: Node = room._item_nodes["test"].get_node("MeshPivot").get_child(0)
	var point := room.get_item_interaction_point("canvas", "canvas_cell", {"col":4, "row":1})
	assert(point.ok and point.normal.is_equal_approx(Vector3.LEFT))
	v._refresh_zone_views(layout, false)
	assert(v._zone_views.size() == 7 and v._zone_tray.item_count == 8)
	var popup := v.hud._zone_menu.get_popup()
	assert(popup.item_count == 8 and popup.get_item_text(2) == "窗边阅读区")
	for i in range(1, 8):
		popup.id_pressed.emit(i)
		assert(v._zone_anchor == v._zone_views[i-1].item_id)
		assert(v._camera_pivot.position == v._zone_views[i-1].position)
		assert(v._cam_distance < 18)
	v._zone_tray.id_pressed.emit(3)
	assert(v._zone_anchor == "canvas" and v._orbit_yaw < 0)
	for style in ["classic","upgraded"]:
		v.set_visual_style(style)
		await process_frame
		assert(v._is_live_mode and v._zone_anchor == "canvas")
		assert(room._shell_node.has_node("InlaidFloor") == (style == "upgraded"))
		assert(room._item_nodes.sunny_cat.has_node("MeshPivot/SunnyCat/CatHead"))
		assert(room._item_nodes.test.get_node("MeshPivot").get_child(0) == custom)
		assert(room.get_environment_object_raw_state("sunny_cat") == cat_state)
		assert(not room.get_item_state("pc").active)
		assert(room.get_item_interaction_point("canvas", "canvas_cell", {"col":4,"row":1}) == point)
		assert(room.current_layout == original and layout == original)
	var nav := RoomGridPathfinder.new()
	nav.rebuild_from_layout(room.current_layout)
	for item in layout.items:
		if item.has("interact_cell"):
			var cell := room.get_item_interact_cell(item.id)
			assert(nav.is_walkable(cell) and not nav.astar.get_id_path(Vector2i(4,4), cell).is_empty())
	var moved := {"grid_size":[9,6],"items":[{"id":"canvas","type":"easel","grid":[4,2],"rotation":90}]}
	room.build_from_layout(moved)
	v._refresh_zone_views(moved, true)
	assert(v._zone_views.size() == 1 and v._zone_anchor == "canvas")
	assert(v._camera_pivot.position.x == 4.5 and v._orbit_yaw == 121)
	v._refresh_zone_views({"items":[]}, true)
	assert(v._zone_anchor.is_empty() and v._cam_distance > 30 and not v.hud._zone_menu.visible)
	for orphan in [v._veil_layer,v._detail_layer,v._gallery,v.activity_view,v.privacy_veil,v.audience_panel,v.showcase]:
		orphan.free()
	v.free()
	print("ZONE_CHECK_OK")
	quit(0)
'''


class ZoneNavigationTest(unittest.TestCase):
    def test_zone_cameras_and_style_refresh(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "room"
            for folder in ("scripts", "shaders", "scenes"):
                shutil.copytree(ROOT / folder, project / folder)
            for file in ("project.godot", "icon.svg"):
                shutil.copy(ROOT / file, project)
            (project / "zone_probe.gd").write_text(PROBE, encoding="utf-8")
            for args in (["--editor", "--import"], ["--script", "zone_probe.gd", "--quit-after", "60"]):
                p = subprocess.run(
                    [os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", str(project), *args],
                    capture_output=True, text=True, timeout=45,
                    env={**os.environ, "HOME": tmp, "KQS_ROOM_URL": "http://127.0.0.1:1"},
                )
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertNotIn("SCRIPT ERROR", p.stderr, p.stderr)
            self.assertIn("ZONE_CHECK_OK", p.stdout, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
