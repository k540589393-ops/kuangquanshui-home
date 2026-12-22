"""Disposable nine-room home. Artificial garden time only inside its temporary ledger."""
import json
import tempfile
from pathlib import Path
from check_room_roundtrip import server
from facility_home import setup


PROBE = """
    var obj=main.objects
    var g=obj.Garden
    var uid=obj.fixtures().fixture_potted_plant.uid
    var d=obj._state.garden
    var position=main.character.global_position
    if d.pots.is_empty():
        main.desktop_mode.set_mode(0)
        main._desktop_action(6)
        main.workshop_panel.household.entries.planter.pressed.emit()
        var panel=main.workshop_panel.garden
        assert(panel.visible and panel.uid==uid and panel.view.photos.is_empty())
        assert(main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
        var rev=panel.revision
        panel.supplies[0].pressed.emit()
        assert(not obj.leave_garden(uid,rev,"蓄水瓶"))
        panel.supplies[1].pressed.emit()
        assert(panel.view.bottle and panel.supplies[0].disabled)
        main.workshop_panel.dismiss()
        var dry=g.empty()
        var f={"role":"planter","uid":"probe"}
        var t=123456789
        assert(g.change(dry,f,{"op":"plant_seed","seed":"金盏菊"},t))
        var p=dry.pots.probe
        assert(not g.change(dry,f,{"op":"plant_seed","seed":"波斯菊","replace":true,"plant":p.id},t))
        for h in [0,3,10,24,48]:
            var snap=g.state(p,t+h*3600)
            assert(snap.stage=={0:"播种",3:"发芽",10:"长叶",24:"花苞",48:"花苞"}[h])
            if h>0 and h<=24: assert(g.state(p,t+h*3600-1).stage!=snap.stage)
        assert(g.state(p,t+86400)==g.state(p,t+864000))
        var refill={"op":"water_plant","plant":p.id,"source":"清水"}
        assert(not g.change(dry,f,refill,t-1))
        assert(g.change(dry,f,refill,t+864000))
        assert(g.state(p,t+864000+86400).stage=="开花")
        assert(g.change(dry,f,{"op":"plant_seed","seed":"波斯菊","replace":true,"plant":p.id},t+864000+86400))
        assert(not g.change(dry,f,refill,t+864000+86400))
        assert(g.valid(dry))
    else:
        assert(g.valid(d))
        var next=obj._state.duplicate(true)
        var p=next.garden.pots[uid]
        if d.photos.size()==1 and d.study.is_empty():
            assert(not d.photos.values()[0].shared and g.guest(d,uid,int(Time.get_unix_time_from_system())).photos.is_empty())
            p.since-=26*3600
            assert(obj._save(next))
        elif d.photos.size()==1:
            p.since-=25*3600
            assert(obj._save(next))
        else:
            assert(d.photos.size()==2 and g.guest(d,uid,int(Time.get_unix_time_from_system())).photos.is_empty())
        obj.sync_wall(0)
        var f=obj.fixtures()[uid]
        var wrapper=main.room_builder._item_nodes.get(f.item_id) if f.room_id==main.room_builder.active_room_id else main._house.neighbors.get_node("View_"+f.room_id+"/Item_"+f.item_id)
        assert(wrapper.has_node("SeedPot"))
    assert(position==main.character.global_position)
"""


def check(root):
    data,env,room,visible,choose,completed,http=setup(root,PROBE,"plant_seed")

    def refresh():
        assert choose(action="keep_current")["ok"]
        return visible["garden"]

    def use(op, fail=False, **args):
        study = op in ("study_plant","clear_study")
        f=next(x for x in visible["fixtures"] if x["role"]==("easel" if study else "planter"))
        r=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                 facility=dict(uid=f["uid"],op=op,**args))
        if fail:
            assert not r["ok"],op
            return
        completed(r,"paint_inspect" if study else "inspect_low")
        print(op,flush=True)
        return refresh()

    uid="fixture_potted_plant"
    with server(root,env,room):
        pot=refresh()["pots"][uid]
        assert not pot["plant"] and pot["bottle"] and "矢车菊" in pot["seeds"]
        pot=use("plant_seed",seed="矢车菊")["pots"][uid]
        plant=pot["plant"]["id"]
        assert "矢车菊" not in pot["seeds"]
        use("water_plant",True,plant=plant,source="蓄水瓶")
        photos=use("plant_photo",plant=plant,stage="播种")["photos"]
        first,=photos
        use("plant_photo",True,plant=plant,stage="播种")
        use("share_plant",True,photo=first)
    with server(root,env,room):
        pot=refresh()["pots"][uid]
        assert pot["plant"]["dry"] and pot["plant"]["stage"]=="花苞"
        use("plant_photo",True,plant=plant,stage="播种")
        pot=use("water_plant",plant=plant,source="蓄水瓶")["pots"][uid]
        assert not pot["bottle"] and not pot["plant"]["dry"]
        view=use("study_plant",photo=first)
        assert len(view["study"]["fixture_easel"]["reference"]["rows"])==24
        assert view["photos"]==photos
    with server(root,env,room):
        assert refresh()["pots"][uid]["plant"]["stage"]=="开花"
        view=use("plant_photo",plant=plant,stage="开花")
        second,=set(view["photos"])-{first}
        assert view["photos"][first]["stage"]=="播种"
        assert use("share_plant",photo=second,share=True)["photos"][second]["shared"]
        assert not use("hide_plant",photo=second)["photos"][second]["shared"]
        assert not use("clear_study",photo=first)["study"]
    with server(root,env,room):
        assert len(refresh()["photos"])==2
        for path in data.rglob("*.jsonl"):
            assert first.encode() not in path.read_bytes() and second.encode() not in path.read_bytes(), path
        assert "garden" not in http("GET","/state")
        stored=json.loads((data/".objects/state.json").read_text())["garden"]
        assert stored["photos"][first]["png"]!=stored["photos"][second]["png"]
        completed(choose(action="daily_activity",room_id="workshop",item_id="tool_wall",
                         interaction_mode="inspect_low"),"inspect_low")
        from studio import workshop

        def move(rid, edit):
            r=choose(action="workshop",op="preview",room_id=rid,edits=[edit])
            assert r["ok"], r
            assert choose(action="workshop",op="apply",plan_id=r["outcome"]["plan_id"])["ok"]

        move("library",dict(item_id="potted_plant",pack=True,relocate=True))
        assert uid not in refresh()["pots"]
        assert uid in workshop.packed(data)
        dest=workshop.target(data,"studio")[0]
        for cell in workshop.survey(dest)["free"]:
            edit=dict(piece_id=uid,item_id="potted_plant",grid=cell)
            try:
                workshop.check_cells(workshop.build(data,dest,dict(edits=[edit])))
            except ValueError:
                continue
            move("studio",edit)
            break
        else:
            raise AssertionError("no suitable cell")
        assert refresh()["pots"][uid]["plant"]["id"]==plant
        assert json.loads((data/".objects/state.json").read_text())["garden"]==stored
    with server(root,env,room):
        assert refresh()["pots"][uid]["plant"]["stage"]=="开花"
        assert use("share_plant",photo=second,share=True)["photos"][second]["shared"]
        assert http("GET","/state")["active_room_id"]=="studio"
    print("PLANT_MOVE_OK")
    print("GARDEN_OK gifts, sow, germinate, leaves, dry, water, bloom, photo, share, hide, study and restart")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
