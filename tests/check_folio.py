"""Folio on a real desk and same-version links from the inbox and easel."""
import hashlib
import json
import tempfile
from pathlib import Path
from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    if main.foyer.guest().is_empty():
        assert(main.foyer.post("PRIVATE_CAT_REQUEST"))
        assert(main.art_studio.save_card("CARD_CLOUD",[]))
    assert(not JSON.stringify(main.foyer.guest()).contains("idea"))
    if main.objects._state.has("folio"):
        var copy=main.objects._state.folio.copies.fixture_computer
        var picture=main.objects.Atelier.picture(copy.png)
        assert(picture.get_pixel(5,3).a==0 and picture.get_pixel(7,3).to_html(false)=="33ba55")
        assert(main.objects._state.folio.receipts.is_empty())
    var a=main.character
    process_frame.connect(func():
        if a.facility_op.is_empty() or not a.facility_contact: return
        var label=preload("res://scripts/ui/bubble_content.gd").activity(a,main.autonomy,"computer")
        if label.is_empty(): return
        assert(label[1]==main.objects.label(a.facility_op))
        var f=FileAccess.open("res://saw_"+a.facility_op,FileAccess.WRITE)
        f.store_string(label[1])
        f.close()
    )
"""

def check(root):
    data,env,room,v,choose,completed,http=setup(root,PROBE,"flip_save")
    import canvas_studio as art
    folder=data/"works/canvases"
    dot=dict(op="dot",x=5,y=3,color="#33BA55")
    assert art.create_canvas("old","Forest",operations=[dot,dict(dot,x=7)],data_dir=data,sync_room=False)["ok"]
    old=folder/"old.json"
    raw=old.read_bytes()
    ref=dict(art="old",version=hashlib.sha256(raw).hexdigest())

    def view():
        assert choose(action="keep_current")["ok"]
        return v["folio"]

    def apply(op,fail=False,role="desk",**fields):
        f=next(x for x in v["fixtures"] if x["role"]==role)
        record=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                      thought="PRIVATE_IDEA",facility=dict(op=op,uid=f["uid"],**fields))
        if fail:
            assert not record["ok"],op
            return
        pose="paint_inspect" if op in ("finish_day","keep_first") else ("computer_type" if op=="file" else "computer_observe")
        completed(record,pose)
        assert (root/("saw_"+op)).read_text()
        print(op,flush=True)
        return view()

    def draw(key,fail=False,title="River",**options):
        result=choose(action="paint_canvas",room_id="studio",mode="new",artwork_id=key,
                      title=title,operations=options.pop("ops",[dot]),**options)
        file=folder/(key+".json")
        if fail:
            assert not result["ok"] and not file.exists()
            return
        completed(result,"paint_strokes")
        assert raw==old.read_bytes()
        return json.loads(file.read_bytes()),result["outcome"]["canvas_receipt"]["saved_version"]

    def state():
        return json.loads((data/".objects/state.json").read_bytes())["folio"]

    uid="fixture_computer"
    with server(root,env,room):
        assert not view()
        apply("flip_save",True,role="easel",**ref)
        unknown=apply("flip_save",art="old",version="0"*64)["receipts"][uid]
        assert unknown["result"]=="未知"
        apply("shut_save",True,token="bad")
        assert not apply("shut_save",token=unknown["token"])["receipts"]
        good=apply("flip_save",**ref)["receipts"][uid]
        assert good["result"]=="已保存"
        apply("file",folder="trees",title="field",note="PRIVATE_NOTES",next="draft")
        copy=apply("desk_copy",folder="trees",draft=1,**ref)["copies"][uid]
        assert "png" not in copy and not copy["edited"]
        first=state()["copies"][uid]["png"]
        for region in ([1,1,1,1],[127,127,2,1]):
            apply("erase_detail",True,token=copy["token"],region=region)
        change=apply("erase_detail",token=copy["token"],region=[5,3,1,1])["copies"][uid]
        assert change["edited"] and change["uncertain"]==[5,3,1,1]
        assert first!=state()["copies"][uid]["png"] and old.read_bytes()==raw
        assert change["document"]==copy["document"]
        assert not apply("shut_save",token=good["token"])["receipts"]
        apply("finish_day",True,version="0"*64,art="old")
        assert apply("finish_day",**ref)["today"]["attached"]==ref
        apply("finish_day",True)
        assert not (data/".sleep_schedule.json").is_file() or not json.loads((data/".sleep_schedule.json").read_bytes()).get("active")
        print("DESK_OK",flush=True)

    with server(root,env,room):
        assert view()["copies"][uid]==change
        path=data/".foyer/state.json"
        def note():
            return json.loads(path.read_bytes())["notes"][0]
        idea=dict(id=note()["id"],subject="Window cup")
        choose(action="keep_current",foyer_idea=idea)
        assert not note()["seen"] and "idea" not in note()
        completed(choose(action="daily_activity",room_id="gallery",item_id="photo_wall",
                         interaction_mode="check_mail"),"check_mail")
        assert choose(action="keep_current",foyer_idea=idea)["ok"]
        assert note()["seen"] and not note()["reply"]
        token=note()["idea"]["token"]
        completed(choose(action="daily_activity",room_id="studio",item_id="easel",
                         interaction_mode="paint_inspect"),"paint_inspect")
        draw("wrong",True,reinterpret=token)
        draw("blank",True,title="Window cup",reinterpret=token,ops=[dict(dot,op="erase")])
        assert draw("cup",title="Window cup",reinterpret=token)[0]["changed_topic"]["kind"]=="letter"
        card=hashlib.sha256(b'{"grid":[],"topic":"CARD_CLOUD"}').hexdigest()
        draw("samecard",True,title="CARD_CLOUD",reinterpret=card)
        assert draw("light",title="Sunrise",reinterpret=card)[0]["changed_topic"]["kind"]=="card"
        draw("same",True,title="Forest",inspired_by=ref)
        pic,version=draw("spring",inspired_by=ref)
        assert pic["inspired_by"]==ref and not view()["kept"]
        src=dict(art="spring",version=version,source="old")
        apply("keep_first",True,role="easel",token="wrong",**src)
        saved=apply("keep_first",role="easel",token=ref["version"],**src)["kept"][version]
        assert saved["first"]==ref and old.read_bytes()==raw
        for key in ("PRIVATE_",token):
            assert key not in json.dumps(http("GET","/state"))
            assert all(key not in f.read_text() for f in data.glob("*.jsonl"))
        print("FOLIO_OK",flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
