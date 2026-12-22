"""Synthetic decisions in an offline nine-room instance, no live bridge."""
import tempfile
import json
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server

PROBE="""
    var a=main.character
    var obj=main.objects
    var tools=obj.Joinery
    assert(not tools.fit([22,8,16],true).inside)
    assert(not tools.fit([23,8,10],true).opening)
    assert(not tools.fit([18,6,10],false).path)
    assert(tools.fit([18,6,10],true).fits)
    assert(tools.obstruction([35,32,30])>tools.obstruction([15,20,13]))
    assert(tools.obstruction([35,16,30])==0)
    if not obj._state.has("joinery"):
        var fake=tools.empty()
        var sill=obj.fixtures().fixture_window
        var layout=tools.room(main,sill)
        var old=layout.layout_version
        assert(tools._window(main,fake,sill,{"op":"try_window","size":[36,32,30]}))
        var id=fake.window.token
        assert(tools._window(main,fake,sill,{"op":"save_lane","token":id}))
        var later={"op":"try_window","size":[15,20,13],"reminder":id}
        layout.layout_version=old+1
        assert(not tools._window(main,fake,sill,later))
        assert(tools._window(main,fake,sill,{"op":"recheck_lane","reminder":id}))
        assert(tools._window(main,fake,sill,later) and fake.notes[id].used)
        assert(tools._window(main,fake,sill,{"op":"try_window","size":[15,20,27],"reminder":id}))
        assert(not fake.notes[id].used)
        layout.layout_version=old
        assert(not tools.final_readback(main,{},{"op":"fit_pad"}))
        print("LANE_RECHECK_OK")
    var checked={}
    process_frame.connect(func():
        if not obj._state.has("joinery") or not checked.is_empty() or obj.passages.is_empty(): return
        var saved=obj._state.joinery.duplicate(true)
        if saved.belief.kind!="猜测": return
        var item=obj.fixtures().fixture_paint_bench
        var layout=tools.room(main,item)
        var token=saved.belief.token
        var cmd={"op":"revise_lane","guess":token,"token":saved.case.id}
        assert(obj.passages[token].stamp==tools._stamp(main,layout,saved.case))
        var blocked=saved.duplicate(true)
        blocked.belief.kind="曾经失败"
        assert(not tools._case(main,blocked,item,cmd))
        assert(blocked.belief.kind=="曾经失败")
        var mismatch=saved.duplicate(true)
        mismatch.belief.route.pop_back()
        assert(not tools._case(main,mismatch,item,cmd))
        mismatch=saved.duplicate(true)
        mismatch.case.id="other"
        assert(not tools._case(main,mismatch,item,cmd))
        mismatch=saved.duplicate(true)
        mismatch.case.epoch+=2
        assert(not tools._case(main,mismatch,item,cmd))
        var old=layout.layout_version
        layout.layout_version=old+1
        assert(not tools._case(main,saved,item,cmd))
        layout.layout_version=old
        saved.belief.stamp="unknown"
        assert(tools._case(main,saved,item,cmd))
        assert(saved.belief.verdict=="现在能过，以前不确定")
        checked.done=true
        var done=FileAccess.open("res://guards_ok",FileAccess.WRITE)
        done.store_string("BELIEF_GUARDS_OK")
        done.close()
    )
    process_frame.connect(func():
        if a.facility_op.is_empty() or not a.facility_contact: return
        var label=preload("res://scripts/ui/bubble_content.gd").activity(a,main.autonomy,"computer")
        if label.is_empty(): return
        assert(label[1]==obj.label(a.facility_op))
        var out=FileAccess.open("res://saw_"+a.facility_op,FileAccess.WRITE)
        out.store_string(label[1])
        out.close()
    )
"""


def check(root):
    data,env,room,v,choose,completed,http=setup(root,PROBE,"cut_pad")

    def view():
        assert choose(action="keep_current")["ok"]
        return v["joinery"]

    def act(role,op,fail=False,**fields):
        f=next(x for x in v["fixtures"] if (x["sofa"] if role=="sofa" else x["role"]==role))
        plan=dict(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                  facility=dict(op=op,uid=f["uid"],**fields))
        if op not in ("plant_seed","trial_pen"):
            plan["thought"]="J_PRIVATE"
        record=choose(**plan)
        if fail:
            assert not record["ok"],op
            return
        completed(record,"paint_inspect" if op=="trial_pen" else "inspect_low")
        assert (root/("saw_"+op)).read_text()
        print(op,flush=True)
        return view()

    with server(root,env,room):
        assert not view()["foot"]["cut"]
        assert "LANE_RECHECK_OK" in (root/"run.log").read_text()
        def use(op,fail=False,**kw):
            role="sill" if "window" in op or op in ["save_lane","recheck_lane"] else ("test" if "pad" in op else "palette")
            return act(role,op,fail,**kw)

        use("fit_pad",True,token="bad")
        pad=use("cut_pad")["foot"]["id"]
        foot=use("fit_pad",token=pad)["foot"]
        assert foot["settled"] and foot["readback"]["samples"]>=4
        use("fit_pad",True,token=pad)
        foot=use("pull_pad",token=pad)["foot"]
        assert not foot["settled"] and foot["readback"]["angle"]<-.08
        first=use("try_window",size=[35,32,30])["window"]
        assert first["blocks_lane"] and not first["installed"] and first["shade"]>0
        token=first["token"]
        assert not use("save_lane",token=token)["notes"][token]["used"]
        use("try_window",True,size=[15,20,13],reminder="wrong")
        small=use("try_window",size=[15,20,13],reminder=token)
        assert small["window"]["less"] and not small["window"]["occupied"]
        assert small["notes"][token]["used"]
        use("clear_window",token=small["window"]["token"])
        deep=use("try_case",size=[18,6,17])["case"]["trial"]
        assert deep["opening"] and not deep["fits"]
        use("push_case",True,token=deep["token"])
        case=use("try_case",size=[16,6,11])["case"]
        assert case["trial"]["fits"],case
        args=dict(token=case["trial"]["token"])
        assert use("push_case",**args)["case"]["at"]=="桌下"
        b=use("guess_lane",destination="easel",**args)["belief"]
        use("revise_lane",True,guess=b["token"],**args)
        completed(choose(action="daily_activity",room_id="studio",item_id="easel",
                         interaction_mode="paint_inspect"),"paint_inspect")
        now=view()
        assert b["token"] in now["walked"],now
        assert now["belief"]["kind"]=="猜测"
        result=use("revise_lane",guess=b["token"],**args)
        assert result["belief"]["verdict"]=="原来没挡"
        assert use("pull_case",**args)["case"]["at"]=="桌上"
    with server(root,env,room):
        assert not view()["walked"] and view()["case"]["at"]=="桌上"
        assert (root/"guards_ok").read_text()=="BELIEF_GUARDS_OK"
        assert view()["belief"]["verdict"]=="原来没挡"
        for secret in ("J_PRIVATE",b["token"],token,"原来没挡"):
            assert secret not in json.dumps(http("GET","/state"),ensure_ascii=False)
            assert not any(secret in f.read_text() for f in data.glob("*.jsonl"))
        print("LANE_RECHECK_OK BELIEF_GUARDS_OK",flush=True)
        print("JOINERY_OK",flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
