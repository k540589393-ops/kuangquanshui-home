"""Offline coverage of the operation registry, animation phases and interruptions."""
import ast
import json
import re
import subprocess
import tempfile
from pathlib import Path

from facility_home import setup
from check_room_roundtrip import ROOT


def registry():
    def getmap(src,name):
        return next(s.value for s in ast.parse((ROOT/src).read_text()).body if isinstance(s,ast.Assign) and s.targets[0].id==name)
    table=getmap('brain/studio/facilities.py','POSES')
    moves=[]
    for k,v in zip(table.keys,table.values):
        if k:moves.append((k.value,v.value))
        else:
            keys = v.args[0]
            if isinstance(keys, ast.Name):
                keys = getmap('brain/studio/facilities.py', keys.id)
            moves.extend((a,v.args[1].value) for a in ast.literal_eval(keys))
    assert len({o for o,p in moves})==len(moves)
    handlers=[k.value for k in getmap('brain/autonomous_studio.py','HANDLERS').keys]
    def gd(file,key):
        src=(ROOT/'scripts'/(file+'.gd')).read_text().split('const '+key+' := ',1)[1].split('\n}',1)[0]+'\n}'
        return ast.literal_eval(src.split('}',1)[0]+'}' if key=='TOOL_STEPS' else src)
    food=gd('integrations/kitchen','OPS')
    lounge=gd('integrations/lounge_room','MODES')
    act=gd('character/autonomy_controller','ACTIVITY_DEFS')
    tech=gd('character/voxel_character','TOOL_STEPS')

    groups = [handlers, list(act), [k+"."+v for k in food for v in food[k]],
              [row["kind"]+"."+(mode if mode=="water_sip" else row["op"]) for mode,row in lounge.items()], list(tech),
              [k for k, v in moves]]
    rows = re.findall(r"^- \[[ x]\] .*? · `(\w+(?:\.\w+)?)`",
                      (ROOT/"docs/动作覆盖清单.md").read_text(), re.M)
    assert sorted(rows) == sorted(sum(groups, []))
    assert list(map(len, groups)) == [32, 16, 22, 5, 6, 194]
    return dict(facility=dict(moves), food=food, lounge=lounge, tech=tech, daily=act)


