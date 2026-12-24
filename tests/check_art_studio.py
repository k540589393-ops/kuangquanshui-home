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
    var actor = main.character
    var start = actor.global_position
    var view = main._camera_pivot.position
    main._pan_view(Vector2.UP,0.05)
    var delta = main._camera_pivot.position-view
    assert(delta.length()>0.1 and delta.dot(-main._camera.global_basis.z)>0)
    main._pan_view(Vector2.DOWN,0.05)
    assert(main._camera_pivot.position.is_equal_approx(view))
    main._focus_zone(1)
    view = main._camera_pivot.position
    main.hud._chat_input.grab_focus()
    main._pan_view(Vector2.RIGHT,0.05)
    assert(main.camera_follow_character and main._camera_pivot.position == view)
    main.hud._chat_input.release_focus()
    main._pan_view(Vector2.RIGHT,0.05)
    assert(not main.camera_follow_character and main._camera_pivot.position != view)
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    if main.play_dock.visible: main.play_dock.choose(6)
    main._desktop_action(2)
    var panel = main.art_panel
    assert(panel.visible and panel.capture_blocked)
    var img = Image.create(64,32,false,Image.FORMAT_RGB8)
    img.fill(Color("#0011ee"))
    assert(img.save_png("res://owner.png")==OK)
    panel.import_reference("res://owner.png")
    assert(panel._grid[0][0] == "" and panel._grid[16][0] == "#0011EE",panel._grid)
    panel._topic.text = "PRIVATE_INSPIRATION"
    panel._pin()
    assert(main.art_studio.guest().topic == "PRIVATE_INSPIRATION")
    assert(main.art_studio.context() == {"available":true})
    assert(main.http_bridge._handle_capture_preview({}).get("error") == "private_overlay")
    var studio = main.art_studio
    assert(studio.request_context().state=="empty")
    var order = {"id":"","rev":0,"op":"ask","text":"想要一张海边参考图"}
    assert(studio.request_change(order,"a"))
    assert(not studio.request_change(order,"a"))
    var snapshot = studio.request_view()
    assert(not studio.answer(snapshot,"provided","",panel._grid))
    assert(studio.guest().topic=="PRIVATE_INSPIRATION")
    panel.dismiss()
    main._sync_desktop_toolbar()
    var side = main.life_sidebar
    assert(side._art_request.contains("她的请求"))
    var y = 63 if side._folded else side.size.y-72
    assert(side.activate(side.get_global_transform()*Vector2(110,y)))
    assert(panel.visible and panel._words.text.contains("海边") and not panel._supply.visible)
    panel._withdraw()
    assert(not panel._post.visible and panel._supply.visible)
    panel._answer("provided")
    panel.import_reference("res://owner.png")
    panel.import_reference("res://missing.png")
    assert(panel._grid.is_empty())
    assert(studio.request_view()==snapshot and studio.guest().is_empty())
    panel._later.pressed.emit()
    assert(studio.request_view().state=="later" and not studio.answer(snapshot,"declined"))
    panel.dismiss()
    var restored = load("res://scripts/integrations/art_studio.gd").new()
    restored.setup(main)
    assert(restored.ready and restored.request_view()==studio.request_view() and restored.request_notice().is_empty())
    main._toggle_art()
    assert(not panel._later.visible)
    snapshot = studio.request_view()
    assert(studio.request_change({"op":"withdraw","id":snapshot.id,"rev":snapshot.rev},"b"))
    panel.import_reference("res://owner.png")
    panel._answer("provided")
    panel._process(0.01)
    assert(panel._changed and not panel._supply.visible and panel._grid.is_empty())
    assert(studio.guest().is_empty() and studio.request_view().state=="withdrawn")
    assert(not restored.answer(snapshot,"declined"))
    panel.dismiss()
    order.id = snapshot.id
    order.rev = studio.request_view().rev
    assert(not studio.request_change(order,"c"))
    order.text = "想看看白云"
    assert(studio.request_change(order,"d"))
    main._toggle_art()
    panel._decline.pressed.emit()
    assert(studio.request_view().state=="declined")
    panel.dismiss()
    order.id = studio.request_view().id
    order.rev = studio.request_view().rev
    order.text = "想看看水面的倒影"
    var busy = FileAccess.open(studio.PRESENCE,FileAccess.WRITE)
    busy.store_string(JSON.stringify({"mode":"dnd"}))
    busy.close()
    assert(studio.request_change(order,"e") and studio.request_notice().is_empty())
    DirAccess.remove_absolute(ProjectSettings.globalize_path(studio.PRESENCE))
    snapshot = studio.request_view()
    assert(studio.request_change({"id":snapshot.id,"rev":snapshot.rev,"op":"edit","text":"想看看蓝色水面"},"f"))
    assert(studio.request_notice().is_empty() and not studio.answer(snapshot,"declined"))
    main._toggle_art()
    snapshot = studio.request_view()
    panel._topic.text = "PRIVATE_INSPIRATION"
    panel.import_reference("res://owner.png")
    panel._supply.pressed.emit()
    assert(studio.request_view().state=="provided" and studio.guest().request_id==snapshot.id)
    assert(not studio.answer(snapshot,"provided","",panel._grid) and not studio.save_card("other",[]))
    restored.setup(main)
    assert(restored.ready and restored.guest()==studio.guest())
    panel._withdraw()
    assert(studio.request_view().state=="removed" and studio.guest().is_empty())
    panel.dismiss()
    order.id = snapshot.id
    order.rev = studio.request_view().rev
    order.text = "想看看鱼塘"
    assert(studio.request_change(order,"g"))
    assert(studio.request_notice().route=="art_request")
    main._focus_zone(1)
    main.life_bubble._process(0.1)
    assert(main.life_bubble._target.get("route")=="art_request" and actor._reference_frame.visible)
    assert(main.life_bubble.capture_blocked)
    if main._wallpaper_active:
        assert(main.life_bubble.activate(main.life_bubble.get_global_rect().get_center(),true))
        assert(not panel.visible)
        main.desktop_mode.set_mode(1)
        main.life_bubble._process(0.1)
    assert(main.life_bubble.activate(main.life_bubble.get_global_rect().get_center()))
    assert(panel.visible and not actor._reference_frame.visible and studio.request_notice().is_empty())
    panel.dismiss()
    main.desktop_mode.set_mode(0)
    main._toggle_art()
    panel._topic.text = "PRIVATE_INSPIRATION"
    panel.import_reference("res://owner.png")
    panel._supply.pressed.emit()
    panel.view_requested.emit()
    assert(not panel.visible and not main.camera_follow_character and main._zone_anchor == "@pan")
    assert(main._cam_distance == 9.5 and actor.global_position == start)
    main._toggle_art()
    assert(panel._topic.text == "PRIVATE_INSPIRATION")
    main._set_public_view(true)
    assert(not panel.visible and main.art_studio.guest().is_empty() and main._wallpaper_active)
    assert(studio.request_view().is_empty() and panel._words.text.is_empty())
    main._set_public_view(false)
    assert(main.autonomy.active_decision_id.is_empty() and actor.global_position == start)
    assert(not actor._is_walking and main.autonomy._pending_owner_event.is_empty())
