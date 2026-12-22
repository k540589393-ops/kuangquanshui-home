"""Use five fixtures through real movement and animation in a disposable Godot scene."""
from pathlib import Path
import os
import shutil
import subprocess
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]

PROBE = r'''extends SceneTree
const Fixtures := preload("res://scripts/voxel/amenities.gd")

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var room := RoomBuilder.new()
	var nav := RoomGridPathfinder.new()
	var actor := VoxelCharacter.new()
	var life := AutonomyController.new()
	for n in [room, actor, life]:
		root.add_child(n)
		n.set_process(false)
	life.setup(room, nav, actor)
	life.recording_allowed = false
	actor.scale = Vector3.ONE * 1.14
	var cases := {
		"kitchen": [["stove",1,1,2],["kitchen_sink",4,1,1],["dining_table",2,4,2]],
		"bathroom": [["washbasin",1,1,1],["shower",4,1,1]],
	}
	for rid in cases:
		life.leave_room()
		room.active_room_id = rid
		var layout := {"grid_size":[7,7], "items":[]}
		for c in cases[rid]:
			layout.items.append({"id":c[0],"type":c[0],"grid":[c[1],c[2]],
				"footprint":[c[3],1],"interact_cell":[c[1],c[2]+1]})
		if rid == "bathroom":
			layout.items.append({"id":"towels","type":"linen_rack","grid":[2,1],
				"footprint":[1,1],"interact_cell":[2,2]})
			layout.items.append({"id":"toilet","type":"toilet","grid":[5,4],
				"footprint":[1,1],"interact_cell":[5,5],"interact_pose":"use_toilet"})
		room.build_from_layout(layout)
		nav.rebuild_from_layout(layout)
		actor.global_position = Vector3(3.5,0,3.5)
		await process_frame
		if rid == "bathroom":
			assert(room.current_layout == layout and nav.astar.is_point_solid(Vector2i(5,4)))
			assert(room.get_item_config("toilet").is_empty() and not room._item_nodes.has("toilet"))
			assert(not life.direct_to_item("toilet",false,"",{},"",false,"","retired","isolated"))
			assert(not room.get_item_config("towels").is_empty())
			for retired in ["use_toilet", " use_toilet "]:
				assert(not life.direct_to_item("towels",false,"",{},"",false,"","old","isolated",retired))
		# Household fixtures must never enter the random idle activity list.
		life._decision_lock_until = 0
		life.choose_next_autonomous_activity()
		assert(life._pending_task.is_empty() and not life._waiting_for_arrival)
		for c in cases[rid]:
			var id := str(c[0])
			var mode: String = Fixtures.POSES[id]
			var private_use := id in Fixtures.PRIVATE
			assert(not life.direct_to_item(id,false,"",{},"",false,"","invalid","isolated","read"))
			assert(life.direct_to_item(id,false,"",{},"",false,"","test_"+id,"isolated",mode))
			assert(not room.get_item_state(id).get("active", false))
			for tick in 300:
				actor._process(0.04)
				if not actor._is_walking:
					break
			assert(life.last_execution_fact.status == "arrived" and actor._current_pose == mode)
			assert(actor.visible == (not private_use))
			assert(room.get_item_state(id).active)
			await process_frame
			var node: Node3D = room._item_nodes[id].get_node("MeshPivot").get_child(0)
			assert(node.get_meta("in_use") == true)
			for mesh in node.get_children():
				var bounds: AABB = mesh.get_aabb()
				assert(bounds.position.x >= -0.001 and bounds.position.z >= -0.001)
				assert(bounds.end.x < float(c[3])+0.001 and bounds.end.z < 1.001)
			if private_use:
				assert(not actor.express_to_observer("wave") and not actor.observer_view().in_frame)
				actor.set_activity_pose("read", "not permitted")
				assert(not actor.visible and actor._current_pose == mode)
			for tick in 400:
				actor._process(0.04)
				life._process(0.04)
				if life._active_event_id.is_empty():
					break
			var fact := life.last_execution_fact
			assert(fact.status == "completed" and fact.actual == mode and fact.contact, str(fact))
			assert(actor.visible and actor._current_pose == "idle")
			assert(not room.get_item_state(id).active)
			print("FIXTURE_OK ",id)
	# Do not start a stall on an occupied cell. Both interruption and room
	# exit must turn off equipment and restore the previous visibility.
	nav.astar.set_point_solid(Vector2i(4,2), true)
	assert(not life.direct_to_item("shower",false,"",{},"",false,"","blocked","isolated"))
	nav.astar.set_point_solid(Vector2i(4,2), false)
	for reason in ["pause","room"]:
		assert(life.direct_to_item("shower",false,"",{},"",false,"",reason,"isolated"))
		for tick in 300:
			actor._process(0.04)
			if not actor._is_walking:
				break
		assert(not actor.visible)
		if reason == "pause":
			life.is_paused = true
			life.is_paused = false
		else:
			life.leave_room()
		assert(actor.visible and not room.get_item_state("shower").active)
		assert(life._active_event_id.is_empty())
	print("FIXTURE_DONE")
	life.free()
	actor.free()
	room.free()
	quit()
'''


class TestHouseholdActivities(unittest.TestCase):
    def test_use_and_interrupt(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "app"
            for directory in ("scripts", "shaders", "scenes"):
                shutil.copytree(ROOT / directory, project / directory)
            for name in ("project.godot", "icon.svg"):
                shutil.copy(ROOT / name, project)
            (project / "data").mkdir()
            (project / "fixtures.gd").write_text(PROBE, encoding="utf-8")
            for args in (["--editor", "--import"], ["--script", "fixtures.gd", "--quit-after", "100"]):
                proc = subprocess.run(
                    [os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", str(project), *args],
                    capture_output=True, text=True, timeout=40,
                    env={**os.environ, "HOME": tmp, "KQS_ROOM_URL": "http://127.0.0.1:1"},
                )
                self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
                self.assertNotIn("SCRIPT ERROR", proc.stderr, proc.stderr)
            self.assertEqual(proc.stdout.count("FIXTURE_OK"), 5, proc.stdout)
            self.assertIn("FIXTURE_DONE", proc.stdout)


if __name__ == "__main__":
    unittest.main()
