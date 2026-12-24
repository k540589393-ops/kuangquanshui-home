"""An opt-in object reflection travels with the cup. No live service or real model."""
import tempfile
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server


def check(root):
    data,env,room,_,_,completed,http=setup(root,"","")
    import autonomous_studio
    observed={}
    private="蓝边杯像一小片浪花"

    def turn(action="keep_current", **fields):
        def answer(prompt,payload):
            assert "initiative.personal" in prompt
            observed.update(payload["initiative"]["personal"])
            observed["cup"]=payload["facilities"]["keepsakes"]["items"]["cup"]
            observed["fixtures"]=payload["facilities"]["fixtures"]
            assert observed["practice"]["cooking"]["level"]==payload["kitchen"]["level"]
            return dict(action=action,**fields)
        return autonomous_studio.step(data_dir=data,workspace_root=root/"workspace",
            apply_to_room=True,trigger="scheduled_heartbeat",llm_callable=answer,http_callable=http)

    with server(root,env,room):
        start=http("GET","/state")["character_grid"]
        assert turn(initiative=dict(op="reflect",kind="object",about="pocket:cup",text=private))["ok"]
        assert not observed["entries"] and not observed["cup"]["at"]
        assert start==http("GET","/state")["character_grid"]
        assert turn()["ok"]
        note=observed["entries"][0]
        assert note["text"]==private and note["present"]
        f=next(f for f in observed["fixtures"] if f["item_id"]=="computer")
        result=turn("daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                    facility=dict(uid=f["uid"],op="place_keepsake",object_id="cup",slot=1))
        completed(result,"inspect_low")
    with server(root,env,room):
        assert turn()["ok"]
        assert observed["cup"]["at"]==f["uid"] and observed["entries"]==[note]
        assert private not in str(http("GET","/state"))
        assert turn(initiative=dict(op="retire",id=note["id"]))["ok"]
        assert turn()["ok"] and not observed["entries"]
        assert private not in (data/".initiative.json").read_text()
        for path in data.rglob("*.jsonl"):
            assert private.encode() not in path.read_bytes(), path.name
    print("PERSONAL_OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
