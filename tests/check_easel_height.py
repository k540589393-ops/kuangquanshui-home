"""Exercise the same physical paper across height changes, reload and a new mark."""
import json
import tempfile
from pathlib import Path
from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var a=main.character
    process_frame.connect(func():
        var room=main.room_builder
        if room.active_room_id!="studio": return
        var base=room._item_nodes.easel.get_node("MeshPivot/Easel")
        var image=base.get_node_or_null("Artwork")
        if image==null: return
        if a._current_pose=="paint" and a._brush_miss<INF:
            var low=a.painting_low
            assert(is_equal_approx(image.position.y,1.1+room.easel_height("easel")))
            assert(is_equal_approx(base.get_node("HeightLatch").position.y,room.easel_height("easel")))
            assert(is_zero_approx(base.get_node("Tripod").position.y))
            assert(is_equal_approx(base.get_node("MatteMesh").position.y,room.easel_height("easel")))
            assert(low==(room.easel_height("easel")<0))
            if low: assert(a._paint_seat.visible and a._right_leg.rotation.x<-.5)
            var f=FileAccess.open("res://low" if low else "res://high",FileAccess.WRITE)
            f.store_string(str(a._brush_miss))
            f.close()
    )
"""


def check(root):
    data, env, room, v, choose, completed, http = setup(root, PROBE, "adjust_easel")
    import canvas_studio as art
    dot = dict(op="dot", x=12, y=40, color="#C38621")
    assert art.create_canvas("lake", "lake", operations=[dot], data_dir=data, sync_room=False)["ok"]
    pic = data / "works/canvases/lake.json"
    uid = "fixture_easel"

    def stand():
        assert choose(action="keep_current")["ok"]
        return v["sketch"]["stands"][uid]

    def shift(level, fail=False, **fields):
        before = pic.read_bytes()
        setting = dict(stand(), **fields)
        setting["level"] = level
        record = choose(action="daily_activity", room_id="studio", item_id="easel",
                        facility=dict(op="adjust_easel", uid=uid, **setting))
        if fail:
            assert not record["ok"]
            return
        completed(record,"paint_inspect")
        assert stand()["level"] == level and pic.read_bytes() == before
        assert http("GET","/state")["last_execution_fact"]["contact"]
        print("Shifted", level, flush=True)

    def mark(x, key):
        previous = json.loads(pic.read_bytes())
        rec = choose(action="paint_canvas", mode="resume", artwork_id="lake", operations=[dict(dot,x=x,y=64)])
        completed(rec, "paint_strokes")
        sheet = json.loads(pic.read_bytes())
        assert sheet["strokes"][:-1] == previous["strokes"] and sheet["pixels"][64][x] == dot["color"]
        distance = float((root / key).read_text())
        print("Tip distance", key, distance, flush=True)
        assert distance < .13

    with server(root, env, room):
        assert stand()["level"]=="站画"
        shift("站画",True)
        shift("坐画",True,version="stale")
        shift("坐画",True,station="wrong")
        shift("坐画")
    with server(root, env, room):
        assert stand()["level"]=="坐画"
        mark(64, "low")
        shift("站画")
        mark(65, "high")
        assert not (root / "run.log").read_text().count("SCRIPT ERROR")
        print("EASEL_OK", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
