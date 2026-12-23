"""Player gestures and synthetic resident response in an isolated Godot home."""
import tempfile
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server


def check(root):
    ui = """
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    var h=main.handplay
    var old=main.character.global_position
    var cam=main._camera
    var pt=cam.unproject_position(old+Vector3.UP*0.85)
    var norm=pt/Vector2(1440,900)*10000
    main._wallpaper_click((int(norm.x)<<16)+int(norm.y))
    assert(h.visible and h.state=="menu" and h.context().is_empty(),str(pt))
    h.play("more")
    assert(h.activate(h.get_global_transform()*h._button(0).get_center()))
    assert(h.context().kind=="wave" and not main.character.greeting_active())
    var last=h.rev
    h.act("cancel")
    assert(h.open())
    h.act("flower")
    assert(not h.answer({"rev":last,"op":"wave"},"stale"))
    assert(h.answer({"rev":h.rev,"op":"accept","text":"喜欢这个颜色。"},"take"))
    assert(h.lines==["喜欢这个颜色。"] and not main.character.greeting_active())
    h.burst-=950
    h._gesture()
    assert(h.answer_hand=="accept" and h.token.get_child_count()==7)
    h.act("again")
    h.act("game")
    h.act("rock")
    assert(h.context()=={"rev":h.rev,"kind":"game"})
    assert(h.answer({"rev":h.rev,"op":"scissors"},"match") and h.title=="你赢了")
    h.burst-=950
    h._gesture()
    assert(h.answer_hand=="scissors" and h.token.get_child_count()==3)
    h.burst-=2300
    h._gesture()
    assert(h.answer_hand=="" and h.token==null)
    h.act("again")
    h.act("wave")
    h.until=0
    assert(h.context().is_empty())
    h.sync(main)
    assert(h.state=="expired")
    h.act("again")
    h.act("wave")
    h.act("hide")
    assert(h.state=="small" and h.context().kind=="wave")
    main.privacy_veil.set_active(true)
    main._sync_desktop_toolbar()
    assert(not h.visible and h.context().is_empty())
    main.privacy_veil.set_active(false)
    main._sync_desktop_toolbar()
    assert(h.visible and h.open())
    assert(old==main.character.global_position and not main.character._is_walking)
"""
    data, env, room, visible, choose, _, http = setup(root, ui, "画室")
    from studio import kitchen
    with server(root,env,room):
        state = http("GET","/state")
        assert "handplay" not in state
        auth, view = kitchen.prepare(data, state, http)
        rev = view["handplay"]["rev"]
        assert choose(action="keep_current")["ok"]
        assert kitchen.prepare(data, state, http)[1]["handplay"]["rev"] == rev
        choice = dict(op="wave", text="下午好呀。")
        result=choose(action="keep_current", hand_reply=choice)
        assert result["ok"] and "hand_reply" not in result
        assert "handplay" not in kitchen.prepare(data, state, http)[1]
        assert not kitchen._call(http,auth,"handplay",decision="repeat",order=dict(choice,rev=rev))["ok"]
        assert state["character_grid"]==http("GET","/state")["character_grid"]
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    print("HAND_OK wave, flower, secret hand, cancel, expiry, silence, voluntary answer, replay")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
