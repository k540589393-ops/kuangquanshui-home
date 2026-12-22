"""Synthetic decisions in an offline nine-room instance, no live bridge."""
import tempfile
import json
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server

PROBE="""
    var a=main.character
    var obj=main.objects
    var tools=obj.SmallTools
    assert(tools.projection("").is_empty())
    assert(tools.projection("圆月")!=tools.projection("小星"))
    var grown={"stage":"开花","seed":"金盏菊","dry":false,"id":"sample"}
    assert(tools.clearance(grown,.20).fits and not tools.clearance(grown,.7).fits)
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
    data,env,room,v,choose,completed,http=setup(root,PROBE,"take_rule")

    def view():
        assert choose(action="keep_current")["ok"]
        return v["small_tools"]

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
        completed(record,"wash_hands" if role=="basin" else "paint_inspect" if op=="trial_pen" else "inspect_low")
        assert (root/("saw_"+op)).read_text()
        print(op,flush=True)
        return view()

    with server(root,env,room):
        assert view()["cups"]["placed"]
        assert not act("basin","swap_cups")["cups"]["placed"]
        act("basin","rinse_tip",True,side="右")
        cups=act("basin","rinse_tip",side="左")["cups"]
        assert cups["clean"]==0 and cups["rinse"]==1 and not cups["placed"]
        assert act("basin","swap_cups")["cups"]["right"]=="洗笔"
        assert not act("basin","fresh_rinse",side="右")["cups"]["rinse"]
        act("test","trial_pen",recipe=[dict(op="dot",at=[0,0],color="#334455"),
            dict(op="line",at=[2,1],to=[6,5],color="#EF5544")])
        pen=v["atelier"]["penbox"]["trial"]
        args=dict(pen=pen["id"],token=pen["test"]["id"])
        act("palette","measure_test",True,**args)
        assert not act("bedside","take_rule")["rule"]["last"]
        act("bedside","move_case",side="左")
        ruler=act("palette","measure_test",**args)["rule"]
        assert ruler["last"]["ink"]==[7,6] and ruler["at"]=="手中"
        act("bedside","return_rule",True,side="左")
        assert view()["rule"]["at"]=="手中"
        assert act("bedside","return_rule",side="右")["rule"]["at"]=="右"
        act("planter","plant_seed",seed="金盏菊")
        home=next(iter(v["garden"]["pots"]))
        p=v["garden"]["pots"][home]["plant"]
        def pot():
            return json.loads((data/".objects/state.json").read_text())["garden"]["pots"][home]
        original=pot()
        act("sill","place_pot",True,plant=p["id"])
        assert act("planter","lift_pot",plant=p["id"])["pot"]["at"]=="手中"
        act("sill","place_pot",True,plant="wrong")
        assert act("sill","place_pot",plant=p["id"])["pot"]["support"]["fits"]
        act("planter","plant_photo",True,plant=p["id"],stage=p["stage"])
        act("sill","plant_photo",plant=p["id"],stage=p["stage"])
        assert act("sofa","cast_paper",paper="小星")["screen"]["shaded"]>40
    with server(root,env,room):
        assert view()["screen"]["paper"]=="小星"
        act("sofa","remove_paper",True,paper="圆月")
        assert not act("sofa","remove_paper",paper="小星")["screen"]["shaded"]
        act("sill","lift_pot",plant=p["id"])
        assert act("planter","place_pot",plant=p["id"])["pot"]["at"]==home
        assert pot()==original
        assert "J_PRIVATE" not in json.dumps(http("GET","/state"))
        assert not any("J_PRIVATE" in f.read_text() for f in data.glob("*.jsonl"))
        print("SMALL_TOOLS_OK",flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
