"""Disposable packing, player withdrawal, placement, provenance and unlinking."""
import hashlib
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var history=load("res://scripts/ui/history_reader.gd")
    var e={"timestamp":"2026-12-21T11:00:00","action":"workshop","execution_status":"workshop_apply",
        "ok":true,"decided_by":"kuangquanshui_llm","trigger_source":"scheduled_heartbeat","outcome":{}}
    assert(history._event(e,true).is_empty())
    e.outcome.verified=true
    assert(not history._event(e,true).is_empty())
    var obj=main.objects
    var uid="fixture_storage_box"
    if not FileAccess.file_exists("res://started"):
        assert(obj.guest(uid,"offer","书签","PLAYER_MINT"))
        var mark=FileAccess.open("res://started", FileAccess.WRITE)
        mark.close()
    elif not obj.fixtures().has(uid):
        main.desktop_mode.set_mode(0)
        main._toggle_workshop()
        var wp=main.workshop_panel
        wp._packed()
        var pg=wp.packed
        assert(pg.rows.size()==1 and pg.rows[0].offer.name=="PLAYER_MINT" and not str(pg.rows).contains("PRIVATE"))
        assert(not obj.withdraw_packed(uid,"bogus"))
        pg.withdraw.pressed.emit()
        assert(not pg.withdraw.visible and not pg.rows[0].has("offer"))
        wp.dismiss()
    else:
        assert(obj.packed_catalog().is_empty())
"""


def check(root):
    data, env, room, visible, choose, completed, http = setup(root, PROBE, "unlink_source")
    from studio import workshop

    uid = "fixture_storage_box"

    def refresh():
        assert choose(action="keep_current")["ok"]
        return visible

    def use(role, op, pose="inspect_low", **fields):
        f = next(f for f in refresh()["fixtures"] if f["role"] == role)
        record = choose(action="daily_activity", room_id=f["room_id"], item_id=f["item_id"],
                        facility=dict(uid=f["uid"], op=op, **fields))
        if pose:
            completed(record, pose)
        else:
            assert not record["ok"]
        print("Checked", op, flush=True)

    def work(op, **fields):
        rec = choose(action="workshop", op=op, **fields)
        assert rec["ok"], rec["outcome"]
        print("Checked", op, flush=True)
        return rec

    def install(rid, edit):
        token = work("preview", room_id=rid, edits=[edit])["outcome"]["plan_id"]
        record = work("apply", plan_id=token)
        assert record["outcome"]["verified"]
        return record

    def bench():
        completed(choose(action="daily_activity", room_id="workshop", item_id="tool_wall",
                         interaction_mode="inspect_low"), "inspect_low")

    pack = dict(item_id="storage_box", pack=True, relocate=True)
    code = "box(0,0,0,8,7,8,'#69b2aa')"
    with server(root, env, room):
        use("cabinet", "craft", kind="色卡", name="PRIVATE")
        oid = next(i for i, p in refresh()["objects"].items() if p["name"] == "PRIVATE")
        use("cabinet", "put", object_id=oid, slot=2)
        bench()
        made = work("make", design_id="mint", name="薄荷柜", purpose="cabinet", code=code)
        sid = made["decision_id"]
        source = refresh()["sources"][sid]
        assert source["design_version"] == workshop.design(data, "mint")["digest"]
        assert source["source_sha256"] == hashlib.sha256(code.encode()).hexdigest()
        rid = next(f["room_id"] for f in visible["fixtures"] if f["uid"] == uid)
        record = install(rid, pack)
        entry = refresh()["_workshop"]["packed"][0]
        piece = visible["sources"][record["decision_id"]]["pieces"][0]
        assert piece["packed"] and piece["piece_id"] == uid and piece["grid"] == entry["previous_grid"]
        assert [p["name"] for p in entry["contents"]] == ["PLAYER_MINT", "PRIVATE"]
        assert "PRIVATE" not in str(http("GET", "/state"))

    with server(root, env, room):
        items = refresh()["_workshop"]["packed"][0]["contents"]
        assert len(items) == 1 and items[0]["object_id"] == oid
        bench()
        dest = workshop.target(data, "studio")[0]
        for cell in workshop.survey(dest)["free"]:
            edit = dict(item_id="storage_box", piece_id=uid, grid=cell)
            try:
                workshop.check_cells(workshop.build(data, dest, dict(edits=[edit])))
            except ValueError:
                continue
            install("studio", edit)
            break
        else:
            raise AssertionError("No room in studio")
        undo = install("studio", pack)["outcome"]["undo_id"]
        assert work("undo", undo_id=undo)["outcome"]["verified"]
        assert not refresh()["_workshop"]["packed"]

    with server(root, env, room):
        use("cabinet", "take", object_id=oid)
        log = max((data / ".home_life").glob("*.jsonl"))
        event = json.loads(log.read_text().splitlines()[-1])
        assert event["facility_op"] == "take" and "public_kind" not in event
        use("desk", "file", "computer_type", folder="collection", source_id=sid, title="folder",
            note="draft", next="test")
        for op, pose in (("preview", "computer_observe"), ("publish", "computer_type")):
            use("desk", op, pose, folder="collection", title="folder", query={"mode": "count"})
        draft = refresh()["folders"]["collection"]["drafts"][0]
        assert draft["source"]["decision_id"] == sid and draft["trials"]
        use("desk", "unlink_source", None, folder="collection", draft=1, linked_id="wrong")
        use("desk", "unlink_source", "computer_type", folder="collection", draft=1, linked_id=sid)
        folder = refresh()["folders"]["collection"]
        assert not folder["drafts"][0]["source"] and folder["releases"][0]["shared"]
        assert folder["drafts"][0]["trials"] == draft["trials"]
        assert workshop.design(data, "mint")["code"] == code
        assert visible["objects"][oid]["at"] == "hand"


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp))
    print("PACK_OK")
