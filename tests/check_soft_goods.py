"""Multiple reboots. Only the fixture in this test supplies a synthetic cat position."""
import json
import tempfile
from pathlib import Path
from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var obj=main.objects
    if main.foyer.guest().is_empty():
        assert(main.foyer.post("PRIVATE_ONE") and main.foyer.post("PRIVATE_TWO"))
    assert(not JSON.stringify(main.foyer.guest()).contains("tray"))
    obj.sync_wall(0)
    var couch=obj.fixtures().fixture_lounge_sofa
    var base=obj.Textiles._nodes(main,couch)[0]
    var cat=main.lounge.cat.anchor()
    if cat!=null:
        var old=cat.global_position
        cat.global_position=base.to_global(Vector3(1.5,.81,.55))
        var state=obj._state.duplicate(true)
        state.textiles=obj.Textiles.initial()
        assert(not obj.Textiles.change(main,state,couch,{"op":"flip_cushion","face":"素蓝"}))
        cat.global_position=base.to_global(Vector3(2.25,.75,.65))
        assert(not obj.Textiles.change(main,state,couch,{"op":"lift_throw"}))
        assert(cat.global_position.is_equal_approx(base.to_global(Vector3(2.25,.75,.65))))
        cat.global_position=old
        FileAccess.open("res://occupied",FileAccess.WRITE).close()
    if obj._state.has("textiles"):
        var hook=obj.Textiles._nodes(main,obj.fixtures().fixture_wardrobe)[0]
        assert(hook.has_node("SpareApron") and not main.character._body_root.has_node("SpareApron"))
        assert(is_equal_approx(absf(base.get_node("WhaleCushion").rotation.x),PI))
        assert(base.get_node("SeaThrow").visible)
    var a=main.character
    process_frame.connect(func():
        if obj._state.has("textiles"):
            var t=obj._state.textiles
            var root_body=a._body_root
            if t.apron.at=="身上":
                assert(root_body.has_node("SpareApron"))
                assert(not obj.Textiles._nodes(main,obj.fixtures().fixture_wardrobe)[0].has_node("SpareApron"))
            if t.blanket.at=="身上":
                assert(root_body.has_node("DrapedThrow"))
                assert(not obj.Textiles._nodes(main,couch)[0].get_node("SeaThrow").visible)
        if a.facility_op.is_empty() or not a.facility_contact: return
        var label=preload("res://scripts/ui/bubble_content.gd").activity(a,main.autonomy,"closet")
        if label.is_empty(): return
        assert(label[1]==obj.label(a.facility_op))
        var f=FileAccess.open("res://saw_"+a.facility_op,FileAccess.WRITE)
        f.store_string(label[1])
        f.close()
    )
"""


def check(root):
    data,env,room,v,choose,completed,http=setup(root,PROBE,"flip_cushion")
    mailbox=data/".foyer/state.json"

    def refresh():
        assert choose(action="keep_current")["ok"]
        return v["textiles"]

    def act(op,fail=False,**fields):
        letter=op in ("browse_mail","take_letter","read_tray")
        name="photo_wall" if letter else ("wardrobe" if op.endswith("apron") else "lounge_sofa")
        f=next(x for x in v["fixtures"] if x["item_id"]==name)
        result=choose(action="daily_activity",room_id=f["room_id"],item_id=name,
                      facility=dict(uid=f["uid"],op=op,**fields))
        if fail:
            assert not result["ok"],op
            return
        completed(result,"read" if letter else "inspect_low")
        assert (root/("saw_"+op)).read_text()
        print(op,flush=True)
        return refresh()

    def notes():
        return {n["text"]:n for n in json.loads(mailbox.read_bytes())["notes"]}

    with server(root,env,room):
        orig=refresh()
        assert not v["mailbox"]
        assert act("flip_cushion",face="素蓝")["pillow"]["face"]=="素蓝"
        act("flip_cushion",True,face="素蓝")
        assert act("lift_throw")["blanket"]["at"]=="手里"
        assert act("lay_throw",side="左")["blanket"]["at"]=="左"
        act("cover_throw",True)
        act("lift_throw")
        assert act("cover_throw")["blanket"]["at"]=="身上"
        assert act("lift_throw")["blanket"]["id"]==orig["blanket"]["id"]
        act("lay_throw",side="右")
        assert act("take_apron")["apron"]["at"]=="手里"
        assert act("hang_apron")["apron"]["at"]=="挂钩"
        act("wear_apron",True)
        assert act("take_apron")["apron"]["at"]=="手里"
        assert act("wear_apron")["apron"]["at"]=="身上"
        act("hang_apron",True)
        assert act("remove_apron")["apron"]["at"]=="手里"
        assert act("hang_apron")["apron"]["id"]==orig["apron"]["id"]
        print("CLOTH_OK",flush=True)
        assert not v["mailbox"]
        act("browse_mail")
        mail=v["mailbox"]
        assert len(mail["envelopes"])==2 and not mail["tray"]
        first,second=mail["envelopes"]
        act("take_letter",token=second["token"])
        assert v["mailbox"]["tray"]==second and v["mailbox"]["envelopes"]==[first]
        assert not any(n["seen"] for n in notes().values()) and notes()["PRIVATE_TWO"]["tray"]
        act("take_letter",True,token=first["token"])

    with server(root,env,room):
        current=refresh()
        assert current["pillow"]["face"]=="素蓝" and current["apron"]["at"]=="挂钩"
        assert not any(n["seen"] for n in notes().values())
        act("browse_mail")
        act("read_tray",True,token=first["token"])
        act("read_tray",token=second["token"])
        assert notes()["PRIVATE_TWO"]["seen"] and not notes()["PRIVATE_TWO"].get("tray")
        assert not notes()["PRIVATE_ONE"]["seen"]
        assert (root/"occupied").exists()
        for secret in ("PRIVATE_",first["token"],second["token"]):
            assert secret not in json.dumps(http("GET","/state"))
            assert all(secret not in f.read_text() for f in data.glob("*.jsonl"))
        print("PRIVATE_TRAY_OK",flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
