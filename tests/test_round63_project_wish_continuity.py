"""Round 63 regression tests: explicit wish/project/sub-goal/version continuity,
no text-only auto-linking, no single-step decision_id masquerading as long-term goal_id,
and cross-restart draft/blocker/feedback recovery."""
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
import dialogue_projects as D
import mac_workspace as W
import work_linker as WL
from studio import planning as P


class Round63ProjectWishContinuityTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name) / "data"
        self.base.mkdir()
        self.ws = W.ensure_workspace(Path(self._tmp.name) / "ws")
        self.layout = {"grid_size": [10, 10], "items": [{"id": "computer", "type": "computer", "grid": [2, 2], "footprint": [1, 1], "interact_cell": [2, 3]}]}
        (self.base / "room_layout.json").write_text(json.dumps(self.layout), encoding="utf-8")

    def _plan(self, wishes):
        with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
            return P.build_payload(
                base_dir=self.base,
                ws_root=self.ws,
                now_iso="2026-12-18T08:30:00",
                room_state={"room_layout": self.layout, "wishes": wishes},
                layout=self.layout,
                active_project={},
                current_canvas={},
            )

    def test_explicit_linked_wish_never_appears_in_unlinked_and_same_title_never_merges(self):
        w_linked = {"id": "home_previous", "title": "给窗前的光留个影子", "status": "active"}
        w_same_title = {"id": "home_same", "title": "日照随笔", "status": "active"}
        D.save_project(
            {"project_id": "test_light_a", "title": "日照随笔", "link_wish_ids": ["home_previous"]},
            self.base,
            self.ws,
        )
        # Distinct project with identical title MUST NOT merge with test_light_a!
        D.save_project(
            {"project_id": "test_light_b", "title": "日照随笔", "origin": "self_wish"},
            self.base,
            self.ws,
        )
        view = self._plan([w_linked, w_same_title])["goals_and_projects_view"]
        self.assertEqual(len(view["projects_progress"]), 2)
        by_id = {p["project_id"]: p for p in view["projects_progress"]}
        self.assertIn("home_previous", by_id["test_light_a"]["linked_wish_ids"])
        self.assertEqual(by_id["test_light_b"]["linked_wish_ids"], [])
        unlinked_ids = [u["wish_id"] for u in view["unlinked_wishes"]]
        # Explicitly linked wish MUST NOT appear in unlinked_wishes!
        self.assertNotIn("home_previous", unlinked_ids)
        # Same-title wish WITHOUT explicit ID link MUST remain unlinked (not silently assumed linked)!
        self.assertIn("home_same", unlinked_ids)

    def test_work_linker_rejects_text_only_match_and_provides_readonly_hints_only(self):
        w = {"id": "home_previous", "title": "给窗前的光留个影子", "status": "active", "progress": 0.0}
        # Text-only overlap MUST return None
        self.assertIsNone(WL.match_wish_for_project({"name": "窗前的光记录", "proposal": "记录光线"}, [w]))
        # Explicit wish_id MUST match
        self.assertEqual(WL.match_wish_for_project({"name": "完全不同的名字", "wish_id": "home_previous"}, [w])["id"], "home_previous")
        # Read-only suggestion hint is marked non-authoritative
        hints = WL.suggest_wish_links_for_project({"name": "窗前的光记录", "proposal": "给窗前的光记录影子"}, [w])
        self.assertEqual(len(hints), 1)
        self.assertFalse(hints[0]["authoritative"])
        self.assertTrue(hints[0]["hint_only"])

        # Reconcile MUST NOT auto-update wishes.json on text-only match
        (self.base / "works").mkdir(exist_ok=True)
        (self.base / "wishes.json").write_text(json.dumps({"wishes": [w]}, ensure_ascii=False), encoding="utf-8")
        (self.base / "works" / "completed_projects.jsonl").write_text(
            json.dumps({"id": "light_piece", "name": "窗前的光影子", "proposal": "给窗前的光留个影子", "stage": "completed"}, ensure_ascii=False) + "\n",
            encoding="utf-8",
        )
        rec = WL.reconcile_wishes_with_works(self.base)
        self.assertEqual(rec["updated_wishes"], [])

    def test_single_step_decision_id_never_becomes_goal_id_and_explicit_project_recovers_across_restart(self):
        # 1) Standalone exploratory code_workspace without goal_id or project_id -> goal_id stays "" (NOT decision_id!)
        r_explore = A.step(
            apply_to_room=False,
            data_dir=self.base,
            workspace_root=self.ws,
            trigger="scheduled_heartbeat",
            llm_callable=lambda *_: {
                "action": "code_workspace",
                "path": "projects/cat_nap_wave/sketch_a.py",
                "content": "print('explore')\n",
                "run_argv": ["python3", "projects/cat_nap_wave/sketch_a.py"],
            },
        )
        self.assertTrue(r_explore["ok"])
        self.assertEqual(r_explore["goal_id"], "")
        self.assertNotEqual(r_explore["goal_id"], r_explore["decision_id"])

        # Unregistered directory shows only as read-only hint, NOT auto-registered!
        view0 = self._plan([])["goals_and_projects_view"]
        self.assertEqual(len(view0["projects_progress"]), 0)
        dirs = [u["workspace_dir"] for u in view0["unlinked_workspace_projects"]]
        self.assertIn("projects/cat_nap_wave", dirs)
        self.assertTrue(view0["unlinked_workspace_projects"][0]["hint_only"])

        # 2) Explicitly register a long-term project with sub-goals & linked experience, then run failing + passing steps
        D.save_project(
            {
                "project_id": "cat_nap_study",
                "title": "小猫呼吸观察",
                "origin": "self_wish",
                "link_wish_ids": ["w_cat"],
                "link_experience_ids": ["evt_cat_01"],
                "add_sub_goals": [
                    {"sub_goal_id": "sg_plot", "title": "对比醒睡节奏", "status": "in_progress"},
                    {"sub_goal_id": "sg_viz", "title": "做成可看的小图", "status": "open"},
                ],
                "add_issues": ["还没有醒来后的实际样本"],
            },
            self.base,
            self.ws,
        )
        r_fail = A.step(
            apply_to_room=False,
            data_dir=self.base,
            workspace_root=self.ws,
            trigger="scheduled_heartbeat",
            llm_callable=lambda *_: {
                "action": "code_workspace",
                "project_id": "cat_nap_study",
                "path": "projects/cat_nap_study/v1.py",
                "content": "raise RuntimeError('missing_sample')\n",
                "run_argv": ["python3", "projects/cat_nap_study/v1.py"],
            },
        )
        self.assertFalse(r_fail["ok"])
        self.assertEqual(r_fail["goal_id"], "goal_cat_nap_study")

        r_pass = A.step(
            apply_to_room=False,
            data_dir=self.base,
            workspace_root=self.ws,
            trigger="scheduled_heartbeat",
            llm_callable=lambda *_: {
                "action": "code_workspace",
                "project_id": "cat_nap_study",
                "path": "projects/cat_nap_study/v2.py",
                "content": "print('ok_v2')\n",
                "run_argv": ["python3", "projects/cat_nap_study/v2.py"],
            },
        )
        self.assertTrue(r_pass["ok"])
        self.assertEqual(r_pass["goal_id"], "goal_cat_nap_study")

        # 3) Cross-restart recovery via fresh build_payload surfaces sub_goals, versions, failure, verified version, blockers & experience IDs
        view1 = self._plan([{"id": "w_cat", "title": "观察小猫", "status": "active"}])["goals_and_projects_view"]
        self.assertEqual(view1["unlinked_wishes"], [])
        proj = view1["projects_progress"][0]
        self.assertEqual(proj["project_id"], "cat_nap_study")
        self.assertEqual(proj["linked_experience_ids"], ["evt_cat_01"])
        self.assertEqual(len(proj["sub_goals"]), 2)
        self.assertEqual(len(proj["version_history"]), 2)
        self.assertEqual(proj["last_failure"]["decision_id"], r_fail["decision_id"])
        self.assertEqual(proj["last_verified_version"]["decision_id"], r_pass["decision_id"])
        self.assertIn("还没有醒来后的实际样本", proj["unresolved_issues"])


if __name__ == "__main__":
    unittest.main()
