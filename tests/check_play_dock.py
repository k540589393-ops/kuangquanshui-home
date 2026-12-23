"""Real desktop UI on an offline nine-room example, with no scheduled turns."""
import argparse
import shutil
import subprocess
import tempfile
from pathlib import Path
from check_cottage import PROBE, prepare

UI = PROBE.split('    if "--explore"')[0] + """
    m.desktop_mode.set_mode(0)
    m._sync_desktop_toolbar()
    var d=m.play_dock
    var s=m.spot
    var h=m.handplay
    assert(d.visible and not m.desktop_toolbar.visible and not m.cottage_views.visible)
    assert(not d.get_global_rect().intersects(m.life_sidebar.get_global_rect()))
    await shot("simple")
    var point=d.get_global_transform()*Vector2(35,30)*10000/root.get_visible_rect().size
    m._wallpaper_click((roundi(point.x)<<16)|roundi(point.y))
    assert(h.context().is_empty() and h.state=="closed" and d.flash>0)
    var c=m.character
    assert(c.attention_kind=="wave" and not c.greeting_active())
    var original=c.last_greeting.duplicate(true)
    c._process(0.35)
    assert(c._right_arm.rotation.z>1.4 and c.last_greeting==original)
    c._process(1.5)
    assert(c.attention_kind=="" and not c._is_walking)
    c.quiet_rest=true
    d.choose(0)
    assert(c.attention_kind=="" and h.context().is_empty())
    c.quiet_rest=false
    d.choose(4)
    assert(h.context().is_empty() and h.answer_hand=="accept")
    await shot("reply")
    assert(h.spoken.is_empty())
    for kind in ["heart","five","game"]:
        h.act("again")
        assert(h.activate(h.get_global_transform()*h._button(h.actions.find(kind)).get_center()))
        if kind=="game":
            var drawn=h._drawn
            h.play("paper")
            assert(h.answer_hand==drawn)
        else:assert(h.answer_hand==kind)
        assert(h.context().is_empty() and h.spoken.is_empty())
        await shot(kind)
    h.act("close")
    var initial=m.lounge.ledger.snapshot().rev
    var actor_pt=m._camera.unproject_position(c.global_position+Vector3.UP*.65)*10000/root.get_visible_rect().size
    m._wallpaper_click((roundi(actor_pt.x)<<16)|roundi(actor_pt.y))
    assert(h.state=="menu" and c.attention_kind=="wave" and h.context().is_empty(),str([h.state,c.attention_kind]))
    h.burst-=5300
    h.sync(m)
    assert(not h.visible and h.state=="closed")
    var cat_pt=m._camera.unproject_position(m.lounge.cat.anchor().global_position+Vector3.UP*.22)*10000/root.get_visible_rect().size
    m._wallpaper_click((roundi(cat_pt.x)<<16)|roundi(cat_pt.y))
    assert(not m.lounge_panel.visible and m.lounge.ledger.snapshot().rev==initial+1,str([cat_pt,d.message]))
    d.choose(2)
    assert(m.lounge.ledger.snapshot().rev==initial+2,d.message)
    # A disconnected preview must not start the local worker or queue a model turn.
    d.choose(3)
    assert(s.worker<=0 and s.context().is_empty() and not s.pending())
    m._sync_desktop_toolbar()
    var rid=m.room_builder.active_room_id
    var layout=house.neighbors.layouts[rid]
    var floor_point=Vector2.ZERO
    for z in range(1,int(layout.grid_size[1])-1):
        for x in range(1,int(layout.grid_size[0])-1):
            var pt=m._camera.unproject_position(Vector3(x+0.5,0,z+0.5))
            if not root.get_visible_rect().has_point(pt) or m._hit_cat(pt) or m.character.hit_character(pt): continue
            if d.get_global_rect().has_point(pt) or m.life_sidebar.get_global_rect().has_point(pt):continue
            if s.select_at(pt):
                floor_point=pt
                break
        if not s.draft.is_empty():break
    assert(not s.draft.is_empty() and not s.pending() and s.context().is_empty())
    assert(c.attention_kind=="floor",str([c.attention_kind,c._attention_allowed(),d._can_notice(),c._attention_next,c._anim_time]))
    c._process(.24)
    assert(c._head_pivot.rotation.x>.05 and not c._is_walking)
    assert(c.global_position==before and c.last_greeting==original)
    c._process(1.55)
    assert(c.attention_kind=="")
    s.act("cancel",s.doc.rev)
    d.choose(7)
    point=floor_point*10000/root.get_visible_rect().size
    m._wallpaper_click((roundi(point.x)<<16)|roundi(point.y))
    assert(not s.pending() and s.worker<=0 and d.armed_until==0,d.message)
    assert(s.select_at(floor_point))
    await shot("pin")
    s.act("cancel",s.doc.rev)
    m._on_desktop_mode_changed(1,"")
    m._focus_zone(2+m.HouseView.ROOMS.find("library"))
    await process_frame
    var shelf=house.neighbors._views.library.get_node("Item_bookshelf")
    var shelf_point=m._camera.unproject_position(shelf.global_position+Vector3.UP*0.8)
    m._try_pick_item(shelf_point)
    assert(not s.pending() and s.worker<=0 and s.error=="暂时无法通行",s.error)
    m._focus_zone(1)
    await process_frame
    m._sync_desktop_toolbar()
    var old=m.appearance.snapshot()
    var panel=m.appearance_panel
    var yaw=m._orbit_yaw
    d.choose(5)
    assert(panel.visible and panel._quick.visible)
    panel._buttons.option01.pressed.emit()
    panel._buttons.option11.pressed.emit()
    panel._buttons.option23.pressed.emit()
    assert(panel._draft.changes.skirt=="wrap155" and not panel._buttons.save.disabled)
    await shot("dress")
    assert(not m.hud._chat_panel.is_visible_in_tree())
    panel._buttons.tab1.pressed.emit()
    for i in 4:panel._buttons["option%d1"%i].pressed.emit()
    assert(m.appearance.snapshot()==old and not panel._buttons.save.disabled)
    await shot("decor")
    panel.dismiss()
    assert(m.appearance.snapshot()==old and m._orbit_yaw==yaw)
    m._sync_desktop_toolbar()
    d.choose(5)
    panel._shuffle()
    panel._switch(1)
    panel._try_on(2,2)
    var room=panel._room
    panel._save()
    var saved=m.appearance.snapshot()
    assert(saved.rev==old.rev+1 and saved.rooms[room].rug=="sherbet")
    var check=preload("res://scripts/integrations/appearance.gd").new()
    check.setup()
    assert(check.snapshot()==saved)
    m._sync_desktop_toolbar()
    d.choose(6)
    assert(m.desktop_toolbar.visible and not d.visible and m.hud._chat_panel.visible)
    m._desktop_action(7)
    assert(d.visible)
    m.privacy_veil.set_active(true)
    m._sync_desktop_toolbar()
    assert(not d.visible and not d.tooltip.visible)
    assert(m.character.global_position==before and source==JSON.stringify(house.neighbors.layouts))
    assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
    print("DOCK_OK")
    quit()
"""


def check(root, output):
    env = prepare(root)
    (root / "view.gd").write_text(UI)
    result = subprocess.run(
        ["godot", "--resolution", "1280x800", "--position", "-3000,-3000", "--script", "res://view.gd", "--quit-after", "320"],
        cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, text=True)
    print(result.stdout)
    assert not result.returncode and "ERROR:" not in result.stdout and "DOCK_OK" in result.stdout
    if output:
        output.mkdir(parents=True, exist_ok=True)
        for name in root.glob("*.png"):
            shutil.copyfile(name, output / name.name)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder).resolve(), args.output)
