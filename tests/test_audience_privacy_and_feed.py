"""Regression tests for privacy-first real-time audience feed, synthetic leak counterexamples, and one-click veil."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import audience_feed
import dialogue_projects


class AudiencePrivacyAndFeedTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.ws = self.base / "mac_ws"
        self.ws.mkdir(parents=True, exist_ok=True)

    def test_desktop_toggle_does_not_promote_a_delayed_old_card(self):
        current = audience_feed.set_privacy_veil(False, self.base)
        old = dict(current, veil_epoch=0, decision_id="private", mind_decision_id="private",
                   mind_card={"intent": "stale"}, mind_expires_at="2099-12-22T20:30:00",
                   preview_card={"title": "stale"}, tool_expires_at="2099-12-22T20:30:00")
        (self.base / "audience_live.json").write_text(json.dumps(old), encoding="utf-8")
        seen = audience_feed.load_audience_feed(self.base)
        self.assertEqual(seen["veil_epoch"], current["veil_epoch"])
        self.assertEqual(seen["mind_card"], {})
        self.assertEqual(seen["preview_card"], {})
        self.assertEqual(seen["decision_id"], "")
        self.assertNotIn("stale", json.dumps(seen))

    def test_synthetic_leak_markers_and_private_actions_never_enter_feed(self):
        # 1) Private actions MUST NOT emit anything to audience_live.json
        for priv_act in ("qq_check_messages", "qq_send_owner", "chat_owner", "mac_app_operate"):
            audience_feed.emit_tool_start(action=priv_act, decision_id="dec_priv", data_dir=self.base)
            audience_feed.emit_tool_finish(
                action=priv_act,
                decision_id="dec_priv",
                execution_status="ui_confirmed_sent",
                ok=True,
                outcome={"text": "SECRET_TEST_MARKER_QQ_123 末药"},
                plan={"thought": "SECRET_TEST_MARKER_THOUGHT", "public_say": "SECRET_TEST_MARKER_SAY"},
                data_dir=self.base,
            )
        self.assertFalse((self.base / "audience_live.json").exists())

        # 2) Public action with synthetic secrets, paths, filenames, owner name, and private thought
        dirty_code = (
            "API_KEY = 'sk-fake1234567890abcdef'\n"
            "p = '/Users/example/.env'\n"
            "token = 'PRIVATE_LEAK_PROBE_999'\n"
            "box(1,0,1,4,4,4,'#6EC1E4')\n"
        )
        audience_feed.emit_tool_finish(
            action="code_workspace",
            decision_id="dec_clean_1",
            execution_status="executed_failed",
            ok=False,
            outcome={"stderr": "Error in /Users/example/secret.py: SECRET_TEST_MARKER_ERR"},
            plan={
                "content": dirty_code,
                "thought": "内部私密思考 SECRET_TEST_MARKER_INTERNAL 末药",
                "public_say": "sk-fake1234567890abcdef 不能泄露",
            },
            data_dir=self.base,
        )
        raw_feed = (self.base / "audience_live.json").read_text(encoding="utf-8")
        for forbidden in (
            "SECRET_TEST_MARKER",
            "PRIVATE_LEAK_PROBE",
            "sk-fake1234567890",
            "/Users/example",
            "secret.py",
            "末药",
            "内部私密思考",
        ):
            self.assertNotIn(forbidden, raw_feed)
        feed = json.loads(raw_feed)
        self.assertEqual(feed["phase"], "tool_failed")
        self.assertEqual(feed["public_quote"], "")  # Dirty public_say dropped -> silent!
        self.assertIn("box(1,0,1,4,4,4,'#6EC1E4')", feed["process_card"]["lines"])

    def test_project_default_deny_and_explicit_public_shareable_and_veil(self):
        # Default project has public_shareable=False -> MUST NOT appear in project_card!
        dialogue_projects.save_project({
            "project_id": "priv_proj",
            "title": "私人小计划",
            "origin": "self_wish",
        }, data_dir=self.base, workspace_root=self.ws)
        feed1 = audience_feed.emit_tool_finish(
            action="code_workspace",
            decision_id="dec_1",
            execution_status="written_untested",
            ok=True,
            outcome={},
            plan={"content": "x = 1\n"},
            data_dir=self.base,
        )
        self.assertEqual(feed1["project_card"], {})

        # Explicit opt-in public_shareable=True -> appears cleanly with sanitized fields only
        dialogue_projects.save_project({
            "project_id": "priv_proj",
            "title": "海盐体素台灯计划",
            "public_shareable": True,
            "link_artifacts": [{"kind": "draft", "id": "d1"}],
        }, data_dir=self.base, workspace_root=self.ws)
        feed2 = audience_feed.emit_tool_finish(
            action="deploy_preview",
            decision_id="dec_2",
            execution_status="deploy_failed_rolled_back",
            ok=False,
            outcome={"source_sha256": "ba60f61f2391b24e"},
            plan={"public_say": "先撤回再调一下比例"},
            data_dir=self.base,
        )
        self.assertEqual(feed2["phase"], "rolled_back")
        self.assertEqual(feed2["version_tag"], "#ba60f61f")
        self.assertEqual(feed2["project_card"]["title"], "海盐体素台灯计划")
        self.assertEqual(feed2["project_card"]["linked_count"], 1)
        self.assertEqual(feed2["public_quote"], "先撤回再调一下比例")

        # Unsafe image path strictly rejected
        self.assertFalse(audience_feed.is_safe_public_image_path("/Users/example/Desktop/screen.png"))
        self.assertFalse(audience_feed.is_safe_public_image_path(str(self.base / "random.png")))

        # One-click privacy veil immediately clears cards and blocks new emits
        veiled = audience_feed.set_privacy_veil(True, data_dir=self.base)
        self.assertTrue(veiled["privacy_veil"])
        self.assertEqual(veiled["process_card"], {})
        self.assertEqual(veiled["project_card"], {})
        self.assertEqual(veiled["public_quote"], "")
        after_emit = audience_feed.emit_tool_finish(
            action="code_workspace",
            decision_id="dec_3",
            execution_status="executed_passed",
            ok=True,
            outcome={},
            plan={"public_say": "不应显示"},
            data_dir=self.base,
        )
        self.assertTrue(after_emit["privacy_veil"])
        self.assertEqual(after_emit["public_quote"], "")

    def test_r39_counterexamples_string_false_chinese_filename_code_strings_and_fake_png(self):
        # 1) String "false" MUST NOT be treated as public_shareable=True!
        p = dialogue_projects.save_project({
            "project_id": "str_false_proj",
            "title": "不应公开的项目",
            "public_shareable": "false",
        }, data_dir=self.base, workspace_root=self.ws)
        self.assertFalse(p["public_shareable"])
        feed = audience_feed.emit_tool_finish(
            action="code_workspace", decision_id="dec_sf", execution_status="written_untested",
            ok=True, outcome={}, plan={"content": "x = 1\n"}, data_dir=self.base,
        )
        self.assertEqual(feed["project_card"], {})
        # 2) written_untested MUST be phase="tool_unverified" (NEVER green tool_succeeded!)
        self.assertEqual(feed["phase"], "tool_unverified")

        # 3) Chinese filenames, private words, and arbitrary strings inside code MUST be blocked!
        self.assertEqual(audience_feed.sanitize_public_text("正在看 私人笔记.md"), "")
        self.assertEqual(audience_feed.sanitize_public_text("这是我的日记.txt"), "")
        self.assertEqual(audience_feed.sanitize_public_text("私聊里说的密码"), "")
        safe_lines = audience_feed.sanitize_code_lines(
            'msg = "这是一段合成私人留言"\n'
            'title = "hello world"\n'
            'box(1,0,1,4,4,4,"#6EC1E4")\n'
        )
        self.assertEqual(safe_lines, ['box(1,0,1,4,4,4,"#6EC1E4")'])

        # 4) Fake PNG matching allowed directory name & size > 100 bytes MUST be rejected!
        fake_dir = self.ws / "preview_world" / "bundles" / "fake" / "0000000000000000" / "captures"
        fake_dir.mkdir(parents=True, exist_ok=True)
        fake_png = fake_dir / "main.png"
        fake_png.write_bytes(b"NOT A REAL PNG HEADER " * 20)
        self.assertFalse(audience_feed.is_safe_public_image_path(str(fake_png)))

    def test_r39_counterexamples_tool_switch_clears_old_cards_stale_drop_and_corrupt_fail_closed(self):
        # 1) code_workspace finishes with code + quote -> blender_model starts -> old code/quote MUST clear immediately!
        f1 = audience_feed.emit_tool_finish(
            action="code_workspace", decision_id="dec_a", execution_status="executed_passed",
            ok=True, outcome={"source_sha256": "1111222233334444"},
            plan={"content": "box(1,0,1,3,3,3,'#6EC1E4')\n", "public_say": "上一步的短句"},
            data_dir=self.base,
        )
        self.assertEqual(f1["public_quote"], "上一步的短句")
        f2 = audience_feed.emit_tool_start(action="blender_model", decision_id="dec_b", data_dir=self.base)
        self.assertEqual(f2["phase"], "tool_running")
        self.assertEqual(f2["public_quote"], "")
        self.assertEqual(f2["preview_card"], {})
        self.assertNotIn("box(1,0,1,3,3,3", str(f2["process_card"]))

        # 2) Late/stale finish with older expected_seq MUST be rejected!
        stale = audience_feed.emit_tool_finish(
            action="code_workspace", decision_id="dec_a", execution_status="executed_failed",
            ok=False, outcome={}, expected_seq=f1["event_seq"], data_dir=self.base,
        )
        self.assertTrue(stale.get("rejected_stale"))

        # 3) Corrupted audience_veil.json MUST fail closed (is_privacy_veil_active -> True)!
        (self.base / "audience_veil.json").write_text("{corrupt json!!!", encoding="utf-8")
        self.assertTrue(audience_feed.is_privacy_veil_active(self.base))

    def test_r39_opaque_privacy_veil_identical_across_different_backgrounds(self):
        # Render scripts/ui/privacy_veil.gd in real Metal Godot over RED vs BLUE background -> PNG bytes MUST match 100%!
        import shutil, subprocess
        godot_bin = shutil.which("godot") or "/Applications/Godot.app/Contents/MacOS/Godot"
        if not Path(godot_bin).exists():
            self.skipTest("Godot not available")
        proj = self.base / "veil_pixel_test"
        (proj / "data").mkdir(parents=True)
        (proj / "scripts" / "ui").mkdir(parents=True)
        veil_src = Path(__file__).resolve().parents[1] / "scripts" / "ui" / "privacy_veil.gd"
        if not veil_src.exists():
            veil_src = (Path.home() / ".gemini/antigravity/scratch/kuangquanshui-home/scripts/ui/privacy_veil.gd")
        shutil.copy2(veil_src, proj / "scripts" / "ui" / "privacy_veil.gd")
        (proj / "project.godot").write_text(
            'config_version=5\n\n[application]\nconfig/name="VeilPx"\nrun/main_scene="res://test.tscn"\n'
            'config/features=PackedStringArray("4.8", "Forward Plus")\n\n'
            '[display]\nwindow/size/viewport_width=320\nwindow/size/viewport_height=240\n'
            'window/size/borderless=true\nwindow/size/unfocusable=true\nwindow/size/no_focus=true\n',
            encoding="utf-8",
        )
        p_red = proj / "veil_over_red.png"
        p_blue = proj / "veil_over_blue.png"
        (proj / "test.gd").write_text(f"""extends Control
