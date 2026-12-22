"""Regression tests use synthetic decisions and disposable directories only."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import autonomous_studio as studio
import home_storage
import mac_workspace
import room_sandbox as room


class StudioDispatchTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.layout = self.base / "room_layout.json"
        self.layout.write_text(json.dumps({
            "grid_size": [10, 10], "layout_version": 1,
            "items": [{"id": "desk", "grid": [1, 1], "footprint": [1, 1]}],
        }))

    def decide(self, action, **fields):
        return studio.step(data_dir=self.base, apply_to_room=False,
                           llm_callable=lambda prompt, data: {"action": action, **fields},
                           trigger="synthetic_test")

    def test_dispatch_and_trace(self):
        # No network, generated scripts or actual model calls.
        cases = [
            ("keep_current", {}, "no_op_respected"),
            ("do_nothing", {}, "no_op_respected"),
            ("rest", {}, "accepted"),
            ("daily_activity", {"item_id": "desk"}, "accepted"),
            ("respond_owner", {"mode": "glance"}, "expressed"),
            ("paint_canvas", {"mode": "new", "artwork_id": "sample"}, "accepted"),
            ("propose_project", {"id": "sample", "grid": [5, 5]}, "accepted"),
            ("write_scene_code", {"code": "voxel(0,0,0,'#223344')"}, "previewed"),
            ("install_project", {}, "installed_disk_only"),
            ("evaluate_project", {"verdict": "undo"}, "undone"),
            ("propose_project", {"id": "other"}, "accepted"),
            ("abandon_project", {}, "abandoned"),
            ("web_search", {"query": "sample"}, "searched"),
            ("web_read", {"url": "https://example.org"}, "read"),
            ("code_workspace", {"path": "draft.py", "content": "x = 1"}, "written_untested"),
            ("read_workspace", {"path": "draft.py"}, "read"),
            ("save_reusable_tool", {"tool_id": "draft", "src_path": "draft.py"}, "draft_saved_unverified"),
            ("workshop", {"op":"survey"}, "workshop_rejected"),
            ("move_furniture", {"item_id": "desk", "grid": [3, 1]}, "moved"),
            ("remove_furniture", {"item_id": "desk"}, "removed"),
            ("workspace_to_room", {"script_argv": ["python3", "draft.py"]}, "generator_failed"),
            ("world_expand", {"op": "inspect_world"}, "world_inspected"),
            ("chat_owner", {"text": "你好呀"}, "sent"),
            ("update_long_project", {"project": {"project_id": "p1", "title": "示例项目", "origin": "self_wish"}}, "project_saved"),
            ("qq_check_messages", {}, "binding_not_configured"),
            ("qq_send_owner", {"text": "你好"}, "binding_not_configured"),
            ("mac_app_operate", {"app": "UnknownApp"}, "app_not_allowed"),
            ("lab_git", {"op": "status"}, "git_status_ok"),
            ("preview_world", {"preview_id": "p_test", "scene_code": "voxel(0,0,0,'#223344')"}, "preview_verified"),
            ("deploy_preview", {"preview_id": "missing_prev"}, "preview_not_found"),
            ("blender_model", {"model_id": "unsafe_m", "blender_code": "import os\nos.system('ls')"}, "blender_code_unsafe"),
            ("inspect_visual", {"preview_id": "missing_prev"}, "preview_not_found"),
            ("scene_draft_tool", {"op": "list"}, "drafts_listed"),
        ]
        self.assertEqual(set(studio.HANDLERS), {action for action, _, _ in cases})
        with patch.object(mac_workspace, "web_search", return_value={"ok": True}), \
             patch.object(mac_workspace, "web_read", return_value={"ok": True}), \
             patch.object(mac_workspace, "workspace_run", return_value={"ok": False}):
            for action, fields, expected in cases:
                with self.subTest(action=action):
                    r = self.decide(action, **fields)
                    self.assertEqual(r["execution_status"], expected, r)
                    trace = json.loads((self.base / "decision_trace.jsonl").read_text().splitlines()[-1])
                    for key in ("action", "decision_id", "execution_status", "work_id", "target_item"):
                        self.assertEqual(trace[key], r[key])

    def test_isolated_default_does_not_reach_live_room(self):
        with patch.object(studio, "_http_json") as http:
            r = studio.step(data_dir=self.base, llm_callable=lambda *_: {"action": "rest"})
            self.assertTrue(r["ok"])
            http.assert_not_called()

    def test_missing_live_confirmation_preserves_checkpoint(self):
        with patch.object(room, "DATA_DIR", self.base), \
             patch.object(room, "_http_post", return_value={"ok": True}), \
             patch.object(room, "_http_get", side_effect=[
                 {"ok": True, "room_layout": json.loads(self.layout.read_text()), "character_grid": [8, 8]},
                 TimeoutError("offline"),
                 {"ok": True, "room_layout": json.loads(self.layout.read_text()), "character_grid": [8, 8]},
                 TimeoutError("offline")]):
            move = room.move_item_validated("desk", [3, 1], data_dir=self.base)
            self.assertFalse(move["ok"])
            self.assertTrue(move["live_reload"]["disk_verified"])
            self.assertFalse(move["live_reload"]["verified"])
            undo = room.undo_last_change(data_dir=self.base)
            self.assertFalse(undo["ok"])
            self.assertTrue((self.base / "undo_stack" / undo["restored_from"]).exists())

    def test_stale_room_cannot_confirm_or_write_success(self):
        before = json.loads(self.layout.read_text())

        preview = self.decide("preview_world", preview_id="sample", item_id="sample",
                              scene_code="voxel(0,0,0,'#ABABAB')", grid=[5,5])
        self.assertTrue(preview["ok"], preview)
        selected = preview["outcome"]["preview"]
        with patch.object(room, "DATA_DIR", self.base), patch.object(studio, "DATA_DIR", self.base), \
             patch.object(room, "_http_post", return_value={"ok": True}), \
             patch.object(room, "_http_get", return_value={"ok": True, "room_layout": before, "character_grid": [8, 8]}), \
             patch.object(mac_workspace, "record_learning_experience") as learn:
            result = studio.step(data_dir=self.base, workspace_root=self.base / "mac_ws",
                http_callable=lambda *_: {"ok": True, "room_layout": before, "character_grid": [8, 8]},
                llm_callable=lambda *_: dict(action="deploy_preview", preview_id="sample",
                                              expected_sha256=selected["source_sha256"]))
            self.assertFalse(result["ok"], result)
            self.assertEqual(result["execution_status"], "deploy_failed_rolled_back")
            self.assertEqual(json.loads(self.layout.read_text()), before)
            learn.assert_not_called()

    def test_failed_json_write_preserves_old_file(self):
        original = self.layout.read_bytes()
        with self.assertRaises(TypeError):
            home_storage.atomic_write_json(self.layout, {"not_json": object()})
        self.assertEqual(original, self.layout.read_bytes())
        self.assertEqual(list(self.base.iterdir()), [self.layout])

    def test_tools_library_wins_over_same_name_workspace_shadow(self):
        ws = self.base / "mac_ws"
        mac_workspace.ensure_workspace(ws)
        mac_workspace.workspace_write(
            "shadow_src.py",
            "def who():\n    return 'FROM_TOOLS'\nif __name__ == '__main__':\n    assert who() == 'FROM_TOOLS'\n    print('OK')\n",
            root=ws,
        )
        saved = mac_workspace.tool_save(
            "shadow_mod", "防影子工具", "shadow_src.py", "工具库权威版本",
            verified_cmd=["python3", "shadow_src.py"], root=ws,
        )
        self.assertTrue(saved["ok"] and saved["verified"])
        # Plant a conflicting same-name stale file directly in workspace/
        mac_workspace.workspace_write("shadow_mod.py", "def who():\n    return 'FROM_WORKSPACE_SHADOW'\n", root=ws)
        mac_workspace.workspace_write("consumer.py", "import shadow_mod\nprint(shadow_mod.who())\n", root=ws)
        run = mac_workspace.workspace_run(["python3", "consumer.py"], root=ws)
        self.assertTrue(run["ok"], run)
        self.assertEqual(run["stdout"].strip(), "FROM_TOOLS")
        self.assertTrue(run["reused_tools"])
        self.assertEqual(run["reused_tools"][0]["resolved_from"], "tools_library")
        self.assertTrue(run["reused_tools"][0]["workspace_shadow_exists"])

    def test_remove_furniture_version_lock_and_undo(self):
        self.layout.write_text(json.dumps({
            "grid_size": [10, 10], "layout_version": 2,
            "items": [
                {"id": "locked_desk", "grid": [1, 1], "footprint": [1, 1], "locked": True},
                {"id": "stool_a", "grid": [4, 4], "footprint": [1, 1]},
            ],
        }))
        r_ver = room.remove_item_validated("stool_a", expected_version=1, data_dir=self.base, sync_room=False)
        self.assertFalse(r_ver["ok"])
        self.assertEqual(r_ver["conflict"], "version_mismatch")
        r_lock = room.remove_item_validated("locked_desk", expected_version=2, data_dir=self.base, sync_room=False)
        self.assertFalse(r_lock["ok"])
        self.assertEqual(r_lock["conflict"], "item_locked")
        r_ok = room.remove_item_validated("stool_a", expected_version=2, data_dir=self.base, sync_room=False)
        self.assertTrue(r_ok["ok"], r_ok)
        self.assertEqual(r_ok["layout_version"], 3)
        after = json.loads(self.layout.read_text())
        self.assertFalse(any(it["id"] == "stool_a" for it in after["items"]))
        u = room.undo_last_change(data_dir=self.base, sync_room=False)
        self.assertTrue(u["ok"], u)
        restored = json.loads(self.layout.read_text())
        self.assertTrue(any(it["id"] == "stool_a" for it in restored["items"]))

    def test_counterexample_keep_current_holds_decision_and_never_moves(self):
        calls = []
        def spy_http(method, path, body=None):
            calls.append((method, path, body))
            if path == "/state":
                return {"ok": True, "room_layout": json.loads(self.layout.read_text())}
            if path == "/hold_decision":
                return {"ok": True, "mode": body.get("mode"), "active_decision": {"decision_id": body.get("decision_id"), "locked": True}}
            return {"ok": False}

        r = studio.step(
            apply_to_room=True,
            data_dir=self.base,
            llm_callable=lambda *_: {"action": "keep_current", "thought": ""},
            http_callable=spy_http,
            trigger="ce_keep_current",
        )
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["execution_status"], "no_op_respected")
        self.assertTrue(any(p == "/hold_decision" for _, p, _ in calls))
        self.assertFalse(any(p == "/use_furniture" for _, p, _ in calls))

        # If /hold_decision fails, must NOT fake ok=True!
        def fail_http(method, path, body=None):
            if path == "/state":
                return {"ok": True, "room_layout": json.loads(self.layout.read_text())}
            raise ConnectionError("bridge down")

        r_fail = studio.step(
            apply_to_room=True,
            data_dir=self.base,
            llm_callable=lambda *_: {"action": "keep_current", "thought": ""},
            http_callable=fail_http,
            trigger="ce_keep_current_fail",
        )
        self.assertFalse(r_fail["ok"])
        self.assertEqual(r_fail["execution_status"], "hold_failed")

    def test_counterexample_completed_canvas_rejects_resume_and_allows_reopen(self):
        import canvas_studio
        canvas_studio.create_canvas("done_art", "已完成画作", data_dir=self.base, sync_room=False)
        canvas_studio.set_canvas_status("done_art", "completed", data_dir=self.base, sync_room=False)
        r_bad = self.decide("paint_canvas", mode="resume", artwork_id="done_art", operations=[{"op": "dot", "x": 1, "y": 1, "color": "#FFAA00"}])
        self.assertFalse(r_bad["ok"])
        self.assertEqual(r_bad["execution_status"], "canvas_error")
        self.assertEqual(r_bad["outcome"]["canvas_receipt"]["error_code"], "canvas_already_completed")
        # Reopen succeeds cleanly
        r_reopen = self.decide("paint_canvas", mode="reopen", artwork_id="done_art", operations=[{"op": "dot", "x": 1, "y": 1, "color": "#FFAA00"}])
        self.assertTrue(r_reopen["ok"], r_reopen)
        self.assertEqual(r_reopen["execution_status"], "accepted")

    def test_dialogue_compiler_casual_chat_vs_project_and_dnd(self):
        import dialogue_projects
        # 1) Casual chat must NOT create a project even if model accidentally asks to create
        r_chat = dialogue_projects.process_owner_message(
            "今天阳光挺好的",
            data_dir=self.base,
            llm_callable=lambda *_: {
                "classification": "casual_chat",
                "should_reply": True,
                "reply_text": "是呀，窗边暖暖的。",
                "project_action": "create_project",
                "project_patch": {"project_id": "should_not_exist", "title": "误建项目"},
            },
        )
        self.assertTrue(r_chat["ok"])
        self.assertEqual(r_chat["project_action"], "none")
        self.assertIsNone(r_chat["project"])
        self.assertEqual(dialogue_projects.list_projects(self.base), [])

        # 2) DND defers proactive chat_owner
        dialogue_projects.set_owner_presence("dnd", data_dir=self.base)
        r_dnd = self.decide("chat_owner", text="主人来看看我的新画", kind="progress_share")
        self.assertFalse(r_dnd["ok"])
        self.assertEqual(r_dnd["execution_status"], "deferred_owner_dnd")
        dialogue_projects.set_owner_presence("available", data_dir=self.base)
