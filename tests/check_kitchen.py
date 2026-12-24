"""Disposable nine-room kitchen. All decisions and groceries here are synthetic."""
import datetime as dt
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

from check_home_travel import HARNESS
from check_room_roundtrip import ROOT, server

sys.path.insert(0, str(ROOT / "brain"))
import autonomous_studio
import home_rooms
import room_sandbox as room
from studio import kitchen, need_body, needs


def check(root):
    for folder in ("scenes", "scripts", "shaders"):
        shutil.copytree(ROOT / folder, root / folder)
    for name in ("project.godot", "icon.svg"):
        shutil.copyfile(ROOT / name, root / name)
    (root / "home").mkdir()
    data = root / "data"
    source = root / "example.json"
    source.write_text(json.dumps(home_rooms.example_layout()))
    home_rooms.export_home(source, data)
    (data / "brain_config.json").write_text('{"enabled":false}')
    (data / "integrations.json").write_text("{}")
    (data/"needs_policy.json").write_text('{"enabled":true,"mode":"living"}')
    # Test only. Use a fixed roll in this private copy to exercise the meal path every run.
    script = root / "scripts/integrations/kitchen.gd"
    original = script.read_text()
    assert 'rng.randi_range(1, 100)' in original
    script.write_text(original.replace('rng.randi_range(1, 100)', '25'))
    ui = """
    var panel = main.kitchen_panel
    main._toggle_kitchen()
    assert(panel.visible and panel.capture_blocked)
    main._on_kitchen_order({"op":"supply","items":{"番茄":2}})
    main._on_kitchen_order({"op":"suggest","ingredients":["草莓","辣椒"],"method":"拌"})
    main._on_kitchen_order({"op":"meal"})
    assert(main.autonomy.active_decision_id.is_empty() and not main.character._is_walking)
    assert(main.http_bridge._handle_capture_preview({}).get("error") == "private_overlay")
    main._set_public_view(true)
    assert(not panel.visible)
    main._set_public_view(false)
    var ledger = main.autonomy.kitchen.ledger
    main._inspected_room = main.room_builder.active_room_id
    var item = main.room_builder.current_layout.items[0].id
    main._on_invite_to_item(item)
    assert(ledger.visit().item_id == item and not main.character._is_walking)
    main._on_invite_to_item(item)
    assert(ledger.visit().is_empty())
    main._on_invite_to_item(item)
    var expired = ledger._state.duplicate(true)
    expired.visit.until = 1
    assert(ledger._commit(expired))
    main._on_invite_to_item(item)
    assert(ledger.visit().is_empty() and not main.character._is_walking)
    main._toggle_kitchen()
    main._on_kitchen_order({"op":"dining", "action":"invite", "text":"GUEST_ONLY", "rev":ledger.snapshot().dining.rev})
    main._on_kitchen_order({"op":"dining", "action":"sit", "rev":ledger.snapshot().dining.rev})
    assert(ledger.snapshot().dining.guest_seated and main.autonomy.active_decision_id.is_empty())
"""
    (root / "bridge_test.gd").write_text(HARNESS.replace("    main.http_bridge.bind_port", ui + "    main.http_bridge.bind_port"))
    env = {"PATH": os.environ["PATH"], "HOME": str(root / "home"), "LANG": "en_US.UTF-8",
           "KQS_ROOM_URL": "http://127.0.0.1:1"}
    proc = subprocess.run(["godot", "--headless", "--editor", "--import"], cwd=root, env=env,
                          capture_output=True, text=True, timeout=60)
    if proc.returncode or "ERROR:" in proc.stdout + proc.stderr:
        raise RuntimeError(proc.stdout + proc.stderr)

    def http(method, path, body=None):
        assert room.BRIDGE_URL.startswith("http://127.0.0.1:") and not room.BRIDGE_URL.endswith(":17890")
        result=room._http_get(path) if method == "GET" else room._http_post(path, body)
        if method=="GET" and path=="/state":
            # Headless intentionally disables natural life. Simulate only that
            # UI flag in this client of the disposable loopback server.
            assert result["home_live"] is False and data!=room.DATA_DIR
            result=dict(result,home_live=True)
        return result

    def current():
        live = http("GET", "/state")
        assert "preferences" not in live and "kitchen_key" not in live and live.get("kitchen_available")
        auth, view = kitchen.prepare(data, live, http)
        assert auth and view["available"]
        return view

    def choose(plan):
        def synthetic(prompt, payload):
            assert "kitchen" in payload and "kitchen_feedback" in prompt
            assert "kitchen_key" not in json.dumps(payload)
            assert len(payload["life_needs"]["levels"])==5
            return dict(plan)
        return autonomous_studio.step(data_dir=data, workspace_root=root / "workspace",
                apply_to_room=True, trigger="scheduled_heartbeat", llm_callable=synthetic, http_callable=http)

    def use(item, op, **args):
        plan = dict(action="daily_activity", room_id="kitchen", item_id=item, cooking=dict(op=op, **args))
        record = choose(plan)
        assert record["ok"], record
        assert record["outcome"]["room_receipt"]["meal_managed"]
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            fact = http("GET", "/state")["last_execution_fact"]
            if fact.get("decision_id") == record["decision_id"] and fact.get("status") in ("partial", "completed"):
                assert fact["status"] == "completed" and fact["contact"] and fact["reached_target"], fact
                if op in ("cook","resume"):
                    trials=json.loads((data/".kitchen/state.json").read_text())["trials"]
                    entries=[json.loads(line) for p in (data/".home_life").glob("20*.jsonl")
                             for line in p.read_text().splitlines()]
                    matches=[e for e in entries if e.get("decision_id")==record["decision_id"]]
                    assert len(matches)==1 and matches[0]["trial_id"]==trials[-1]["trial_id"]
                return record
            time.sleep(0.1)
        raise AssertionError((item, op, fact))

    with server(root, env, room):
        view = current()
        assert view["stock"]["番茄"] == 4 and view["xp"] == 0 and len(view["stored"]) == 1
        assert view["suggestion"]["method"] == "拌" and not view["plates"]
        live = http("GET", "/state")
        assert "GUEST_ONLY" not in json.dumps(live)
        inv = view["dining"]["invite"]
        assert inv["author"] == "guest" and inv["note"] == "GUEST_ONLY"
        assert choose(dict(action="keep_current", dining={"action":"accept", "id":inv["id"]}))["ok"]
        table = current()["dining"]
        assert table["invite"]["status"] == "accepted" and not table["resident_seated"] and not table["shared"]
        # A side field cannot manufacture arrival, act for the guest, or use an old reply.
        for bad in ({"action":"sit"}, {"action":"note","author":"guest","text":"IMPOSTOR"},
                    {"action":"note","rev":view["dining"]["rev"],"text":"STALE_NOTE"}):
            assert choose(dict(action="keep_current", dining=bad))["ok"]
            assert current()["dining"] == table
        assert not http("POST", "/kitchen", {"op":"context","room_pid":live["room_pid"]})["ok"]
        assert not choose(dict(action="daily_activity", room_id="kitchen", item_id="stove"))["ok"]
        assert not choose(dict(action="daily_activity", room_id="kitchen", item_id="stove",
                               cooking=dict(op="cook", ingredients=["missing"], method="炒")))["ok"]
        assert http("GET", "/state")["active_room_id"] == "main_room"
        use("fridge", "take", ingredients=["番茄","鸡蛋"], servings=2)
        assert current()["stock"]["番茄"] == 2
        use("kitchen_sink", "wash")
        assert current()["prep"]["stage"] == "已清洗"
        assert "lots" not in current()["prep"]
        use("stove", "cook", method="炒")
        view = current()
        assert view["xp"] == 14 and len(view["plates"]) == 2, view
        assert all("ingredient_lots" not in p for p in view["plates"])
        assert view["stock"]["番茄"] == 2 and not view["feedback_candidates"]
        use("dining_table", "sit")
        seated = current()
        assert seated["dining"]["shared"] and not seated["dining"]["meal"]
        assert seated["plates"] == view["plates"] and not seated["feedback_candidates"]
        dish = view["plates"][0]["id"]
        record = use("dining_table", "eat", plate_id=dish, halves=1)
        path=data/".needs/living.json"
        before=json.loads(path.read_text())
        assert record["decision_id"] in before["pending"] and before["values"]["satiety"]<=85
        assert choose(dict(action="keep_current"))["ok"]
        after=json.loads(path.read_text())
        assert 99 < after["values"]["satiety"] <= 100 and record["decision_id"] not in after["pending"]
        assert "life_needs" not in http("GET", "/state")
        assert after["recent"]["eat"]["portion"] == 20 and 14 < after["recent"]["eat"]["gain"] < 16
        print("LIVING_MEAL_OK")
        account = needs._blank(True)
        account.update(enabled=["satiety"], values={"satiety": 30})
        need_body.remember_use(account, record)
        for _ in range(2):
            need_body.settle(account, data, dt.datetime.now())
        assert account["values"]["satiety"] == 50, account
        assert current()["plates"][0]["halves"] == 1
        use("fridge", "store", id=dish)
        assert len(current()["plates"]) == 1
        assert current()["dining"]["last"]["meal"] is False
        use("fridge", "serve", id=dish)
        assert len(current()["plates"]) == 2
        feedback = {"id":dish,"rating":"喜欢","note":"PRIVATE_NOTE","save_as":"试验配方","share":False}
        assert choose(dict(action="keep_current", kitchen_feedback=feedback))["ok"]
        v = current()
        assert not v["recipes"] and v["saved_recipes"][-1]["name"] == "试验配方"
        other = v["plates"][0]["id"]
        assert other != dish
        assert choose(dict(action="keep_current", dining={"action":"offer", "id":other, "text":"SIGNED_NOTE"}))["ok"]
        assert current()["dining"]["offer"]["id"] == other
        assert "SIGNED_NOTE" not in json.dumps(http("GET", "/state"))
        key = (data/".kitchen/session").read_text()
        for log in (data/"studio_history.jsonl", data/"decision_trace.jsonl"):
            assert all(s not in log.read_text() for s in (key, "PRIVATE_NOTE", "SIGNED_NOTE", "GUEST_ONLY"))
        assert not (data/".needs/state.json").exists()
    returning = """
    var ledger = main.autonomy.kitchen.ledger
    var d = ledger.snapshot().dining
    assert(not d.guest_seated and not d.resident_seated and not d.meal)
    assert(d.offer.note == "SIGNED_NOTE")
    main._toggle_kitchen()
    main._on_kitchen_order({"op":"dining", "action":"take", "id":d.offer.id, "rev":d.rev})
    main._on_kitchen_order({"op":"dining", "action":"sit", "rev":ledger.snapshot().dining.rev})
    call_deferred("_taste_at_table", main)
"""
    tasting = """
func _taste_at_table(main) -> void:
    var ledger = main.autonomy.kitchen.ledger
    while not ledger.snapshot().dining.shared:
        await process_frame
    var d = ledger.snapshot().dining
    var request = {"op":"dining", "action":"bite", "id":d.plate.id, "rev":d.rev}
    main._on_kitchen_order(request)
    main._on_kitchen_order(request)
    d = ledger.snapshot().dining
    assert(d.plate.halves == 1 and not d.meal)
    main._on_kitchen_order({"op":"dining", "action":"card", "id":d.plate.id, "text":"GUEST_CARD", "rev":d.rev})
    main._on_kitchen_order({"op":"dining", "action":"pack", "id":d.plate.id, "rev":ledger.snapshot().dining.rev})
    while not ledger.snapshot().dining.meal:
        await process_frame
    main.kitchen_panel.dismiss()
"""
    marker = "    main.http_bridge.bind_port"
    (root / "bridge_test.gd").write_text(HARNESS.replace(marker, returning + marker) + tasting)
    with server(root, env, room):
        v = current()
        assert (data/".kitchen/session").read_text() != key
        assert v["xp"] == 14 and v["plates"][-1]["halves"] == 1 and v["stock"]["番茄"] == 2
        assert v["saved_recipes"] and v["feedback_candidates"]
        assert v["dining"]["plate"]["id"] == other and len(v["plates"]) == 1
        use("dining_table", "eat", id=dish)
        deadline = time.monotonic() + 3
        v = current()
        while v["dining"]["guest_seated"] and time.monotonic() < deadline:
            time.sleep(0.05)
            v = current()
        d = v["dining"]
        assert d["last"]["meal"] and not d["guest_seated"] and not d["shared"], d
        assert d["plate"]["packed"] and d["plate"]["halves"] == 1 and not v["plates"] and v["xp"] == 14
        assert [(m["author"], m["text"]) for m in d["messages"]] == [("resident","SIGNED_NOTE"), ("guest","GUEST_CARD")]
        assert not (data/".needs/state.json").exists()
        print("DINING_OK invite, sit without eating, offer, restart, take, replay, card, pack and shared meal")
        if Path("/usr/bin/sandbox-exec").exists():
            stock_probe = ("import json, os\ns = json.loads(os.environ['KQS_KITCHEN_STOCK'])\n"
                           "assert len(s) == 12 and s['番茄'] == 2 and 'preferences' not in s\n"
                           "s['番茄'] = 0\n")
            probe = dict(action="code_workspace", path="pantry.py", run_argv=["python3", "pantry.py"])
            first = choose(dict(probe, read_kitchen_stock=True, content=stock_probe))
            assert first["ok"] and current()["stock"]["番茄"] == 2, first
            second = choose(dict(probe, content="import os\nassert 'KQS_KITCHEN_STOCK' not in os.environ\n"))
            assert second["ok"], second
            print("KITCHEN_STOCK_OK one-run read only")
        print("KITCHEN_OK supply, suggestion, UI privacy, trip, prep, cook, half meal, leftovers, private feedback and restart")
    # A guest answers only the requests released by the synthetic resident.
    helping = """
func _guest(main) -> void:
    main._toggle_kitchen()
    main.kitchen_panel._select_tab(4)
    var ledger = main.autonomy.kitchen.ledger
    for kind in ["deliver","wash","plate"]:
        while ledger.snapshot().collab.request.get("kind") != kind:
            await process_frame
        var c = ledger.snapshot().collab
        var order = {"op":"prep","action":"help","id":c.request.id,"rev":c.rev}
        if kind == "wash":
            order.value = "米饭"
        if kind == "plate":
            order.value = "双拼"
        main._on_kitchen_order(order)
        main._on_kitchen_order(order)
        if kind == "wash":
            assert(ledger.snapshot().prep.washed == ["米饭"])
            main._on_kitchen_order({"op":"prep","action":"decline","id":order.id,"rev":ledger.snapshot().collab.rev})
    main.kitchen_panel.dismiss()
"""
    (root / "bridge_test.gd").write_text(HARNESS + '    call_deferred("_guest",main)\n' + helping)
    with server(root, env, room):
        v = current()
        d = v["dining"]
        assert not d["guest_seated"] and not d["resident_seated"] and d["last"]["meal"]
        assert d["plate"]["id"] == other and d["plate"]["halves"] == 1 and d["plate"]["packed"]
        assert d["messages"][-1]["text"] == "GUEST_CARD" and not v["plates"]
        assert not v["recipes"] and "GUEST_CARD" not in json.dumps(http("GET", "/state"))
        print("DINING_REOPEN_OK original half plate and signed card")

        def invite(kind, **fields):
            prev = current()["collab"]["rev"]
            plan = dict(action="keep_current", prep_help=dict(action="ask", kind=kind, note="PRIVATE_PREP", **fields))
            assert choose(plan)["ok"]
            deadline = time.monotonic() + 4
            while time.monotonic() < deadline:
                v = current()
                if v["collab"]["rev"] > prev and not v["collab"]["request"]:
                    assert v["collab"]["last"]["kind"] == kind
                    return v
                time.sleep(0.08)
            raise AssertionError((kind, v["collab"]))

        v = invite("deliver", ingredients=["米饭","草莓","辣椒"], servings=2)
        assert v["prep"]["delivered"] and v["stock"]["草莓"] == 0
        assert invite("wash")["prep"]["washed"] == ["米饭"]
        use("kitchen_sink", "wash")
        assert current()["prep"]["stage"] == "已清洗"
        use("stove", "split", side="草莓")
        assert current()["prep"]["side"] == "草莓"
        use("stove", "cook", method="拌")
        v = current()
        first, second = v["plates"]
        assert first["side"] == "草莓" and first["ingredients"] == ["米饭","辣椒"]
        trial = v["trials"][-1]["trial_id"]
        assert choose(dict(action="keep_current",kitchen_feedback={"trial_id":trial,"note":"PRIVATE_TRIAL"}))["ok"]
        use("dining_table", "arrange", id=second["id"], style="花环")
        assert current()["plates"][1]["style"] == "花环"
        v = invite("plate", dish=first["id"], options=["双拼"])
        assert v["plates"][0]["style"] == "双拼" and v["plates"][1]["style"] == "花环"
        assert v["xp"] == 28 and not v["dining"]["resident_seated"]
        assert v["trials"][-1]["note"] == "PRIVATE_TRIAL"
        use("dining_table", "eat", id=second["id"], halves=1)
        parent = v["recipe_index"][0]["recipe_id"]
        save = dict(id=second["id"], save_as="第二版", parent_id=parent, share=True)
        assert choose(dict(action="keep_current", kitchen_feedback=save))["ok"]
        published = current()["recipes"]
        assert len(published) == 1 and "parent_id" not in published[0]
        assert published[0]["style"] == "花环" and published[0]["side"] == "草莓"
        assert choose(dict(action="keep_current", kitchen_feedback=dict(recipe_id=parent,share=True)))["ok"]
        assert current()["recipes"][1]["parent_id"] == parent
        assert choose(dict(action="keep_current", kitchen_feedback=dict(recipe_id=parent,share=False)))["ok"]
        assert current()["recipes"] == published
        for output in [json.dumps(http("GET","/state")), json.dumps(published),
                       (data/"studio_history.jsonl").read_text(), (data/"decision_trace.jsonl").read_text()]:
            assert all(k not in output for k in ("PRIVATE_TRIAL","PRIVATE_PREP","PRIVATE_NOTE"))
        print("COOK_TOGETHER_OK handoff, partial wash, split, toss, arrange, private trials and revisions")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Checks require assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
