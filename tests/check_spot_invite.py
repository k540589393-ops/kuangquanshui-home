"""Player click, voluntary answers and verified physical arrival in an isolated house."""
import json
import tempfile
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server


def check(root):
    ui = """
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    var spot=main.spot
    var card=main.spot_card
    var old=main.character.global_position
    var rid=main.room_builder.active_room_id
    assert(spot.ready and card.visible==(spot.doc.state=="arrived"))
    var target=rid
    if spot.doc.state=="arrived":
        assert(spot.doc.text=="我想看看这边。")
        assert(card.visible and card.lines.size()>=5 and card.actions.back()[0]=="more")
        assert(card.activate(card.get_global_transform()*card._button(1).get_center()) and card.page==1)
        target="kitchen" if rid!="kitchen" else "library"
    var offset=main._house.neighbors.origins[target]-main._house.origin
    var layout=main._house.neighbors.layouts[target]
    for z in range(1,int(layout.grid_size[1])-1):
        for x in range(1,int(layout.grid_size[0])-1):
            var center=offset+Vector3(x+0.5,0,z+0.5)
            if center.distance_to(old)<2: continue
            var pt=main._camera.unproject_position(center)
            if not Rect2(0,0,1440,900).has_point(pt): continue
            if main.life_sidebar.get_global_rect().has_point(pt): continue
            if main._hit_cat(pt): continue
            var norm=pt/Vector2(1440,900)*10000
            main.play_dock.choose(7)
            main._wallpaper_click((int(norm.x)<<16)+int(norm.y))
            if not spot.draft.is_empty():
                assert(spot.draft.cell==[x,z] and spot.draft.room==target)
                break
        if not spot.draft.is_empty(): break
    assert(not spot.draft.is_empty(),str(target))
    var draft=spot.draft.duplicate(true)
    spot._offer({"room":"bathroom","cell":[-1,-1]})
    assert(spot.draft==draft and spot.error!="")
    card.sync(main)
    assert(card.visible and card.actions[1][0]=="send" and spot.context().is_empty())
    assert(card.activate(card.get_global_transform()*card._button(1).get_center()))
    var last=spot.doc.rev
    assert(spot.pending() and not spot.context().is_empty())
    if target==rid:
        spot.act("withdraw",last)
        spot.draft=draft
        spot.act("send",spot.doc.rev)
        assert(not spot.answer({"rev":last,"op":"walking"},"stale"))
        assert(spot.answer({"rev":spot.doc.rev,"op":"declined","text":"这次先不了"},"skip"))
        assert(not spot.pending())
        spot.draft=draft
        spot.act("send",spot.doc.rev)
        assert(spot.answer({"rev":spot.doc.rev,"op":"walking"},"no-walk"))
        assert(not spot.answer({"rev":spot.doc.rev,"op":"arrived"},"no-walk") and spot.doc.state=="stopped")
        spot.draft=draft
        spot.act("send",spot.doc.rev)
    main.privacy_veil.set_active(true)
    main._sync_desktop_toolbar()
    assert(not card.visible and spot.context().is_empty())
    main.privacy_veil.set_active(false)
    main._sync_desktop_toolbar()
    assert(old==main.character.global_position and not main.character._is_walking)
"""
    data, env, room, visible, choose, _, http = setup(root, ui, "画室")
    from studio import spot
    assert not spot.shared({"text":" /Users/example/test"})
    file = data/".company/spot.json"
    def saved():
        return json.loads(file.read_text())
    for remote in (False, True):
        with server(root,env,room):
            before = http("GET","/state")
            dest = saved()
            assert ("spot_invite" not in before and dest["state"]=="waiting"
                    and (dest["room"]!=before["active_room_id"])==remote)
            assert choose(action="keep_current",thought="PRIVATE")["ok"]
            assert saved()==dest
            assert not choose(action="world_expand",op="visit_spot",spot_reply={"op":"declined"})["ok"]
            assert saved()==dest
            msg="我在看窗外。\n想再坐一会。"
            assert choose(action="keep_current",spot_reply=dict(op="later",text=msg),thought="PRIVATE")["ok"]
            assert saved()["state"]=="later" and saved()["text"]==msg and "PRIVATE" not in file.read_text()
            result=choose(action="world_expand",op="visit_spot",grid=[-1,-1],room_id="wrong",
                          spot_reply=dict(text="我想看看这边。",impression="刚才在看窗边。\n那片云\n看着像朵花，\n想走近点。"))
            assert result["ok"],result["outcome"]
            live=http("GET","/state")
            assert saved()["state"]=="arrived" and live["character_grid"]==dest["cell"]
            assert saved()["impression"].splitlines()[-1]=="想走近点。"
            assert live["active_room_id"]==dest["room"] and not live["walking"]
            assert not choose(action="world_expand",op="visit_spot")["ok"]
            assert file.stat().st_mode & 0o077==0
            assert "SCRIPT ERROR" not in (root/"run.log").read_text(),(root/"run.log").read_text()
    print("SPOT_OK click, consent, withdraw, stale, privacy, original reply, same-room, cross-room, arrival, replay")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
