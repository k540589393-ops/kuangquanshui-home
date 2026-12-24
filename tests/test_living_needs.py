"""Simulate life readings, never connect to the official house."""
import datetime as dt
import hashlib
import json
import unittest
import test_life_needs as legacy
from studio import needs

class Living(legacy.RoomFixture):
    def state(self):
        return dict(super().state(),home_live=True,need_clock=self.timer.copy())

    def bridge(self, method, path, body):
        r=super().bridge(method,path,body)
        if path=="/use_furniture":
            it=next(i for i in self.state()["room_layout"]["items"] if i["id"]==body["item_id"])
            r["target_interact_cell"]=it.get("interact_cell",it["grid"])
        return r
    tick = legacy.NeedsTest.tick
    allow = legacy.NeedsTest.allow
    ledger = legacy.NeedsTest.ledger

    def setUp(self):
        super().setUp()
        self.path = self.base/".needs/living.json"
        self.old = self.path.with_name("state.json")
        self.policy = self.base/"needs_policy.json"
        self.now = legacy.START
        self.timer = dict(session="first", online_s=0, rest_s=0, room_visit=0, cell_visit=0)
        self.extra = {}
        self.allow(mode="living")

    def step(self, choice=None, action="keep_current", **fields):
        def model(prompt, payload):
            self.view=payload.get("life_needs")
            if self.view:
                self.assertIn(needs.LIVING_PROMPT,prompt)
                self.assertNotIn("participating",self.view)
            if callable(choice):
                return choice(self.view)
            return dict(action=action,needs=choice,**fields)
        self.posts.clear()
        r=legacy.autonomous_studio.step(data_dir=self.base,http_callable=self.bridge,llm_callable=model,
            trigger="scheduled_heartbeat",now_iso_override=self.now.isoformat())
        self.assertTrue(r["ok"],r.get("execution_status"))
        return r

    def test_old_silent_ledger_and_no_forced_action(self):
        self.old.parent.mkdir(exist_ok=True)
        old=needs._blank(True)
        old.update(offered=True,generation=2)
        self.old.write_text(json.dumps(old))
        self.step()
        self.assertEqual(self.view["levels"],dict(satiety=85,energy=85,cleanliness=85,fun=50,company=50))
        for i in range(12):
            self.tick()
            self.step()
            self.assertEqual([path for path,_ in self.posts],["/hold_decision"])
        self.assertEqual(self.view["levels"],dict(satiety=77,energy=80,cleanliness=83,fun=50,company=50))
        self.assertFalse(self.view["changes"])
        self.assertEqual(self.old.read_text(),json.dumps(old))
        state=self.ledger()
        state["values"]["energy"]=0
        self.path.write_text(json.dumps(state))
        self.tick()
        self.step()
        self.assertEqual(self.view["feelings"]["energy"],"疲惫")
        self.assertEqual([p for p,_ in self.posts],["/hold_decision"])
        self.tick(rest=300)
        self.step()
        self.assertEqual(self.view["levels"]["energy"],1)
        self.assertNotIn("feelings", (self.base/"studio_history.jsonl").read_text())

    def test_opt_out_survives_restart_and_policy(self):
        self.step(dict(participate=["energy"]))
        self.tick()
        self.step()
        self.assertEqual(list(self.view["levels"]),["energy"])
        self.step(dict(participate=[]))
        self.timer["session"]="new"
        self.allow(mode="living",revision=2)
        self.step()
        self.assertIsNone(self.view)
        self.step(dict(open_settings=True,participate=["fun"]))
        self.step()
        self.assertEqual(self.view["levels"],{"fun":50})
        self.step(dict(ratings={"fun":17}))
        self.step()
        self.assertEqual(self.view["levels"],{"fun":17})
        self.allow(mode="living",enabled=False)
        before=self.path.read_bytes()
        self.step()
        self.assertEqual(before,self.path.read_bytes())
        self.assertIsNone(self.view)

    def test_completed_interaction_only_once(self):
        r=self.step(action="daily_activity",item_id="sunny_cat",interaction_mode="pet_cat")
        self.tick()
        legacy.NeedsTest.event(self,r,effect="cat_purred_and_nuzzled")
        self.step()
        self.assertEqual(self.view["levels"]["company"],56)
        self.assertEqual(self.view["levels"]["fun"],54)
        self.step()
        self.assertEqual(self.view["levels"]["company"],56)
        self.assertFalse(self.view["experiences"])
        r=self.step(action="daily_activity",item_id="sunny_cat",interaction_mode="pet_cat")
        self.tick()
        legacy.NeedsTest.event(self,r,effect="cat_purred_and_nuzzled")
        self.step()
        self.assertLess(self.view["levels"]["company"],56)

    def test_explicit_feelings_are_optional_and_private(self):
        self.step(dict(feel={"solitude":80, "inspiration":63, "comfort":90}))
        self.tick()
        self.step()
        e=self.view["experience"]
        self.assertEqual(e["company"]["self"], {"solitude":80})
        self.assertEqual(e["fun"]["self"], {"inspiration":63})
        self.assertNotIn("inspiration", json.dumps(self.posts))
        self.assertNotIn("inspiration", (self.base/"studio_history.jsonl").read_text())
        self.step(dict(participate=["energy"]))
        self.step()
        self.assertFalse(self.view["experience"])
        self.assertNotIn("inspiration", self.path.read_text())
        self.assertNotIn("environment", self.view)

    def test_her_feedback_has_priority(self):
        r=self.step(action="daily_activity",item_id="sunny_cat",interaction_mode="pet_cat")
        self.tick()
        legacy.NeedsTest.event(self,r,effect="cat_purred_and_nuzzled")
        def correct(view):
            return dict(action="keep_current",needs=dict(feedback=dict(token=view["experiences"][0]["token"],
                      enjoyed=False,felt_connected=True),ratings=dict(company=33)))
        self.step(correct)
        self.step()
        self.assertEqual(self.view["levels"]["fun"],50)
        self.assertEqual(self.view["levels"]["company"],33)

    def test_no_offline_debt_or_unverified_meal(self):
        r=self.step(action="daily_activity",room_id="kitchen",item_id="dining_table")
        self.assertNotIn(r["decision_id"],self.ledger()["pending"])
        self.tick(7200)
        self.step()
        self.assertEqual(self.view["levels"]["satiety"],85)
        self.timer["session"]="new"
        self.tick()
        self.step()
        self.assertEqual(self.view["levels"]["energy"],85)

    def test_only_completed_cat_contact(self):
        for status in ("partial", "completed"):
            r = self.step(action="daily_activity",item_id="sunny_cat",interaction_mode="pet_cat")
            self.tick()
            legacy.NeedsTest.event(self,r,status=status,effect="cat_purred_and_nuzzled")
            self.step()
            self.assertEqual(self.view["levels"]["company"],56 if status=="completed" else 50)

    def test_measured_overlap_only(self):
        self.step()
        path=self.base/".company/session.json"
        path.parent.mkdir(exist_ok=True)
        session=dict(version=1,state="joined",id="quiet",joined=self.now.isoformat(),
                     until=self.now.timestamp()+1800,duration=300000)
        self.tick()
        path.write_text(json.dumps(session))
        self.step()
        self.assertEqual(self.view["levels"]["company"],50)
        raw=json.dumps(session,sort_keys=True,separators=(",",":"))
        session["_checksum"]=hashlib.sha256(raw.encode()).hexdigest()
        path.write_text(json.dumps(session,sort_keys=True,separators=(",",":")))
        self.step()
        self.assertEqual(self.view["levels"]["company"],56)
        self.step()
        self.assertEqual(self.view["levels"]["company"],56)
