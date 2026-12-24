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
    from studio import workshop

    data = root / "data"
    assert room.DATA_DIR != data
    source = root / "example.json"
    source.write_text(json.dumps(home_rooms.example_layout()))
    home_rooms.export_home(source, data)
    (data / "brain_config.json").write_text('{"enabled":false}')
    (data / "integrations.json").write_text("{}")
    ui = """
    root.size = Vector2i(1440,900)
    var actor = main.character
    var start = actor.global_position
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    main.play_dock.choose(6)
    main._desktop_action(4)
    var browser = main.workshop_panel.browser
    assert(browser.visible and browser._f.role=="desk")
    browser.open("fixture_storage_box")
    assert(browser._switch.visible)
    browser._draft.text = "mint"
    browser._submit()
    assert(browser._remove.visible and browser._results.text.contains("mint"))
    browser._withdraw()
    assert(browser._switch.visible)
    browser._draft.text="mint"
    browser._submit()
    var ledger=main.objects
    var cabinet=ledger.fixtures().fixture_storage_box
    var old={"uid":cabinet.uid,"op":"craft","name":"private","kind":"书签","rev":ledger._state.rev-1}
    assert(ledger.test_order(cabinet.room_id,cabinet.item_id,old,"check","inspect_low").is_empty())
    old.rev+=1
    var simulated=ledger.test_order(cabinet.room_id,cabinet.item_id,old,"check","inspect_low")
    assert(simulated.objects.size()==2)
    var id=simulated.objects.keys().back()
    assert(ledger._change(simulated,cabinet,{"op":"put","slot":3,"object_id":id}))
    assert(not ledger._change(simulated,cabinet,{"op":"resize","slots":2}))
    var again=ledger.get_script().new()
    again.setup(main)
    assert(again.visible_items().size()==1 and again.visible_items()[0].name=="mint")
    again._state=simulated
    assert(again.visible_items().size()==1)
    again._state.used.check=true
    assert(again.test_order(cabinet.room_id,cabinet.item_id,old,"check","inspect_low").is_empty())
    var folders={}
    var study=ledger.Study
    assert(study.change(folders,"archive",{"op":"file","folder":"a","title":"tool","note":"secret","next":"private"}))
    for n in 2:
        assert(study.change(folders,"desk",{"op":"publish","folder":"a","title":"tool","query":{"mode":"find"}}))
    assert(study.feedback(folders,"a.2","second"))
    assert(study.change(folders,"desk",{"op":"retire","folder":"a","version":"a.1"}))
    assert(not study.feedback(folders,"a.1","late"))
    assert(folders.a.releases[0].feedback.is_empty() and folders.a.releases[1].feedback==["second"])
    assert(not JSON.stringify(study.public_versions(folders)).contains("secret"))
    main.workshop_panel.dismiss()
    main._desktop_action(3)
    var panel = main.workshop_panel
    assert(panel.visible and panel.capture_blocked)
    assert(main.http_bridge._handle_capture_preview({}).get("error")=="private_overlay")
    panel._room_turn(1)
    panel.view_requested.emit(panel._room)
    assert(not main.camera_follow_character and not panel.visible)
    main._toggle_workshop()
    main._set_public_view(true)
    assert(not panel.visible and main._wallpaper_active)
    main._set_public_view(false)
    assert(main.autonomy.active_decision_id.is_empty() and actor.global_position==start)
    assert(not actor._is_walking and main.autonomy._pending_owner_event.is_empty())
"""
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
            assert "workshop" in payload and "plan_id" in prompt
            visible.update(payload.get("facilities", {}))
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

    with server(root, env, room):

        def work(op, ok=True, **fields):
            rec = choose(action="workshop", op=op, **fields)
            print(op, rec.get("execution_status"), rec.get("outcome", {}).get("error"), flush=True)
            assert rec["ok"] is ok, str(rec)[:1500]
            return rec["outcome"]

        design = dict(design_id="stool", name="Stool", code="box(1,0,1,8,5,8,'#ffaa32')")
        work("make", False, **design)
        completed(
            choose(
                action="daily_activity",
                room_id="workshop",
                item_id="tool_wall",
                interaction_mode="inspect_low",
            ),
            "inspect_low",
        )
        state = http("GET", "/state")
        assert state["active_room_id"] == "workshop"
        work("make", **design)
        work("make", False, **design)
        work("read", design_id="stool")
        assert workshop.context(data)["read"]["code"] == design["code"]
        for rid in ("library", "workshop", "main_room"):
            old, _, path = workshop.target(data, rid)
            work("survey", room_id=rid)
            edit = dict(design_id="stool", item_id="chair", grid=[0, 0], rotation=90)
            fields = dict(room_id=rid, room_name="Reading nook", edits=[edit])
            token = work("preview", **fields)["plan_id"]
            work("apply", False, plan_id="stale")
            assert old == json.loads(path.read_text())
            receipt = work("apply", plan_id=token)
            assert receipt["verified"]
            new = json.loads(path.read_text())
            assert new["items"][-1]["workshop_design"] == "stool" and new["room_name"] == "Reading nook"
            assert workshop.context(data)["undo_id"] == receipt["undo_id"]
            assert work("undo", undo_id=receipt["undo_id"])["verified"]
            assert old == json.loads(path.read_text())
            assert http("GET", "/state")["character_grid"] == state["character_grid"]
        fields = dict(room_id="studio", edits=[edit])
        token = work("preview", **fields)["plan_id"]
        completed(
            choose(
                action="daily_activity", room_id="studio", item_id="easel", interaction_mode="paint_inspect"
            ),
            "paint_inspect",
        )
        grid = http("GET", "/state")["character_grid"]
        receipt = work("apply", plan_id=token)
        assert receipt["verified"] and http("GET", "/state")["character_grid"] == grid
        assert not work("make", False, design_id="second", code=design["code"])["ok"]
        pack = work("preview", room_id="studio", edits=[dict(item_id="chair", pack=True)])
        assert work("apply", plan_id=pack["plan_id"])["verified"]
        assert not any(i["id"] == "chair" for i in http("GET", "/state")["room_layout"]["items"])
        assert workshop.design(data, "stool")["code"] == design["code"]

        def use(role, op, pose="inspect_low", **fields):
            f = next(f for f in visible["fixtures"] if f["role"] == role)
            result = choose(
                action="daily_activity",
                room_id=f["room_id"],
                item_id=f["item_id"],
                facility=dict(uid=f["uid"], op=op, **fields),
            )
            completed(result, pose)
            print("Verified", op, flush=True)

        # Move the physical computer away from its original room. Only the new location may publish.
        completed(
            choose(
                action="daily_activity",
                room_id="workshop",
                item_id="tool_wall",
                interaction_mode="inspect_low",
            ),
            "inspect_low",
        )
        computer = next(f for f in visible["fixtures"] if f["role"] == "desk")

        def install(rid, edit):
            token = work("preview", room_id=rid, edits=[edit])["plan_id"]
            assert work("apply", plan_id=token)["verified"]

        install("study", dict(item_id=computer["item_id"], pack=True, relocate=True))
        dest = workshop.target(data, "bedroom")[0]
        move = dict(item_id=computer["item_id"], piece_id=computer["uid"])
        for cell in workshop.survey(dest)["free"]:
            try:
                test = workshop.build(data, dest, dict(edits=[dict(move, grid=cell)]))
                workshop.check_cells(test)
            except ValueError:
                continue
            install("bedroom", dict(move, grid=cell))
            break
        else:
            raise AssertionError("desk did not fit")
        assert computer["uid"] not in workshop.packed(data)
        assert not choose(
            action="daily_activity",
            room_id="study",
            item_id=computer["item_id"],
            facility={"uid": computer["uid"], "op": "file"},
        )["ok"]
        assert next(f["room_id"] for f in visible["fixtures"] if f["role"] == "desk") == "bedroom"
        oid = next(iter(visible["objects"]))
        use("cabinet", "take", object_id=oid)
        log = max((data / ".home_life").glob("*.jsonl"))
        event = json.loads(log.read_text().splitlines()[-1])
        assert event["facility_op"] == "take" and event["public_kind"] == visible["objects"][oid]["kind"]
        use("display", "show", object_id=oid, slot=1, share=True)
        use("seat", "sit")
        use(
            "desk", "file", "computer_type", folder="inventory", title="Finder", note="private", next="test"
        )
        use(
            "desk",
            "preview",
            "computer_observe",
            folder="inventory",
            title="Finder",
            query={"mode": "find"},
        )
        use("desk", "publish", "computer_type", folder="inventory", title="Finder", query={"mode": "find"})
        assert "mint" in visible["last"]["preview"] and not visible["folders"]["inventory"]["releases"]
        use("desk", "review", "computer_observe", folder="inventory", version="inventory.1")
        assert http("GET", "/state")["active_room_id"] == "bedroom"
        assert visible["folders"]["inventory"]["releases"][0]["shared"]
        assert not visible["objects"][oid]["offered"]
        assert "facilities" not in http("GET", "/state")
        if Path("/usr/bin/sandbox-exec").exists():
            probe = dict(action="code_workspace", path="shared.py", run_argv=["python3", "shared.py"])
            code = "import os, json\ns=json.loads(os.environ['KQS_SHARED_ITEMS'])\nassert len(s)==1 and s[0]['name']=='mint'\n"
            assert choose(**probe, read_shared_items=True, content=code)["ok"]
            assert choose(**probe, content="import os\nassert 'KQS_SHARED_ITEMS' not in os.environ\n")["ok"]
            print("SHARED_SNAPSHOT_OK")
        print("WORKSHOP_OK bench, reuse, stale token, neighbor, active, undo, privacy, no relocation")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
