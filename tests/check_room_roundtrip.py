"""Exercise a real headless Godot bridge using a disposable project and synthetic layout."""
import json
import os
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HARNESS = """extends SceneTree

func _initialize() -> void:
    call_deferred("_start")

func _check_audience(main) -> void:
    var panel = main.audience_panel
    var life = main.autonomy
    main._set_public_view(true)
    assert(not main._camera.get_cull_mask_value(2))
    assert(not main.hud.visible and not main._gallery.visible and not main._detail_layer.visible)
    life._waiting_for_arrival = true
    life.active_target_item_id = "computer"
    panel._process(1.0)
    assert(panel.visible and panel._headline == "走向电脑桌")
    life._waiting_for_arrival = false
    life.active_target_item_id = ""
    life.current_item_id = "computer"
    panel._process(1.0)
    assert(panel._headline == "在电脑前")
    life.current_item_id = ""
    # Turning ON menu 17 (privacy_veil) and then turning OFF menu 15 (audience_panel.enabled=false)
    # MUST keep independent top-layer privacy_veil visible & synced to disk!
    main.privacy_veil.set_active(true)
    panel.enabled = false
    panel._process(1.0)
    assert(main.privacy_veil.active and main.privacy_veil.visible)
    assert(FileAccess.file_exists("res://data/audience_veil.json"))
    var vf_txt = JSON.parse_string(FileAccess.get_file_as_string("res://data/audience_veil.json"))
    assert(vf_txt is Dictionary and vf_txt.get("privacy_veil") == true and int(vf_txt.get("veil_epoch", 0)) >= 1)
    # Non-bool string "true" in audience_veil.json MUST fail closed in Godot too!
    var bad_f = FileAccess.open("res://data/audience_veil.json", FileAccess.WRITE)
    bad_f.store_string('{"privacy_veil": "true"}')
    bad_f.close()
    assert(main.privacy_veil._read_veil_flag_fail_closed() == true)
    main.privacy_veil.set_active(false)
    panel.enabled = true
    life.recording_allowed = false
    panel._process(1.0)
    assert(not panel.visible)
    life.recording_allowed = true
    main._set_public_view(false)
    assert(main._camera.get_cull_mask_value(2))
    assert(main.hud.visible and main._gallery.visible and main._detail_layer.visible)
    panel._process(1.0)
    assert(not panel.visible)

    var day = "2026-01-02"
    var event = {"timestamp": day + "T12:05:18", "action": "code_workspace",
        "trigger_source": "scheduled_heartbeat", "execution_status": "written_untested",
        "title": "private", "outcome": {"code": "private"}}
    assert(panel.public_result(event, day) == "12:05   文件已写入，未运行")
    assert(panel.public_result(event, "2026-01-03") == "")
    event.action = "write_scene_code"
    event.execution_status = "draft_collision_error"
    assert(panel.public_result(event, day) == "12:05   试放时位置冲突")
    event.action = "paint_canvas"
    event.execution_status = "accepted"
    event.outcome = {"canvas_receipt": {"ok": true, "stroke_count": 8, "title": "private"}}
    assert(panel.public_result(event, day) == "12:05   画布累计 8 笔")
    event.trigger_source = "manual"
    assert(panel.public_result(event, day) == "")
    event.trigger_source = "scheduled_heartbeat"
    event.action = "qq_reply"
    assert(panel.public_result(event, day) == "")

func _start() -> void:
    var main = load("res://scenes/Main.tscn").instantiate()
    root.add_child(main)
    current_scene = main
    if main.autonomy.active_decision_id.is_empty():
        _check_audience(main)
    # Run physical timers in the isolated room. The model is disabled in brain_config.
    main.autonomy.is_paused = false
    main.http_bridge.bind_port = 0
    main.http_bridge.start_server()
    var port = main.http_bridge._server.get_local_port()
    var file = FileAccess.open("res://port.txt", FileAccess.WRITE)
    file.store_string(str(port))
    file.close()
"""


