"""Private studies, real travel, a two-print show and a guest annotation."""
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup


def check(root):
    ui = """
    root.size = Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    var start = main.character.global_position
    main._toggle_art()
    main.art_panel.gallery_requested.emit()
    var panel = main.workshop_panel.gallery
    assert(panel.visible and main.workshop_panel.capture_blocked)
    assert(main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
    var atelier=main.objects._state.atelier
    main.objects.sync_wall(0)
    if atelier.walls.is_empty():
        assert(panel.view.frames.is_empty() and panel.textures.is_empty())
    else:
        assert(panel.view.frames.size()==2)
        var wall=main.room_builder._item_nodes.photo_wall if main.room_builder.active_room_id=="gallery" else main._house.neighbors._views.gallery.get_node("Item_photo_wall")
        assert(wall.get_node("SelectedFrames").get_child_count()==2)
        var mesh=wall.get_node("MeshPivot").get_child(0) if wall.has_node("MeshPivot") else wall.get_child(0)
        assert(not mesh.get_node("HousePhotos").visible)
        var info=main.objects._state.atelier
        assert(main.objects.Atelier.picture(info.paper.values()[0].png).get_pixel(34,8).to_html(false)=="44aa88")
        assert(not JSON.stringify(panel.view).contains("version"))
        assert(panel.textures[0].get_image().get_pixel(24,24).to_html(false)=="44aa88")
        assert(panel.textures[1].get_image().get_pixel(24,24).to_html(false)=="eebbaa")
        var click=InputEventMouseButton.new()
        click.button_index=MOUSE_BUTTON_LEFT
        click.pressed=true
        click.position=panel._rect(1).position+panel._rect(1).size*Vector2(0.25,0.75)
        panel._gui_input(click)
        panel.note.text="GUEST_DETAIL"
        var rev=panel.view.rev
        panel._send()
        assert(panel.view.frames[0].notes.is_empty())
        assert(panel.view.frames[1].notes[0].text=="GUEST_DETAIL")
        assert(not main.objects.mark_art(panel.uid,rev,panel.view.frames[1].id,Vector2.ZERO,"STALE"))
    main.workshop_panel.dismiss()
    assert(main.character.global_position==start and not main.character._is_walking)
"""
    data, env, room, visible, choose, completed, http = setup(root, ui, "hang_art")
    import canvas_studio as art

    assert art.create_canvas("sky", "Wind", data_dir=data, sync_room=False, operations=[
        dict(op="rect", x0=0, y0=0, x1=127, y1=127, color="#123456")
    ])["ok"]
    src = data / "works/canvases/sky.json"
    original = src.read_bytes()

    def refresh():
        assert choose(action="keep_current")["ok"]
        return visible["atelier"]

    def use(role, op, fail=False, **fields):
        f = next(row for row in visible["fixtures"] if row["role"] == role)
        result = choose(action="daily_activity", room_id=f["room_id"], item_id=f["item_id"],
                        facility=dict(uid=f["uid"], op=op, **fields))
        if fail:
            assert not result["ok"], op
            return
        completed(result, "paint_inspect")
        print("Verified", op, flush=True)
        return refresh()

    with server(root, env, room):
        work = refresh()["works"][0]
        ref = dict(art=work["art"], version=work["version"])
        a, b = {"#123456": "#44AA88"}, {"#123456": "#EEBBAA"}
        use("palette", "test_ink", fail=True, color="#123456")
        assert use("test", "test_ink", color="#44AA88")["paper"][0]["samples"] == ["#44AA88"]
        assert use("palette", "keep_palette", colors=["#44AA88", "#EEBBAA"])["palettes"][0][0] == "#44AA88"
        use("palette", "compare_ink", fail=True, a=a, b=a, **ref)
        study = use("palette", "compare_ink", a=a, b=b, **ref)
        assert not study["frames"] and study["pair"]["preview_a"] != study["pair"]["preview_b"]
        token = study["pair"]["token"]
        one = use("palette", "frame_art", choice="a", rim="mint", token=token, **ref)
        assert not one["walls"] and len(one["frames"]) == 1
        left = one["frames"][0]["frame"]
        two = use("palette", "frame_art", choice="b", rim="oak", token=token, **ref)
        right = next(f["frame"] for f in two["frames"] if f["choice"] == "b")
        assert src.read_bytes() == original
        use("gallery", "hang_art", fail=True, frame=left)
        assert use("gallery", "hang_art", frame=left, beside=right, share=True)["walls"]
        assert src.read_bytes() == original
        assert art.apply_strokes("sky", [dict(op="dot", x=24, y=24, color="#FF0000")],
                                 data_dir=data, sync_room=False)["ok"]
        changed = src.read_bytes()
        assert changed != original
        use("palette", "frame_art", fail=True, choice="original", rim="oak", **ref)

    with server(root, env, room):
        frames = {f["frame"]: f for f in refresh()["frames"]}
        mark = frames[right]["marks"][0]
        assert not frames[left]["marks"] and mark["x"] == .25 and mark["y"] == .75
        assert "GUEST_DETAIL" not in json.dumps(http("GET", "/state"))
        reply = dict(token=mark["token"], share=True, response="DETAIL_REPLY")
        use("gallery", "reply_art", fail=True, frame=left, **reply)
        answered = use("gallery", "reply_art", frame=right, **reply)
        assert next(f for f in answered["frames"] if f["frame"] == right)["marks"][0]["reply"] == "DETAIL_REPLY"
        use("gallery", "hang_art", frame=right, share=True)
        use("gallery", "remove_art", fail=True, frame=left)
        removed = use("gallery", "remove_art", frame=right)
        assert not removed["walls"] and len(removed["frames"]) == 2
    with server(root, env, room):
        assert not refresh()["walls"] and src.read_bytes() == changed
    print("ATELIER_OK separate paper, palette, two versions, framing, wall, notes, reply, edits and withdrawal")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
