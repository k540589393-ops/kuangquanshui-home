"""Capability tests: Code -> Test -> Tool Save -> Workspace-to-Room flow & Daily Funnel Report."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import autonomous_studio as A
import funnel_report
import mac_workspace
from studio import planning as P


def _room_layout() -> dict:
    return {
        "grid_size": [10, 10],
        "layout_version": 1,
        "theme": "cozy_wood",
        "items": [
            {"id": "computer", "type": "computer", "name": "电脑桌", "grid": [2, 2], "rotation": 0, "footprint": [1, 1], "interact_cell": [2, 3], "locked": True},
            {"id": "bed", "type": "bed", "name": "床", "grid": [8, 7], "rotation": 0, "footprint": [2, 2], "interact_cell": [7, 7], "locked": True},
        ],
    }


class CodeToRoomAndFunnelTests(unittest.TestCase):
    def test_focus_burst_code_save_tool_and_workspace_to_room_end_to_end(self):
        """Proves a single focus_mode burst can smoothly chain:
        1) write reusable palette helper + test -> 2) save_reusable_tool (verified) ->
        3) write voxel generator importing that tool -> 4) workspace_to_room (using script_path shorthand & trailing JSON) -> verified preview, followed by explicit publish."""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dd = root / "data"
            dd.mkdir()
            ws = mac_workspace.ensure_workspace(root / "ws")
            lay = _room_layout()
            (dd / "room_layout.json").write_text(json.dumps(lay, ensure_ascii=False), encoding="utf-8")

            plans = iter([
                # Step 1: enter focus, write & test helper module
                {
                    "action": "code_workspace",
                    "focus_mode": "enter",
                    "focus_goal": "造一个小蓝灯并复用配色工具",
                    "focus_max_steps": 5,
                    "path": "projects/blue_lamp/palette.py",
                    "content": "def lamp_color():\n    return '#6BCBFF'\n\nif __name__ == '__main__':\n    assert lamp_color() == '#6BCBFF'\n    print('palette_ok')\n",
                    "run_argv": ["python3", "projects/blue_lamp/palette.py"],
                    "thought": "先写配色小模块并测试",
                },
                # Step 2: save_reusable_tool with verification command
                {
                    "action": "save_reusable_tool",
                    "focus_mode": "continue",
                    "tool_id": "lamp_palette",
                    "name": "蓝灯配色工具",
                    "src_path": "projects/blue_lamp/palette.py",
                    "description": "返回海盐蓝灯颜色",
                    "verify_argv": ["python3", "projects/blue_lamp/palette.py"],
                    "thought": "把配色模块收进工具库",
                },
                # Step 3: write generator script importing saved tool (prints debug line + JSON line!)
                {
                    "action": "code_workspace",
                    "focus_mode": "continue",
                    "path": "projects/blue_lamp/build_lamp.py",
                    "content": (
                        "import json\n"
                        "from lamp_palette import lamp_color\n"
                        "print('building lamp...')\n"
                        "code = f\"box(2, 0, 2, 5, 4, 5, '{lamp_color()}')\\n\"\n"
                        "print(json.dumps({'scene_code': code}))\n"
                    ),
                    "run_argv": ["python3", "projects/blue_lamp/build_lamp.py"],
                    "thought": "复用工具库生成体素蓝灯代码",
                },
                # Step 4: workspace_to_room using script_path shorthand and exit focus!
                {
                    "action": "workspace_to_room",
                    "focus_mode": "exit",
                    "script_path": "projects/blue_lamp/build_lamp.py",
                    "id": "blue_shell_lamp",
                    "name": "💧 海盐小蓝灯",
                    "grid": [4, 6],
                    "footprint": [1, 1],
                    "proposal": "自己用配色工具做的小灯",
                    "thought": "放到房间里看看效果",
                },
            ])

            seen_payloads = []

            def fake_llm(_sys, payload):
                seen_payloads.append(payload)
                return next(plans)

            res = A.run_heartbeat_with_focus(
                apply_to_room=False,
                data_dir=dd,
                workspace_root=ws,
                trigger="isolated_focus_e2e",
                llm_callable=fake_llm,
                step_delay_sec=0.0,
            )

            self.assertEqual(res["focus_summary"]["steps_in_burst"], 4)
            self.assertTrue(res["ok"])
            self.assertEqual(res["action"], "workspace_to_room")
            self.assertEqual(res["execution_status"], "preview_verified")
            self.assertEqual(lay, json.loads((dd / "room_layout.json").read_text()))
            preview = res["outcome"]["preview"]
            saved = A.step(apply_to_room=False, data_dir=dd, workspace_root=ws,
                llm_callable=lambda *_: dict(action="deploy_preview", preview_id=preview["preview_id"],
                                              expected_sha256=preview["source_sha256"]))
            self.assertEqual(saved["execution_status"], "deployed_disk_only")

            # Verify Step 3 payload actually saw nested import_name from Step 2 save_reusable_tool!
            tr_step3 = seen_payloads[2]["recent_tool_results"][-1]
            self.assertEqual(tr_step3["action"], "save_reusable_tool")
            self.assertEqual(tr_step3["result_digest"]["tool_id"], "lamp_palette")
            self.assertEqual(tr_step3["result_digest"]["import_name"], "lamp_palette")
            self.assertTrue(tr_step3["result_digest"]["verified"])

            # Verify item actually entered room_layout.json on disk!
            final_layout = json.loads((dd / "room_layout.json").read_text(encoding="utf-8"))
            self.assertTrue(any(it.get("id") == "blue_shell_lamp" for it in final_layout["items"]))

            # Verify daily funnel report strictly separates isolated vs natural (natural MUST remain 0!)
            rep = funnel_report.generate_funnel_report(data_dir=dd, ws_root=ws)
            self.assertEqual(rep["totals"]["natural"]["heartbeats"], 0)
            self.assertEqual(rep["totals"]["natural"]["entered_room"], 0)
            # In focus_session, step 1 used isolated_focus_e2e and steps 2..4 used focus_continuation;
            # verify isolated step 1 is NOT counted as natural and registered_verified_tools_count == 1
            self.assertEqual(rep["registered_verified_tools_count"], 1)
            self.assertGreaterEqual(rep["totals"]["isolated"]["code_written"], 1)
            self.assertEqual(rep["totals"]["isolated"]["reused"], 2)
            self.assertEqual(rep["totals"]["natural"]["reused"], 0)

    def test_workspace_to_room_accepts_pure_dsl_and_surfaces_collision_error_in_digest(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dd = root / "data"
            dd.mkdir()
            ws = mac_workspace.ensure_workspace(root / "ws")
            lay = _room_layout()
            (dd / "room_layout.json").write_text(json.dumps(lay, ensure_ascii=False), encoding="utf-8")
            (ws / "workspace" / "dsl_only.py").write_text("print(\"box(1, 0, 1, 4, 3, 4, '#88DDFF')\")\n", encoding="utf-8")

            # 1) Collide intentionally with computer at [2, 2] -> error & conflict MUST surface in next tool digest!
            r_col = A.step(
                apply_to_room=False,
                data_dir=dd,
                workspace_root=ws,
                trigger="isolated_test",
                llm_callable=lambda *_: {
                    "action": "workspace_to_room",
                    "script_path": "dsl_only.py",
                    "id": "dsl_cube",
                    "name": "小方块",
                    "grid": [2, 2],
                },
            )
            self.assertFalse(r_col["ok"])
            pl = P.build_payload(base_dir=dd, ws_root=ws, now_iso="2026-12-19T12:00:00", room_state={"room_layout": lay, "wishes": []}, layout=lay, active_project={}, current_canvas={})
            rd = pl["recent_tool_results"][-1]["result_digest"]
            self.assertTrue(rd.get("conflict") or rd.get("error"))

            # 2) Valid free cell [5, 5] with pure DSL stdout -> installs cleanly without JSON wrapper!
            r_ok = A.step(
                apply_to_room=False,
                data_dir=dd,
                workspace_root=ws,
                trigger="isolated_test",
                llm_callable=lambda *_: {
                    "action": "workspace_to_room",
                    "script_path": "dsl_only.py",
                    "id": "dsl_cube",
                    "name": "小方块",
                    "grid": [5, 5],
                },
            )
            self.assertTrue(r_ok["ok"])
            self.assertEqual(r_ok["execution_status"], "preview_verified")
            self.assertEqual(lay, json.loads((dd / "room_layout.json").read_text()))

    def test_funnel_report_strict_provenance_separation_and_markdown(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dd = root / "data"
            dd.mkdir()
            ws = mac_workspace.ensure_workspace(root / "ws")
            # Mix natural, isolated, and developer entries on two days
            rows = [
                {"timestamp": "2026-12-18T10:00:00", "decision_id": "d_iso_1", "trigger_source": "isolated_test", "action": "deploy_preview", "ok": True, "execution_status": "deployed_verified", "work_id": "iso_lamp"},
                {"timestamp": "2026-12-18T10:05:00", "decision_id": "d_dev_1", "trigger_source": "manual_heartbeat", "action": "workspace_to_room", "ok": True, "execution_status": "installed", "work_id": "dev_lamp"},
                {"timestamp": "2026-12-18T12:00:00", "decision_id": "d_nat_1", "trigger_source": "scheduled_heartbeat", "action": "code_workspace", "ok": False, "execution_status": "executed_failed", "work_id": "a.py", "outcome": {"written_rel_path": "a.py", "source_sha256": "sha1"}},
                {"timestamp": "2026-12-18T12:05:00", "decision_id": "d_nat_2", "trigger_source": "scheduled_heartbeat", "action": "code_workspace", "ok": True, "execution_status": "executed_passed", "work_id": "a.py", "outcome": {"written_rel_path": "a.py", "written_sha256": "sha2", "ran_written_version": True}},
                {"timestamp": "2026-12-19T09:00:00", "decision_id": "d_nat_3", "trigger_source": "scheduled_heartbeat", "action": "do_nothing", "ok": True, "execution_status": "no_op_respected"},
            ]
            for row in rows[:2]:
                row["outcome"] = {"script_sha256":"script", "scene_sha256":"s",
                    "run": dict(ok=True, returncode=0, script_sha256="script", script_rel_path="build.py"),
                    "install": dict(ok=True, id=row["work_id"], source_sha256="s",
                    room_id="lab", live_readback=dict(ok=True, verified=True, disk_verified=True,
                        synced=True, live_room_id="lab", live_item_versions={row["work_id"]:"s"}, room_id="lab"))}
            for row, sha in zip(rows[2:4], ("sha1", "sha2")):
                ok = row["ok"]
                row["project_id"] = "project"
                row["outcome"].update(source_sha256=sha, written_sha256=sha, test_digest="same-check",
                    run_argv=["python3", "a.py"], ran_written_version=True, test_passed=ok, tested=True,
                    run_script_sha256=sha, run_script_rel_path="a.py", write=dict(ok=True,source_sha256=sha),
                    run=dict(script_sha256=sha,script_rel_path="a.py",ok=ok,returncode=0 if ok else 1,
                             run_argv=["python3", "a.py"]))
            (dd / "studio_history.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")

            rep = funnel_report.generate_funnel_report(data_dir=dd, ws_root=ws)
            self.assertEqual(rep["totals"]["isolated"]["entered_room"], 1)
            self.assertEqual(rep["totals"]["developer"]["entered_room"], 1)
            self.assertEqual(rep["totals"]["natural"]["entered_room"], 0)
            self.assertEqual(rep["totals"]["natural"]["code_written"], 2)
            self.assertEqual(rep["totals"]["natural"]["test_passed"], 1)
            # Natural milestone 1 (same file failed sha1 -> fixed & passed sha2) detected with decision_id!
            self.assertTrue(rep["round55_natural_milestones"]["m1_same_project_fix_reverify"]["passed"])
            self.assertEqual(rep["round55_natural_milestones"]["m1_same_project_fix_reverify"]["natural_decision_ids"], ["d_nat_2"])
            # Isolated/developer installs NEVER pass natural milestone 3!
            self.assertFalse(rep["round55_natural_milestones"]["m3_deploy_and_use_in_room"]["passed"])

            md = funnel_report.format_markdown(rep)
            self.assertIn("每日创造漏斗", md)
            self.assertIn("d_nat_2", md)


if __name__ == "__main__":
    unittest.main()
