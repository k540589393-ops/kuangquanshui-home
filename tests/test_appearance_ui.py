"""Exercise the fitting sheet in a disposable nine-room scene with no live bridges."""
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
var main
var panel
var model
var actor
var house

func _initialize():
	call_deferred("run")

func key(code):
	var event := InputEventKey.new()
	event.keycode = code
	event.pressed = true
	if panel.visible:
		panel._input(event)
	else:
		main._unhandled_input(event)

func click(id: String):
	var button: Button = panel._buttons[id]
	assert(button.is_visible_in_tree() and not button.disabled, id)
	button.pressed.emit()

func activity() -> Array:
	return [actor.global_transform, actor._is_walking, actor._path, actor._path_idx,
		actor._look_target, actor._has_look_target, actor._current_pose,
		main.http_bridge._walking_decision, main.autonomy.current_item_id,
		main.autonomy.current_activity_name, main.autonomy.current_wish_title,
		main.autonomy.get_active_decision_summary(), main.autonomy.get_pending_owner_interaction(),
		main.room_builder.active_room_id, main.room_builder._item_states,
		main.room_builder.current_layout, house.neighbors.layouts].duplicate(true)

func lighting() -> Array:
	var env = main._world_env.environment
	return [main._sun_light.light_color, main._sun_light.light_energy, main._sun_light.rotation,
		main._fill_light.light_color, main._fill_light.light_energy, main._room_lamp.light_energy,
		env.ambient_light_color, env.ambient_light_energy, env.background_color]

func check_cancel():
	var start = model.snapshot()
	var sun = lighting()
	var camera = main._camera.global_transform
	key(KEY_B)
	assert(panel.visible and panel.capture_blocked and panel._room == "main_room")
	assert(main.http_bridge._handle_capture_preview({}).error == "private_overlay")
	click("set1")
	assert(house.shell._finishes.main_room.base == "alcove")
	assert(main.room_builder._finish().base == "sherbet")
	assert(actor._person == "clay" and actor._outfit == "apron")
	var limb = actor._torso.get_node("Limb").get_instance_id()
	actor.set_appearance("clay","apron",{},{},{"hair":"bob156"})
	assert(actor._face_mesh.mesh is QuadMesh)
	assert(actor._torso.get_node("Limb").get_instance_id()==limb)
	actor.set_appearance("clay","apron")
	assert(actor._face_mesh.mesh is ArrayMesh)
	for base in ["moonhair","sketch","moonlace"]:
		assert(main.appearance_view.palette("outfit" if base=="moonlace" else "person",{"base":base}).size()==3)
	assert(main.appearance_view.light.base == "sunset" and lighting() != sun)
	click("portrait")
	assert(main.camera_follow_character and main._camera.global_transform != camera)
	click("undo")
	assert(house.shell._finishes.main_room.original and lighting() == sun)
	click("set2")
	key(KEY_ESCAPE)
	assert(not panel.visible and panel.capture_blocked)
	assert(main.http_bridge._handle_capture_preview({}).error == "private_overlay")
	assert(main._camera.global_transform.is_equal_approx(camera) and is_zero_approx(main._camera.h_offset))
	assert(not main.camera_follow_character and actor._person == "sea" and actor._outfit == "apron")
	assert(main.room_builder._finish().is_empty() and house.shell._finishes.main_room.original)
	assert(lighting() == sun and model.snapshot() == start and not FileAccess.file_exists(model.PATH))

func check_pieces():
	var start=model.snapshot()
	key(KEY_B)
	click("closet")
	click("lilac")
	assert(actor._pieces.hair=="bob156" and actor._pieces.anklet=="foam154")
	assert(actor._studio_bob and actor._linen and actor._bell_skirt)
	assert(actor._face_mesh.visible and actor._left_leg.get_node("Limb/Joints").get_bone_count()==3)
	for part in model.PIECES:
		click(part)
		assert(actor._pieces[part]=="base")
		for other in model.PIECES:
			if other!=part: assert(actor._pieces[other]!="base")
		click(part+"+")
	click("close")
	assert(model.snapshot()==start and actor._pieces==start.pieces)
	key(KEY_B)
	click("closet")
	click("lilac")
	click("save")
	assert(not panel.visible and model.snapshot().pieces==actor._pieces)
	var again=preload("res://scripts/integrations/appearance.gd").new()
	again.setup()
	assert(again.snapshot()==model.snapshot())
	assert(not model.submit("guest",{"action":"apply","changes":{"hair":"bad"},"rev":again.snapshot().rev}).ok)

