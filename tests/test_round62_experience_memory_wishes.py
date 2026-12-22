"""Round 62 regression tests: grounded experience facts, scoped memory, optional wishes,
and decoupling local thinking from remote NAS write_home / connectivity."""
from __future__ import annotations

import datetime as dt
import json
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import home_life as H
import life_engine as LE
import mac_workspace as W
import room_memory as M
from studio import planning as P


class Round62ExperienceMemoryWishesTest(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.base = Path(self._tmp.name)
        self.ws = W.ensure_workspace(self.base / "ws")
        self.day = "2026-12-18"
        self.items = [
            {"id": "sunny_cat", "type": "sunny_cat", "grid": [6, 5], "footprint": [1, 1], "interact_cell": [5, 5]},
            {"id": "computer", "type": "computer", "grid": [2, 2], "footprint": [1, 1], "interact_cell": [2, 3]},
            {"id": "easel", "type": "easel", "grid": [4, 2], "footprint": [1, 1], "interact_cell": [4, 3]},
            {"id": "custom_lamp", "type": "custom", "name": "自制贝壳灯", "grid": [7, 2], "footprint": [1, 1], "interact_cell": [7, 3]},
        ]
        self.layout = {"grid_size": [10, 10], "items": self.items}
        self.state = {
            "home_live": True,
            "room_layout": self.layout,
            "wishes": [],
            "current_item_id": "sunny_cat",
            "current_pose": "watch_cat",
        }

    def test_contact_vs_out_of_range_distinct_in_archive_and_wish_input(self):
        def run_case(contact: bool):
            case_dir = self.base / f"case_{contact}"
            case_dir.mkdir(exist_ok=True)
            ev = {
                "event_id": f"evt_cat_{contact}",
                "source": "autonomous_studio",
                "item": "sunny_cat",
                "started": self.day + "T01:00:00",
                "ended": self.day + "T01:00:31",
                "interaction_mode": "pet_cat",
                "requested": "pet_cat",
                "actual": "pet_cat" if contact else "watch_cat",
                "contact": contact,
                "outcome": "reached" if contact else "out_of_range",
                "status": "completed" if contact else "partial",
                "thought": "绝不能泄露的私密思考",
            }
            (case_dir / f"{self.day}.jsonl").write_text(json.dumps(ev, ensure_ascii=False) + "\n", encoding="utf-8")
            batch = H.make_batch(case_dir, {}, dt.datetime(2026, 12, 18, 8, 0))
            self.assertIsNotNone(batch)
            self.assertNotIn("绝不能泄露的私密思考", batch["text"])
            with patch.object(
                M,
                "ask_persona",
                return_value={"decision": "add", "title": "我想记住和小猫贴近的温度", "basis": "sunny_cat", "targets": ["easel"]},
            ) as mock_call:
                H.propose({"id": "offline", "metadata": batch["meta"]}, self.state, self.day)
                ctx = mock_call.call_args[0][0]
            return batch, ctx

        b_true, c_true = run_case(True)
        b_false, c_false = run_case(False)
        self.assertNotEqual(b_true["meta"]["home_id"], b_false["meta"]["home_id"])
        self.assertNotEqual(b_true["text"], b_false["text"])
        self.assertNotEqual(c_true, c_false)
        self.assertEqual(c_true["facts"][0]["contact"], True)
        self.assertEqual(c_false["facts"][0]["contact"], False)
        self.assertEqual(c_false["facts"][0]["outcome"], "out_of_range")

    def test_no_waveform_topic_priming_on_computer(self):
        self.assertNotIn("波形", M.ITEMS["computer"])
        self.assertNotIn("波形", H.ACTIONS["computer"])
        d = self.base / "comp_case"
        d.mkdir()
        ev = {
            "item": "computer",
            "started": self.day + "T01:00:00",
            "ended": self.day + "T01:00:30",
            "sketch": "wave",
        }
        (d / f"{self.day}.jsonl").write_text(json.dumps(ev) + "\n", encoding="utf-8")
        batch = H.make_batch(d, {}, dt.datetime(2026, 12, 18, 8, 0))
        self.assertNotIn("波形", batch["text"])
        with patch.object(M, "ask_persona", return_value={"decision": "none", "reason": "暂无"}) as mock_call:
            H.propose({"id": "m1", "metadata": batch["meta"]}, self.state, self.day)
            ctx = mock_call.call_args[0][0]
        self.assertEqual(ctx["available"]["computer"], "在电脑桌前整理思路")
        self.assertNotIn("波形", ctx["available"]["computer"])

    def test_planning_payload_surfaces_last_completed_active_decision_and_local_facts(self):
        hl = self.base / ".home_life"
        hl.mkdir()
        ev = {
            "event_id": "evt_local_01",
            "source": "autonomous_studio",
            "item": "sunny_cat",
            "object_id": "sunny_cat",
            "started": self.day + "T07:50:00",
            "ended": self.day + "T07:50:02",
            "requested": "pet_cat",
            "actual": "watch_cat",
            "contact": False,
            "outcome": "out_of_range",
            "status": "partial",
        }
        (hl / f"{self.day}.jsonl").write_text(json.dumps(ev, ensure_ascii=False) + "\n", encoding="utf-8")
        H.save_open_question(hl, {"day": self.day, "question": "小猫换个角度是不是更好靠近", "basis": "sunny_cat"})

        def plan(**changes):
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                return P.build_payload(
                    base_dir=self.base,
                    ws_root=self.ws,
                    now_iso=self.day + "T08:00:00",
                    room_state={**self.state, **changes},
                    layout=self.layout,
                    active_project={},
                    current_canvas={},
                )

        base_p = plan()
        self.assertEqual(base_p, plan())  # deterministic stable control
        self.assertNotEqual(base_p, plan(last_completed={"item": "computer", "ended": "test"}))
        self.assertNotEqual(base_p, plan(active_decision={"status": "interrupted", "interrupt_reason": "new_decision"}))
        self.assertNotEqual(base_p, plan(last_execution_fact={"event_id": "e1", "contact": False, "status": "partial"}))

        facts = base_p["recent_room_facts"]
        self.assertEqual(len(facts["recent_local_experiences"]), 1)
        self.assertEqual(facts["relevant_to_current_item"][0]["event_id"], "evt_local_01")
        self.assertEqual(facts["relevant_to_current_item"][0]["contact"], False)
        self.assertEqual(len(facts["open_questions"]), 1)
        self.assertTrue(facts["memory_retrieval"]["unretrieved_means_unknown"])

    def test_scoped_memory_retrieval_and_privacy_isolation(self):
        def mk(kind, **extra):
            return {
                "user_id": "muika",
                "role": "assistant",
                "memory": "看见小猫在窗边打盹",
                "metadata": {"day": self.day, "kind": kind, **extra},
            }

        for kind in ("diary", "home_experience", "home_creation"):
            res = M.summarize([mk(kind)], [self.day])
            self.assertEqual(len(res), 1, f"kind={kind} should be retrievable")

        # Local visibility allowed for home_experience, still rejected for diary & private
        self.assertEqual(len(M.summarize([mk("home_experience", visibility="local")], [self.day])), 1)
        self.assertEqual(len(M.summarize([mk("diary", visibility="local")], [self.day])), 0)
        self.assertEqual(len(M.summarize([mk("home_experience", visibility="private")], [self.day])), 0)
        self.assertEqual(len(M.summarize([mk("conversation")], [self.day])), 0)
        self.assertEqual(len(M.summarize([mk("home_experience", source="isolated_test")], [self.day])), 0)

        # Offline fetch_scoped explicitly distinguishes offline/disabled from empty
        disabled = M.fetch_scoped({"enabled": False})
        self.assertEqual(disabled["status"], "disabled")
        self.assertTrue(disabled["unretrieved_means_unknown"])
        with patch.object(M, "connect", side_effect=TimeoutError):
            offline = M.fetch_scoped({"enabled": True})
        self.assertTrue(offline["status"].startswith("offline:"))
        self.assertTrue(offline["unretrieved_means_unknown"])

    def test_custom_item_short_factual_events_dedup_and_source_isolation(self):
        p = self.base / f"{self.day}.jsonl"
        rows = [
            # Self-made custom item (>5s)
            {"event_id": "e_custom", "source": "autonomous_studio", "item": "custom_lamp", "started": self.day + "T01:00:00", "ended": self.day + "T01:00:10"},
            # Duplicate event_id should be deduplicated
            {"event_id": "e_custom", "source": "autonomous_studio", "item": "custom_lamp", "started": self.day + "T01:00:00", "ended": self.day + "T01:00:10"},
            # Short 2s factual interruption MUST NOT be dropped
            {"event_id": "e_int", "source": "autonomous_studio", "item": "sunny_cat", "started": self.day + "T01:01:00", "ended": self.day + "T01:01:02", "status": "interrupted", "interrupt_reason": "owner_change"},
            # Short 1s plain noise without factual markers IS still dropped
            {"item": "bed", "started": self.day + "T01:02:00", "ended": self.day + "T01:02:01"},
            # Test/external/visitor sources MUST be excluded from Mem0 archival
            {"event_id": "e_test", "source": "isolated_test", "item": "sunny_cat", "started": self.day + "T01:03:00", "ended": self.day + "T01:03:20"},
            {"event_id": "e_ext", "source": "external", "item": "sunny_cat", "started": self.day + "T01:04:00", "ended": self.day + "T01:04:20"},
            {"event_id": "e_vis", "source": "visitor", "item": "sunny_cat", "started": self.day + "T01:05:00", "ended": self.day + "T01:05:20"},
        ]
        p.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rows) + "\n", encoding="utf-8")
        events, _ = H.read_events(p, 0)
        self.assertEqual([e["event_id"] for e in events], ["e_custom", "e_int"])

        # Cross-restart dedup using seen_event_ids from ledger
        events_after_restart, _ = H.read_events(p, 0, seen_event_ids={"e_custom"})
        self.assertEqual([e["event_id"] for e in events_after_restart], ["e_int"])

    def test_optional_wishes_none_question_revise_withdraw_vs_policy_caps(self):
        d = self.base / "wish_opts"
        d.mkdir()
        ev = {"event_id": "e_w1", "item": "custom_lamp", "started": self.day + "T01:00:00", "ended": self.day + "T01:00:30"}
        (d / f"{self.day}.jsonl").write_text(json.dumps(ev) + "\n", encoding="utf-8")
        batch = H.make_batch(d, {}, dt.datetime(2026, 12, 18, 8, 0))
        row = {"id": "mem_1", "metadata": batch["meta"]}

        # Policy limit status distinguishes cost guard from character choice
        cap_state = {"wishes": [{"id": f"home_old_{i}", "status": "active"} for i in range(3)]}
        elig = H.eligibility_status(cap_state, self.day)
        self.assertFalse(elig["eligible"])
        self.assertEqual(elig["category"], "policy_active_cap")

        # 1) Model chooses NO new wish
        with patch.object(M, "ask_persona", return_value={"decision": "none", "reason": "现在只想安静待会儿"}):
            res = H.propose(row, self.state, self.day)
        self.assertEqual(res["action"], "none")
        self.assertEqual(res["choice_kind"], "character_declined_new_wish")

        # 2) Model chooses open question
        with patch.object(M, "ask_persona", return_value={"decision": "question", "question": "贝壳灯换暖一点的色温会不会更舒服", "basis": "custom_lamp"}):
            res = H.propose(row, self.state, self.day)
        self.assertEqual(res["action"], "question")

        # 3) Model chooses revise or withdraw on an existing wish
        st_with_wish = {**self.state, "wishes": [{"id": "home_prev", "title": "旧打算的标题", "status": "active"}]}
        with patch.object(M, "ask_persona", return_value={"decision": "revise", "wish_id": "home_prev", "title": "调整后更具体的新打算", "reason": "换个角度"}):
            res = H.propose(row, st_with_wish, self.day)
        self.assertEqual(res["action"], "update")
        self.assertEqual(res["decision"], "revise")

        with patch.object(M, "ask_persona", return_value={"decision": "withdraw", "wish_id": "home_prev", "reason": "已经不想做了"}):
            res = H.propose(row, st_with_wish, self.day)
        self.assertEqual(res["action"], "update")
        self.assertEqual(res["status"], "abandoned")

    def test_write_home_false_does_not_disable_local_studio_thinking(self):
        live_state = {
            "home_live": True,
            "room_pid": 777,
            "autonomy_paused": False,
            "room_layout": self.layout,
            "wishes": [],
            "memory_history": [],
        }
        (self.base / "integrations.json").write_text(
            json.dumps({"mem0": {"enabled": True, "write_home": False}}), encoding="utf-8"
        )
        with (
            patch.object(LE, "DATA_DIR", self.base),
            patch.object(LE, "BRIDGE_URL", "http://127.0.0.1:17890"),
            patch.object(LE, "http_json", return_value=live_state),
            patch.object(M, "plan", return_value={"mode": "local_wishes", "model": "idle", "choices": [], "status": "offline"}),
            patch.object(LE, "_run_scheduled_studio_if_due", return_value={"ok": True, "action": "do_nothing", "decision_id": "dec_local_ok"}) as mock_studio,
            patch.object(H, "sync") as mock_hl_sync,
        ):
            out = LE.publish_life_plan({"enabled": True}, live_state, True)
        self.assertTrue(out["result_ok"])
        mock_studio.assert_called_once()
        mock_hl_sync.assert_not_called()
        plan_packet = json.loads((self.base / ".life_plan.json").read_text(encoding="utf-8"))
        self.assertEqual(plan_packet["home_life"]["status"], "write_home_disabled")
        self.assertEqual(plan_packet["studio"]["decision_id"], "dec_local_ok")


if __name__ == "__main__":
    unittest.main()
