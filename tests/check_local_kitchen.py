"""One-click kitchen actions using the actual household and a disposable ledger."""
import json
import shutil
import tempfile
import subprocess
import sys
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import ROOT

STEPS = """
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    var a=main.autonomy
    var bank=a.kitchen.ledger
    var s=main.spot
    a.active_decision_id="old"
    a.active_decision_source="autonomous_studio"
    a.active_decision_status="no_op"
    a._decision_lock_until=Time.get_unix_time_from_system()+360
    a._persist_active_decision()
    var initial=bank.snapshot()
    assert(bank.supply({"op":"meal"}).ok)
    assert(bank.snapshot().stored.size()==1)
    await use(main,"dining_table",["serve","eat"],true)
    assert(bank.snapshot().plates.is_empty() and bank.snapshot().stored.is_empty())
    assert(not bank.snapshot().dining.resident_seated)
    assert(bank._state.tap_meals.size()==1)
    await use(main,"fridge",["take"],false)
    var taken=bank.snapshot()
    assert(not taken.prep.is_empty())
    for food in taken.stock:
        assert(taken.stock[food]==initial.stock[food]-(1 if food in taken.prep.ingredients else 0))
    await use(main,"kitchen_sink",["wash"],true)
    assert(bank.snapshot().prep.stage=="已清洗" and bank.snapshot().stock==taken.stock)
    await use(main,"stove",["cook"],false,true)
    var pot=bank._state.pot.duplicate(true)
    assert(not pot.is_empty() and bank.snapshot().pot.stage=="已关火")
    await use(main,"stove",["resume"],true)
    var cooked=bank.snapshot()
    assert(cooked.stock==taken.stock and cooked.xp>initial.xp and cooked.plates.size()==1)
    assert(cooked.plates[0].batch==pot.batch and cooked.prep.is_empty() and cooked.pot.is_empty())
    await use(main,"dining_table",["eat"],false,true)
    assert(bank.snapshot().plates==cooked.plates and bank._state.tap_meals.size()==1)
    await use(main,"dining_table",["eat"],true)
    assert(bank.snapshot().plates.is_empty() and bank._state.tap_meals.size()==2)
    await use(main,"dining_table",["cook","eat"],false)
    assert(bank._state.tap_meals.size()==3 and bank._active.is_empty())
    assert(bank.snapshot().plates.is_empty())
    # Force only this disposable batch to fail. The old roll must survive resumption.
    await use(main,"stove",["cook"],true,true)
    var failed=bank._state.duplicate(true)
    failed.pot.roll=100
    assert(bank._commit(failed))
    await use(main,"dining_table",["resume"],false)
    assert(bank.snapshot().last.quality=="失败" and bank.snapshot().plates.is_empty())
    assert(bank._state.tap_meals.size()==3 and bank.snapshot().pot.is_empty())
    var sample=bank.context()
    var rules=preload("res://scripts/integrations/local_kitchen.gd").new()
    rules.ledger=bank
    var private_dish={"id":"reserved","ingredients":["鸡蛋"]}
    sample.dining.offer={"id":"reserved"}
    assert(rules.edible(sample,[private_dish]).is_empty())
    rules.kind="dining_table"
    sample.plates=[private_dish]
    assert(rules.plan(sample,{"dish_id":"reserved"})=="dish_offered")
    assert(rules.plan(sample,{"dish_id":"missing"})=="dish_missing")
    sample.dining.offer={}
    sample.avoid=["鸡蛋"]
    assert(rules.edible(sample,[private_dish]).is_empty())
    assert(rules.plan(sample,{})=="avoided_ingredient")
    sample.avoid=[]
    sample.plates.append({"id":"second","ingredients":["米饭"]})
    sample.stored=[{"id":"third","ingredients":["米饭"]}]
    rules.kind="fridge"
    assert(rules.plan(sample,{"dish_id":"third"})=="table_full")
    var empty=bank._state.duplicate(true)
    for name in empty.stock:
        empty.stock[name]=0
        empty.lots[name]=[]
    assert(bank._commit(empty))
    await use(main,"stove",[],false)
    assert(bank._state.tap_meals.size()==3 and bank._active.is_empty())
    rules.kind="dining_table"
    assert(rules.plan(bank.context(),{})=="no_food")
    assert(a.active_decision_id=="old" and a.active_decision_status=="no_op" and a.last_execution_fact.is_empty())
    assert(s.context().is_empty() and s.doc.rev==0)
    print("MEALS_OK")
    quit()

func use(m,id,ops,wall,interrupt=false):
    m.desktop_mode.set_mode(0 if wall else 1)
    m._focus_zone(2+m.HouseView.ROOMS.find("kitchen"))
    m._sync_desktop_toolbar()
    await process_frame
    var s=m.spot
    var f=s.furniture
    var node=m.room_builder._item_nodes[id] if m.room_builder.active_room_id=="kitchen" else m._house.neighbors._views.kitchen.get_node("Item_"+id)
    var pt=m._camera.unproject_position(node.global_position+Vector3.UP*(.75 if id!="fridge" else 1.))
    print("TAP ",id," ",pt," ",wall)
    if wall:
        var norm=pt*10000/root.get_visible_rect().size
        m._wallpaper_click((roundi(norm.x)<<16)|roundi(norm.y))
    else:m._try_pick_item(pt)
    var seen=[]
    var touch=[]
    var actor=m.character
    var bank=m.autonomy.kitchen.ledger
    assert(s.moving() or f.active(),str([s.error,m.play_dock.message,actor._current_pose,m.handplay.state]))
    for frame in 2600:
        await process_frame
        if f.active() and f.meal!=null:
            var op=actor._kitchen_op
            if op!="" and op not in seen:
                seen.append(op)
                assert(not f.caption(actor).is_empty())
                print("START ",op," ",actor._current_pose," ",f.target.item)
                if interrupt:
                    f.redirect(m,{"room":"kitchen","cell":f.target.cell,"layout":f.target.layout})
                    break
            if op!="" and actor.household_contact and op not in touch:touch.append(op)
        if not s.moving() and not f.active():break
    print("DONE ",seen," ",touch," ",f.result_label," ",s.error," ",m.play_dock.message)
    assert(not s.moving() and not f.active() and bank._active.is_empty())
    assert(seen==ops and (interrupt or touch==ops))
    assert(not m.kitchen_panel.visible and not m.data_bridge._scheduled)
"""


