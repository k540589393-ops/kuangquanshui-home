"""A disposable household makes, places, uses, packs and moves its own table."""
import json
from pathlib import Path
import tempfile
from check_room_roundtrip import server
from facility_home import setup

CODE = "box(3,0,3,6,5,6,'#826046')\nbox(0,6,0,9,6,9,'#F1BC71')"
PROBE = """
    process_frame.connect(func():
        var m=main.objects
        if not m._state.has("keepsakes"):return
        var uid:String=m._state.keepsakes.cup.at
        var f:Dictionary=m.fixtures().get(uid,{})
        if f.get("role")!="table":return
        for base in m.Still.Mount._nodes(main,f):
            var mug=base.get_node_or_null("PersonalItems/cup")
            if not mug:continue
            assert(absf(mug.position.y-.70)<.005, str(mug.position))
            FileAccess.open("res://mounted_"+f.room_id,FileAccess.WRITE).store_string("ok")
    )
"""


def check(root):
    data,env,room,v,choose,completed,http=setup(root,PROBE,"KQS_SURFACES")
    from studio import workshop
    def work(op,**kw):
        r=choose(action="workshop",op=op,**kw)
        assert r["ok"],(op,r["outcome"])
        return r["outcome"]
    def bench():
        completed(choose(action="daily_activity",room_id="workshop",item_id="tool_wall",
                         interaction_mode="inspect_low"),"inspect_low")
    def apply(rid,edit):
        p=work("preview",room_id=rid,edits=[edit])
        r=work("apply",plan_id=p["plan_id"])
        assert r["verified"] and r["layout_verified"]
        assert choose(action="keep_current")["ok"]
        return r
    def place(rid,**kw):
        layout=workshop.target(data,rid)[0]
        for cell in workshop.survey(layout)["free"]:
            e=dict(grid=cell,**kw)
            try:
                workshop.check_cells(workshop.build(data,layout,{"edits":[e]}))
            except ValueError:continue
            return apply(rid,e)["placements"][0]
        raise AssertionError("no fit")
    def act(p,op,**more):
        uid=p["piece_id"]
        f=next(x for x in v["fixtures"] if x["uid"]==uid)
        assert f["role"]=="table" and f["surface"]=="custom"
        r=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                 facility=dict(op=op+"_keepsake",uid=uid,object_id="cup",**more))
        completed(r,"inspect_low")
        assert http("GET","/state")["last_completed"]["effect_verified"]
        assert choose(action="keep_current")["ok"]
        assert (root/("mounted_"+f["room_id"])).is_file()
        assert v["keepsakes"]["items"]["cup"]["at"]==uid
    try:
        with server(root,env,room):
            bench()
            work("make",design_id="bird",name="岛桌",purpose="table",code=CODE)
            table=place("studio",item_id="bird",design_id="bird",rotation=90)
            act(table,"place",slot=1)
            act(table,"use")
            bench()
            apply("studio",dict(item_id="bird",pack=True))
            bench()
            moved=place("library",piece_id=table["piece_id"],item_id="island",rotation=180)
            assert moved["install_id"]!=table["install_id"]
            act(moved,"use")
            assert v["keepsakes"]["items"]["cup"]["state"]=="剩 1 口"
        assert "ERROR:" not in (root/"run.log").read_text()
        print("TABLE_OK")
    finally:
        if "ERROR:" in (root/"run.log").read_text():print((root/"run.log").read_text()[-1250:])


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:check(Path(tmp).resolve())
