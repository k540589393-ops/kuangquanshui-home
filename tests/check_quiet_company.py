"""Isolated household, opt-in and opt-out with no real inference."""
import json
import tempfile
from pathlib import Path

from facility_home import setup
from check_room_roundtrip import server


def check(root):
    ui = """
    root.size=Vector2i(1440,900)
    var actor = main.character
    var start = actor.global_position
    var prior = main.autonomy.active_decision_id
    var q = main.company
    var panel = main.company_panel
    assert(q.ready)
    if q.view().state=="empty":
        main.desktop_mode.set_mode(0)
        main._sync_desktop_toolbar()
        var side=main.life_sidebar
        side.activate(side.get_global_transform()*Vector2(248,side.size.y-25))
        main._sync_desktop_toolbar()
        assert(side._tools)
        side.activate(side.get_global_transform()*Vector2(205,194))
        assert(panel.visible and panel.capture_blocked)
        assert(main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
        var dining={"available":true,"dining":{"invite":{"author":"resident","status":"pending","id":"no-replay","until":4102444800}}}
        main.life_bubble.sync_kitchen(dining)
        assert(main.life_bubble._notes.size()==1)
        for key in ["busy","dnd","work","study","rest","bedtime","available"]:
            panel._states[key].pressed.emit()
            assert(main.hud._presence_mode==key and q.mode==key)
            main.life_bubble.sync_kitchen(dining)
            assert(main.life_bubble._notes.is_empty())
            if key=="dnd": assert(not q.guest(q.view().rev,30))
        panel._act(60)
        var old=q.context()
        assert(old.state=="waiting" and old.seconds==0)
        panel._act(0)
        assert(q.view().state=="ended" and not q.respond({"id":old.id,"rev":old.rev,"op":"join"},"old"))
        panel._act(60)
        var waiting=q.context()
        assert(q.respond({"id":waiting.id,"rev":waiting.rev,"op":"decline"},"a"))
        assert(q.view().seconds==0 and q.view().state=="declined")
        panel._refresh()
        panel._act(30)
        waiting=q.context()
        assert(q.respond({"id":waiting.id,"rev":waiting.rev,"op":"join"},"b"))
        assert(q.notice() and not q.respond({"id":waiting.id,"rev":waiting.rev,"op":"join"},"b"))
        q._previous=0
        q._participating=false
        q._sample(1000,1,true,"table")
        q._sample(3000,3,true,"table")
        q._sample(5000,5,false,"")
        q._sample(7000,7,true,"sofa")
        q._sample(10000,10,true,"sofa")
        q._sample(11000,99,true,"sofa")
        q._sample(31000,119,true,"")
        assert(q.view().seconds==5 and q.view().table==2 and q.view().sofa==3)
        panel._choose("dnd")
        assert(q.view().state=="ended" and not q.notice() and q.context().is_empty())
        panel._choose("study")
        panel._act(30)
        panel.dismiss()
        assert(main._wallpaper_active and not panel.visible)
    elif q.view().state=="left":
        assert(q.guest(q.view().rev,60))
        var ticket=q.context()
        assert(q.respond({"id":ticket.id,"rev":ticket.rev,"op":"join"},"restart"))
    else:
        assert(q.view().state=="interrupted" and q.context().is_empty() and q.mode=="study")
    assert(actor.global_position==start and not actor._is_walking and main.autonomy.active_decision_id==prior)
"""
    data, env, room, visible, choose, completed, http = setup(root,ui,"画室")
    import dialogue_projects
    state = data/".company/session.json"
    with server(root,env,room):
        assert dialogue_projects.get_owner_presence(data)["mode"]=="study"
        assert choose(action="keep_current")["ok"]
        assert json.loads(state.read_bytes())["state"]=="waiting"
        assert "quiet_company" not in visible["_kitchen"]
        assert choose(action="keep_current", quiet_company=dict(op="join"))["ok"]
        assert json.loads(state.read_bytes())["state"]=="joined"
        assert choose(action="keep_current", quiet_company=dict(op="leave"))["ok"]
        assert json.loads(state.read_bytes())["state"]=="left"
        assert "quiet_company" not in http("GET","/state")
    with server(root,env,room):
        assert json.loads(state.read_bytes())["state"]=="joined"
    with server(root,env,room):
        assert json.loads(state.read_bytes())["state"]=="interrupted"
    for mode in dialogue_projects.VALID_PRESENCE:
        if mode!="available":
            assert dialogue_projects.set_owner_presence(mode,data)["ok"]
            assert dialogue_projects.send_ai_message("test",data_dir=data)["deferred"]
    print("COMPANY_OK owner, opt-in, overlap, sleep, DND, private notices, leave")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
