"""Only explicit consent at a valid entrance. No person can access private rooms."""
import tempfile
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server

PROBE = """
    var lib=main.objects.Visitors
    var w=main.home_clock.sky
    main.home_clock.sky_source=func():return w
    w.day="2026-03-16"
    w.hour=9
    main._next_clock_poll=Time.get_ticks_msec()+120000
    var s=main.objects._state.duplicate(true)
    var now=int(Time.get_unix_time_from_system())
    var f=main.objects.fixtures().fixture_photo_wall
    var count=0
    var post={}
    for hour in [9,14,18]:
        w.hour=hour
        var state=s.duplicate(true)
        state.erase("visitors")
        var g=lib.view(main,state,w,now).guest
        lib.sync(main,state)
        var entry=main._house.shell.entry
        var node=main._house.shell.get_node("Caller")
        assert(entry.to_local(node.global_position).z<0 and not (node is CollisionObject3D))
        main.company.mode="dnd"
        assert(lib.view(main,state,w,now).is_empty())
        lib.sync(main,state)
        assert(not main._house.shell.has_node("Caller"))
        main.company.mode="available"
        var order={"op":"greet_guest","token":g.id}
        var saved_day=w.day
        w.day="2027-01-01"
        assert(not lib.change(main,state,f,order))
        w.day=saved_day
        assert(not lib.change(main,state,{"role":"gallery","room_id":"bedroom"},order))
        assert(lib.change(main,state,f,order))
        assert(not lib.view(main,state,w,now+1810).has("guest"))
        order.op="admit_guest"
        assert(not lib.change(main,state,f,order))
        order.share=true
        if g.name=="邮差":
            assert(not lib.change(main,state,f,order))
            order.op="take_parcel"
            assert(lib.change(main,state,f,order))
            assert(not lib.change(main,state,f,order))
            assert(state.visitors.cards.size()==1)
            post=state.visitors.duplicate(true)
        else:
            count+=1
            assert(lib.change(main,state,f,order))
            lib.sync(main,state)
            assert(entry.to_local(main._house.shell.get_node("Caller").global_position).z>0)
            order.op="offer_water"
            assert(lib.change(main,state,f,order))
            assert(not lib.change(main,state,f,order))
            order.op="see_off"
            assert(lib.change(main,state,f,order))
            assert(not lib.view(main,state,w,now+5).has("guest"))
    assert(count==2)
    var old=FileAccess.file_exists("res://post.json")
    if not old:
        var saved=FileAccess.open("res://post.json",FileAccess.WRITE)
        saved.store_string(JSON.stringify(post))
        saved.close()
    else:
        var previous=JSON.parse_string(FileAccess.get_file_as_string("res://post.json"))
        w.hour=int(previous.last.id.right(2))
        assert(not lib.change(main,{"visitors":previous},f,{"op":"take_parcel","token":previous.last.id}))
    for hour in [9,14,18]:
        w.hour=hour
        if lib.GUESTS[(w.day.hash()+[9,14,18].find(hour))%3]=="邻居": break
"""

with tempfile.TemporaryDirectory() as folder:
    root=Path(folder)
    data,env,room,visible,choose,completed,http=setup(root,PROBE,"admit_guest")
    with server(root,env,room):
        assert choose(action="keep_current")["ok"]
        f=next(x for x in visible["fixtures"] if x["role"]=="gallery")
        guest=visible["visitors"]["guest"]
        assert guest["name"]=="邻居"
        def use(op,**fields):
            return choose(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                          facility=dict(uid=f["uid"],op=op,token=guest["id"],**fields))
        assert not use("admit_guest",share=True)["ok"]
        completed(use("greet_guest"),"read")
        completed(use("admit_guest",share=True),"read")
        completed(use("offer_water"),"inspect_low")
        completed(use("see_off"),"read")
        assert "visitors" not in http("GET","/state")
    with server(root,env,room):
        assert choose(action="keep_current")["ok"]
        assert "guest" not in visible["visitors"]
        assert visible["visitors"]["relations"]["邻居"]==dict(visits=1,hosted=1)
        print("VISITS_OK")
