"""Offline checks for player-operated furniture in a connected nine-room home."""
from pathlib import Path
import json
import shutil
import subprocess
import tempfile
from facility_home import setup
from check_room_roundtrip import ROOT

STEPS = """
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    var s=main.spot
    var obj=main.objects
    var actor=main.character
    var held=obj._state.duplicate(true)
    var uid="fixture_potted_plant"
    held.garden.pots[uid]={"seed":"金盏菊","since":int(Time.get_unix_time_from_system())-200,"age":0,"water":1,"id":"plant"}
    assert(obj._save(held))
    Engine.time_scale=4
    var total=0
    for rid in ["studio","library","study","workshop","gallery","bedroom"]:
        main._focus_zone(2+main.HouseView.ROOMS.find(rid))
        await process_frame
        for cfg in main._house.neighbors.layouts[rid].items.duplicate(true):
            if cfg.type in ["bookshelf","reading_sofa","bed","easel"]:continue
            main.fixture_bubble.close()
            print("USE ",rid," ",cfg.id)
            s.by_fixture(rid,cfg)
            assert(s.moving() or s.furniture.active(),str([cfg.id,s.error]))
            for j in 1800:
                await process_frame
                if not s.moving():break
            assert(s.furniture.active() and s.furniture.target.item==cfg.id,str([cfg.id,s.error,main.play_dock.message]))
            assert(s.furniture.caption(actor).size()==2)
            if cfg.type=="wardrobe":
                assert(main.appearance_panel.visible)
                main.appearance_panel.dismiss()
                main._sync_desktop_toolbar()
            if cfg.type=="computer":assert(actor._current_pose=="computer_mouse")
            if cfg.type=="paint_bench":assert(is_instance_valid(main.fixture_bubble.light))
            if cfg.type=="custom":assert(actor.facility_op in ["open_door","open_drawer","switch_on"],str([cfg.id,actor.facility_op]))
            if cfg.type=="potted_plant":assert(actor.facility_op=="water_plant")
            for j in 500:
                await process_frame
                if not s.furniture.active():break
            assert(not s.furniture.active() and actor._current_pose=="idle" and actor.facility_op=="")
            if cfg.type=="custom":assert(obj._state.fittings.get(cfg.piece_id,false),str([cfg.id,s.furniture.result_label]))
            if cfg.type=="potted_plant":assert(obj._state.garden.pots[uid].water>1000)
            total+=1
    assert(total>=13 and s.doc.rev==0 and main.autonomy.last_execution_fact.is_empty())
    print("OBJECTS_OK ",total)
    quit()
"""


def check(root):
    data, env, *_ = setup(root, "", "")
    from studio import workshop
    shutil.copytree(ROOT/"brain",root/"brain",ignore=shutil.ignore_patterns("__pycache__"))
    layout, _, path=workshop.target(data,"studio")
    for name, options in [("oak",dict(purpose="cabinet",front="drawer")),
                          ("teal",dict(purpose="cabinet",front="door")),("lamp",dict(purpose="lamp"))]:
        code="box(1,0,1,8,6,8,'#A86F4B')\nbox(0,7,0,9,7,9,'#FFE198')"
        workshop.make(data,dict(design_id=name,name=name,code=code,**options),"2026-12-23T10:00:00")
        for cell in workshop.survey(layout)["free"]:
            try:
                candidate=workshop.build(data,layout,dict(edits=[dict(grid=cell,item_id=name,design_id=name)]))
                workshop.check_cells(candidate)
            except ValueError:
                continue
            layout=candidate
            break
        else:
            raise AssertionError(name)
    path.write_text(json.dumps(layout,ensure_ascii=False))
    p=root/"bridge_test.gd"
    p.write_text(p.read_text()+STEPS)
    proc=subprocess.run(["godot","--headless","--script","res://bridge_test.gd","--quit-after","8200"],
                        cwd=root,env=env,timeout=165)
    assert proc.returncode==0
    log=next((root/"home").rglob("godot.log")).read_text()
    assert "ERROR:" not in log and "OBJECTS_OK" in log
    assert not (data/"life_journal.jsonl").exists()


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
