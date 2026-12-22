import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import autonomous_studio
import mac_workspace
import world_graph
import funnel_report


class TestRound47ProgrammableWorldExpansion(unittest.TestCase):
    def _make_env(self, tmp: str):
        base = Path(tmp) / "data"
        ws = Path(tmp) / "ws"
        base.mkdir(parents=True)
        (base / "room_layout.json").write_text(json.dumps({
            "schema_version": 1,
            "grid_size": [10, 10],
            "theme": "cozy_wood",
            "layout_version": 1,
            "items": [
                {"id": "desk", "type": "computer", "grid": [2, 2], "footprint": [1, 1]},
                {"id": "shelf_blocker", "type": "bookshelf", "grid": [9, 1], "footprint": [1, 1]},
            ],
        }, ensure_ascii=False), encoding="utf-8")
        mac_workspace.ensure_workspace(ws)
        return base, ws

    def test_script_expansion_debug_deploy_enter_and_group_rollback(self):
        with tempfile.TemporaryDirectory() as tmp:
            base, ws = self._make_env(tmp)
            # Step 1: Write a buggy workspace script targeting blocked door cell [9, 1]
            bad_script = """import json
spec = {
  "room_spec": {
    "room_id": "quiet_loft",
    "name": "测试阁楼",
    "floor": 0,
    "grid_size": [6, 6],
    "items": [
      {
        "id": "custom_lamp_stand",
        "name": "自制灯台",
        "grid": [3, 3],
        "footprint": [1, 1],
        "scene_code": "box(2,0,2,6,4,6,'#F5C45E',False)",
        "interact_points": {"default": [0.4, 0.5, 0.4]}
      }
    ]
  },
  "connection_spec": {
    "connection_id": "door_to_loft",
    "kind": "door",
    "from_room": "main_room",
    "from_cell": [9, 1],
    "to_room": "quiet_loft",
    "to_cell": [0, 2]
  }
}
print(json.dumps(spec, ensure_ascii=False))
"""
            helper = "def door(y): return [9, y]\nif __name__ == '__main__': assert door(2) == [9, 2]\n"
            mac_workspace.workspace_write("door_source.py", helper, root=ws)
            saved = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws,
                llm_callable=lambda *_: dict(action="save_reusable_tool", tool_id="door_helper",
                    name="Door", src_path="workspace/door_source.py", verify_argv=["python3","door_source.py"]))
            self.assertTrue(saved["outcome"]["verified"], saved)
            bad_script = "from door_helper import door\n" + bad_script.replace("[9, 1]", "door(1)")
            mac_workspace.workspace_write("expand_room.py", bad_script, root=ws)

            r_bad = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws,
                llm_callable=lambda _s, _p: {
                    "action": "world_expand", "op": "expand_from_script",
                    "script_argv": ["python3", "expand_room.py"],
                    "preview_only": True, "expected_world_version": 1,
                    "thought": "先预览扩建脚本",
                },
            )
            self.assertFalse(r_bad["ok"])
            self.assertIn("blocked_connection_entry", r_bad["outcome"]["error"])

            # Step 2: Fix script door cell to walkable [9, 5] -> preview passes!
            good_script = bad_script.replace("door(1)", "door(5)")
            mac_workspace.workspace_write("expand_room.py", good_script, root=ws)

            r_prev = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws,
                llm_callable=lambda _s, _p: {
                    "action": "world_expand", "op": "expand_from_script",
                    "script_argv": ["python3", "expand_room.py"],
                    "preview_only": True, "expected_world_version": 1,
                    "thought": "改到 [9,5] 再预览",
                },
            )
            self.assertTrue(r_prev["ok"], r_prev)
            self.assertEqual(r_prev["execution_status"], "expansion_preview_valid")

            # Step 3: Deploy atomically & verify custom furniture voxels + interact_points persisted!
            r_dep = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws,
                llm_callable=lambda _s, _p: {
                    "action": "world_expand", "op": "deploy_expansion",
                    "expansion_sha256": r_prev["outcome"]["expansion_sha256"], "expected_world_version": 1,
                    "thought": "预览通过，部署新房间",
                },
            )
            self.assertTrue(r_dep["ok"], r_dep)
            snap_id = r_dep["outcome"]["rollback_snapshot_id"]
            self.assertTrue(snap_id.startswith("wsnap_"))
            new_room_file = base / "rooms" / "quiet_loft.json"
            self.assertTrue(new_room_file.exists())
            room_doc = json.loads(new_room_file.read_text(encoding="utf-8"))
            self.assertEqual(room_doc["items"][0]["interact_points"]["default"], [0.4, 0.5, 0.4])
            self.assertGreater(len(room_doc["items"][0]["voxels"]), 0)

            # Step 4: Enter the newly created room!
            r_ent = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws,
                llm_callable=lambda _s, _p: {
                    "action": "world_expand", "op": "enter_room",
                    "room_id": "quiet_loft", "grid": [2, 2],
                    "thought": "走进新房间看看",
                },
            )
            self.assertTrue(r_ent["ok"], r_ent)
            self.assertEqual(world_graph.load_world_index(base)["active_room_id"], "quiet_loft")

            # Step 5: Full-group rollback removes quiet_loft & restores original main_room!
            r_rb = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws,
                llm_callable=lambda _s, _p: {
                    "action": "world_expand", "op": "rollback_expansion",
                    "snapshot_id": snap_id,
                    "thought": "测试整组回滚",
                },
            )
            self.assertTrue(r_rb["ok"], r_rb)
            self.assertNotIn("run", r_dep["outcome"])
            self.assertEqual(r_dep["outcome"]["expansion"]["generator_decision"], r_prev["decision_id"])
            for record in [r_bad, r_prev]:
                self.assertEqual(record["outcome"]["run"]["reused_tools"][0]["id"], "door_helper")
                self.assertNotIn("stdout", record["outcome"]["run"])
            for record in [r_prev, r_dep, r_ent, r_rb]:
                self.assertEqual(record["outcome"]["sync_state"], "skipped")
            report = funnel_report.generate_funnel_report(base,ws)
            self.assertEqual(report["totals"]["isolated"]["reused"], 2)
            self.assertEqual(report["totals"]["isolated"]["entered_room"], 0)
            self.assertEqual(report["totals"]["natural"]["reused"], 0)
            ledger = list(map(json.loads, (ws/"tools"/"reuse_ledger.jsonl").read_text().splitlines()))
            self.assertEqual(len({r["input_signature"] for r in ledger if r["input_signature"]}), 2)
            self.assertFalse(new_room_file.exists())
            self.assertEqual(list(world_graph.load_world_index(base)["rooms"].keys()), ["main_room"])


if __name__ == "__main__":
    unittest.main()