def check(root):
    data,env,*_=setup(root,"","")
    shutil.copytree(ROOT/"brain",root/"brain",ignore=shutil.ignore_patterns("__pycache__"))
    sys.path.insert(0,str(ROOT/"brain"))
    from studio import needs
    from local_meal import settle
    (data/"needs_policy.json").write_text('{"enabled":true,"mode":"living"}')
    with needs._journal(data,False) as st:
        st["values"]["satiety"]=4
        st["since"]["satiety"]="2026-01-01T00:00:00"
        st.pop("reset_window",None)
        st["generation"]+=1
    kitchen=root/"scripts/integrations/kitchen.gd"
    kitchen.write_text(kitchen.read_text().replace("rng.randi_range(1, 100)", "25"))
    p=root/"bridge_test.gd"
    p.write_text(p.read_text()+STEPS)
    proc=subprocess.run(["godot","--headless","--script","res://bridge_test.gd","--quit-after","6200"],
                        cwd=root,env=env,timeout=140)
    assert proc.returncode==0
    log=next((root/"home").rglob("godot.log")).read_text()
    assert "ERROR:" not in log and "MEALS_OK" in log
    state=data/".needs/living.json"
    before=json.loads(state.read_text())
    assert before["values"]["satiety"]==100 and not before["pending"] and len(before["tap_settled"])==3,before["values"]
    settle(data)
    assert json.loads(state.read_text())==before
    assert not (data/"life_journal.jsonl").exists()
    assert not (data/".company/spot.json").exists()
    print("SATIETY_OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