func _ready() -> void:
\tset_anchors_preset(Control.PRESET_FULL_RECT)
\tvar bg := ColorRect.new()
\tbg.color = Color(1.0, 0.0, 0.0, 1.0)
\tbg.set_anchors_preset(Control.PRESET_FULL_RECT)
\tadd_child(bg)
\tvar layer := CanvasLayer.new()
\tlayer.layer = 100
\tadd_child(layer)
\tvar veil = load("res://scripts/ui/privacy_veil.gd").new()
\tlayer.add_child(veil)
\tveil.setup(null)
\tveil.set_active(true, false)
\tawait get_tree().process_frame
\tawait get_tree().process_frame
\tget_viewport().get_texture().get_image().save_png({str(p_red)!r})
\tbg.color = Color(0.0, 0.0, 1.0, 1.0)
\tawait get_tree().process_frame
\tawait get_tree().process_frame
\tget_viewport().get_texture().get_image().save_png({str(p_blue)!r})
\tget_tree().quit(0)
""", encoding="utf-8")
        (proj / "test.tscn").write_text('[gd_scene load_steps=2 format=3]\n[ext_resource type="Script" path="res://test.gd" id="1"]\n[node name="T" type="Control"]\nscript = ExtResource("1")\n', encoding="utf-8")
        r = subprocess.run([godot_bin, "--path", str(proj), "--position", "-3000,-3000", "--resolution", "320x240"], capture_output=True, text=True, timeout=20)
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertTrue(p_red.exists() and p_blue.exists())
        self.assertEqual(p_red.read_bytes(), p_blue.read_bytes(), "Opaque privacy veil MUST be 100% pixel-identical across red vs blue backgrounds!")

    def test_r40_counterexample1_late_task_a_via_real_step_cannot_overwrite_newer_task_b(self):
        import autonomous_studio as studio
        from unittest.mock import patch
        (self.base / "room_layout.json").write_text(json.dumps({
            "grid_size": [10, 10], "layout_version": 1, "theme": "cozy_wood",
            "items": [{"id": "computer", "name": "电脑桌", "type": "computer", "grid": [1, 2], "footprint": [1, 1], "interact_cell": [1, 3]}],
        }), encoding="utf-8")

        orig_code_handler = studio.HANDLERS["code_workspace"]

        def slow_task_a(ctx, plan):
            # While Task A is still running, Task B starts AND finishes via real studio.step()!
            res_b = studio.step(
                apply_to_room=False, data_dir=self.base, workspace_root=self.ws,
                llm_callable=lambda *_: {
                    "action": "write_scene_code", "draft_id": "task_b_model",
                    "grid": [5, 5], "code": "box(1,0,1,3,3,3,'#6EC1E4')\n",
                    "public_say": "任务B已完成",
                },
                trigger="scheduled_heartbeat",
            )
            self.assertTrue(res_b["ok"])
            # Now Task A finishes LATE!
            return orig_code_handler(ctx, plan)

        with patch.dict(studio.HANDLERS, {"code_workspace": slow_task_a}):
            studio.step(
                apply_to_room=False, data_dir=self.base, workspace_root=self.ws,
                llm_callable=lambda *_: {
                    "action": "code_workspace", "path": "late_a.py",
                    "content": "x = 1\n", "public_say": "迟到的任务A",
                },
                trigger="scheduled_heartbeat",
            )

        feed = audience_feed.load_audience_feed(self.base)
        self.assertEqual(feed["action"], "write_scene_code")
        self.assertEqual(feed["public_quote"], "任务B已完成")
        self.assertNotIn("迟到的任务A", json.dumps(feed, ensure_ascii=False))

    def test_r40_counterexample2_veil_lifecycle_invalidates_before_and_during_veil_tasks_via_real_step(self):
        import autonomous_studio as studio
        from unittest.mock import patch
        (self.base / "room_layout.json").write_text(json.dumps({
            "grid_size": [10, 10], "layout_version": 1, "theme": "cozy_wood",
            "items": [{"id": "computer", "name": "电脑桌", "type": "computer", "grid": [1, 2], "footprint": [1, 1], "interact_cell": [1, 3]}],
        }), encoding="utf-8")

        orig_code = studio.HANDLERS["code_workspace"]

        # Case A: Started DURING veil -> unveiled mid-run -> finishes -> MUST NOT write to audience_live.json!
        audience_feed.set_privacy_veil(True, data_dir=self.base)

        def unveil_mid_run(ctx, plan):
            audience_feed.set_privacy_veil(False, data_dir=self.base)
            return orig_code(ctx, plan)

        with patch.dict(studio.HANDLERS, {"code_workspace": unveil_mid_run}):
            studio.step(
                apply_to_room=False, data_dir=self.base, workspace_root=self.ws,
                llm_callable=lambda *_: {"action": "code_workspace", "path": "a.py", "content": "x = 1\n", "public_say": "遮挡中启动不应露出"},
                trigger="scheduled_heartbeat",
            )
        feed_a = audience_feed.load_audience_feed(self.base)
        self.assertEqual(feed_a["phase"], "idle")
        self.assertEqual(feed_a["public_quote"], "")
        self.assertEqual(feed_a["last_receipt"], "")

        # Case B: Started BEFORE veil -> veiled + unveiled mid-run -> finishes -> MUST be invalidated by veil_epoch!
        def toggle_veil_mid_run(ctx, plan):
            audience_feed.set_privacy_veil(True, data_dir=self.base)
            audience_feed.set_privacy_veil(False, data_dir=self.base)
            return orig_code(ctx, plan)

        with patch.dict(studio.HANDLERS, {"code_workspace": toggle_veil_mid_run}):
            studio.step(
                apply_to_room=False, data_dir=self.base, workspace_root=self.ws,
                llm_callable=lambda *_: {"action": "code_workspace", "path": "b.py", "content": "y = 2\n", "public_say": "遮挡前启动也应作废"},
                trigger="scheduled_heartbeat",
            )
        feed_b = audience_feed.load_audience_feed(self.base)
        self.assertEqual(feed_b["phase"], "idle")
        self.assertEqual(feed_b["public_quote"], "")
        self.assertEqual(feed_b["last_receipt"], "")

        # Case C: Fresh task started AFTER unveil succeeds cleanly!
        studio.step(
            apply_to_room=False, data_dir=self.base, workspace_root=self.ws,
            llm_callable=lambda *_: {"action": "code_workspace", "path": "c.py", "content": "z = 3\n", "public_say": "解除后的新任务"},
            trigger="scheduled_heartbeat",
        )
        feed_c = audience_feed.load_audience_feed(self.base)
        self.assertEqual(feed_c["public_quote"], "解除后的新任务")
        self.assertEqual(feed_c["phase"], "tool_unverified")

    def test_r40_counterexample3_string_true_fail_closed_pdf_and_phone_blocked(self):
        # String "true" or missing key in audience_veil.json MUST fail closed!
        (self.base / "audience_veil.json").write_text(json.dumps({"privacy_veil": "true"}), encoding="utf-8")
        self.assertTrue(audience_feed.is_privacy_veil_active(self.base))
        (self.base / "audience_veil.json").write_text(json.dumps({"veil_epoch": 2}), encoding="utf-8")
        self.assertTrue(audience_feed.is_privacy_veil_active(self.base))
        # Synthetic PDF & phone number strictly blocked!
        self.assertEqual(audience_feed.sanitize_public_text("正在整理 样本报告.pdf"), "")
        self.assertEqual(audience_feed.sanitize_public_text("电话 00000000000"), "")
        self.assertEqual(audience_feed.sanitize_public_text("联系 00000000000"), "")


if __name__ == "__main__":
    unittest.main()
