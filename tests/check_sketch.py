"""Offline only. Exercise the real facility walk, persistence and private canvas boundary."""
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup


def check(root):
    ui = """
    var objects=main.objects
    var sketch=objects._state.sketch
    var f=objects.fixtures().fixture_easel
    var first=objects.Sketch.light(main,f)
    assert(not first.is_empty())
    var test=sketch.duplicate(true)
    test.lights=[]
    var order={"source":first.source,"station":first.station,"tone":"偏冷","op":"note_light"}
    assert(objects.Sketch.change(main,test,f,order))
    main._world_env.environment.background_color=Color.RED
    assert(objects.Sketch.light(main,f)==first)
    assert(not objects.Sketch.change(main,test,f,order))
    var orig=main._sun_light.light_color
    main._sun_light.light_color=Color("#FFBB80")
    var warm=objects.Sketch.light(main,f)
    assert(not objects.Sketch.change(main,test,f,order))
    order.source=warm.source
    order.tone="偏暖"
    assert(first.station==warm.station and warm.source!=first.source)
    assert(objects.Sketch.change(main,test,f,order) and test.lights.size()==2)
    main._sun_light.light_color=orig
    main._toggle_art()
    objects.sync_wall(0)
    if not sketch.rack.is_empty():
        assert(main.art_studio.paintings().size()==1 and main.art_studio.paintings()[0].id=="other")
        var bench=main.room_builder._item_nodes.paint_bench if main.room_builder.active_room_id=="studio" else main._house.neighbors._views.studio.get_node("Item_paint_bench")
        assert(bench.find_child("DryingSheet",true,false)!=null)
    main.art_panel.dismiss()
"""
    data, env, room, visible, choose, completed, http = setup(root, ui, "clip_draft")
    import canvas_studio as art

    def refresh():
        assert choose(action="keep_current")["ok"]
        return visible["sketch"]

    def use(role, op, fail=False, **fields):
        f = next(row for row in visible["fixtures"] if row["role"] == role)
        record = choose(action="daily_activity", room_id=f["room_id"], item_id=f["item_id"],
                        facility=dict(uid=f["uid"], op=op, **fields))
        if fail:
            assert not record["ok"], op
            return
        completed(record, "paint_inspect")
        print("Verified", op, flush=True)
        return refresh()

    ink = [dict(op="rect", x=3, y=2, w=12, h=5, color="#2277AA")]
    opts = dict(data_dir=data, sync_room=False)
    assert art.create_canvas("first", "A", operations=ink, **opts)["ok"]
    folder = data / "works/canvases"
    a, b, ptr = (folder / f"{name}.json" for name in ["first", "other", "active_canvas"])
    original = a.read_bytes()
    with server(root, env, room):
        ctx = refresh()
        sample = ctx["windows"]["fixture_easel"]
        light = dict(source=sample["source"], station=sample["station"], tone="偏暖", note="PRIVATE_NOTE")
        use("palette", "note_light", fail=True, **light)
        result = use("easel", "note_light", **light)
        assert result["lights"][0]["note"] == "PRIVATE_NOTE"
        assert "PRIVATE_NOTE" not in json.dumps(http("GET", "/state"))
        use("easel", "note_light", fail=True, **light)
        assert ptr.read_bytes() == original == a.read_bytes()
        ref = ctx["easel"]
        use("palette", "clip_draft", fail=True, art="first", version="stale")
        hung = use("palette", "clip_draft", **ref)
        token = hung["rack"]["token"]
        assert not hung["easel"] and not visible["atelier"]["works"]
        ledger = data / ".objects/state.json"
        good = ledger.read_bytes()
        ledger.write_bytes(good.replace(b"PRIVATE_NOTE", b"EDITED"))
        assert art.apply_strokes("first", ink, **opts)["error_code"] == "rack_unavailable"
        ledger.write_bytes(good)
        assert not art.list_canvases(data_dir=data)
        assert art.read_canvas(data_dir=data)["error_code"] == "on_rack"
        assert art.apply_strokes("/first", ink, reopen=True, **opts)["error_code"] == "on_rack"
        assert art.set_canvas_status("first", "completed", **opts)["error_code"] == "on_rack"
        assert ptr.read_bytes() == original == a.read_bytes()
        assert art.create_canvas("other", "B", operations=ink, **opts)["ok"]
        second = b.read_bytes()
        use("palette", "clip_draft", fail=True, **ref)
    with server(root, env, room):
        assert refresh()["rack"]["token"] == token
        use("palette", "take_draft", fail=True, token="stale")
        a.write_bytes(original + b" ")
        use("palette", "take_draft", fail=True, token=token)
        a.write_bytes(original)
        result = use("palette", "take_draft", token=token)
        assert result["last_taken"] == "first" and result["easel"]["art"] == "other"
        assert not result["rack"] and ptr.read_bytes() == second == b.read_bytes()
        assert original == a.read_bytes()
        assert art.apply_strokes("first", ink, **opts)["ok"]
        updated = json.loads(a.read_bytes())
        assert updated["strokes"][:1] == json.loads(original)["strokes"]
        assert updated["next_stroke_index"] == 3 and b.read_bytes() == second
        assert http("POST", "/update_canvas", dict(artwork_id="first", pixel_grid=updated["pixels"]))["ok"]
        layout = http("GET", "/state")["room_layout"]
        assert not next(i for i in layout["items"] if i["type"] == "easel").get("pixel_grid")
    print("DRY_OK notes, sources, private clip, restart, second sheet and explicit resume")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
