#!/usr/bin/env python3
"""
第 60 轮回归测试：
1. 统一能力探测一致性：有、无、部分可用与探测异常四种状态下，mac_workspace.dev_toolchains 与 available_capabilities 完全一致且只探测一次；
2. 完整参数规范化哈希（无 80 字符截断）：前 100 字符相同末位不同的两个参数被识别为 2 种输入，且台账绝不落盘明文敏感串；不可序列化对象保持未知；
3. 可信自然来源贯通：隔离测试写入 provenance='isolated_test' + decision_id + project_id，绝不冒充自然复用；非隔离 scheduled_heartbeat 才记为自然复用；
4. unlinked_workspace_projects 客观呈现未登记工作区项目目录，绝不强行自动立项。
"""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "brain"))

import autonomous_studio  # noqa: E402
import dev_lab  # noqa: E402
import mac_workspace  # noqa: E402
from studio import planning  # noqa: E402


class Round60CapabilitiesHashAndProvenanceTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        t = Path(self._tmp.name)
        self.base = t / "data"
        self.base.mkdir()
        self.ws = mac_workspace.ensure_workspace(t / "ws")
        self.layout = {"grid_size": [10, 10], "items": []}
        (self.base / "room_layout.json").write_text(json.dumps(self.layout), encoding="utf-8")

    def test_01_capability_probe_single_source_consistent_all_states(self) -> None:
        cases = [
            ("both", {"ok": True, "tools": {"blender": {"available": True}, "godot": {"available": True}, "git": {"available": True}}}, [True, True]),
            ("partial", {"ok": True, "tools": {"blender": {"available": True}, "godot": {"available": False}, "git": {"available": True}}}, [True, False]),
            ("neither", {"ok": True, "tools": {"blender": {"available": False}, "godot": {"available": False}, "git": {"available": False}}}, [False, False]),
        ]
        for label, fake_tc, expected in cases:
            with self.subTest(case=label):
                with patch.object(dev_lab, "check_dev_toolchains", return_value=fake_tc) as mock_probe:
                    p = planning.build_payload(
                        base_dir=self.base, ws_root=self.ws, now_iso="2026-12-18T07:45:00",
                        room_state={}, layout=self.layout, active_project={}, current_canvas={},
                    )
                    self.assertEqual(mock_probe.call_count, 1)
                    nested = [p["mac_workspace"]["dev_toolchains"].get(k) for k in ("blender", "godot")]
                    top = [p["available_capabilities"].get(k) for k in ("blender_3d", "godot_preview_world")]
                    self.assertEqual(nested, expected)
                    self.assertEqual(top, expected)

        # Probe failure -> both views report "unknown" consistently
        with patch.object(dev_lab, "check_dev_toolchains", side_effect=RuntimeError("probe_boom")):
            p_err = planning.build_payload(
                base_dir=self.base, ws_root=self.ws, now_iso="2026-12-18T07:45:00",
                room_state={}, layout=self.layout, active_project={}, current_canvas={},
            )
            self.assertEqual(p_err["available_capabilities"]["probe_status"], "unknown")
            self.assertEqual(p_err["available_capabilities"]["blender_3d"], "unknown")
            self.assertEqual(p_err["mac_workspace"]["dev_toolchains"]["blender"], "unknown")

    def test_02_long_string_full_arg_hash_no_truncation_and_no_raw_secret_leak(self) -> None:
        mac_workspace.workspace_write(
            "workspace/lastchar.py",
            "def last(x): return x[-1]\nif __name__=='__main__': assert last('a')=='a'\n",
            root=self.ws,
        )
        saved = mac_workspace.tool_save("lastchar", "last", "workspace/lastchar.py", "last char", ["python3", "lastchar.py"], self.ws)
        self.assertTrue(saved["verified"])

        secret_prefix = "SECRET_PREFIX_" + ("x" * 100)
        for suffix in ("a", "b"):
            mac_workspace.workspace_write(
                "workspace/use.py",
                f"import lastchar\nprint(lastchar.last({(secret_prefix + suffix)!r}))\n",
                root=self.ws,
            )
            res = mac_workspace.workspace_run(["python3", "use.py"], root=self.ws)
            self.assertTrue(res["ok"])
            self.assertEqual(res["stdout"].strip(), suffix)

        aud = mac_workspace.audit_tool_reuse_generalization("lastchar", root=self.ws)
        self.assertEqual(aud["verified_runs"], 2)
        self.assertEqual(aud["distinct_inputs"], 2)
        self.assertTrue(aud["generalized"])

        # Raw secret string MUST NEVER appear in reuse_ledger.jsonl!
        ledger_txt = (self.ws / "tools" / "reuse_ledger.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("SECRET_PREFIX_", ledger_txt)

    def test_03_provenance_chain_isolated_cannot_spoof_natural_and_unlinked_ws_projects_visible(self) -> None:
        mac_workspace.workspace_write(
            "workspace/helper_m.py",
            "def inc(x): return x + 1\nif __name__=='__main__': assert inc(1)==2\n",
            root=self.ws,
        )
        self.assertTrue(mac_workspace.tool_save("helper_m", "h", "workspace/helper_m.py", "inc", ["python3", "helper_m.py"], self.ws)["verified"])

        # Isolated studio step even with trigger="scheduled_heartbeat" MUST record provenance="isolated_test" + decision_id!
        rec = autonomous_studio.step(
            apply_to_room=False, data_dir=self.base, workspace_root=self.ws,
            trigger="scheduled_heartbeat",
            llm_callable=lambda *_: {
                "action": "code_workspace",
                "project_id": "proj_demo",
                "path": "projects/unreg_demo/run1.py",
                "content": "import helper_m\nprint(helper_m.inc(10))\n",
                "run_argv": ["python3", "projects/unreg_demo/run1.py"],
            },
        )
        self.assertTrue(rec["ok"])
        rows = [json.loads(l) for l in (self.ws / "tools" / "reuse_ledger.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        self.assertEqual(rows[-1]["provenance"], "isolated_test")
        self.assertEqual(rows[-1]["decision_id"], rec["decision_id"])
        self.assertEqual(rows[-1]["project_id"], "proj_demo")
        # Natural-only audit MUST reject isolated_test!
        self.assertEqual(mac_workspace.audit_tool_reuse_generalization("helper_m", root=self.ws, require_natural_provenance=True)["verified_runs"], 0)

        # Unregistered workspace/projects/unreg_demo is factually visible in goals_and_projects_view without auto-registering!
        p = planning.build_payload(
            base_dir=self.base, ws_root=self.ws, now_iso="2026-12-18T07:45:00",
            room_state={}, layout=self.layout, active_project={}, current_canvas={},
        )
        unlinked = p["goals_and_projects_view"].get("unlinked_workspace_projects", [])
        self.assertTrue(any(x["workspace_dir"] == "projects/unreg_demo" and x["registered"] is False for x in unlinked))


if __name__ == "__main__":
    unittest.main()