func check_rooms():
	var sun = lighting()
	key(KEY_B)
	click("next")
	assert(panel._room == "study" and main._view_room == "study")
	click("architecture+")
	assert(house.shell._finishes.study.base == "barn" and house.shell._finishes.main_room.original)
	assert(house.neighbors._furnishings.is_empty())
	click("furniture+")
	assert(house.neighbors._furnishings.study.base == "walnut" and main.room_builder._finish().is_empty())
	click("person+")
	assert(actor._person == "pixel" and actor._outfit == "apron" and lighting() == sun)
	click("outfit-")
	assert(actor._person == "pixel" and actor._outfit == "cape" and lighting() == sun)
	click("light+")
	assert(actor._person == "pixel" and actor._outfit == "cape" and lighting() != sun)
	assert(main.appearance_view.light.base == "dawn" and model.snapshot().rev == 0)
	click("save")
	var state = model.snapshot()
	assert(not panel.visible and main._view_room.is_empty() and state.rev == 1)
	assert(state.rooms.study == {"architecture":"barn","furniture":"walnut"})
	assert(state.rooms.main_room == {"architecture":"sea","furniture":"sea"})
	assert(state.person == "pixel" and state.outfit == "cape" and state.light == "dawn")
	var persisted = main.Looks.new()
	persisted.setup()
	assert(persisted.available() and persisted.snapshot() == state)

func check_custom_and_conflict():
	key(KEY_B)
	click("architecture*")
	assert(panel._buttons.save.disabled and panel._colors == ["#fff0d3","#de9d67","#e7b582"])
	assert(house.shell._finishes.main_room.original)
	click("ink3")
	click("tone1")
	click("ink0")
	click("pattern")
	var finish = house.shell._finishes.main_room
	assert(finish.base == "sea" and finish.wall == Color(panel.TINTS[3]))
	assert(finish.trim == Color(panel.TINTS[0]) and finish.pattern == "stripe")
	assert(model.snapshot().designs.is_empty())
	click("save")
	var saved = model.snapshot()
	var id = saved.rooms.main_room.architecture
	assert(saved.rev == 2 and saved.designs[id].author == "guest")
	key(KEY_B)
	click("set1")
	var draft = panel._draft.duplicate(true)
	assert(draft.rev == saved.rev and actor._person == "clay")
	var reply = model.respond({"action":"apply", "changes":{"outfit":"toggle"}, "rev":saved.rev})
	assert(reply.ok and reply.rev == saved.rev+1 and not panel.visible)
	assert(model.submit("guest",draft).error == "stale_revision")
	assert(model.snapshot().rooms == saved.rooms and actor._outfit == "toggle")
	assert(actor._person == saved.person and main.appearance_view.light.base == saved.light)
	assert(house.shell._finishes.main_room.pattern == "stripe" and main.room_builder._finish().is_empty())

func set_gate(gate: String, active: bool):
	match gate:
		"pause": main.autonomy.is_paused = active
		"private": actor.set_private_use(active)
		"public": main._set_public_view(active)
		"hidden": actor.visible = not active
		"veil": main.privacy_veil.set_active(active,false)
	main._check_need_panel()

func check_privacy():
	var saved = model.snapshot()
	for gate in ["pause","private","public","veil","hidden"]:
		key(KEY_B)
		assert(panel.visible)
		click("outfit+")
		assert(actor._outfit != saved.outfit)
		set_gate(gate,true)
		assert(not panel.visible and panel._draft.is_empty() and panel._base.is_empty(), gate)
		assert(model.context().is_empty() and model.respond({}).error == "unavailable")
		assert(actor._outfit == saved.outfit and model.snapshot() == saved)
		key(KEY_B)
		assert(not panel.visible)
		set_gate(gate,false)

