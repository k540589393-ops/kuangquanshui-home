"""Synthetic art, temporary local port, no production cat or model."""
import tempfile
import time
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server

PROBE="""
    main.desktop_mode.set_mode(0)
    var obj=main.objects
    if obj._state.has("friend"):
        var p=obj._state.friend
        var pal=obj.friend
        assert(obj.Friend.valid(p))
        var bad=p.duplicate(true)
        bad.motion="execute"
        assert(not obj.Friend.valid(bad))
        for i in 150:
            pal.tick(main,p,.05)
            assert(pal._nav.is_walkable(pal._goal))
            assert(Vector2(pal._origin).distance_to(pal._goal)<=p.radius)
        assert(pal.tried(p.id))
        assert(not pal.pos_safe(pal._point,[pal._point]))
        var cat=main.lounge.cat.anchor()
        var before=cat.global_position
        var offset=main._house.neighbors.origins.main_room-main._house.origin
        pal._point=(cat.global_position-offset)*Vector3(1,0,1)+Vector3(.64,0,0)
        pal.tick(main,p,.01)
        assert(pal.view(p).met_cat and pal.rig.visible and cat.global_position==before)
        var overlay=load("res://scripts/desktop/companion_window.gd").new()
        overlay.hide()
        main.add_child(overlay)
        overlay.add_child(overlay.caption)
        overlay.add_child(overlay.stage)
        main.character.desktop_display=overlay
        pal.tick(main,p,.01)
        assert(p.desktop and pal.rig.get_parent()==overlay)
        main.character.desktop_display=null
        pal.tick(main,p,.01)
        assert(pal.rig.get_parent()==main)
        overlay.queue_free()
        pal.clear()
        assert(obj._state.friend.id==p.id)
"""


def check(root):
    data,env,room,visible,choose,completed,http=setup(root,PROBE,"make_friend")
    import canvas_studio as art
    assert art.create_canvas("fish","Fish",data_dir=data,sync_room=False,operations=[
        dict(op="rect",x0=22,y0=38,x1=108,y1=96,color="#39BBDD"),
        dict(op="rect",x0=2,y0=48,x1=26,y1=81,color="#EE9944")])["ok"]
    src=data/"works/canvases/fish.json"
    original=src.read_bytes()

    def refresh():
        assert choose(action="keep_current")["ok"]
        return visible["friend"]

    def use(op,ok=True,**kw):
        f=next(x for x in visible["fixtures"] if x["role"]=="easel")
        r=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                 facility=dict(op=op,uid=f["uid"],**kw))
        if not ok:
            assert not r["ok"],op
            return
        completed(r,"paint_inspect")
        print(op,flush=True)
        return refresh()

    with server(root,env,room):
        assert refresh()=={}
        w=visible["atelier"]["works"][0]
        args=dict(art=w["art"],version=w["version"],share=True,part=[0,0,2,15],motion="hop",
                  radius=3,destination="fixture_lounge_sofa")
        for invalid in [dict(version="old"),dict(part=[0,0,15,15]),dict(share=False),dict(motion="execute"),
                        dict(radius=20),dict(destination="fixture_bed")]:
            use("make_friend",False,**{**args,**invalid})
        v=use("make_friend",**args)
        assert v["awake"] and not v["desktop"] and "cells" not in v
        token=dict(token=v["id"])
        time.sleep(1.3)
        assert refresh()["tried"], (root/"run.log").read_text()[-720:]
        use("desktop_friend",False,**token)
        assert use("desktop_friend",share=True,**token)["desktop"]
        assert src.read_bytes()==original
        assert "friend" not in http("GET","/state")
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    with server(root,env,room):
        assert refresh()["desktop"]
        use("home_friend",**token)
        use("retire_friend",False,**token)
        assert not use("pause_friend",**token)["awake"]
        use("wake_friend",**token)
        use("pause_friend",**token)
        assert not use("retire_friend",**token)
        assert src.read_bytes()==original
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    print("PAPER_FRIEND_OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
