#!/usr/bin/env python3
"""
第 54 轮全链路联调测试：
自主立项 → 编写并验证复用工具 → 跨脚本复用工具造物入房 → 扩建二楼阁楼（楼梯连接）→
跨层切换（显式标注 validated_route_room_switch）→ 在二楼对真实物件发起交互（区分 in_transit 与 arrived）→
重启持久化验证 → 原子回滚恢复 → 面板隐私零泄漏检查。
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
import dialogue_projects  # noqa: E402
import funnel_report  # noqa: E402
import mac_workspace  # noqa: E402


class Round54FullCreationPipelineTests(unittest.TestCase):
    def test_01_tool_reuse_to_room_and_project_link_privacy_safe(self) -> None:
        """Python-only end-to-end: project -> save verified tool -> reuse tool in workspace_to_room -> verify privacy."""
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            base.mkdir()
            ws = mac_workspace.ensure_workspace(Path(tmp) / "ws")
            (base / "room_layout.json").write_text(json.dumps({
                "grid_size": [10, 10], "theme": "cozy_wood", "layout_version": 1,
                "items": [{"id": "computer", "type": "computer", "name": "电脑", "grid": [1, 1], "footprint": [1, 1], "interact_cell": [1, 2]}],
            }), encoding="utf-8")

            # 1. Explicit project
            r_p = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws, trigger="scheduled_heartbeat",
                llm_callable=lambda *_: {
                    "action": "update_long_project",
                    "project": {"project_id": "sky_loft_proj", "title": "星空阁楼", "origin": "self_wish"},
                },
            )
            self.assertTrue(r_p["ok"])

            # 2. Write helper module & save as verified reusable tool
            helper_src = "def make_lamp_code():\n    return \"box(0,0,0,3,3,3,'#6EC1E4')\\nvoxel(1,3,1,'#FFE082',True)\"\nif __name__ == '__main__':\n    assert 'box(' in make_lamp_code()\n    print('helper_ok')\n"
            mac_workspace.workspace_write("workspace/lamp_helper.py", helper_src, root=ws)
            r_tool = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws, trigger="scheduled_heartbeat",
                llm_callable=lambda *_: {
                    "action": "save_reusable_tool",
                    "project_id": "sky_loft_proj",
                    "tool_id": "lamp_helper",
                    "name": "星灯几何工具",
                    "src_path": "workspace/lamp_helper.py",
                    "description": "生成星灯体素代码",
                    "verify_argv": ["python3", "lamp_helper.py"],
                },
            )
            self.assertTrue(r_tool["ok"], r_tool)
            self.assertEqual(r_tool["execution_status"], "tool_verified_saved")

            # 3. Write generator script importing lamp_helper -> workspace_to_room installs into room
            gen_src = "import json, lamp_helper\nprint(json.dumps({'scene_code': lamp_helper.make_lamp_code()}))\n"
            mac_workspace.workspace_write("workspace/build_star_lantern.py", gen_src, root=ws)
            r_w2r = autonomous_studio.step(
                apply_to_room=False, data_dir=base, workspace_root=ws, trigger="scheduled_heartbeat",
                llm_callable=lambda *_: {
                    "action": "workspace_to_room",
                    "project_id": "sky_loft_proj",
                    "id": "star_lantern",
                    "name": "星光灯",
                    "grid": [5, 5],
                    "footprint": [1, 1],
                    "script_argv": ["python3", "build_star_lantern.py"],
                    "preview_only": False,
                    "thought": "PRIVATE_LEAK_PROBE_INTERNAL_ONLY /Users/secret/key.pem",
                    "public_note": {"intent": "我用刚做好的小工具造了一盏星光灯。"},
                },
            )
            self.assertTrue(r_w2r["ok"], r_w2r)
            self.assertTrue(r_w2r["outcome"]["reused_tools"])
            self.assertEqual(r_w2r["outcome"]["reused_tools"][0]["id"], "lamp_helper")

            # Verify audience_live.json NEVER leaks internal thought or private paths
            live_txt = (base / "audience_live.json").read_text(encoding="utf-8")
            self.assertNotIn("PRIVATE_LEAK_PROBE", live_txt)
            self.assertNotIn("/Users/secret", live_txt)
            self.assertIn("星光灯", live_txt)

            selected = r_w2r["outcome"]["preview"]
            self.assertEqual(r_w2r["execution_status"], "preview_verified")
            deployed = autonomous_studio.step(apply_to_room=False, data_dir=base, workspace_root=ws,
                llm_callable=lambda *_: dict(action="deploy_preview", project_id="sky_loft_proj",
                    preview_id=selected["preview_id"], expected_sha256=selected["source_sha256"]))
            self.assertEqual(deployed["execution_status"], "deployed_disk_only")
            # Verify project tracked both tool & room item location
            proj = dialogue_projects.load_project("sky_loft_proj", base)
            self.assertIn("lamp_helper", proj["linked_tools"])
            self.assertEqual(proj["last_verified_version"]["decision_id"], r_w2r["decision_id"])
            self.assertFalse(next(loc for loc in proj["work_locations"] if loc.get("kind") == "room_item" and loc.get("id")=="star_lantern")["live_verified"])
            self.assertTrue(any(loc.get("id") == "star_lantern" for loc in proj["work_locations"]))

    def test_02_real_godot_second_floor_stairs_use_furniture_restart_and_rollback(self) -> None:
        """Real headless Godot: expand 2nd-floor loft_f1 via stairs -> switch -> use_furniture -> restart -> rollback."""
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
                "items": [{"id": "computer", "type": "computer", "name": "电脑", "grid": [1, 1], "footprint": [1, 1], "interact_cell": [1, 2]}],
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

            def start_godot():
                pf = iso / "port.txt"
                pf.unlink(missing_ok=True)
                lf = (iso / "g.log").open("w", encoding="utf-8")
                proc = subprocess.Popen([godot_bin, "--headless", "--script", "res://bridge_test.gd"],
                                        cwd=iso, env=env, stdout=lf, stderr=subprocess.STDOUT)
                dl = time.monotonic() + 20
                while not (pf.exists() and pf.stat().st_size):
                    if proc.poll() is not None or time.monotonic() > dl:
                        proc.kill()
                        proc.wait()
                        lf.close()
                        raise RuntimeError("Godot failed to start")
                    time.sleep(0.05)
                lf.close()
                port = int(pf.read_text().strip())
                url = f"http://127.0.0.1:{port}"

                def call(method: str, path: str, payload: dict | None = None):
                    body = json.dumps(payload or {}).encode("utf-8") if method != "GET" else None
                    req = urllib.request.Request(url + path, data=body, method=method,
                                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.load(resp)

                self.assertGreater(port, 0)
                self.assertNotEqual(port, 17890)
                self.assertEqual(call("GET", "/state")["room_pid"], proc.pid)
                return proc, call

            proc1, call1 = start_godot()
            try:
                # Expand 2nd floor loft_f1 via stairs
                candidate = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call1,
                    llm_callable=lambda *_: {
                        "action": "world_expand", "op": "preview_expansion",
                        "room_spec": {
                            "room_id": "loft_f1", "name": "二楼小阁楼", "floor": 1, "room_size": [8, 8], "theme": "cozy_wood",
                            "items": [{"id": "star_table", "type": "custom", "name": "观星桌", "grid": [4, 4], "footprint": [1, 1], "interact_cell": [4, 5], "walkable": False, "voxels": [[0, 0, 0, "#7EC8E3", False]]}],
                        },
                        "connection_spec": {"kind": "stairs", "from_room": "main_room", "from_cell": [8, 8], "to_room": "loft_f1", "to_cell": [1, 1]},
                    }, trigger="scheduled_heartbeat",
                )
                self.assertTrue(candidate["ok"], candidate)
                r_dep = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call1,
                    llm_callable=lambda *_: {"action": "world_expand", "op": "deploy_expansion",
                                             "expansion_sha256": candidate["outcome"]["expansion_sha256"]},
                    trigger="scheduled_heartbeat",
                )
                self.assertTrue(r_dep["ok"], r_dep)
                snap_id = r_dep["outcome"]["rollback_snapshot_id"]

                # Cross-floor enter_room -> verify truthful transition_mode & active_floor == 1
                r_ent = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call1,
                    llm_callable=lambda *_: {"action": "world_expand", "op": "enter_room", "room_id": "loft_f1", "grid": [1, 1]},
                    trigger="scheduled_heartbeat",
                )
                self.assertTrue(r_ent["ok"], r_ent)
                self.assertEqual(r_ent["outcome"]["transition_mode"], "validated_route_room_switch")
                self.assertEqual(r_ent["outcome"]["live_sync"]["readback"]["active_floor"], 1)

                # Real /use_furniture in 2nd-floor room -> honestly reports in_transit & arrived=False!
                call1("POST", "/stop", {"paused":False})
                visit = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call1,
                    llm_callable=lambda *_: {"action":"daily_activity", "item_id":"star_table",
                                            "interaction_mode":"inspect_low"},
                    trigger="isolated_room_receipt")
                did = visit["decision_id"]
                use_res = visit["outcome"]["room_receipt"]
                self.assertTrue(use_res["ok"], use_res)
                self.assertEqual(use_res["active_room_id"], "loft_f1")
                self.assertEqual(use_res["active_floor"], 1)
                self.assertEqual(use_res["execution_status"], "in_transit")
                self.assertFalse(use_res["arrived"])
                self.assertEqual(use_res["target_interact_cell"], [4, 5])

                # Wait for real movement and the built-in action duration, without
                # forcing completion or shortening the decision priority window.
                def receipts():
                    return [e for f in (data/".home_life").glob("*.jsonl")
                            for e in map(json.loads, f.read_text().splitlines()) if e.get("decision_id")==did]
                def wait_for(predicate, timeout):
                    deadline = time.monotonic()+timeout
                    while not predicate():
                        if time.monotonic() >= deadline:
                            self.fail(f"missing furniture receipt: {call1('GET','/state')['active_decision']}")
                        time.sleep(0.12)
                wait_for(lambda: call1("GET","/state")["active_decision"]["status"] == "arrived", 12)
                self.assertFalse(receipts())
                call1("POST","/hold_decision",{"mode":"keep_current","decision_id":"hold_later"})
                wait_for(receipts, 16)
                entry, = receipts()
                self.assertEqual((entry["room_id"],entry["object_id"],entry["actual"],entry["status"]),
                                 ("loft_f1","star_table","inspect_low","completed"))
                self.assertTrue(entry["reached_target"])
                active = call1("GET","/state")["active_decision"]
                self.assertTrue(active["locked"])
                self.assertEqual((active["decision_id"],active["status"]),("hold_later","holding_current"))
                trace = list(map(json.loads, (data/"decision_trace.jsonl").read_text().splitlines()))
                self.assertEqual([e["decision_id"] for e in trace if e.get("execution_status")=="completed"
                                  and e.get("event_id")==entry["event_id"]], [did])
            finally:
                proc1.terminate()
                proc1.wait(timeout=5)

            # Restart Godot -> verify 2nd floor loft_f1 + star_table persist, then rollback cleanly
            proc2, call2 = start_godot()
            try:
                st = call2("GET", "/state")
                self.assertEqual(st["active_room_id"], "loft_f1")
                self.assertEqual(st["active_floor"], 1)
                self.assertEqual([i["id"] for i in st["room_layout"]["items"]], ["star_table"])

                r_rb = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call2,
                    llm_callable=lambda *_: {"action": "world_expand", "op": "rollback_expansion", "snapshot_id": snap_id},
                    trigger="scheduled_heartbeat",
                )
                self.assertTrue(r_rb["ok"], r_rb)
                st_rb = call2("GET", "/state")
                self.assertEqual(st_rb["active_room_id"], "main_room")
                self.assertEqual(st_rb["active_floor"], 0)
                self.assertEqual(receipts(), [entry])
                self.assertTrue(funnel_report._world_receipt(r_dep["outcome"]))
                self.assertTrue(funnel_report._world_receipt(r_ent["outcome"]))
                self.assertEqual(dict(funnel_report._activities(data))[did]["room_id"], "loft_f1")
                report = funnel_report.generate_funnel_report(data,ws)
                self.assertEqual(report["totals"]["isolated"]["entered_room"], 1)
                self.assertEqual(report["totals"]["natural"]["entered_room"], 0)

                # Replay the other entry point against this same disposable Godot.
                # The first run only previews. The second must alter the live world.
                spec = {
                    "room_spec": {"room_id":"studio2", "floor":1, "grid_size":[8,8], "items":[
                        {"id":"stand", "grid":[4,4], "footprint":[1,1], "interact_cell":[4,5],
                         "scene_code":"box(1,0,1,4,4,4,'#77CCAA')"}]},
                    "connection_spec": {"kind":"stairs", "from_room":"main_room", "from_cell":[8,8],
                                        "to_room":"studio2", "to_cell":[1,1]}}
                def step(plan):
                    result = autonomous_studio.step(
                        apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call2,
                        llm_callable=lambda *_:plan, trigger="isolated_script_room")
                    self.assertTrue(result["ok"], result.get("execution_status"))
                    return result["outcome"]
                source = "import json\nprint(json.dumps(" + repr(spec) + "))\n"
                code = step(dict(action="code_workspace", path="studio2.py", content=source,
                                 run_argv=["python3","studio2.py"]))
                self.assertTrue(code["ran_written_version"])
                build = dict(action="world_expand",op="expand_from_script",script_argv=["python3","studio2.py"])
                preview = step(dict(build, preview_only=True))
                self.assertEqual(preview["disk_state"], "preview")
                self.assertEqual(call2("GET","/state")["world_room_count"], 1)
                expanded = step(dict(action="world_expand", op="deploy_expansion", expansion_sha256=preview["expansion_sha256"]))
                self.assertEqual(preview["source_sha256"], code["written_sha256"])
                self.assertEqual(preview["expansion_sha256"], expanded["expansion_sha256"])
                self.assertNotIn("run", expanded)
                self.assertTrue(funnel_report._world_receipt(expanded))
                entered = step(dict(action="world_expand",op="enter_room",room_id="studio2",grid=[1,1]))
                self.assertTrue(funnel_report._world_receipt(entered))
                layout = call2("GET","/state")["room_layout"]
                self.assertTrue(layout["items"][0]["voxels"])
                self.assertEqual(layout["items"][0]["id"], "stand")
                step(dict(action="world_expand",op="rollback_expansion",snapshot_id=expanded["rollback_snapshot_id"]))
                self.assertEqual(call2("GET","/state")["room_layout"], st_rb["room_layout"])
                report = funnel_report.generate_funnel_report(data,ws)
                self.assertEqual(report["totals"]["isolated"]["entered_room"], 2)
                self.assertFalse(any(m["passed"] for m in report["round55_natural_milestones"].values()))
            finally:
                proc2.terminate()
                proc2.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
