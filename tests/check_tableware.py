"""End-to-end actions in a synthetic home. No running desktop instance or network model."""
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup


def check(root):
    ui = """
    var k=main.autonomy.kitchen.ledger
    if k.context().tableware.pieces.is_empty():
        assert(k.supply({"op":"meal"}).ok)
    else:
        assert(k.snapshot().stored[0].halves==1 and k.snapshot().stored[0].vessel.pattern=="青点")
    assert(not k.snapshot().has("tableware"))
"""
    data, env, room, visible, choose, completed, http = setup(root, ui, "make_bowl")

    def refresh():
        assert choose(action="keep_current")["ok"]
        return visible["_kitchen"]["tableware"]

    def do(op, item="", fail=False, **values):
        if item:
            plan = dict(room_id="kitchen", item_id=item, cooking=dict(op=op, **values))
            pose = {"dining_table": "eat" if op=="eat" else "plate_food",
                    "fridge": "inspect_low", "kitchen_sink": "wash_food"}[item]
        else:
            role = "test" if op == "make_bowl" else "cabinet"
            f = next(x for x in visible["fixtures"] if x["role"] == role)
            plan = dict(room_id=f["room_id"], item_id=f["item_id"],
                        facility=dict(op=op, uid=f["uid"], **values), thought="PRIVATE_CUPBOARD" if op.endswith("_bowl") else "调整分格")
            pose = "inspect_low"
        r = choose(action="daily_activity", **plan)
        assert "PRIVATE_CUPBOARD" not in json.dumps(r) and "PRIVATE_PORCELAIN" not in json.dumps(r), op
        if fail:
            assert not r["ok"], op
            return
        completed(r, pose)
        print(op, flush=True)
        return refresh()

    with server(root, env, room):
        assert refresh() == {"rev":0, "pieces":{}}
        style = dict(name="PRIVATE_PORCELAIN",form="小碗",color="#3870a6",rim="#ffc466",pattern="青点")
        w = do("make_bowl", ware_rev=0, **style)
        bowl, = w["pieces"]
        assert w["rev"]==1 and w["pieces"][bowl]["at"]=="@hand"
        do("make_bowl", ware_rev=0, fail=True, **style)
        do("shelve_bowl", fail=True, slot=1, bowl=bowl, ware_rev=1)
        w = do("shelve_bowl", slot=3, bowl=bowl, ware_rev=1)
        assert w["rev"]==2 and not visible["shared_items"]
        do("resize", slots=2, fail=True)
        do("fetch_bowl", bowl=bowl, ware_rev=2)
        do("shelve_bowl", slot=1, share=True, bowl=bowl, ware_rev=3)
        assert visible["shared_items"][0]["id"]==bowl and visible["shared_items"][0]["kind"]=="青点小碗"
        do("fetch_bowl", bowl=bowl, ware_rev=4)
        assert not visible["shared_items"]
        table = "dining_table"
        do("park_bowl", table, fail=True, bowl=bowl, ware_rev=5)
        do("park_bowl", table, share=True, bowl=bowl, ware_rev=5)
        assert visible["_kitchen"]["corner"]["form"]=="小碗" and not visible["_kitchen"]["dining"]["resident_seated"]
        do("lift_bowl", table, bowl=bowl, ware_rev=6)
        dish = visible["_kitchen"]["stored"][0]["id"]
        do("serve","fridge",id=dish)
        do("arrange",table,fail=True,bowl=bowl,ware_rev=7,id=dish,style="花环")
        w = do("arrange",table,bowl=bowl,ware_rev=7,share=True,id=dish,style="花环")
        assert w["pieces"][bowl]["dish"]==dish
        assert set(visible["_kitchen"]["plates"][0]["vessel"])=={"form","pattern","color","rim"}
        assert do("eat",table,id=dish,halves=1)==w
        assert do("store","fridge",id=dish)==w
    with server(root, env, room):
        assert refresh()==w
        assert do("serve","fridge",id=dish)==w
        w = do("eat",table,id=dish)
        assert w["pieces"][bowl]["at"]=="@dirty"
        do("park_bowl",table,fail=True,share=True,bowl=bowl,ware_rev=w["rev"])
        w = do("wash_bowl","kitchen_sink",bowl=bowl,ware_rev=w["rev"])
        assert w["pieces"][bowl]["at"]=="@hand"
        do("wash_bowl","kitchen_sink",fail=True,bowl=bowl,ware_rev=w["rev"])
        for f in [*data.rglob("*.jsonl"),data/"active_decision_state.json"]:
            assert b"PRIVATE_CUPBOARD" not in f.read_bytes() and b"PRIVATE_PORCELAIN" not in f.read_bytes(), f
        assert "PRIVATE_PORCELAIN" not in json.dumps(http("GET","/state"))
    print("WARE_OK making, storage, sharing, placement, plating, half meal, restart, dirty, clean")


if __name__=="__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
