"""Isolated desktop. A live caption, a public quote and a completed event are independent."""
import tempfile
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server


def check(root):
    ui = """
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    var side=main.life_sidebar
    var view=side.live_view
    var actor=main.character
    var life=main.autonomy
    assert(view.is_visible_in_tree() and side._folded and view.lines.is_empty())
    assert(view.activity=="安静待着" and not view.room.is_empty())
    var original=actor._current_pose
    actor._current_pose="read"
    assert(view.current(main)=="安静待着")
    life._active_event_id="test"
    life._active_reached_target=true
    assert(view.current(main)=="翻书中")
    actor._is_walking=true
    assert(view.current(main)=="走动中")
    actor._is_walking=false
    life._active_event_id=""
    life._active_reached_target=false
    actor._current_pose=original
    var stamp=Time.get_datetime_string_from_system(false,false)
    var expiry=Time.get_datetime_string_from_unix_time(Time.get_unix_time_from_datetime_string(stamp)+90)
    var tool={"schema_version":5,"privacy_veil":false,"decision_id":"one","tool_decision_id":"one",
            "tool_run_id":"run","active_run_id":"run","tool_expires_at":expiry,"updated_at":stamp,
            "phase":"tool_running","execution_status":"running","action":"code_workspace","status_label":"SECRET"}
    view.receive(tool,stamp,"",[])
    assert(view.current(main)=="正在编程")
    view.receive(tool,expiry,"",[])
    assert(view.current(main)=="安静待着")
    var channel=FileAccess.open("res://data/audience_live.json",FileAccess.WRITE)
    var long_text="看见水面了。  天色还很亮。"+char(10)+"这里的草好软。".repeat(23)
    var feed={"schema_version":5,"privacy_veil":false,"decision_id":"two","mind_decision_id":"two",
        "updated_at":stamp,"mind_expires_at":expiry,"thought":"SECRET",
        "mind_card":{"decision_id":"two","expires_at":expiry,"intent":"看见水面了。  天色还很亮。",
                     "original":{"intent":long_text,"private":"SECRET"}}}
    channel.store_string(JSON.stringify(feed))
    channel.close()
    side._next_read=0
    main._sync_desktop_toolbar()
    assert(view.is_visible_in_tree() and side._folded and view.pages()>1)
    assert(view.lines[0].text.begins_with("看见水面了。  天色") and not str(view.lines).contains("SECRET"))
    var joined=""
    for row in view.lines: joined+=row.text
    assert(joined==long_text.replace(char(10),""))
    assert(side.activate(view.get_global_transform()*Vector2(267,65)) and view.page==1)
    assert(view.get_global_rect().end.y<side.get_global_rect().position.y)
    side._after_frame()
    assert(side._last_rect.encloses(view.get_global_rect()))
    side.history.rows=[{"text":"读书","stamp":stamp}]
    main._sync_desktop_toolbar()
    assert(view.last.ends_with("读书"))
    life.silent_until=Time.get_unix_time_from_system()+60
    main._sync_desktop_toolbar()
    assert(not view.visible and view.lines.is_empty())
    life.silent_until=0
    main.audience_panel.resident_cutoff=stamp
    main._sync_desktop_toolbar()
    assert(view.lines.is_empty())
    main._set_public_view(true)
    main._sync_desktop_toolbar()
    assert(not view.is_visible_in_tree())
    main._set_public_view(false)
    main.desktop_mode.set_mode(1)
    main._sync_desktop_toolbar()
    assert(view.is_visible_in_tree())
"""
    data, env, room, *_ = setup(root, ui, "画室")
    import audience_feed
    quote = "月亮在水里。  还在动。\n" + "我想再看看。" * 30
    note = audience_feed.emit_voluntary_mind_note(
        action="daily_activity", decision_id="demo", data_dir=data,
        plan={"thought":"SECRET", "public_note":{"intent":quote, "reflection":"/Users/alice/test"}})
    assert note["mind_card"]["original"] == {"intent":quote}
    assert "SECRET" not in str(note) and "alice" not in str(note)
    (data/"audience_live.json").unlink()
    with server(root,env,room):
        assert "SCRIPT ERROR" not in (root/"run.log").read_text()
    print("NOW_OK live pose, walking, tool, original, pagination, history, privacy, cutoff, desktop modes")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
