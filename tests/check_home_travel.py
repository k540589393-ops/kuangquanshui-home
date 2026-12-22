"""End-to-end door / amenity / persistence checks in a disposable nine-room project."""
import datetime
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
from dataclasses import replace
from pathlib import Path

from check_room_roundtrip import ROOT, server

HARNESS = """extends SceneTree

func _initialize() -> void:
    call_deferred("_start")

func _start() -> void:
    var main = load("res://scenes/Main.tscn").instantiate()
    root.add_child(main)
    current_scene = main
    main.autonomy.is_paused = false
    # Simulate studio control without ever enabling the real scheduler.
    assert(not main.data_bridge._scheduled)
    main.data_bridge.studio_drives_actions = true
    main.autonomy._timer = 0.0
    main.autonomy._process(0.1)
    assert(not main.character._is_walking and not main.autonomy._waiting_for_arrival)
    assert(main.autonomy._active_event_id.is_empty())
    Engine.time_scale = 3.0
    main.http_bridge.bind_port = 0
    main.http_bridge.start_server()
    var file = FileAccess.open("res://port.txt", FileAccess.WRITE)
    file.store_string(str(main.http_bridge._server.get_local_port()))
    file.close()
"""


def check(root):
    for folder in ("scenes", "scripts", "shaders", "brain"):
        shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("project.godot", "icon.svg"):
        shutil.copyfile(ROOT / name, root / name)
    sys.path.insert(0, str(root / "brain"))
    import home_rooms
    import room_sandbox as room
    from studio.context import ActionContext
    from studio import activity, need_body, needs, world
    data = root / "data"
    assert room.DATA_DIR == data
    fixture = home_rooms.example_layout()
    next(i for i in fixture["items"] if i["type"] == "easel")["id"] = "my_easel"
    source = root / "example.json"
    source.write_text(json.dumps(fixture))
    index = home_rooms.export_home(source, data)
    main_layout = (data / "room_layout.json").read_bytes()
    kitchen_exit = next(d["cell"] for d in json.loads(main_layout)["doorways"] if d["room_id"] == "kitchen")
    studio_path = data / index["rooms"]["studio"]["layout_file"]
    studio = json.loads(studio_path.read_text())
    studio_center = [n // 2 for n in studio["grid_size"]]
    south_door = next(d["cell"] for d in studio["doorways"] if d["side"] == "south")
    source_easel = next(i for i in studio["items"] if i["id"] == "my_easel")
    # Move the easel toward the south wall with the same contact offset.
    delta = south_door[1] - 1 - source_easel["grid"][1]
    assert delta > 0
    moved_easel = [source_easel["grid"][0], source_easel["grid"][1] + delta]
    contact = source_easel["interact_cell"]
    moved_contact = [contact[0], contact[1] + delta]
    (data / "brain_config.json").write_text('{"enabled":false}')
    (data / "integrations.json").write_text("{}")
    (root / "bridge_test.gd").write_text(HARNESS)
    (root / "home").mkdir()
    env = {"PATH": os.environ["PATH"], "HOME": str(root / "home"), "LANG": "en_US.UTF-8",
           "KQS_ROOM_URL": "http://127.0.0.1:1"}
    proc = subprocess.run(["godot", "--headless", "--editor", "--import"], cwd=root, env=env,
                          capture_output=True, text=True, timeout=60)
    if proc.returncode or "ERROR:" in proc.stdout + proc.stderr:
        raise RuntimeError(proc.stdout + proc.stderr)

    visits, walks, crossings = [], [], []
    pending = {}

    def http(method, path, payload=None):
        if path in ("/walk_segment", "/use_furniture", "/sync_world"):
            assert not pending, ("command before crossing finished", pending, path)
        result = room._http_get(path) if method == "GET" else room._http_post(path, payload)
        if path == "/walk_segment":
            assert result["ok"], (payload, result)
            assert bool(result.get("crossing_id")) == bool(payload["door_id"]), result
            walks.append(payload)
        if path == "/sync_world" and result.get("ok"):
            visits.append(result["active_room_id"])
            if payload.get("crossing_id"):
                assert result["execution_status"] == "crossing_door" and result["walking"]
                assert not result["crossing_complete"] and result["crossing_id"] == payload["crossing_id"]
                before = index["rooms"][walks[-1]["active_room_id"]]["world_origin"]
                after = index["rooms"][visits[-1]]["world_origin"]
                start = [n + before[i] - after[i] for i, n in zip((0, 2), walks[-1]["grid"])]
                assert result["character_grid"] == start, (start, result)
                pending.update(id=result["crossing_id"], start=start)
                crossings.append(payload)
        if path == "/travel_status" and pending and not result.get("autonomy_paused"):
            assert pending["id"] == result["crossing_id"], result
            if not result["walking"]:
                assert result["crossing_complete"], result
                assert sum(abs(a - b) for a, b in zip(pending["start"], result["character_grid"])) == 1
                pending.clear()
        return result

    def context(decision, action="daily_activity"):
        state = http("GET", "/state")
        return ActionContext(data, root / "workspace", "2026-01-01T12:00:00", decision, action, "",
                             state["room_layout"], {}, {}, True, True, http,
                             observed_room=state["active_room_id"], observed_grid=state["character_grid"])

    def enter(rid, **args):
        ctx = context("visit_" + rid, "world_expand")
        res = world.world_expand(ctx, {"op": "enter_room", "room_id": rid, **args}).outcome
        assert res["ok"] and res["transition_mode"] == "walked_doors", res
        assert context("check").observed_room == rid

    with server(root, env, room):
        start = context("start")
        assert start.observed_room == "main_room"
        assert start.observed_grid == index["character_pose"]["grid"]
        assert not http("POST", "/update_canvas", {"progress": 0.1})["ok"]
        assert not http("POST", "/use_furniture", {"expected_room_id": "study", "item_id": "sunny_cat"})["ok"]
        ledger = needs._blank(True)
        ledger.update(enabled=list(needs.KEYS), values={"satiety": 36, "cleanliness": 50})
        for rid, item, mode in (("bathroom", "washbasin", "wash_hands"), ("kitchen", "stove", "cook"),
                                ("bathroom", "shower", "shower"), ("kitchen", "kitchen_sink", "wash_food"),
                                ("kitchen", "dining_table", "eat")):
            ctx = context("use_" + item)
            start_time = datetime.datetime.now().isoformat(timespec="seconds")
            result = activity.daily_activity(ctx, {"room_id": rid, "item_id": item}).outcome
            assert result["ok"], result
            # The decision is synthetic, the completion evidence must come from this Godot instance.
            need_body.remember_use(ledger, dict(timestamp=start_time, decision_id=ctx.decision_id,
                action=ctx.action, isolated=True, degraded=False, decided_by="kuangquanshui_llm",
                trigger_source="scheduled_heartbeat", target_item=item, ok=True,
                execution_status=result["execution_status"], outcome=result))
            if ctx.observed_room != rid:
                assert result["room_entry"]["transition_mode"] == "walked_doors", result
            else:
                assert "room_entry" not in result, result
            deadline = time.monotonic() + 25
            while True:
                state = http("GET", "/state")
                assert state["active_room_id"] == rid
                fact = state["last_execution_fact"]
                if fact.get("decision_id") == ctx.decision_id and fact.get("status") == "completed":
                    assert fact["actual"] == mode and fact["reached_target"] and fact["contact"], fact
                    break
                assert time.monotonic() < deadline, (fact, state["active_decision"], state["character_grid"])
                time.sleep(0.1)
            need_body.settle(ledger, data, datetime.datetime.now())
            if item == "washbasin":
                assert ledger.get("last_hand_wash") and ledger["values"]["cleanliness"] == 50, ledger
                assert len(visits) == len(walks) == 2 and all(w["door_id"] for w in walks), (visits, walks)
            assert ledger["values"]["satiety"] == (76 if item == "dining_table" else 36), ledger
            if item == "shower":
                assert ledger["values"]["cleanliness"] == 95, ledger
            print("Used", item, visits, flush=True)
        assert len(ledger["settled"]) == 3 and not ledger["pending"], ledger
        for destination in ("bedroom", "gallery", "study", "library", "workshop"):
            enter(destination)
        enter("studio", grid=studio_center)
        assert set(visits) | {"main_room"} == set(index["rooms"])
        assert len(crossings) == sum(bool(w["door_id"]) for w in walks) and not pending
        assert not http("POST", "/sync_world", crossings[-1])["ok"]
        assert context("check").observed_grid == studio_center
        assert http("POST", "/update_canvas", {"title": "test", "progress": 0.25})["ok"]
        assert http("POST", "/update_layout", {"action": "move", "item_id": "my_easel",
                                               "grid": moved_easel, "interact_cell": moved_contact})["ok"]
        assert not http("POST", "/update_layout", {"action": "move", "item_id": "my_easel",
                                                   "grid": south_door})["ok"]
        stored = json.loads(studio_path.read_text())
        from studio.rooms import overview
        rooms = overview(data, "studio", studio_center)["rooms"]
        assert all(it["reachable"] for r in rooms for it in r["items"]), rooms
        easel = next(i for i in stored["items"] if i["type"] == "easel")
        assert easel["painting_progress"] == 0.25 and easel["grid"] == moved_easel
        assert easel["interact_cell"] == moved_contact
        assert (data / "room_layout.json").read_bytes() == main_layout
    with server(root, env, room):
        ctx = context("restart")
        assert ctx.observed_room == "studio" and ctx.layout == stored
        enter("main_room")
        assert (data / "room_layout.json").read_bytes() == main_layout
        def pause_at_door(method, path, payload=None):
            if path == "/sync_world":
                assert http("POST", "/stop", {"paused": True})["autonomy_paused"]
            return http(method, path, payload)

        ctx = replace(context("pause"), http_fn=pause_at_door)
        result = activity.daily_activity(ctx, {"room_id": "kitchen", "item_id": "stove"}).outcome
        assert not result["ok"], result
        state = http("GET", "/state")
        saved = json.loads((data / "world_index.json").read_text())
        assert saved["active_room_id"] == state["active_room_id"] == "main_room"
        assert saved["character_pose"]["grid"] == state["character_grid"] == kitchen_exit
        assert state["autonomy_paused"] and not state["activity_in_progress"]
        assert not http("POST", "/stop", {"paused": False})["autonomy_paused"]

        def pause_during_step(method, path, payload=None):
            assert path != "/use_furniture"
            result = http(method, path, payload)
            if path == "/sync_world":
                assert result["execution_status"] == "crossing_door"
                assert http("POST", "/stop", {"paused": True})["autonomy_paused"]
            return result

        ctx = replace(context("midstep"), http_fn=pause_during_step)
        result = activity.daily_activity(ctx, {"room_id": "kitchen", "item_id": "stove"}).outcome
        assert not result["ok"] and pending, result
        state = http("GET", "/travel_status")
        saved = json.loads((data / "world_index.json").read_text())
        assert state["autonomy_paused"] and not state["walking"] and not state["crossing_complete"]
        assert state["active_room_id"] == saved["active_room_id"] == "kitchen"
        assert state["character_grid"] == saved["character_pose"]["grid"]
        assert not http("POST", "/stop", {"paused": False})["autonomy_paused"]
        assert not room._http_post("/sync_world", crossings[-1])["ok"]
        print("Door steps, edits, restart, return, pause before and during crossing OK", visits)


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
