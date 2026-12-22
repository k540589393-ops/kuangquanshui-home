"""Offline desktop assignments in synthetic homes."""
import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0,str(Path(__file__).parent))
from test_room_freedom import RoomFixture
import autonomous_studio as studio
from studio import owner_goal as goal


def store(path, data):
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    raw = json.dumps(data, sort_keys=True, separators=(',',':'),ensure_ascii=False).encode()
    path.write_bytes(b'{"_checksum":"' + hashlib.sha256(raw).hexdigest().encode() + b'",' + raw[1:])
    path.chmod(0o600)


class Goal(RoomFixture):
    def setUp(self):
        super().setUp()
        self.req = self.base / ".owner_goal/request.json"
        self.out = self.req.with_name("progress.json")
        self.doc = dict(id="e"*32,state="open",kind="custom",text="做一把椅子")
        store(self.req,self.doc)

    def run_once(self,op=None,cancel=False,uid=None):
        def choose(prompt,payload):
            self.payloads.append(payload)
            if cancel:
                store(self.req,dict(self.doc,state="cancelled"))
            return dict(action="do_nothing",owner_response={"id":uid or self.doc["id"],"op":op,"message":"试着想想"})
        return studio.step(data_dir=self.base,apply_to_room=True,trigger="scheduled_heartbeat",
                           llm_callable=choose,http_callable=self.bridge)

    def test_observed_is_not_accepted(self):
        self.run_once()
        self.assertEqual(self.payloads[-1]["owner_goal"]["text"],self.doc["text"])
        self.assertFalse(self.out.exists())
        self.run_once("work",uid="f"*32)
        self.assertFalse(self.out.exists())
        self.run_once("work")
        self.assertEqual(json.loads(self.out.read_bytes())["steps"],0)
        self.run_once("review")
        self.assertEqual(self.payloads[-1]["owner_goal"]["state"],"working")
        self.assertEqual(json.loads(self.out.read_bytes())["state"],"review")
        self.run_once()
        self.assertNotIn("owner_goal",self.payloads[-1])
        self.assertNotIn(self.doc["text"],(self.base/"studio_history.jsonl").read_text())
        self.assertEqual(self.out.stat().st_mode & 0o777,0o600)

    def test_cancel_during_inference(self):
        result=self.run_once("work",cancel=True)
        self.assertEqual(result["reason"],"goal_changed")
        self.assertFalse(self.posts or self.out.exists())
        self.run_once()
        self.assertNotIn("owner_goal",self.payloads[-1])

    def test_decline_silence_and_bad_checksum(self):
        self.assertFalse(goal.prepare(self.base,dict(self.state(),silent_mode={"active":True}),{}))
        self.run_once("decline")
        self.run_once()
        self.assertNotIn("owner_goal",self.payloads[-1])
        self.req.write_text(json.dumps(self.doc))
        self.assertIsNone(goal._read(self.base))

    def test_presets_require_specific_results(self):
        for kind,action,status,fields in [
            ("paint","paint_canvas","canvas_saved",dict(mode="complete",artwork_id="a",canvas_receipt=dict(ok=True,artwork_id="a",status="completed",stroke_count=3))),
            ("design","workshop","workshop_make",dict(design_version="v1",source_sha256="s")),
            ("run","code_workspace","executed_passed",dict(tested=True,test_passed=True,run_script_sha256="s"))]:
            uid=hashlib.sha256(kind.encode()).hexdigest()[:32]
            store(self.req,dict(self.doc,kind=kind,id=uid))
            row=dict(timestamp="2026-12-22T12:00:00",trigger_source="scheduled_heartbeat",action=action,
                     ok=True,outcome=dict(ok=True),execution_status=status)
            reply=dict(id=uid,op="review")
            goal.finish(self.base,goal._read(self.base),reply,row)
            self.assertNotEqual(json.loads(self.out.read_bytes())["state"],"done")
            row["outcome"].update(fields)
            goal.finish(self.base,goal._read(self.base),reply,row)
            self.assertEqual(json.loads(self.out.read_bytes())["state"],"done")
            self.assertIsNone(goal._read(self.base))

    def test_real_canvas_draft_then_completion(self):
        store(self.req,dict(self.doc,kind="paint",text="画一幅画"))
        def step(mode,ops):
            def choose(prompt,payload):
                return dict(action="paint_canvas",mode=mode,artwork_id="test_picture",
                            operations=ops,owner_response=dict(op="work",id=payload["owner_goal"]["id"]))
            return studio.step(data_dir=self.base,apply_to_room=True,trigger="scheduled_heartbeat",
                               llm_callable=choose,http_callable=self.bridge)
        first=step("new",[dict(op="dot",x=3,y=5,color="#5169BC")])
        self.assertTrue(first["ok"],first["execution_status"])
        self.assertEqual(json.loads(self.out.read_bytes())["result"],"draft")
        finished=step("complete",[])
        self.assertTrue(finished["ok"])
        self.assertEqual(json.loads((self.base/"works/canvases/test_picture.json").read_bytes())["status"],"completed")
        progress=json.loads(self.out.read_bytes())
        self.assertEqual((progress["state"],progress["steps"]),("done",2))
        self.run_once()
        self.assertNotIn("owner_goal",self.payloads[-1])

    def test_pause_is_not_automatically_reissued_and_old_replies_do_not_apply(self):
        ticket=goal._read(self.base)
        self.run_once("pause")
        self.run_once()
        self.assertNotIn("owner_goal",self.payloads[-1])
        fresh=dict(self.doc,id="b"*32,text="修改后的目标")
        store(self.req,fresh)
        before=self.out.read_bytes()
        self.run_once("review",uid=self.doc["id"])
        self.assertFalse(goal.current(self.base,ticket))
        self.assertEqual(self.out.read_bytes(),before)
        self.assertEqual(self.payloads[-1]["owner_goal"]["state"],"pending")
