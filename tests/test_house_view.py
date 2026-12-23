"""Check the connected camera and local interaction boundaries in a disposable home."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))
import home_rooms


PROBE = r'''extends SceneTree
const INDEX := "res://data/world_index.json"
var main
var house
var bridge

func _initialize():
	call_deferred("run")

func write_index(doc: Dictionary):
	var file := FileAccess.open(INDEX, FileAccess.WRITE)
	file.store_string(JSON.stringify(doc))
	file.close()

func press(code):
	var key := InputEventKey.new()
	key.keycode = code
	key.pressed = true
	main._unhandled_input(key)

func check_framing():
	var bounds = root.get_visible_rect().grow(-2.0)
	for p in house._corners:
		var point = p - house.origin
		assert(main._camera.is_position_in_frustum(point))
		assert(bounds.has_point(main._camera.unproject_position(point)))

func run():
	main = load("res://scenes/Main.tscn").instantiate()
	root.add_child(main)
	current_scene = main
	main.autonomy.set_process(false)
	house = main._house
	bridge = main.http_bridge
	assert(not bridge._server.is_listening() and not main.data_bridge._scheduled)
	await process_frame
	var world: Dictionary = JSON.parse_string(FileAccess.get_file_as_string(INDEX))
	var start = main.character.global_position
	var builder = main.room_builder
	assert(house.active and builder.use_connected_shell and builder._shell_node == null)
	assert(house.neighbors.layouts.size() == 9 and main._zone_views.size() >= 10)
	assert("sunny_cat" in builder.get_all_item_ids() and "stove" not in builder.get_all_item_ids())
	for size in [Vector2i(1280,800),Vector2i(720,960),Vector2i(1600,800)]:
		root.size = size
		await process_frame
		for yaw in [0,23,90,160,225,272]:
			main._orbit_yaw = yaw
			main._update_camera_transform()
			check_framing()
	for index in range(2,11):
		main._focus_zone(index)
		assert(main._view_room == house.ROOMS[index - 2])
		assert(main._camera_pivot.position + house.origin == house.room_box(main._view_room).get_center())
	main.hud._chat_input.grab_focus()
	await process_frame
	press(KEY_F)
	assert(not main.camera_follow_character)
	main.hud._chat_input.release_focus()
	press(KEY_F)
	assert(main.camera_follow_character)
	press(KEY_V)
	assert(not main.camera_follow_character and main._zone_anchor.is_empty())
	# Pinning a read-only strip must leave the whole floor plan visible and pickable.
	var normal = main._cam_distance
	main._on_tray_menu_id_pressed(main.NEED_STRIP_MENU)
	main._process(0.1)
	var panel = main.hud.need_panel
	assert(panel.pinned and main._cam_distance > normal)
	check_framing()
	for p in house._corners:
		assert(main._camera.unproject_position(p - house.origin).y < panel.position.y)
	# Disconnected floor taps keep the overview and never create invitations.
	var kitchen_point = house.neighbors.origins.kitchen + Vector3(2.5,0,3.5) - house.origin
	main._try_pick_item(main._camera.unproject_position(kitchen_point))
	assert(main._view_room.is_empty() and main.spot.draft.is_empty() and not main.spot.moving())
	assert(house.floor_at(Vector3(-50,1,-50), Vector3.DOWN) == "")
	assert(house.floor_at(Vector3(0,1,0), Vector3.UP) == "")
	main._on_tray_menu_id_pressed(main.NEED_STRIP_MENU)
	main._process(0.1)
	press(KEY_V)
	assert(not panel.visible and is_equal_approx(main._cam_distance, normal))
	assert(not main.autonomy.is_paused and main.autonomy.recording_allowed)
	assert(main.character.global_position == start and builder.active_room_id == "main_room")
	assert(bridge._walking_decision.is_empty() and not main.character._is_walking)
	assert(JSON.parse_string(FileAccess.get_file_as_string(INDEX)) == world)
	# Rebase in a fixed view. The new room becomes interactive without any camera jump.
	main._focus_zone(9)
	var before = main._camera.global_position + house.origin
	var shell = house.shell
	world.active_room_id = "kitchen"
	world.character_pose = {"room_id":"kitchen","grid":[2,0]}
	write_index(world)
	assert(bridge._handle_sync_world({}).ok)
	assert(house.active and house.shell == shell and main._view_room == "kitchen")
	assert((main._camera.global_position + house.origin).is_equal_approx(before))
	assert(main.character.global_position == Vector3(2.5,0,0.5))
	assert(house.floor_at(Vector3(2.5,5,2.5), Vector3.DOWN) == "kitchen")
	assert(house.floor_at(Vector3(2.5,5,-2.5), Vector3.DOWN) == "main_room")
	assert("stove" in builder.get_all_item_ids() and "sunny_cat" not in builder.get_all_item_ids())
	assert(house.neighbors.get_node("View_main_room").visible)
	press(KEY_F)
	main.character.set_private_use(true)
	main._process(1.0)
	assert(not main.character.visible and main._cam_distance >= 28)
	assert(main._follow_target() == builder.get_room_center())
	main.set_visual_style("classic")
	assert(house.active and not main.character.visible)
	main.character.set_private_use(false)
	main.set_visual_style("upgraded")
	main._process(0.1)
	assert(main._cam_distance < 28 and main.character.visible)
	# A partial file must not rebuild the live character or lose a pending action.
	var old = main.character.global_position
	var broken = world.duplicate(true)
	broken.connections.pop_back()
	write_index(broken)
	main._process(2.1)
	assert(not house.active and builder._shell_node != null)
	write_index(world)
	main._process(2.1)
	assert(house.active and builder._shell_node == null and not main.autonomy.is_paused)
	assert(old == main.character.global_position)
	var live = main._live_layout
	main._apply_layout(live, false)
	assert(not house.active and main.autonomy.is_paused and not main.autonomy.recording_allowed)
	assert(house.neighbors.get_child_count() == 0)
	main._apply_layout(live, true)
	assert(house.active)
	check_framing()
	print("HOUSE_VIEW_OK")
	quit()
'''


class HouseViewTest(unittest.TestCase):
    def test_connected_view(self):
        world, layouts = home_rooms.build_home(home_rooms.example_layout())
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "scene"
            for name in ("scripts", "shaders", "scenes"):
                shutil.copytree(ROOT / name, p / name)
            for name in ("project.godot", "icon.svg"):
                shutil.copyfile(ROOT / name, p / name)
            data = p / "data"
            (data / "rooms").mkdir(parents=True)
            (data / "brain_config.json").write_text('{"enabled":false}')
            (data / "integrations.json").write_text('{}')
            (data / ".needs").mkdir()
            names = ["satiety", "energy", "cleanliness", "fun", "company"]
            (data / "needs_policy.json").write_text('{"enabled":true}')
            (data / ".needs/state.json").write_text(json.dumps({
                "enabled": [], "values": {}, "isolated": False, "version": 1,
                "policy": {"allowed": names, "revision": 1},
            }))
            (data / "world_index.json").write_text(json.dumps(world))
            for key, layout in layouts.items():
                (data / world["rooms"][key]["layout_file"]).write_text(json.dumps(layout))
            (p / "probe.gd").write_text(PROBE)
            for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "80"]):
                proc = subprocess.run([os.environ.get("GODOT_BIN", "godot"), "--headless", *args],
                                      capture_output=True, text=True, timeout=60, cwd=p,
                                      env={"HOME": tmp, "PATH": os.environ["PATH"],
                                           "KQS_ROOM_URL": "http://127.0.0.1:1"})
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertNotIn("ERROR:", proc.stderr, proc.stderr)
            self.assertIn("HOUSE_VIEW_OK", proc.stdout, proc.stdout + proc.stderr)
            for key, layout in layouts.items():
                self.assertEqual(json.loads((data / world["rooms"][key]["layout_file"]).read_text()), layout)


if __name__ == "__main__":
    unittest.main()
