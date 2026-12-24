"""Local-only mouse, keyboard and readback. Synthetic house, no model."""
from pathlib import Path
import shutil
import subprocess
import tempfile
from facility_home import setup
from check_room_roundtrip import ROOT

STEPS = """
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    var a=main.character
    var room=main.room_builder
    var desk=main.spot.furniture
    var fixture={}
    for cfg in main._house.neighbors.layouts.study.items:
        if cfg.type=="computer":fixture=cfg
    var before=main.autonomy.active_decision_id
    var samples=[]
    var poses=["computer_mouse","computer_type","computer_observe"]
    var captions=["移动鼠标","敲几下键盘","看屏幕"]
    var old_screen
    main.spot.by_fixture("study",fixture)
    for j in 2000:
        await process_frame
        if not main.spot.moving():break
    assert(desk.active() and room.active_room_id=="study")
    Engine.time_scale=1.0
    var kb=room.get_item_interaction_point(fixture.id,"keyboard")
    for j in 900:
        await process_frame
        if not desk.active():break
        var t=a._anim_time-a._counter_started
        var step=poses.find(a._current_pose)
        assert(step>=0 and desk.caption(a)==["code",captions[step]])
        assert(a.tool_step.is_empty() and a.facility_op.is_empty())
        if t<[1.1,3.6,5.8][step] or step in samples:continue
        samples.append(step)
        var display=a.desk_feedback.layer
        assert(is_instance_valid(display) and display.visible)
        assert(display.get_parent()==room._item_nodes[fixture.id].get_node("MeshPivot"))
        assert(display.multimesh.visible_instance_count>=10)
        if step==0:old_screen=display
        assert(old_screen==display)
        if step<2:
            var point=kb if step==1 else room.get_item_interaction_point(fixture.id,"mouse")
            assert(a.desk_contact and point.position.distance_to(a.tool_targets[a.mouse_hand if step==0 else 1])<.25)
            if step==1:assert(kb.position.distance_to(a.tool_targets[0])<.25)
        if step==2:assert(not a.desk_contact)
        print("DESK ",a._current_pose," ",desk.caption(a)[1]," ",display.multimesh.visible_instance_count)
        # CAPTURE
    assert(samples==[0,1,2] and not desk.active() and a._current_pose=="idle")
    await process_frame
    assert(not is_instance_valid(old_screen))
    main.fixture_bubble.close()
    main.spot.by_fixture("study",fixture)
    assert(desk.active())
    for j in 500:
        await process_frame
        if a._current_pose=="computer_type":break
    assert(a._current_pose=="computer_type")
    old_screen=a.desk_feedback.layer
    main.spot.furniture.finish(main)
    await process_frame
    assert(not is_instance_valid(old_screen) and a._current_pose=="idle")
    assert(main.autonomy.active_decision_id==before and main.autonomy.last_execution_fact.is_empty())
    print("DESK_OK")
    quit()
"""


def check(root, capture=""):
    data, env, *_ = setup(root, "", "")
    bridge = root/"scripts/integrations/room_http_bridge.gd"
    bridge.write_text(bridge.read_text().replace("bind_port: int = 17890", "bind_port: int = 0"))
    shutil.copytree(ROOT/"brain", root/"brain", ignore=shutil.ignore_patterns("__pycache__"))
    path = root/"bridge_test.gd"
    path.write_text(path.read_text() + STEPS.replace("# CAPTURE", capture))
    opts = ["--position", "-3200,-3200", "--audio-driver", "Dummy"] if capture else ["--headless"]
    subprocess.run(["godot", *opts, "--max-fps", "90", "--script", "res://bridge_test.gd",
                    "--quit-after", "3600"], cwd=root, env=env, check=True, timeout=145)
    log = next((root/"home").rglob("godot.log")).read_text()
    assert "ERROR:" not in log and "DESK_OK" in log
    assert not (data/"life_journal.jsonl").exists()


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
