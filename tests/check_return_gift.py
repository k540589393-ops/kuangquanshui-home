"""Only temporary kitchen state. A return gift remains sealed across restarts."""
from pathlib import Path
import tempfile
from facility_home import setup
from check_room_roundtrip import server

PROBE="""
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    var uid="fixture_storage_box"
    var g=main.objects.Market.Gifts
    var k=main.autonomy.kitchen.ledger
    if not k._state.has("market"):
        assert(g.guest(main.objects,uid,"send","","木料","薄荷","SECRET"))
        var next=k._state.duplicate(true)
        var f=main.objects.fixtures()[uid]
        var m=next.market
        var token=m.incoming.id
        assert(g.change(main.objects,next,m,f,{"op":"gift_accept","token":token,"slot":3}))
        assert(g.change(main.objects,next,m,f,{"op":"gift_craft","object_id":token}))
        assert(g.change(main.objects,next,m,f,{"op":"gift_wrap","object_id":token,"wrap":"鲸蓝","note":"SECRET2"}))
        assert(g.change(main.objects,next,m,f,{"op":"gift_send","token":m.outgoing.id,"share":true}))
        assert(k._save(next).ok)
        FileAccess.open("res://sent",FileAccess.WRITE).store_string("ok")
    else:
        main._sync_desktop_toolbar()
        var side=main.life_sidebar
        assert(side._letters.has("礼物"))
        var pos=side._letter_rect(side._letters.find("礼物")).get_center()
        assert(side.activate(side.get_global_transform()*pos))
        var b=main.workshop_panel.browser
        assert(b.visible and b._parcels and not str(b._gift).contains("SECRET2"))
        assert(k._state.market.has("outgoing"))
        b._accept.pressed.emit()
        assert(b._results.text.contains("用你送的木料做的"))
        assert(not k._state.market.has("outgoing"))
        main.workshop_panel.dismiss()
        var l=main.lounge.ledger
        assert(l.act("resident",{"action":"invite","text":"CAT","rev":l.snapshot().rev}).ok)
        assert(k.dining_action("resident",{"op":"dining","action":"invite","rev":k.snapshot().dining.rev}).ok)
        main._sync_desktop_toolbar()
        assert(side._letters==["同桌","客厅"])
        main._side_action("同桌")
        assert(main.kitchen_panel.visible and main.kitchen_panel._tab==3)
        assert(k.snapshot().dining.invite.status=="pending")
        main.kitchen_panel.dismiss()
        main._side_action("客厅")
        assert(main.lounge_panel.visible and main.lounge_panel._tab==main.lounge_panel.INVITES)
        assert(l.snapshot().invite.status=="pending")
        main.lounge_panel.dismiss()
        main.audience_panel.privacy_veil=true
        main._sync_desktop_toolbar()
        assert(side._letters.is_empty())
        FileAccess.open("res://received",FileAccess.WRITE).store_string("ok")
"""
with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve()
    data,env,room,*_=setup(root,PROBE,"")
    for name in ("sent","received"):
        with server(root,env,room):
            assert (root/name).is_file()
        assert "ERROR:" not in (root/"run.log").read_text()
    print("RETURN_OK")
