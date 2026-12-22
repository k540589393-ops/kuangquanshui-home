#!/usr/bin/env python3
"""
第 61 轮回归测试（真实无窗口 Godot 环境感知、旋转可达性、真实接触、来源分离与中断结算）：
1. 猫在 [6,5] 旋转 220° 时，精确 OBB 寻路不再把相邻交互格 (5,5) 标成不可走；
   autonomous_studio 发起 pet_cat 可走到 (5,5)、真实触发接触、end_status='completed'、写入本地经历；
2. 当障碍物真正把猫围住导致够不到（退化为 watch_cat、contact=false）时，收尾绝不报 completed，
   必须记 status='partial'、requested='pet_cat'、actual='watch_cat'、contact=false；
3. 来源与记录资格分离：autonomous_studio record=true；visitor/external/manual record=false；
4. 自制物件（custom）允许写入本地经历且无接触传感器时保留 contact='unknown'；
5. 中断时结算为 status='interrupted'，保留 interrupt_reason。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


class Round61PerceptionAndExecutionTests(unittest.TestCase):
    def test_01_real_godot_rotated_cat_blocked_partial_source_custom_and_interrupt(self) -> None:
        godot_bin = shutil.which("godot") or "/Applications/Godot.app/Contents/MacOS/Godot"
        if not Path(godot_bin).exists() or not (ROOT / "scripts").exists():
            self.skipTest("Godot binary or scripts unavailable")

        probe_gd = """extends SceneTree
