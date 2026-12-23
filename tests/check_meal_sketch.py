"""Offline end-to-end painting interruption, exact serving and new work."""
import hashlib
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var life=main.autonomy
    var bubbles=preload("res://scripts/ui/bubble_content.gd")
    var fake={"_private_use":false,"frozen_motion":false,"_is_walking":false,"_current_pose":"paint","paint_step":"meal"}
    var fact={"_active_requested_action":"paint_strokes","_active_event_id":"p","_active_reached_target":true}
    assert(bubbles.activity(fake,fact,"easel")[1]=="餐桌速写")
    for gate in ["_private_use","frozen_motion","_is_walking"]:
        fake[gate]=true
        assert(bubbles.activity(fake,fact,"easel").is_empty())
        fake[gate]=false
    fake.paint_step="continue"
    assert(bubbles.activity(fake,fact,"easel")[1]=="接着画")
    fake.paint_step="pause"
    fake._current_pose="paint_inspect"
    fact._active_requested_action="paint_inspect"
    assert(bubbles.activity(fake,fact,"easel")[1]=="暂存画稿")
    var ledger=life.kitchen.ledger
    if ledger.snapshot().plates.is_empty():
        assert(ledger.supply({"op":"supply","items":{"番茄":2,"鸡蛋":2}}).ok)
        assert(ledger.supply({"op":"meal"}).ok)
"""


def check(root):
    data, env, room, v, choose, completed, http = setup(root, PROBE, "draft_version")
    # Only the disposable copy uses a deterministic roll.
    script = root / "scripts/integrations/kitchen.gd"
    script.write_text(script.read_text().replace("rng.randi_range(1, 100)", "25"))
    folder = data / "works/canvases"
    original = folder / "orchard.json"
    dot = dict(op="dot", x=12, y=40, color="#C38621")
    line = {"op":"line", "from":[0,1], "to":[127,126], "color":"#779ACB"}

    def visit():
        completed(choose(action="daily_activity", room_id="studio", item_id="easel",
                         interaction_mode="paint_inspect"), "paint_inspect")

    def draw(mode, ops=None, art="orchard", fail=False, **fields):
        rec = choose(action="paint_canvas", mode=mode, artwork_id=art, operations=ops or [],
                     room_id="studio", **fields)
        if fail:
            assert not rec["ok"], rec["outcome"]
            return
        completed(rec, "paint_strokes" if ops else "paint_inspect")
        receipt = rec["outcome"]["canvas_receipt"]
        raw = (folder / (art + ".json")).read_bytes()
        assert (folder / "active_canvas.json").read_bytes() == raw
        if ops:
            assert receipt["saved_version"] == hashlib.sha256(raw).hexdigest()
            assert http("POST", "/update_canvas", dict(artwork_id=art, pixel_grid=json.loads(raw)["pixels"],
                                                       progress=1))["ok"]
        return receipt

    with server(root, env, room):
        visit()
        assert not draw("new", [dot])["continued"]
        assert draw("pause")["status"] == "paused"
        paused = original.read_bytes()
        token = hashlib.sha256(paused).hexdigest()
        draw("resume", [dot], fail=True)
        draw("resume", [], fail=True)
        draw("resume", [line], draft_version="stale", fail=True)
        assert not choose(action="daily_activity", room_id="kitchen", item_id="stove",
                          cooking=dict(op="cook", ingredients=["missing"], method="炒"))["ok"]
        assert original.read_bytes() == paused
        completed(choose(action="daily_activity", room_id="kitchen", item_id="stove",
                         cooking=dict(op="cook", ingredients=["番茄","鸡蛋"], method="炒", servings=2)), "cook")
        assert choose(action="keep_current")["ok"] and original.read_bytes() == paused
        kitchen = v["_kitchen"]
        a, b = [p["id"] for p in kitchen["plates"]]
        guest = kitchen["stored"][0]["id"]
        assert a != b and set(kitchen["sketch_meals"]) == {a,b}
        print("COOK_PAUSE_OK", flush=True)

    with server(root, env, room):
        visit()
        assert original.read_bytes() == paused
        continued = draw("resume", [line], draft_version=token)
        assert continued["continued"] and continued["first_stroke"] == 2 and not continued["meal_sketch"]
        after = original.read_bytes()
        picture = json.loads(after)
        assert picture["strokes"][:-1] == json.loads(paused)["strokes"]
        assert picture["strokes"][-1]["continued_from"] == token
        assert "meal_reference" not in picture
        draw("resume", [dot], meal_id=b, fail=True)
        for plate in (guest, "unknown"):
            draw("new", [dot], art="lunch", meal_id=plate, fail=True)
        draw("new", [{"op":"erase", "x":0,"y":0}], art="lunch", meal_id=b, fail=True)
        assert not (folder / "lunch.json").exists()
        receipt = draw("new", [dot], art="lunch", meal_id=b)
        assert receipt["meal_sketch"] and not receipt["continued"]
        lunch = json.loads((folder / "lunch.json").read_bytes())
        ref = lunch["meal_reference"]
        assert ref["serving"] == b and ref["first_stroke"] == ref["last_stroke"] == 1
        assert len(lunch["strokes"]) == 1 and original.read_bytes() == after
        assert "meal_reference" not in json.dumps(http("GET", "/state"))
        assert all(b not in f.read_text() for f in data.glob("*.jsonl"))
        assert v["_kitchen"]["plates"] == kitchen["plates"]
        print("MEAL_SKETCH_OK", flush=True)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
