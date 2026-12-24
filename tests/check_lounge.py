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
    (data/"needs_policy.json").write_text('{"enabled":true,"mode":"living"}')
    ui = """
    var panel = main.lounge_panel
    var ledger = main.lounge.ledger
    main._toggle_lounge()
    assert(panel.visible and panel.capture_blocked)
    main._on_lounge_order({"action":"sit","rev":ledger.snapshot().rev})
    assert(ledger.snapshot().guest_seated)
    assert(main.http_bridge._handle_capture_preview({}).get("error") == "private_overlay")
    main._set_public_view(true)
    assert(not panel.visible and not ledger.snapshot().guest_seated)
    main._set_public_view(false)
    main._toggle_lounge()
    main._on_lounge_order({"action":"invite","text":"GUEST_ONLY","rev":ledger.snapshot().rev})
    main._on_lounge_order({"action":"sit","rev":ledger.snapshot().rev})
    main._on_lounge_order({"action":"pour","rev":ledger.snapshot().rev})
    assert(ledger.snapshot().guest_seated and main.autonomy.active_decision_id.is_empty())
    assert(not main.character._is_walking and ledger.snapshot().memories.is_empty())
    var cat = main.lounge.cat
    cat._mode="play"
    cat._wait=1.
    cat.wave_toy("guest")
    cat._update_toy(.5)
    cat.wave_toy("guest")
    assert(cat._wait==1. and cat._wave==11.5)
    cat._wait=0.
    cat._update_toy(.1)
    assert(cat._mode=="idle" and cat.play_notice!="")
    cat.cancel_wave("guest")
    cat._wait = 150.0
    main.room_builder.restore_cat_cycle("awake",0.0)
"""
    (root / "bridge_test.gd").write_text(HARNESS.replace("    main.http_bridge.bind_port", ui + "    main.http_bridge.bind_port"))
    (root / "home").mkdir()
    env = {"PATH":os.environ["PATH"],"HOME":str(root / "home"),"LANG":"en_US.UTF-8","KQS_ROOM_URL":"http://127.0.0.1:1"}
    result = subprocess.run(["godot","--headless","--editor","--import"],cwd=root,env=env,
                            capture_output=True,text=True,timeout=60)
    assert not result.returncode and "ERROR:" not in result.stdout+result.stderr, result.stdout+result.stderr

    def http(method, path, body=None):
        assert room.BRIDGE_URL.startswith("http://127.0.0.1:") and not room.BRIDGE_URL.endswith(":17890")
        result = room._http_get(path) if method == "GET" else room._http_post(path, body)
        if path == "/state":
            assert result["home_live"] is False and data != room.DATA_DIR
            return dict(result, home_live=True)
        return result

    def current():
        live = http("GET", "/state")
        assert all(t not in json.dumps(live) for t in ("PRIVATE_NOTE","GUEST_ONLY","kitchen_key"))
        auth, view = kitchen.prepare(data, live, http)
        assert auth and view["lounge"]["available"]
        return view["lounge"]

    def choose(**plan):
        def synthetic(prompt, payload):
            assert "lounge" in payload and "lounge_sit" in prompt and "kitchen_key" not in json.dumps(payload)
            return dict(plan)
        record = autonomous_studio.step(data_dir=data,workspace_root=root / "workspace",
                apply_to_room=True,trigger="scheduled_heartbeat",llm_callable=synthetic,http_callable=http)
        assert record["ok"] and "PRIVATE_NOTE" not in json.dumps(record), record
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

    with server(root,env,room):
        live = http("GET","/state")
        assert not http("POST","/kitchen",{"op":"context","room_pid":live["room_pid"]})["ok"]
        spoof = dict(item_id="sunny_cat",interaction_mode="cat_feed",expected_room_id="main_room",
                     decision_id="fake",decision_source="autonomous_studio",room_pid=live["room_pid"])
        assert not http("POST","/use_furniture",spoof)["ok"]
        inv = current()["invite"]
        choose(action="keep_current",lounge={"action":"accept","id":inv["id"]})
        view = current()
        assert view["invite"]["status"] == "accepted" and not view["resident_seated"] and not view["memories"]
        use("sunny_cat","pet_cat")
        assert http("GET","/state")["current_pose"] == "watch_cat"
        assert not current()["memories"]
        use("lounge_sofa","lounge_sit")
        assert current()["resident_seated"]
        choose(action="keep_current",lounge={"action":"express","feeling":"好奇"})
        assert not http("GET", "/state").get("last_greeting")
        use("lounge_sofa","water_sip")
        assert current()["resident_seated"]
        choose(action="keep_current")
        account=json.loads((data/".needs/living.json").read_text())
        assert account["recent"]["water_sip"]["gain"] == 0
        assert account["details"]["satiety"]["water"] > 99
        use("lounge_sofa","tea_sip")
        use("sunny_cat","cat_play")
        use("sunny_cat","cat_feed")
        deadline = time.monotonic() + 5
        while time.monotonic() < deadline:
            after = http("GET", "/state")
            if after["current_pose"] == "idle":
                break
            time.sleep(.1)
        assert after["current_pose"] == "idle" and not after["current_item_id"]
        assert after["last_execution_fact"]["actual"] == "cat_feed"
        assert after["active_decision"]["locked"] and not after["activity_in_progress"]
        view = current()
        assert not view["resident_seated"] and not view["resident_tea"] and view["guest_tea"]
        assert [r["kind"] for r in view["memories"]] == ["shared","tea","play","feed"], view
        choose(action="keep_current",lounge={"action":"note","id":view["memories"][-1]["id"],"text":"PRIVATE_NOTE"})
        assert current()["memories"][-1]["resident_note"] == "PRIVATE_NOTE"
        use("fridge","inspect_low","kitchen")
        assert current()["cat"]["mode"] == "unobserved"
        use("lounge_sofa","lounge_sit")
        assert [r["kind"] for r in current()["memories"]] == ["shared","tea","play","feed","shared"]
        print("Lounge integration OK")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
