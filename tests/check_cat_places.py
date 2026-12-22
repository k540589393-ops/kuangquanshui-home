"""Synthetic cat, offline workbench and an ephemeral loopback bridge."""
import json
import tempfile
import time
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup


PROBE = """
    var cat=main.lounge.cat
    cat._wait=900
    cat._rng.seed=124
    var marker=func(text):
        var f=FileAccess.open("res://"+text,FileAccess.WRITE)
        f.store_string("ok")
        f.close()
    if not cat.places.uses.is_empty():
        assert(cat._on_spot and cat.places.uses[cat._spot]==1)
        assert(cat.view().recent.size()==1 and not cat.view().recent[0].has("left"))
        marker.call("restored")
    process_frame.connect(func():
        if cat.places.spots.is_empty(): return
        if FileAccess.file_exists("res://run") and not FileAccess.file_exists("res://landed"):
            assert(cat.places.uses.is_empty())
            var start=main.character.global_position
            cat._wait=0
            var seen_jump=false
            for i in 8000:
                cat.tick(.06)
                if cat._flight==1:
                    assert(cat.view().recent.is_empty())
                    seen_jump=true
                if cat._on_spot: break
            assert(cat._on_spot and seen_jump and cat.places.uses[cat._spot]==1)
            var at=cat.places.spots[cat._spot].at
            assert(not cat.clear_for_work([[at.x,at.y]]))
            var p=cat._source.to_local(cat.anchor().global_position)
            assert(abs(p.y-.8)<.001 and p.distance_to(Vector3(at.x+.5,.8,at.y+.5))<.002)
            assert(main.character.global_position==start)
            cat._wait=900
            cat.refresh()
            assert(cat._on_spot and cat.view().furniture[0].uses==1)
            cat._save()
            marker.call("landed")
        if FileAccess.file_exists("res://leave") and not FileAccess.file_exists("res://left"):
            cat._wait=0
            main.room_builder.restore_cat_cycle("awake",0)
            for i in 40:
                cat.tick(.05)
                if not cat._on_spot: break
            assert(not cat._on_spot and cat.view().recent[0].has("left"))
            cat._wait=900
            marker.call("left")
        if FileAccess.file_exists("res://moved") and not FileAccess.file_exists("res://verified"):
            assert(cat.view().furniture.size()==2)
            var rows=cat.view().furniture
            assert(rows[0].uses+rows[1].uses==1 and rows[0].uid!=rows[1].uid)
            assert(cat.view().recent.size()==1 and cat.view().recent[0].has("left"))
            marker.call("verified")
    )
"""


def check(root):
    data, env, room, _, choose, completed, http = setup(root, PROBE, "cat_perch")
    from studio import workshop

    def work(op, ok=True, **args):
        rec = choose(action="workshop", op=op, **args)
        assert rec["ok"] is ok, rec
        return rec["outcome"]

    def install(*edits, ok=True):
        p = work("preview",room_id="main_room",edits=list(edits))
        return work("apply",ok,plan_id=p["plan_id"])

    def wait(name):
        for _ in range(120):
            if (root/name).exists():
                print(name,flush=True)
                return
            time.sleep(.05)
        raise AssertionError(name)

    with server(root,env,room):
        completed(choose(action="daily_activity",room_id="workshop",item_id="tool_wall",
                         interaction_mode="inspect_low"),"inspect_low")
        work("make",design_id="mint",name="薄荷台",purpose="cat_perch",
             code="box(3,0,3,6,6,6,'#d3aa71')\nbox(0,7,0,9,7,9,'#70b591')")
        install(dict(design_id="mint",item_id="first",grid=[4,3]))
        (root/"run").touch()
        wait("landed")
        before = workshop.target(data,"main_room")[0]
        failed = install(dict(item_id="first",pack=True),ok=False)
        assert failed["error"]=="space_busy" and workshop.target(data,"main_room")[0]==before
        assert "visits" not in http("GET","/state")
    with server(root,env,room):
        wait("restored")
        (root/"leave").touch()
        wait("left")
        point = http("GET","/state")["character_grid"]
        packed = install(dict(item_id="first",pack=True))
        assert packed["verified"]
        uid = next(iter(workshop.packed(data)))
        install(dict(piece_id=uid,item_id="again",grid=[4,4],rotation=90),
                dict(design_id="mint",item_id="copy",grid=[7,5]))
        (root/"moved").touch()
        wait("verified")
        assert point==http("GET","/state")["character_grid"]
        assert not any(b"cat_perch" in p.read_bytes() for p in (data/".home_life").glob("*.jsonl"))
        assert json.loads((data/".lounge/cat.json").read_text())["visits"]=={uid:1}
    print("CAT_PLACES_OK contact, route, landing, occupied, restart, dismount, pack, move and copy")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
