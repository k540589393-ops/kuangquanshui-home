"""Real isolated engine and studio transport. No scheduler, model or private files."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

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
    (root / "bridge_test.gd").write_text(HARNESS)
    (root / "home").mkdir()
    env = {"PATH": os.environ["PATH"], "HOME": str(root / "home"), "LANG": "en_US.UTF-8",
           "KQS_ROOM_URL": "http://127.0.0.1:1"}
    result = subprocess.run(["godot", "--headless", "--editor", "--import"], cwd=root, env=env,
                            capture_output=True, text=True, timeout=75)
    assert not result.returncode and "ERROR:" not in result.stdout + result.stderr, result.stderr
    layouts = [data / "room_layout.json", *sorted((data / "rooms").glob("*.json"))]
    before = [p.read_bytes() for p in layouts]
    save = data / ".appearance" / "state.json"

    def http(method, path, body=None):
        assert room.BRIDGE_URL.startswith("http://127.0.0.1:") and not room.BRIDGE_URL.endswith(":17890")
        return room._http_get(path) if method == "GET" else room._http_post(path, body)

    def state():
        live = http("GET", "/state")
        assert all(k not in json.dumps(live) for k in ("appearance", "kitchen_key", "#623a99"))
        return live

    def current():
        return kitchen.prepare(data, state(), http)[1].get("appearance")

    def choose(order=None, trigger="scheduled_heartbeat", *, code=None):
        def synthetic(prompt, payload):
            assert ("appearance" in payload) == (trigger != "manual")
            assert "appearance" not in payload.get("kitchen", {}) and "kitchen_key" not in json.dumps(payload)
            plan = {"action": "keep_current"}
            if code:
                plan = {"action": "code_workspace", "path": "ink.py", "content": code,
                        "run_argv": ["python3", "ink.py"]}
            if order is not None:
                plan["appearance"] = order
            return plan

        result = autonomous_studio.step(data_dir=data, workspace_root=root / "workspace", apply_to_room=True,
                                        trigger=trigger, llm_callable=synthetic, http_callable=http)
        assert result["isolated"] and result["ok"] and "appearance" not in json.dumps(result) and "#623a99" not in json.dumps(result), result

    design = dict(action="create", slot="outfit", base="cape", pattern="star",
                  colors=["#623a99", "#d3fbee", "#fdd489"])
    with server(root, env, room):
        start = state()
        auth, view = kitchen.prepare(data, start, http)
        assert view["appearance"]["rev"] == 0
        choose()
        choose(design, "manual")
        assert not save.exists()
        for wrong in ({}, {**auth, "room_pid": -1}, {**auth, "kitchen_key": "x"}):
            assert not http("POST", "/kitchen", {**wrong, "op": "appearance", "order": dict(design, rev=0)})["ok"]
        for invalid in ({"rev": 1}, {"colors": ["red"] * 3}, {"pattern": "script"}, {"base": "clay"},
                        {"author": "guest"}, {"apply": "yes"}, {"changes": {"outfit": "apron"}},
                        {"changes": {"light": "sea", "person": "cape"}}, {"path": "anything"}):
            order = {**design, "rev": 0, **invalid}
            assert not http("POST", "/kitchen", {**auth, "op": "appearance", "order": order})["ok"]
        assert not save.exists()
        choose(design)
        assert current()["outfit"] == "apron" and current()["designs"]["r01"]["author"] == "resident"
        choose({"action": "apply", "room_id": "studio", "changes": {"outfit": "r01", "person": "clay",
                "light": "dawn", "architecture": "alcove", "furniture": "walnut"}})
        s = current()
        assert s["rev"] == 2 and s["outfit"] == "r01" and s["person"] == "clay" and s["light"] == "dawn"
        assert s["rooms"]["studio"] == {"architecture": "alcove", "furniture": "walnut"}
        assert all(row["architecture"] == row["furniture"] == "sea" for k, row in s["rooms"].items() if k != "studio")
        choose({"action": "apply", "rev": 1, "changes": {"outfit": "toggle"}})
        assert s == current()
        assert state()["character_grid"] == start["character_grid"] and not state()["walking"]
        if sys.platform == "darwin":
            choose({**design, "colors": "stdout"}, code='print("#405489 #fdbb4a #da77d3")')
            s = current()
            assert s["rev"] == 3 and s["designs"]["r02"]["colors"] == ["#405489", "#fdbb4a", "#da77d3"]
            assert s["outfit"] == "r01"
        assert save.stat().st_mode & 0o077 == 0
        assert before == [p.read_bytes() for p in layouts]
        assert all("#623a99" not in p.read_text() for p in data.rglob("*.jsonl"))
    with server(root, env, room):
        assert s == current()
        assert not http("POST", "/kitchen", {**auth, "op": "appearance", "order": dict(design, rev=s["rev"])})["ok"]
        saved = save.read_bytes()
        save.write_bytes(b"invalid")
        assert current() is None and save.read_bytes() == b"invalid"
    with server(root, env, room):
        assert current() is None and save.read_bytes() == b"invalid"
    save.write_bytes(saved)
    print("APPEARANCE_OK  private selection, creation, stale orders, restart, damaged file, no movement")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O to keep assertions")
    with tempfile.TemporaryDirectory() as temp:
        check(Path(temp).resolve())
