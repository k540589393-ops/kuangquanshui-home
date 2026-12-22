"""Synthetic real travel, contact, private drafts, object history and empty slots."""
import json
import urllib.error
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var obj=main.objects
    obj.sync_wall(0)
    var state=obj._state.duplicate(true)
    if state.objects.is_empty():
        assert(obj._make(state,"木料","Test","hand",0,"resident"))
        assert(obj._save(state))
    if obj.relief_visible():
        var niche=obj.ExhibitRoom._base(main.room_builder._item_nodes.lounge_sofa)
        assert(niche.get_node("ReliefSlot").get_meta("tile")=="wave_v1")
    var a=main.character
    var lib=obj.ExhibitRoom
    var room=main.room_builder
    var seen={}
    process_frame.connect(func():
        if room.active_room_id=="gallery" and room._item_nodes.has("display_case"):
            var base=lib._base(room._item_nodes.display_case)
            var stool=base.get_node_or_null("TurnSeat")
            if stool:
                assert(stool.position.is_equal_approx(lib.AXIS))
                if a.stool_occupied and not seen.has("occupied"):
                    var f=obj.fixtures().fixture_display_case
                    assert(not lib.change(main,obj._state.duplicate(true),f,{"op":"turn_stool","face":"屋内"}))
                    seen.occupied=true
                if a.facility_op=="turn_stool" and a.facility_contact:
                    assert(not is_equal_approx(stool.rotation.y,0.0) or stool.get_meta("face")=="鲸鱼")
                if a.facility_op=="sit_stool" and a.facility_contact:
                    assert(seen.has("occupied") and not a.stool_occupied)
                if base.has_node("WhaleTag"):
                    assert(base.get_node("WhaleStatue").visible)
                    assert(base.get_node("WhaleTag").get_meta("line")=="游过静静的蓝色")
                    seen.tag=true
                if base.has_node("Exhibits"):
                    assert(not base.has_node("WhaleTag"))
                    seen.changed=true
        if room.active_room_id=="main_room" and room._item_nodes.has("lounge_sofa"):
            var shelf=lib._base(room._item_nodes.lounge_sofa)
            if seen.has("withdrawing") and not obj.relief_visible() and shelf:
                assert(shelf.get_node("ReliefSlot").get_meta("tile")=="")
                FileAccess.open("res://empty",FileAccess.WRITE).close()
            if a.facility_op=="hide_relief": seen.withdrawing=true
        if a.facility_op.is_empty() or not a.facility_contact: return
        var label=preload("res://scripts/ui/bubble_content.gd").activity(a,main.autonomy,"display_case")
        if label.is_empty(): return
        assert(label[1]==obj.label(a.facility_op))
        if a.facility_op=="lift_tag": assert(seen.has("tag"))
        if a.facility_op=="note_place": assert(seen.has("changed"))
        var f=FileAccess.open("res://saw_"+a.facility_op,FileAccess.WRITE)
        f.store_string(label[1])
        f.close()
    )
"""


def check(root):
    data,env,room,v,choose,completed,http=setup(root,PROBE,"show_relief")
    case="fixture_display_case"
    def view():
        assert choose(action="keep_current")["ok"]
        return v["gallery"]

    def act(op,fail=False,item="display_case",**fields):
        f=next(row for row in v["fixtures"] if row["item_id"]==item)
        rec=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                   facility=dict(op=op,uid=f["uid"],**fields))
        if fail:
            assert not rec["ok"],op
            return
        completed(rec,"inspect_low")
        assert (root/("saw_"+op)).read_text()
        print(op,flush=True)
        return view()

    with server(root,env,room):
        assert not view()["tags"]
        oid,=v["objects"]
        act("write_tag",True,note=" ")
        first=act("write_tag",note="游过静静的蓝色")
        tag,=first["drafts"]
        assert not first["tags"]
        act("place_tag",True,token=tag)
        assert act("place_tag",token=tag,share=True)["tags"][case]==tag
        act("sit_stool",True)
        assert act("turn_stool",face="鲸鱼")["seats"][case]=="鲸鱼"
        act("turn_stool",True,face="鲸鱼")
        assert act("sit_stool")["seats"][case]=="鲸鱼"
        assert act("turn_stool",face="屋内")["seats"][case]=="屋内"
        removed=act("lift_tag",token=tag)
        assert not removed["tags"] and removed["drafts"]==first["drafts"]
        act("place_tag",token=tag,share=True)
        assert not act("show",object_id=oid,slot=1,share=True)["tags"]
        act("place_tag",True,token=tag,share=True)
        place=v["objects"][oid]["placed"]["token"]
        act("note_place",True,object_id=oid,token="stale")
        old=act("note_place",object_id=oid,token=place)["past"][place]
        act("take",object_id=oid)
        assert v["objects"][oid]["at"]=="hand" and "placed" not in v["objects"][oid]
        act("show",object_id=oid,slot=2,share=True)
        assert v["objects"][oid]["slot"]==2 and view()["past"][place]["then"]["slot"]==1
        act("note_place",True,object_id=oid,token=place)
        print("EXHIBIT_OK",flush=True)
        sofa="lounge_sofa"
        act("show_relief",True,item=sofa,token="wave_v1")
        shown=act("show_relief",item=sofa,token="wave_v1",share=True)
        assert list(shown["tiles"].values())==["wave_v1"]
        try:
            http("POST","/capture_preview",{})
            raise AssertionError("relief leaked to capture")
        except urllib.error.HTTPError as exc:
            assert exc.code==409 and json.loads(exc.read())["error"]=="private_overlay"
        assert "leaf_v1" not in json.dumps(http("GET","/state"))
        act("show_relief",True,item=sofa,token="leaf_v1",share=True)

    with server(root,env,room):
        assert view()["past"][place]==old and not view()["tags"]
        assert view()["drafts"]==first["drafts"]
        act("hide_relief",True,item=sofa,token="leaf_v1")
        assert not act("hide_relief",item=sofa,token="wave_v1")["tiles"]
        assert (root/"empty").exists()
        assert all(place not in f.read_text() and "游过静静" not in f.read_text() for f in data.glob("*.jsonl"))
        print("RELIEF_OK",flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
