"""Offline desktop, synthetic choices only, same workspace across two Godot instances."""
import json
import tempfile
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server

PROBE = """
    var a=main.character
    process_frame.connect(func():
        if a.tool_step.is_empty() or a._is_walking: return
        var step=a.tool_step
        var label=preload("res://scripts/ui/bubble_content.gd").activity(a,main.autonomy,"computer")
        if label.is_empty(): return
        assert(a._current_pose==a.TOOL_STEPS[step][0])
        assert(label[1]==a.TOOL_STEPS[step][1] and not str(label).contains("PRIVATE"),step+str(label))
        if a._anim_time-a._counter_started<2.: return
        var out=FileAccess.open("res://seen_"+step,FileAccess.WRITE)
        out.store_string(label[1])
        out.close()
    )
"""


def check(root):
    data, env, room, visible, choose, completed, http = setup(root,PROBE,"use_tool")
    import mac_workspace
    import funnel_report
    ws = root/"workspace"

    def visit():
        assert choose(action="keep_current")["ok"]
        desk=next(f for f in visible["fixtures"] if f["role"]=="desk")
        completed(choose(action="daily_activity",room_id=desk["room_id"],item_id=desk["item_id"],
                         interaction_mode="computer_observe"),"computer_observe")

    def act(step, pose, **plan):
        r=choose(**plan,thought="PRIVATE",tool_id="pigment")
        print(step,r["execution_status"],flush=True)
        assert r["ok"] == (step!="failure") and not r.get("thought"),r["outcome"].get("error")
        assert r["outcome"]["approach_ok"]
        completed(dict(r,ok=True),pose)  # Only the room motion is expected to complete on a failed check.
        assert (root/("seen_"+step)).exists()
        return r["outcome"]

    src="def tint(n): return n*2\nif __name__=='__main__': assert tint(2)==4\n"
    save=dict(action="save_reusable_tool",src_path="a.py",name="PRIVATE",
              verify_argv=["python3","a.py"])
    call=dict(action="code_workspace",op="use_tool",function="tint")
    with server(root,env,room):
        visit()
        mac_workspace.workspace_write("a.py",src,root=ws)
        old=act("verify","computer_type",**save,cases=[dict(function="tint",args=[4],expect=8)])["source_sha256"]
        act("inspect","computer_observe",action="read_workspace",op="tool_card")
        out=act("reuse","computer_mouse",**call,expected_sha256=old,args=[3],expect=6)
        assert out["checked"] and out["run"]["result_excerpt"]=="6"
        act("failure","computer_observe",**call,expected_sha256=old,args=[5],expect=7)
        mac_workspace.workspace_write("a.py",src.replace("n*2","n*2 if n<10 else 20"),root=ws)
        new=act("verify","computer_type",**save,expected_sha256=old,
                cases=[dict(function="tint",args=[11],expect=20)])["source_sha256"]
        assert old!=new
        assert "ERROR:" not in (root/"run.log").read_text()
    with server(root,env,room):
        visit()
        act("reuse","computer_mouse",**call,expected_sha256=new,args=[11],expect=20)
        act("restore","computer_mouse",action="save_reusable_tool",op="restore_version",
            expected_sha256=new,version_sha256=old)
        act("reuse","computer_mouse",**call,expected_sha256=old,args=[11],expect=22)
        assert "ERROR:" not in (root/"run.log").read_text()
        ledger=[json.loads(l) for l in (ws/"tools/reuse_ledger.jsonl").read_text().splitlines()]
        assert len(ledger)==3 and all(r["provenance"]=="isolated_test" for r in ledger)
        report=funnel_report.generate_funnel_report(data,ws)
        assert not any(m["passed"] for m in report["round55_natural_milestones"].values())
        assert report["totals"]["isolated"]["reused"]==3
        print("TOOL_DESK_OK",flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