@contextmanager
def server(root, env, room):
    port_file = root / "port.txt"
    port_file.unlink(missing_ok=True)
    with (root / "run.log").open("w") as log:
        proc = subprocess.Popen(["godot", "--headless", "--script", "res://bridge_test.gd"],
                                cwd=root, env=env, stdout=log, stderr=subprocess.STDOUT)
        try:
            deadline = time.monotonic() + 15
            while not (port_file.exists() and port_file.stat().st_size):
                if proc.poll() is not None or time.monotonic() > deadline:
                    raise RuntimeError((root / "run.log").read_text())
                time.sleep(0.05)
            port = int(port_file.read_text())
            if port <= 0 or port == 17890:
                raise RuntimeError("Expected a separate Godot port")
            room.BRIDGE_URL = f"http://127.0.0.1:{port}"
            if room._http_get("/state").get("room_pid") != proc.pid:
                raise RuntimeError("Refusing to modify an unrelated room")
            yield proc
        finally:
            if proc.poll() is None:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                    proc.wait()
        output = (root / "run.log").read_text()
        if "ERROR:" in output:
            raise RuntimeError(output)


def main():
    if not __debug__:
        raise RuntimeError("Run without python -O to keep checks enabled")
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp).resolve()
        for folder in ("scenes", "scripts", "shaders", "brain"):
            shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
        for file in ("project.godot", "icon.svg"):
            shutil.copyfile(ROOT / file, root / file)
        data = root / "data"
        data.mkdir()
        layout = {"grid_size": [10, 10], "theme": "cozy_wood", "layout_version": 1,
                  "items": [{"id": "computer", "type": "computer", "name": "测试桌",
                             "grid": [1, 1], "footprint": [1, 1], "interact_cell": [1, 2]}]}
        (data / "room_layout.json").write_text(json.dumps(layout))
        (data / "brain_config.json").write_text('{"enabled":false}')
        (data / "integrations.json").write_text("{}")
        (root / "bridge_test.gd").write_text(HARNESS)
        home = root / "home"
        home.mkdir()
        env = {"PATH": os.environ["PATH"], "HOME": str(home), "LANG": "en_US.UTF-8"}
        check = subprocess.run(["godot", "--headless", "--editor", "--quit"], cwd=root,
                               env=env, capture_output=True, text=True, timeout=45)
        if check.returncode or "ERROR:" in check.stdout + check.stderr:
            raise RuntimeError(check.stdout + check.stderr)
        sys.path.insert(0, str(root / "brain"))
        import room_sandbox as room
        if room.DATA_DIR != data:
            raise RuntimeError("Refusing to use an external layout")
        with server(root, env, room) as isolated:
            item = room.build_and_install_from_code(
                "sample", "测试物件", [4, 4], "box(0,0,0,1,1,1,'#3399AA')",
                interact_label="测试交互", interact_pose="work",
                data_dir=data, sync_room=True, expected_version=1)
            assert item["ok"] and item["live_readback"]["verified"], item
            assert item["live_readback"]["live_item_versions"]["sample"] == item["source_sha256"]
            moved = room.move_item_validated("sample", [6, 4], data_dir=data, expected_version=2)
            assert moved["ok"] and moved["live_reload"]["verified"], moved
            # Verify keep_current /hold_decision locks without moving and blocks low-priority hijack
            hold = room._http_post("/hold_decision", {
                "decision_id": "dec_hold_1", "decision_source": "autonomous_studio", "mode": "keep_current", "duration_seconds": 360.0
            })
            assert hold.get("ok") and hold["active_decision"]["locked"], hold
            try:
                room._http_post("/use_furniture", {
                    "item_id": "computer", "decision_id": "", "decision_source": "local_idle_fallback", "thought": "抢占keep_current"
                })
                raise AssertionError("Low-priority move must be blocked while keep_current is held")
            except Exception as exc:
                assert "409" in str(exc), exc
            # Verify authoritative decision priority blocks low-priority hijack and survives restart
            auth1 = room._http_post("/use_furniture", {
                "item_id": "sample", "decision_id": "dec_auth_1", "decision_source": "autonomous_studio", "thought": "测试权威决定"
            })
            assert auth1.get("ok"), auth1
            try:
                room._http_post("/use_furniture", {
                    "item_id": "computer", "decision_id": "", "decision_source": "local_idle_fallback", "thought": "低优先级抢占"
                })
                raise AssertionError("Low-priority move must be blocked while authoritative decision is locked")
            except Exception as exc:
                assert "409" in str(exc), exc
            auth2 = room._http_post("/use_furniture", {
                "item_id": "computer", "decision_id": "dec_auth_2", "decision_source": "autonomous_studio", "thought": "主动改主意"
            })
            assert auth2.get("ok"), auth2
            # Exercise suspension and a real forced exit ONLY on the PID we own in tmp.
            checkpoint = data / "active_decision_state.json"
            before = json.loads(checkpoint.read_text())
            assert before["decision_id"] == "dec_auth_2" and before["target_item_id"] == "computer"
            def facts():
                return {f.name: f.read_bytes() for f in (data / ".home_life").glob("*.jsonl")}
            prior = facts()
            for _ in range(2):
                isolated.send_signal(signal.SIGSTOP)
                try:
                    time.sleep(0.18)
                    assert facts() == prior
                finally:
                    isolated.send_signal(signal.SIGCONT)
                assert room._http_get("/state")["active_decision"]["decision_id"] == before["decision_id"]
            isolated.kill()
            assert isolated.wait(timeout=5) == -signal.SIGKILL
        with server(root, env, room):
            st = room._http_get("/state")
            live = st["room_layout"]
            assert live == json.loads((data / "room_layout.json").read_text())
            assert live["layout_version"] == 3 and live["items"][-1]["grid"] == [6, 4]
            assert st["active_decision"]["decision_id"] == "dec_auth_2", st["active_decision"]
            assert st["active_decision"]["item_id"] == "computer", st["active_decision"]
            assert st["active_decision"]["restore_status"] in ("restored_consistent", "resumed_transit", "restored_placed"), st["active_decision"]
            assert facts() == prior
            trace = [json.loads(line) for line in (data / "decision_trace.jsonl").read_text().splitlines()]
            submissions = [e for e in trace if e.get("decision_id") == before["decision_id"]
                        and e.get("execution_status") == "in_transit"]
            assert len(submissions) == 1, trace
            # While the resumed walk is in progress, editing the room must be refused.
            deadline = time.monotonic() + 20
            while st.get("walking") or st["active_decision"]["status"] == "in_transit":
                if time.monotonic() > deadline:
                    raise AssertionError("Restored walk never reached the computer")
                time.sleep(0.1)
                st = room._http_get("/state")
            assert st["current_item_id"] == "computer" and st["active_decision"]["decision_id"] == "dec_auth_2"
            assert st["activity_in_progress"], st["last_execution_fact"]
            for i in range(2):
                hold = room._http_post("/hold_decision", {
                    "decision_id": f"hold_{i}", "decision_source": "autonomous_studio",
                    "mode": "do_nothing", "duration_seconds": 360.0})
                assert hold["ok"], hold
            deadline = time.monotonic() + 35
            while st["activity_in_progress"] and time.monotonic() < deadline:
                time.sleep(0.2)
                st = room._http_get("/state")
            fact = st["last_execution_fact"]
            assert not st["activity_in_progress"] and fact["status"] == "completed", fact
            assert fact["decision_id"] == "dec_auth_2" and fact["source"] == "autonomous_studio", fact
            assert st["active_decision"]["locked"] and st["active_decision"]["decision_id"] == "hold_1"
            # Test validated remove + undo restore
            rem = room.remove_item_validated("sample", expected_version=3, data_dir=data, sync_room=True)
            assert rem["ok"] and rem["live_readback"]["verified"], rem
            undo_rem = room.undo_last_change(data_dir=data)
            assert undo_rem["ok"] and undo_rem["live_reload"]["verified"], undo_rem
            for _ in range(2):
                undo = room.undo_last_change(data_dir=data)
                assert undo["ok"] and undo["live_reload"]["verified"], undo
            assert room._http_get("/state")["room_layout"] == layout
        for saved, reason in [(None,"no_saved_state"), ("{}", "expired_or_empty")]:
            if saved is None:
                checkpoint.unlink(missing_ok=True)
            else:
                checkpoint.write_text(saved)
            with server(root, env, room):
                active = room._http_get("/state")["active_decision"]
                assert not active["decision_id"] and active["restore_status"] == reason, active
        print("PASS: isolated Godot install, move, priority lock, suspend/resume, forced exit, "
              "dec_auth_2 restored once and completed under two holds, remove, undo, missing/empty checkpoint rejected")


if __name__ == "__main__":
    main()

