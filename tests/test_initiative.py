"""Synthetic decisions, no network, no live household and no seeded interests."""
import json
import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
from test_room_freedom import RoomFixture
import autonomous_studio
from studio import initiative as idea


class Initiative(RoomFixture):
    def decide_once(self, change=None, **extra):
        def choose(prompt, payload):
            self.payloads.append(payload)
            return {"action":"do_nothing", "initiative":change, **extra}
        return autonomous_studio.step(data_dir=self.base, apply_to_room=True, http_callable=self.bridge,
                llm_callable=choose, trigger="scheduled_heartbeat", now_iso_override="2026-12-22T12:00:00")

    def test_private_choice_is_not_a_room_action_or_public_note(self):
        response = self.decide_once({"op":"save", "interest":"木头的纹路", "question":"木纹能画出来吗",
                                     "goal":"画一张小样", "next_step":"看画架"})
        self.assertTrue(response["ok"])
        self.assertEqual([p[0] for p in self.posts], ["/hold_decision"])
        self.assertEqual(response["execution_status"], "no_op_respected")
        self.assertEqual(self.payloads[0]["initiative"]["active"], [])
        for path in self.base.rglob("*"):
            if path.is_file() and path.name != idea.FILE:
                self.assertNotIn("木头的纹路".encode(), path.read_bytes(), path.name)
        self.assertEqual((self.base/idea.FILE).stat().st_mode & 0o777, 0o600)
        self.decide_once()
        card = self.payloads[-1]["initiative"]["active"][0]
        self.assertEqual(card["interest"], "木头的纹路")
        self.decide_once({"op":"pause","id":card["id"]})
        self.decide_once()
        self.assertNotIn("木头的纹路", str(self.payloads[-1]))
        self.assertEqual(self.payloads[-1]["initiative"]["paused"], [card["id"]])
        self.decide_once({"op":"resume","id":card["id"]})
        self.decide_once({"op":"save","id":card["id"],"question":"换一种颜色呢"})
        self.decide_once({"op":"forget","id":card["id"]})
        self.assertEqual(self.payloads[-1]["initiative"]["active"][0]["question"], "换一种颜色呢")
        self.decide_once()
        self.assertEqual(self.payloads[-1]["initiative"]["active"], [])

    def test_no_fabrication_or_publication(self):
        self.decide_once({"op":"save","goal":"想画花","source":"canvas:invented"})
        self.decide_once({"op":"save","goal":"abc","next_step":"https://invalid.example/key"})
        self.decide_once({"op":"save","question":"看一看"},action="bad")
        self.decide_once()
        self.assertFalse(self.payloads[-1]["initiative"]["active"])
        previous = (self.base/idea.FILE).read_bytes()
        with patch.object(idea,"atomic_write_json",side_effect=OSError):
            self.assertTrue(self.decide_once({"op":"save","interest":"松木"})["ok"])
        self.assertEqual((self.base/idea.FILE).read_bytes(), previous)
        (self.base/idea.FILE).write_bytes(b'{"invalid"')
        self.assertTrue(self.decide_once({"op":"save","interest":"松木"})["ok"])
        self.assertNotIn("initiative",self.payloads[-1])
        self.assertEqual((self.base/idea.FILE).read_bytes(),b'{"invalid"')

    def test_old_work_receipt_is_available_but_raw_text_is_not(self):
        receipt = dict(trigger_source="scheduled_heartbeat", isolated=True, decided_by="kuangquanshui_llm",
                       decision_id="prev", action="workshop", execution_status="workshop_preview",
                       ok=True, thought="OLD_PRIVATE_TEXT")
        (self.base / "studio_history.jsonl").write_text(json.dumps(receipt) + "\n" + '{"action":"do_nothing"}\n' * 160)
        self.decide_once({"op":"save", "question":"木纹会是什么样", "source":"past:prev"})
        self.assertNotIn("OLD_PRIVATE_TEXT", str(self.payloads[-1]))
        self.assertEqual(self.payloads[-1]["initiative"]["past"], [
            {"ref":"past:prev", "action":"workshop", "result":"workshop_preview"}])
        self.decide_once()
        self.assertEqual(self.payloads[-1]["initiative"]["active"][0]["source"], "past:prev")

    def test_changes_stale_result_and_recall(self):
        live = {"autonomy_paused":False}
        lamp = {"id":"lamp","reachable":True,"type":"light"}
        room = {"room_id":"study","reachable":True,"items":[lamp]}
        history = [dict(trigger_source="scheduled_heartbeat",isolated=True,decided_by="kuangquanshui_llm",
                        decision_id="v1",action="workshop",execution_status="workshop_preview",ok=True,thought="NO")]
        history.extend([dict(history[0],ok=False),dict(history[0],isolated=False),dict(history[0],degraded=True)])
        payload = dict(now="2026-12-20T19:59:00",world_overview={"rooms":[room]},
                goals_and_projects_view={"projects_progress":[{"status":"active","project_id":"q","next_step":"NO"},
                {"status":"paused","project_id":"NO"}]},all_canvases=[{"artwork_id":"a","status":"in_progress"},
                {"artwork_id":"NO","status":"completed"}],scene_drafts=[{"draft_id":"NO","status":"abandoned"}])
        def prepare():
            return idea.prepare(self.base,payload,live,history,isolated=True)
        record = dict(ok=True,isolated=True,trigger_source="scheduled_heartbeat",action="do_nothing")
        a = prepare()
        self.assertNotIn("NO",str(payload["initiative"]))
        self.assertEqual(len(payload["initiative"]["past"]),1)
        self.assertEqual(len(payload["initiative"]["open"]),2)
        self.assertEqual(payload["initiative"]["changes"],[])
        idea.finish(self.base,a,{"op":"dismiss","source":"canvas:a"},record)
        idea.finish(self.base,a,{"op":"save","goal":"stale"},record)
        payload["now"]="2026-12-20T20:00:00"
        room["room_id"]="gallery"
        room["items"].extend([dict(lamp,id="shower",type="shower"),dict(lamp,id="NO",reachable=False)])
        b = prepare()
        self.assertEqual(len(payload["initiative"]["open"]),1)
        self.assertFalse(payload["initiative"]["active"])
        self.assertEqual(payload["initiative"]["changes"],
                [{"local_period":"night"},{"now_reachable":"lamp","room_id":"gallery"}])
        idea.finish(self.base,b,None,record)
        payload["world_overview"]["active_room_id"] = "gallery"
        payload["existing_items"] = [dict(lamp, grid=[1,1])]
        first_layout = prepare()
        self.assertEqual(payload["initiative"]["changes"],[])
        idea.finish(self.base,first_layout,None,record)
        payload["existing_items"][0]["grid"] = [3,2]
        prepare()
        self.assertEqual(payload["initiative"]["changes"],[{"layout_changed":"gallery"}])
        for gate in [{"active_room_id":"bathroom"},{"silent_mode":{"active":True}},{"autonomy_paused":True}]:
            self.assertIsNone(idea.prepare(self.base,{},dict(live,**gate),history,isolated=True))
        self.assertIsNone(idea.prepare(self.base,{},live,history,isolated=False))

    def test_plan_is_deliberate_and_never_advances_on_its_own(self):
        self.decide_once(dict(op="save", interest="木头的纹路", goal="画几幅画", steps=["试色","比较"]))
        for change in (None, dict(op="advance", id="n1", step="比较"),
                       dict(op="save", id="n1", steps=["坏计划"]*6)):
            self.decide_once(change)
        self.decide_once(dict(op="advance", id="n1", step="试色"))
        self.assertEqual(self.payloads[-1]["initiative"]["active"][0]["steps"], ["试色","比较"])
        self.decide_once(dict(op="pause", id="n1"))
        self.assertEqual(self.payloads[-1]["initiative"]["active"][0]["steps"], ["比较"])
        self.decide_once(dict(op="advance", id="n1", step="比较"))
        self.assertFalse(self.payloads[-1]["initiative"]["active"])
        self.decide_once(dict(op="resume", id="n1"))
        self.decide_once()
        self.assertEqual(self.payloads[-1]["initiative"]["active"][0]["steps"], ["比较"])
        self.assertTrue(all(p[0]=="/hold_decision" for p in self.posts))

    def test_interest_days_survive_reload_without_converting_visits_to_preferences(self):
        def turn(day, change):
            payload = {"now":day+"T11:00:00"}
            ticket = idea.prepare(self.base,payload,{"autonomy_paused":False},[],isolated=True)
            idea.finish(self.base,ticket,change,dict(ok=True, isolated=True,trigger_source="scheduled_heartbeat",
                                                     action="do_nothing"))
            return payload["initiative"]["active"]
        turn("2026-12-20", dict(op="save", interest="陶艺"))
        for day in ("21","21","23"):
            turn("2026-12-"+day, dict(op="revisit",id="n1"))
        self.assertEqual(turn("2026-12-24", dict(op="save",id="n1",interest="速写"))[0]["days"],
                         ["2026-12-20","2026-12-21","2026-12-23"])
        self.assertEqual(turn("2026-12-25", None)[0]["days"],["2026-12-24"])

    def test_verified_connection_private_selective_and_reversible(self):
        token = "c"*64
        events = [dict(token=token, kind="play", estimate={"company":1}),
                  dict(token="d"*64,kind="cat_watch"),dict(token="e"*64,kind="dialogue",estimate={})]
        def turn(change=None, enabled=True, mode="available"):
            view = {"tracking":["company"] if enabled else [], "experiences":events}
            ticket = dict(view=view, trigger="scheduled_heartbeat")
            with patch.object(autonomous_studio.needs, "prepare", return_value=ticket), \
                    patch.object(autonomous_studio.needs,"finish"), \
                    patch.object(autonomous_studio.dialogue.dialogue_projects,"get_owner_presence",return_value={"mode":mode}):
                self.decide_once(change)
                return self.payloads[-1]["initiative"].get("connections")
        for bogus in ("d"*64,"e"*64,"f"*64):
            turn(dict(op="remember",token=bogus,preference="again"))
        self.assertEqual(turn(dict(op="remember", token=token, preference="space")), {})
        self.assertIsNone(turn(enabled=False))
        self.assertIsNone(turn(mode="dnd"))
        self.assertEqual(turn(dict(op="clear", who="cat")), {"cat":[dict(day="2026-12-22", kind="play", preference="space")]})
        self.assertEqual(turn(), {})
        self.assertNotIn(token, (self.base/idea.FILE).read_text())
        self.assertNotIn('"preference"', (self.base/'studio_history.jsonl').read_text())

    def test_company_invite_does_not_require_art_request(self):
        kitchen = dict(available=True, quiet_company=dict(state="waiting",id="x",rev=2,seconds=90))
        with patch.object(autonomous_studio.kitchen,"prepare",return_value=({"test":True}, kitchen)):
            self.decide_once()
        self.assertEqual(self.payloads[-1]["quiet_company"]["state"],"waiting")
        self.assertNotIn("art_request", self.payloads[-1])

    def test_live_observations_enrich_one_existing_turn_without_moving(self):
        with patch.object(autonomous_studio.kitchen,"prepare",return_value=({"test":True},
                          dict(available=True,plates=[{"halves":1}],stored=[],pot={"stage":"已关火"}))):
            self.decide_once()
        view = self.payloads[-1]["initiative"]
        self.assertTrue(view["home"]["benches"])
        self.assertEqual(view["daily"]["now"]["pot"],"已关火")
        self.assertEqual([p[0] for p in self.posts],["/hold_decision"])
