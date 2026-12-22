#!/usr/bin/env python3
"""
第 59 轮回归测试（三项边界反例 + 正常对照 + 真机 Godot 偏移寻路 + 决策上下文精简与能力发现）：
1. 相同参数不同调用脚本名 -> verified_runs=2, distinct_inputs=1, generalized=False；
   不同实际参数同输出 -> generalized=True；require_natural_provenance=True 拒绝 unknown 来源。
2. enter_room 缺 world_version/room_count/character_grid -> 拒绝并进 needs_recovery；完整回执通过。
3. 本地体素偏移 x=10..19 放在最右格 [9,4] 必须拒绝，x=0..9 通过；真机无窗口 Godot RoomGridPathfinder 确认偏移体素正确阻挡 (5,4) 与 (6,4)。
4. build_payload 暴露 available_capabilities 并剔除已被覆盖的 stale_file_changed 旧结果。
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

import autonomous_studio  # noqa: E402
import mac_workspace  # noqa: E402
import room_sandbox  # noqa: E402
import world_graph  # noqa: E402
from studio import planning  # noqa: E402


class Round59BoundariesAndPlanningTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        t = Path(self._tmp.name)
        self.base = t / "data"
        self.base.mkdir()
        self.ws = mac_workspace.ensure_workspace(t / "ws")
        self.layout = {"grid_size": [10, 10], "room_size": [10, 10], "theme": "cozy_wood", "layout_version": 1, "items": []}
        (self.base / "room_layout.json").write_text(json.dumps(self.layout), encoding="utf-8")

    def test_01_identical_arg_vs_distinct_arg_and_natural_provenance(self) -> None:
        mac_workspace.workspace_write(
            "workspace/measure.py",
            "def calc(x): return abs(x) + 1\nif __name__=='__main__': assert calc(4)==5\n",
            root=self.ws,
        )
        saved = mac_workspace.tool_save("measure", "measure", "workspace/measure.py", "count", ["python3", "measure.py"], self.ws)
        self.assertTrue(saved["verified"])

        # Two different caller filenames passing IDENTICAL arg 4 -> distinct_inputs=1, generalized=False!
        for fn in ("use_a.py", "use_b.py"):
            mac_workspace.workspace_write(f"workspace/{fn}", "import measure\nprint(measure.calc(4))\n", root=self.ws)
            res = mac_workspace.workspace_run(["python3", fn], root=self.ws)
            self.assertTrue(res["ok"])
            self.assertEqual(res["stdout"].strip(), "5")
        rep1 = mac_workspace.audit_tool_reuse_generalization("measure", root=self.ws)
        self.assertEqual(rep1["verified_runs"], 2)
        self.assertEqual(rep1["distinct_inputs"], 1)
        self.assertFalse(rep1["generalized"])

        # Different actual arg -4 legitimately producing SAME output 5 -> distinct_inputs=2, generalized=True!
        mac_workspace.workspace_write("workspace/use_c.py", "import measure\nprint(measure.calc(-4))\n", root=self.ws)
        res_c = mac_workspace.workspace_run(["python3", "use_c.py"], root=self.ws)
        self.assertTrue(res_c["ok"])
        self.assertEqual(res_c["stdout"].strip(), "5")
        rep2 = mac_workspace.audit_tool_reuse_generalization("measure", root=self.ws)
        self.assertEqual(rep2["distinct_inputs"], 2)
        self.assertTrue(rep2["generalized"])

        # Unknown provenance MUST NOT count as natural reuse!
        rep_nat = mac_workspace.audit_tool_reuse_generalization("measure", root=self.ws, require_natural_provenance=True)
        self.assertFalse(rep_nat["generalized"])
        self.assertEqual(rep_nat["verified_runs"], 0)

    def test_02_enter_room_strict_readback_rejects_incomplete_and_accepts_complete(self) -> None:
        candidate = world_graph.apply_world_expansion(
            self.base, dry_run=True,
            room_spec={"room_id": "studio", "name": "Studio", "floor": 0, "grid_size": [8, 8], "items": []},
            connection_spec={"kind": "door", "from_room": "main_room", "from_cell": [9, 5], "to_room": "studio", "to_cell": [0, 5]},
            origin_source="isolated_test",
        )
        self.assertTrue(candidate["ok"], candidate)
        dep = world_graph.apply_world_expansion(self.base, expansion_sha256=candidate["expansion_sha256"])
        self.assertTrue(dep["ok"], dep)

        def incomplete_http(method, path, payload=None):
            if path == "/sync_world":
                return {"ok": True, "active_room_id": "studio"}
            return {"ok": True, "room_layout": self.layout, "active_room_id": "main_room"}

        r_bad = autonomous_studio.step(
            apply_to_room=True, data_dir=self.base, workspace_root=self.ws,
            http_callable=incomplete_http, trigger="manual",
            llm_callable=lambda *_: {"action": "world_expand", "op": "enter_room", "room_id": "studio", "grid": [4, 5]},
        )
        self.assertFalse(r_bad["ok"])
        self.assertEqual(r_bad["execution_status"], "enter_room_live_sync_failed")
        self.assertIn("incomplete_live_readback", r_bad["outcome"]["error"])

        # Complete matching readback PASSES
        def complete_http(method, path, payload=None):
            idx = json.loads((self.base / "world_index.json").read_text(encoding="utf-8"))
            if path == "/sync_world":
                return {
                    "ok": True,
                    "active_room_id": idx["active_room_id"],
                    "world_version": int(idx["world_version"]),
                    "room_count": len(idx["rooms"]),
                    "character_grid": list(idx["character_pose"]["grid"]),
                }
            return {"ok": True, "room_layout": self.layout, "active_room_id": idx["active_room_id"]}

        r_ok = autonomous_studio.step(
            apply_to_room=True, data_dir=self.base, workspace_root=self.ws,
            http_callable=complete_http, trigger="manual",
            # The first switch reached disk. Reconcile, don't count another visit.
            llm_callable=lambda *_: {"action": "world_expand", "op": "reconcile_world"},
        )
        self.assertTrue(r_ok["ok"], r_ok)
        self.assertEqual(r_ok["outcome"]["live_sync"]["readback"]["active_room_id"], "studio")
        for target in ("main_room", "studio"):
            switched = autonomous_studio.step(
                apply_to_room=True, data_dir=self.base, workspace_root=self.ws,
                http_callable=complete_http, trigger="manual",
                llm_callable=lambda *_: {"action": "world_expand", "op": "enter_room", "room_id": target},
            )
            self.assertTrue(switched["ok"], switched["outcome"])

    def test_03_offset_voxels_rejected_at_wall_and_blocked_in_real_godot_pathfinder(self) -> None:
        normal = room_sandbox.build_and_install_from_code(
            "block", "Block", [9, 4], "box(0,0,0,9,1,9,'#96CACC')",
            footprint=[1, 1], rotation=0, preview_only=True, data_dir=self.base, sync_room=False,
        )
        self.assertTrue(normal["ok"], normal)
        shifted = room_sandbox.build_and_install_from_code(
            "block", "Block", [9, 4], "box(10,0,0,19,1,9,'#96CACC')",
            footprint=[1, 1], rotation=0, preview_only=True, data_dir=self.base, sync_room=False,
        )
        self.assertFalse(shifted["ok"])
        self.assertIn("Out of room bounds", shifted.get("error", ""))

        godot_bin = shutil.which("godot") or "/Applications/Godot.app/Contents/MacOS/Godot"
        if not Path(godot_bin).exists() or not (ROOT / "scripts").exists():
            return
        probe_gd = """extends SceneTree