PROBE = """
    var a=main.character
    var life=main.autonomy
    var labels=preload("res://scripts/ui/bubble_content.gd")
    var lib=preload("res://scripts/integrations/living_objects.gd")
    var cases=JSON.parse_string(FileAccess.get_file_as_string("res://cases.json"))
    var pos=a.global_position
    var before=main.objects._state.duplicate(true)
    var samples=0
    a.set_process(false)
    life.set_process(false)
    var desk=Node3D.new()
    main.room_builder.add_child(desk)
    desk.global_transform=a.global_transform
    main.room_builder._item_nodes.probe_desk=desk
    main.room_builder._item_configs.probe_desk={"type":"computer","interact_points":{"keyboard":[0,.63,.48],"mouse":[.135,.64,.47]}}
    # Calibrated anchor geometry, independent of save data and wall clock.
    var art=preload("res://scripts/voxel/home_pieces.gd")
    var wrap=art.group(main.room_builder,"ProbeMount",pos)
    a.rotation.y=PI
    desk.global_transform=a.global_transform
    var base=art.group(wrap,"Base",Vector3(-.5,0,-1.46))
    var node=art.group(base,"HomePiece",Vector3.ZERO)
    art.group(node,"Grip",Vector3(.5,.52,.91))
    art.group(node,"Stool",art.STORED)
    art.group(wrap,"BedsideLamp",Vector3(-1.97,0,-.92))
    art.group(wrap,"SeedPot",Vector3(.13,0,-.77))
    var stool=art.group(base,"TurnSeat",lib.ExhibitRoom.AXIS)
    stool.set_meta("face","画")
    main.room_builder._item_nodes.probe_mount=wrap
    main.room_builder._item_configs.probe_mount={"type":"custom","interact_points":{"use":[0,.68,-.62],"board":[0,.68,-.62],"height_latch":[.13,.69,-.5]}}
    for key in lib.Controls.OPS:
        var mount=art.group(main.room_builder,"Probe"+key,pos)
        var plate=art.group(mount,"Base",Vector3.ZERO)
        lib.Controls.mount(plate,{"uid":key,"part":key},[0,.63,-.64,0,1])
        main.room_builder._item_nodes[key]=mount
        main.room_builder._item_configs[key]={"type":"custom","control_mount":true,"piece_id":key}
    var base_count=main.room_builder.get_child_count()
    for op in cases.facility:
        var mode=cases.facility[op]
        if samples==94:
            a.set_appearance("sea","apron",{},{},{"hair":"bob156","blouse":"puff155","skirt":"wrap155","shoes":"navy","anklet":"foam154"})
        var fixture="probe_desk" if mode.begins_with("computer") else "probe_mount"
        for key in lib.Controls.OPS:
            if op in lib.Controls.OPS[key]: fixture=key
        assert(lib.pose(op)==mode and lib.label(op)!="使用家具", op)
        life._active_event_id="isolated"
        life._active_reached_target=true
        a.set_interaction_context(main.room_builder,fixture,mode,{"facility":{"op":op,"face":"鲸鱼"}})
        a.set_activity_pose(mode,"")
        var desc=labels.activity(a,life,"lounge_sofa")
        assert(desc.size()==2 and desc[1]==lib.label(op),op+str(desc))
        a._is_walking=true
        assert(labels.activity(a,life,"lounge_sofa").is_empty())
        a._is_walking=false
        for sample in 2:
            var first=[]
            var moved=false
            for i in (24 if sample==0 else 100):
                a._process(.05)
                assert(a.global_position==pos and a._head_pivot.global_position.is_finite(),op)
                if i==0: first=[a._right_arm.rotation,a._left_arm.rotation,a._head_pivot.rotation]
                elif first!=[a._right_arm.rotation,a._left_arm.rotation,a._head_pivot.rotation]: moved=true
                if i==22:
                    var then=a._anim_time
                    a.frozen_motion=true
                    a._process(.8)
                    assert(a._anim_time==then and labels.activity(a,life,"lounge_sofa").is_empty())
                    a.frozen_motion=false
                if i in [10,43,62,88]:
                    print("FRAME ",op," ",i," ",a._head_pivot.rotation," ",a._right_arm.rotation," ",a.facility_contact," ",labels.activity(a,life,"lounge_sofa"))
            if sample==0:
                assert(moved,op)
            else:
                assert(a.facility_contact,op)
            var held=a._tray
            life.cancel_experience("probe")
            assert(a._current_pose=="idle" and not a.facility_contact and a.fitting==null and a._tray==null,op)
            assert(not a._quill_prop.visible and not a._book_prop.visible and not a._brush_prop.visible,op)
            assert(labels.activity(a,life,"lounge_sofa").is_empty(),op)
            if held: assert(not held.visible and held.is_queued_for_deletion())
            if sample==0:
                life._active_event_id="isolated"
                a.set_interaction_context(main.room_builder,fixture,mode,{"facility":{"op":op,"face":"鲸鱼"}})
                a.set_activity_pose(mode,"")
        samples+=1
        a.clear_facility()
        a.set_activity_pose("idle","")
    await process_frame
    await process_frame
    assert(main.room_builder.get_child_count()==base_count)
    life._active_event_id="isolated"
    life._active_reached_target=true
    for kind in cases.food:
        for op in cases.food[kind]:
            # Match the production counter heights and approach from the aisle.
            var height={"kitchen_sink":.91,"dining_table":.95,"fridge":.79,"stove":1.07}[kind]
            main.room_builder._item_configs.probe_mount.interact_points.use=[0,height,-.68]
            var order={"op":op,"method":"炒"}
            var mode=life.KitchenSession.pose_for(kind,order)
            life._kitchen_decision="probe"
            a.set_interaction_context(main.room_builder,"probe_mount",mode,{"cooking":order})
            a.set_activity_pose(mode,"")
            assert(labels.activity(a,life,kind).size()==2,op)
            for i in 95:
                a._process(.05)
                if i in [10,36,62,90]: print("COOK ",op," ",i," ",a._right_arm.rotation," ",a.household_contact)
            assert(a.global_position==pos and a.household_contact,kind+"/"+op)
            life._kitchen_decision=""
            life._finish_extra_motion()
            assert(a._current_pose=="idle" and labels.activity(a,life,kind).is_empty())
    for step in cases.tech:
        a.set_interaction_context(main.room_builder,"computer","",{"tool_step":step})
        a.set_activity_pose(cases.tech[step][0],"")
        assert(labels.activity(a,life,"computer")[1]==cases.tech[step][1])
    a.clear_facility()
    for mode in cases.lounge:
        a.set_activity_pose(mode,"")
        assert(labels.activity(a,life,cases.lounge[mode].kind).size()==2)
    for kind in cases.daily:
        var mode=cases.daily[kind].pose
        assert(life.ACTIVITY_DEFS[kind].pose==mode)
        a.set_interaction_context(null,"")
        a.set_activity_pose(mode,"")
        if kind=="shower": assert(labels.activity(a,life,kind).is_empty())
        elif mode not in ["cook","eat","wash_food"]: assert(labels.activity(a,life,kind).size()==2,kind)
    assert(main.objects._state==before)
    print("MATRIX_OK ",samples," fixture actions interrupted, restarted and released, 275 registry entries")
    quit()
    return
"""


def check(root):
    _, env, *_ = setup(root, PROBE, "motion")
    (root/"cases.json").write_text(json.dumps(registry()))
    proc = subprocess.run(["godot", "--headless", "--script", "bridge_test.gd", "--quit-after", "40"],
                          cwd=root, env=env, capture_output=True, text=True, timeout=90)
    print(proc.stdout, end="")
    assert proc.returncode == 0 and "MATRIX_OK" in proc.stdout and "ERROR:" not in proc.stderr, proc.stderr


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder).resolve())
