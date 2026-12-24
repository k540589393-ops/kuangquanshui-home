"""Synthetic decisions and evidence in disposable roots. No running home needed."""
from pathlib import Path
import sys
import json
import copy
sys.path.insert(0,str(Path(__file__).parent))
from test_room_freedom import RoomFixture
from studio import idea_steps, initiative
import autonomous_studio


class Trials(RoomFixture):
    def setUp(self):
        super().setUp()
        self.now="2026-12-23T21:30:00"
        self.ws=self.base.parent/"workspace"
        self.wish=dict(id="paper",status="active",title="我的小实验",target_items=["computer","easel"])
        (self.base/"wishes.json").write_text(json.dumps({"wishes":[self.wish]}))
        receipt=dict(ok=True,active_room_id="main_room",decision_id="a1",item_id="sunny_cat",
                     target_interact_cell=[3,3])
        out=dict(ok=True,action="daily_activity",room_id="main_room",item_id="sunny_cat",item_type="sunny_cat",
                 interaction_mode="watch_cat",room_receipt=receipt,execution_status="accepted")
        self.record=dict(timestamp="2026-12-23T21:24:00",decision_id="a1",action="daily_activity",
            trigger_source="scheduled_heartbeat",isolated=True,decided_by="kuangquanshui_llm",ok=True,
            degraded=False,outcome=out,execution_status="accepted",thought="PRIVATE")
        self.event=dict(decision_id="a1",event_id="a1_event",source="autonomous_studio",
            ended="2026-12-23T21:25:00",object_id="sunny_cat",item="sunny_cat",effect="no_change",
            actual="watch_cat",requested="watch_cat",status="completed",outcome="reached",
            topic="PRIVATE",target=[3,3],landed=[3,3])
        (self.base/"studio_history.jsonl").write_text(json.dumps(self.record)+"\n")
        folder=self.base/".home_life"
        folder.mkdir(exist_ok=True)
        (folder/"2026-12-23.jsonl").write_text(json.dumps(self.event)+"\n")
        self.expected=[dict(ago_min=5,action="watch_cat",effect="no_change")]

    def step(self,action,**fields):
        def choose(prompt,payload):
            self.view=payload.get("initiative",{}).get("trials",{})
            return dict(action=action,**fields)
        self.posts.clear()
        return autonomous_studio.step(data_dir=self.base,workspace_root=self.ws,apply_to_room=True,
            trigger="scheduled_heartbeat",llm_callable=choose,http_callable=self.bridge,now_iso_override=self.now)

    def test_visit_is_not_creation_and_script_only_gets_selected_samples(self):
        before=(self.base/"wishes.json").read_bytes()
        self.assertTrue(self.step("do_nothing")["ok"])
        self.assertEqual([p for p,_ in self.posts],["/hold_decision"])
        self.assertEqual(self.view.get("samples"),self.expected)
        self.assertNotIn("PRIVATE",str(self.view))
        stations=self.view["stations"]
        self.assertEqual({s["try"]["action"] for s in stations},{"code_workspace","paint_canvas"})
        desk=next(s for s in stations if s["try"]["action"]=="code_workspace")
        self.assertEqual(desk["visit"]["item_id"],"my_computer")
        self.assertTrue(self.step(**desk["visit"])["ok"])
        self.assertFalse((self.ws/"sample.py").exists())
        for read in (False,True,False):
            program="import os,json\nv=os.getenv('KQS_OBSERVATIONS')\n"
            program+=("assert json.loads(v)=="+repr(self.expected) if read else "assert v is None")
            result=self.step("code_workspace",path="sample.py",content=program,
                             run_argv=["python3","sample.py"],read_observations=read)
            self.assertEqual(result["execution_status"],"executed_passed",result["outcome"].get("error"))
            self.assertTrue(result["outcome"]["ran_written_version"])
        self.assertEqual(before,(self.base/"wishes.json").read_bytes())

    def test_no_conflicts_failures_or_private_rows(self):
        def samples(events,records):
            return idea_steps._samples(dict(now=self.now,recent_room_facts=dict(
                recent_local_experiences=events)),records,True)
        for flags in [dict(reached_target=False),dict(room_id="elsewhere"),dict(status="partial"),dict(source="player"),dict(landed=[9,9]),dict(private_period=True),
                      dict(actual="shower"),dict(ended="2026-12-25T00:00:00"),dict(readback_conflict=True)]:
            self.assertEqual(samples([dict(self.event,**flags)],[self.record]),[])
        self.assertEqual(samples([self.event]*2,[self.record]*2),self.expected)
        self.assertFalse(samples([self.event],[self.record,dict(self.record,ok=False)]))
        self.assertFalse(samples([self.event,dict(self.event,actual="read")],[self.record]))
        for flag in (dict(isolated=False),dict(demo=True),dict(trigger_source="interaction")):
            self.assertFalse(samples([self.event],[dict(self.record,**flag)]))

    def test_closed_hidden_or_dismissed(self):
        live=self.state()
        world=dict(active_room_id="main_room",rooms=[dict(room_id="main_room",reachable=True,items=[
            dict(type="computer",id="desk",reachable=True,interaction_modes=["computer_observe"])])])
        for skip in ("busy","dismiss","pause","closed","silent","dnd","unreachable","private"):
            payload=dict(now=self.now,wishes=[self.wish],world_overview=copy.deepcopy(world))
            ticket=initiative.prepare(self.base,payload,live,[],isolated=True)
            current=dict(live)
            if skip=="busy": current["walking"]=True
            if skip=="dismiss": ticket[0]["dismissed"]=["wish:paper"]
            if skip=="pause": ticket[0]["notes"]["n1"]={"source":"wish:paper","paused":True}
            if skip=="closed": payload["observation"]={"closed":True}
            if skip=="silent": current["silent_mode"]={"active":True}
            if skip=="dnd": payload["owner_presence"]={"mode":"dnd"}
            if skip=="unreachable": payload["world_overview"]["rooms"][0]["reachable"]=False
            if skip=="private": current["active_room_id"]="bathroom"
            self.assertIsNone(idea_steps.prepare(ticket,payload,[],current),skip)
            self.assertNotIn("trials",payload["initiative"])
