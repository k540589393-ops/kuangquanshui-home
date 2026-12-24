"""All decisions, feelings, contacts, and elapsed times below are invented test data."""
import datetime as dt
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_room_freedom import RoomFixture
import autonomous_studio
import life_engine
from studio import needs, need_body
from studio.state import append_jsonl

START = dt.datetime(2026, 12, 20, 11)
ALL = list(needs.KEYS)


class NeedsTest(RoomFixture):
    def setUp(self):
        super().setUp()
        self.path = self.base / ".needs/state.json"
        self.policy = self.base / "needs_policy.json"
        self.now = START
        self.timer = dict(session="first", online_s=0, rest_s=0, room_visit=0, cell_visit=0)
        self.extra = {}

    def allow(self, **cfg):
        self.policy.write_text(json.dumps({"enabled": True, **cfg}))

    def state(self):
        return dict(super().state(), home_live=True, need_clock=dict(self.timer), **self.extra)

    def bridge(self, method, path, body):
        r = super().bridge(method, path, body)
        if path == "/use_furniture":
            it = next(it for it in self.state()["room_layout"]["items"] if it["id"] == body["item_id"])
            r["target_interact_cell"] = it.get("interact_cell", it["grid"])
        return r

    def ledger(self):
        return json.loads(self.path.read_text())

    def tick(self, secs=300, rest=0):
        self.now += dt.timedelta(seconds=secs)
        self.timer["online_s"] += secs
        self.timer["rest_s"] += rest

    def step(self, choice=None, action="do_nothing", trigger="scheduled_heartbeat", **kwargs):
        def choose(prompt, payload):
            self.payloads.append(payload)
            self.assertEqual("life_needs" in payload, needs.PROMPT in prompt)
            if callable(choice):
                return choice(payload)
            return dict(action=action, needs=choice, **kwargs)

        self.posts.clear()
        result = autonomous_studio.step(data_dir=self.base, http_callable=self.bridge,
            llm_callable=choose, trigger=trigger, now_iso_override=self.now.isoformat())
        self.assertTrue(result.get("ok"), result)
        self.assertNotIn("needs", result)
        return result

    def event(self, result, **kwargs):
        o = result["outcome"]
        cell = o["room_receipt"]["target_interact_cell"]
        row = dict(decision_id=result["decision_id"], source="autonomous_studio",
                   event_id="evt_" + result["decision_id"], started=result["timestamp"],
                   ended=self.now.isoformat(), status="completed", outcome="reached",
                   contact=True, reached_target=True, landed=cell, target=cell, room_id=o["room_id"],
                   object_id=o["item_id"], item=o["item_type"], requested=o["interaction_mode"],
                   actual=o["interaction_mode"])
        row.update(kwargs)
        append_jsonl(self.base / ".home_life" / (row["ended"][:10] + ".jsonl"), row)
        return row

    def test_owner_off_manual_silence_refusal_and_restart(self):
        self.step({"participate": ALL})
        self.assertNotIn("life_needs", self.payloads[-1])
        self.allow()
        self.step({"participate": ALL}, trigger="manual")
        self.assertFalse(self.path.parent.exists())
        self.step()
        self.assertEqual(self.ledger()["enabled"], [])
        self.assertEqual(self.payloads[-1]["life_needs"]["participating"], [])
        old = self.path.stat().st_mtime_ns
        self.step()
        self.assertNotIn("life_needs", self.payloads[-1])
        self.assertEqual(old, self.path.stat().st_mtime_ns)
        self.allow(allowed=["fun"], revision=2)
        self.step({"participate": ["energy", "fun"]})
        self.assertEqual(self.ledger()["enabled"], [])
        self.allow(allowed=["energy", "fun"], revision=3)
        self.step({"participate": ["fun"]})
        self.assertEqual(self.ledger()["values"], {})
        self.step({"participate": [], "ratings": {"fun": 99}})
        self.assertEqual(self.ledger()["values"], {})
        self.step()
        self.assertNotIn("life_needs", self.payloads[-1])

    def test_proposal_numbers_after_an_hour_then_meal_and_free_choice_at_zero(self):
        self.allow()
        self.step(dict(participate=ALL, ratings=dict(fun=43, company=54)))
        st = self.ledger()
        st["values"].update(satiety=44, energy=58, cleanliness=68)
        self.path.write_text(json.dumps(st))
        for n in range(12):
            self.tick()
            self.step()
            self.assertEqual([p for p, b in self.posts], ["/hold_decision"])
            if n:
                self.assertEqual(self.payloads[-1]["life_needs"]["changes"], {})
        v = self.ledger()["values"]
        self.assertEqual([round(v[k], 4) for k in ALL], [36, 53, 66, 43, 54])
        meal = self.step(action="daily_activity", room_id="kitchen", item_id="dining_table")
        self.assertAlmostEqual(self.ledger()["values"]["satiety"], 36)
        self.assertIn(meal["decision_id"], self.ledger()["pending"])
        self.event(meal)
        self.event(meal)
        self.step()
        self.assertEqual(self.payloads[-1]["life_needs"]["changes"], {"satiety": "comfortable"})
        self.timer["session"] = "restart"
        self.step()
        self.assertAlmostEqual(self.ledger()["values"]["satiety"], 76)
        st = self.ledger()
        st["values"]["satiety"] = 0
        self.path.write_text(json.dumps(st))
        self.step(action="keep_current")
        self.assertEqual([p for p, b in self.posts], ["/hold_decision"])
        self.assertEqual(self.payloads[-1]["life_needs"]["changes"], {"satiety": "strong"})

    def test_rejected_contacts_and_interrupted_activity_never_credit(self):
        self.allow()
        self.step({"participate": ["satiety"]})
        for change in [dict(actual="cook"), dict(status="interrupted"), dict(contact=1),
                       dict(landed=[2.2, 4]), dict(reached_target=False), dict(source="visitor"),
                       dict(room_id="bathroom"), dict(object_id="stove"), dict(isolated=False)]:
            r = self.step(action="daily_activity", room_id="kitchen", item_id="dining_table")
            self.event(r, **change)
            self.step()
            self.assertEqual(self.ledger()["values"], {"satiety": 85}, change)
        self.step({"participate": []})
        self.assertEqual(self.ledger()["pending"], {})

    def test_effective_rest_and_frozen_time(self):
        self.allow()
        self.step(dict(participate=ALL))
        for _ in range(4):
            self.tick(rest=300)
            needs.observe(self.base, self.state(), self.now.isoformat(), "rest_only", isolated=True)
        self.tick()
        self.step()
        self.assertEqual(self.ledger()["values"], dict(satiety=85, energy=89, cleanliness=85))
        for dt_s, mode in [(300, "freeze"), (300, "active"), (1800, "active"), (-60, "active")]:
            self.tick(dt_s)
            needs.observe(self.base, self.state(), self.now.isoformat(), mode, isolated=True)
        self.timer["session"] = "new"
        self.tick()
        self.step()
        self.assertEqual(self.ledger()["values"], dict(satiety=85, energy=89, cleanliness=85))
        self.allow(enabled=False)
        saved = self.path.read_bytes()
        self.tick()
        self.step()
        self.assertNotIn("life_needs", self.payloads[-1])
        self.assertEqual(saved, self.path.read_bytes())
        self.allow()
        self.tick()
        self.step()
        self.assertEqual(self.ledger()["values"]["energy"], 89)

    def test_real_candidate_requires_feedback_and_is_consumed_once(self):
        self.allow()
        r = self.step(dict(participate=["fun", "company"], ratings=dict(fun=43, company=54)),
                      action="daily_activity", item_id="sunny_cat", interaction_mode="pet_cat")
        self.tick()
        self.event(r, effect="cat_purred_and_nuzzled")
        self.step(dict(feedback=dict(token="forged", enjoyed=True, felt_connected=True)))
        self.assertEqual(self.ledger()["values"], {"fun": 43, "company": 54})
        event = self.payloads[-1]["life_needs"]["experiences"][0]
        self.assertEqual(set(event), {"token", "kind", "timestamp"})
        self.assertEqual(event["kind"], "cat_response")
        feedback = dict(token=event["token"], enjoyed=True, felt_connected=True)
        self.tick()
        self.step(dict(feedback=feedback))
        self.assertEqual(self.ledger()["values"], {"fun": 51, "company": 66})
        self.step(dict(feedback=feedback))
        self.assertEqual(self.payloads[-1]["life_needs"]["experiences"], [])
        self.assertEqual(self.ledger()["values"], {"fun": 51, "company": 66})
        self.step(dict(ratings={"fun": 0, "company": True}))
        self.assertEqual(self.ledger()["values"], {"fun": 0, "company": 66})
        self.assertNotIn(event["token"], (self.base / "studio_history.jsonl").read_text())

    def test_painting_is_optional_and_only_one_rating_per_session(self):
        self.allow()
        self.step(dict(participate=["fun"], ratings=dict(fun=43)),
                  action="paint_canvas", mode="new", artwork_id="my-sea")
        self.tick()
        self.step(action="paint_canvas", mode="resume", artwork_id="my-sea", operations=[
            dict(op="dot", x=x, y=3, color="#2569ab") for x in range(4)])
        self.assertEqual(self.payloads[-1]["life_needs"]["experiences"], [])
        self.assertEqual(self.ledger()["values"]["fun"], 43)
        self.tick()
        self.step()
        events = self.payloads[-1]["life_needs"]["experiences"]
        self.assertEqual([e["kind"] for e in events], ["painting"])
        self.step(dict(feedback=dict(token=events[0]["token"], enjoyed=True)))
        self.assertEqual(self.ledger()["values"]["fun"], 61)
        self.assertEqual(self.ledger()["notes"]["afterglow"]["text"], "画得尽兴")
        self.step(dict(notes={"afterglow": ""}, ratings={"fun": 28}))
        self.assertEqual(self.ledger()["notes"], {})
        self.assertEqual(self.ledger()["values"]["fun"], 28)

    def test_early_disconnect_and_backoff_reset_clock_without_model(self):
        self.allow()
        self.step(dict(participate=["energy"]))
        before = self.ledger()
        self.assertIsNotNone(before["clock"])
        # Route the lifecycle callbacks to this temporary isolated ledger only.
        observe = needs.observe
        def isolated(base, live, stamp, mode):
            self.assertEqual(base, self.base)
            observe(base, live, self.now.isoformat(), mode, isolated=True)
        with patch.object(life_engine, "DATA_DIR", self.base), patch.object(needs, "observe", isolated):
            with patch.object(life_engine, "_run_once", side_effect=OSError("offline")):
                with self.assertRaises(OSError):
                    life_engine.run_once(automatic=True)
            self.assertIsNone(self.ledger()["clock"])
            self.tick()
            self.step()
            self.assertEqual(self.ledger()["values"], before["values"])
            (self.base / ".studio_state.json").write_text(json.dumps(dict(backoff_until=9999999999)))
            with patch.object(autonomous_studio, "run_heartbeat_with_focus", side_effect=AssertionError):
                result = life_engine._run_scheduled_studio_if_due({}, self.state(), True)
            self.assertEqual(result["reason"], "backoff")
            self.assertIsNone(self.ledger()["clock"])

    def test_rest_in_place_even_when_a_bed_is_available(self):
        self.allow()
        self.step(dict(participate=["energy"]), action="world_expand", op="enter_room", room_id="bedroom")
        self.assertEqual(self.rid, "bedroom")
        self.step(action="rest", in_place=True)
        self.assertEqual([p for p, b in self.posts], ["/hold_decision"])
        self.assertEqual(self.ledger()["values"], {"energy": 85})

    def test_private_notes_expiry_and_independent_rates(self):
        self.allow()
        self.step(dict(participate=ALL, rates={"satiety": 0, "energy": -1, "cleanliness": False},
                       notes={"place": "by-window", "afterglow": "blue-light", "preference": "blue-sea"}))
        self.assertEqual(len(self.ledger()["notes"]), 3)
        self.timer["cell_visit"] += 2
        self.tick()
        self.step()
        self.assertNotIn("place", self.payloads[-1]["life_needs"]["notes"])
        for _ in range(5):
            self.tick()
            self.step()
        self.assertEqual(self.payloads[-1]["life_needs"]["notes"], {"preference": "blue-sea"})
        self.assertEqual(self.ledger()["rates"], {"satiety": 0, "energy": 5, "cleanliness": 2})
        self.assertEqual(self.ledger()["values"]["satiety"], 85)
        self.step(dict(notes={"preference": ""}))
        self.assertEqual(self.ledger()["notes"], {})
        for path in self.base.glob("*.json*"):
            self.assertNotIn("blue-sea", path.read_text(), path)

    def test_no_private_event_details_in_next_plan(self):
        self.allow()
        r = self.step(dict(participate=["cleanliness"]), action="daily_activity", room_id="bathroom",
                      item_id="shower", thought="PRIVATE-WASH")
        self.tick()
        row = self.event(r)
        self.extra = dict(current_pose="shower", current_item_id="shower", current_activity="PRIVATE-WASH",
                          last_execution_fact=row, last_completed=row, active_decision=row)
        self.step()
        # The shower ends exactly at this sample. Only subsequent time wears off.
        self.assertEqual(self.ledger()["values"]["cleanliness"], 100)
        plan = json.dumps(self.payloads[-1])
        self.tick()
        self.step()
        self.assertEqual(self.ledger()["values"]["cleanliness"], 100 - 2 / 12)
        self.assertNotIn("PRIVATE-WASH", plan)
        self.assertNotIn(row["event_id"], plan)

    def test_superseded_consent_and_corrupt_data_never_block_action(self):
        self.allow()
        def change_policy(payload):
            self.allow(allowed=["energy"], revision=2)
            return dict(action="keep_current", needs={"participate": ALL})
        self.step(change_policy)
        self.assertEqual(self.ledger()["enabled"], [])
        self.step(dict(participate=["energy"]))
        self.assertEqual(self.ledger()["enabled"], ["energy"])
        self.path.write_text("not valid JSON")
        with self.assertLogs(level="WARNING"):
            self.step(dict(participate=ALL), action="keep_current")
        self.assertEqual(self.path.read_text(), "not valid JSON")
        self.assertNotIn("life_needs", self.payloads[-1])
        self.assertEqual([p for p, b in self.posts], ["/hold_decision"])

    def test_missing_facilities_freeze_each_meter_independently(self):
        self.allow()
        self.step(dict(participate=ALL))
        ledger = self.ledger()
        blocked = need_body.available(dict(rooms=[dict(items=[
            dict(type="washbasin", reachable=True), dict(type="shower", reachable=False),
            dict(type="stove", reachable=True), dict(type="dining_table", reachable=False)])]))
        self.tick()
        need_body.advance(ledger, self.state(), self.now, blocked, "active")
        self.assertEqual(ledger["values"]["satiety"], 85)
        self.assertEqual(ledger["values"]["cleanliness"], 85)
        self.assertAlmostEqual(ledger["values"]["energy"], 85 - 5 / 12)
        self.assertEqual([need_body.band(x) for x in (0, 30, 60)], ["strong", "noticeable", "comfortable"])


if __name__ == "__main__":
    unittest.main()
