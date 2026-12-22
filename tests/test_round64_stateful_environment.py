"""Round 64 regression tests: independent stateful living environment object (sunny_cat +
custom stateful objects), real interaction & nearby custom-object effects, honest deep-sleep
non-reaction, and three-way observation epistemology (observed / unobserved / unknown)."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import mac_workspace as W
from studio import planning as P

GODOT_BIN = os.environ.get("GODOT_BIN", "godot")


GODOT_PROBE = r'''extends SceneTree

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	VoxelFurnitureLibrary.visual_style = "upgraded"
	var cfg := {
		"grid_size": [10, 10],
		"items": [
			{"id": "sunny_cat", "type": "sunny_cat", "grid": [6, 5], "rotation": 220, "footprint": [1, 1], "interact_cell": [5, 5]},
			{"id": "bookshelf", "type": "bookshelf", "grid": [1, 1], "rotation": 0, "footprint": [1, 1], "interact_cell": [1, 2]},
			{"id": "custom_lantern", "type": "custom", "name": "自制小灯", "grid": [2, 8], "rotation": 0, "footprint": [1, 1], "interact_cell": [2, 7], "observable_state": {"glow": "soft_blue"}},
		]
	}
	var room := RoomBuilder.new()
	root.add_child(room)
	room.build_from_layout(cfg)

	# 1) Initial independent state & 3-way observation epistemology
	var far_pos := Vector3(1.5, 0.0, 1.5)
	var near_pos := Vector3(5.5, 0.0, 5.5)
	var obs_far := room.get_object_observation("sunny_cat", far_pos, "bookshelf")
	var obs_unknown := room.get_object_observation("bookshelf", far_pos, "bookshelf")
	var obs_near := room.get_object_observation("sunny_cat", near_pos, "sunny_cat")
	var obs_custom_far := room.get_object_observation("custom_lantern", far_pos, "bookshelf")

	# 2) Independent time transition while UNOBSERVED -> hidden from far observation!
	var v_before := int(room.get_environment_object_raw_state("sunny_cat").get("state_version", 0))
	room.advance_environment_time(245.0) # dozing -> sleeping
	var raw_asleep := room.get_environment_object_raw_state("sunny_cat")
	var obs_far_after_sleep := room.get_object_observation("sunny_cat", far_pos, "bookshelf")

	# 3) Deep sleep ignores pet even when caller passes legacy sleepy_ignore=false
	room.set_cat_pet_reaction(true, false)
	var sleep_ignored := room._cat_sleepy_ignore
	var raw_after_sleep_pet := room.get_environment_object_raw_state("sunny_cat")
	room.set_cat_pet_reaction(false, false)

	# 4) Advance time again: sleeping -> awake, then real pet -> purring!
	room.advance_environment_time(245.0)
	var raw_awake := room.get_environment_object_raw_state("sunny_cat")
	room.set_cat_pet_reaction(true, false)
	var awake_ignored := room._cat_sleepy_ignore
	var raw_purring := room.get_environment_object_raw_state("sunny_cat")
	room.set_cat_pet_reaction(false, false)

	# 5) Nearby self-made custom object genuinely influences sunny_cat comfort & nearby_custom_items
	var cfg_with_near := cfg.duplicate(true)
	cfg_with_near["items"].append({"id": "handmade_mat", "type": "custom", "name": "自制软垫", "grid": [7, 5], "rotation": 0, "footprint": [1, 1], "interact_cell": [7, 4]})
	room.build_from_layout(cfg_with_near)
	var raw_with_custom := room.get_environment_object_raw_state("sunny_cat")

	# Remove custom object -> reverts comfort honestly
	room.build_from_layout(cfg)
	var raw_after_remove := room.get_environment_object_raw_state("sunny_cat")

	print("R64_OUT " + JSON.stringify({
		"obs_far": obs_far,
		"obs_unknown": obs_unknown,
		"obs_near": obs_near,
		"obs_custom_far": obs_custom_far,
		"v_before": v_before,
		"raw_asleep": raw_asleep,
		"obs_far_after_sleep": obs_far_after_sleep,
		"sleep_ignored": sleep_ignored,
		"raw_after_sleep_pet": raw_after_sleep_pet,
		"raw_awake": raw_awake,
		"awake_ignored": awake_ignored,
		"raw_purring": raw_purring,
		"raw_with_custom": raw_with_custom,
		"raw_after_remove": raw_after_remove,
	}))
	room.free()
	quit(0)
'''


class Round64StatefulEnvironmentTest(unittest.TestCase):
    def test_godot_stateful_living_object_and_epistemology(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "proj"
            shutil.copytree(ROOT / "scripts", dst / "scripts")
            shutil.copy(ROOT / "project.godot", dst / "project.godot")
            (dst / "data").mkdir()
            (dst / "probe_r64.gd").write_text(GODOT_PROBE, encoding="utf-8")

            imp = subprocess.run(
                [GODOT_BIN, "--headless", "--editor", "--import", "--path", str(dst)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(imp.returncode, 0, imp.stderr)

            run = subprocess.run(
                [GODOT_BIN, "--headless", "--max-fps", "60", "--quit-after", "300", "--path", str(dst), "--script", "probe_r64.gd"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(run.returncode, 0, run.stdout + "\n" + run.stderr)
            lines = [ln[len("R64_OUT "):] for ln in run.stdout.splitlines() if ln.startswith("R64_OUT ")]
            self.assertEqual(len(lines), 1, run.stdout)
            res = json.loads(lines[0])

            # 1) Three-way observation epistemology
            self.assertEqual(res["obs_far"]["visibility"], "unobserved")
            self.assertTrue(res["obs_far"]["live_state_hidden"])
            self.assertEqual(res["obs_far"]["state"], "unobserved")
            self.assertEqual(res["obs_unknown"]["visibility"], "unknown")
            self.assertFalse(res["obs_unknown"]["has_state_sensor"])
            self.assertEqual(res["obs_near"]["visibility"], "observed")
            self.assertEqual(res["obs_near"]["state"]["alertness"], "dozing")
            self.assertEqual(res["obs_custom_far"]["visibility"], "unobserved")
            self.assertTrue(res["obs_custom_far"]["has_state_sensor"])

            # 2) Independent time transition while far away does NOT leak live sleeping state!
            self.assertEqual(res["raw_asleep"]["alertness"], "sleeping")
            self.assertGreater(res["raw_asleep"]["state_version"], res["v_before"])
            self.assertEqual(res["obs_far_after_sleep"]["visibility"], "unobserved")
            self.assertEqual(res["obs_far_after_sleep"]["state"], "unobserved")
            # Last observed state stays stale ("dozing"), proving live state isn't leaked!
            self.assertEqual(res["obs_far_after_sleep"]["last_observed_state"]["alertness"], "dozing")

            # 3) Deep sleep honestly ignores pet even when caller passes legacy false
            self.assertTrue(res["sleep_ignored"])
            self.assertEqual(res["raw_after_sleep_pet"]["alertness"], "sleeping")
            self.assertEqual(res["raw_after_sleep_pet"]["last_effect"], "cat_remained_asleep")

            # 4) Awake cat responds honestly to real contact -> purring
            self.assertEqual(res["raw_awake"]["alertness"], "awake")
            self.assertFalse(res["awake_ignored"])
            self.assertEqual(res["raw_purring"]["receptivity"], "purring")
            self.assertEqual(res["raw_purring"]["last_effect"], "cat_purred_and_nuzzled")

            # 5) Nearby self-made custom item influences comfort & reverts cleanly on removal
            self.assertEqual(res["raw_with_custom"]["nearby_custom_items"], ["handmade_mat"])
            self.assertGreater(res["raw_with_custom"]["comfort"], 0.6)
            self.assertEqual(res["raw_with_custom"]["last_state_change_reason"], "nearby_custom_object")
            self.assertEqual(res["raw_after_remove"]["nearby_custom_items"], [])
            self.assertAlmostEqual(res["raw_after_remove"]["comfort"], 0.6, places=2)

    def test_planning_payload_preserves_observed_unobserved_unknown_without_scripting(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            base.mkdir()
            ws = W.ensure_workspace(Path(tmp) / "ws")
            layout = {"grid_size": [10, 10], "items": [{"id": "sunny_cat", "type": "sunny_cat", "grid": [6, 5], "footprint": [1, 1]}]}
            env = {
                "sunny_cat": {
                    "object_id": "sunny_cat",
                    "visibility": "unobserved",
                    "observed_now": False,
                    "has_state_sensor": True,
                    "live_state_hidden": True,
                    "distance_cells": 5.2,
                    "state": {"alertness": "SECRET_SHOULD_NOT_LEAK"},
                    "last_observed_state": {"alertness": "dozing", "receptivity": "calm"},
                    "last_observed_at": "2026-12-18T08:00:00",
                },
                "bookshelf": {
                    "object_id": "bookshelf",
                    "visibility": "unknown",
                    "has_state_sensor": False,
                    "state": "unknown",
                },
            }
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                pl = P.build_payload(
                    base_dir=base,
                    ws_root=ws,
                    now_iso="2026-12-18T08:35:00",
                    room_state={"room_layout": layout, "environment_objects": env},
                    layout=layout,
                    active_project={},
                    current_canvas={},
                )
            eo = pl["recent_room_facts"]["environment_objects"]
            self.assertEqual(eo["sunny_cat"]["visibility"], "unobserved")
            self.assertEqual(eo["sunny_cat"]["state"], "unobserved")
            self.assertNotIn("SECRET_SHOULD_NOT_LEAK", json.dumps(eo, ensure_ascii=False))
            self.assertEqual(eo["sunny_cat"]["last_observed_state"]["alertness"], "dozing")
            self.assertEqual(eo["bookshelf"]["visibility"], "unknown")
            self.assertEqual(eo["bookshelf"]["state"], "unknown")
            # Ensure zero scripted suggestions like cat bed!
            self.assertNotIn("猫窝", json.dumps(pl["recent_room_facts"], ensure_ascii=False))


if __name__ == "__main__":
    unittest.main()