func check_classic():
	var saved = model.snapshot()
	key(KEY_B)
	click("set2")
	main.set_visual_style("classic")
	assert(not panel.visible and actor._style_mode == "classic" and house.active)
	assert(house.shell._finishes.study.original and main.appearance_view.light.is_empty())
	key(KEY_B)
	assert(panel.visible and actor._style_mode == "upgraded")
	click("light-")
	key(KEY_B)
	assert(not panel.visible and actor._style_mode == "classic" and model.snapshot() == saved)
	main.set_visual_style("upgraded")
	assert(actor._style_mode == "upgraded" and actor._person == saved.person and actor._outfit == saved.outfit)
	assert(house.shell._finishes.study.base == "barn" and house.shell._finishes.main_room.pattern == "stripe")
	assert(house.neighbors._furnishings.study.base == "walnut")
	assert(main.appearance_view.light.base == saved.light and model.snapshot() == saved)

func check_clock():
	var saved = model.snapshot()
	main._on_lighting_cycle_pressed()
	var light = lighting()
	assert(main.appearance_view.old_clock)
	key(KEY_B)
	click("light+")
	assert(not main.appearance_view.old_clock and lighting() != light)
	click("close")
	assert(main.appearance_view.old_clock and light == lighting() and model.snapshot() == saved)

func run():
	main = load("res://scenes/Main.tscn").instantiate()
	root.add_child(main)
	current_scene = main
	main.autonomy.set_process(false)
	assert(not main.http_bridge._server.is_listening() and not main.data_bridge._scheduled)
	await process_frame
	panel = main.appearance_panel
	actor = main.character
	house = main._house
	model = main.appearance
	assert(house.active and model.available() and main._can_offer_appearance())
	# Represent an in-flight decision. Everything below runs synchronously within one frame.
	var path: Array[Vector3] = [actor.global_position + Vector3.RIGHT]
	actor.walk_along_path(path,Vector3(2,0,3),true)
	main.http_bridge._walking_decision = "fixture-walk"
	var before = activity()
	check_cancel()
	assert(activity() == before)
	check_rooms()
	assert(activity() == before)
	check_custom_and_conflict()
	assert(activity() == before)
	check_privacy()
	assert(activity() == before)
	check_classic()
	assert(activity() == before)
	check_clock()
	assert(activity() == before)
	assert(not main.autonomy.is_paused and main.autonomy.recording_allowed)
	check_pieces()
	assert(activity() == before)
	print("APPEARANCE_UI_OK")
	quit()
'''


class AppearanceUITest(unittest.TestCase):
    def test_fitting_and_privacy(self):
        world, layouts = home_rooms.build_home(home_rooms.example_layout())
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "scene"
            for name in ("scripts", "shaders", "scenes"):
                shutil.copytree(ROOT / name, p / name)
            for name in ("project.godot", "icon.svg"):
                shutil.copyfile(ROOT / name, p / name)
            data = p / "data"
            (data / "rooms").mkdir(parents=True)
            (data / ".needs").mkdir()
            names = ["satiety", "energy", "cleanliness", "fun", "company"]
            files = {
                "world_index.json": world,
                "brain_config.json": {"enabled": False},
                "integrations.json": {},
                "needs_policy.json": {"enabled": True},
                ".needs/state.json": {
                    "enabled": [], "values": {}, "isolated": False, "version": 1,
                    "policy": {"allowed": names, "revision": 1},
                },
            }
            files.update({world["rooms"][rid]["layout_file"]: layout for rid, layout in layouts.items()})
            for name, doc in files.items():
                (data / name).write_text(json.dumps(doc))
            (p / "probe.gd").write_text(PROBE)
            for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "80"]):
                proc = subprocess.run(
                    [os.environ.get("GODOT_BIN", "godot"), "--headless", *args], cwd=p,
                    env={"HOME": tmp, "PATH": os.environ["PATH"], "KQS_ROOM_URL": "http://127.0.0.1:1"},
                    capture_output=True, text=True, timeout=60,
                )
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertNotIn("ERROR:", proc.stderr, proc.stderr)
            self.assertIn("APPEARANCE_UI_OK", proc.stdout, proc.stdout + proc.stderr)
            self.assertFalse((p / "previews").exists())
            for name, doc in files.items():
                self.assertEqual((data / name).read_text(), json.dumps(doc), name)


if __name__ == "__main__":
    unittest.main()
