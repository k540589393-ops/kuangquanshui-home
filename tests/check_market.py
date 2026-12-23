"""Disposable economy across room restarts, including a verified commission."""
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup

PROBE="""
    var obj=main.objects
    var k=main.autonomy.kitchen.ledger
    var f=obj.fixtures().fixture_storage_box
    var doc=k._state.duplicate(true)
    var shop=obj.Market.view(doc)
    var o={"op":"shop_buy","kind":"米饭","market_rev":shop.rev}
    var before=k._state.duplicate(true)
    assert(obj.Market.transact(obj,k,f,o,"preview",false))
    assert(k._state==before)
    k._awaiting_receipt=true
    assert(not obj.Market.transact(obj,k,f,o,"interrupted",true))
    k._awaiting_receipt=false
    assert(k._state==before)
    assert(not k.already_used("interrupted"))
    var full=k._state.duplicate(true)
    full.stock["米饭"]=99
    assert(not obj.Market._change(obj,full,shop,f,o,"full"))
    assert(shop.cash==obj.Market.view(doc).cash)
    if not shop.items.is_empty():
        var first=shop.items.values()[0]
        assert(obj._occupied(first.at,first.slot))
    if k._state.has("market"):
        var used=k._state.market.log.size()
        assert(used>0)
    assert(not obj.Market.transact(obj,k,f,{"op":"shop_save","amount":1000,"market_rev":shop.rev},"overflow",true))
    assert(not obj.Market.transact(obj,k,f,{"op":"shop_buy","kind":"木料","slot":1,"market_rev":shop.rev},"shared",true))
    assert(k._state==before)
"""


def check(root):
    data,env,room,visible,choose,completed,http=setup(root,PROBE,"shop_buy")

    def refresh():
        assert choose(action="keep_current")["ok"]
        return visible["market"]

    def use(op,ok=True,**kw):
        f=next(f for f in visible["fixtures"] if f["role"]=="cabinet" and f["shared"])
        kw.setdefault("market_rev",visible["market"]["rev"])
        r=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                 facility=dict(uid=f["uid"],op=op,**kw))
        if not ok:
            assert not r["ok"],op
            return
        assert r["ok"], (op,r.get("execution_status"))
        completed(r,"inspect_low")
        print(op,flush=True)
        return refresh()

    with server(root,env,room):
        m=refresh()
        assert m["cash"]==30 and m["savings"]==0
        assert use("shop_note",kind="鸡蛋")["list"]==["鸡蛋"]
        use("shop_buy",False,kind="鸡蛋",market_rev=0)
        m=use("shop_buy",kind="鸡蛋")
        assert m["cash"]==28 and not m["list"]
        assert visible["_kitchen"]["stock"]["鸡蛋"]==3
        assert use("shop_save",amount=28)["cash"]==0
        use("shop_buy",False,kind="木料",slot=2)
        use("shop_take",amount=10)
        m=use("shop_buy",kind="木料",slot=2)
        assert m["cash"]==6 and m["savings"]==18
        item,=m["items"]
        assert not any(o["id"]==item for o in visible["shared_items"])
        use("shop_buy",False,kind="木料",slot=2)
        use("shop_display",object_id=item,slot=1,share=True)
        assert any(o["id"]==item for o in visible["shared_items"])
        use("shop_store",object_id=item,slot=2)
        assert use("shop_accept")["job"]
        assert "market" not in http("GET","/state")
    with server(root,env,room):
        assert refresh()["cash"]==6 and item in visible["market"]["items"]
        desk=next(f for f in visible["fixtures"] if f["role"]=="desk")
        completed(choose(action="daily_activity",room_id=desk["room_id"],item_id=desk["item_id"],
                         interaction_mode="computer_observe"),"computer_observe")
        r=choose(action="code_workspace",path="sum.py",run_argv=["python3","sum.py"],
                 content="def total(xs): return sum(xs)\nassert total([2,3])==5\n")
        completed(r,"computer_type")
        refresh()
        src=r["decision_id"]
        assert visible["sources"][src]["tested"]
        assert use("shop_claim",source_id=src)["cash"]==12
        use("shop_claim",False,source_id=src)
        saved=json.loads((data/".kitchen/state.json").read_text())
        assert len(saved["market"]["paid"])==1 and saved["market"]["spent"]==6
        assert saved["market"]["cash"]==12 and saved["lots"]["鸡蛋"][-1]["origin"]=="shop"
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    print("MARKET_OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
