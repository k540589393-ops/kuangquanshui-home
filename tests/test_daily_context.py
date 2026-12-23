"""No local resident files, model, or external services."""
import sys
import unittest
from pathlib import Path

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"brain"))
from studio import daily_context as daily


class Observations(unittest.TestCase):
    def setUp(self):
        self.payload = dict(now="2026-12-23T09:20:00", world_overview=dict(active_room_id="gallery",rooms=[
            dict(room_id=rid,reachable=True,items=[dict(id=uid,type=kind,reachable=ok)])
            for rid,uid,kind,ok in [("main_room","cabinet","custom",True),("study","cabinet","custom",True),
                                    ("bathroom","cabinet","custom",True),("blocked","cabinet","custom",False),
                                    ("gallery","tools","tool_wall",True)]]),
            workshop=dict(preview=dict(plan_id="abc",room_id="main_room",edits=[dict(item_id="draft")]),
                          packed=[dict(piece_id="packed_one")]))
        self.live = dict(active_room_id="gallery",character_grid=[2,2],current_item_id="tools",
                         room_layout=dict(room_id="gallery",items=[dict(id="tools",type="tool_wall",interact_cell=[2,2])]))
        self.row = dict(trigger_source="scheduled_heartbeat",decided_by="kuangquanshui_llm",ok=False,
                        isolated=True,timestamp="2026-12-23T09:15:18",action="daily_activity",
                        execution_status="rejected_invalid_item",outcome={"room_id":"gallery","item_id":"cabinet"})

    def test_room_pairs_and_preview_do_not_dispatch(self):
        v = daily.home(self.payload,self.live,[self.row], True)
        self.assertEqual(v["last_block"]["matches"],[dict(room_id=k,item_id="cabinet") for k in ("main_room","study")])
        self.assertEqual(v["last_block"]["matches"],v["installed"])
        self.assertEqual(v["preview"]["item_ids"],["draft"])
        self.assertFalse(v["preview"]["at_target"])
        self.assertEqual(v["packed"],["packed_one"])
        self.assertTrue(v["at_bench"])
        self.live["character_grid"]=[1,2]
        self.assertFalse(daily.home(self.payload,self.live,[],True)["at_bench"])
        self.payload["world_overview"]["navigation_error"]="broken"
        self.assertFalse(daily.home(self.payload,self.live,[self.row],True))

    def test_function_follows_real_fixture_without_copying_contents(self):
        fixture = dict(item_id="cabinet",room_id="main_room",uid="piece1",role="cabinet",name="PRIVATE")
        self.payload["facilities"] = {"fixtures":[fixture]}
        one,two = daily.home(self.payload,self.live,[],True)["installed"]
        self.assertEqual(one,dict(item_id="cabinet",room_id="main_room",uid="piece1",role="cabinet"))
        self.assertNotIn("uid",two)
        fixture["room_id"] = "study"
        self.assertEqual(daily.home(self.payload,self.live,[],True)["installed"][1]["uid"],"piece1")
        self.payload["facilities"]["fixtures"].append(dict(fixture,uid="second"))
        self.assertNotIn("uid",daily.home(self.payload,self.live,[],True)["installed"][1])

    def test_no_automatic_retry_or_echo_of_body(self):
        row = dict(self.row, action="workshop",execution_status="workshop_rejected")
        for error,reason in [("visit_workbench","visit_workbench"),("nothing_changed","nothing_changed"),
                             ("Placement blocked by existing items/interact cells: SECRET","occupied_or_interaction_cell")]:
            row["outcome"]={"error":error}
            block = daily.home(self.payload,self.live,[row],True)["last_block"]
            self.assertEqual(block,dict(reason=reason))
        for newer in (dict(row,ok=True),dict(row,timestamp="2026-12-22T09:15:18"),
                      dict(row,isolated=False),dict(row,trigger_source="manual"),
                      dict(self.row,outcome=dict(item_id="shower"))):
            self.assertNotIn("last_block",daily.home(self.payload,self.live,[newer],True))

    def test_daily_is_a_fresh_comparison_without_raw_data(self):
        self.payload.update(kitchen=dict(available=True,plates=[{"halves":1,"name":"SECRET"}],stored=[],
                                         pot={"stage":"已关火"}),life_needs={"levels":{"energy":70,"company":5}})
        seen={}
        self.assertEqual(daily.daily(self.payload,seen,{})["changed"],[])
        self.assertNotIn("SECRET",str(seen))
        self.assertNotIn("company",seen["daily"])
        self.assertEqual(seen["daily"]["plates_halves"],1)
        self.payload["kitchen"].update(plates=[],pot={})
        self.payload["life_needs"]["levels"]["energy"]=25
        self.assertEqual(set(daily.daily(self.payload,{},seen)["changed"]), {"plates_halves","pot","energy"})
        self.payload["kitchen"]["pending_readback"]=True
        self.assertEqual(daily.daily(self.payload,{},seen)["changed"],["energy"])
