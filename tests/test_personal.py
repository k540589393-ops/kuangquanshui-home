"""Voluntary preferences, simulated clock and isolated studio only."""
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).parent))
from test_room_freedom import RoomFixture
import autonomous_studio
from studio import initiative as idea


class Personal(RoomFixture):
    def turn(self, day="2026-10-01", change=None, *, history=(), facts=None, mode="available", ok=True):
        live = {"autonomy_paused": False}
        payload = dict(now=day+"T12:00:00", owner_presence={"mode":mode}, facilities=facts or {})
        ticket = idea.prepare(self.base, payload, live, history, isolated=True)
        offer = idea.personal(ticket, payload, history)
        record = dict(ok=ok, isolated=True, trigger_source="scheduled_heartbeat", action="do_nothing")
        idea.finish(self.base, ticket, change, record, personal_offer=offer)
        return payload["initiative"].get("personal")

    def test_voice_revision_and_privacy(self):
        def choose(prompt, payload):
            self.payloads.append(payload)
            return {"action":"do_nothing","initiative":{"op":"reflect","kind":"taste","text":"想试试有木纹的蓝色"}}
        for _ in range(2):
            result = autonomous_studio.step(data_dir=self.base, apply_to_room=True, http_callable=self.bridge,
                    llm_callable=choose, trigger="scheduled_heartbeat", now_iso_override="2026-10-01T12:00:00")
            self.assertTrue(result["ok"])
            self.assertEqual(result["execution_status"],"no_op_respected")
        self.assertEqual([p[0] for p in self.posts],["/hold_decision"]*2)
        self.assertEqual(self.payloads[-1]["initiative"]["personal"]["entries"][0]["text"],"想试试有木纹的蓝色")
        for path in self.base.rglob("*"):
            if path.is_file() and path.name != idea.FILE:
                self.assertNotIn("想试试有木纹的蓝色".encode(),path.read_bytes(),path.name)
        self.assertEqual((self.base/idea.FILE).stat().st_mode & 0o777,0o600)
        self.assertEqual(len(self.turn()["entries"]),1)

    def test_days_fade_one_look_change_and_retire(self):
        self.turn(change={"op":"reflect","kind":"habit","text":"有时傍晚读一页"})
        entry = self.turn()["entries"][0]
        key = entry["id"]
        self.assertEqual(entry["phase"],"recent")
        for day in ("2026-10-01","2026-10-02","2026-10-02"):
            self.turn(day,{"op":"reaffirm","id":key})
        self.assertEqual(self.turn("2026-10-03")["entries"][0]["phase"],"familiar")
        self.assertEqual(self.turn("2026-10-13")["entries"][0]["phase"],"fading")
        old = self.turn("2026-11-25",{"op":"reaffirm","id":key})
        self.assertNotIn("读一页",str(old))
        self.assertEqual(old["entries"][0]["phase"],"resting")
        self.turn("2026-11-25",{"op":"review","id":key})
        self.assertEqual(self.turn("2026-11-26")["entries"][0]["days"],2)
        self.assertNotIn("读一页",str(self.turn("2026-11-26")))
        self.turn("2026-11-26",{"op":"review","id":key})
        self.turn("2026-11-26",{"op":"reflect","id":key,"text":"更想早上读"})
        fresh = self.turn("2026-11-27")["entries"][0]
        self.assertEqual((fresh["text"],fresh["days"]),("更想早上读",1))
        self.turn("2026-11-27",{"op":"retire","id":key})
        self.assertFalse(self.turn("2026-11-27")["entries"])

    def test_only_existing_unambiguous_objects(self):
        note = {"op":"reflect","kind":"object","about":"fixture:wood_table","text":"喜欢边角"}
        item = {"uid":"wood_table","room_id":"studio","name":"PRIVATE"}
        for fixtures in ([],[item,item],[dict(item,room_id="bathroom")]):
            self.turn(change=note,facts={"fixtures":fixtures})
        self.assertFalse(self.turn()["entries"])
        self.turn(change=note,facts={"fixtures":[item]})
        self.assertFalse(self.turn()["entries"][0]["present"])
        moved = self.turn(facts={"fixtures":[dict(item,room_id="study")]})
        self.assertTrue(moved["entries"][0]["present"])
        self.assertNotIn("PRIVATE",str(moved))
        self.turn(change=dict(note,about="pocket:cup"),facts={"keepsakes":{"items":{"cup":{}}}})
        self.turn(change=dict(note,about="item:gift"),facts={"market":{"items":{"gift":{}}}})
        self.assertEqual(len(self.turn()["entries"]),3)

    def test_receipts_are_not_affection(self):
        out = dict(action="code_workspace",ok=True,tested=True,test_passed=True,execution_status="executed_passed")
        row = dict(timestamp="2026-10-01T11:42:00",decision_id="v1",isolated=True,outcome=out,
                   execution_status=out["execution_status"],action=out["action"],thought="PRIVATE",
                   trigger_source="scheduled_heartbeat",decided_by="kuangquanshui_llm",ok=True,degraded=False)
        history = [row,row,dict(row,decision_id="v2",demo=True),dict(row,decision_id="v3",isolated=False),
                   dict(row,decision_id="v4",outcome=dict(out,tested=False)),dict(row,decision_id="v5",ok=False),
                   dict(row,decision_id="v6",outcome=dict(out,replay=True)),
                   dict(row,decision_id="v7",timestamp="2027-01-01T00:00:00"),
                   dict(row,decision_id="v8",trigger_source="owner_interaction")]
        data = self.turn(history=history)
        self.assertEqual(data,{"entries":[],"practice":{"coding":{"count":1,"last":"2026-10-01"}}})
        note = {"op":"reflect","kind":"skill","about":"coding","text":"这次懂了怎么测"}
        self.turn(change=note,history=history+[dict(row,ok=False)])
        self.assertFalse(self.turn()["entries"])
        self.turn(change=note,history=history)
        self.assertEqual(self.turn()["entries"][0]["kind"],"skill")
        self.assertFalse(self.turn("2026-11-25",history=history)["practice"])

    def test_closed_or_stale_no_writes(self):
        note={"op":"reflect","kind":"interest","text":"看月亮"}
        self.assertIsNone(self.turn(change=note,mode="dnd"))
        self.turn(change=note,ok=False)
        self.turn(change=dict(note,text="x"*61))
        self.assertFalse(self.turn()["entries"])
        live={"autonomy_paused":False}
        payload=dict(now="2026-10-01T12:00:00")
        ticket=idea.prepare(self.base,payload,live,[],isolated=True)
        offer=idea.personal(ticket,payload,[])
        self.turn(change=dict(note,text="看风景"))
        record=dict(ok=True,isolated=True,trigger_source="scheduled_heartbeat",action="do_nothing")
        idea.finish(self.base,ticket,note,record,personal_offer=offer)
        self.assertNotIn("看月亮",str(self.turn()))
        prior=(self.base/idea.FILE).read_bytes()
        for flags in (dict(active_room_id="bathroom"),dict(silent_mode={"active":True}),dict(autonomy_paused=True)):
            self.assertIsNone(idea.prepare(self.base,{},dict(live,**flags),[],isolated=True))
        self.assertEqual(prior,(self.base/idea.FILE).read_bytes())

    def test_proof_per_discipline_without_private_payload(self):
        def proof(action, status, key, **fields):
            out = dict(action=action, ok=True, execution_status=status, **fields)
            return dict(action=action, decision_id=key, timestamp="2026-09-30T12:00:00",
                        trigger_source="scheduled_heartbeat", execution_status=status, isolated=True,
                        decided_by="kuangquanshui_llm", degraded=False, ok=True, outcome=out,
                        work_id="private_id", thought="PRIVATE")
        art = proof("paint_canvas","canvas_saved","a",artwork_id="private_id",mode="new",
                    canvas_receipt=dict(ok=True,artwork_id="private_id",stroke_count=5,
                                        next_stroke_index=6,executed_strokes=2,pixel_version="a"*16))
        build = proof("workshop","workshop_make","b",operation_id="b",voxel_count=60,
                      footprint=[2,3],design_id="private_id")
        preview = proof("workshop","workshop_preview","c",design_id="private_id")
        history = [art,build,preview,dict(build,decision_id="wrong_id"),
                   dict(art,decision_id="w",work_id="wrong_id")]
        data = self.turn(history=history)
        self.assertEqual(set(data["practice"]),{"drawing","woodwork"})
        self.assertTrue(all(v["count"]==1 for v in data["practice"].values()))
        self.assertFalse(data["entries"])
        self.assertNotIn("private",str(data).lower())

    def test_invalid_offer_and_no_offer(self):
        self.turn(change={"op":"reflect","kind":"interest","text":"晚霞"})
        payload = {"now":"2026-10-01T12:00:00","facilities":{"fixtures":None}}
        ticket = idea.prepare(self.base,payload,{"autonomy_paused":False},[],isolated=True)
        self.assertIsNone(idea.personal(ticket,payload,[]))
        self.assertNotIn("晚霞",str(payload))
        entry = self.turn()["entries"][0]
        idea.finish(self.base,ticket,{"op":"retire","id":entry["id"]},
                    dict(ok=True,isolated=True,trigger_source="scheduled_heartbeat",action="do_nothing"))
        self.assertEqual(self.turn()["entries"],[entry])

    def test_full_notebook_keeps_all_existing_entries(self):
        for i in range(13):
            self.turn(change={"op":"reflect","kind":"interest","text":"颜色"+str(i)})
        entries=self.turn()["entries"]
        self.assertEqual(len(entries),12)
        self.assertEqual({v["text"] for v in entries},{"颜色"+str(i) for i in range(12)})
