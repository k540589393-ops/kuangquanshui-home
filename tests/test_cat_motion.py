"""A real RoomBuilder and a detached neighbor, in a disposable project without the bridge."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

PROBE = r'''extends SceneTree

const Life := preload("res://scripts/voxel/cat_life.gd")
const Lounge := preload("res://scripts/integrations/lounge.gd")
const Neighbors := preload("res://scripts/voxel/house_neighbors.gd")

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	VoxelFurnitureLibrary.visual_style = "upgraded"
	var layout := {"grid_size":[10,7], "doorways":[{"cell":[0,3]}], "items":[
		{"id":"sunny_cat","type":"sunny_cat","grid":[6,3],"rotation":220,"interact_cell":[5,3]},
		{"id":"rug","type":"rug","grid":[4,2],"footprint":[3,3],"walkable":true},
		{"id":"keepsake","type":"custom","grid":[4,3],"voxels":[[0,0,0,"#44aabb"]]},
		{"id":"lounge_sofa","type":"lounge_sofa","grid":[1,1],"footprint":[3,1],"interact_cell":[1,2]}
	]}
	var original := layout.duplicate(true)
	var room := RoomBuilder.new()
	root.add_child(room)
	room.use_connected_shell = true
	room.build_from_layout(layout)
	var actor := VoxelCharacter.new()
	root.add_child(actor)
	actor.position = Vector3(5.5,0,3.5)
	var neighbors := Neighbors.new()
	root.add_child(neighbors)
	var ledger := Lounge.new()
	ledger.setup()
	var life := Life.new()
	root.add_child(life)
	life.setup(room,neighbors,actor,ledger)
	life._rng.seed = 42
	assert(life.view().mode == "doze")
	var bed := Vector3(6.5,0,3.5)
	var wand: Vector3 = room.get_item_interaction_point("sunny_cat","wand").position
	assert(wand.distance_to(bed + Vector3(-0.38,0.45,0.13)) < 0.01)
	var cat := room.cat_mesh()
	assert(cat.get_node("CatCushion/Dish/Snack").visible == false)
	var anchor := life.anchor()
	var home: Vector3 = anchor.global_position
	room.update_item_state("sunny_cat",{"active":true})
	assert(life.anchor() == anchor and anchor.is_inside_tree())
	# A sleeping cat neither goes for a snack nor claims to have played.
	life.tick(241)
	assert(life.view().mode == "sleep")
	assert(ledger.act("guest",{"action":"feed","rev":0}).ok)
	life.wave_toy("guest")
	life.tick(1)
	assert(life.view().mode == "sleep" and ledger.snapshot().snacks == 1)
	assert(cat.get_node("CatCushion/Wand").visible)
	life.cancel_wave("guest")
	assert(not cat.get_node("CatCushion/Wand").visible)
	life.tick(238)
	assert(room.cat_cycle(0).alertness == "awake")
	for i in 1500:
		if life.view().mode == "eat":
			break
		life.tick(0.1)
	assert(life.view().mode == "eat" and ledger.snapshot().snacks == 0)
	assert(anchor.global_position.is_equal_approx(home))
	assert(cat.get_node("CatCushion/Dish/Snack").visible)
	life.tick(5.1)
	assert(not cat.get_node("CatCushion/Dish/Snack").visible)
	for i in 12:
		life.wave_toy("resident")
		life.tick(0.1)
		if life.view().mode == "play":
			break
	assert(life.view().mode == "play")
	life.wave_toy("guest")
	life.cancel_wave("resident")
	assert(cat.get_node("CatCushion/Wand").visible)
	life.cancel_wave("guest")
	assert(not cat.get_node("CatCushion/Wand").visible)
	assert(not life._go(Vector2i(0,3),"wander"))
	assert(not life._go(Vector2i(1,2),"wander"))
	assert(not life._go(Vector2i(4,3),"wander"))
	assert(life._go(Vector2i(2,3),"wander"))
	var previous := life._pos
	for i in 100:
		life.tick(0.1)
		assert(previous.distance_to(life._pos) < 0.14)
		assert(life._nav.is_walkable(life._cell(life._pos)))
		previous = life._pos
		if life._steps.is_empty():
			break
	assert(life._pos == Vector2(2.5,3.5))
	var back: Vector3 = room.get_item_interaction_point("sunny_cat","pet_back").position
	assert(back.distance_to(actor.global_position) > 1.38)
	assert(back.distance_to(anchor.global_position) < 0.45)
	assert(room.get_item_world_center("sunny_cat") == bed)
	assert(room.get_object_observation("sunny_cat",Vector3(7,0,3.5),"sunny_cat").visibility == "unobserved")
	assert(not room._cat_pet_active and not actor._is_walking)
	# Cat yields to an existing human route, leaving that route untouched.
	actor._is_walking = true
	actor._path = [Vector3(2.5,0,3.5)]
	life.tick(0.1)
	assert(life._pos != previous and actor._path == [Vector3(2.5,0,3.5)])
	actor._is_walking = false
	var pos := life._pos
	var time := room.cat_elapsed()
	# Simulate the end of a previously confirmed contact on a doorway transition.
	room.set_cat_pet_reaction(true)
	assert(room._cat_pet_active)
	room.active_room_id = "library"
	room.build_from_layout({"items":[]})
	assert(not room._cat_pet_active and room.cat_cycle(0).receptivity != "purring")
	neighbors.layouts.main_room = layout
	var view := neighbors._furnish("main_room")
	view.position = Vector3(-4,0,8)
	life.refresh()
	assert(view.to_local(life.anchor().global_position).is_equal_approx(Vector3(pos.x,0,pos.y)))
	assert(room.get_environment_observations(actor.position).is_empty())
	life.tick(1.0)
	assert(is_equal_approx(room.cat_elapsed(),time + 1.0))
	view.hide()
	room.active_room_id = "main_room"
	room.build_from_layout(layout)
	life.refresh()
	assert(life.anchor().is_visible_in_tree())
	assert(is_equal_approx(room.cat_elapsed(),time + 1.0))
	assert(layout == original and room.current_layout == original)
	var cell := life._cell(life._pos)
	life.free()
	var restored := Life.new()
	root.add_child(restored)
	restored.setup(room,neighbors,actor,ledger)
	assert(restored._cell(restored._pos) == cell)
	assert(ledger.snapshot().snacks == 0)
	restored.free()
	neighbors.free()
	actor.free()
	room.free()
	print("CAT_MOTION_OK")
	quit()
'''


class CatMotionTest(unittest.TestCase):
    def test_cat_activities_and_room_continuity(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "project"
            (p / "data").mkdir(parents=True)
            for folder in ("scripts", "shaders", "scenes"):
                shutil.copytree(ROOT / folder, p / folder)
            for name in ("project.godot", "icon.svg"):
                shutil.copyfile(ROOT / name, p / name)
            (p / "probe.gd").write_text(PROBE)
            for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "80"]):
                result = subprocess.run([os.environ.get("GODOT_BIN", "godot"), "--headless", *args],
                    cwd=p, env={"HOME": tmp, "TMPDIR": tmp, "PATH": os.environ["PATH"],
                                "KQS_ROOM_URL": "http://127.0.0.1:1"},
                    capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn("ERROR:", result.stderr, result.stdout + result.stderr)
            self.assertIn("CAT_MOTION_OK", result.stdout, result.stdout)


if __name__ == "__main__":
    unittest.main()
