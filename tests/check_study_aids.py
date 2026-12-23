"""Offline, two physical editions and private desk copies."""
import hashlib
import json
import tempfile
from pathlib import Path
from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var obj=main.objects
    if obj._state.library.catalog.size()==1:
        for f in obj.fixtures().values():
            if f.role=="shelf":
                assert(obj.edit_book(f.uid,obj._state.rev,"add","",1,{"title":"Cloud","pages":[{"text":"SECRET_BOOK"}]}))
                break
    var a=main.character
    process_frame.connect(func():
        if a.facility_op.is_empty() or not a.facility_contact: return
        var label=preload("res://scripts/ui/bubble_content.gd").activity(a,main.autonomy,"computer")
        if label.is_empty(): return
        var closing = a.facility_op=="shelve" and a._anim_time-a._counter_started>3.84
        assert(label[1]==("收起书页" if closing else obj.label(a.facility_op)), a.facility_op)
        var marker = a.facility_op+("_closing" if closing else "")
        if FileAccess.file_exists("res://saw_"+marker): return
        var out=FileAccess.open("res://saw_"+marker,FileAccess.WRITE)
        out.store_string(label[1])
        out.close()
    )
"""


def check(root):
    data,env,room,v,choose,completed,http=setup(root,PROBE,"lower_book")
    import canvas_studio as art
    assert art.create_canvas("old","Forest",operations=[dict(op="dot",x=5,y=3,color="#33BA55")],
                             data_dir=data,sync_room=False)["ok"]
    original=data/"works/canvases/old.json"
    raw=original.read_bytes()
    ref=dict(art="old",version=hashlib.sha256(raw).hexdigest())

    def view():
        assert choose(action="keep_current")["ok"]
        return v["study_aids"]

    def act(op,fail=False,**fields):
        role="shelf" if op.endswith(("book","books")) or op=="shelve" else "desk"
        f=next(x for x in v["fixtures"] if x["role"]==role)
        if op=="shelve":
            (root/"saw_shelve").unlink(missing_ok=True)
            (root/"saw_shelve_closing").unlink(missing_ok=True)
        record=choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                      thought="PRIVATE_IDEA",facility=dict(op=op,uid=f["uid"],**fields))
        if fail:
            assert not record["ok"],op
            return
        completed(record,"read" if role=="shelf" else ("computer_type" if op=="file" else "computer_observe"))
        assert (root/("saw_"+op)).read_text()
        if op=="shelve":
            assert (root/"saw_shelve_closing").read_text()=="收起书页"
        print(op,flush=True)
        return view()

    uid="fixture_computer"
    with server(root,env,room):
        assert len(view()["free"])==4
        other=next(x["edition"] for x in v["library"]["titles"] if x["title"]=="Cloud")
        first="shore_01"
        act("lower_book",True,edition=first,slot=5)
        assert act("lower_book",edition=first,slot=2)["low"]=={first:2}
        act("lower_book",True,edition=other,slot=2)
        assert act("open_book",edition=first)["last_pick"]["low_slot"]==2
        assert v["library"]["held"]==first
        act("shelve",edition=first)
        act("pair_books",True,edition=first,beside=first)
        assert act("pair_books",edition=first,beside=other)["pair"]==[first,other]
        act("brace_books")
        assert act("open_book",edition=other)["support"]["editions"]==[first]
        assert not act("free_books")["support"] and v["library"]["held"]==other
        act("shelve",edition=other)
        act("file",folder="trees",title="field",note="PRIVATE_NOTES",next="draft")
        act("desk_copy",folder="trees",draft=1,**ref)
        token=v["folio"]["copies"][uid]["token"]
        assert act("pin_corner",token=token)["pins"][uid]==token
        act("raise_sheet",True,token=token)
        act("erase_detail",True,token=token,region=[5,3,1,1])
        assert not act("unpin_corner",token=token)["pins"]
        assert act("raise_sheet",token=token)["arms"][uid]["desk_clear"]
        assert not act("desk_copy",folder="trees",draft=1,**ref)["arms"][uid]["desk_clear"]
        second=v["folio"]["copies"][uid]["token"]
        act("lower_sheet",True,token=token)
    with server(root,env,room):
        assert view()["arms"][uid]["token"]==token
        assert v["folio"]["copies"][uid]["token"]==second
        assert second in act("file_copy",token=second)["archived"]
        assert not act("lower_sheet",token=token)["arms"]
        assert v["folio"]["copies"][uid]["token"]==token
        act("unfile_copy",True,token=second)
        act("file_copy",token=token)
        assert act("unfile_copy",token=second)["archived"]==[token]
        assert original.read_bytes()==raw
        for private in [token,second,"PRIVATE_","SECRET_BOOK"]:
            assert private not in json.dumps(http("GET","/state"))
            for log in data.glob("*.jsonl"):
                assert private not in log.read_text(), (private,log.name)
        print("AIDS_OK",flush=True)


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
