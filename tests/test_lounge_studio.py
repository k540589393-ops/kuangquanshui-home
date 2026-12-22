"""Synthetic lounge decisions and receipts. No live credentials, model or room."""

from dataclasses import replace
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))

import autonomous_studio
import home_rooms
from studio import activity, kitchen, rooms
from studio.context import ActionContext


class LoungeStudioTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.base = root / "data"
        sample = root / "sample.json"
        sample.write_text(json.dumps(home_rooms.example_layout()))
        index = home_rooms.export_home(sample, self.base)
        self.layout = rooms.read_layout(self.base, "main_room", index["rooms"]["main_room"])
        self.state = {
            "ok": True, "active_room_id": "main_room", "character_grid": index["character_pose"]["grid"],
            "room_layout": self.layout, "world_version": index["world_version"], "walking": False,
            "autonomy_paused": False, "activity_in_progress": False, "room_pid": 19, "kitchen_available": True,
        }
        self.auth = {"room_pid": 19, "kitchen_key": "a1" * 32}
        self.session = self.base / ".kitchen" / "session"
        self.session.parent.mkdir()
        self.session.write_text(self.auth["kitchen_key"])
        self.posts = []
        self.view = {"available": True, "rev": 1, "memories": [{"id": "m1", "resident_note": "PRIVATE_NOTE"}]}
        self.check_ok = True
        self.ctx = ActionContext(
            base_dir=self.base, ws_root=root / "workspace", now_iso="2026-12-21T08:30:00", decision_id="test",
            action="daily_activity", thought="", layout=self.layout, current_canvas={}, active_project={},
            is_isolated=True, apply_to_room=True, http_fn=self.bridge, observed_room="main_room",
            observed_grid=self.state["character_grid"], kitchen_pid=19,
        )

    def bridge(self, method, path, body):
        if method == "GET":
            self.assertEqual(path, "/state")
            return self.state.copy()
        self.assertEqual(method, "POST")
        self.posts.append((path, body))
        if path == "/kitchen":
            for key, value in self.auth.items():
                self.assertEqual(body[key], value)
            if body["op"] == "context":
                return {"ok": True, "view": {"available": True, "lounge": self.view}}
            if body["op"] == "lounge_check":
                return {"ok": self.check_ok}
            self.assertEqual(body["op"], "lounge")
            return {"ok": True}
        if path == "/use_furniture":
            return {"ok": True, "active_room_id": "main_room", "item_id": body["item_id"],
                    "decision_id": body["decision_id"], "arrived": False}
        self.assertEqual(path, "/hold_decision")
        return {"ok": True}

    def choose(self, plan, trigger="scheduled_heartbeat"):
        observed = []

        def synthetic(prompt, payload):
            observed.append(payload)
            return dict(plan)

        self.posts.clear()
        result = autonomous_studio.step(
            data_dir=self.base, workspace_root=self.ctx.ws_root, apply_to_room=True, llm_callable=synthetic,
            http_callable=self.bridge, trigger=trigger, now_iso_override=self.ctx.now_iso,
        )
        self.assertEqual(len(observed), 1, result)
        return observed[0], result

    def test_only_explicit_authenticated_choice_can_express_without_movement(self):
        choice = {"action": "express", "feeling": "好奇"}
        plan = {"action": "keep_current", "lounge": choice}
        payload, result = self.choose(plan, trigger="manual")
        self.assertNotIn("lounge", payload)
        self.assertEqual([p for p, _ in self.posts], ["/hold_decision"])
        payload, result = self.choose({"action": "keep_current"})
        self.assertEqual(payload["lounge"], self.view)
        self.assertNotIn("lounge", payload["kitchen"])
        self.assertNotIn(self.auth["kitchen_key"], json.dumps(payload))
        self.assertEqual([b.get("op") for _, b in self.posts], ["context", None])
        _, result = self.choose(plan)
        self.assertTrue(result["ok"], result)
        self.assertEqual([p for p, _ in self.posts], ["/kitchen", "/kitchen", "/hold_decision"])
        self.assertEqual(self.posts[1][1], {**self.auth, "op": "lounge", "order": {**choice, "rev": 1}})
        self.session.unlink()
        payload, _ = self.choose(plan)
        self.assertNotIn("lounge", payload)
        self.assertEqual([p for p, _ in self.posts], ["/hold_decision"])

    def test_private_cards_never_become_history_or_turn_into_other_actions(self):
        choice = {"action": "note", "id": "m1", "text": "PRIVATE_REPLY"}
        _, result = self.choose({"action": "do_nothing", "lounge": choice})
        self.assertEqual(self.posts[1][1]["order"], {**choice, "rev": 1})
        for value in ("PRIVATE_NOTE", "PRIVATE_REPLY", self.auth["kitchen_key"]):
            self.assertNotIn(value, json.dumps(result))
            for log in ("studio_history.jsonl", "decision_trace.jsonl"):
                self.assertNotIn(value, (self.base / log).read_text())
        _, result = self.choose({"action": "unknown", "lounge": choice})
        self.assertFalse(result["ok"])
        self.assertEqual([b.get("op") for _, b in self.posts], ["context"])

    def test_choice_cannot_spoof_an_author_version_or_physical_action(self):
        choice = {"action": "express", "feeling": "开心"}
        kitchen.lounge_choice({}, self.view, self.bridge, choice)
        kitchen.lounge_choice(self.auth, {"available": False, "rev": 1}, self.bridge, choice)
        kitchen.lounge_choice(self.auth, {"available": "yes", "rev": 1}, self.bridge, choice)
        kitchen.lounge_choice(self.auth, {"available": True, "rev": True}, self.bridge, choice)
        for extra in ({"rev": 2}, {"rev": True}, {"rev": 1.0}, {"text": "PRIVATE_NOTE"},
                      {"feeling": "自定义内容"}, {"feeling": None}, {"feeling": ["开心"]},
                      {"author": "resident"}, {"author": "guest"}, {"op": "lounge_check"},
                      {"action": "sit"}, {"action": "play"}, {"action": "feed"}, {"action": "sip"}):
            kitchen.lounge_choice(self.auth, self.view, self.bridge, {**choice, **extra})
        self.assertEqual(self.posts, [])
        for feeling in ("开心", "好奇", "放松", "想安静", "有点累"):
            order = {"action": "express", "feeling": feeling, "rev": 1}
            kitchen.lounge_choice(self.auth, self.view, self.bridge, order)
            self.assertEqual(self.posts[-1][1]["order"], order)

    def test_preflight_requires_current_process_session_and_matching_fixture(self):
        for ctx in (replace(self.ctx, kitchen_pid=20), replace(self.ctx, kitchen_pid=None),
                    replace(self.ctx, decision_id=""), replace(self.ctx, apply_to_room=False)):
            self.assertEqual(kitchen.lounge_request(ctx, self.state, "sunny_cat", "cat_feed"),
                             ({}, "lounge_unavailable"))
        for changes in ({"autonomy_paused": True}, {"kitchen_available": False}):
            self.assertEqual(kitchen.lounge_request(self.ctx, {**self.state, **changes}, "sunny_cat", "cat_feed"),
                             ({}, "lounge_unavailable"))
        self.assertEqual(kitchen.lounge_request(self.ctx, self.state, "lounge_sofa", "cat_feed"),
                         ({}, "lounge_unavailable"))
        self.session.write_text("not-a-session")
        self.assertEqual(kitchen.lounge_request(self.ctx, self.state, "sunny_cat", "cat_play"),
                         ({}, "lounge_unavailable"))
        self.assertEqual(self.posts, [])

    def test_wrong_furniture_mode_room_pause_and_refused_checks_never_move(self):
        for item, mode, room in (("lounge_sofa", "cat_feed", "main_room"),
                                 ("sunny_cat", "tea_sip", "main_room"),
                                 ("bed", "cat_play", "bedroom"),
                                 ("sunny_cat", "cat_feed", "kitchen"),
                                 ("missing", "lounge_sit", "main_room")):
            result = activity.daily_activity(self.ctx, {"room_id": room, "item_id": item, "interaction_mode": mode})
            self.assertFalse(result.outcome["ok"], (item, mode, result))
        plan = {"room_id": "main_room", "item_id": "sunny_cat", "interaction_mode": "cat_feed"}
        for ctx in (replace(self.ctx, autonomy_paused=True), replace(self.ctx, apply_to_room=False),
                    replace(self.ctx, kitchen_pid=20)):
            self.assertFalse(activity.daily_activity(ctx, plan).outcome["ok"])
        self.assertEqual(self.posts, [])
        self.check_ok = False
        result = activity.daily_activity(self.ctx, plan)
        self.assertEqual(result.outcome["execution_status"], "lounge_unavailable")
        self.assertEqual([b.get("op") for _, b in self.posts], ["lounge_check"])

    def test_each_physical_action_checks_before_moving_and_acceptance_is_not_arrival(self):
        for mode, kind in (("lounge_sit", "lounge_sofa"), ("tea_sip", "lounge_sofa"),
                           ("cat_play", "sunny_cat"), ("cat_feed", "sunny_cat")):
            self.posts.clear()
            item = rooms.fixture_id(self.layout, kind)
            result = activity.daily_activity(self.ctx, {"item_id": item, "interaction_mode": mode})
            self.assertTrue(result.outcome["ok"], result)
            self.assertFalse(result.outcome["room_receipt"]["arrived"])
            self.assertEqual([p for p, _ in self.posts], ["/kitchen", "/use_furniture"])
            self.assertEqual(self.posts[0][1], {**self.auth, "op": "lounge_check", "kind": kind,
                                               "mode": mode, "decision_id": self.ctx.decision_id})
            move = self.posts[1][1]
            self.assertEqual((move["item_id"], move["interaction_mode"]), (item, mode))
            self.assertEqual(move["expected_room_id"], "main_room")
            self.assertEqual(move["kitchen_key"], self.auth["kitchen_key"])
            self.assertNotIn(self.auth["kitchen_key"], json.dumps(result))

    def test_looking_at_the_cat_remains_possible_without_the_new_ledger(self):
        self.session.unlink()
        result = activity.daily_activity(replace(self.ctx, kitchen_pid=None), {"item_id": "sunny_cat"})
        self.assertTrue(result.outcome["ok"])
        self.assertEqual([p for p, _ in self.posts], ["/use_furniture"])
        self.assertEqual(self.posts[0][1]["interaction_mode"], "watch_cat")
        self.assertNotIn("kitchen_key", self.posts[0][1])


if __name__ == "__main__":
    unittest.main()
