"""Only synthetic choices, private fixture observation and temporary household files."""
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup


def check(root):
    ui = """
    root.size=Vector2i(1280,800)
    main.desktop_mode.set_mode(0)
    var obj=main.objects
    var linen=obj.Linen
    var uid=obj.fixtures().fixture_linen_rack.uid
    var place=main.character.global_position
    obj.sync_wall(0)
    assert(main._house.has_node("DoorBaskets/Basket_linen_rack"))
    main._sync_desktop_toolbar()
    assert(main.play_dock.visible)
    main.play_dock.choose(6)
    assert(main.desktop_toolbar.visible)
    main._desktop_action(6)
    var panel=main.workshop_panel.household
    assert(panel.visible and panel.rooms.size()==9 and panel.uid==uid)
    assert(main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
    if obj._state.linen.racks.is_empty():
        var rev=panel.revision
        panel.supplies[0].pressed.emit()
        assert(not obj.leave_supply(uid,rev,"薄荷方巾"))
        panel.supplies[3].pressed.emit()
        assert(panel.receipt.contains("燕麦皂"))
        panel.entries.journal.pressed.emit()
        assert(main.workshop_panel.browser.visible and not panel.visible)
    else:
        assert(panel.receipt=="")
        var state=obj._state.linen.duplicate(true)
        var row=state.racks[uid].drying[0]
        var stock=state.racks[uid].supply
        assert(row.towel=="薄荷方巾" and stock["燕麦皂"]==0 and stock["薄荷方巾"]==0)
        assert(linen._stock(state,uid,int(row.until)-1).supply["薄荷方巾"]==0)
        assert(linen._stock(state,uid,int(row.until)).supply["薄荷方巾"]==1)
        assert(linen._stock(state,uid,int(row.until)+1).supply["薄荷方巾"]==1)
        assert(linen.supply(state,uid,"薄荷方巾",int(row.until)))
        assert(not linen.supply(state,uid,"薄荷方巾",int(row.until)))
    main.workshop_panel.dismiss()
    assert(main.character.global_position==place and not main.character._is_walking)
    var history=load("res://scripts/ui/history_reader.gd")
    var entry={"actual":"shower","item":"shower","room_id":"bathroom","ended":"2026-12-21T09:00:00","status":"completed","reached_target":true,"source":"autonomous_studio","contact":true}
    assert(history._event(entry,false).is_empty())
    entry.item="linen_rack"
    entry.actual="inspect_low"
    entry.facility_op="hang_linen"
    assert(history._event(entry,false).text=="整理用品")
    process_frame.connect(func():
        if main.character._private_use and not main.has_meta("checked"):
            main.set_meta("checked",true)
            assert(not main.character.visible and not main.activity_view.visible)
            assert(main._follow_target()==main.room_builder.get_room_center())
            assert(not main.life_bubble.visible and not main.life_sidebar.visible)
            assert(not main.desktop_toolbar.visible and not main.workshop_panel.visible)
            assert(main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
            assert(not obj.available() and not obj.leave_supply(uid,obj._state.rev,"柑橘皂"))
            var mark=FileAccess.open("res://privacy-ok",FileAccess.WRITE)
            mark.store_string("ok")
            mark.close()
    )
"""
    data, env, room, visible, choose, completed, http = setup(root, ui, "take_linen")

    def refresh():
        assert choose(action="keep_current")["ok"]
        return visible["linen"]

    def use(op, fail=False, **args):
        rack = next(f for f in visible["fixtures"] if f["role"] == "linen")
        record = choose(action="daily_activity", room_id=rack["room_id"], item_id=rack["item_id"],
                        thought="PRIVATE_KIT", facility=dict(uid=rack["uid"], op=op, **args))
        if fail:
            assert not record["ok"], op
            return
        completed(record, "inspect_low")
        print("Verified", op, flush=True)
        return refresh()

    def shower():
        record = choose(action="daily_activity", room_id="bathroom", item_id="shower", thought="PRIVATE_KIT")
        completed(record, "shower")
        assert (root / "privacy-ok").read_text() == "ok"
        assert "燕麦皂" not in json.dumps(http("GET", "/state"), ensure_ascii=False)
        return refresh()

    choice = dict(towel="薄荷方巾", wash="燕麦皂")
    with server(root, env, room):
        original = refresh()
        assert not original["held"]
        use("take_linen", fail=True, towel="杏色浴巾", wash="燕麦皂")
        first = use("take_linen", **choice)["held"]
        use("hang_linen", fail=True, token=first["token"])
        assert use("return_linen", token=first["token"]) == original
        held = use("take_linen", **choice)["held"]
        assert not held["used"]
        use("return_linen", fail=True, token=first["token"])
        completed(choose(action="daily_activity", room_id="bathroom", item_id="washbasin"), "wash_hands")
        assert refresh()["held"] == held
        assert shower()["held"] == dict(held, used=True)
        use("return_linen", fail=True, token=held["token"])
        result = use("hang_linen", token=held["token"])
        use("hang_linen", fail=True, token=held["token"])
        assert not result["held"] and len(result["options"]["fixture_linen_rack"]["drying"]) == 1
    with server(root, env, room):
        assert refresh() == result
        assert shower() == result
        basic = use("take_linen", towel="基础", wash="基础")["held"]
        assert not use("return_linen", token=basic["token"])["held"]
        for f in [*data.rglob("*.jsonl"), data / "active_decision_state.json"]:
            assert b"PRIVATE_KIT" not in f.read_bytes() and "燕麦皂".encode() not in f.read_bytes(), f.name
    print("LINEN_OK guest, walk, return, actual use, privacy, restart, dry time, fallback")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
