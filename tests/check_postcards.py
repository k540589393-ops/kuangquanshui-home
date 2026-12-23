"""Disposable home. Exercise the sidebar and authenticated synthetic studio round-trip."""
import json
import tempfile
from pathlib import Path

from facility_home import setup
from check_room_roundtrip import server


def check(root):
    ui = """
    root.size=Vector2i(1440,900)
    var start=main.character.global_position
    var prior=main.autonomy.active_decision_id
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    var side=main.life_sidebar
    assert(side.activate(side.get_global_transform()*Vector2(219,side.size.y-25)))
    var panel=main.company_panel
    var desk=panel.desk
    var cards=main.company.cards
    assert(panel.visible and desk.is_visible_in_tree() and panel.capture_blocked)
    assert(main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
    assert(cards.ready)
    if cards.doc.rev==0:
        assert(desk.actions.invite.disabled)
        desk.palette.fish.pressed.emit()
        desk.board.size=Vector2(510,220)
        var click=InputEventMouseButton.new()
        click.button_index=MOUSE_BUTTON_LEFT
        click.pressed=true
        click.position=Vector2(10,210)
        desk.board._gui_input(click)
        assert(cards.doc.page.marks==[{"cell":13,"by":"you","stamp":"fish"}])
        desk._put(13)
        assert(cards.doc.page.marks.size()==1)
        desk.actions.undo.pressed.emit()
        desk.actions.scene.pressed.emit()
        desk._put(15)
        desk.actions.invite.pressed.emit()
        var old=cards.doc.rev
        assert(cards.context().scene=="薄荷草地")
        assert(not cards.edit(old,"put",7,"cat"))
        desk.actions.withdraw.pressed.emit()
        desk.actions.invite.pressed.emit()
        assert(not main.company.card_reply({"rev":old,"op":"decline"},"stale"))
        assert(not main.company.card_reply({"rev":cards.doc.rev,"op":"put","cell":15,"stamp":"cat"},"occupied"))
        panel._choose("dnd")
        assert(main.company.card_context().is_empty())
        panel._choose("available")
        assert(not main.company.card_context().is_empty())
    elif cards.doc.page.state=="paired":
        assert(cards.doc.page.marks.size()==2 and cards.doc.page.marks.back().by=="her")
        assert(main.company.card_notice().is_empty())
        desk.actions.keep.pressed.emit()
        desk.actions.prev.pressed.emit()
        assert(desk.index==0 and not desk.board.editable and desk.board.page.marks.back().stamp=="cat")
        desk.actions.back.pressed.emit()
        desk._put(1)
        desk.actions.invite.pressed.emit()
    else:
        assert(cards.doc.album.size()==1 and cards.doc.page.state=="declined")
        assert(cards.doc.page.marks.size()==1 and cards.context().is_empty())
    panel.dismiss()
    assert(main._wallpaper_active and not panel.visible and not main.character._is_walking)
    assert(start==main.character.global_position and prior==main.autonomy.active_decision_id)
"""
    data, env, room, visible, choose, _, http = setup(root, ui, "画室")
    path = data/".company/postcards.json"
    with server(root,env,room):
        waiting = path.read_bytes()
        assert "postcard" not in http("GET","/state")
        assert choose(action="keep_current")["ok"]
        assert "postcard" not in visible["_kitchen"]
        assert 9 in visible["_postcard"]["free"] and 15 not in visible["_postcard"]["free"]
        for cell in [15, False, 2.5, 24]:
            assert choose(action="keep_current",postcard=dict(op="put",cell=cell,stamp="cat"))["ok"]
            assert path.read_bytes()==waiting
        assert choose(action="keep_current",postcard=dict(op="put",cell=9,stamp="cat"))["ok"]
        first = json.loads(path.read_bytes())["page"]
        assert first["state"]=="paired" and first["marks"][-1]==dict(by="her",stamp="cat",cell=9), first
        assert choose(action="keep_current",postcard=dict(op="decline"))["ok"]
        assert json.loads(path.read_bytes())["page"]==first
    with server(root,env,room):
        assert choose(action="keep_current",postcard={"op":"decline"})["ok"]
        assert json.loads(path.read_bytes())["album"]==[first]
    with server(root,env,room):
        assert path.stat().st_mode & 0o077 == 0
    print("POSTCARD_OK sidebar, hit, withdraw, stale, DND, private reply, ignore, decline, restart, album")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