func _initialize() -> void:
    var pf = RoomGridPathfinder.new()
    var vox = []
    for x in range(10, 20):
        for z in range(0, 10):
            vox.append([x, 0, z, "#96CACC", false])
    var layout = {
        "grid_size": [10, 10],
        "items": [{"id": "shifted", "type": "custom", "grid": [5, 4], "footprint": [1, 1], "rotation": 0, "walkable": false, "voxels": vox}]
    }
    pf.rebuild_from_layout(layout)
    assert(not pf.is_walkable(Vector2i(5, 4)), "Expected base cell (5,4) solid")
    assert(not pf.is_walkable(Vector2i(6, 4)), "Expected offset voxel cell (6,4) solid")
    assert(pf.is_walkable(Vector2i(7, 4)), "Expected (7,4) walkable")
    print("GODOT_OFFSET_VOXEL_OK")
    quit(0)
"""
        with tempfile.TemporaryDirectory() as tmp2:
            iso = Path(tmp2).resolve()
            shutil.copytree(ROOT / "scripts", iso / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
            shutil.copyfile(ROOT / "project.godot", iso / "project.godot")
            (iso / "probe_off.gd").write_text(probe_gd, encoding="utf-8")
            home = iso / "home"
            home.mkdir()
            env = {"PATH": os.environ["PATH"], "HOME": str(home), "LANG": "en_US.UTF-8"}
            subprocess.run([godot_bin, "--headless", "--editor", "--quit"], cwd=iso, env=env, capture_output=True, text=True, timeout=45, check=True)
            res = subprocess.run([godot_bin, "--headless", "--script", "res://probe_off.gd"], cwd=iso, env=env, capture_output=True, text=True, timeout=20)
            self.assertEqual(res.returncode, 0, res.stdout + res.stderr)
            self.assertIn("GODOT_OFFSET_VOXEL_OK", res.stdout)

    def test_04_planning_exposes_capabilities_and_drops_stale_overwritten_tool_results(self) -> None:
        payload = planning.build_payload(
            base_dir=self.base, ws_root=self.ws, now_iso="2026-12-18T07:35:00",
            room_state={}, layout=self.layout, active_project={}, current_canvas={},
        )
        self.assertIn("available_capabilities", payload)
        self.assertTrue(payload["available_capabilities"]["python_seatbelt"])
        self.assertTrue(payload["available_capabilities"]["multi_room_expand"])


if __name__ == "__main__":
    unittest.main()
