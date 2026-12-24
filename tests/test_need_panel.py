"""Local read-only need card in a disposable headless scene with synthetic values."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

PROBE = r'''extends SceneTree

const POLICY := "res://data/needs_policy.json"
const STATE := "res://data/.needs/state.json"
var main
var panel
var hotkey := InputEventKey.new()

func _initialize() -> void:
	call_deferred("run")

func write_fixture(path: String, obj: Dictionary) -> void:
	var f := FileAccess.open(path, FileAccess.WRITE)
	f.store_string(JSON.stringify(obj))
	f.close()

func press_n() -> void:
	main._unhandled_input(hotkey)

func assert_closed() -> void:
	assert(not panel.visible and not panel.pinned and panel._values.is_empty())

func pin():
	main._on_tray_menu_id_pressed(main.NEED_STRIP_MENU)

func check_strip(journal: Dictionary) -> void:
	root.size = Vector2i(1280,800)
	main.autonomy.set_process(false)
	var before = main.character.global_position
	var original = FileAccess.get_file_as_string(STATE)
	var menu := PopupMenu.new()
	main.add_child(menu)
	main._tray_menu = menu
	menu.add_check_item("needs", main.NEED_STRIP_MENU)
	main.hud._chat_input.grab_focus()
	await process_frame
	hotkey.shift_pressed = true
	press_n()
	assert_closed()
	main.hud._chat_input.release_focus()
	press_n()
	assert(panel.pinned and panel.visible and menu.is_item_checked(0))
	assert(panel._values == journal.values and panel.mouse_filter == Control.MOUSE_FILTER_IGNORE)
	assert(panel.position.y + panel.size.y <= root.size.y - 96)
	assert(not panel.get_rect().intersects(main.hud._chat_panel.get_rect()), str(root.size, panel.get_rect(), main.hud._chat_panel.get_rect()))
	main._on_desktop_mode_changed(MacOSDesktopMode.Mode.WALLPAPER_PINNED, "")
	assert(main.hud.is_hud_hidden() and panel.is_visible_in_tree() and panel.pinned)
	assert(main.http_bridge._handle_capture_preview({}).error == "private_overlay")
	assert(FileAccess.get_file_as_string(STATE) == original)
	assert(main.character.global_position == before and not main.character._is_walking)
	var mixed = journal.duplicate(true)
	mixed.enabled = ["satiety","energy","cleanliness","fun"]
	mixed.values.erase("fun")
	write_fixture(STATE,mixed)
	panel._process(0.6)
	assert(panel._values.satiety == 0 and panel._values.energy == 100)
	assert(panel._values.fun == null and panel._values.company == "未启用")
	mixed.enabled = []
	write_fixture(STATE,mixed)
	panel._process(0.6)
	assert(panel._values.size() == 5 and panel._values.values().all(func(v): return v == "未启用"))
	panel.avoid_cards(Vector2(416,280))
	assert(panel.position.x >= 416 and panel.get_rect().end.x <= root.size.x - 280)
	panel.avoid_cards(Vector2.ZERO)
	for dims in [Vector2i(390,700), Vector2i(800,500), Vector2i(2940,1912), Vector2i(1280,800)]:
		root.size = dims
		await process_frame
		assert(root.get_visible_rect().encloses(panel.get_rect()))
	write_fixture(STATE,journal)
	panel._process(0.6)
	assert(panel._values == journal.values)
	main.character.set_private_use(true)
	assert_closed()
	assert(not menu.is_item_checked(0))
	assert(main.http_bridge._handle_capture_preview({}).error == "private_overlay")
	pin()
	assert_closed()
	main.character.set_private_use(false)
	assert_closed()
	pin()
	assert(panel.pinned)
	main._set_public_view(true)
	assert_closed()
	pin()
	assert_closed()
	main._set_public_view(false)
	pin()
	main.privacy_veil.set_active(true,false)
	assert_closed()
	main.privacy_veil.set_active(false,false)
	pin()
	main._is_live_mode = false
	main._process(0.1)
	assert_closed()
	main._is_live_mode = true
	pin()
	main.autonomy.is_paused = true
	main._process(0.1)
	assert_closed()
	main.autonomy.is_paused = false
	pin()
	write_fixture(POLICY,{"enabled":false})
	panel._process(0.6)
	assert_closed()
	write_fixture(POLICY,{"enabled":true})
	pin()
	main._on_desktop_mode_changed(MacOSDesktopMode.Mode.WINDOWED, "")
	assert(panel.visible and panel.pinned and not main.hud.is_hud_hidden())
	main.hud.toggle_hud_visibility()
	assert_closed()
	pin()
	assert_closed()
	main.hud.toggle_hud_visibility()
	pin()
	assert(panel.visible)
	press_n()
	hotkey.shift_pressed = false
	assert_closed()
	assert(FileAccess.get_file_as_string(STATE) == original)

func run() -> void:
	main = load("res://scenes/Main.tscn").instantiate()
	root.add_child(main)
	current_scene = main
	panel = main.hud.need_panel
	assert(not main.http_bridge._server.is_listening() and not main.data_bridge._scheduled)
	hotkey.keycode = KEY_N
	hotkey.pressed = true
	await process_frame
	assert_closed()
	press_n()
	assert_closed()
	assert(not FileAccess.file_exists(POLICY) and not DirAccess.dir_exists_absolute("res://data/.needs"))
	var policy := {"enabled":true,"allowed":["fun","energy","company"],"revision":2,"extra":"private"}
	var journal := {"version":1,"isolated":false,"enabled":["energy","fun"],
		"policy":{"allowed":["energy","fun","company"],"revision":2,"mtime":1700000000000000000},
		"values":{"energy":78.7,"cleanliness":24,"company":88},"notes":{"preference":"secret-note"}}
	write_fixture(POLICY, policy)
	press_n()
	assert_closed()
	assert(not DirAccess.dir_exists_absolute("res://data/.needs"))
	DirAccess.make_dir_absolute("res://data/.needs")
	write_fixture(STATE, journal)
	main.hud._chat_input.grab_focus()
	await process_frame
	assert(main.hud._chat_input.has_focus())
	press_n()
	assert_closed()
	main.hud._chat_input.release_focus()
	hotkey.ctrl_pressed = true
	press_n()
	assert_closed()
	hotkey.ctrl_pressed = false
	press_n()
	assert(panel.visible and panel._values == {"energy":79,"fun":null})
	await process_frame
	assert(not "secret-note" in JSON.stringify(main.http_bridge._handle_get_state()))
	assert(main.http_bridge._handle_capture_preview({}).error == "private_overlay")
	press_n()
	assert_closed()
	assert(main.http_bridge._handle_capture_preview({}).error == "private_overlay")
	press_n()
	main._set_public_view(true)
	assert_closed()
	press_n()
	assert_closed()
	main._set_public_view(false)
	assert_closed()
	press_n()
	main.privacy_veil.set_active(true,false)
	assert_closed()
	press_n()
	assert_closed()
	main.privacy_veil.set_active(false,false)
	press_n()
	main.hud.toggle_hud_visibility()
	assert_closed()
	press_n()
	assert_closed()
	main.hud.toggle_hud_visibility()
	press_n()
	main.autonomy.is_paused = true
	await process_frame
	assert_closed()
	main.autonomy.is_paused = false
	for changes in [{"enabled":false},{"enabled":1},{"revision":3},{"revision":2.5},
			{"allowed":["fun","energy"]},{"allowed":["fun","energy","company","unknown"]}]:
		write_fixture(POLICY,policy)
		press_n()
		assert(panel.visible)
		var changed := policy.duplicate()
		changed.merge(changes,true)
		write_fixture(POLICY,changed)
		panel._process(0.6)
		assert_closed()
	write_fixture(POLICY,policy)
	for changes in [{"version":2},{"isolated":true},{"enabled":[]},{"enabled":["cleanliness"]},
			{"values":{"energy":-1}},{"values":{"energy":"SECRET"}},{"values":{"energy":true}}]:
		var broken := journal.duplicate()
		broken.merge(changes,true)
		write_fixture(STATE,broken)
		press_n()
		assert_closed()
	# The new readings have their own ledger. An old value is never shown in its place.
	write_fixture(POLICY,{"enabled":true,"mode":"living"})
	press_n()
	assert_closed()
	var living=journal.duplicate(true)
	living.enabled=["satiety","energy","cleanliness","fun","company"]
	living.policy={"revision":1,"allowed":living.enabled,"mode":"living"}
	living.readings={"satiety":{"water":66,"food_groups":["果蔬","PRIVATE"]},"energy":{"sleepiness":31,"strain":11,"rest_minutes":32,"bed_minutes":20},"cleanliness":{"hands":90,"clothes":75}}
	living.experience={"fun":{"variety":3,"repeated":1},"company":{"count":2}}
	living.environment={"warmth":22,"light":"柔光","sound":"雨声","occupied":2,"comfort":90}
	living.details={"fun":{"growth":{"interests":1,"skills":3},"self":{"inspiration":"PRIVATE"}}}
	living.values={"satiety":82,"energy":11,"cleanliness":61,"fun":53,"company":50}
	write_fixture("res://data/.needs/living.json",living)
	press_n()
	assert(panel.visible and panel._values==living.values)
	assert(panel.consume(panel.get_global_rect().get_center()) and panel.visible)
	assert(not "levels" in main.http_bridge._handle_get_state())
	assert(panel._lines.size()==8 and "66" in panel._lines[0] and "PRIVATE" not in str(panel._lines))
	assert(main.http_bridge._handle_capture_preview({}).error == "private_overlay")
	living.readings.satiety.water=50
	write_fixture("res://data/.needs/living.json",living)
	panel._process(.6)
	assert("50" in panel._lines[0])
	var desktop_size=Vector2i(1280,800)
	root.size=Vector2i(360,450)
	await process_frame
	assert(root.get_visible_rect().encloses(panel.get_global_rect()))
	root.size=desktop_size
	await process_frame
	assert(panel.consume(panel.get_global_rect().position+Vector2(panel.size.x-20,24)))
	assert_closed()
	main._on_desktop_mode_changed(MacOSDesktopMode.Mode.WALLPAPER_PINNED,"")
	press_n()
	assert(panel.visible and main.hud.is_hud_hidden())
	main._check_need_panel()
	assert(panel.visible)
	var point=panel.get_global_rect().position+Vector2(panel.size.x-20,24)
	main._wallpaper_click((int(point.x/root.size.x*10000)<<16)+int(point.y/root.size.y*10000))
	assert_closed()
	main._on_desktop_mode_changed(MacOSDesktopMode.Mode.WINDOWED,"")
	pin()
	assert(panel.pinned and panel._values==living.values and panel._lines.is_empty())
	pin()
	assert_closed()
	DirAccess.remove_absolute("res://data/.needs/living.json")
	# Default policy keys, zero, fully rated and unrated are distinct.
	write_fixture(POLICY,{"enabled":true})
	journal.enabled = ["satiety","energy","cleanliness","fun","company"]
	journal.policy = {"revision":1,"allowed":journal.enabled}
	journal.values = {"satiety":0,"energy":100,"cleanliness":60,"fun":0,"company":99}
	write_fixture(STATE,journal)
	press_n()
	assert(panel.visible and panel._values == journal.values)
	await process_frame
	assert(panel.get_rect().size.y > 200)
	press_n()
	await check_strip(journal)
	pin()
	assert(panel.pinned)
	DirAccess.remove_absolute(STATE)
	panel._process(0.6)
	assert_closed()
	assert(not FileAccess.file_exists(STATE))
	# Redirected local metadata is not a grant.
	var other := "res://data/untrusted.json"
	var data := DirAccess.open("res://data")
	write_fixture(other, journal)
	assert(data.create_link(ProjectSettings.globalize_path(other), ".needs/state.json") == OK)
	pin()
	assert_closed()
	press_n()
	assert_closed()
	DirAccess.remove_absolute(STATE)
	write_fixture(STATE,journal)
	DirAccess.remove_absolute(POLICY)
	write_fixture(other,{"enabled":true})
	assert(data.create_link(ProjectSettings.globalize_path(other), "needs_policy.json") == OK)
	pin()
	assert_closed()
	press_n()
	assert_closed()
	DirAccess.remove_absolute(STATE)
	print("NEED_PANEL_OK")
	quit()
'''


class NeedPanelTest(unittest.TestCase):
    def test_private_read_only_panel(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder) / "scene"
            for name in ("scripts", "shaders", "scenes"):
                shutil.copytree(ROOT / name, root / name)
            for name in ("project.godot", "icon.svg"):
                shutil.copyfile(ROOT / name, root / name)
            data = root / "data"
            data.mkdir()
            (data / "room_layout.json").write_text(json.dumps({"grid_size": [8, 8], "items": []}))
            (data / "brain_config.json").write_text('{"enabled":false}')
            (data / "integrations.json").write_text('{}')
            (root / "probe.gd").write_text(PROBE)
            for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "90"]):
                p = subprocess.run([os.environ.get("GODOT_BIN", "godot"), "--headless", "--path",
                                    str(root), *args], capture_output=True, text=True, timeout=45,
                                   cwd=root, env={"HOME": folder, "PATH": os.environ["PATH"]})
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertNotIn("SCRIPT ERROR", p.stderr, p.stderr)
            self.assertIn("NEED_PANEL_OK", p.stdout, p.stdout + p.stderr)
            self.assertFalse((root / "previews").exists())
            self.assertEqual(list((data / ".needs").iterdir()), [])


if __name__ == "__main__":
    unittest.main()
