#!/usr/bin/env python3
"""
第 50 轮回归测试：
1. 错版运行不冒充绿色通过（写入报错的 new.py、运行正常的 other.py -> studio/learning/audience/showcase 四端一致标为未验证）。
2. 过期创作卡不复活（代码卡过期后，rest 附带 public_note 绝不复活旧 code_workspace / version_tag / process_card）。
3. 静默决策与私密动作清理旧想法（后续静默 do_nothing 或 qq_check_messages 清除旧 rest mind_card；隐私遮挡开关不重放旧卡）。
4. 多房间扩建接通实机 /sync_world 同步与回读核验（deploy_expansion / enter_room / rollback_expansion）。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "brain"))

import audience_feed  # noqa: E402
import autonomous_studio  # noqa: E402
import mac_workspace  # noqa: E402
import work_showcase  # noqa: E402


def _seed_base_layout(base: Path) -> None:
    base.mkdir(parents=True, exist_ok=True)
    layout = {
        "layout_version": 1,
        "room_size": [10, 10],
        "theme": "cozy_wood",
        "items": [
            {
                "id": "computer",
                "type": "computer",
                "name": "电脑桌",
                "grid": [1, 1],
                "footprint": [2, 1],
                "interact_cell": [1, 2],
                "walkable": False,
            },
            {
                "id": "bed",
                "type": "bed",
                "name": "小床",
                "grid": [7, 1],
                "footprint": [2, 2],
                "interact_cell": [6, 2],
                "walkable": False,
            },
        ],
    }
    (base / "room_layout.json").write_text(json.dumps(layout, ensure_ascii=False, indent=2), encoding="utf-8")


class Round50AlignmentAndWorldSyncTests(unittest.TestCase):
    def test_01_mismatched_write_and_run_never_reports_green_verified(self) -> None:
        """Codex repro #1: write buggy new.py + run passing other.py -> unverified everywhere."""
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            base, ws = t / "data", t / "ws"
            _seed_base_layout(base)
            mac_workspace.ensure_workspace(ws)
            mac_workspace.workspace_write("workspace/other.py", "print(42)\n", root=ws)

            rec = autonomous_studio.step(
                apply_to_room=False,
                data_dir=base,
                workspace_root=ws,
                llm_callable=lambda *_: {
                    "action": "code_workspace",
                    "path": "workspace/new.py",
                    "content": "x = 1 / 0\n",
                    "run_argv": ["python3", "other.py"],
                    "public_note": {"intent": "我想看看这次的结果。"},
                },
                trigger="scheduled_heartbeat",
            )
            out = rec["outcome"]
            self.assertEqual(rec["execution_status"], "written_unverified_other_ran")
            self.assertFalse(out["tested"])
            self.assertFalse(out["test_passed"])
            self.assertTrue(out["run_target_mismatch"])
            self.assertFalse(out["ran_written_version"])
            self.assertNotEqual(out["written_sha256"], out["run_script_sha256"])

            # Learning journal must NOT record executed_passed or solved
            lj = [json.loads(ln) for ln in (base / "learning_journal.jsonl").read_text(encoding="utf-8").splitlines() if ln.strip()]
            self.assertEqual(lj[-1]["result"], "written_unverified_other_ran")

            # Live audience feed must be tool_unverified, NEVER green tool_succeeded
            live = json.loads((base / "audience_live.json").read_text(encoding="utf-8"))
            self.assertEqual(live["phase"], "tool_unverified")
            self.assertEqual(live["mind_card"]["fact_status"], "unverified")
            self.assertIn("其他脚本", live["mind_card"]["tool_fact"])

            # Work showcase also aligns as unverified
            cands = work_showcase.candidates(base, ws / "workspace", {})
            code_items = [x for x in cands if x.get("title") == "new.py"]
            self.assertTrue(code_items)
            self.assertIn("尚未验证", str(code_items[0].get("detail", "")))

    def test_02_matching_write_and_run_passes_cleanly(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            base, ws = t / "data", t / "ws"
            _seed_base_layout(base)
            mac_workspace.ensure_workspace(ws)

            rec = autonomous_studio.step(
                apply_to_room=False,
                data_dir=base,
                workspace_root=ws,
                llm_callable=lambda *_: {
                    "action": "code_workspace",
                    "path": "workspace/ok_script.py",
                    "content": "print('ok')\n",
                    "run_argv": ["python3", "ok_script.py"],
                    "public_note": {"intent": "写个小脚本试试。"},
                },
                trigger="scheduled_heartbeat",
            )
            self.assertEqual(rec["execution_status"], "executed_passed")
            self.assertTrue(rec["outcome"]["tested"])
            self.assertTrue(rec["outcome"]["test_passed"])
            self.assertTrue(rec["outcome"]["ran_written_version"])
            live = json.loads((base / "audience_live.json").read_text(encoding="utf-8"))
            self.assertEqual(live["phase"], "tool_succeeded")
            self.assertEqual(live["mind_card"]["fact_status"], "succeeded")

    def test_03_expired_code_card_never_resurrects_on_rest_and_clears_on_silent_and_private(self) -> None:
        """Codex repro #2: expired code card + rest public_note + silent do_nothing + private action + veil."""
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            base, ws = t / "data", t / "ws"
            _seed_base_layout(base)
            mac_workspace.ensure_workspace(ws)

            # Step 1: produce a code_workspace card
            autonomous_studio.step(
                apply_to_room=False,
                data_dir=base,
                workspace_root=ws,
                llm_callable=lambda *_: {
                    "action": "code_workspace",
                    "path": "workspace/demo.py",
                    "content": "print(1)\n",
                    "run_argv": ["python3", "demo.py"],
                },
                trigger="scheduled_heartbeat",
            )
            # Force-expire the live feed
            fp = base / "audience_live.json"
            expired = json.loads(fp.read_text(encoding="utf-8"))
            expired["expires_at"] = "2000-01-01T00:00:00"
            expired["tool_expires_at"] = "2000-01-01T00:00:00"
            fp.write_text(json.dumps(expired, ensure_ascii=False), encoding="utf-8")

            # Step 2: rest with voluntary public_note -> MUST NOT resurrect code_workspace / version_tag / process_card!
            r_rest = autonomous_studio.step(
                apply_to_room=False,
                data_dir=base,
                workspace_root=ws,
                llm_callable=lambda *_: {
                    "action": "rest",
                    "public_note": {"intent": "我想歇会儿。"},
                },
                trigger="scheduled_heartbeat",
            )
            live_rest = json.loads(fp.read_text(encoding="utf-8"))
            self.assertEqual(live_rest["phase"], "idle")
            self.assertEqual(live_rest["action"], "rest")
            self.assertEqual(live_rest["version_tag"], "")
            self.assertEqual(live_rest["process_card"], {})
            self.assertEqual(live_rest["preview_card"], {})
            self.assertEqual(live_rest["tool_expires_at"], "")
            self.assertEqual(live_rest["decision_id"], r_rest["decision_id"])
            self.assertEqual(live_rest["mind_card"]["intent"], "我想歇会儿。")

            # Step 3: silent do_nothing (no public_note) -> clears old rest mind_card and updates decision_id!
            r_silent = autonomous_studio.step(
                apply_to_room=False,
                data_dir=base,
                workspace_root=ws,
                llm_callable=lambda *_: {"action": "do_nothing"},
                trigger="scheduled_heartbeat",
            )
            live_silent = json.loads(fp.read_text(encoding="utf-8"))
            self.assertEqual(live_silent["decision_id"], r_silent["decision_id"])
            self.assertEqual(live_silent["mind_card"], {})
            self.assertEqual(live_silent["process_card"], {})

            # Step 4: privacy veil ON -> note blocked -> veil OFF -> zero replay!
            audience_feed.set_privacy_veil(True, data_dir=base)
            audience_feed.emit_voluntary_mind_note(
                action="rest",
                decision_id="dec_veiled",
                plan={"public_note": {"intent": "遮挡期间不应出现"}},
                trigger_source="scheduled_heartbeat",
                data_dir=base,
            )
            audience_feed.set_privacy_veil(False, data_dir=base)
            live_unveiled = json.loads(fp.read_text(encoding="utf-8"))
            self.assertEqual(live_unveiled["mind_card"], {})
            self.assertEqual(live_unveiled["process_card"], {})
            self.assertEqual(live_unveiled["phase"], "idle")

    def test_04_world_expand_syncs_live_godot_and_verifies_readback(self) -> None:
        """Item 3: world_expand deploy -> enter_room -> rollback triggers POST /sync_world and verifies readback."""
        with tempfile.TemporaryDirectory() as tmp:
            t = Path(tmp)
            base, ws = t / "data", t / "ws"
            _seed_base_layout(base)
            mac_workspace.ensure_workspace(ws)

            http_calls: list[tuple[str, str, dict]] = []
            sim_state = {"active_room_id": "main_room", "room_count": 1}

            def fake_http(method: str, path: str, payload: dict | None = None):
                http_calls.append((method, path, payload or {}))
                if method == "POST" and path == "/sync_world":
                    idx = json.loads((base / "world_index.json").read_text(encoding="utf-8"))
                    sim_state["active_room_id"] = idx.get("active_room_id", "main_room")
                    sim_state["room_count"] = len(idx.get("rooms", []))
                    return {
                        "ok": True,
                        "active_room_id": sim_state["active_room_id"],
                        "world_version": int(idx.get("world_version", 1)),
                        "room_count": sim_state["room_count"],
                        "character_grid": list((idx.get("character_pose") or {}).get("grid") or [5, 5]),
                    }
                return {"ok": True}

            # 1. Deploy a new room + door connection
            r_preview = autonomous_studio.step(
                apply_to_room=True,
                data_dir=base,
                workspace_root=ws,
                http_callable=fake_http,
                llm_callable=lambda *_: {
                    "action": "world_expand",
                    "op": "preview_expansion",
                    "room_spec": {
                        "room_id": "atelier_east",
                        "name": "东侧小画室",
                        "floor": 0,
                        "room_size": [8, 8],
                        "theme": "cozy_wood",
                        "items": [
                            {
                                "id": "work_bench",
                                "type": "custom",
                                "name": "手作台",
                                "grid": [4, 4],
                                "footprint": [1, 1],
                                "interact_cell": [4, 5],
                                "walkable": False,
                                "voxels": [[0, 0, 0, "#D8A66D", False]],
                            }
                        ],
                    },
                    "connection_spec": {
                        "type": "door",
                        "from_room": "main_room",
                        "from_cell": [9, 5],
                        "to_room": "atelier_east",
                        "to_cell": [0, 5],
                    },
                },
                trigger="scheduled_heartbeat",
            )
            self.assertTrue(r_preview["ok"], r_preview["outcome"])
            r_dep = autonomous_studio.step(
                apply_to_room=True, data_dir=base, workspace_root=ws, http_callable=fake_http,
                llm_callable=lambda *_: {"action": "world_expand", "op": "deploy_expansion",
                    "expansion_sha256": r_preview["outcome"]["expansion_sha256"]},
                trigger="scheduled_heartbeat",
            )
            self.assertTrue(r_dep["ok"], r_dep["outcome"])
            self.assertEqual(r_dep["outcome"]["live_sync"]["synced"], True)
            snap_id = r_dep["outcome"]["rollback_snapshot_id"]
            self.assertTrue(snap_id)

            # 2. Enter the expanded room and verify live Godot readback confirms active_room_id == atelier_east
            r_enter = autonomous_studio.step(
                apply_to_room=True,
                data_dir=base,
                workspace_root=ws,
                http_callable=fake_http,
                llm_callable=lambda *_: {
                    "action": "world_expand",
                    "op": "enter_room",
                    "room_id": "atelier_east",
                    "grid": [4, 5],
                },
                trigger="scheduled_heartbeat",
            )
            self.assertTrue(r_enter["ok"])
            self.assertEqual(r_enter["outcome"]["live_sync"]["readback"]["active_room_id"], "atelier_east")

            # 3. Rollback expansion and verify live sync returns to main_room
            r_rb = autonomous_studio.step(
                apply_to_room=True,
                data_dir=base,
                workspace_root=ws,
                http_callable=fake_http,
                llm_callable=lambda *_: {
                    "action": "world_expand",
                    "op": "rollback_expansion",
                    "snapshot_id": snap_id,
                },
                trigger="scheduled_heartbeat",
            )
            self.assertTrue(r_rb["ok"])
            self.assertEqual(r_rb["outcome"]["live_sync"]["readback"]["active_room_id"], "main_room")
            self.assertEqual(r_rb["outcome"]["live_sync"]["readback"]["room_count"], 1)
            sync_paths = [p for m, p, _ in http_calls if m == "POST" and p == "/sync_world"]
            self.assertEqual(len(sync_paths), 3)


if __name__ == "__main__":
    unittest.main()
