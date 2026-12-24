"""A sleeping fixture user must neither replay a shower nor lose the original hold."""
import json
from pathlib import Path
import subprocess
import tempfile
import time
from check_cottage import prepare

PROBE = """extends SceneTree
func _initialize():
    call_deferred("run")
func run():
    var m=load("res://scenes/Main.tscn").instantiate()
    root.add_child(m)
    current_scene=m
    m.autonomy.set_process(false)
    assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
    for i in 6: await process_frame
    var s=m.http_bridge._handle_get_state()
    assert(s.current_pose=="idle" and not s.walking and not s.activity_in_progress)
    assert(not m.character.bed_motion.bound())
    var valid=FileAccess.file_exists("res://matching")
    assert(m.character.quiet_rest==valid)
    if valid:
        assert(s.active_decision.status=="holding_current" and not s.active_decision.locked)
        assert(s.active_decision.decision_id=="in-place" and s.active_decision.restore_status=="restored_consistent")
        var life=m.autonomy
        var start=m.character.global_position
        life.recording_allowed=false
        life._scheduled_rest=false
        m.character.quiet_rest=false
        var room=m.room_builder
        room._item_configs.bed={"type":"bed","interact_cell":[0,0]}
        room._item_configs.spare={"type":"bed","interact_cell":[1,0]}
        m.pathfinder.astar.set_point_solid(Vector2i.ZERO,true)
        assert(not life.direct_to_item("bed"))
        for rid in ["bedroom",room.active_room_id]:
            life._restored_room=rid
            life._restore_status="pending_layout_sync"
            life.active_decision_status="in_transit"
            life.active_target_item_id="bed"
            life.restore_after_layout_ready()
            assert(life.active_decision_status=="interrupted" and not life._waiting_for_arrival)
            assert(life._restore_status==("unreachable" if rid==room.active_room_id else "room_changed"))
            assert(m.character.global_position==start and not m.character.bed_motion.bound())
            assert(life.active_target_item_id=="" and life.active_decision_id=="in-place")
    print("QUIET_OK")
    quit()
"""


def check(root):
    env=prepare(root)
    data=root/"data"
    world=json.loads((data/"world_index.json").read_text())
    rid="bathroom"
    layout=json.loads((data/world["rooms"][rid]["layout_file"]).read_text())
    item=next(i for i in layout["items"] if i["type"]=="shower")
    grid=item["interact_cell"]
    world.update(active_room_id=rid, character_pose=dict(room_id=rid,grid=grid,yaw_deg=0))
    (data/"world_index.json").write_text(json.dumps(world))
    (root/"view.gd").write_text(PROBE)
    for case in ("wrong_id","expired","other_hold","different_room","matching"):
        checkpoint=dict(decision_id="in-place",source="autonomous_studio",status="holding_current",
                        target_item_id=item["id"],current_item_id=item["id"],item_id=item["id"],
                        activity_name="",character_grid=grid,lock_until=time.time()-300,silent_until=0)
        schedule=dict(active=True,set_by_decision_id="other" if case=="wrong_id" else "in-place",
                      action="keep_current" if case=="other_hold" else "rest",
                      wake_at_ts=time.time()+(-50 if case=="expired" else 3600))
        if case=="different_room": checkpoint.update(room_id="studio",activity_name="休息")
        path=data/"active_decision_state.json"
        path.write_text(json.dumps(checkpoint))
        sleep=data/".sleep_schedule.json"
        sleep.write_text(json.dumps(schedule))
        before=(path.read_bytes(),sleep.read_bytes())
        if case=="matching": (root/"matching").touch()
        r=subprocess.run(["godot","--headless","--script","res://view.gd","--quit-after","50"],
                         cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=40)
        assert not r.returncode and "QUIET_OK" in r.stdout and "ERROR:" not in r.stdout,(case,r.stdout)
        if case=="matching": assert before==(path.read_bytes(),sleep.read_bytes())
        assert not (data/"life_journal.jsonl").exists()
    print("IN_PLACE_OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder).resolve())
