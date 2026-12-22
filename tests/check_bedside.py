"""Synthetic bedside choices only. No live signals or pre-existing personal pages."""
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup


def check(root):
    ui = """
    root.size = Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    var things=main.objects
    var data=things._state.bedside
    var places=things.fixtures()
    var uid=places.fixture_diary.uid
    var start=main.character.global_position
    main._toggle_workshop(uid)
    var panel=main.workshop_panel.browser
    assert(panel.visible and main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
    if data.display.is_empty():
        assert(not panel._results.text.contains("PRIVATE"))
    else:
        assert(panel._results.text.contains("SHARED") and not panel._results.text.contains("PRIVATE"))
        assert(things.quiet())
        things.sync_wall(0)
        var bed=main.room_builder._item_nodes.bed if main.room_builder.active_room_id=="bedroom" else main._house.neighbors._views.bedroom.get_node("Item_bed")
        assert(bed.get_node("BedsideLamp/Bulb").light_energy>0.9 and bed.get_node("BedsideLamp/Moon").visible)
        main.autonomy.greet_viewer(true)
        assert(main.autonomy.get_pending_owner_interaction().is_empty())
        var a=main.appearance
        assert(a.submit("guest",{"action":"apply","rev":a.snapshot().rev,"changes":{"outfit":"cape","light":"moon"}}).ok)
        assert(main.autonomy.kitchen.ledger.suggest_visit("bedroom","diary").ok)
    main.workshop_panel.dismiss()
    assert(main.character.global_position==start and not main.character._is_walking)
"""
    data, env, room, visible, choose, completed, http = setup(root, ui, "begin_page")

    def ctx():
        assert choose(action="keep_current")["ok"]
        return visible["bedside"]

    def use(role, op, fail=False, **args):
        place = next(f for f in visible["fixtures"] if f["role"] == role)
        diary = role == "journal"
        decision = choose(action="daily_activity", item_id=place["item_id"], room_id=place["room_id"],
                          thought="PRIVATE" if diary else "", facility=dict(op=op, uid=place["uid"], **args))
        if fail:
            assert not decision["ok"], op
            return
        pose = "diary_write" if op in ("begin_page", "append_page") else "diary_read" if diary else "inspect_low"
        completed(decision, pose)
        print("Verified", op, flush=True)
        return ctx()

    with server(root, env, room):
        assert not ctx()["pages"]
        use("closet", "begin_page", fail=True, note="wrong")
        first = use("journal", "begin_page", note="SHARED")
        assert not first["shared"] and first["open_page"]["text"] == "SHARED", sorted(first["open_page"])
        ref = dict(token=first["pages"][0]["token"], version=1)
        use("journal", "share_page", fail=True, **ref)
        shared = use("journal", "share_page", share=True, **ref)
        assert shared["shared"]["fixture_diary"] == ref
        revised = use("journal", "append_page", note="PRIVATE", **ref)
        assert revised["open_page"]["text"] == "SHARED\nPRIVATE"
        assert revised["shared"] == shared["shared"]
        use("journal", "append_page", fail=True, note="old", **ref)
        saved = use("closet", "keep_look", name="Home", style_rev=0)
        assert not saved["open_page"] and len(saved["looks"]) == 1
        key = next(iter(saved["looks"]))
        assert use("bedside", "bed_light", level="阅读")["lamps"]["fixture_bed"] == "阅读"
        assert use("bedside", "quiet_card", minutes=15)["quiet"]
        assert not http("GET", "/state")["silent_mode"]["active"]
    with server(root, env, room):
        assert ctx()["quiet"] and not visible["_kitchen"]["visit"]
        use("closet", "wear_look", fail=True, token=key, style_rev=0)
        use("closet", "wear_look", token=key, style_rev=1)
        styles = json.loads((data / ".appearance/state.json").read_bytes())
        assert styles["outfit"] == "apron" and styles["light"] == "moon"
        use("closet", "wear_look", fail=True, token=key, style_rev=1)
        assert not use("bedside", "quiet_card", minutes=0)["quiet"]
        assert visible["_kitchen"]["visit"]["item_id"] == "diary"
        opened = use("journal", "read_page", token=ref["token"], version=2)
        assert opened["open_page"]["text"] == revised["open_page"]["text"]
        assert not use("journal", "hide_page", **ref)["shared"]
        assert "PRIVATE" not in json.dumps(http("GET", "/state"))
        assert "PRIVATE" not in json.dumps(visible["_kitchen"])
        for f in [*data.rglob("*.jsonl"),data / "active_decision_state.json"]:
            assert b"PRIVATE" not in f.read_bytes(), f.name
    print("BEDSIDE_OK contact, consent, revision, cold restore, quiet, invitation, outfit and lamp")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
