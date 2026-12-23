"""An offline household with synthetic choices and an ephemeral loopback port."""

import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from check_home_travel import HARNESS
from check_room_roundtrip import ROOT


def setup(root, ui, keyword):
    for folder in ("scenes", "scripts", "shaders"):
        shutil.copytree(ROOT / folder, root / folder, ignore=shutil.ignore_patterns("__pycache__"))
    for name in ("project.godot", "icon.svg"):
        shutil.copyfile(ROOT / name, root / name)
    sys.path.insert(0, str(ROOT / "brain"))
    import autonomous_studio
    import home_rooms
    import room_sandbox as room

    data = root / "data"
    assert room.DATA_DIR != data
    source = root / "example.json"
    source.write_text(json.dumps(home_rooms.example_layout()))
    home_rooms.export_home(source, data)
    (data / "brain_config.json").write_text('{"enabled":false}')
    (data / "integrations.json").write_text("{}")

    (root / "bridge_test.gd").write_text(
        HARNESS.replace("    main.http_bridge.bind_port", ui + "    main.http_bridge.bind_port")
    )
    (root / "home").mkdir()
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(root / "home"),
        "LANG": "en_US.UTF-8",
        "KQS_ROOM_URL": "http://127.0.0.1:1",
    }
    result = subprocess.run(
        ["godot", "--headless", "--editor", "--import"],
        cwd=root,
        env=env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert not result.returncode and "ERROR:" not in result.stdout + result.stderr, (
        result.stdout + result.stderr
    )

    def http(method, path, body=None):
        assert room.BRIDGE_URL.startswith("http://127.0.0.1:") and not room.BRIDGE_URL.endswith(":17890")
        return room._http_get(path) if method == "GET" else room._http_post(path, body)

    visible = {}

    def choose(**plan):
        def synthetic(prompt, payload):
            assert "facilities" in payload and keyword in prompt
            visible.update(payload.get("facilities", {}))
            visible["_kitchen"] = payload.get("kitchen", {})
            visible["_postcard"] = payload.get("postcard", {})
            visible["_share"] = payload.get("work_share", {})
            visible["_workshop"] = payload.get("workshop", {})
            visible["_screen"] = payload.get("observation", {})
            return dict(plan)

        return autonomous_studio.step(
            data_dir=data,
            workspace_root=root / "workspace",
            apply_to_room=True,
            trigger="scheduled_heartbeat",
            llm_callable=synthetic,
            http_callable=http,
        )

    def completed(record, expected):
        assert record["ok"], record
        deadline = time.monotonic() + 24
        while time.monotonic() < deadline:
            fact = http("GET", "/state")["last_execution_fact"]
            if fact.get("decision_id") == record["decision_id"] and fact.get("status") in (
                "partial",
                "completed",
            ):
                assert (
                    fact["status"] == "completed"
                    and fact["reached_target"]
                    and fact["requested"] == expected
                ), fact
                print("Completed", expected, flush=True)
                return
            time.sleep(0.12)
        raise AssertionError((record, fact))

    return data, env, room, visible, choose, completed, http
