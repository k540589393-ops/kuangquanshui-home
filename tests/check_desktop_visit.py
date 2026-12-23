"""Isolated nine-room roundtrip. Substitute only the platform window in headless runs."""
import json
import tempfile
import time
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup


def check(root):
    ui = """
    main.desktop_mode.set_mode(0)
    main.invitation = FixtureGallery.new()
    main.invitation.setup(main)
    main.autonomy.kitchen.invitation = main.invitation
    main.doorstep = FakeScreen.new()
    main.doorstep.setup(main)
    main.autonomy.kitchen.doorstep = main.doorstep
    var gate = main.doorstep
    var actor = main.character
    assert(not gate.active() and actor._body_root.get_parent()==actor)
    var phase = [""]
    process_frame.connect(func():
        if gate._phase!=phase[0]:
            phase[0]=gate._phase
            var outside=gate._phase=="outside"
            if outside or not gate.active():
                assert((actor._body_root.get_parent()==actor)==(not outside))
                assert(main._house.shell.hinge.rotation.y==0)
                var stamp=FileAccess.open("res://phase",FileAccess.WRITE)
                stamp.store_string("outside" if outside else "home")
                stamp.close()
        if gate._phase=="outside" and actor._held_picture.visible and actor._reference_frame.visible:
            var held=FileAccess.open("res://held",FileAccess.WRITE)
            held.close()
        if FileAccess.file_exists("res://held") and not actor._held_picture.visible and not actor._reference_frame.visible and gate._choice=="idle":
            var cleared=FileAccess.open("res://cleared",FileAccess.WRITE)
            cleared.close()
        if FileAccess.file_exists("res://interrupt"):
            var why=FileAccess.get_file_as_string("res://interrupt")
            DirAccess.remove_absolute(ProjectSettings.globalize_path("res://interrupt"))
            if why=="sleep": gate._wall-=100
            if why=="display": gate.lost=true
            if why=="close": gate._panel.close_requested.emit()
            if why=="mode": main.desktop_mode.set_mode(1)
    )
"""
    data, env, room, visible, choose, _, http = setup(root, ui, "画室")
    harness = root / "bridge_test.gd"
    harness.write_text(harness.read_text()+"""
class FixtureGallery extends "res://scripts/integrations/work_invitation.gd":
    func _catalog()->Dictionary:
        var paper=Image.create(16,16,false,Image.FORMAT_RGBA8)
        paper.fill(Color.SEA_GREEN)
        var result={}
        _add(result,["fixture","hang"],{"kind":"画作","title":"试色","detail":"公开画","png":Marshalls.raw_to_base64(paper.save_png_to_buffer())})
        return result

class FakeScreen extends "res://scripts/desktop/doorstep.gd":
    var lost=false
    func _available()->bool: return true
    func _prepare()->bool:
        lost=false
        _panel=Overlay.new()
        _panel.hide()
        _panel.size=Vector2i(146,186)
        _panel.safe=Rect2i(12,12,1000,600)
        _panel.position=_panel.safe.end
        _home.add_child(_panel)
        _panel.add_child(_panel.stage)
        _panel.add_child(_panel.caption)
        _panel.close_requested.connect(restore)
        return true
    func _safe()->bool: return not lost
""")

    def wait(expected):
        end = time.monotonic()+4
        while time.monotonic()<end:
            if (root/"phase").exists() and (root/"phase").read_text()==expected:
                return
            time.sleep(.04)
        raise AssertionError((expected,(root/"run.log").read_text()[-1400:]))

    def visit(op):
        result = choose(action="world_expand", op="desktop_"+op)
        assert result["ok"], (result.get("execution_status"),result.get("error"),(root/"run.log").read_text()[-800:])
        wait("outside" if op=="visit" else "home")
        assert "desktop_entry" not in visible["_kitchen"]
        s = http("GET","/state")
        assert s["active_room_id"]=="gallery" and s["character_grid"][0]==0
        assert "desktop_entry" not in s
        return s["character_grid"]

    with server(root, env, room):
        mat = visit("visit")
        for activity in ("stroll","sit","idle","show","other"):
            record = choose(action="world_expand",op="desktop_activity",desktop_activity=activity)
            assert record["ok"] == (activity not in ("show","other")), record.get("execution_status")
            time.sleep(.22)
            assert http("GET","/state")["character_grid"]==mat
        assert "SCRIPT ERROR" not in (root/"run.log").read_text(), (root/"run.log").read_text()[-900:]
        assert choose(action="keep_current")["ok"]
        key = visible["_share"]["choices"][0]["key"]
        assert choose(action="keep_current",work_share=dict(op="show",keys=[key],text=""))["ok"]
        assert choose(action="world_expand",op="desktop_activity",desktop_activity="show")["ok"]
        time.sleep(.3)
        assert (root/"held").exists() and not (root/"cleared").exists()
        assert choose(action="keep_current",work_share=dict(op="withdraw"))["ok"]
        time.sleep(.24)
        assert (root/"cleared").exists()
        assert visit("return")==mat
        for problem in ("sleep","display","close","mode"):
            assert visit("visit")==mat
            (root/"interrupt").write_text(problem)
            wait("home")
            assert http("GET","/state")["character_grid"]==mat
        assert not choose(action="world_expand",op="desktop_visit")["ok"]
    with server(root, env, room):
        assert visit("visit")==mat
        before = json.loads((data/"world_index.json").read_bytes())
    with server(root, env, room):
        assert http("GET","/state")["character_grid"]==mat
        assert json.loads((data/"world_index.json").read_bytes())==before
        assert not choose(action="world_expand", op="desktop_return")["ok"]
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    print("DESKTOP_VISIT_OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
