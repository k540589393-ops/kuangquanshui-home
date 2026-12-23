"""Exercise local reactions and real door travel with no model or scheduler."""
from pathlib import Path
import tempfile
import shutil
import subprocess
from facility_home import setup
from check_room_roundtrip import ROOT

STEPS = """
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    var dock=main.play_dock
    var s=main.spot
    var actor=main.character
    var a=main.autonomy
    assert(dock.visible and s.context().is_empty())
    actor.quiet_rest=true
    dock.choose(3)
    assert(s.worker<=0 and s.doc.rev==0 and not actor._is_walking)
    actor.quiet_rest=false
    a._decision_lock_until=Time.get_unix_time_from_system()+360
    a.active_decision_id="finished"
    a.active_decision_source="autonomous_studio"
    a.active_decision_status="holding_current"
    assert(not s._free())
    a.active_decision_status="completed"
    actor.set_activity_pose("inspect_low","")
    assert(s._free() and s._free(false))
    a._active_event_id="creative"
    assert(not s._free() and not s._free(false))
    a._active_event_id=""
    a._persist_active_decision()
    main._focus_zone(0)
    await process_frame
    for i in 7:
        if i<2:
            var rid=["main_room","library"][i]
            if i==1:
                main.desktop_mode.set_mode(1)
                main._sync_desktop_toolbar()
                main._focus_zone(2+main.HouseView.ROOMS.find(rid))
                a.active_decision_status="no_op"
                await process_frame
            var offset=main._house.neighbors.origins[rid]-main._house.origin
            var cell=[[3,5],[2,4]][i]
            var pt=main._camera.unproject_position(offset+Vector3(cell[0]+.5,0,cell[1]+.5))
            if i==0:
                var norm=pt*10000/root.get_visible_rect().size
                main._wallpaper_click((roundi(norm.x)<<16)|roundi(norm.y))
            else:main._try_pick_item(pt)
            assert(s.destination.get("cell")==cell and not s.destination.has("item"),str([pt,s.destination,s.error,dock.message,main.fixture_bubble.kind,main.handplay.state,actor.global_position]))
        else:
            var rid=["library","library","main_room","bedroom","studio"][i-2]
            var id=["bookshelf","reading_sofa","lounge_sofa","bed","easel"][i-2]
            main.desktop_mode.set_mode(i%2)
            main._sync_desktop_toolbar()
            main._focus_zone(2+main.HouseView.ROOMS.find(rid))
            await process_frame
            var node=main.room_builder._item_nodes[id] if main.room_builder.active_room_id==rid else main._house.neighbors._views[rid].get_node("Item_"+id)
            var pt=main._camera.unproject_position(node.global_position+Vector3.UP*(.46 if id=="bed" else .69))
            if i%2==0:
                var norm=pt*10000/root.get_visible_rect().size
                main._wallpaper_click((roundi(norm.x)<<16)|roundi(norm.y))
            else:main._try_pick_item(pt)
            if i==6:
                assert(actor.bed_motion.leaving)
                for n in 200:
                    await process_frame
                    if not actor.bed_motion.bound():break
                await process_frame
                assert(not actor.bed_motion.bound() and not main.art_panel.visible)
            assert(s.destination.get("item")==id,str([i,id,s.destination,s.error,dock.message,actor._current_pose,main.handplay.state,pt]))
        assert(s.worker>0 and s.moving() and s.context().is_empty(),str([s.error,dock.message,s.doc]))
        var target=s.destination.duplicate(true)
        assert(s.draft.is_empty() and not main.spot_card.visible and s.doc.rev==0)
        var moved=false
        for j in 1400:
            await process_frame
            moved=moved or actor._is_walking
            if not s.moving():break
        print("LOCAL ",i," ",target," ",moved," ",main.room_builder.active_room_id," ",dock.message)
        assert(s.local_verified and moved and s.worker<=0 and not actor._is_walking)
        var status=main.http_bridge._travel_status()
        assert(status.character_grid==target.cell and status.active_room_id==target.room)
        assert(target.room==["main_room","library","library","library","main_room","bedroom","studio"][i])
        assert(s.doc.rev==0 and s.context().is_empty() and not main.data_bridge._scheduled)
        var saved=main.data_bridge._read_json("res://data/active_decision_state.json")
        assert(saved.decision_id=="finished" and saved.status==a.active_decision_status and saved.item_id=="")
        assert(is_equal_approx(saved.lock_until,a._decision_lock_until) and s._same_cell(saved.character_grid,target.cell))
        if i>=2:
            assert(s.furniture.active() and status.activity_in_progress and a._active_event_id.is_empty())
            var pose=["read","lounge_sit","lounge_sit","sleep","paint_inspect"][i-2]
            assert(actor._current_pose==pose and actor._interact_item_id==target.item)
            var prior=a.need_clock().rest_s
            var start=actor._anim_time
            while actor._anim_time-start < (3.2 if i==5 else (2.8 if i==2 else 1.3)):await process_frame
            assert(s.furniture.caption(actor).size()==2)
            if i==2:
                assert(actor._book_prop.visible and actor._leaf.visible and actor._leaf.rotation.z>1.)
                while s.furniture.active():await process_frame
                assert(not actor._book_prop.visible and actor._current_pose=="idle")
            if i in [3,4]:assert(actor.household_contact and actor._left_leg.rotation.x<-.9)
            if i==5:
                assert(actor.bed_motion.contact and actor.bed_motion.duvet.visible and a.need_clock().rest_s>prior)
            if i==6:
                assert(main.fixture_bubble.item.id==target.item and not main.art_panel.visible)
                while s.furniture.active():await process_frame
                assert(actor._current_pose=="idle" and not actor._brush_prop.visible)
            print("CONTACT_OK ",pose)
    assert(a.active_decision_id=="finished")
    print("LOCAL_OK")
    quit()
"""


def check(root):
    data,env,*_ = setup(root,"","")
    shutil.copytree(ROOT/"brain",root/"brain",ignore=shutil.ignore_patterns("__pycache__"))
    p=root/"bridge_test.gd"
    p.write_text(p.read_text()+STEPS)
    result=subprocess.run(["godot","--headless","--script","res://bridge_test.gd","--quit-after","5100"],
                          cwd=root,env=env,capture_output=True,text=True,timeout=85)
    print(result.stdout,result.stderr)
    assert not result.returncode and "LOCAL_OK" in result.stdout and "ERROR:" not in result.stderr
    assert not (data/"life_journal.jsonl").exists()
    assert not (data/".company/spot.json").exists()
    assert not list((data/"works").rglob("*.json"))


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
