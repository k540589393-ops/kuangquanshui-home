"""Real Godot, temporary nine-room household, local choices, no external model."""
import json
import tempfile
import time
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup


def check(root):
    data, env, room, visible, choose, completed, http = setup(root, """
    main.lounge.cat._wait = 150.0
    main.room_builder.restore_cat_cycle("awake",0.0)
    assert(main.autonomy.current_item_id == "" and main.character._current_pose == "idle")
    assert(main.autonomy.active_decision_id != "")
    assert(main.autonomy.get_active_decision_summary().locked)
    assert(main.character._interact_item_id == "")
""", "lounge")
    path = data/"active_decision_state.json"
    legacy = dict(decision_id="legacy", source="autonomous_studio", status="no_op",
                  target_item_id="sunny_cat", current_item_id="sunny_cat", item_id="sunny_cat",
                  activity_name="陪伴阳光小橘猫", lock_until=time.time()+360)
    path.write_text(json.dumps(legacy))

    def state():
        return http("GET", "/state")

    def idle(row):
        assert row["current_pose"] == "idle" and not row["current_item_id"]
        assert not row["active_decision"]["target_item_id"]
        assert not row["walking"] and not row["activity_in_progress"]
        assert not row["current_activity"] and row["active_decision"]["locked"]

    def watch():
        return choose(action="daily_activity", room_id="main_room", item_id="sunny_cat",
                      interaction_mode="watch_cat")

    with server(root, env, room):
        before = state()
        idle(before)
        assert before["active_decision"]["decision_id"] == "legacy"
        assert json.loads(path.read_text())["lock_until"] == legacy["lock_until"]
        assert not before["last_execution_fact"]
        visit = watch()
        for _ in range(120):
            now = state()
            if now["activity_in_progress"]:
                break
            time.sleep(.08)
        assert now["activity_in_progress"] and now["current_pose"] == "watch_cat"
        assert now["current_item_id"] == "sunny_cat"
        hold = choose(action="do_nothing")
        assert state()["activity_in_progress"]
        completed(visit, "watch_cat")
        after = state()
        idle(after)
        assert after["active_decision"]["decision_id"] == hold["decision_id"]
        assert after["last_execution_fact"]["object_id"] == "sunny_cat"
        assert after["last_completed"]["actual"] == "watch_cat"
        for action in ("do_nothing", "keep_current", "rest"):
            quiet = choose(action=action, in_place=True)
            row = state()
            idle(row)
            assert row["character_grid"] == after["character_grid"]
            assert row["last_execution_fact"] == after["last_execution_fact"]
            assert row["active_decision"]["decision_id"] == quiet["decision_id"]
        # Repeating a deliberate visit remains possible.
        again = watch()
        completed(again, "watch_cat")
        idle(state())
        assert state()["last_execution_fact"]["event_id"] != after["last_execution_fact"]["event_id"]
        saved = json.loads(path.read_text())
        assert saved["status"] == "completed" and not saved["current_item_id"]
    with server(root, env, room):
        idle(state())
        assert state()["active_decision"]["decision_id"] == again["decision_id"]
        assert not state()["last_execution_fact"]
    print("CAT_IDLE_OK")


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
