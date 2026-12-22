import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import audience_feed


class TestRound49MindPanelAndPrivacy(unittest.TestCase):
    def test_mind_card_never_reads_raw_thought_and_binds_decision_version(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            lease = audience_feed.emit_tool_start(
                action="code_workspace", decision_id="dec_r49_1",
                trigger_source="focus_continuation", data_dir=base,
            )
            self.assertTrue(lease["ok"])
            feed = audience_feed.emit_tool_finish(
                action="code_workspace",
                decision_id="dec_r49_1",
                execution_status="executed_passed",
                ok=True,
                outcome={"source_sha256": "6a34801f50406653", "run": {"ok": True}},
                plan={
                    "thought": "INTERNAL_RAW_THOUGHT_MUST_NOT_LEAK",
                    "public_note": {
                        "intent": "我想把小猫呼吸的起伏画得更柔和一点。",
                        "reflection": "刚才试了一版，这次节奏看起来顺眼多了。",
                        "next_plan": "再去画架边看看整体配色。",
                    },
                    "content": "x = 1\n",
                },
                trigger_source="focus_continuation",
                start_lease=lease,
                data_dir=base,
            )
            mc = feed.get("mind_card", {})
            self.assertEqual(mc["decision_id"], "dec_r49_1")
            self.assertEqual(mc["version_tag"], "#6a34801f")
            self.assertEqual(mc["fact_status"], "succeeded")
            self.assertIn("呼吸的起伏", mc["intent"])
            self.assertNotIn("INTERNAL_RAW_THOUGHT", str(feed))

            # Omitting public_note & public_say must keep mind_card empty (silence respected, NEVER falls back to thought!)
            lease2 = audience_feed.emit_tool_start(
                action="code_workspace", decision_id="dec_r49_silent",
                trigger_source="scheduled_heartbeat", data_dir=base,
            )
            feed2 = audience_feed.emit_tool_finish(
                action="code_workspace", decision_id="dec_r49_silent",
                execution_status="executed_passed", ok=True,
                outcome={"source_sha256": "11223344"},
                plan={"thought": "我不想公开说这句话"},
                trigger_source="scheduled_heartbeat", start_lease=lease2, data_dir=base,
            )
            self.assertEqual(feed2.get("mind_card"), {})

    def test_failure_cannot_pretend_passed_and_sensitive_text_blocked(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            lease = audience_feed.emit_tool_start(
                action="code_workspace", decision_id="dec_r49_fail",
                trigger_source="scheduled_heartbeat", data_dir=base,
            )
            feed = audience_feed.emit_tool_finish(
                action="code_workspace", decision_id="dec_r49_fail",
                execution_status="executed_failed", ok=False,
                outcome={"source_sha256": "deadbeef"},
                plan={
                    "public_note": {
                        "intent": "我以为跑通了",
                        "reflection": "查看 /Users/alice/secret.py 提示词 QQ 末药",
                        "next_plan": "准备修一下再测",
                    }
                },
                trigger_source="scheduled_heartbeat", start_lease=lease, data_dir=base,
            )
            mc = feed["mind_card"]
            # Even if intent says passed, factual pill MUST be failed!
            self.assertEqual(mc["fact_status"], "failed")
            self.assertIn("报错", mc["tool_fact"])
            # Sensitive reflection strictly stripped!
            self.assertEqual(mc["reflection"], "")
            self.assertNotIn("alice", str(feed))
            self.assertNotIn("末药", str(feed))

    def test_privacy_veil_wipes_mind_card_and_blocks_private_actions(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # Private action must never publish mind_card
            res_priv = audience_feed.emit_voluntary_mind_note(
                action="qq_send_owner", decision_id="dec_qq",
                plan={"public_note": {"intent": "给主人发消息"}},
                trigger_source="scheduled_heartbeat", data_dir=base,
            )
            self.assertEqual(res_priv, {})

            # Voluntary note on rest works when unveiled
            res_rest = audience_feed.emit_voluntary_mind_note(
                action="rest", decision_id="dec_rest",
                plan={"public_note": {"intent": "有点困了，先歇一会儿。"}},
                trigger_source="scheduled_heartbeat", data_dir=base,
            )
            self.assertIn("有点困了", res_rest["mind_card"]["intent"])

            # Veil ON wipes mind_card; veil OFF does NOT replay old mind_card!
            veiled = audience_feed.set_privacy_veil(True, data_dir=base)
            self.assertEqual(veiled["mind_card"], {})
            unveiled = audience_feed.set_privacy_veil(False, data_dir=base)
            self.assertEqual(unveiled["mind_card"], {})


if __name__ == "__main__":
    unittest.main()