func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	# Case A: 220-deg rotated cat at [6,5] -> (5,5) MUST be walkable; autonomous_studio pet_cat reaches & contacts & records!
	var cfg_a := {"grid_size":[10,10],"items":[
		{"id":"sunny_cat","type":"sunny_cat","grid":[6,5],"rotation":220,"footprint":[1,1],"interact_cell":[5,5]},
		{"id":"my_lamp","type":"custom","name":"自制灯","grid":[2,2],"rotation":0,"footprint":[1,1],"interact_cell":[2,3],"voxels":[[0,0,0,"#7EC8E3",true]]}
	]}
	var room := RoomBuilder.new()
	root.add_child(room)
	room.build_from_layout(cfg_a)
	var pf := RoomGridPathfinder.new()
	pf.rebuild_from_layout(cfg_a)
	assert(pf.is_walkable(Vector2i(5, 5)), "220-deg cat must not block orthogonal interact_cell (5,5)")
	assert(not pf.is_walkable(Vector2i(6, 5)), "cat own cell (6,5) must stay solid")

	var c := VoxelCharacter.new()
	c.position = Vector3(3.5, 0, 5.5)
	root.add_child(c)
	var db := DataBridge.new()
	db.integrations_config = {"mem0":{"enabled":true,"write_home":true}}
	var a := AutonomyController.new()
	a.setup(room, pf, c, db)
	var b := RoomHTTPBridge.new()
	b.setup(room, c, a, db)

	# External/manual request MUST NOT get record=true
	var r_ext := b._handle_use_furniture({"decision_source":"external","decision_id":"ext_1","item_id":"sunny_cat","interaction_mode":"watch_cat"})
	assert(r_ext.get("ok", false))
	assert(not bool(a._pending_task.get("record", true)), "external request must not record as autonomous experience")

	# Trusted autonomous_studio pet_cat MUST reach (5,5), contact=true, end_status=completed, wrote=true
	var r_auto := b._handle_use_furniture({"decision_source":"autonomous_studio","decision_id":"auto_pet_1","item_id":"sunny_cat","interaction_mode":"pet_cat"})
	assert(r_auto.get("ok", false))
	assert(bool(a._pending_task.get("record", false)), "autonomous_studio must be eligible to record")
	for _i in range(360):
		if not a._waiting_for_arrival:
			break
		await process_frame
	for _j in range(120):
		await process_frame
		if room._cat_pet_active:
			break
	a._finish_experience()
	assert(a.active_decision_status == "completed", "expected completed on real contact, got " + a.active_decision_status)
	assert(a.last_execution_fact.get("contact") == true, "expected contact=true")
	assert(not a.last_completed.is_empty(), "expected local experience written")

	# Case B: Custom self-made item -> allowed to record, contact stays 'unknown'
	var r_cust := b._handle_use_furniture({"decision_source":"autonomous_studio","decision_id":"auto_lamp_1","item_id":"my_lamp","interaction_mode":"inspect_low"})
	assert(r_cust.get("ok", false))
	for _k in range(360):
		if not a._waiting_for_arrival:
			break
		await process_frame
	assert(a.last_execution_fact.get("contact") == "unknown", "unsensed custom item must report contact=unknown")
	# Interrupt before normal finish -> must settle as interrupted!
	a.cancel_experience("test_interrupted")
	assert(a.last_execution_fact.get("status") == "interrupted", "expected interrupted status")
	assert(a.last_execution_fact.get("interrupt_reason") == "test_interrupted")

	# Case C: Genuinely obstructed cat (surrounded by solid blockers -> out of range -> downgraded to watch_cat -> status MUST be 'partial'!)
	var cfg_c := {"grid_size":[10,10],"items":[
		{"id":"sunny_cat","type":"sunny_cat","grid":[8,8],"rotation":0,"footprint":[1,1],"interact_cell":[7,8]},
		{"id":"b1","type":"custom","grid":[7,8],"footprint":[1,1],"walkable":false},
		{"id":"b2","type":"custom","grid":[8,7],"footprint":[1,1],"walkable":false},
		{"id":"b3","type":"custom","grid":[7,7],"footprint":[1,1],"walkable":false},
		{"id":"b4","type":"custom","grid":[9,8],"footprint":[1,1],"walkable":false},
		{"id":"b5","type":"custom","grid":[8,9],"footprint":[1,1],"walkable":false},
		{"id":"b6","type":"custom","grid":[9,7],"footprint":[1,1],"walkable":false},
		{"id":"b7","type":"custom","grid":[7,9],"footprint":[1,1],"walkable":false},
		{"id":"b8","type":"custom","grid":[9,9],"footprint":[1,1],"walkable":false},
		{"id":"b9","type":"custom","grid":[6,8],"footprint":[1,1],"walkable":false},
		{"id":"b10","type":"custom","grid":[6,7],"footprint":[1,1],"walkable":false},
		{"id":"b11","type":"custom","grid":[8,6],"footprint":[1,1],"walkable":false},
		{"id":"b12","type":"custom","grid":[7,6],"footprint":[1,1],"walkable":false}
	]}
	room.build_from_layout(cfg_c)
	pf.rebuild_from_layout(cfg_c)
	c.position = Vector3(2.5, 0, 2.5)
	var r_blk := b._handle_use_furniture({"decision_source":"autonomous_studio","decision_id":"auto_blk_1","item_id":"sunny_cat","interaction_mode":"pet_cat"})
	assert(r_blk.get("ok", false))
	for _m in range(360):
		if not a._waiting_for_arrival:
			break
		await process_frame
	for _n in range(30):
		await process_frame
	a._finish_experience()
	assert(a.active_decision_status == "partial", "blocked pet_cat must NEVER report completed; got " + a.active_decision_status)
	assert(a.last_execution_fact.get("requested") == "pet_cat")
	assert(a.last_execution_fact.get("actual") == "watch_cat", "expected downgrade to watch_cat, got " + str(a.last_execution_fact.get("actual")))
	assert(a.last_execution_fact.get("contact") == false, "expected contact=false on blocked cat")

	print("ROUND61_GODOT_ALL_OK")
	b.free()
	a.free()
	db.free()
	quit(0)
"""
        with tempfile.TemporaryDirectory() as tmp:
            iso = Path(tmp).resolve()
            for folder in ("scripts", "shaders"):
                if (ROOT / folder).exists():
                    shutil.copytree(ROOT / folder, iso / folder, ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copyfile(ROOT / "project.godot", iso / "project.godot")
            (iso / "data").mkdir()
            (iso / "probe_r61.gd").write_text(probe_gd, encoding="utf-8")
            home = iso / "home"
            home.mkdir()
            env = {"PATH": os.environ["PATH"], "HOME": str(home), "LANG": "en_US.UTF-8"}
            subprocess.run([godot_bin, "--headless", "--editor", "--quit"], cwd=iso, env=env,
                           capture_output=True, text=True, timeout=45, check=True)
            res = subprocess.run([godot_bin, "--headless", "--max-fps", "60", "--script", "res://probe_r61.gd"],
                                 cwd=iso, env=env, capture_output=True, text=True, timeout=30)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("ROUND61_GODOT_ALL_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
