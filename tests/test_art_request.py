"""Private studio decisions. No live bridge, API, prompts or user data."""
import json
from unittest.mock import patch

from test_room_freedom import RoomFixture
from test_owner_goal import store
import autonomous_studio as studio
from studio import art_request


class ArtRequest(RoomFixture):
    def setUp(self):
        super().setUp()
        self.view = dict(available=True, state="empty", text="", id="", rev=0)
        self.choice = dict(op="ask", text="可以给我一张云的照片吗？")

    def decide(self, choice=None, action="keep_current"):
        def choose(prompt, payload):
            self.payloads.append(payload)
            return dict(action=action, art_request=choice)
        with patch.object(art_request.kitchen, "prepare", return_value=(
                {"kitchen_key": "test"}, {"available": True, "art_request": self.view})):
            return studio.step(data_dir=self.base, apply_to_room=True, trigger="scheduled_heartbeat",
                               llm_callable=choose, http_callable=self.bridge)

    def bridge(self, method, path, body):
        if path == "/kitchen":
            self.posts.append((path, body))
            return {"ok": True}
        return super().bridge(method, path, body)

    def requests(self):
        return [body for path, body in self.posts if path == "/kitchen" and body["op"] == "art_request"]

    def test_explicit_ask_separate_from_goal(self):
        goal = self.base / ".owner_goal/request.json"
        store(goal, dict(id="a"*32, state="open", kind="custom", text="试做一张椅子"))
        before = goal.read_bytes()
        record = self.decide(dict(self.choice, id="wrong", rev=77))
        self.assertTrue(record["ok"])
        self.assertEqual(len(self.payloads), 1)
        payload = self.payloads[0]
        self.assertEqual(payload["owner_goal"]["text"], "试做一张椅子")
        self.assertNotIn("art_request", payload["kitchen"])
        self.assertEqual(payload["art_request"], {"state": "empty", "text": ""})
        self.assertEqual(self.requests()[0]["order"], dict(self.choice, id="", rev=0))
        self.assertEqual(self.requests()[0]["decision"], record["decision_id"])
        self.assertEqual(goal.read_bytes(), before)
        self.assertFalse(goal.with_name("progress.json").exists())
        for log in self.base.glob("*.jsonl"):
            self.assertNotIn(self.choice["text"], log.read_text())

    def test_no_request_or_error_never_posts(self):
        self.decide()
        for choice in (1, {}, {"op": "provided"}, dict(self.choice, text="看 /Users/example/file"),
                       dict(self.choice, text="a"*61), dict(self.choice, text="a\nb")):
            self.decide(choice)
        self.decide(self.choice, "paint_canvas")
        self.assertEqual(self.requests(), [])

    def test_private_context(self):
        for update in (dict(autonomy_paused=True), dict(silent_mode={"active": True}),
                       dict(active_room_id="bathroom")):
            self.assertIsNone(art_request.prepare(self.base, dict(self.state(), **update), self.view, {}))
        store(self.base / ".window/state.json", dict(closed=True, rev=1, spans=[]))
        self.decide(self.choice)
        self.assertNotIn("art_request", self.payloads[-1])
        self.assertEqual(self.requests(), [])

    def test_deferred_then_withdraw(self):
        self.view.update(id="f"*32, rev=3, state="later", text=self.choice["text"])
        self.decide()
        self.assertEqual(self.requests(), [])
        self.decide({"op":"withdraw"})
        self.assertEqual(self.requests()[0]["order"], {"id":"f"*32,"rev":3,"op":"withdraw"})
