"""Isolated nine-room walkthrough, no real account, history, artwork or actor."""
import json
import tempfile
import time
from pathlib import Path
from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var o=main.objects
    var lib=preload("res://scripts/integrations/still_life.gd")
    var mark=func(s):
        FileAccess.open("res://"+s,FileAccess.WRITE).store_string("ok")
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    if FileAccess.file_exists("res://restart"):
        o.sync_wall(0)
        var desk=o.fixtures().fixture_computer
        assert(o._state.keepsakes.book.level==2)
        var bases=lib.Mount._nodes(main,desk)
        assert(not bases.is_empty() and bases[0].has_node("PersonalItems/book"))
        mark.call("reloaded")
    else:
        var b=main.fixture_bubble
        main._focus_zone(2+main.HouseView.ROOMS.find("study"))
        await process_frame
        await process_frame
        var cfg
        for row in main._house.neighbors.layouts.study.items:
            if row.type=="computer":cfg=row
        assert(b.present("study",cfg))
        for op in ["pocket","pocket_do","pocket_do"]:
            b.next_tap=0
            b.act(op)
        assert(o._state.keepsakes.guest_cup.level==2)
        var sample=o._state.duplicate(true)
        var places=o.fixtures()
        var f=places.fixture_computer
        var put={"op":"place_keepsake","object_id":"tool","slot":2}
        assert(lib.change(sample,places,f,put))
        assert(not lib.change(sample,places,f,put))
        assert(not lib.change(sample,places,f,{"op":"place_keepsake","object_id":"book","slot":1}))
        assert(lib.change(sample,places,f,{"op":"use_keepsake","object_id":"tool"}))
        assert(sample.keepsakes.tool.level==1)
        assert(lib.change(sample,places,f,{"op":"tidy_keepsake","object_id":"tool"}))
        assert(sample.keepsakes.guest_cup.at==f.uid and sample.keepsakes.tool.at=="")
        assert(not o.guest_keepsake(f.uid,o._state.rev-1,put))
        b.close()
        mark.call("ready")
    process_frame.connect(func():
        var a=main.character
        if not a.facility_contact or not a.facility_op in lib.LABELS:return
        var bubble=preload("res://scripts/ui/bubble_content.gd").activity(a,main.autonomy,"computer")
        assert(bubble.size()==2 and (bubble[1].contains(lib.NAMES[a.piece_order.object_id]) or bubble[1]==a.pocket_label))
        assert(is_instance_valid(a.pocket_item))
        mark.call("saw_"+a.facility_op)
    )
"""


def check(root):
    data, env, room, v, choose, completed, http = setup(root, PROBE, "keepsakes")
    def wait(name):
        for _ in range(120):
            if (root/name).exists():return
            time.sleep(.05)
        raise AssertionError((root/"run.log").read_text()[-1300:])
    def sync():
        assert choose(action="keep_current")["ok"]
        return v["keepsakes"]["items"]
    def act(item,op,oid,fail=False,**kw):
        f=next(x for x in v["fixtures"] if x["item_id"]==item)
        cmd=op+"_keepsake"
        r=choose(action="daily_activity",room_id=f["room_id"],item_id=item,
                 facility=dict(uid=f["uid"],op=cmd,object_id=oid,**kw))
        if fail:
            assert not r["ok"],r
            return
        completed(r,"inspect_low")
        wait("saw_"+cmd)
        return sync()[oid]
    try:
        with server(root,env,room):
            wait("ready")
            sync()
            act("computer","place","cup",True,slot=1)
            assert act("computer","place","cup",slot=2)["at"]=="fixture_computer"
            assert act("computer","use","cup")["uses"]==1
            assert not act("computer","pack","cup")["at"]
            assert act("dining_table","place","cup",slot=1)["state"]=="剩 2 口"
            act("dining_table","place","tin",slot=2)
            assert act("dining_table","use","tin")["state"]=="剩 3 块"
            act("dining_table","tidy","cup")
            assert not v["keepsakes"]["items"]["tin"]["at"]
            act("computer","place","book",slot=2)
            assert act("computer","use","book")["state"]=="第 2 页"
        (root/"restart").touch()
        with server(root,env,room):
            wait("reloaded")
            assert sync()["book"]["state"]=="第 2 页"
        assert not (data/"life_journal.jsonl").exists()
        print("STILL_OK")
    finally:
        log=(root/"run.log").read_text()
        if "ERROR:" in log:print(log[-1500:])


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:check(Path(tmp).resolve())
