"""An offline household with synthetic choices and an ephemeral loopback port."""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

from check_home_travel import HARNESS
from check_room_roundtrip import ROOT, server


def check(root):
    for folder in ("scenes", "scripts", "shaders"):
        shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("project.godot", "icon.svg"):
        shutil.copyfile(ROOT / name, root / name)
    sys.path.insert(0, str(ROOT / "brain"))
    import autonomous_studio
    import home_rooms
    import room_sandbox as room
    from studio import kitchen
    data = root / "data"
    assert room.DATA_DIR != data
    source = root / "example.json"
    source.write_text(json.dumps(home_rooms.example_layout()))
    home_rooms.export_home(source, data)
    (data / "brain_config.json").write_text('{"enabled":false}')
    (data / "integrations.json").write_text("{}")
    ui = """
    root.size = Vector2i(1440,900)
    var before = main.character.global_position
    var box=TestBox.new()
    box._notes=[{"id":"a","seen":"","reply":""},{"id":"b","seen":"","reply":""}]
    box.arrived("first")
    assert(box._envelope=="a")
    box._notes[0].seen="read"
    box._envelope=""
    box._visit=""
    box.arrived("first")
    assert(box._envelope=="")
    box.arrived("second")
    assert(box._envelope=="b")
    var panel = main.foyer_panel
    main.hud._text_size.pressed.emit()
    assert(main.hud.reading_mode)
    main.hud.set_dialogue_state([{"text":"X".repeat(120)}],[])
    assert(main.hud._chat_messages_label.text.contains("X".repeat(120)))
    main._toggle_ui_size()
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    main.play_dock.choose(6)
    main._side_action("size")
    assert(main.hud.reading_mode and main.desktop_toolbar.LABELS.size() == 7)
    var point = main.desktop_toolbar.get_global_transform() * Vector2(144,23)
    assert(main.desktop_toolbar.activate(point))
    assert(panel.visible and panel.capture_blocked and not main.foyer.post(" ") and not main.foyer.post("x".repeat(401)))
    panel._draft.text = "PRIVATE_NOTE"
    panel._count()
    panel._post()
    assert(panel._slip.visible and not panel._slip.text.contains("PRIVATE_NOTE"))
    for frame in 10:
        await process_frame
    assert(panel.get_global_rect().encloses(panel._card.get_global_rect()),str(panel.get_global_rect(),panel._card.get_global_rect()))
    assert(main.foyer.summary() == {"unread":1} and panel._draft.text.is_empty())
    assert(main.http_bridge._handle_capture_preview({}).get("error") == "private_overlay")
    main._set_public_view(true)
    assert(not panel.visible and main.foyer.guest().is_empty() and not main.foyer.post("x"))
    main._set_public_view(false)
    assert(main.autonomy.active_decision_id.is_empty() and main.character.global_position == before)
    assert(not main.character._is_walking and main.autonomy._pending_owner_event.is_empty())
"""
    harness = HARNESS + """
class TestBox extends "res://scripts/integrations/foyer.gd":
    func _at_box(decision:String) -> bool:
        return decision!=""
"""
    (root / "bridge_test.gd").write_text(harness.replace("    main.http_bridge.bind_port", ui + "    main.http_bridge.bind_port"))
    (root / "home").mkdir()
    env = {"PATH":os.environ["PATH"],"HOME":str(root / "home"),"LANG":"en_US.UTF-8","KQS_ROOM_URL":"http://127.0.0.1:1"}
    result = subprocess.run(["godot","--headless","--editor","--import"],cwd=root,env=env,
                            capture_output=True,text=True,timeout=60)
    assert not result.returncode and "ERROR:" not in result.stdout+result.stderr, result.stdout+result.stderr

    def http(method, path, body=None):
        assert room.BRIDGE_URL.startswith("http://127.0.0.1:") and not room.BRIDGE_URL.endswith(":17890")
        return room._http_get(path) if method == "GET" else room._http_post(path, body)

    def choose(answer=False, read=False, **plan):
        def synthetic(prompt, payload):
            view = payload["foyer"]
            assert "kitchen_key" not in json.dumps(payload)
            assert ("PRIVATE_NOTE" in json.dumps(payload)) == read
            if read:
                assert view["letter"]["text"] == "PRIVATE_NOTE"
                if answer:
                    plan["foyer_reply"] = {"id":view["letter"]["id"],"text":"PRIVATE_ANSWER"}
            else:
                assert set(view) == {"unread"}
            return dict(plan)
        record = autonomous_studio.step(data_dir=data,workspace_root=root / "workspace",
                apply_to_room=True,trigger="scheduled_heartbeat",llm_callable=synthetic,http_callable=http)
        assert record["ok"] and "PRIVATE_" not in json.dumps(record), record
        return record

    def use(item, mode, rid="main_room"):
        record = choose(action="daily_activity",room_id=rid,item_id=item,interaction_mode=mode)
        deadline = time.monotonic()+24
        while time.monotonic() < deadline:
            fact = http("GET","/state")["last_execution_fact"]
            if fact.get("decision_id") == record["decision_id"] and fact.get("status") in ("partial","completed"):
                assert fact["status"] == "completed" and fact["reached_target"], fact
                if mode in kitchen.LOUNGE:
                    assert fact["contact"], fact
                print("Completed",mode,flush=True)
                return
            time.sleep(0.12)
        raise AssertionError((item,mode,fact))

    path = data / ".foyer/state.json"
    def saved():
        return json.loads(path.read_text())["notes"][0]
    with server(root,env,room):
        live = http("GET","/state")
        assert not saved()["seen"] and "PRIVATE_" not in json.dumps(live)
        assert not http("POST","/kitchen",{"op":"foyer_open","room_pid":live["room_pid"]})["ok"]
        choose(action="keep_current",foyer_reply={"id":saved()["id"],"text":"forged"})
        assert not saved()["seen"] and not saved()["reply"]
        use("photo_wall","inspect_low","gallery")
        live = http("GET","/state")
        assert live["active_room_id"] == "gallery" and not saved()["seen"]
        spoof = dict(item_id="photo_wall",interaction_mode="check_mail",expected_room_id="gallery",
                     decision_id="fake",decision_source="autonomous_studio",room_pid=live["room_pid"])
        assert not http("POST","/use_furniture",spoof)["ok"]
        choose(action="keep_current")
        assert not saved()["seen"]
        use("photo_wall","check_mail","gallery")
        assert not saved()["seen"]
        choose(read=True,action="keep_current")
        assert saved()["seen"] and not saved()["reply"]
        choose(action="keep_current")
        use("photo_wall","check_mail","gallery")
        choose(read=True,answer=True,action="keep_current")
        assert saved()["reply"] == "PRIVATE_ANSWER"
        before = path.read_bytes()
        choose(action="keep_current",foyer_reply={"id":saved()["id"],"text":"replay"})
        assert path.read_bytes() == before
        assert "PRIVATE_" not in json.dumps(http("GET","/state"))
        for log in data.glob("*.jsonl"):
            assert "PRIVATE_" not in log.read_text(), log.name
        assert path.stat().st_mode & 0o777 == 0o600
        print("FOYER_OK local note, UI+, privacy, travel, photo isolation, voluntary reading, no reply, revisit and reply")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