"""
    (root / "bridge_test.gd").write_text(HARNESS.replace("    main.http_bridge.bind_port", ui + "    main.http_bridge.bind_port"))
    (root / "home").mkdir()
    env = {"PATH":os.environ["PATH"],"HOME":str(root / "home"),"LANG":"en_US.UTF-8","KQS_ROOM_URL":"http://127.0.0.1:1"}
    result = subprocess.run(["godot","--headless","--editor","--import"],cwd=root,env=env,
                            capture_output=True,text=True,timeout=60)
    assert not result.returncode and "ERROR:" not in result.stdout+result.stderr, result.stdout+result.stderr

    def http(method, path, body=None):
        assert room.BRIDGE_URL.startswith("http://127.0.0.1:") and not room.BRIDGE_URL.endswith(":17890")
        return room._http_get(path) if method == "GET" else room._http_post(path, body)

    def choose(at_easel=False, **plan):
        def synthetic(prompt, payload):
            assert "owner.png" not in json.dumps(payload) and "kitchen_key" not in json.dumps(payload)
            assert "art_request" not in payload["kitchen"]
            assert payload["art_request"]["state"] in ("provided","closed")
            art = payload["art_studio"]
            if at_easel:
                assert art["topic"] == "PRIVATE_INSPIRATION" and art["preview"]["rows"][8][0] == "A" and art["preview"]["palette"]["A"] == "#0011EE"
            else:
                assert art == {"available": True}
            return dict(plan)
        return autonomous_studio.step(data_dir=data,workspace_root=root / "workspace",
                apply_to_room=True,trigger="scheduled_heartbeat",llm_callable=synthetic,http_callable=http)

    def completed(record, expected):
        assert record["ok"], record
        deadline = time.monotonic()+24
        while time.monotonic() < deadline:
            fact = http("GET","/state")["last_execution_fact"]
            if fact.get("decision_id")==record["decision_id"] and fact.get("status") in ("partial","completed"):
                assert fact["status"]=="completed" and fact["reached_target"] and fact["requested"]==expected, fact
                print("Completed",expected,flush=True)
                return
            time.sleep(0.12)
        raise AssertionError((record,fact))

    with server(root,env,room):
        import canvas_studio
        assert "owner.png" not in (data/".art_studio/inspiration.json").read_text()
        assert not choose(action="paint_canvas",room_id="studio",mode="new")["ok"]
        assert not (data/"works/canvases/active_canvas.json").exists()
        req_path = data/".art_studio/inspiration.json"
        before = json.loads(req_path.read_bytes())["request"]
        assert before["state"]=="provided"
        assert choose(action="keep_current")["ok"]
        assert json.loads(req_path.read_bytes())["request"]==before
        completed(choose(action="daily_activity",room_id="studio",item_id="easel",
                         interaction_mode="paint_inspect"),"paint_inspect")
        assert http("GET","/state")["active_room_id"]=="studio"
        ops = [dict(op="line",start=[0,0],end=[127,127],color="#EA8C22"),
               dict(op="rect",x=2,y=4,w=3,h=2,color="#1188AA"),dict(op="erase",x=2,y=4)]
        completed(choose(True,action="paint_canvas",mode="new",artwork_id="koi",title="Koi",operations=ops,
                         reinterpret=before["token"]),
                  "paint_strokes")
        original = data/"works/canvases/koi.json"
        saved = original.read_bytes()
        picture = json.loads(saved)
        assert picture["changed_topic"]["request_id"]==before["id"]
        assert picture["changed_topic"]["token"]==before["token"]
        assert picture["width"] == 128 and picture["pixels"][127][127]=="#EA8C22"
        # Synthetic decisions skip the production sync. Exercise the test server explicitly.
        synced = http("POST","/update_canvas",{"pixel_grid":picture["pixels"],"progress":1})
        assert synced.get("ok") and synced["custom_pixels"], synced
        easel = next(i for i in http("GET","/state")["room_layout"]["items"] if i["type"]=="easel")
        assert easel["pixel_grid"] == picture["pixels"]
        assert picture["pixels"][0][0]=="#EA8C22" and picture["pixels"][4][2]==""
        assert picture["pixels"][4][3]=="#1188AA" and len(picture["strokes"])==3
        assert not choose(True,action="paint_canvas",mode="new",artwork_id="koi",operations=ops)["ok"]
        assert not choose(True,action="paint_canvas",mode="new",artwork_id="invalid",
                          operations=[dict(op="dot",x=128,y=1,color="#123456")])["ok"]
        assert not (original.parent/"invalid.json").exists() and original.read_bytes()==saved
        assert canvas_studio.read_canvas("",data_dir=data)["artwork_id"]=="koi"
        completed(choose(True,action="paint_canvas",mode="complete",artwork_id="koi"),"paint_inspect")
        assert json.loads(original.read_bytes())["status"]=="completed"
        saved = original.read_bytes()
        completed(choose(True,action="paint_canvas",mode="new",width=192,height=80,
                         operations=[dict(ops[0],end=[191,79])]),"paint_strokes")
        wide = canvas_studio.read_canvas("",data_dir=data)
        assert wide["width"]==192 and wide["height"]==80 and wide["pixels"][79][191]=="#EA8C22"
        assert http("POST","/update_canvas",{"pixel_grid":wide["pixels"],"progress":1})["ok"]
        assert saved==original.read_bytes()
        assert canvas_studio.read_canvas("",data_dir=data)["artwork_id"]!="koi"
        assert choose(True,action="keep_current",art_request={"op":"close"})["ok"]
        after = json.loads(req_path.read_bytes())
        assert after["request"]["state"]=="closed" and after["card"]["request_id"]==before["id"]
        assert "art_request" not in http("GET","/state")
        assert "PRIVATE_" not in json.dumps(http("GET","/state"))
        for log in data.glob("*.jsonl"):
            assert "PRIVATE_" not in log.read_text(),log.name
        print("ART_OK camera, input focus, privacy, import, travel, brush, completion and no replacement")


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Enable assertions")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
