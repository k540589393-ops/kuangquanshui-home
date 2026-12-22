#!/usr/bin/env python3
"""
Unit tests for Real-LLM Visitor Agency (with injected test double, isolated temp dir),
Restricted Scene-Code Sandbox (AST security + collision check), and Degraded Mode honesty.
"""

from __future__ import annotations

import sys
import tempfile
import unittest
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(PROJECT_ROOT / "brain"))

import autonomous_studio  # noqa: E402
import canvas_studio  # noqa: E402
import json  # noqa: E402
import mac_workspace  # noqa: E402
import room_sandbox  # noqa: E402
import visitor_agency  # noqa: E402
import work_linker  # noqa: E402


class AgencyAndSandboxTest(unittest.TestCase):
    def test_agency_real_llm_interface_and_memory_validation(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)

            # First call: model accepts & writes a boundary memory
            def mock_accept(_sys, _user):
                return {
                    "decision": "accept",
                    "reply": "刚好空着，先画只猫吧。",
                    "thought": "先画只猫～",
                    "referenced_memories": ["nonexistent_hallucinated_id"],
                    "memory_note": "我本来想继续窗边的画，后来答应先画猫，不太喜欢被打断。",
                    "room_action": "none",
                }

            r1 = visitor_agency.submit_suggestion("画只猫", apply_to_room=False, data_dir=td_path, llm_callable=mock_accept)
            self.assertTrue(r1["ok"])
            self.assertEqual(r1["decided_by"], "kuangquanshui_llm")
            self.assertEqual(r1["decision"], "accept")
            # Anti-hallucination filter strips nonexistent memory IDs
            self.assertEqual(r1["referenced_memories"], [])
            created_id = r1["created_memory_id"]
            self.assertTrue(created_id.startswith("mem_"))

            # Second call: model references the real created memory and refuses
            def mock_refuse(_sys, user):
                mems = user["agency_memories"]
                self.assertEqual(mems[-1]["id"], created_id)
                return {
                    "decision": "refuse",
                    "reply": "刚才才答应过一次，这次想先做自己的事。",
                    "thought": "这次先做自己的事。",
                    "referenced_memories": [created_id],
                    "memory_note": "",
                    "room_action": "none",
                }

            r2 = visitor_agency.submit_suggestion("画只猫", apply_to_room=False, data_dir=td_path, llm_callable=mock_refuse)
            self.assertEqual(r2["decision"], "refuse")
            self.assertEqual(r2["referenced_memories"], [created_id])

    def test_agency_honest_degraded_mode_on_llm_failure(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)

            def broken_llm(_sys, _user):
                raise RuntimeError("LLM offline")

            r = visitor_agency.submit_suggestion("画只猫", apply_to_room=False, data_dir=td_path, llm_callable=broken_llm)
            self.assertFalse(r["ok"])
            self.assertTrue(r["degraded"])
            self.assertEqual(r["decided_by"], "system_degraded")

    def test_studio_preserves_project_when_llm_offline(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            td_path = Path(td)
            autonomous_studio.save_active_project({"id": "proj1", "stage": "coding"}, td_path)

            def broken_llm(_sys, _user):
                raise RuntimeError("offline")

            r = autonomous_studio.step(apply_to_room=False, data_dir=td_path, llm_callable=broken_llm)
            self.assertFalse(r["ok"])
            self.assertTrue(r["degraded"])
            self.assertEqual(r["decided_by"], "system_degraded")
            self.assertEqual(autonomous_studio.load_active_project(td_path)["id"], "proj1")

    def test_sandbox_blocks_unsafe_code(self) -> None:
        for bad_code in [
            "import os\nos.system('echo pwn')",
            "while True:\n    pass",
            "__import__('os')",
            "open('/etc/passwd')",
        ]:
            with self.assertRaises(ValueError):
                room_sandbox.compile_scene_code(bad_code)

    def test_sandbox_collision_detection(self) -> None:
        fake_layout = {
            "grid_size": [10, 10],
            "items": [
                {"id": "bed", "type": "bed", "grid": [1, 7], "footprint": [2, 3], "interact_cell": [3, 7]},
                {"id": "easel", "type": "easel", "grid": [8, 3], "footprint": [1, 1], "interact_cell": [7, 3]},
            ],
        }
        # Rejects footprint overlap
        self.assertFalse(room_sandbox.check_placement_collision([1, 7], [1, 1], layout=fake_layout)["ok"])
        # Rejects blocking another item's interact_cell [7, 3]
        blk = room_sandbox.check_placement_collision([7, 3], [1, 2], layout=fake_layout)
        self.assertFalse(blk["ok"])
        self.assertIn("easel", blk["error"])
        # Accepts clean open cell and returns exterior BFS-reachable interact_cell
        good = room_sandbox.check_placement_collision([5, 5], [1, 2], layout=fake_layout)
        self.assertTrue(good["ok"])
        ic = good["interact_cell"]
        self.assertNotIn(tuple(ic), {(5, 5), (5, 6)})

    def test_work_linker_generic_progress_and_undo_rollback(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "works").mkdir(parents=True)
            (base / "wishes.json").write_text(json.dumps({
                "wishes": [{
                    "id": "w1",
                    "title": "翻旧日记给窗边小猫画一张等待图",
                    "reason": "日记里的等待",
                    "progress": 0.0,
                    "status": "active",
                }]
            }, ensure_ascii=False), encoding="utf-8")
            (base / "room_layout.json").write_text(json.dumps({
                "items": [{"id": "cat_art", "grid": [8, 5], "footprint": [1, 2]}]
            }), encoding="utf-8")
            (base / "works" / "completed_projects.jsonl").write_text(json.dumps({
                "id": "cat_art",
                "wish_id": "w1",
                "name": "窗边等待猫体素画",
                "proposal": "把旧日记里的等待画成窗边小猫图",
                "stage": "completed",
                "verdict": "keep",
                "wish_completed": False,
                "finished_at": "2026-12-17T14:30:00",
            }, ensure_ascii=False) + "\n", encoding="utf-8")

            # Reconcile once -> partial major progress (0.75, stays active because wish_completed=False)
            r1 = work_linker.reconcile_wishes_with_works(base)
            self.assertEqual(r1["updated_wishes"], ["w1"])
            w1 = json.loads((base / "wishes.json").read_text("utf-8"))["wishes"][0]
            self.assertEqual(w1["progress"], 0.75)
            self.assertEqual(w1["status"], "active")
            self.assertIn("cat_art", w1["linked_works"])

            # Reconcile again -> idempotent (no duplicate change!)
            r2 = work_linker.reconcile_wishes_with_works(base)
            self.assertEqual(r2["updated_wishes"], [])

            # If item is undone/removed from room_layout.json -> progress rolls back honestly to 0.0!
            (base / "room_layout.json").write_text(json.dumps({"items": []}), encoding="utf-8")
            r3 = work_linker.reconcile_wishes_with_works(base)
            self.assertEqual(r3["updated_wishes"], ["w1"])
            w1_after = json.loads((base / "wishes.json").read_text("utf-8"))["wishes"][0]
            self.assertEqual(w1_after["progress"], 0.0)

    def test_true_silence_never_converts_to_defer(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)

            def mock_silent_ignore(_sys, _user):
                return {
                    "speak_decision": "silent",
                    "action_decision": "ignore",
                    "reply": "不应该被保留的兜底文字",
                    "thought": "不应该弹气泡",
                    "inner_note": "此刻不想说话，继续看书。",
                    "referenced_memories": [],
                    "memory_note": "",
                    "room_action": "none",
                }

            r = visitor_agency.submit_suggestion("画只猫", apply_to_room=False, data_dir=base, llm_callable=mock_silent_ignore)
            self.assertTrue(r["ok"])
            self.assertEqual(r["speak_decision"], "silent")
            self.assertEqual(r["action_decision"], "ignore")
            self.assertEqual(r["reply"], "")
            self.assertEqual(r["thought"], "")

            # Also verify legacy {"decision": "silent"} does NOT convert to defer!
            def mock_legacy_silent(_sys, _user):
                return {"decision": "silent"}

            r2 = visitor_agency.submit_suggestion("画只猫", apply_to_room=False, data_dir=base, llm_callable=mock_legacy_silent)
            self.assertEqual(r2["speak_decision"], "silent")
            self.assertEqual(r2["action_decision"], "ignore")
            self.assertEqual(r2["reply"], "")

    def test_canvas_studio_strokes_erase_and_resumability(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            canvas_studio.create_canvas("art_test", "测试画作", data_dir=base, sync_room=False)
            r1 = canvas_studio.apply_strokes(
                "art_test",
                [
                    {"op": "dot", "x": 1, "y": 1, "color": "#4AA3D6"},
                    {"op": "dot", "x": 2, "y": 2, "color": "#F5C45E"},
                ],
                data_dir=base,
                sync_room=False,
            )
            self.assertEqual(r1["stroke_count"], 2)
            self.assertEqual(r1["next_stroke_index"], 3)
            canvas_studio.set_canvas_status("art_test", "paused", data_dir=base, sync_room=False)

            # Resume with erase + dot -> stroke indices continue monotonically 3, 4 -> next=5
            r2 = canvas_studio.apply_strokes(
                "art_test",
                [
                    {"op": "erase", "x": 1, "y": 1},
                    {"op": "dot", "x": 3, "y": 3, "color": "#F0A37E"},
                ],
                data_dir=base,
                sync_room=False,
            )
            self.assertEqual(r2["stroke_count"], 4)
            self.assertEqual(r2["next_stroke_index"], 5)
            snap = canvas_studio.read_canvas("art_test", data_dir=base)
            self.assertEqual(snap["pixels"][1][1], "")
            self.assertEqual(snap["pixels"][3][3], "#F0A37E")

    def test_do_nothing_never_moves_and_http_failure_never_fakes_ok(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "room_layout.json").write_text(json.dumps({
                "grid_size": [10, 10],
                "theme": "cozy_wood",
                "items": [{"id": "bookshelf", "type": "bookshelf", "grid": [5, 1], "footprint": [2, 1]}],
            }), encoding="utf-8")
            calls = []

            def spy_http(method, path, payload):
                calls.append((method, path, payload))
                if path == "/state":
                    return {"ok": True, "room_layout": json.loads((base / "room_layout.json").read_text())}
                if path == "/hold_decision":
                    return {"ok": True, "mode": payload.get("mode", "do_nothing")}
                raise ConnectionError("simulated bridge down")

            # 1. do_nothing must NOT call /use_furniture and must return ok=True, no_op_respected
            r_noop = autonomous_studio.step(
                apply_to_room=True,
                data_dir=base,
                llm_callable=lambda _s, _u: {"action": "do_nothing", "thought": ""},
                http_callable=spy_http,
                trigger="unit_test",
            )
            self.assertTrue(r_noop["ok"])
            self.assertEqual(r_noop["execution_status"], "no_op_respected")
            self.assertFalse(any(p == "/use_furniture" for _, p, _ in calls))

            # 2. Unknown action must return ok=False (never default to window!)
            r_unk = autonomous_studio.step(
                apply_to_room=True,
                data_dir=base,
                llm_callable=lambda _s, _u: {"action": "fly_to_moon"},
                http_callable=spy_http,
                trigger="unit_test",
            )
            self.assertFalse(r_unk["ok"])
            self.assertEqual(r_unk["execution_status"], "rejected_unknown_action")

            # 3. HTTP failure on daily_activity must return ok=False, execution_status=failed
            r_fail = autonomous_studio.step(
                apply_to_room=True,
                data_dir=base,
                llm_callable=lambda _s, _u: {"action": "daily_activity", "item_id": "bookshelf", "thought": "看书"},
                http_callable=spy_http,
                trigger="unit_test",
            )
            self.assertFalse(r_fail["ok"])
            self.assertEqual(r_fail["execution_status"], "failed")

    def test_isolated_code_error_never_leaks_to_production_and_respects_retry_cap(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            (base / "room_layout.json").write_text(json.dumps({
                "grid_size": [10, 10],
                "theme": "cozy_wood",
                "items": [],
            }), encoding="utf-8")
            autonomous_studio.save_active_project({
                "id": "isolated_draft_xyz",
                "name": "测试草稿",
                "proposal": "测试隔离",
                "grid": [3, 4],
                "footprint": [1, 1],
                "stage": "proposed",
                "retry_count": 0,
            }, base)

            bad_code = "box(0,0,0,5,1,5,'#A47551',false)"
            r1 = autonomous_studio.step(
                apply_to_room=False,
                data_dir=base,
                llm_callable=lambda _s, _u: {"action": "write_scene_code", "grid": [3, 4], "code": bad_code},
                trigger="unit_test",
            )
            self.assertFalse(r1["ok"])
            self.assertEqual(r1["execution_status"], "code_error")
            self.assertIn("NameError", r1["outcome"]["error_detail"]["error_type"])
            # Must stay inside temp base, NEVER leak into production data/works/room_scripts!
            scripts = Path("works/room_scripts")
            draft = scripts / "drafts" / "isolated_draft_xyz.py"
            self.assertIn(bad_code, (base / draft).read_text())
            self.assertFalse((base / scripts / draft.name).exists())
            self.assertFalse(list((PROJECT_ROOT / "data" / scripts).rglob(draft.name)))

    def test_mac_workspace_security_jail_and_versioning(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            mac_workspace.ensure_workspace(root)
            # Path traversal & sensitive filenames blocked
            with self.assertRaises(ValueError):
                mac_workspace.workspace_read("../../etc/passwd", root=root)
            with self.assertRaises(ValueError):
                mac_workspace.workspace_write(".env", "SECRET=1", root=root)
            # Private/local URLs blocked
            bad_url = mac_workspace.web_read("http://127.0.0.1:17890/state", root=root)
            self.assertFalse(bad_url["ok"])
            bad_lan = mac_workspace.web_read("http://192.168.0.1:8000/memories", root=root)
            self.assertFalse(bad_lan["ok"])
            # Write + overwrite creates version backup, and subprocess env is stripped
            w1 = mac_workspace.workspace_write("check_env.py", "import os\nprint(os.environ.get('OPENAI_API_KEY', 'STRIPPED'))\n", root=root)
            self.assertTrue(w1["ok"])
            w2 = mac_workspace.workspace_write("check_env.py", "import os\nprint(os.environ.get('KQS_LLM_API_KEY', 'STRIPPED'))\n", root=root)
            self.assertTrue(w2["backup"])
            run = mac_workspace.workspace_run(["python3", "check_env.py"], root=root)
            self.assertTrue(run["ok"])
            self.assertEqual(run["stdout"].strip(), "STRIPPED")
            self.assertEqual(run.get("sandbox"), "macos_seatbelt_enforced")

    def test_counterexample1_code_workspace_without_run_is_not_passed(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ws_root = base / "kqs_ws"
            mac_workspace.ensure_workspace(ws_root)
            (base / "room_layout.json").write_text(json.dumps({
                "grid_size": [10, 10], "theme": "cozy_wood", "items": [],
            }), encoding="utf-8")
            old_ws = autonomous_studio.mac_workspace.DEFAULT_WORKSPACE_ROOT
            autonomous_studio.mac_workspace.DEFAULT_WORKSPACE_ROOT = ws_root
            try:
                res = autonomous_studio.step(
                    apply_to_room=False,
                    data_dir=base,
                    llm_callable=lambda _s, _u: {
                        "action": "code_workspace",
                        "path": "draft_helper.py",
                        "content": "def helper():\n    return 42\n",
                        "goal_id": "g_ce1",
                        "thought": "先写一个未运行的草稿",
                    },
                    trigger="unit_test_ce1",
                )
            finally:
                autonomous_studio.mac_workspace.DEFAULT_WORKSPACE_ROOT = old_ws

            self.assertTrue(res["ok"])
            self.assertEqual(res["execution_status"], "written_untested")
            self.assertFalse(res["outcome"]["tested"])
            self.assertFalse(res["outcome"]["test_passed"])
            journal_path = base / "learning_journal.jsonl"
            entries = [json.loads(line) for line in journal_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertTrue(entries)
            self.assertEqual(entries[-1]["result"], "written_untested")
            self.assertNotEqual(entries[-1]["result"], "passed")

    def test_counterexample2_tool_save_without_verify_and_irrelevant_cmd(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ws_root = base / "mac_ws"
            mac_workspace.ensure_workspace(ws_root)
            (base / "room_layout.json").write_text(json.dumps({
                "grid_size": [10, 10], "theme": "cozy_wood", "items": [],
            }), encoding="utf-8")
            mac_workspace.workspace_write("my_tool.py", "def add(a, b):\n    return a + b\n", root=ws_root)

            # 1) Direct tool_save with no verified_cmd -> must save as unverified draft
            draft = mac_workspace.tool_save("my_tool", "加法工具", "my_tool.py", "加法草稿", verified_cmd=None, root=ws_root)
            self.assertTrue(draft["ok"])
            self.assertFalse(draft["verified"])
            self.assertEqual(draft["status"], "draft_unverified")

            # 2) Irrelevant verify command -> must reject!
            irrel = mac_workspace.tool_save("my_tool", "加法工具", "my_tool.py", "假验证", verified_cmd=["python3", "-c", "print(1)"], root=ws_root)
            self.assertFalse(irrel["ok"])
            self.assertFalse(irrel["verified"])
            self.assertEqual(irrel["status"], "direct_verification_required")

            # 3) Via autonomous_studio.step save_reusable_tool without verify_argv -> never "solved"
            res = autonomous_studio.step(
                apply_to_room=False,
                data_dir=base,
                llm_callable=lambda _s, _u: {
                    "action": "save_reusable_tool",
                    "tool_id": "my_tool_studio",
                    "name": "未验证工具",
                    "src_path": "my_tool.py",
                    "description": "未验证草稿",
                    "goal_id": "g_ce2",
                },
                trigger="unit_test_ce2",
            )

            self.assertTrue(res["ok"])
            self.assertEqual(res["execution_status"], "draft_saved_unverified")
            self.assertFalse(res["outcome"]["verified"])
            journal_path = base / "learning_journal.jsonl"
            entries = [json.loads(line) for line in journal_path.read_text(encoding="utf-8").splitlines() if line.strip()]
            self.assertEqual(entries[-1]["result"], "draft_unverified")
            self.assertNotEqual(entries[-1]["result"], "solved")

            # 4) Relevant verify command that executes the script -> verified=True + source_sha256
            mac_workspace.workspace_write("my_tool.py", "def add(a, b):\n    return a + b\nif __name__ == '__main__':\n    assert add(2, 3) == 5\n    print('OK')\n", root=ws_root)
            verified = mac_workspace.tool_save("my_tool", "加法工具", "my_tool.py", "已验证加法工具", verified_cmd=["python3", "my_tool.py"], root=ws_root)
            self.assertTrue(verified["ok"])
            self.assertTrue(verified["verified"])
            self.assertEqual(verified["status"], "verified")
            self.assertTrue(verified["tool"]["source_sha256"])

    def test_seatbelt_os_isolation_blocks_outside_files_and_network(self) -> None:
        import http.server
        import threading

        class _SilentHandler(http.server.BaseHTTPRequestHandler):
            def do_GET(self):
                self.send_response(200)
                self.end_headers()
                self.wfile.write(b"LEAKED")
            def log_message(self, format, *args):
                return

        srv = http.server.HTTPServer(("127.0.0.1", 0), _SilentHandler)
        port = srv.server_address[1]
        t = threading.Thread(target=srv.serve_forever, daemon=True)
        t.start()

        scratch_parent = PROJECT_ROOT.parent / "backups"
        scratch_parent.mkdir(parents=True, exist_ok=True)
        canary = scratch_parent / "seatbelt_test_canary_nonsensitive.txt"
        outside_write = scratch_parent / "seatbelt_test_outside_write.txt"
        canary.write_text("CANARY_DATA_NOT_SECRET", encoding="utf-8")
        try:
            with tempfile.TemporaryDirectory(dir=str(scratch_parent)) as td:
                root = Path(td)
                mac_workspace.ensure_workspace(root)
                probe_code = (
                    "import socket, pathlib\n"
                    f"canary = pathlib.Path({str(canary)!r})\n"
                    f"out_w = pathlib.Path({str(outside_write)!r})\n"
                    "res = {}\n"
                    "try:\n"
                    "    canary.read_text()\n"
                    "    res['read_outside'] = 'ALLOWED'\n"
                    "except Exception as e:\n"
                    "    res['read_outside'] = type(e).__name__\n"
                    "try:\n"
                    "    out_w.write_text('x')\n"
                    "    res['write_outside'] = 'ALLOWED'\n"
                    "except Exception as e:\n"
                    "    res['write_outside'] = type(e).__name__\n"
                    "try:\n"
                    f"    s = socket.create_connection(('127.0.0.1', {port}), timeout=1.0)\n"
                    "    s.close()\n"
                    "    res['net_local'] = 'ALLOWED'\n"
                    "except Exception as e:\n"
                    "    res['net_local'] = type(e).__name__\n"
                    "import json; print(json.dumps(res))\n"
                )
                mac_workspace.workspace_write("probe.py", probe_code, root=root)
                run = mac_workspace.workspace_run(["python3", "probe.py"], root=root)
                self.assertTrue(run["ok"], run)
                self.assertEqual(run["sandbox"], "macos_seatbelt_enforced")
                results = json.loads(run["stdout"].strip())
                self.assertNotEqual(results["read_outside"], "ALLOWED")
                self.assertNotEqual(results["write_outside"], "ALLOWED")
                self.assertNotEqual(results["net_local"], "ALLOWED")
                self.assertFalse(outside_write.exists())
        finally:
            srv.shutdown()
            srv.server_close()
            if canary.exists():
                canary.unlink()
            if outside_write.exists():
                outside_write.unlink()

    def test_move_furniture_version_lock_and_workspace_to_room(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ws_root = base / "mac_ws"
            mac_workspace.ensure_workspace(ws_root)
            (base / "room_layout.json").write_text(json.dumps({
                "grid_size": [10, 10],
                "layout_version": 3,
                "theme": "cozy_wood",
                "items": [
                    {"id": "chair_a", "name": "小木椅", "type": "stool", "grid": [2, 2], "footprint": [1, 1], "interact_grid": [2, 3]},
                    {"id": "locked_desk", "name": "锁定的书桌", "type": "computer", "grid": [5, 5], "footprint": [1, 1], "interact_grid": [5, 6], "locked": True},
                ],
            }), encoding="utf-8")

            # 1) Version mismatch rejected
            r_ver = room_sandbox.move_item_validated("chair_a", [3, 2], expected_version=2, data_dir=base)
            self.assertFalse(r_ver["ok"])
            self.assertEqual(r_ver["conflict"], "version_mismatch")

            # 2) Locked item rejected
            r_lock = room_sandbox.move_item_validated("locked_desk", [6, 5], expected_version=3, data_dir=base)
            self.assertFalse(r_lock["ok"])
            self.assertEqual(r_lock["conflict"], "item_locked")

            # 3) Valid move increments layout_version and updates grid
            r_ok = room_sandbox.move_item_validated("chair_a", [3, 2], expected_version=3, data_dir=base)
            self.assertTrue(r_ok["ok"], r_ok)
            self.assertEqual(r_ok["layout_version"], 4)
            layout = json.loads((base / "room_layout.json").read_text(encoding="utf-8"))
            self.assertEqual(layout["layout_version"], 4)
            chair = [it for it in layout["items"] if it["id"] == "chair_a"][0]
            self.assertEqual(chair["grid"], [3, 2])

            # 4) workspace_to_room runs Seatbelt script -> controlled room_sandbox install -> undo
            gen_script = (
                "import json\n"
                "code = \"box(0, 0, 0, 4, 2, 4, '#6EC1E4')\\nbox(1, 2, 1, 2, 3, 2, '#FFE082', True)\\n\"\n"
                "print(json.dumps({'scene_code': code}))\n"
            )
            mac_workspace.workspace_write("gen_lamp.py", gen_script, root=ws_root)
            r_w2r = autonomous_studio.step(
                apply_to_room=True,
                data_dir=base,
                llm_callable=lambda _s, _u: {
                    "action": "workspace_to_room",
                    "script_argv": ["python3", "gen_lamp.py"],
                    "id": "crystal_mini_lamp",
                    "name": "自制水晶小灯",
                    "grid": [7, 2],
                    "footprint": [1, 1],
                    "goal_id": "g_w2r",
                },
                http_callable=lambda m, p, b=None: {"ok": True},
                trigger="unit_test_w2r",
            )

            self.assertTrue(r_w2r["ok"], r_w2r)
            self.assertEqual(r_w2r["execution_status"], "preview_verified")
            selected = r_w2r["outcome"]["preview"]
            saved = autonomous_studio.step(apply_to_room=False, data_dir=base,
                llm_callable=lambda *_: dict(action="deploy_preview", preview_id=selected["preview_id"],
                                              expected_sha256=selected["source_sha256"]))
            self.assertEqual(saved["execution_status"], "deployed_disk_only")
            layout_after = json.loads((base / "room_layout.json").read_text(encoding="utf-8"))
            self.assertTrue(any(it["id"] == "crystal_mini_lamp" for it in layout_after["items"]))
            # Undo removes the installed item cleanly
            u_res = room_sandbox.undo_last_change(data_dir=base, sync_room=False)
            self.assertTrue(u_res["ok"], u_res)
            layout_undone = json.loads((base / "room_layout.json").read_text(encoding="utf-8"))
            self.assertFalse(any(it["id"] == "crystal_mini_lamp" for it in layout_undone["items"]))

    def test_composable_voxel_dsl_tool_reuse_and_stale_drift(self) -> None:
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            ws_root = base / "mac_ws"
            mac_workspace.ensure_workspace(ws_root)
            (base / "room_layout.json").write_text(json.dumps({
                "grid_size": [10, 10],
                "layout_version": 5,
                "theme": "cozy_wood",
                "items": [
                    {"id": "locked_desk", "name": "锁定书桌", "type": "computer", "grid": [1, 2], "footprint": [1, 1], "interact_cell": [1, 3], "locked": True},
                ],
            }), encoding="utf-8")

            # 1) Composable voxel primitives: hollow_box + cylinder + sphere + line + mirror + rotate_y + recolor + translate
            dsl_code = (
                "hollow_box(4, 0, 4, 8, 3, 8, '#8B5A2B')\n"
                "cylinder(6, 4, 6, 2, 4, '#6EC1E4', False, True)\n"
                "sphere(6, 9, 6, 2, '#FFE082', True, False)\n"
                "line(4, 0, 4, 6, 4, 6, '#333333')\n"
                "mirror('x', 6)\n"
                "rotate_y(1, 6, 6)\n"
                "recolor('#333333', '#555555')\n"
                "translate(1, 0, 0)\n"
            )
            voxels = room_sandbox.compile_scene_code(dsl_code)
            self.assertGreater(len(voxels), 20)
            self.assertLessEqual(len(voxels), room_sandbox.MAX_VOXELS)
            colors = {v[3] for v in voxels}
            self.assertIn("#555555", colors)
            self.assertNotIn("#333333", colors)
            self.assertIn("#FFE082", colors)

            # 2) Locked item overwrite & version mismatch rejected
            r_ver = room_sandbox.build_and_install_from_code(
                "new_obj", "测试物件", [5, 5], dsl_code, expected_version=4, data_dir=base, sync_room=False
            )
            self.assertFalse(r_ver["ok"])
            self.assertEqual(r_ver["conflict"], "version_mismatch")

            r_lock = room_sandbox.build_and_install_from_code(
                "locked_desk", "覆盖锁定", [1, 2], dsl_code, expected_version=5, data_dir=base, sync_room=False
            )
            self.assertFalse(r_lock["ok"])
            self.assertEqual(r_lock["conflict"], "item_locked")

            # 3) Verified tool saved to tools/palette_lib.py, then reused from tools/ (no workspace shadow!)
            mac_workspace.workspace_write(
                "palette_src.py",
                "def lamp_colors():\n    return ('#6EC1E4', '#FFE082')\nif __name__ == '__main__':\n    assert len(lamp_colors()) == 2\n    print('OK')\n",
                root=ws_root,
            )
            saved = mac_workspace.tool_save(
                "palette_lib", "灯具配色工具", "palette_src.py", "返回灯体与发光配色",
                verified_cmd=["python3", "palette_src.py"], root=ws_root
            )
            self.assertTrue(saved["ok"] and saved["verified"])

            # Cross-script reuse: gen_lantern.py imports palette_lib from tools/ and uses cylinder + sphere
            mac_workspace.workspace_write(
                "gen_lantern.py",
                "import json\nimport palette_lib\nbody, glow = palette_lib.lamp_colors()\n"
                "code = f\"cylinder(6,0,6,2,4,'{body}')\\nsphere(6,6,6,2,'{glow}',True)\\n\"\n"
                "print(json.dumps({'scene_code': code}))\n",
                root=ws_root,
            )
            # Preview first, then install via workspace_to_room
            r_prev = autonomous_studio.step(
                apply_to_room=True,
                data_dir=base,
                llm_callable=lambda _s, _u: {
                    "action": "workspace_to_room",
                    "script_argv": ["python3", "gen_lantern.py"],
                    "id": "lantern_reused",
                    "name": "🏮 工具复用提灯",
                    "grid": [6, 5],
                    "footprint": [1, 1],
                    "rotation": 90,
                    "preview_only": True,
                    "goal_id": "g_reuse",
                },
                http_callable=lambda m, p, b=None: {"ok": True},
                trigger="unit_test_reuse_prev",
            )
            self.assertTrue(r_prev["ok"], r_prev)
            self.assertEqual(r_prev["execution_status"], "preview_verified")
            self.assertTrue(r_prev["outcome"]["reused_tools"])
            self.assertEqual(r_prev["outcome"]["reused_tools"][0]["id"], "palette_lib")
            self.assertFalse(r_prev["outcome"]["reused_tools"][0]["workspace_shadow_exists"])

            selected = r_prev["outcome"]["preview"]
            r_inst = autonomous_studio.step(apply_to_room=False, data_dir=base,
                llm_callable=lambda *_: dict(action="deploy_preview", preview_id=selected["preview_id"],
                                              expected_sha256=selected["source_sha256"]))
            self.assertTrue(r_inst["ok"], r_inst)
            self.assertEqual(r_inst["execution_status"], "deployed_disk_only")
            install = r_inst["outcome"]["deploy"]["install"]
            receipt = install["live_readback"]
            self.assertTrue(receipt["isolated"] and receipt["disk_verified"])
            self.assertTrue(receipt["skipped"])
            self.assertFalse(receipt["verified"])
            self.assertEqual(install["rotation"], 90)
            self.assertEqual(install["layout_version"], 6)

            # 4) Modifying workspace source triggers stale_since_verify=True
            mac_workspace.workspace_write("palette_src.py", "def lamp_colors():\n    return ('#111111', '#222222')\n", root=ws_root)
            ws_info = mac_workspace.workspace_list(ws_root)
            pal = [t for t in ws_info["tools"] if t["id"] == "palette_lib"][0]
            self.assertTrue(pal["stale_since_verify"])
            self.assertEqual(pal["import_name"], "palette_lib")


if __name__ == "__main__":
    unittest.main()
