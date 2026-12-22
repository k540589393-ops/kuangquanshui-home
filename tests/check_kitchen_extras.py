"""Real kitchen contacts in two isolated sessions, including a full cabinet."""
import json
import tempfile
from pathlib import Path
from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var k=main.autonomy.kitchen.ledger
    if k.context().recipe_index.is_empty():
        assert(k.supply({"op":"supply","items":{"番茄":3,"鸡蛋":3}}).ok)
        assert(k.begin("stove",{"op":"cook","method":"炒","ingredients":["番茄","鸡蛋"]},"setup").ok)
        k._state.pot.roll=1
        assert(k.finish("setup").ok)
        var dish=k.context().plates[0].id
        assert(k.begin("dining_table",{"op":"eat","id":dish},"first").ok)
        assert(k.finish("first").ok)
        assert(k.feedback({"id":dish,"rating":"喜欢","save_as":"PRIVATE_RECIPE"}).ok)
        var state=main.objects._state.duplicate(true)
        for i in range(1,5):
            assert(main.objects._make(state,"木料","Block","fixture_storage_box",i,"resident"))
        assert(main.objects._save(state))
    var a=main.character
    process_frame.connect(func():
        if a._kitchen_op.is_empty() or a._is_walking or not a.household_contact: return
        var label=preload("res://scripts/ui/bubble_content.gd").activity(a,main.autonomy,"kitchen_sink")
        if label.is_empty(): return
        if a._kitchen_op in ["pour_water","halve_loaf"] and a._anim_time-a._counter_started<2.0: return
        if a._kitchen_op in ["pour_water","halve_loaf"]: assert(is_instance_valid(a._tray))
        var f=FileAccess.open("res://seen_"+a._kitchen_op,FileAccess.WRITE)
        f.store_string(label[1])
        f.close()
    )
"""


def check(root):
    data,env,room,v,choose,completed,http=setup(root,PROBE,"halve_loaf")

    def refresh():
        assert choose(action="keep_current")["ok"]
        return v["_kitchen"]

    def kitchen(item,op,fail=False,**args):
        mode={"fridge":"inspect_low","kitchen_sink":"wash_food","dining_table":"plate_food"}[item]
        rec=choose(action="daily_activity",room_id="kitchen",item_id=item,
                   cooking=dict(op=op,**args),thought="PRIVATE_MARK" if op=="mark_recipe" else "")
        if fail:
            assert not rec["ok"],op
            return
        completed(rec,"eat" if op=="eat" else mode)
        assert (root/("seen_"+op)).read_text()
        print(op,flush=True)
        return refresh()

    def facility(role,op,fail=False,**fields):
        f=next(x for x in v["fixtures"] if x["role"]==role)
        rec=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],facility=dict(
            uid=f["uid"],op=op,**fields))
        if fail:
            assert not rec["ok"]
            return
        completed(rec,"inspect_low")
        return refresh()["tableware"]

    with server(root,env,room):
        current=refresh()
        original=current["saved_recipes"]
        recipe=current["recipe_index"][0]
        mark=dict(recipe_id=recipe["recipe_id"],dish=recipe["id"],icon="偏稠",revision=0)
        kitchen("fridge","mark_recipe",True,version=2,**mark)
        marked=kitchen("fridge","mark_recipe",version=1,**mark)
        assert marked["saved_recipes"]==original and marked["recipe_index"][0]["mark"]=="偏稠"
        fields=dict(cup="measure",basin="mix")
        first=kitchen("kitchen_sink","pour_water",revision=1,amount=3,**fields)["extras"]
        assert first["pours"][0]["after"]==[5,3]
        kitchen("kitchen_sink","pour_water",True,revision=1,amount=1,**fields)
        kitchen("kitchen_sink","pour_water",True,revision=2,amount=6,**fields)
        assert refresh()["extras"]==first

    with server(root,env,room):
        assert refresh()["extras"]==first
        second=kitchen("kitchen_sink","pour_water",revision=2,amount=2,**fields)["extras"]
        assert second["pours"][1]["after"]==[3,5] and second["pours"][1]["before"]==[5,3]
        loaf=kitchen("fridge","take_loaf",revision=3)["plates"][0]
        kitchen("dining_table","halve_loaf",True,id="other",revision=4)
        cut=kitchen("dining_table","halve_loaf",id=loaf["id"],revision=4)
        left,right=cut["plates"]
        assert left["id"]!=right["id"] and left["halves"]+right["halves"]==2
        assert left["loaf"]==right["loaf"]==loaf["id"]
        kitchen("dining_table","halve_loaf",True,id=loaf["id"],revision=5)
        print("PORTIONS_OK",flush=True)
        w=facility("test","make_bowl",form="浅盘",name="Sea",color="#00BBAA",rim="#00CCFF",
                   pattern="青点",ware_rev=0)
        plate,=w["pieces"]
        kitchen("dining_table","arrange",id=left["id"],style="家常",share=True,bowl=plate,ware_rev=1)
        dirty=kitchen("dining_table","eat",id=left["id"])["tableware"]
        assert dirty["pieces"][plate]["spots"]==3 and dirty["rev"]==3
        kitchen("kitchen_sink","wash_bowl",True,ware_rev=3,bowl=plate)
        brought=kitchen("dining_table","carry_plate",bowl=plate,ware_rev=3)["tableware"]
        assert brought["pieces"][plate]["at"]=="@wash"
        clean=kitchen("kitchen_sink","wash_bowl",bowl=plate,ware_rev=4)["tableware"]
        assert clean["pieces"][plate]["spots"]==0 and clean["pieces"][plate]["at"]=="@rack"
        for i in range(1,5):
            facility("cabinet","shelve_bowl",True,slot=i,bowl=plate,ware_rev=5,share=True)
        assert refresh()["tableware"]==clean
        obj=next(k for k,p in v["objects"].items() if p["slot"]==2)
        facility("cabinet","take",object_id=obj)
        stowed=facility("cabinet","shelve_bowl",slot=2,bowl=plate,ware_rev=5)
        assert stowed["pieces"][plate]["slot"]==2 and stowed["pieces"][plate]["spots"]==0
        assert "PRIVATE_" not in json.dumps(http("GET","/state"))
        assert all("PRIVATE_" not in f.read_text() for f in data.glob("*.jsonl"))
        print("WASH_RACK_OK",flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
