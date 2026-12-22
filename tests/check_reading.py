"""Isolated reading and edition checks."""
import json
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup


def check(root):
    ui = """
    root.size = Vector2i(1440,900)
    var actor = main.character
    var start = actor.global_position
    main.desktop_mode.set_mode(0)
    main._desktop_action(5)
    var reader=main.workshop_panel.bookshelf
    assert(reader.visible and main.workshop_panel.capture_blocked)
    assert(main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
    var lib=main.objects._state.library
    if lib.reading.is_empty():
        reader._compose()
        reader.title.text="Sample"
        reader.body.text="First page"
        var picture=Image.create(160,128,false,Image.FORMAT_RGBA8)
        picture.fill(Color("#2099AC"))
        picture.save_png("res://pic.png")
        reader.import_picture("res://pic.png")
        reader._append()
        reader.body.text="SECOND_MATERIAL"
        reader._publish()
        assert(reader.index==1 and reader.view.content.has("png"))
        reader._flip(1)
        reader.note.text="GUEST_BOOKMARK"
        reader._mark()
        assert(reader.view.mark.page==2)
        assert(not main.objects.edit_book(reader.uid,reader.view.rev-1,"remove",reader.edition,2,{}))
    elif FileAccess.file_exists("res://withdraw.flag"):
        reader._turn(1)
        assert(reader.view.together.response=="PUBLIC_REPLY")
        assert(not JSON.stringify(reader.view).contains("PRIVATE_EXCERPT"))
        var old=reader.edition
        var book=main.objects._state.library
        assert(book.held=="" and book.reading[old].bookmark==1 and book.reading[old].page==2)
        reader._remove()
        reader._remove()
        reader._compose()
        reader.title.text="Sample"
        reader.body.text="Other version"
        reader._publish()
        assert(reader.edition!=old and not reader.view.has("reading"))
        assert(reader.view.mark.is_empty() and reader.view.together.is_empty())
        assert(main.objects._state.library.reading[old].notes[0].text=="PRIVATE_EXCERPT")
    main.workshop_panel.dismiss()
    assert(actor.global_position==start and not actor._is_walking)
"""
    _, env, room, visible, choose, completed, http = setup(root, ui, "resume_book")
    with server(root, env, room):
        assert choose(action="keep_current")["ok"]

        def use(role, op, **fields):
            f = next(f for f in visible["fixtures"] if f["role"] == role)
            result = choose(
                action="daily_activity",
                room_id=f["room_id"],
                item_id=f["item_id"],
                facility=dict(uid=f["uid"], op=op, edition=edition, **fields),
            )
            completed(result, "read")
            print("Verified", op, flush=True)

        library = visible["library"]
        chosen = next(b for b in library["titles"] if b["title"] == "Sample")
        edition = chosen["edition"]
        assert "SECOND_MATERIAL" not in str(library) and not library["held"]
        use("shelf", "open_book")
        use("shelf", "clip_page")
        assert visible["library"]["current"]["text"] == "First page"
        use("seat", "seat_read")
        use("seat", "pick_color", color="#2099AC")
        use("seat", "turn_page", page=2)
        use("seat", "jot", note="PRIVATE_EXCERPT")
        assert visible["library"]["current"]["text"] == "SECOND_MATERIAL"
        use("seat", "join_page", token=chosen["shared_mark"]["token"], share=True, response="PUBLIC_REPLY")
        assert visible["library"]["current"]["notes"][0]["text"] == "PRIVATE_EXCERPT"
        use("shelf", "shelve")
        for secret in ["GUEST_BOOKMARK", "PRIVATE_EXCERPT", "SECOND_MATERIAL"]:
            assert secret not in json.dumps(http("GET", "/state"))
        assert visible["library"]["colors"][0]["color"] == "#2099AC"
    (root / "port.txt").unlink(missing_ok=True)
    with server(root, env, room):
        assert choose(action="keep_current")["ok"]
        row = next(b for b in visible["library"]["titles"] if b["edition"] == edition)
        assert row["page"] == 2 and row["bookmark"] == 1 and row["shared_mark"]["page"] == 2
        use("shelf", "resume_book")
        assert choose(action="keep_current")["ok"]
        resumed = visible["library"]
        assert resumed["held"] == edition and resumed["current"]["page"] == 1
        assert resumed["current"]["text"] == "First page"
        assert resumed["current"]["notes"][0] == dict(text="PRIVATE_EXCERPT", page=2)
        use("shelf", "turn_page", page=2)
        use("shelf", "shelve")
    (root / "port.txt").unlink(missing_ok=True)
    (root / "withdraw.flag").touch()
    with server(root, env, room):
        assert choose(action="keep_current")["ok"]
        lib = visible["library"]
        assert lib["unavailable"] == [dict(edition=edition, page=2)]
        new = next(b for b in lib["titles"] if b["title"] == "Sample")
        assert new["edition"] != edition and new["page"] == 0 and new["bookmark"] == 0
        shelf = next(f for f in visible["fixtures"] if f["role"] == "shelf")
        for key in [edition, new["edition"]]:
            result = choose(
                action="daily_activity",
                room_id=shelf["room_id"],
                item_id=shelf["item_id"],
                facility=dict(uid=shelf["uid"], op="resume_book", edition=key),
            )
            assert not result["ok"]
        print("READING_OK pages, contact, seat, notes, shared mark, image, color, withdrawal and restart")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
