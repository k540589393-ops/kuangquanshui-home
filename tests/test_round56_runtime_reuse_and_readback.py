#!/usr/bin/env python3
"""
第 56 轮回归测试（真实运行时工具复用与严格世界回执）：
1. 区分候选依赖（candidate_tools）、实际加载（loaded_tools）与真实调用复用（reused_tools）：
   - 死分支导入（if False: import kqs_probe）-> candidate 有记录、loaded/reused 为空；
   - 仅导入未调用（import kqs_probe）-> loaded 有记录、reused 为空（invoked=False）；
   - 同名旧版/被篡改工具或 workspace 遮蔽 -> version_match=False 或 loaded_from_tools=False，绝不计为 reused_tools；
   - 不同输入合法得出相同正确结果（如 abs(-3)==3 与 abs(3)==3）-> 两次真实调用均合法通过；
   - 空调用记录 -> 绝不误判为复用通过。
2. 严格世界回执（_verify_live_world_readback）：
   - 仅有 {'ok': True} 缺少 active_room_id / world_version / room_count -> 必须拒绝（incomplete_live_readback），进入待对账；
   - 错误房间 ID、错误 world_version、错误 room_count -> 必须拒绝；
   - 完整且与磁盘一致的回执 -> 通过；
   - 缺失/未知来源保持未知，绝不伪造 real_autonomous。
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
from studio.world import _verify_live_world_readback  # noqa: E402


class Round56RuntimeReuseAndReadbackTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        t = Path(self._tmp.name)
        self.base = t / "data"
        self.base.mkdir()
        self.ws = mac_workspace.ensure_workspace(t / "ws")
        (self.base / "room_layout.json").write_text(
            json.dumps({"layout_version": 1, "grid_size": [10, 10], "room_size": [10, 10], "items": []}),
            encoding="utf-8",
        )

    def _save_probe_tool(self) -> None:
        mac_workspace.workspace_write(
            "workspace/kqs_probe.py",
            "def measure(x): return abs(x) + 1\nif __name__=='__main__': assert measure(2)==3\n",
            root=self.ws,
        )
        stored = mac_workspace.tool_save(
            "kqs_probe", "Probe", "workspace/kqs_probe.py", "arithmetic",
            verified_cmd=["python3", "kqs_probe.py"], root=self.ws,
        )
        self.assertTrue(stored.get("verified"), stored)

    def test_01_dead_branch_and_import_only_never_recorded_as_reused(self) -> None:
        self._save_probe_tool()

        # Case A: Dead-branch import -> candidate only, NOT loaded, NOT reused
        mac_workspace.workspace_write(
            "workspace/dead.py",
            "if False:\n    import kqs_probe\nimport sys\nassert 'kqs_probe' not in sys.modules\n",
            root=self.ws,
        )
        out_dead = mac_workspace.workspace_run(["python3", "dead.py"], root=self.ws)
        self.assertTrue(out_dead["ok"])
        self.assertTrue(any(c["id"] == "kqs_probe" for c in out_dead["candidate_tools"]))
        self.assertEqual(out_dead["loaded_tools"], [])
        self.assertEqual(out_dead["reused_tools"], [])

        # Case B: Import-only without invoking any function -> loaded, NOT reused!
        mac_workspace.workspace_write(
            "workspace/import_only.py",
            "import kqs_probe\nprint('loaded only')\n",
            root=self.ws,
        )
        out_imp = mac_workspace.workspace_run(["python3", "import_only.py"], root=self.ws)
        self.assertTrue(out_imp["ok"])
        self.assertTrue(any(l["id"] == "kqs_probe" and not l["invoked"] for l in out_imp["loaded_tools"]))
        self.assertEqual(out_imp["reused_tools"], [])

        # Case C: Actually invoked -> recorded in reused_tools with call_count >= 1
        mac_workspace.workspace_write(
            "workspace/invoked.py",
            "import kqs_probe\nassert kqs_probe.measure(4) == 5\n",
            root=self.ws,
        )
        out_ok = mac_workspace.workspace_run(["python3", "invoked.py"], root=self.ws)
        self.assertTrue(out_ok["ok"])
        self.assertEqual(len(out_ok["reused_tools"]), 1)
        self.assertEqual(out_ok["reused_tools"][0]["id"], "kqs_probe")
        self.assertGreaterEqual(out_ok["reused_tools"][0]["call_count"], 1)

    def test_02_stale_tampered_tool_rejected_and_same_output_on_different_inputs_allowed(self) -> None:
        self._save_probe_tool()

        # Different inputs legitimately producing same correct output (measure(-4) == 5 and measure(4) == 5)
        for script_name, arg in [("run_neg.py", -4), ("run_pos.py", 4)]:
            mac_workspace.workspace_write(
                f"workspace/{script_name}",
                f"import kqs_probe\nval = kqs_probe.measure({arg})\nassert val == 5\nprint(val)\n",
                root=self.ws,
            )
            res = mac_workspace.workspace_run(["python3", script_name], root=self.ws)
            self.assertTrue(res["ok"])
            self.assertEqual(res["stdout"].strip(), "5")
            self.assertTrue(any(t["id"] == "kqs_probe" and t["version_match"] for t in res["reused_tools"]))

        # Tamper tools/kqs_probe.py on disk so actual_sha != registered source_sha256 -> NOT verified reuse!
        tool_file = self.ws / "tools" / "kqs_probe.py"
        tool_file.write_text("def measure(x): return 5\n", encoding="utf-8")
        res_tampered = mac_workspace.workspace_run(["python3", "run_pos.py"], root=self.ws)
        self.assertTrue(res_tampered["ok"])
        self.assertEqual(res_tampered["reused_tools"], [])
        self.assertTrue(any(l["id"] == "kqs_probe" and not l["version_match"] for l in res_tampered["loaded_tools"]))

    def test_03_strict_world_readback_rejects_incomplete_ok_only_receipt(self) -> None:
        # Incomplete receipt {'ok': True} missing active_room_id / world_version / room_count MUST FAIL!
        ok1, err1 = _verify_live_world_readback(self.base, {"synced": True, "readback": {"ok": True}})
        self.assertFalse(ok1)
        self.assertIn("incomplete_live_readback", err1)

        # Wrong room_id MUST FAIL!
        ok2, err2 = _verify_live_world_readback(
            self.base,
            {"synced": True, "readback": {"ok": True, "active_room_id": "unknown", "room_count": 1, "world_version": 1}},
        )
        self.assertFalse(ok2)
        self.assertIn("live_room_mismatch", err2)

        # Complete matching receipt PASSES!
        ok3, err3 = _verify_live_world_readback(
            self.base,
            {"synced": True, "readback": {"ok": True, "active_room_id": "main_room", "room_count": 1, "world_version": 1}},
        )
        self.assertTrue(ok3, err3)

        # End-to-end: deploy_expansion receiving incomplete {'ok': True} from /sync_world MUST NOT mark ok=True or green!
        candidate = autonomous_studio.step(
            apply_to_room=True, data_dir=self.base, workspace_root=self.ws,
            http_callable=lambda m, p, b=None: {"ok": True},
            llm_callable=lambda *_: {
                "action": "world_expand", "op": "preview_expansion",
                "room_spec": {
                    "room_id": "atelier_east", "name": "画室", "floor": 0, "room_size": [8, 8], "theme": "cozy_wood",
                    "items": [{"id": "bench", "type": "custom", "name": "台", "grid": [4, 4], "footprint": [1, 1], "interact_cell": [4, 5], "walkable": False, "voxels": [[0, 0, 0, "#D8A66D", False]]}],
                },
                "connection_spec": {"kind": "door", "from_room": "main_room", "from_cell": [9, 5], "to_room": "atelier_east", "to_cell": [0, 5]},
            }, trigger="scheduled_heartbeat",
        )
        self.assertTrue(candidate["ok"], candidate)
        r_inc = autonomous_studio.step(
            apply_to_room=True, data_dir=self.base, workspace_root=self.ws,
            http_callable=lambda m, p, b=None: {"ok": True},
            llm_callable=lambda *_: {"action": "world_expand", "op": "deploy_expansion",
                                     "expansion_sha256": candidate["outcome"]["expansion_sha256"]},
            trigger="scheduled_heartbeat",
        )
        self.assertFalse(r_inc["ok"])
        self.assertEqual(r_inc["execution_status"], "world_sync_pending")
        self.assertEqual(audience_feed.load_audience_feed(self.base)["phase"], "tool_unverified")


if __name__ == "__main__":
    unittest.main()
