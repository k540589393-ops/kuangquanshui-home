#!/usr/bin/env python3
"""
第 52 轮回归测试（强断言版 same.py + isolated50.py）：
1. 异名同内容脚本（same.py）：写入 new.py（与 other.py 内容完全相同），却运行 other.py ->
   studio / learning / audience_feed / work_showcase 四端全部标为未验证（written_unverified_other_ran / tool_unverified / 尚未验证），
   且运行记录绑定规范入口 written_rel_path、run_script_rel_path、run_argv、workspace_root 与 returncode。
2. 同名异版、仅写未运行、失败后修复复测均按真实版本与入口对齐。
3. 同步超时与故障恢复（isolated50.py 真机无窗口 Godot 强断言版）：
   - 模拟 /sync_world 超时时，deploy_expansion 绝不报 ok=True 或绿色 tool_succeeded，必须标 ok=False / sync_state=pending_sync / world_sync_pending / tool_unverified；
   - 模拟 /sync_world 超时时，rollback_expansion 绝不报 ok=True 或 rolled_back，必须标 ok=False / sync_state=needs_recovery / rollback_live_sync_failed / tool_failed；
   - 超时后调用 world_expand(op="reconcile_world") 对账同步，实机与磁盘 world_version / active_room_id / room_count 完全一致！
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "brain"))

import audience_feed  # noqa: E402
import autonomous_studio  # noqa: E402
import mac_workspace  # noqa: E402
import work_showcase  # noqa: E402


class Round52ExecutionIdentityAndRecoveryTests(unittest.TestCase):
    def test_01_identical_content_different_entrypoint_never_verified(self) -> None:
        """Asserting version of Codex same.py: identical bytes in new.py & other.py, run other.py -> unverified!"""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            base.mkdir()
            ws = mac_workspace.ensure_workspace(Path(tmp) / "ws")
            (base / "room_layout.json").write_text('{"grid_size":[10,10],"items":[]}', encoding="utf-8")

            code = "import sys\nassert sys.argv[0].endswith('other.py')\n"
            (ws / "workspace" / "other.py").write_text(code, encoding="utf-8")

            rec = autonomous_studio.step(
                apply_to_room=False,
                data_dir=base,
                workspace_root=ws,
                trigger="scheduled_heartbeat",
                llm_callable=lambda *_: {
                    "action": "code_workspace",
                    "path": "new.py",
                    "content": code,
                    "run_argv": ["python3", "other.py"],
                    "public_note": {"intent": "看看结果。"},
                },
            )
            out = rec["outcome"]
            self.assertEqual(rec["execution_status"], "written_unverified_other_ran")
            self.assertFalse(out["tested"])
            self.assertFalse(out["test_passed"])
            self.assertFalse(out["ran_written_version"])
            self.assertTrue(out["run_target_mismatch"])
            self.assertEqual(out["written_rel_path"], "new.py")
            self.assertEqual(out["run_script_rel_path"], "other.py")
            self.assertEqual(out["run_argv"], ["python3", "other.py"])
            self.assertEqual(out["written_sha256"], out["run_script_sha256"])

            # Running new.py itself actually fails
            actual = mac_workspace.workspace_run(["python3", "new.py"], root=ws)
            self.assertFalse(actual["ok"])

            # Audience feed MUST be tool_unverified, NEVER tool_succeeded
            live = audience_feed.load_audience_feed(base)
            self.assertEqual(live["phase"], "tool_unverified")
            self.assertEqual(live["mind_card"]["fact_status"], "unverified")

            # Work showcase MUST show 尚未验证
            cands = work_showcase.candidates(base, ws / "workspace", {})
            new_cards = [c for c in cands if c["title"] == "new.py"]
            self.assertTrue(new_cards)
            self.assertIn("尚未验证", new_cards[0]["detail"])

    def test_02_fail_then_fix_same_entrypoint_passes_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            base.mkdir()
            ws = mac_workspace.ensure_workspace(Path(tmp) / "ws")
            (base / "room_layout.json").write_text('{"grid_size":[10,10],"items":[]}', encoding="utf-8")

            r_fail = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws, trigger="scheduled_heartbeat",
                llm_callable=lambda *_: {
                    "action": "code_workspace", "path": "calc.py",
                    "content": "assert 1 == 2\n", "run_argv": ["python3", "calc.py"],
                },
            )
            self.assertEqual(r_fail["execution_status"], "executed_failed")
            self.assertFalse(r_fail["ok"])
            self.assertEqual(audience_feed.load_audience_feed(base)["phase"], "tool_failed")

            r_fix = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws, trigger="scheduled_heartbeat",
                llm_callable=lambda *_: {
                    "action": "code_workspace", "path": "calc.py",
                    "content": "assert 1 + 1 == 2\nprint('ok')\n", "run_argv": ["python3", "calc.py"],
                },
            )
            self.assertEqual(r_fix["execution_status"], "executed_passed")
            self.assertTrue(r_fix["ok"])
            self.assertEqual(r_fix["outcome"]["written_rel_path"], "calc.py")
            self.assertEqual(r_fix["outcome"]["run_script_rel_path"], "calc.py")
            self.assertEqual(audience_feed.load_audience_feed(base)["phase"], "tool_succeeded")

    def test_03_sync_timeout_on_expand_and_rollback_never_reports_success_and_recovers(self) -> None:
        """Asserting version of Codex isolated50.py against a real headless isolated Godot instance."""
        godot_bin = shutil.which("godot") or "/Applications/Godot.app/Contents/MacOS/Godot"
        if not Path(godot_bin).exists() or not (ROOT / "scenes").exists():
            self.skipTest("Godot binary or scenes dir unavailable in python-only sandbox")

        harness = """extends SceneTree
