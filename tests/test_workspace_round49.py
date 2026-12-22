"""Offline checks for workspace memory and owner-only showcase provenance."""
import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import autonomous_studio
import mac_workspace
import work_showcase
from studio import planning


class WorkspaceFeedback(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.base = Path(temp.name)
        self.ws = mac_workspace.ensure_workspace(self.base / "mac_ws")
        (self.base / "room_layout.json").write_text('{"grid_size":[10,10],"items":[]}')
        self.hist = self.base / "studio_history.jsonl"
        self.source = self.ws / "workspace" / "sample.py"

    def test_private_pages_pin_revision(self):
        self.source.write_text("猫" * 2391 + "token=DEMO_PRIVATE_VALUE\n    pass\n")
        read = lambda **kw: mac_workspace.workspace_read("sample.py", 2400, self.ws, **kw)
        first = read()
        request = dict(offset=first["next_offset"], expected_sha256=first["source_sha256"])
        self.assertEqual(request["offset"], 2400)
        self.assertFalse(read(offset=2400)["ok"])
        self.assertFalse(read(offset=-1)["ok"])
        second = read(**request)
        self.assertIsNone(second["next_offset"])
        self.assertNotIn("PRIVATE", first["content"] + second["content"])
        self.assertTrue(second["content"].endswith("    pass\n"))
        self.source.write_text("other")
        self.assertFalse(read(**request)["ok"])

    def test_summary_keeps_versions_errors_and_pages(self):
        self.source.write_text("a" * 1950 + "END")
        file = mac_workspace.workspace_read("sample.py", root=self.ws)
        row = dict(action="read_workspace", ok=True, outcome=dict(file=file))
        rows = [dict(row, ok=False), dict(row, outcome=dict(file=dict(file, offset=2400))),
                dict(row, outcome=dict(file=dict(file, source_sha256="old")))] + [row] * 10
        compact = planning._collapse_workspace_reads(rows)
        self.assertEqual(len(compact), 4)
        digest = planning._extract_tool_result_digest(compact[-1], self.ws)["result_digest"]
        self.assertEqual(digest["read_count"], 10)
        self.assertTrue(digest["content_excerpt"].endswith("END"))
        self.assertNotIn("read_count", row)

    def test_focus_runner_and_card(self):
        self.source.write_text("x" * 2400 + "TAIL")
        plans = iter([
            dict(action="read_workspace", path="sample.py", focus_mode="enter"),
            dict(action="read_workspace", path="sample.py", focus_mode="continue"),
            dict(action="code_workspace", path="sample.py", content="print('PRIVATE_RESULT')\n",
                 run_argv=["python3", "sample.py"], focus_mode="exit")])
        digests = []

        def model(_, payload):
            plan = next(plans)
            if payload["recent_tool_results"]:
                result = payload["recent_tool_results"][-1]["result_digest"]
                digests.append(result)
                if len(digests) == 1:
                    plan.update(offset=result["next_offset"], expected_sha256=result["sha256"])
            return plan

        autonomous_studio.run_heartbeat_with_focus(data_dir=self.base, workspace_root=self.ws,
            apply_to_room=False, llm_callable=model, step_delay_sec=0, trigger="scheduled_heartbeat")
        self.assertEqual(digests[-1]["content_excerpt"], "TAIL")
        rows = [json.loads(line) for line in self.hist.read_text().splitlines()]
        self.assertEqual(rows[-1]["focus_root_decision_id"], rows[0]["decision_id"])
        cards = lambda: work_showcase.candidates(self.base, self.ws / "workspace", {})
        self.assertIn("运行通过", cards()[0]["detail"])
        self.assertNotIn("PRIVATE_RESULT", str(cards()))
        rows[-1]["outcome"]["run"]["script_sha256"] = "another"
        self.hist.write_text("\n".join(map(json.dumps, rows)))
        self.assertIn("尚未验证", cards()[0]["detail"])
        self.source.write_text("edited")
        self.assertFalse(cards())

    def test_legacy_focus_requires_contiguous_automatic_root(self):
        root = dict(trigger_source="scheduled_heartbeat", decision_id="r", decided_by="kuangquanshui_llm",
                    focus_control=dict(mode="enter"), timestamp="2026-01-01T01:00:00")
        step = dict(root, trigger_source="focus_continuation", goal_id="r", decision_id="s",
                    focus_control=dict(mode="exit"), timestamp="2026-01-01T01:00:03")
        eligible = lambda *rows: list(work_showcase._autonomous_rows(rows))[-1][1]
        self.assertTrue(eligible(root, step))
        self.assertFalse(eligible(step))
        self.assertFalse(eligible(dict(root, trigger_source="manual"), step))
        self.assertFalse(eligible(root, dict(step, degraded=True)))
        self.assertFalse(eligible(root, dict(step, goal_id="other")))
        self.assertFalse(eligible(root, dict(step, focus_root_decision_id="other")))
        self.assertFalse(eligible(root, dict(step, timestamp="2026-01-01T02:00:00")))
        self.assertFalse(eligible(root, step, step))
