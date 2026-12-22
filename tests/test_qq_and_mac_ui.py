"""Isolated tests for QQ private-chat safety gates, resend locks, and generic Mac UI transfer (TextEdit)."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import dialogue_projects
import mac_ui_bridge
import mac_workspace
import qq_bridge


class FakeQQBackend:
    def __init__(self, obs: dict, send_result: dict | None = None, post_obs: dict | None = None):
        self.obs = obs
        self.send_result = send_result or {"ok": True}
        self.post_obs = post_obs
        self.calls = 0
        self.sent_texts = []

    def check_permissions(self) -> dict:
        return {"ok": True, "accessibility_trusted": True, "automation_granted": True, "missing_permissions": []}

    def observe_chat(self, expected_remark: str, account_hint: str = "", **kwargs) -> dict:
        self.calls += 1
        self.last_account_hint = account_hint
        if self.calls >= 2 and self.post_obs is not None:
            return self.post_obs
        return self.obs

    def send_text(self, text: str, expected_remark: str, account_hint: str = "") -> dict:
        self.sent_texts.append(text)
        self.last_send_account_hint = account_hint
        return self.send_result


class FakeTextEditBackend:
    def check_permissions(self) -> dict:
        return {"ok": True, "accessibility_trusted": True, "automation_granted": True, "missing_permissions": []}

    def observe_app(self, app_name: str) -> dict:
        return {"ok": True, "app": app_name, "running": True, "frontmost": True, "windows": ["Untitled"]}

    def textedit_write_and_reopen(self, file_path: Path, content: str) -> dict:
        file_path.write_text(content, encoding="utf-8")
        readback = file_path.read_text(encoding="utf-8")
        return {
            "ok": readback == content,
            "execution_status": "verified_reopened" if readback == content else "readback_mismatch",
            "readback_len": len(readback),
        }


class QQAndMacUITest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.base = Path(d.name)
        self.ws = self.base / "mac_ws"
        mac_workspace.ensure_workspace(self.ws)
        qq_bridge.save_qq_binding({
            "enabled": True,
            "paused": False,
            "owner_remark": "TestOwner",
            "account_hint": "Kuangquanshui",
            "allow_group_chats": False,
            "max_text_len": 120,
        }, self.base)

    def _valid_obs(self, **overrides):
        base = {
            "ok": True,
            "own_account": True,
            "is_group_chat": False,
            "duplicate_contact_match": False,
            "chat_target_ambiguous": False,
            "contact_remark": "TestOwner",
            "window_focused": True,
            "editor_text": "",
            "send_error_visible": False,
            "recent_messages": [],
        }
        base.update(overrides)
        return base

    def test_wrong_contact_group_account_focus_and_draft_gates(self):
        # Wrong contact
        r = qq_bridge.qq_send_message("你好", backend=FakeQQBackend(self._valid_obs(contact_remark="Stranger")), data_dir=self.base)
        self.assertFalse(r["ok"])
        self.assertEqual(r["execution_status"], "contact_unverified")
        # Duplicate remark ambiguity
        r = qq_bridge.qq_send_message("你好", backend=FakeQQBackend(self._valid_obs(duplicate_contact_match=True)), data_dir=self.base)
        self.assertEqual(r["execution_status"], "contact_unverified")
        # Group chat blocked
        r = qq_bridge.qq_send_message("你好", backend=FakeQQBackend(self._valid_obs(is_group_chat=True)), data_dir=self.base)
        self.assertEqual(r["execution_status"], "group_chat_blocked")
        # Account mismatch
        r = qq_bridge.qq_send_message("你好", backend=FakeQQBackend(self._valid_obs(own_account=False)), data_dir=self.base)
        self.assertEqual(r["execution_status"], "account_mismatch")
        # Focus lost
        r = qq_bridge.qq_send_message("你好", backend=FakeQQBackend(self._valid_obs(window_focused=False)), data_dir=self.base)
        self.assertEqual(r["execution_status"], "focus_lost")
        # Draft preserved (non-empty input box)
        r = qq_bridge.qq_send_message("你好", backend=FakeQQBackend(self._valid_obs(editor_text="主人正在打一半的字")), data_dir=self.base)
        self.assertEqual(r["execution_status"], "draft_preserved")

    def test_timeout_unknown_outcome_blocks_blind_resend_across_restart(self):
        # 1) Timeout during send -> unknown_outcome persisted in pending_outbox
        be_timeout = FakeQQBackend(self._valid_obs(), send_result={"ok": False, "execution_status": "timeout", "error": "net delay"})
        r1 = qq_bridge.qq_send_message("刚刚画完两笔", decision_id="dec_1", backend=be_timeout, data_dir=self.base)
        self.assertFalse(r1["ok"])
        self.assertEqual(r1["execution_status"], "unknown_outcome")

        # 2) Simulated restart: second send MUST be blocked until re-observed!
        be_ok = FakeQQBackend(self._valid_obs())
        r2 = qq_bridge.qq_send_message("刚刚画完两笔", decision_id="dec_2", backend=be_ok, data_dir=self.base)
        self.assertFalse(r2["ok"])
        self.assertEqual(r2["execution_status"], "blocked_pending_unknown_outcome")
        self.assertEqual(be_ok.sent_texts, [])

        # 3) Re-observe sees the self bubble actually landed -> resolves pending lock!
        obs_landed = self._valid_obs(recent_messages=[{"sender": "self", "text": "刚刚画完两笔", "ts": "17:20"}])
        sync = qq_bridge.qq_observe_and_sync(backend=FakeQQBackend(obs_landed), data_dir=self.base, forward_to_dialogue=False)
        self.assertTrue(sync["ok"])
        self.assertEqual(sync["resolved_pending_outbox"]["status"], "ui_confirmed_sent")
        self.assertFalse(sync["has_pending_unknown"])

    def test_dedup_no_self_reply_quoted_forwarded_and_no_restart_replay(self):
        # First call establishes baseline (must NOT treat old visible history as new incoming messages!)
        old_history = [{"sender": "owner", "text": "昨天的旧消息", "ts": "昨天 14:26"}]
        r0 = qq_bridge.qq_observe_and_sync(
            backend=FakeQQBackend(self._valid_obs(recent_messages=old_history)),
            data_dir=self.base,
            workspace_root=self.ws,
            forward_to_dialogue=False,
        )
        self.assertTrue(r0["ok"])
        self.assertEqual(r0["execution_status"], "baseline_initialized")
        self.assertEqual(r0["new_owner_messages_count"], 0)

        # Next observation adds 1 self bubble + 1 new quoted owner message
        msgs = old_history + [
            {"sender": "self", "text": "我自己发的消息", "ts": "17:20"},
            {"sender": "owner", "text": "收到啦，画得真好", "ts": "17:21", "is_quoted": True, "is_forwarded": False},
        ]
        seen_calls = []
        def mock_llm(_sys, payload):
            seen_calls.append(payload)
            return {"classification": "casual_chat", "should_reply": False, "reply_text": "", "project_action": "none"}

        r1 = qq_bridge.qq_observe_and_sync(
            backend=FakeQQBackend(self._valid_obs(recent_messages=msgs)),
            data_dir=self.base,
            workspace_root=self.ws,
            llm_callable=mock_llm,
        )
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["new_owner_messages_count"], 1)
        self.assertTrue(seen_calls[0]["is_quoted"])

        # Restart replay check: same messages must NOT trigger again!
        r2 = qq_bridge.qq_observe_and_sync(
            backend=FakeQQBackend(self._valid_obs(recent_messages=msgs)),
            data_dir=self.base,
            workspace_root=self.ws,
            llm_callable=mock_llm,
        )
        self.assertEqual(r2["new_owner_messages_count"], 0)
        self.assertEqual(len(seen_calls), 1)

    def test_counterexample_repeated_identical_owner_text_with_empty_ts_is_not_dropped(self):
        # Establish baseline with 1 empty-ts message "在吗"
        m1 = [{"sender": "owner", "text": "在吗", "ts": ""}]
        r0 = qq_bridge.qq_observe_and_sync(
            backend=FakeQQBackend(self._valid_obs(recent_messages=m1)),
            data_dir=self.base,
            forward_to_dialogue=False,
        )
        self.assertEqual(r0["execution_status"], "baseline_initialized")
        self.assertEqual(r0["new_owner_messages_count"], 0)

        # Owner sends the EXACT SAME text "在吗" again with empty ts="" -> MUST be detected as 1 new message!
        m2 = [{"sender": "owner", "text": "在吗", "ts": ""}, {"sender": "owner", "text": "在吗", "ts": ""}]
        be2 = FakeQQBackend(self._valid_obs(recent_messages=m2))
        r1 = qq_bridge.qq_observe_and_sync(
            backend=be2,
            data_dir=self.base,
            forward_to_dialogue=False,
        )
        self.assertTrue(r1["ok"])
        self.assertEqual(r1["new_owner_messages_count"], 1)
        self.assertEqual(be2.last_account_hint, "Kuangquanshui")

    def test_silence_dnd_pause_takeover_and_confirmed_send(self):
        # Silence respected
        r_sil = qq_bridge.qq_send_message("在吗", silent_active=True, backend=FakeQQBackend(self._valid_obs()), data_dir=self.base)
        self.assertEqual(r_sil["execution_status"], "silent_respected")
        # Owner DND respected
        dialogue_projects.set_owner_presence("dnd", self.base)
        r_dnd = qq_bridge.qq_send_message("在吗", backend=FakeQQBackend(self._valid_obs()), data_dir=self.base)
        self.assertEqual(r_dnd["execution_status"], "deferred_owner_dnd")
        dialogue_projects.set_owner_presence("available", self.base)
        # One-click owner takeover blocks send
        mac_ui_bridge.set_automation_control(owner_takeover=True, data_dir=self.base)
        r_tk = qq_bridge.qq_send_message("在吗", backend=FakeQQBackend(self._valid_obs()), data_dir=self.base)
        self.assertEqual(r_tk["execution_status"], "paused_or_takeover")
        mac_ui_bridge.set_automation_control(owner_takeover=False, data_dir=self.base)

        # Confirmed send with post-send bubble readback
        be = FakeQQBackend(
            obs=self._valid_obs(),
            send_result={"ok": True},
            post_obs=self._valid_obs(recent_messages=[{"sender": "self", "text": "今天窗外云很亮", "ts": "17:22"}]),
        )
        r_ok = qq_bridge.qq_send_message("今天窗外云很亮", decision_id="dec_ok", backend=be, data_dir=self.base)
        self.assertTrue(r_ok["ok"], r_ok)
        self.assertEqual(r_ok["execution_status"], "ui_confirmed_sent")
        # Skills log must NOT leak raw chat text or contact remark
        skills_text = (self.base / "mac_ui_skills.jsonl").read_text(encoding="utf-8")
        self.assertNotIn("今天窗外云很亮", skills_text)
        self.assertNotIn("TestOwner", skills_text)

    def test_textedit_workspace_transfer_and_jail(self):
        be = FakeTextEditBackend()
        r = mac_ui_bridge.textedit_workspace_transfer(
            "notes/transfer_check.txt", "矿泉水的测试笔记",
            workspace_root=self.ws, backend=be, data_dir=self.base,
        )
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["execution_status"], "verified_reopened")
        self.assertTrue((self.ws / "workspace" / "notes" / "transfer_check.txt").exists())
        # Path traversal outside independent workspace must be rejected
        with self.assertRaises(ValueError):
            mac_ui_bridge.textedit_workspace_transfer("../../escape.txt", "bad", workspace_root=self.ws, backend=be, data_dir=self.base)

    def test_counterexample_old_same_text_bubble_never_marks_ui_confirmed_sent(self):
        # Codex Round 29 counterexample: only an OLD same-text self bubble exists before & after send -> MUST NOT return ui_confirmed_sent!
        old_bubble = [{"sender": "self", "text": "画完啦", "ts": "17:00"}]
        be_unchanged = FakeQQBackend(
            obs=self._valid_obs(recent_messages=old_bubble),
            send_result={"ok": True},
            post_obs=self._valid_obs(recent_messages=old_bubble),
        )
        r = qq_bridge.qq_send_message("画完啦", decision_id="dec_ce_old", backend=be_unchanged, data_dir=self.base)
        self.assertFalse(r["ok"])
        self.assertEqual(r["execution_status"], "unknown_outcome")

        # Re-observing the SAME old bubble must NOT falsely resolve the pending outbox!
        sync_still_old = qq_bridge.qq_observe_and_sync(
            backend=FakeQQBackend(self._valid_obs(recent_messages=old_bubble)),
            data_dir=self.base,
            forward_to_dialogue=False,
        )
        self.assertTrue(sync_still_old["ok"])
        self.assertIsNone(sync_still_old["resolved_pending_outbox"])
        self.assertTrue(sync_still_old["has_pending_unknown"])

        # Only when a SECOND (strictly new) bubble appears does it resolve!
        two_bubbles = [
            {"sender": "self", "text": "画完啦", "ts": "17:00"},
            {"sender": "self", "text": "画完啦", "ts": "17:35"},
        ]
        sync_new = qq_bridge.qq_observe_and_sync(
            backend=FakeQQBackend(self._valid_obs(recent_messages=two_bubbles)),
            data_dir=self.base,
            forward_to_dialogue=False,
        )
        self.assertTrue(sync_new["ok"])
        self.assertEqual(sync_new["resolved_pending_outbox"]["status"], "ui_confirmed_sent")
        self.assertFalse(sync_new["has_pending_unknown"])

    def test_studio_qq_send_owner_respects_room_silent_mode_and_autonomy_paused(self):
        import autonomous_studio as studio
        (self.base / "room_layout.json").write_text(json.dumps({"grid_size": [10, 10], "layout_version": 1, "items": []}))
        r_sil = studio.step(
            apply_to_room=True,
            data_dir=self.base,
            workspace_root=self.ws,
            http_callable=lambda m, p, b=None: {
                "ok": True,
                "room_layout": {"grid_size": [10, 10], "layout_version": 1, "items": []},
                "silent_mode": {"active": True},
                "autonomy_paused": False,
            },
            llm_callable=lambda *_: {"action": "qq_send_owner", "text": "测试沉默拦截"},
            trigger="ce_studio_silent",
        )
        self.assertFalse(r_sil["ok"])
        self.assertEqual(r_sil["execution_status"], "silent_respected")

        r_pause = studio.step(
            apply_to_room=True,
            data_dir=self.base,
            workspace_root=self.ws,
            http_callable=lambda m, p, b=None: {
                "ok": True,
                "room_layout": {"grid_size": [10, 10], "layout_version": 1, "items": []},
                "silent_mode": {"active": False},
                "autonomy_paused": True,
            },
            llm_callable=lambda *_: {"action": "qq_send_owner", "text": "测试暂停拦截"},
            trigger="ce_studio_paused",
        )
        self.assertFalse(r_pause["ok"])
        self.assertEqual(r_pause["execution_status"], "paused_or_takeover")

    def test_counterexample_scroll_up_back_down_shrink_and_reorder_never_replay_history(self):
        msg_a = {"sender": "owner", "text": "历史消息A", "ts": "10:00"}
        msg_b = {"sender": "owner", "text": "消息B", "ts": "11:00"}
        msg_c = {"sender": "owner", "text": "消息C", "ts": "12:00"}
        msg_d = {"sender": "owner", "text": "真正的新消息D", "ts": "13:00"}

        # 1) Baseline [B, C]
        r0 = qq_bridge.qq_observe_and_sync(backend=FakeQQBackend(self._valid_obs(recent_messages=[msg_b, msg_c])), data_dir=self.base, forward_to_dialogue=False)
        self.assertEqual(r0["execution_status"], "baseline_initialized")

        # 2) Scroll UP to [A, B] -> A is older history, MUST NOT be treated as new!
        r_up = qq_bridge.qq_observe_and_sync(backend=FakeQQBackend(self._valid_obs(recent_messages=[msg_a, msg_b])), data_dir=self.base, forward_to_dialogue=False)
        self.assertTrue(r_up["ok"])
        self.assertEqual(r_up["scroll_state"], "scrolled_up_history")
        self.assertEqual(r_up["new_owner_messages_count"], 0)

        # 3) Scroll BACK DOWN to [B, C] -> MUST NOT replay C!
        r_down = qq_bridge.qq_observe_and_sync(backend=FakeQQBackend(self._valid_obs(recent_messages=[msg_b, msg_c])), data_dir=self.base, forward_to_dialogue=False)
        self.assertEqual(r_down["scroll_state"], "unchanged")
        self.assertEqual(r_down["new_owner_messages_count"], 0)

        # 4) Window shrink [B, C] -> [C] -> 0 new messages
        r_shr = qq_bridge.qq_observe_and_sync(backend=FakeQQBackend(self._valid_obs(recent_messages=[msg_c])), data_dir=self.base, forward_to_dialogue=False)
        self.assertEqual(r_shr["scroll_state"], "window_shrunk")
        self.assertEqual(r_shr["new_owner_messages_count"], 0)

        # 5) Reorder of known messages [C, B, A] -> 0 new messages
        r_reo = qq_bridge.qq_observe_and_sync(backend=FakeQQBackend(self._valid_obs(recent_messages=[msg_c, msg_b, msg_a])), data_dir=self.base, forward_to_dialogue=False)
        self.assertEqual(r_reo["scroll_state"], "reordered_known")
        self.assertEqual(r_reo["new_owner_messages_count"], 0)

        # 6) Genuinely new message D arrives at bottom [C, D] -> detected as 1 new message!
        r_new = qq_bridge.qq_observe_and_sync(backend=FakeQQBackend(self._valid_obs(recent_messages=[msg_c, msg_d])), data_dir=self.base, forward_to_dialogue=False)
        self.assertEqual(r_new["scroll_state"], "appended")
        self.assertEqual(r_new["new_owner_messages_count"], 1)

    def test_receive_to_llm_reply_dispatches_to_same_qq_dm_without_duplicate(self):
        # Establish baseline
        base_msgs = [{"sender": "self", "text": "早安", "ts": "09:00"}]
        qq_bridge.qq_observe_and_sync(backend=FakeQQBackend(self._valid_obs(recent_messages=base_msgs)), data_dir=self.base, forward_to_dialogue=False)

        incoming = base_msgs + [{"sender": "owner", "text": "在画什么呀？", "ts": "17:55"}]
        after_reply = incoming + [{"sender": "self", "text": "在画清晨露珠，还差两笔高光。", "ts": "17:56"}]

        class SequenceQQBackend(FakeQQBackend):
            def observe_chat(self, expected_remark: str, account_hint: str = "", **kwargs) -> dict:
                self.calls += 1
                # Call 1 (observe incoming) & Call 2 (pre-send check) see incoming; Call 3 (post-send) sees after_reply
                if self.calls >= 3:
                    return self.post_obs
                return self.obs

        be = SequenceQQBackend(obs=self._valid_obs(recent_messages=incoming), post_obs=self._valid_obs(recent_messages=after_reply))
        r = qq_bridge.qq_observe_and_sync(
            decision_id="dec_reply_pipe",
            auto_dispatch_reply=True,
            backend=be,
            data_dir=self.base,
            workspace_root=self.ws,
            llm_callable=lambda *_: {
                "classification": "casual_chat",
                "should_reply": True,
                "reply_text": "在画清晨露珠，还差两笔高光。",
                "project_action": "none",
            },
        )
        self.assertTrue(r["ok"], r)
        self.assertEqual(be.sent_texts, ["在画清晨露珠，还差两笔高光。"])
        self.assertEqual(r["reply_deliveries"][0]["status"], "ui_confirmed_sent")
        # Round 33 #3 regression: sent_count MUST NOT be overwritten back to 0!
        self.assertEqual(qq_bridge.load_qq_state(self.base)["sent_count"], 1)
        # Ensure dialogue_inbox.jsonl has only 1 AI reply (no dual-side duplicate!)
        inbox = dialogue_projects.list_dialogue(limit=10, data_dir=self.base)
        ai_msgs = [m for m in inbox if m.get("sender") == "kuangquanshui"]
        self.assertEqual(len(ai_msgs), 1)

    def test_background_perception_detects_unread_badge_and_deduplicates(self):
        class PeekBackend(FakeQQBackend):
            def peek_chat(self, expected_remark: str, account_hint: str = "") -> dict:
                return self.obs

        peek_obs = self._valid_obs(
            qq_window_state="other_chat_selected",
            contact_remark="OtherPerson",
            sidebar_unread_count=2,
            sidebar_preview="在吗？",
        )
        p1 = qq_bridge.qq_perceive_background(backend=PeekBackend(peek_obs), data_dir=self.base)
        self.assertTrue(p1["ok"] and p1["new_event"])
        self.assertEqual(p1["event"]["kind"], "unread_badge_detected")
        # Second peek with same unread state must deduplicate (no repeated nagging!)
        p2 = qq_bridge.qq_perceive_background(backend=PeekBackend(peek_obs), data_dir=self.base)
        self.assertTrue(p2["ok"])
        self.assertFalse(p2["new_event"])
        self.assertEqual(p2["execution_status"], "already_pending")

    def test_counterexample_top_timestamp_scrolls_off_screen_still_detects_new_message(self):
        # Real QQ 7.0.4 behavior: floating timestamp '14:51' scrolls off top when new '18:00' message arrives
        before = [
            {"sender": "owner", "text": "旧消息1", "ts": "14:51"},
            {"sender": "owner", "text": "旧消息2", "ts": "14:51"},
            {"sender": "self", "text": "我的回复", "ts": "17:01"},
        ]
        after = [
            {"sender": "owner", "text": "旧消息2", "ts": ""},
            {"sender": "self", "text": "我的回复", "ts": "17:01"},
            {"sender": "owner", "text": "新来的消息", "ts": "18:00"},
        ]
        qq_bridge.qq_observe_and_sync(backend=FakeQQBackend(self._valid_obs(recent_messages=before)), data_dir=self.base, forward_to_dialogue=False)
        r = qq_bridge.qq_observe_and_sync(backend=FakeQQBackend(self._valid_obs(recent_messages=after)), data_dir=self.base, forward_to_dialogue=False)
        self.assertTrue(r["ok"])
        self.assertEqual(r["scroll_state"], "appended")
        self.assertEqual(r["new_owner_messages_count"], 1)

    def test_defer_persists_merges_new_messages_revisits_and_dock_badge_minimized(self):
        class PeekBackend(FakeQQBackend):
            def peek_chat(self, expected_remark: str, account_hint: str = "") -> dict:
                return self.obs

        # 1) Minimized QQ with Dock unread badge is perceived honestly
        dock_obs = {"ok": False, "qq_window_state": "minimized_with_dock_badge", "dock_unread_count": 1}
        p_dock = qq_bridge.qq_perceive_background(backend=PeekBackend(dock_obs), data_dir=self.base)
        self.assertTrue(p_dock["ok"] and p_dock["new_event"])
        self.assertEqual(p_dock["event"]["kind"], "dock_unread_badge_detected")

        # 2) Model explicitly defers checking for 15 minutes
        d_res = qq_bridge.qq_defer_or_silence("defer", defer_minutes=15, reason="先把画收尾", decision_id="dec_def1", data_dir=self.base)
        self.assertTrue(d_res["ok"])
        self.assertEqual(d_res["execution_status"], "model_deferred")
        self.assertTrue(d_res["revisit_after"])

        # Same Dock badge count while deferred must NOT nag again!
        p_same = qq_bridge.qq_perceive_background(backend=PeekBackend(dock_obs), data_dir=self.base)
        self.assertFalse(p_same["new_event"])
        self.assertEqual(p_same["execution_status"], "already_tracked")

        # 3) A NEW message arrives (badge increases to 2) -> merges into deferred event cleanly!
        dock_obs2 = {"ok": False, "qq_window_state": "minimized_with_dock_badge", "dock_unread_count": 2}
        p_merge = qq_bridge.qq_perceive_background(backend=PeekBackend(dock_obs2), data_dir=self.base)
        self.assertTrue(p_merge["ok"] and p_merge["new_event"])
        self.assertEqual(p_merge["execution_status"], "merged_into_deferred")
        self.assertEqual(p_merge["event"]["message_count"], 3)

        # 4) Defer again and simulate revisit_after elapsed -> transitions back to pending (revisit_due=True)
        qq_bridge.qq_defer_or_silence("defer", defer_minutes=5, reason="稍后再看", decision_id="dec_def2", data_dir=self.base)
        evs = qq_bridge.load_perception_events(self.base)
        evs[-1]["revisit_after"] = "2020-01-01T00:00:00"
        qq_bridge.save_perception_events(evs, self.base)
        p_due = qq_bridge.qq_perceive_background(
            backend=PeekBackend(self._valid_obs(qq_window_state="other_chat_selected", sidebar_unread_count=0)),
            data_dir=self.base,
        )
        self.assertTrue(p_due["ok"] and p_due["new_event"])
        self.assertEqual(p_due["execution_status"], "deferred_revisit_due")
        self.assertTrue(p_due["event"]["revisit_due"])


if __name__ == "__main__":
    unittest.main()
