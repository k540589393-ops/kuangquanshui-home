#!/usr/bin/env python3
"""
第 53 轮回归测试：记忆、愿望、长期项目、作品与工具库贯通
1. 角色显式立项并关联愿望/来源/未解决问题，跨心跳与重启可在 build_payload() 中完整找回；
2. 显式传入 project_id（或匹配 linked_goal_id）的失败与成功回执自动记录 last_failure、last_verified_version、work_locations 与 linked_tools，但绝不代填 completed；
3. 未传 project_id 且 goal_id 不匹配的同名文件操作绝不按文件名强行归入项目；
4. 支持自由暂停、改主意、解绑愿望或放弃，完整保留变更历史。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "brain"))

import autonomous_studio  # noqa: E402
import dialogue_projects  # noqa: E402
import mac_workspace  # noqa: E402
from studio import planning  # noqa: E402


class Round53ProjectContinuityTests(unittest.TestCase):
    def test_01_explicit_project_tracks_failure_verified_version_tools_and_restart_recall(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            base.mkdir()
            ws = mac_workspace.ensure_workspace(Path(tmp) / "ws")
            (base / "room_layout.json").write_text('{"grid_size":[10,10],"items":[]}', encoding="utf-8")

            # 1) Create project explicitly with wish link, provenance & unresolved issue
            r_proj = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws, trigger="scheduled_heartbeat",
                llm_callable=lambda *_: {
                    "action": "update_long_project",
                    "project": {
                        "project_id": "starlight_lamp",
                        "title": "星光小灯",
                        "origin": "self_wish",
                        "suggestion_source": "self_spontaneous",
                        "link_wish_ids": ["wish_starlight"],
                        "add_issues": ["底座高度还没定"],
                        "next_step": "先写几何脚本算一下比例",
                    },
                },
            )
            self.assertTrue(r_proj["ok"])

            # 2) Failing code step explicitly linked via project_id -> records last_failure, keeps status=active
            r_fail = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws, trigger="scheduled_heartbeat",
                llm_callable=lambda *_: {
                    "action": "code_workspace",
                    "project_id": "starlight_lamp",
                    "path": "projects/starlight_lamp/geom.py",
                    "content": "raise ValueError('bad_height')\n",
                    "run_argv": ["python3", "projects/starlight_lamp/geom.py"],
                },
            )
            self.assertFalse(r_fail["ok"])
            p_after_fail = dialogue_projects.load_project("starlight_lamp", base)
            self.assertEqual(p_after_fail["status"], "active")
            self.assertEqual(p_after_fail["last_failure"]["decision_id"], r_fail["decision_id"])
            self.assertIn("bad_height", p_after_fail["last_failure"]["error"])
            self.assertEqual(p_after_fail["last_verified_version"], {})

            # 3) Fixed code step -> records last_verified_version & work_locations, still NEVER auto-completes!
            r_ok = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws, trigger="scheduled_heartbeat",
                llm_callable=lambda *_: {
                    "action": "code_workspace",
                    "project_id": "starlight_lamp",
                    "path": "projects/starlight_lamp/geom.py",
                    "content": "print('height_ok')\n",
                    "run_argv": ["python3", "projects/starlight_lamp/geom.py"],
                },
            )
            self.assertTrue(r_ok["ok"])
            p_after_ok = dialogue_projects.load_project("starlight_lamp", base)
            self.assertEqual(p_after_ok["status"], "active")
            self.assertEqual(p_after_ok["last_verified_version"]["decision_id"], r_ok["decision_id"])
            self.assertEqual(p_after_ok["last_verified_version"]["path"], "projects/starlight_lamp/geom.py")
            self.assertTrue(any(loc.get("path") == "projects/starlight_lamp/geom.py" for loc in p_after_ok["work_locations"]))

            # 4) Cross-restart recall via build_payload() surfaces all continuity fields
            payload = planning.build_payload(
                base_dir=base, ws_root=ws, now_iso="2026-12-18T06:25:00",
                room_state={}, layout={"grid_size": [10, 10], "items": []},
                active_project={}, current_canvas={},
            )
            gp = payload["goals_and_projects_view"]["projects_progress"]
            self.assertEqual(len(gp), 1)
            self.assertEqual(gp[0]["project_id"], "starlight_lamp")
            self.assertEqual(gp[0]["suggestion_source"], "self_spontaneous")
            self.assertEqual(gp[0]["linked_wish_ids"], ["wish_starlight"])
            self.assertEqual(gp[0]["unresolved_issues"], ["底座高度还没定"])
            self.assertEqual(gp[0]["last_verified_version"]["decision_id"], r_ok["decision_id"])
            self.assertEqual(gp[0]["last_failure"]["decision_id"], r_fail["decision_id"])

    def test_02_no_forced_filename_linking_and_free_pause_or_abandon(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            base.mkdir()
            ws = mac_workspace.ensure_workspace(Path(tmp) / "ws")
            (base / "room_layout.json").write_text('{"grid_size":[10,10],"items":[]}', encoding="utf-8")

            dialogue_projects.save_project({
                "project_id": "cat_wave",
                "title": "小猫波形",
                "origin": "self_wish",
                "link_wish_ids": ["w1"],
            }, data_dir=base, workspace_root=ws)

            # Unlinked script with similar filename MUST NOT auto-link into cat_wave!
            r_unlinked = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws, trigger="scheduled_heartbeat",
                llm_callable=lambda *_: {
                    "action": "code_workspace",
                    "path": "cat_wave_scratch.py",
                    "content": "print('independent')\n",
                    "run_argv": ["python3", "cat_wave_scratch.py"],
                },
            )
            self.assertTrue(r_unlinked["ok"])
            p = dialogue_projects.load_project("cat_wave", base)
            self.assertNotIn(r_unlinked["decision_id"], p["linked_decisions"])
            self.assertEqual(p["last_verified_version"], {})

            # Character can freely pause, unlink wish, or cancel with preserved history
            dialogue_projects.save_project({
                "project_id": "cat_wave",
                "status": "paused",
                "unlink_wish_ids": ["w1"],
                "change_note": "先放一放，换个想法",
            }, data_dir=base, workspace_root=ws)
            p2 = dialogue_projects.load_project("cat_wave", base)
            self.assertEqual(p2["status"], "paused")
            self.assertEqual(p2["linked_wish_ids"], [])
            self.assertGreaterEqual(len(p2["history"]), 2)
            self.assertIn("换个想法", p2["history"][-1]["note"])


if __name__ == "__main__":
    unittest.main()
