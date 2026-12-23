"""Offline desktop reactions, synthetic household, no model or listener."""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
from check_cottage import PROBE, prepare

PROBE = PROBE.split('    if "--explore"')[0] + """
    m.desktop_mode.set_mode(0)
    m._sync_desktop_toolbar()
    var bubble=m.fixture_bubble
    var bank=m.autonomy.kitchen.ledger
    var obj=m.objects
    var seen={}
    var decision=m.autonomy.get_active_decision_summary()
    obj.sync_wall(0)
    for rid in house.neighbors.layouts:
        m._focus_zone(2+m.HouseView.ROOMS.find(rid))
        await process_frame
        for it in house.neighbors.layouts[rid].items:
            if not it.type in bubble.ITEMS:continue
            var basket=it.type=="linen_rack"
            assert(bubble.present(rid,it,basket),it.type)
            assert(bubble.visible and bubble.kind==it.type and bubble.actions.size()>=2,it.type)
            assert(not bubble.get_global_rect().intersects(m.play_dock.get_global_rect()))
            seen[it.type]=it
            if it.type=="fridge":
                var initial=bank.snapshot().stock["鸡蛋"]
                var xy=bubble.get_global_transform()*bubble._button(0).get_center()
                var norm=xy*10000/root.get_visible_rect().size
                m._wallpaper_click((roundi(norm.x)<<16)|roundi(norm.y))
                assert(bank.snapshot().stock["鸡蛋"]==initial+1)
                await shot("fridge")
            if it.type=="storage_box":
                bubble.act("wood")
                assert(obj.visible_items().size()>0 and bubble.detail.contains("木料"),bubble.detail)
            if it.type=="potted_plant":
                var old=obj._state.rev
                bubble.act("water")
                assert(obj._state.rev==old+1 and bubble.actions[0][0]=="seeds")
                bubble.act("seeds")
                assert(obj._state.rev==old+1)
                await shot("garden")
                bubble.next_tap=0
                bubble.act("seeds")
                assert(obj._state.rev==old+2)
            if basket:
                var old=obj._state.rev
                bubble.act("towel")
                bubble.next_tap=0
                bubble.act("soap")
                assert(obj._state.rev==old+2)
            if it.type=="paint_bench":
                bubble.act("light")
                bubble.next_tap=0
                bubble.act("light")
                assert(bubble.light.visible and bubble.tone==1)
                await shot("color")
                bubble.close()
                assert(bubble.light==null)
            bubble.close()
    print("covered ",seen.keys())
    m._focus_zone(2+m.HouseView.ROOMS.find("kitchen"))
    await process_frame
    var fridge=house.neighbors._views.kitchen.get_node("Item_fridge")
    var point=m._camera.unproject_position(fridge.global_position+Vector3.UP*.8)
    m._on_desktop_mode_changed(1,"")
    m._try_pick_item(point)
    assert(bubble.visible and bubble.kind=="fridge",str([point,bubble.kind]))
    assert(not m.kitchen_panel.visible and not m.spot.pending())
    var norm=point*10000/root.get_visible_rect().size
    m._on_desktop_mode_changed(0,"")
    m._wallpaper_click((roundi(norm.x)<<16)|roundi(norm.y))
    assert(bubble.visible and bubble.kind=="fridge")
    var ask={"op":"prep","action":"ask","kind":"deliver","ingredients":["番茄","鸡蛋"],"servings":1,"rev":bank.snapshot().collab.rev}
    assert(bank.prep_action("resident",ask).ok)
    assert(bubble.present("kitchen",seen.fridge))
    var stale=bubble.order.duplicate(true)
    assert(bank.prep_action("resident",{"op":"prep","action":"cancel","rev":stale.rev,"id":stale.id}).ok)
    bubble.act("help")
    assert(bank.snapshot().prep.is_empty())
    for kind in ["fridge","kitchen_sink","stove"]:
        ask.kind=bubble.HELP[kind]
        ask.rev=bank.snapshot().collab.rev
        if kind!="fridge":
            ask.erase("ingredients")
            ask.erase("servings")
        var reply=bank.prep_action("resident",ask)
        assert(reply.ok,str([kind,reply]))
        assert(bubble.present("kitchen",seen[kind]))
        assert(bubble.actions[0][0]=="help")
        bubble.act("help")
        assert(bubble.detail.begins_with("你帮忙"),bubble.detail)
        if kind=="kitchen_sink":
            assert(bank.snapshot().prep.stage=="部分洗净")
            bubble.next_tap=0
            bubble.act("help")
            assert(bank.snapshot().prep.stage=="已清洗")
    assert(not bank.snapshot().prep.side.is_empty())
    assert(bubble.present("kitchen",seen.fridge))
    var count=bank.snapshot().stock["鸡蛋"]
    m.privacy_veil.set_active(true)
    bubble.act("supply")
    assert(not bubble.visible and bank.snapshot().stock["鸡蛋"]==count)
    assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
    assert(before==m.character.global_position and not m.character._is_walking)
    assert(m.autonomy.active_decision_id==decision.decision_id and m.spot.doc.rev==0)
    assert(JSON.stringify(house.neighbors.layouts)==source)
    print("FIXTURE_OK")
    quit()
"""


def check(root, output):
    env = prepare(root)
    (root / "view.gd").write_text(PROBE)
    result = subprocess.run(
        ["godot", "--resolution", "1280x800", "--position", "-3000,-3000",
         "--script", "res://view.gd", "--quit-after", "220"],
        cwd=root, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60, text=True)
    print(result.stdout)
    assert not result.returncode and "ERROR:" not in result.stdout and "FIXTURE_OK" in result.stdout
    for name in ("life_journal.jsonl", "active_decision_state.json"):
        assert not (root / "data" / name).exists()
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
