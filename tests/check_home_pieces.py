"""Synthetic decisions, real multi-room travel, fixture checks and rendered nodes."""
from pathlib import Path
import json
import tempfile
import time
from facility_home import setup
from check_room_roundtrip import server

PROBE = """
    var obj=main.objects
    obj.sync_wall(0)
    var a=main.character
    var fixtures=obj.fixtures()
    var p=obj.Pieces
    var sofa=fixtures.fixture_lounge_sofa
    var model=p.Goods._nodes(main,sofa)[0].get_node("HomePiece")
    var lamp=model.get_node("Shade")
    assert(lamp.has_node("Panel6/Glass") and not lamp.has_node("Panel7"))
    assert(lamp.get_node("Glow").light_energy==0 and not lamp.get_node("Core").material_override.emission_enabled)
    assert(not p.change({},sofa,{"op":"pendant_panel","slot":5,"color":"海沫"}))
    assert(not p.change({},sofa,{"op":"pendant_panel","slot":1.5,"color":"浅紫"}))
    root.size=Vector2i(1280,800)
    main.desktop_mode.set_mode(0)
    var place=a.global_position
    var original=obj._state.linen.duplicate(true)
    main._desktop_action(6)
    var panel=main.workshop_panel.household
    panel.get_node("Furniture").pressed.emit()
    var ui=panel.devices
    assert(ui.is_visible_in_tree())
    assert(main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
    ui.get_node("pendant").pressed.emit()
    assert(ui.actions.size()==4)
    var old=ui.rev
    ui.actions[0].pressed.emit()
    assert(not obj.guest_piece(sofa.uid,old,{"op":"pendant_off"}))
    assert(p.Goods._nodes(main,sofa)[0].get_node("HomePiece/Shade/Glow").light_energy>0)
    ui.actions[0].pressed.emit()
    ui.get_node("bath").pressed.emit()
    ui.actions[0].pressed.emit()
    assert(ui.actions.size()==1 and ui.actions[0].get_meta("choice").op=="bath_empty")
    assert(not obj.guest_piece(ui.uid,ui.rev,{"op":"bath_soak"}))
    assert(p.Goods._nodes(main,fixtures.fixture_washbasin)[0].has_node("HomePiece/Insert/Water"))
    ui.actions[0].pressed.emit()
    ui.get_node("rack").pressed.emit()
    var rack=p.Goods._nodes(main,fixtures.fixture_linen_rack)[0].get_node("HomePiece")
    for i in 3: assert(rack.has_node("Bar"+str(i+1)) and rack.has_node("Clip"+str(i)))
    assert(not p.valid("rack",{"folded":false,"bars":[true,true,true],"linen":[2,2]}))
    assert(not p.valid("bath",{"insert":false,"water":true,"uses":0}))
    assert(obj._state.linen==original and a.global_position==place)
    ui.close()
    main.workshop_panel.dismiss()
    process_frame.connect(func():
        if a.facility_op.is_empty() or not a.facility_contact: return
        if a.facility_op=="bath_soak" and a._anim_time-a._counter_started<3.5:
            assert(a.bath_feet.size()==2 and not a._left_leg.get_node("Limb").visible)
        if a.facility_op=="bath_empty":
            assert(a.bath_feet.is_empty() and a._left_leg.get_node("Limb").visible)
        var label=preload("res://scripts/ui/bubble_content.gd").activity(a,main.autonomy,a._interact_room.get_item_config(a._interact_item_id).type)
        if label.is_empty(): return
        assert(label[1]==obj.label(a.facility_op))
        FileAccess.open("res://seen_"+a.facility_op,FileAccess.WRITE).close()
    )
"""


def check(root):
    data, env, room, v, choose, completed, http = setup(root, PROBE, "home_pieces")

    def sync():
        assert choose(action="keep_current")["ok"]
        return v["home_pieces"]

    def act(item, op, fail=False, **kw):
        f = next(x for x in v["fixtures"] if x["item_id"]==item)
        uid=f["uid"]
        result=choose(action="daily_activity",room_id=f["room_id"],item_id=item,
                      facility=dict(uid=uid,op=op,**kw))
        if fail:
            assert not result["ok"],op
            return
        completed(result,"inspect_low")
        assert (root/("seen_"+op)).exists(),op
        print(op,flush=True)
        return sync()[uid]["state"]

    with server(root,env,room):
        assert not sync()["fixture_lounge_sofa"]["state"]["lit"]
        assert act("lounge_sofa","pendant_on")["lit"]
        assert act("lounge_sofa","pendant_panel",slot=1,color="浅紫")["panels"][0]=="浅紫"
        act("lounge_sofa","pendant_panel",True,slot=5,color="浅紫")
        assert not act("lounge_sofa","pendant_off")["lit"]
        act("washbasin","bath_soak",True)
        assert not act("washbasin","bath_remove")["insert"]
        act("washbasin","bath_fill",True)
        assert act("washbasin","bath_insert")["insert"]
        assert act("washbasin","bath_fill")["water"]
        act("washbasin","bath_remove",True)
        assert act("washbasin","bath_soak")["uses"]==1
        assert not act("washbasin","bath_empty")["water"]
        def rack(op, fail=False, **kw):
            return act("linen_rack","rack_"+op,fail,**kw)
        rack("fold",True)
        rack("store",True,slot=1)
        assert rack("take",slot=1,kind="奶油巾")["linen"]==[0,2]
        rack("hang",True,slot=2,kind="奶油巾")
        rack("take",slot=2,kind="小鲸布")
        for slot in range(1,4):
            assert not rack("store",slot=slot)["bars"][slot-1]
        assert rack("fold")["folded"]
        rack("fit",True,slot=2)
        assert not rack("open")["folded"]
        rack("fit",slot=3)
        assert rack("hang",slot=3,kind="小鲸布")["linen"]==[0,3]
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    # A voluntary hold can retain a previous target even after the work ended.
    path=data/"active_decision_state.json"
    held=json.loads(path.read_bytes())
    held.update(status="holding_current",activity_name="休息",lock_until=time.time()+360)
    path.write_text(json.dumps(held))
    with server(root,env,room):
        restored=http("GET","/state")
        assert restored["active_decision"]["decision_id"]==held["decision_id"]
        assert restored["current_pose"]=="idle" and not restored["activity_in_progress"]
        assert sync()["fixture_linen_rack"]["state"]["linen"]==[0,3]
        assert sync()["fixture_washbasin"]["state"]["uses"]==1
        assert sync()["fixture_lounge_sofa"]["state"]["panels"][0]=="浅紫"
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    print("PIECES_OK fixture contacts, privacy, persistence, receipts")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
