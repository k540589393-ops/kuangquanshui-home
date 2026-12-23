"""Exercise the real rig without a model, resident data, or a listening port."""
import argparse
import json
import subprocess
import tempfile
from pathlib import Path
from facility_home import setup

PROBE = """
    var a=main.character
    var bed=preload("res://scripts/voxel/quiet_corner.gd")
    var bubble=preload("res://scripts/ui/bubble_content.gd")
    var life=main.autonomy
    assert(life.active_decision_id=="rest-test" and not life.get_active_decision_summary().locked)
    assert(a.quiet_rest and a._current_pose=="idle")
    var seconds = int(OS.get_cmdline_user_args()[0])
    if seconds > 0:
        Engine.time_scale=1.
        Engine.max_fps=8
        var original=a.global_position
        var start=Time.get_ticks_msec()
        var frames=0
        var peak=0
        while Time.get_ticks_msec()-start < seconds*1000:
            await process_frame
            frames+=1
            peak=maxi(peak,get_node_count())
            if (not life._rest_is_visible() or a.global_position!=original or life.active_decision_id!="rest-test"
                    or life.need_clock().rest_s!=0. or main.data_bridge._scheduled or main.http_bridge._server.is_listening()
                    or not life._active_event_id.is_empty() or a._is_walking):
                print("Unexpected activity in isolated rest after frames ", frames)
                quit(1)
                return
        print("HOLD_OK ", frames, " frames, peak nodes ", peak, " last ", get_node_count())
        # Only the disposable schedule is released. Let the normal polling
        # interval and rig settle without creating a replacement decision.
        var gate=FileAccess.open("res://data/.sleep_schedule.json",FileAccess.WRITE)
        gate.store_string(JSON.stringify({"active":false,"set_by_decision_id":"rest-test"}))
        gate.close()
        var released=Time.get_ticks_msec()
        while Time.get_ticks_msec()-released < 4000:
            await process_frame
        assert(not a.quiet_rest and a.rest_weight==0. and not life._rest_is_visible())
        assert(life.need_clock().rest_s==0. and not a._is_walking and a.global_position==original)
        assert(life.active_decision_id=="rest-test" and life._active_event_id.is_empty())
        print("RELEASE_OK")
        quit()
        return
    a.set_process(false)
    a._process(.65)
    assert(a.rest_weight>.9 and life._rest_is_visible() and life.need_clock().rest_s==0.)
    var room=RoomBuilder.new()
    root.add_child(room)
    var wrapper=Node3D.new()
    room.add_child(wrapper)
    room._item_nodes.bed=wrapper
    room._item_configs.bed={"type":"bed","interact_cell":[2,1]}
    for turn in 4:
        var classic=turn%2==1
        var model=preload("res://scripts/voxel/voxel_furniture_library.gd")._build_bed({}) if classic else bed.bed({})
        wrapper.add_child(model)
        wrapper.rotation.y=turn*PI/2.
        var foot=Vector3(2.5,0,1.5)
        wrapper.position=foot-wrapper.basis*foot
        a.global_position=foot
        a.rotation.y=-PI/2.+turn*PI/2.
        if turn==2: a.set_appearance("sea","apron",{},{},{"hair":"bob156","blouse":"puff155","skirt":"wrap155","shoes":"navy","anklet":"foam154"})
        a.set_interaction_context(room,"bed","sleep")
        a.set_activity_pose("sleep","")
        assert(a.bed_motion.bound())
        for i in 140:
            a._process(.04)
            assert(a.global_position==foot)
            if i==10: assert(bubble.activity(a,life,"bed")[0]=="sofa")
            if i==70: assert(bubble.activity(a,life,"bed")[0]=="sleep")
        assert(bubble.activity(a,life,"bed").is_empty())
        var head=model.to_local(a._head_pivot.global_position)
        assert(head.x>1 and head.x<1.87 and head.z>.4 and head.z<1.13)
        assert(a.bed_motion.contact and a.bed_motion.duvet.visible and not a.can_greet() and life._rest_is_visible())
        a.frozen_motion=true
        var still=a._body_root.transform
        a._process(.5)
        assert(a._body_root.transform==still)
        a.frozen_motion=false
        a.bed_motion.waking=true
        for i in 39: a._process(.05)
        assert(a.bed_motion.rested and a.bed_motion.eyelids==0 and not a._is_walking)
        var path:Array[Vector3]=[foot+Vector3.RIGHT]
        a.walk_along_path(path)
        a._process(.05)
        assert(a.global_position==foot)
        for i in 16: a._process(.04)
        assert(not a.bed_motion.bound() and a._is_walking and not model.has_node("SleepQuilt"))
        a.clear_room_path()
        a.global_position=foot
        a.set_interaction_context(room,"bed","sleep")
        a.set_activity_pose("sleep","")
        a._process(.86)
        wrapper.position.x+=1
        a._process(.04)
        assert(a.bed_motion.invalid and not a.bed_motion.contact and not model.has_node("SleepQuilt"))
        a.clear_room_path()
        a.global_position=Vector3.ZERO
        a.set_activity_pose("sleep","")
        assert(not a.bed_motion.bound())
        a.clear_room_path()
        model.free()
    print("SLEEP_MOTION_OK")
    quit()
    return
"""


def check(root, seconds=0):
    data,env,*_=setup(root,PROBE,"sleep")
    record=dict(decision_id="rest-test", status="holding_current", source="autonomous_studio",
                activity_name="休息", current_item_id="lounge_sofa", target_item_id="lounge_sofa",
                lock_until=12, silent_until=0)
    (data/"active_decision_state.json").write_text(json.dumps(record))
    (data/".sleep_schedule.json").write_text(json.dumps(dict(active=True,set_by_decision_id="rest-test")))
    if seconds:
        card = root / "scripts/ui/work_showcase.gd"
        card.write_text(card.read_text().replace("if _attempts < 2 and", "if false and"))
    run=subprocess.run(["godot","--headless","--script","bridge_test.gd",
                        "--quit-after",str(100+16*seconds),"--",str(seconds)],
                       cwd=root,env=env,timeout=seconds+40,capture_output=True,text=True)
    required = ["HOLD_OK", "RELEASE_OK"] if seconds else ["SLEEP_MOTION_OK"]
    assert run.returncode==0 and all(t in run.stdout for t in required) and "ERROR:" not in run.stderr+run.stdout, run.stdout+run.stderr
    assert json.loads((data/"active_decision_state.json").read_bytes())==record
    if seconds:
        print(run.stdout, flush=True)
        return
    print("SLEEP_MOTION_OK four rotations, quiet hold, wake, interrupt, old and new bedding")


if __name__=="__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--hold-seconds", type=int, default=0, help="Run the isolated hold and release soak instead")
    args = parser.parse_args()
    if args.hold_seconds < 0:
        parser.error("--hold-seconds cannot be negative")
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve(), args.hold_seconds)
