"""Actual isolated workspace output and a live fixture in a temporary nine-room house."""
import json
import tempfile
from pathlib import Path

from facility_home import setup
from check_room_roundtrip import server

PROBE = """
    var obj=main.objects
    if obj._state.has("dripper"):
        var d=obj._state.dripper
        var places=obj.fixtures()
        var t=int(Time.get_unix_time_from_system())
        var uid=d.uid
        assert(d.phase=="enabled" and d.count==0)
        obj.sync_wall(0)
        var f=places[uid]
        var pot=main.room_builder._item_nodes[f.item_id].get_node("SeedPot")
        assert(pot.get_meta("stage").contains("enabled"))
        var bad=obj._state.duplicate(true)
        bad.dripper.report.dry=0
        assert(obj.Dripper.deliver(bad,places,t) and bad.dripper.phase=="fault" and bad.dripper.water==d.water)
        var copy=obj._state.duplicate(true)
        assert(not obj.Dripper.deliver(copy,places,t))
        copy.garden.pots[uid].since-=26*3600
        assert(not obj.Dripper.deliver(copy,places,t-30*3600))
        var dry=copy.duplicate(true)
        dry.dripper.water=0
        assert(not obj.Dripper.deliver(dry,places,t))
        assert(obj.Dripper.deliver(copy,places,t))
        assert(copy.dripper.count==1 and copy.dripper.water==30*3600)
        assert(copy.garden.pots[uid].water==18*3600)
        assert(not obj.Dripper.deliver(copy,places,t))
        assert(not obj.Dripper.deliver(copy,places,t+3600))
        var blocked=copy.duplicate(true)
        blocked.small_tools={"pot":{"home":uid,"at":"手中"}}
        assert(obj.Dripper.deliver(blocked,places,t+86400) and blocked.dripper.phase=="fault")
        assert(blocked.dripper.water==copy.dripper.water)
        var wrong=places.duplicate(true)
        wrong[uid].mount="changed"
        assert(obj.Dripper.deliver(copy,wrong,t+86400) and copy.dripper.phase=="fault")
        assert(obj._save(copy))
    elif not obj._state.garden.pots.is_empty():
        var later=obj._state.duplicate(true)
        later.garden.pots.fixture_potted_plant.since-=86400
        assert(obj._save(later))
"""


def check(root):
    data,env,room,visible,choose,completed,http=setup(root,PROBE,"trial_drip")

    def refresh():
        assert choose(action="keep_current")["ok"]
        return visible["dripper"]

    def use(op,fail=False,**extras):
        f=next(x for x in visible["fixtures"] if x["role"]=="planter")
        plan=dict(uid=f["uid"],op=op,**extras)
        r=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],facility=plan)
        if fail:
            assert not r["ok"],op
            return
        assert r["ok"], (op,r["execution_status"])
        completed(r,"inspect_low")
        print(op,flush=True)
        return refresh()

    with server(root,env,room):
        refresh()
        desk=next(f for f in visible["fixtures"] if f["role"]=="desk")
        completed(choose(action="daily_activity",room_id=desk["room_id"],item_id=desk["item_id"],
                         interaction_mode="computer_observe"),"computer_observe")
        r=choose(action="code_workspace",path="drip.py",run_argv=["python3","drip.py"],
                 content='print(\'{"drip":[3,18]}\')\n')
        assert r["ok"],r["execution_status"]
        completed(r,"computer_type")
        refresh()
        source=r["decision_id"]
        assert visible["sources"][source]["drip"]==[3,18]
        use("plant_seed",seed="金盏菊")
        plant=visible["garden"]["pots"]["fixture_potted_plant"]["plant"]["id"]
        use("trial_drip",True,plant=plant,source_id="unverified")
        draft=use("trial_drip",plant=plant,source_id=source)
        assert draft["report"]==dict(dry=18,full=0,empty=0,low=1,repeat=0)
        ver=dict(version=draft["version"])
        use("install_drip",True,**ver)
        use("verify_drip",**ver)
        use("install_drip",**ver)
        use("enable_drip",True,**ver)
        use("fill_drip",**ver)
        assert use("enable_drip",**ver)["phase"]=="enabled"
        use("remove_drip",True,**ver)
    with server(root,env,room):
        assert refresh()["phase"]=="fault"
        assert use("repair_drip",**ver)["phase"]=="verified"
        use("install_drip",**ver)
        use("enable_drip",**ver)
        use("stop_drip",**ver)
        assert not use("remove_drip",**ver)
        assert "dripper" not in http("GET","/state")
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    with server(root,env,room):
        assert not refresh()
        state=json.loads((data/".objects/state.json").read_text())
        assert "dripper" not in state
        use("water_plant",plant=plant,source="清水")
        assert not visible["garden"]["pots"]["fixture_potted_plant"]["plant"]["dry"]
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    print("DRIP_OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
