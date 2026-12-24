"""Synthetic local learning history, never a resident workspace or NAS endpoint."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"brain"))
import autonomous_studio as studio
import funnel_report as report
import mac_workspace as mac
from studio import planning, tool_learning as learning

SRC = "def norm(n):return abs(n)\nif __name__=='__main__':assert norm(2)==2\n"
CASE = dict(function="norm",args=[-3],expect=3)


class Tools(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.data = Path(tmp.name).resolve()/"data"
        self.data.mkdir()
        self.ws = mac.ensure_workspace(self.data/"ws")
        self.ledger = self.ws/"tools/reuse_ledger.jsonl"
        self.history = self.data/"studio_history.jsonl"
        (self.data/"room_layout.json").write_text('{"grid_size":[10,10],"items":[]}')

    def save(self,source=SRC,**extra):
        mac.workspace_write("check.py",source,root=self.ws)
        return mac.tool_save("maths","PRIVATE","check.py","PRIVATE",["python3","check.py"],self.ws,**extra)

    def action(self,**plan):
        return studio.step(data_dir=self.data,workspace_root=self.ws,apply_to_room=False,
                           trigger="scheduled_heartbeat",llm_callable=lambda *_:plan)

    def use(self,sha,**extra):
        return self.action(action="code_workspace",op="use_tool",tool_id="maths",
                           expected_sha256=sha,function="norm",**extra)

    def test_restore_keeps_new_cases_for_same_source(self):
        from studio.tool_versions import publish
        one = self.save(cases=[CASE])["tool"]["source_sha256"]
        new = dict(CASE, args=[-4], expect=4)
        two = self.save(SRC+"# v2", expected_sha256=one, cases=[new])["tool"]["source_sha256"]
        def restore():
            return publish(self.ws, {"id": "maths"}, expected=two, restore=one)["tool"]
        self.assertEqual(restore()["case_count"], 1)
        self.save(cases=[dict(CASE, args=[-5], expect=5)])
        self.save(SRC+"# v2", expected_sha256=one, cases=[new])
        self.assertEqual(restore()["case_count"], 2)

    def test_cloud_only_index_skips_background_reads_and_recovers(self):
        self.save(cases=[CASE])
        registry = self.ws/"tools/registry.json"
        original = registry.read_bytes()
        def view():
            return planning.build_payload(base_dir=self.data, ws_root=self.ws,
                now_iso="2026-12-22T01:02:03", room_state={}, layout={"grid_size":[10,10], "items":[]},
                active_project={}, current_canvas={})["mac_workspace"]
        read = Path.read_text
        def local(path, *args, **kw):
            if path == registry:
                self.fail("background scan opened a placeholder")
            return read(path, *args, **kw)
        with patch.object(mac, "dataless", side_effect=lambda p: p == registry):
            with patch.object(Path, "read_text", local):
                summary = view()
                self.assertEqual(summary["registry_status"], "cloud_only")
                self.assertEqual(summary["reusable_tools"], [])
            self.assertEqual(len(mac.workspace_list(self.ws)["tools"]), 1)
        with patch.object(mac, "workspace_list", side_effect=TimeoutError):
            self.assertEqual(view()["registry_status"], "unavailable")
        self.assertTrue(view()["reusable_tools"][0]["callable"])
        self.assertEqual(registry.read_bytes(), original)
        self.assertFalse(self.ledger.exists())

    def test_failed_upgrade_preserves_every_byte(self):
        v1=self.save(cases=[CASE])["tool"]
        sha=v1["source_sha256"]
        old={p:p.read_bytes() for p in (self.ws/"tools").glob("*") if p.is_file()}
        new=dict(function="norm",args=[6],expect=6)
        broken=SRC.replace("abs(n)","n")
        self.assertEqual(self.save(broken,cases=[new])["status"],"tool_version_conflict")
        self.assertEqual(self.save(broken,expected_sha256=sha)["error"],"new_case_required")
        self.assertEqual(self.save(broken,expected_sha256=sha,cases=[new])["status"],"regression_failed")
        self.assertEqual(self.save(SRC+"# update",expected_sha256=sha,cases=[dict(new,expect=5)])["status"],
                         "regression_failed")
        self.assertTrue(all(p.read_bytes()==value for p,value in old.items()))
        v2=self.save(SRC+"# update",expected_sha256=sha,cases=[new])["tool"]
        self.assertEqual((v2["revision"],v2["case_count"]),(2,2))
        self.assertFalse(self.use(sha,args=[-1])["ok"])
        self.assertFalse(self.ledger.exists())

    def test_restart_recall_unknown_origin_and_stale_version(self):
        saved=self.save(cases=[CASE])["tool"]
        sha=saved["source_sha256"]
        card=self.action(action="read_workspace",op="tool_card",tool_id="maths")
        self.assertTrue(card["outcome"]["tool_card"]["callable"])
        self.assertFalse(self.ledger.exists())
        result=self.use(sha,args=[-3],expect=3,operation_id="once")
        self.assertEqual(result["execution_status"],"tool_reused")
        self.assertEqual(self.use(sha,args=[-3],expect=3,operation_id="once")["execution_status"],
                         "operation_already_claimed")
        self.assertFalse(self.use(sha,args=[-5],expect=4)["ok"])
        self.assertEqual(len(self.ledger.read_text().splitlines()),1)
        self.assertFalse(list((self.ws/"workspace").glob(".kqs_call_*")))
        payload=planning.build_payload(base_dir=self.data,ws_root=self.ws,now_iso="2026-12-22T01:00:00",
                    layout=dict(grid_size=[10,10],items=[]),room_state={},active_project={},current_canvas={})
        self.assertEqual(payload["tool_reuse_summary"][0]["verified_runs"],0)
        self.assertTrue(any(t["result_digest"].get("result")=="3" for t in payload["recent_tool_results"]))
        (self.ws/"tools/maths.py").write_text("raise ValueError('changed')")
        self.assertEqual(planning._extract_tool_result_digest(result,self.ws)["freshness"],"stale_file_changed")
        self.assertFalse(self.use(sha,args=[-3])["ok"])

    def test_json_node_and_no_raw_arguments(self):
        mac.workspace_write("letters.mjs","export function size(s){return s.length}",root=self.ws)
        secret="PRIVATE_ARGUMENT"
        case=dict(function="size",args=[secret],expect=len(secret))
        t=mac.tool_save("letters","title","letters.mjs","",["node","letters.mjs"],self.ws,cases=[case])["tool"]
        r=self.action(action="code_workspace",op="use_tool",expected_sha256=t["source_sha256"],
                      tool_id="letters",thought=secret,**case)
        self.assertTrue(r["ok"])
        for f in [self.ledger,self.history,self.data/"decision_trace.jsonl",self.data/"learning_journal.jsonl"]:
            self.assertNotIn(secret,f.read_text())
        self.assertNotIn("cases",mac.workspace_list(self.ws)["tools"][0])

    def test_memory_and_provenance_join(self):
        mac.workspace_write("check.py",SRC,root=self.ws)
        saved=self.action(action="save_reusable_tool",src_path="check.py",tool_id="maths",
                          verify_argv=["python3","check.py"],cases=[CASE])
        sha=saved["outcome"]["source_sha256"]
        self.use(sha,args=[3],expect=3)
        self.use(sha,args=[-3],expect=3)
        # A separate synthetic time series, never rewrite an existing journal.
        rows=report._read_jsonl(self.history)
        ledger=report._read_jsonl(self.ledger)
        temp=self.data/"scenario"
        (temp/"tools").mkdir(parents=True)
        notes=self.data/"learning_journal.jsonl"
        (temp/notes.name).write_bytes(notes.read_bytes())
        for n,row in enumerate(rows):
            row.update(isolated=False,timestamp=f"2026-12-22T00:00:0{n}")
        for n,row in enumerate(ledger):
            row.update(provenance="scheduled_heartbeat",timestamp=rows[n+1]["timestamp"])
        def scenario(events,calls):
            for f,items in ((temp/self.history.name,events),(temp/"tools"/self.ledger.name,calls)):
                f.write_text("".join(json.dumps(x)+"\n" for x in items))
            rep=report.generate_funnel_report(temp,temp)
            return rep["round55_natural_milestones"]["m5_cross_period_tool_reuse"]["passed"]
        self.assertTrue(scenario(rows,ledger+ledger))
        cards=[learning.card(self.ws,t) for t in mac.workspace_list(self.ws)["tools"]]
        def recall():
            return learning.summaries(temp,temp,cards)[0]
        self.assertTrue(recall()["cross_period"])
        self.assertEqual(recall()["local_learning"],"verified_readback")
        (temp/notes.name).write_text("")
        self.assertEqual(recall()["local_learning"],"unconfirmed")
        self.assertFalse(scenario(rows,ledger+[dict(ledger[1],input_signature="conflict")]))
        self.assertFalse(recall()["generalized"])
        self.assertFalse(scenario(rows,[ledger[0],dict(ledger[1],output_sha256="wrong")]))
        for patch_ in (dict(isolated=True),dict(ok=False),dict(trigger_source="manual"),
                       dict(timestamp=rows[0]["timestamp"]),dict(trigger_source="focus_continuation")):
            self.assertFalse(scenario(rows[:2]+[dict(rows[2],**patch_)],ledger))
        bad=dict(rows[2]["outcome"],test_passed=False)
        self.assertFalse(scenario(rows[:2]+[dict(rows[2],outcome=bad)],ledger))

    def test_no_invented_remote_memory(self):
        entry=dict(id="test",timestamp="2026-12-22T01:00:00",tool_id="maths",summary="PRIVATE",source_sha256="v2")
        seen=[]
        def fake(path,body):
            seen.append(path)
            return [dict(id="old",metadata=dict(kind="home_learning",source="kuangquanshui-home",
                         learning_id="test",tool_id="maths",source_sha256="v1"))]
        with patch("room_memory.connect",return_value=fake):
            (self.data/".home_life").mkdir()
            (self.data/".home_life/learning_ledger.json").write_text('{"sent":{"test":{"mem0_id":"old"}}}')
            result=mac._sync_learning_to_mem0(entry,{},self.data)
        self.assertEqual(result["status"],"no_readback")
        self.assertEqual(seen,["/search"])


if __name__=="__main__":
    unittest.main()
