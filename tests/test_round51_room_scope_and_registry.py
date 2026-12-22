#!/usr/bin/env python3
"""
第 51 轮回归测试：
1. AST 静态核查：brain/studio/*.py（特别是 world.py）绝无重复顶层函数定义。
2. 31 动作目录统一：HANDLERS 全部 31 动作均在 AI_DEV_GUIDE.md 登记，world_expanded 在 audience_feed 与面板有准确标签。
3. 多房间作用域隔离（Python + 实机无窗口 Godot）：
   - 两屋同名物件（main_room.lamp 与 atelier_east.lamp）移动/撤销互不串房；
   - 切入画室并重启后，移动画室 work_bench 到 [2,2] 成功且回读一致，主屋 computer 保持 [1,1]；
   - 调用旧版 POST /reload_layout 绝不把主屋 computer 塞进画室；
   - 无 world_index.json 的旧单房存档 100% 兼容。
"""
from __future__ import annotations

import ast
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
import room_sandbox  # noqa: E402
import world_graph  # noqa: E402


class Round51RoomScopeAndRegistryTests(unittest.TestCase):
    def test_01_no_duplicate_functions_in_studio_modules(self) -> None:
        studio_dir = ROOT / "brain" / "studio"
        for py in sorted(studio_dir.glob("*.py")):
            tree = ast.parse(py.read_text(encoding="utf-8"), filename=str(py))
            seen: set[str] = set()
            dups: list[str] = []
            for node in tree.body:
                if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
                    if node.name in seen:
                        dups.append(node.name)
                    seen.add(node.name)
            self.assertEqual(dups, [], f"Duplicate top-level definitions in {py.name}: {dups}")

    def test_02_31_actions_registry_and_world_expanded_label_consistent(self) -> None:
        self.assertEqual(len(autonomous_studio.HANDLERS), 31)
        self.assertIn("world_expanded", audience_feed.ACTION_PHASE_LABELS.get("world_expand", {}))
        guide_path = ROOT / "AI_DEV_GUIDE.md"
        if guide_path.exists():
            guide_text = guide_path.read_text(encoding="utf-8")
            missing = [name for name in autonomous_studio.HANDLERS if name not in guide_text]
            self.assertEqual(missing, [], f"Actions missing from AI_DEV_GUIDE.md: {missing}")
        panel_path = ROOT / "scripts" / "ui" / "audience_panel.gd"
        if panel_path.exists():
            self.assertIn('"world_expanded"', panel_path.read_text(encoding="utf-8"))

    def test_03_same_named_items_two_rooms_and_legacy_single_room_compat(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            base.mkdir()
            main_layout = {
                "grid_size": [10, 10],
                "theme": "cozy_wood",
                "layout_version": 1,
                "items": [
                    {"id": "computer", "type": "computer", "name": "电脑", "grid": [1, 1], "footprint": [1, 1], "interact_cell": [1, 2]},
                    {"id": "lamp", "type": "custom", "name": "主屋台灯", "grid": [3, 3], "footprint": [1, 1], "interact_cell": [3, 4]},
                ],
            }
            (base / "room_layout.json").write_text(json.dumps(main_layout, ensure_ascii=False), encoding="utf-8")

            # Legacy single-room (no world_index.json): move lamp works cleanly
            mv_legacy = room_sandbox.move_item_validated("lamp", [4, 3], data_dir=base, sync_room=False)
            self.assertTrue(mv_legacy["ok"])
            self.assertEqual(mv_legacy["room_id"], "main_room")
            undo_legacy = room_sandbox.undo_last_change(data_dir=base, sync_room=False)
            self.assertTrue(undo_legacy["ok"])
            self.assertEqual(undo_legacy["room_id"], "main_room")
            main_after_undo = json.loads((base / "room_layout.json").read_text(encoding="utf-8"))
            self.assertEqual(next(i["grid"] for i in main_after_undo["items"] if i["id"] == "lamp"), [3, 3])

            # Expand to a second room that ALSO has an item named "lamp" plus "work_bench"
            candidate = world_graph.apply_world_expansion(
                base, dry_run=True,
                room_spec={
                    "room_id": "atelier_east",
                    "name": "画室",
                    "floor": 0,
                    "room_size": [8, 8],
                    "theme": "cozy_wood",
                    "items": [
                        {"id": "work_bench", "type": "custom", "name": "工作台", "grid": [4, 4], "footprint": [1, 1], "interact_cell": [4, 5]},
                        {"id": "lamp", "type": "custom", "name": "画室台灯", "grid": [5, 5], "footprint": [1, 1], "interact_cell": [5, 6]},
                    ],
                },
                connection_spec={
                    "type": "door",
                    "from_room": "main_room",
                    "from_cell": [9, 5],
                    "to_room": "atelier_east",
                    "to_cell": [0, 5],
                },
            )
            self.assertTrue(candidate["ok"], candidate)
            exp = world_graph.apply_world_expansion(base, expansion_sha256=candidate["expansion_sha256"])
            self.assertTrue(exp["ok"])
            ent = world_graph.move_character_room(base, "atelier_east", [4, 5])
            self.assertTrue(ent["ok"])

            # Move atelier_east's lamp and work_bench -> main_room's lamp MUST stay at [3, 3]!
            mv_wb = room_sandbox.move_item_validated("work_bench", [2, 2], data_dir=base, sync_room=False)
            self.assertTrue(mv_wb["ok"])
            self.assertEqual(mv_wb["room_id"], "atelier_east")
            mv_lamp = room_sandbox.move_item_validated("lamp", [2, 5], data_dir=base, sync_room=False)
            self.assertTrue(mv_lamp["ok"])
            self.assertEqual(mv_lamp["room_id"], "atelier_east")

            main_disk = json.loads((base / "room_layout.json").read_text(encoding="utf-8"))
            self.assertEqual(next(i["grid"] for i in main_disk["items"] if i["id"] == "lamp"), [3, 3])
            self.assertEqual(next(i["grid"] for i in main_disk["items"] if i["id"] == "computer"), [1, 1])

            idx = json.loads((base / "world_index.json").read_text(encoding="utf-8"))
            sec_path = base / idx["rooms"]["atelier_east"]["layout_file"]
            sec_disk = json.loads(sec_path.read_text(encoding="utf-8"))
            self.assertEqual(next(i["grid"] for i in sec_disk["items"] if i["id"] == "work_bench"), [2, 2])
            self.assertEqual(next(i["grid"] for i in sec_disk["items"] if i["id"] == "lamp"), [2, 5])

            # Undo restores ONLY atelier_east's lamp back to [5, 5], main_room untouched!
            undo_sec = room_sandbox.undo_last_change(data_dir=base, sync_room=False)
            self.assertTrue(undo_sec["ok"])
            self.assertEqual(undo_sec["room_id"], "atelier_east")
            sec_after = json.loads(sec_path.read_text(encoding="utf-8"))
            self.assertEqual(next(i["grid"] for i in sec_after["items"] if i["id"] == "lamp"), [5, 5])
            main_disk2 = json.loads((base / "room_layout.json").read_text(encoding="utf-8"))
            self.assertEqual(next(i["grid"] for i in main_disk2["items"] if i["id"] == "lamp"), [3, 3])

    def test_04_real_headless_godot_roomscope_move_and_legacy_reload(self) -> None:
        """Asserting version of Codex roomscope.py against a real headless isolated Godot instance."""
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

            def start_iso_godot():
                pf = iso / "port.txt"
                pf.unlink(missing_ok=True)
                log_path = iso / "godot.log"
                log_f = log_path.open("w", encoding="utf-8")
                proc = subprocess.Popen([godot_bin, "--headless", "--script", "res://bridge_test.gd"],
                                        cwd=iso, env=env, stdout=log_f, stderr=subprocess.STDOUT)
                deadline = time.monotonic() + 20
                while not (pf.exists() and pf.stat().st_size):
                    if proc.poll() is not None or time.monotonic() > deadline:
                        proc.kill()
                        proc.wait()
                        log_f.close()
                        raise RuntimeError("Isolated Godot failed to bind port:\n" + log_path.read_text(encoding="utf-8"))
                    time.sleep(0.05)
                log_f.close()
                port = int(pf.read_text().strip())
                self.assertGreater(port, 0)
                self.assertNotEqual(port, 17890)
                base_url = f"http://127.0.0.1:{port}"

                def call(method: str, path: str, payload: dict | None = None):
                    body = json.dumps(payload or {}).encode("utf-8") if method != "GET" else None
                    req = urllib.request.Request(base_url + path, data=body, method=method,
                                                 headers={"Content-Type": "application/json", "Accept": "application/json"})
                    with urllib.request.urlopen(req, timeout=5) as resp:
                        return json.load(resp)

                self.assertEqual(call("GET", "/state").get("room_pid"), proc.pid)
                return proc, call

            # Session 1: expand atelier_east & enter it
            proc1, call1 = start_iso_godot()
            try:
                candidate = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call1,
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
                r_dep = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call1,
                    llm_callable=lambda *_: {"action": "world_expand", "op": "deploy_expansion",
                                             "expansion_sha256": candidate["outcome"]["expansion_sha256"]},
                    trigger="scheduled_heartbeat",
                )
                self.assertTrue(r_dep["ok"])
                r_ent = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call1,
                    llm_callable=lambda *_: {"action": "world_expand", "op": "enter_room", "room_id": "atelier_east", "grid": [4, 5]},
                    trigger="scheduled_heartbeat",
                )
                self.assertTrue(r_ent["ok"])
            finally:
                proc1.terminate()
                proc1.wait(timeout=5)

            # Session 2: restart in atelier_east -> move work_bench to [2,2] -> call legacy /reload_layout!
            proc2, call2 = start_iso_godot()
            try:
                st_boot = call2("GET", "/state")
                self.assertEqual(st_boot["active_room_id"], "atelier_east")
                self.assertEqual([i["id"] for i in st_boot["room_layout"]["items"]], ["work_bench"])

                r_mv = autonomous_studio.step(
                    apply_to_room=True, data_dir=data, workspace_root=ws, http_callable=call2,
                    llm_callable=lambda *_: {"action": "move_furniture", "item_id": "work_bench", "grid": [2, 2]},
                    trigger="scheduled_heartbeat",
                )
                self.assertTrue(r_mv["ok"], f"move_furniture in atelier_east failed: {r_mv}")
                self.assertEqual(r_mv["outcome"]["room_id"], "atelier_east")

                # Verify disk isolation: atelier_east work_bench=[2,2], main_room computer=[1,1]
                idx = json.loads((data / "world_index.json").read_text(encoding="utf-8"))
                sec_items = json.loads((data / idx["rooms"]["atelier_east"]["layout_file"]).read_text(encoding="utf-8"))["items"]
                main_items = json.loads((data / "room_layout.json").read_text(encoding="utf-8"))["items"]
                self.assertEqual([(i["id"], i["grid"]) for i in sec_items], [("work_bench", [2, 2])])
                self.assertEqual([(i["id"], i["grid"]) for i in main_items], [("computer", [1, 1])])

                # Verify legacy POST /reload_layout NEVER brings main_room's computer into atelier_east!
                rel = call2("POST", "/reload_layout", {})
                self.assertTrue(rel["ok"])
                st_after = call2("GET", "/state")
                self.assertEqual(st_after["active_room_id"], "atelier_east")
                self.assertEqual([(i["id"], i["grid"]) for i in st_after["room_layout"]["items"]], [("work_bench", [2, 2])])
            finally:
                proc2.terminate()
                proc2.wait(timeout=5)


if __name__ == "__main__":
    unittest.main()
