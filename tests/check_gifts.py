"""Temporary kitchen and private cupboard; no on-disk inputs from the live home."""
import json
import tempfile
from pathlib import Path
from check_room_roundtrip import server
from facility_home import setup

UI="""
    main.desktop_mode.set_mode(0)
    main._desktop_action(6)
    var panel=main.workshop_panel
    panel.browse("fixture_storage_box")
    var b=panel.browser
    b._gifts.pressed.emit()
    assert(b._parcels and b.visible and panel.capture_blocked)
    assert(main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
    var k=main.autonomy.kitchen.ledger
    var m=k._state.get("market",{})
    if m.is_empty():
        b._draft.text="FROM_PLAYER"
        b._send.pressed.emit()
        var old=b._gift.sent.id
        b._send.pressed.emit()
        assert(b._gift.sent.is_empty())
        b._goods.pressed.emit()
        b._paper.pressed.emit()
        b._draft.text="FROM_PLAYER"
        b._send.pressed.emit()
        assert(b._gift.sent.id!=old)
        assert(not b.Gifts.guest(main.objects,b._uid,"withdraw",old))
    elif m.has("outgoing") and m.outgoing.state=="draft":
        assert(not b._accept.visible and b._gift.incoming.is_empty())
        assert(not str(b._gift).contains("SURPRISE"))
    elif m.has("outgoing"):
        var id=b._gift.incoming.id
        assert(b._accept.visible and not str(b._gift).contains("SURPRISE"))
        if m.outgoing.wrap=="鲸蓝":
            b._decline.pressed.emit()
            assert(k._state.market.items.has(m.outgoing.item))
        else:
            b._accept.pressed.emit()
            assert(b._results.text.contains("SURPRISE"))
            assert(not k._state.market.items.has(m.outgoing.item))
        assert(not b.Gifts.guest(main.objects,b._uid,"accept",id))
    panel.dismiss()
"""


def check(root):
    data,env,room,visible,choose,completed,http=setup(root,UI,"gift_wrap")

    def refresh():
        assert choose(action="keep_current")["ok"]
        return visible["market"]

    def use(op,ok=True,**kw):
        f=next(f for f in visible["fixtures"] if f["uid"]=="fixture_storage_box")
        r=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                 facility=dict(uid=f["uid"],op=op,market_rev=visible["market"]["rev"],**kw))
        if not ok:
            assert not r["ok"],op
            return
        assert r["ok"],(op,r["execution_status"])
        completed(r,"inspect_low")
        print(op,flush=True)
        return refresh()

    with server(root,env,room):
        m=refresh()
        assert "FROM_PLAYER" not in str(m)
        token=m["incoming"]["id"]
        m=use("gift_accept",token=token,slot=3)
        assert m["items"][token]["kind"]=="蓝鲸摆件"
        assert m["items"][token]["origin"]["from"]=="guest"
        assert m["items"][token]["origin"]["material"]=="蓝鲸摆件"
        assert m["receipts"][-1]["note"]=="FROM_PLAYER"
        use("gift_accept",False,token=token,slot=4)
        m=use("shop_buy",kind="木料",slot=2)
        wood=next(k for k in m["items"] if k!=token)
        assert use("gift_craft",object_id=wood)["items"][wood]["kind"]=="木雕鲸"
        assert refresh()["items"][wood]["origin"]["material"]=="木料"
        args=dict(object_id=wood,note="SURPRISE")
        draft=use("gift_wrap",wrap="薄荷",**args)["outgoing"]
        assert draft["state"]=="draft"
        use("shop_display",False,object_id=wood,slot=1,share=True)
        use("gift_cancel",token=draft["id"])
        draft=use("gift_wrap",wrap="鲸蓝",**args)["outgoing"]
    with server(root,env,room):
        assert refresh()["outgoing"]==draft
        use("gift_send",False,token=draft["id"])
        assert use("gift_send",token=draft["id"],share=True)["outgoing"]["state"]=="delivered"
        assert "SURPRISE" not in json.dumps(http("GET","/state"))
        for path in data.rglob("*.jsonl"):
            assert b"SURPRISE" not in path.read_bytes() and b"FROM_PLAYER" not in path.read_bytes(), path.name
    with server(root,env,room):
        assert refresh()["receipts"][-1]["state"]=="declined"
        draft=use("gift_wrap",wrap="薄荷",**args)["outgoing"]
        use("gift_send",token=draft["id"],share=True)
    with server(root,env,room):
        m=refresh()
        assert "outgoing" not in m and wood not in m["items"] and m["cash"]==26
        assert m["receipts"][-1]["state"]=="accepted"
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    print("GIFTS_OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
