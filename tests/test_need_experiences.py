"""Optional feedback only. No live files, model calls, or room requests."""
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import dialogue_projects
from studio import activity, need_experiences
from studio.context import ActionContext
from studio.state import append_jsonl


SINCE = "2026-12-19T23:40:00"
DECIDED = "2026-12-19T23:58:00"
ENDED = "2026-12-20T00:00:02"
NOW = "2026-12-20T00:30:00"


class NeedExperiencesTest(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.history = self.base / "studio_history.jsonl"
        self.chat = self.base / "dialogue_inbox.jsonl"

    def recent(self, since=SINCE, now=NOW, enabled=None):
        return need_experiences.recent(self.base, since, now, isolated=True, enabled=enabled)

    def decision(self, did, outcome, **fields):
        row = dict(decision_id=did, timestamp=DECIDED, isolated=True, decided_by="kuangquanshui_llm",
                   trigger_source="scheduled_heartbeat", ok=True, degraded=False, action=outcome["action"],
                   execution_status=outcome["execution_status"], outcome=outcome)
        row.update(fields)
        append_jsonl(self.history, row)
        return row

    def record(self, did, mode="pet_cat", *, decision=None, receipt=None, **fields):
        item = {"read": "bookshelf", "diary_read": "diary"}.get(mode, "sunny_cat")
        ack = dict(ok=True, execution_status="in_transit", item_id=item, decision_id=did,
                   active_room_id="living_room", target_interact_cell=[3, 4])
        ack.update(receipt or {})
        out = dict(action="daily_activity", ok=True, execution_status="accepted", room_id="living_room",
                   item_id=item, item_type=item, interaction_mode=mode, room_receipt=ack)
        self.decision(did, out, target_item=item, **(decision or {}))
        event = dict(event_id="evt_" + did, decision_id=did, source="autonomous_studio",
                     room_id="living_room", object_id=item, item=item, requested=mode, actual=mode,
                     reached_target=True, target=[3, 4], landed=[3, 4], status="completed",
                     outcome="reached", contact=mode == "pet_cat",
                     effect="cat_purred_and_nuzzled" if mode == "pet_cat" else "no_change",
                     started=DECIDED, ended=ENDED)
        event.update(fields)
        append_jsonl(self.base / ".home_life" / (event["ended"][:10] + ".jsonl"), event)

    def test_cross_midnight_observation_and_real_contact(self):
        self.record("touch")
        self.record("watch", "watch_cat", contact="unknown", ended="2026-12-19T23:59:00")
        self.record("book", "read", contact="unknown", ended="2026-12-19T23:59:01")
        self.assertEqual([r["kind"] for r in self.recent()], ["cat_response", "reading", "cat_watch"])
        self.assertEqual(need_experiences.recent(self.base, SINCE, NOW), [])
        self.assertEqual(self.recent(since="2026-12-19T23:58:01"), [])
        self.assertEqual(self.recent(now="2026-12-20T01:00:03"), [])
        self.assertEqual(self.recent(now=DECIDED), [])
        self.assertEqual(self.recent(since="broken"), [])

    def test_incomplete_unrelated_or_unacknowledged_events(self):
        for i, changes in enumerate([
            dict(contact=False), dict(contact=1), dict(effect="cat_remained_asleep"), dict(effect="no_change"),
            dict(source="visitor"), dict(source="local_idle_fallback"), dict(is_test=True),
            dict(status="partial"), dict(outcome="interrupted"), dict(event_id=""),
            dict(actual="watch_cat"), dict(requested="watch_cat"), dict(reached_target=False),
            dict(landed=[4, 4]), dict(room_id="other"), dict(object_id="a_different_cat"), dict(item="diary"),
            dict(receipt={"decision_id": "other"}), dict(receipt={"target_interact_cell": [0, 0]}),
            dict(receipt={"isolated": False}), dict(receipt={"is_test": True}),
            dict(started=SINCE), dict(ended="2026-12-20T00:31:00"),
        ]):
            self.record(str(i), **changes)
        self.record("read", "read", status="interrupted")
        self.record("watch", "watch_cat", actual="idle")
        self.assertEqual(self.recent(), [])

    def test_autonomous_decision_and_focus_root_required(self):
        for i, changes in enumerate([
            dict(test=True), dict(isolated=False), dict(ok=False), dict(degraded=True),
            dict(trigger_source="manual"), dict(decided_by="visitor"),
            dict(trigger_source="focus_continuation", focus_root_decision_id="unknown"),
        ]):
            self.record(str(i), decision=changes)
        self.assertEqual(self.recent(), [])
        self.record("root", "diary_read")
        self.record("next", decision=dict(trigger_source="focus_continuation", focus_root_decision_id="root"))
        self.assertEqual(sorted(r["kind"] for r in self.recent()), ["cat_response", "reading"])

    def test_actual_canvas_writes_including_last_strokes(self):
        dot = dict(op="dot", x=1, y=1, color="#215795")
        for mode, operations in [("new", []), ("resume", [dot, dict(dot, x=2)]),
                                 ("complete", [dict(dot, x=3)]), ("completed", [])]:
            ctx = ActionContext(base_dir=self.base, ws_root=self.base / "ws", now_iso=DECIDED,
                                decision_id=mode, action="paint_canvas", thought="", layout={"items": []},
                                current_canvas={}, active_project={}, is_isolated=True,
                                apply_to_room=False, http_fn=None)
            result = activity.paint_canvas(ctx, dict(artwork_id="blue sea", mode=mode, operations=operations))
            self.assertTrue(result.outcome["ok"])
            row = self.decision(mode, result.outcome, work_id=result.work_id)
            if mode == "complete":
                receipt = row["outcome"]["canvas_receipt"]
                self.assertEqual(receipt["executed_strokes"], 1)
                self.assertEqual(receipt["stroke_count"], 3)
                for i, changes in enumerate([dict(executed_strokes=True), dict(executed_strokes=0),
                                             dict(artwork_id="another"), dict(next_stroke_index=99)]):
                    invalid = dict(result.outcome, canvas_receipt={**receipt, **changes})
                    self.decision("bad" + str(i), invalid, work_id=result.work_id)
        self.assertEqual([r["kind"] for r in self.recent()], ["painting", "painting"])

    def test_only_a_locally_paired_reply_can_be_evaluated(self):
        def chat(text, reply, context=None):
            with patch.object(dialogue_projects, "_now_iso", return_value=DECIDED):
                return dialogue_projects.process_owner_message(
                    text, data_dir=self.base, workspace_root=self.base / "ws", extra_context=context,
                    llm_callable=lambda *_: dict(should_reply=bool(reply), reply_text=reply))

        chat("silence", "")
        chat("remote", "queued", {"channel": "qq_private_dm"})
        append_jsonl(self.chat, dict(message_id="other", timestamp=DECIDED, sender="kuangquanshui",
                                     kind="reply", text="unrelated", isolated=True))
        self.assertEqual(self.recent(), [])
        paired = chat("private question", "private answer")
        mid = paired["owner_message"]["message_id"]
        self.assertEqual(paired["ai_reply"]["reply_to_message_id"], mid)
        append_jsonl(self.chat, dict(paired["ai_reply"], message_id="retry"))
        offers = self.recent()
        self.assertEqual(len(offers), 1)
        self.assertEqual(set(offers[0]), {"kind", "token", "timestamp"})
        self.assertEqual(offers[0]["kind"], "dialogue")
        self.assertRegex(offers[0]["token"], r"^[a-f0-9]{64}$")
        self.assertNotIn(mid, str(offers))
        self.assertNotIn("private", str(offers))
        self.assertEqual(need_experiences.recent(self.base, SINCE, NOW), [])

    def test_recent_is_read_only_bounded_and_stable_across_replay(self):
        for i in range(7):
            self.record(str(i), ended=f"2026-12-20T00:00:0{i}")
        self.record("6", ended="2026-12-20T00:00:06")
        with self.history.open("a") as f:
            f.write('[]\n{"unfinished"\n')
        def snapshot():
            return {p: p.read_bytes() for p in self.base.rglob("*") if p.is_file()}
        before = snapshot()
        offers = self.recent()
        self.assertEqual(offers, self.recent())
        self.assertEqual(before, snapshot())
        self.assertEqual([r["timestamp"][-1] for r in offers], list("65432"))
        remaining = need_experiences.recent(self.base, SINCE, NOW, isolated=True,
                                            excluded={r["token"] for r in offers})
        self.assertEqual([r["timestamp"][-1] for r in remaining], ["1", "0"])
        self.record("6", ended="2026-12-20T00:00:06", status="partial")
        self.assertEqual([r["timestamp"][-1] for r in self.recent()], list("54321"))

    def test_each_dimension_is_opted_in_before_applying_the_limit(self):
        with patch.object(dialogue_projects, "_now_iso", return_value=DECIDED):
            dialogue_projects.process_owner_message(
                "question", data_dir=self.base, workspace_root=self.base / "ws",
                llm_callable=lambda *_: dict(should_reply=True, reply_text="answer"))
        for i in range(6):
            self.record(str(i), "read", ended=f"2026-12-20T00:00:0{i}")
        self.assertEqual([r["kind"] for r in self.recent(enabled=["company"])], ["dialogue"])
        starts = {"company": SINCE, "fun": "2026-12-19T23:59:00"}
        self.assertEqual([r["kind"] for r in self.recent(starts)], ["dialogue"])
        self.assertEqual(self.recent(starts, enabled=["fun", "energy"]), [])
        self.assertEqual(self.recent({"company": NOW}), [])
        self.assertEqual(self.recent({"company": "malformed"}), [])
        self.assertEqual(self.recent(enabled=[]), [])
        with patch.object(need_experiences, "_conversations", side_effect=AssertionError):
            self.assertEqual([r["kind"] for r in self.recent(enabled=["fun"])], ["reading"] * 5)
            self.assertEqual([r["kind"] for r in self.recent({"fun": SINCE})], ["reading"] * 5)

    def test_feedback_is_optional_boolean_and_independent(self):
        for kind, expected in [
            ("painting", {"fun": 18}), ("dialogue", {"company": 16}),
            ("cat_response", {"fun": 8, "company": 12}), ("cat_watch", {"fun": 8}),
            ("reading", {"fun": 8}), ("idle", {}),
        ]:
            for feedback in [None, {}, dict(enjoyed=1, felt_connected="yes", fun=90, company=85)]:
                self.assertEqual(need_experiences.effects(kind, feedback), {})
            both = dict(enjoyed=True, felt_connected=True, fun=100, company=100)
            self.assertEqual(need_experiences.effects(kind, both), expected)
        self.assertEqual(need_experiences.effects("cat_response", dict(enjoyed=True)), {"fun": 8})
        self.assertEqual(need_experiences.effects("cat_response", dict(felt_connected=True)), {"company": 12})


if __name__ == "__main__":
    unittest.main()
