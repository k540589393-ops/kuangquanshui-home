"""Exercise only the passage recorder on a synthetic actor, never the running home."""
from pathlib import Path
import tempfile
from facility_home import setup
from check_room_roundtrip import server

PROBE="""
    var avatar=main.character
    var original=avatar.transform
    for size in [1.,1.14]:
        avatar.scale=Vector3.ONE*size
        for i in 15000:
            var target=Vector3(1.5+sin(i*.01),0,1.5+cos(i*.01))
            avatar._place_walk_step(target)
            avatar.rotation.y=lerp_angle(avatar.rotation.y,sin(i/34.)*PI,.21)
            assert(avatar.global_position.is_equal_approx(target))
        assert(avatar.scale==Vector3.ONE*size)
    avatar.transform=original
    var j=main.objects.Joinery
    var fixture=main.objects.fixtures().fixture_paint_bench
    var layout=j.room(main,fixture).duplicate(true)
    var nav=j.nav_for(layout)
    var a={"_path":[],"_path_idx":0,"_private_use":false,"_style_mode":"test","scale":Vector3.ONE}
    var life={"recording_allowed":true,"active_decision_source":"autonomous_studio","_pending_task":{"record":true},
        "is_paused":false,"active_decision_id":"test"}
    var home={"character":a,"pathfinder":nav,"data_bridge":main.data_bridge,"autonomy":life,
        "room_builder":{"active_room_id":layout.room_id,"current_layout":layout}}
    var d=j.empty()
    d.case={"uid":fixture.uid,"at":"桌下","epoch":1,"id":"one","trial":{"size":[16,6,9]}}
    var item=j.fixture(layout,fixture.item_id)
    assert(j._belief(home,layout,d,item,{"op":"guess_lane","destination":"easel"}))
    var route=d.belief.route
    assert(route.size()>=3)
    a._path=route
    for condition in ["roundoff","partial","off_center","unrecorded","detour","door","epoch","scale","paused","visitor","nav","complete"]:
        var trace={}
        var proofs={}
        for i in route.size():
            if i==route.size()-1 and condition=="partial": break
            a._path_idx=i
            a.global_position=Vector3(route[i][0]+.5,0,route[i][1]+.5)
            var old=layout.doorways.duplicate(true)
            if i==1:
                match condition:
                    "roundoff": a.scale=Vector3(.999999,1.,.999999)
                    "off_center": a.global_position.x+=.2
                    "unrecorded": life.recording_allowed=false
                    "detour": a.global_position.z+=1
                    "door": layout.doorways[0].closed=true
                    "epoch": d.case.epoch=2
                    "scale": a.scale=Vector3.ONE*.9
                    "paused": life.is_paused=true
                    "visitor": life.active_decision_source="visitor"
                    "nav": nav.astar.set_point_solid(Vector2i(route[i][0],route[i][1]),true)
            j.arrival(home,{"joinery":d},trace,proofs)
            layout.doorways=old
            d.case.epoch=1
            a.scale=Vector3.ONE
            life.recording_allowed=true
            life.is_paused=false
            life.active_decision_source="autonomous_studio"
            nav.astar.set_point_solid(Vector2i(route[i][0],route[i][1]),false)
        assert(proofs.has(d.belief.token)==(condition in ["complete","roundoff"]),condition)
    print("PASSAGE_GUARDS_OK")
"""

if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        root=Path(folder).resolve()
        _,env,room,*_=setup(root,PROBE,"guess_lane")
        with server(root,env,room):
            assert "PASSAGE_GUARDS_OK" in (root/"run.log").read_text()
        print("PASSAGE_GUARDS_OK")