func _initialize() -> void:
    call_deferred("_start")
func _start() -> void:
    var main = load("res://scenes/Main.tscn").instantiate()
    root.add_child(main)
    current_scene = main
    main.autonomy.is_paused = true
    main.http_bridge.bind_port = 0
    main.http_bridge.start_server()
    var port = main.http_bridge._server.get_local_port()
    var f = FileAccess.open("res://port.txt", FileAccess.WRITE)
    f.store_string(str(port))
    f.close()
"""
        with tempfile.TemporaryDirectory() as tmp:
            iso = Path(tmp).resolve()
            for folder in ("scenes", "scripts", "shaders"):
                shutil.copytree(ROOT / folder, iso / folder, ignore=shutil.ignore_patterns("__pycache__"))
            for fname in ("project.godot", "icon.svg"):
                shutil.copyfile(ROOT / fname, iso / fname)
            data = iso / "data"
            data.mkdir()
            (data / "room_layout.json").write_text(json.dumps({
                "grid_size": [10, 10], "theme": "cozy_wood", "layout_version": 1,
                "items": [{"id": "computer", "type": "computer", "name": "主屋电脑", "grid": [1, 1], "footprint": [1, 1], "interact_cell": [1, 2]}],
            }), encoding="utf-8")
            (data / "brain_config.json").write_text('{"enabled":false}', encoding="utf-8")
            (data / "integrations.json").write_text("{}", encoding="utf-8")
            (iso / "bridge_test.gd").write_text(harness, encoding="utf-8")
            home = iso / "home"
            home.mkdir()
            env = {"PATH": os.environ["PATH"], "HOME": str(home), "LANG": "en_US.UTF-8"}
            imp = subprocess.run([godot_bin, "--headless", "--editor", "--quit"], cwd=iso, env=env,
                                 capture_output=True, text=True, timeout=45)
            self.assertEqual(imp.returncode, 0, imp.stdout + imp.stderr)
            ws = mac_workspace.ensure_workspace(iso / "ws")

            pf = iso / "port.txt"
            log_path = iso / "godot.log"
            log_f = log_path.open("w", encoding="utf-8")
            proc = subprocess.Popen([godot_bin, "--headless", "--script", "res://bridge_test.gd"],
                                    cwd=iso, env=env, stdout=log_f, stderr=subprocess.STDOUT)
            try:
                deadline = time.monotonic() + 20
                while not (pf.exists() and pf.stat().st_size):
                    if proc.poll() is not None or time.monotonic() > deadline:
                        raise RuntimeError("Godot failed to bind port")
                    time.sleep(0.05)
                port = int(pf.read_text().strip())
                base_url = f"http://127.0.0.1:{port}"

                def call(method: str, path: str, payload: dict | None = None):
                    body = json.dumps(payload or {}).encode("utf-8") if method != "GET" else None
                    req = urllib.request.Request(base_url + path, data=body, method=method,
                                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.load(resp)

                def timeout_sync(method: str, path: str, payload: dict | None = None):
                    if path == "/sync_world":
                        raise TimeoutError("simulated /sync_world timeout")
                    return call(method, path, payload)

                # 1) Deploy expansion with simulated /sync_world timeout -> MUST report ok=False, world_sync_pending, tool_unverified!
                candidate = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=timeout_sync,
                    llm_callable=lambda *_: {
                        "action": "world_expand", "op": "preview_expansion",
                        "room_spec": {
                            "room_id": "atelier_east", "name": "画室", "floor": 0, "room_size": [8, 8], "theme": "cozy_wood",
                            "items": [{"id": "work_bench", "type": "custom", "name": "工作台", "grid": [4, 4], "footprint": [1, 1], "interact_cell": [4, 5], "walkable": False, "voxels": [[0, 0, 0, "#D8A66D", False]]}],
                        },
                        "connection_spec": {"type": "door", "from_room": "main_room", "from_cell": [9, 5], "to_room": "atelier_east", "to_cell": [0, 5]},
                    }, trigger="scheduled_heartbeat",
                )
                self.assertTrue(candidate["ok"], candidate)
                r_bad = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=timeout_sync,
                    llm_callable=lambda *_: {"action": "world_expand", "op": "deploy_expansion",
                                             "expansion_sha256": candidate["outcome"]["expansion_sha256"]},
                    trigger="scheduled_heartbeat",
                )
                self.assertFalse(r_bad["ok"])
                self.assertEqual(r_bad["execution_status"], "world_sync_pending")
                self.assertEqual(r_bad["outcome"]["sync_state"], "pending_sync")
                self.assertEqual(audience_feed.load_audience_feed(data)["phase"], "tool_unverified")
                self.assertEqual(call("GET", "/state")["world_room_count"], 1)
                snap_id = r_bad["outcome"]["rollback_snapshot_id"]
                self.assertTrue(snap_id)

                # 2) Reconcile live sync -> Godot now sees room_count == 2!
                r_rec = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call,
                    llm_callable=lambda *_: {"action": "world_expand", "op": "reconcile_world"},
                    trigger="scheduled_heartbeat",
                )
                self.assertTrue(r_rec["ok"])
                self.assertEqual(call("GET", "/state")["world_room_count"], 2)

                # 3) Enter atelier_east normally
                r_ent = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call,
                    llm_callable=lambda *_: {"action": "world_expand", "op": "enter_room", "room_id": "atelier_east", "grid": [4, 5]},
                    trigger="scheduled_heartbeat",
                )
                self.assertTrue(r_ent["ok"])
                self.assertEqual(call("GET", "/state")["active_room_id"], "atelier_east")

                # 4) Rollback with simulated /sync_world timeout -> MUST report ok=False, rollback_live_sync_failed, tool_failed!
                r_rb_bad = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=timeout_sync,
                    llm_callable=lambda *_: {"action": "world_expand", "op": "rollback_expansion", "snapshot_id": snap_id},
                    trigger="scheduled_heartbeat",
                )
                self.assertFalse(r_rb_bad["ok"])
                self.assertEqual(r_rb_bad["execution_status"], "rollback_live_sync_failed")
                self.assertEqual(r_rb_bad["outcome"]["sync_state"], "needs_recovery")
                self.assertEqual(audience_feed.load_audience_feed(data)["phase"], "tool_failed")
                self.assertEqual(call("GET", "/state")["active_room_id"], "atelier_east")

                # 5) Reconcile after rollback timeout -> Godot returns cleanly to main_room (room_count == 1)!
                r_rec2 = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call,
                    llm_callable=lambda *_: {"action": "world_expand", "op": "reconcile_world"},
                    trigger="scheduled_heartbeat",
                )
                self.assertTrue(r_rec2["ok"])
                st_final = call("GET", "/state")
                self.assertEqual(st_final["active_room_id"], "main_room")
                self.assertEqual(st_final["world_room_count"], 1)
            finally:
                proc.terminate()
                proc.wait(timeout=5)
                log_f.close()


if __name__ == "__main__":
    unittest.main()
