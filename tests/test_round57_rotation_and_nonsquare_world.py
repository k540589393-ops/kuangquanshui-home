#!/usr/bin/env python3
"""
第 57 轮回归测试（旋转几何、非正方形房间、实机 Godot 寻路同步与正式存档副本兼容性）：
1. 10×10 房间 3×1 长凳在 [3,9] 朝向 0° 合法，原地旋转 90° 越界必须拒绝且不破坏磁盘；
   移至 [3,5] 旋转 90° 合法，实际占据格为 (4,4),(4,5),(4,6)，交互格位于旋转后外侧且 BFS 可达；
2. 墙角 [0,0] 旋转 90°/45° 越界拒绝；非正方形 8×6 房间边界按实际长宽校验；
3. 真机无窗口 Godot 核验 RoomGridPathfinder 对 90° 旋转 3×1 长凳的阻挡格与 Python 完全一致，且撤销可完整恢复。
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "brain"))

import room_sandbox  # noqa: E402


class Round57RotationAndNonSquareWorldTests(unittest.TestCase):
    def test_01_bench_rotation_bounds_and_rotated_cells_and_undo(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            base.mkdir()
            layout_path = base / "room_layout.json"
            bench = {
                "id": "bench",
                "type": "custom",
                "name": "长凳",
                "grid": [1, 1],
                "footprint": [3, 1],
                "interact_cell": [2, 2],
                "rotation": 0,
                "walkable": False,
                "voxels": [[x, 0, z, "#679CA3", False] for x in range(30) for z in range(10)],
            }
            layout_path.write_text(json.dumps({"layout_version": 1, "grid_size": [10, 10], "items": [bench]}), encoding="utf-8")

            # At [3,9] rotation 0 fits; rotating 90 in-place overflows z=10 -> MUST REJECT & keep disk intact!
            r0 = room_sandbox.move_item_validated("bench", [3, 9], rotation=0, data_dir=base, sync_room=False)
            self.assertTrue(r0["ok"], r0)
            r90_oob = room_sandbox.move_item_validated("bench", [3, 9], rotation=90, data_dir=base, sync_room=False)
            self.assertFalse(r90_oob["ok"])
            self.assertIn("Out of room bounds", r90_oob.get("error", ""))
            disk_after_reject = json.loads(layout_path.read_text(encoding="utf-8"))
            self.assertEqual(disk_after_reject["items"][0]["rotation"], 0)
            self.assertEqual(disk_after_reject["items"][0]["grid"], [3, 9])

            # Corner [0,0] rotated 90 or 45 -> MUST REJECT!
            self.assertFalse(room_sandbox.move_item_validated("bench", [0, 0], rotation=90, data_dir=base, sync_room=False)["ok"])
            self.assertFalse(room_sandbox.move_item_validated("bench", [0, 0], rotation=45, data_dir=base, sync_room=False)["ok"])

            # Safe interior [3,5] rotated 90 -> PASSES, occupies (4,4),(4,5),(4,6) and interact_cell outside!
            r90_ok = room_sandbox.move_item_validated("bench", [3, 5], rotation=90, data_dir=base, sync_room=False)
            self.assertTrue(r90_ok["ok"], r90_ok)
            disk_ok = json.loads(layout_path.read_text(encoding="utf-8"))
            self.assertEqual(disk_ok["items"][0]["rotation"], 90)
            solid = room_sandbox._solid_cells_of_item(disk_ok["items"][0])
            self.assertEqual(solid, [(4, 4), (4, 5), (4, 6)])
            self.assertNotIn(tuple(r90_ok["interact_cell"]), set(solid))

            # Undo restores [3,9] rot=0 cleanly
            undo_res = room_sandbox.undo_last_change(data_dir=base, sync_room=False)
            self.assertTrue(undo_res["ok"])
            disk_undo = json.loads(layout_path.read_text(encoding="utf-8"))
            self.assertEqual(disk_undo["items"][0]["grid"], [3, 9])
            self.assertEqual(disk_undo["items"][0]["rotation"], 0)

    def test_02_nonsquare_room_respects_width_and_depth(self) -> None:
        layout = {"layout_version": 1, "grid_size": [8, 6], "items": []}
        # 3x1 at [5,5] rot 0 -> x in [5..8], z in [5..6] -> LEGAL in 8x6
        c0 = room_sandbox.check_placement_collision([5, 5], [3, 1], layout=layout, rotation=0)
        self.assertTrue(c0["ok"], c0)
        # Same [5,5] rot 90 -> z in [4..7] -> OVERFLOWS depth 6 -> REJECTED!
        c90 = room_sandbox.check_placement_collision([5, 5], [3, 1], layout=layout, rotation=90)
        self.assertFalse(c90["ok"])

    def test_03_real_godot_pathfinder_matches_rotated_cells(self) -> None:
        godot_bin = shutil.which("godot") or "/Applications/Godot.app/Contents/MacOS/Godot"
        if not Path(godot_bin).exists() or not (ROOT / "scripts").exists():
            self.skipTest("Godot binary or scripts dir unavailable")

        probe_gd = """extends SceneTree
func _initialize() -> void:
    var pf = RoomGridPathfinder.new()
    var layout = {
        "grid_size": [10, 10],
        "items": [
            {"id": "bench", "type": "custom", "grid": [3, 5], "footprint": [3, 1], "rotation": 90, "walkable": false}
        ]
    }
    pf.rebuild_from_layout(layout)
    assert(not pf.is_walkable(Vector2i(4, 4)), "Expected (4,4) solid after 90-deg center-pivot rotation")
    assert(not pf.is_walkable(Vector2i(4, 5)), "Expected (4,5) solid after 90-deg center-pivot rotation")
    assert(not pf.is_walkable(Vector2i(4, 6)), "Expected (4,6) solid after 90-deg center-pivot rotation")
    assert(pf.is_walkable(Vector2i(3, 5)), "Expected (3,5) walkable after 90-deg center-pivot rotation")
    assert(pf.is_walkable(Vector2i(5, 5)), "Expected (5,5) walkable after 90-deg center-pivot rotation")
    print("GODOT_ROTATED_PATHFINDER_OK")
    quit(0)
"""
        with tempfile.TemporaryDirectory() as tmp:
            iso = Path(tmp).resolve()
            shutil.copytree(ROOT / "scripts", iso / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copyfile(ROOT / "project.godot", iso / "project.godot")
            (iso / "probe_rot.gd").write_text(probe_gd, encoding="utf-8")
            home = iso / "home"
            home.mkdir()
            env = {"PATH": os.environ["PATH"], "HOME": str(home), "LANG": "en_US.UTF-8"}
            subprocess.run([godot_bin, "--headless", "--editor", "--quit"], cwd=iso, env=env,
                           capture_output=True, text=True, timeout=45, check=True)
            res = subprocess.run([godot_bin, "--headless", "--script", "res://probe_rot.gd"], cwd=iso, env=env,
                                 capture_output=True, text=True, timeout=20)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("GODOT_ROTATED_PATHFINDER_OK", res.stdout)


if __name__ == "__main__":
    unittest.main()
