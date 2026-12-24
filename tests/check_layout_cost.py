"""Repeatable synthetic rebuild measurements, independent of the desktop process."""
from pathlib import Path
import subprocess
import tempfile
from check_cottage import prepare

PROBE = """extends SceneTree
func _initialize():
    call_deferred("run")

func run():
    var main=load("res://scenes/Main.tscn").instantiate()
    root.add_child(main)
    current_scene=main
    assert(not main.data_bridge._scheduled and not main.http_bridge._server.is_listening())
    main.autonomy.is_paused=true
    main.camera_follow_character=false
    var builder=main.room_builder
    var actor=main.character
    var local=builder.current_layout.duplicate(true)
    var other=main._house.neighbors.layouts.kitchen.duplicate(true)
    var moved=local.duplicate(true)
    for it in moved.items:
        if it.type not in ["sunny_cat","world_module","window"]:
            it.rotation=(int(it.get("rotation",0))+90)%360
            break
    assert(moved!=local)
    actor.set_appearance("clay","apron")
    var drift=preload("res://scripts/voxel/window_drift.gd").new()
    root.add_child(drift)
    drift.configure({"weather":"雨","season":"夏"},false)
    assert(drift.multimesh.instance_count==16)
    drift.configure({"weather":"晴","season":"冬"},false)
    assert(drift.multimesh==null and not drift.is_processing())
    drift.configure({"weather":"雪","season":"冬"},false)
    assert(drift.multimesh.instance_count==11 and drift.is_processing())
    drift.queue_free()
    for i in 10:await process_frame
    for scenario in ["hair","camera","same","cross"]:
        var times=[]
        var frames=[]
        var meshes=0
        var rigs=0
        var limbs=0
        var orphans=Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT)
        for i in 22:
            var old=builder._item_nodes.duplicate()
            var torso=actor._torso.get_node("Limb").get_instance_id()
            var skeleton=actor._left_leg.get_node("Limb/Joints").get_instance_id()
            var start=Time.get_ticks_usec()
            match scenario:
                "hair":actor.set_appearance("clay","apron",{},{},{"hair":"bob156"} if i%2==0 else {})
                "camera":
                    main._orbit_yaw+=.01
                    main._update_camera_transform()
                "same","cross":
                    var layout=local if i%2 else (other if scenario=="cross" else moved)
                    var preserved={}
                    if scenario=="same":
                        for it in layout.items:
                            if builder.get_item_config(it.id)==it:
                                preserved[it.id]=builder.get_item_state(it.id).duplicate(true)
                    builder.active_room_id=layout.room_id
                    builder.build_from_layout(layout,preserved)
            var cost=Time.get_ticks_usec()-start
            if i>=2:
                times.append(cost)
                for id in builder._item_nodes:
                    if builder._item_nodes[id]!=old.get(id):meshes+=1
                rigs+=int(skeleton!=actor._left_leg.get_node("Limb/Joints").get_instance_id())
                limbs+=int(torso!=actor._torso.get_node("Limb").get_instance_id())
            await process_frame
            if i>=2:frames.append(Time.get_ticks_usec()-start)
        assert(rigs==0 and limbs==0)
        if scenario=="same":assert(meshes==20)
        if scenario in ["hair","camera"]:assert(meshes==0)
        if scenario=="cross":assert(meshes>20)
        times.sort()
        frames.sort()
        var rss=[]
        OS.execute("/bin/ps",["-o","rss=","-p",str(OS.get_process_id())],rss)
        print("COST ",scenario," operation_us=",times[9],"/",times[18]," frame_us=",frames[9],"/",frames[18],
            " replacements=",meshes," rigs=",rigs," torso=",limbs," nodes=",get_node_count()," rss_kib=",str(rss[0]).strip_edges())
        assert(Performance.get_monitor(Performance.OBJECT_ORPHAN_NODE_COUNT)<=orphans)
    print("COST_OK")
    quit()
"""

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        root = Path(folder)
        env = prepare(root)
        (root/"cost.gd").write_text(PROBE)
        p = subprocess.run(["godot", "--headless", "--script", "res://cost.gd", "--quit-after", "180"],
                           cwd=root, env=env, capture_output=True, text=True, timeout=90)
        out = p.stdout + p.stderr
        print(out)
        assert not p.returncode and "COST_OK" in out and "ERROR:" not in out
