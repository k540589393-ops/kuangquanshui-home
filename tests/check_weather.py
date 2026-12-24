"""Simulated day changes and a moved planter in a disposable household."""
import tempfile
from pathlib import Path
from facility_home import setup
from check_room_roundtrip import server

PROBE = """
    var outside=main.objects.Outside
    var places=main.objects.fixtures()
    var uid="fixture_potted_plant"
    var s=main.objects._state.duplicate(true)
    var t=1800000000
    var w=outside.forecast({"month":3,"day":1,"year":2026,"hour":10})
    assert(w.season=="春" and outside.view(s,places,w,t).bird=="")
    s.garden.pots[uid]={"id":"trial","since":t,"age":172800,"water":60000,"seed":"金盏菊"}
    for day in range(1,29):
        w=outside.forecast({"month":3,"day":day,"year":2026,"hour":10})
        if outside.view(s,places,w,t).bird!="": break
    assert(outside.view(s,places,w,t).bird==w.day)
    var held=s.duplicate(true)
    held.small_tools={"pot":{"home":uid,"at":"手中"}}
    assert(outside.view(held,places,w,t).bird=="")
    main.home_clock.sky=w
    main.home_clock.sky_source=func():return w
    s.garden.pots[uid].since=int(Time.get_unix_time_from_system())
    outside.sync(main,s,places)
    assert(main.find_child("Street",true,false)!=null)
    var original=s.duplicate(true)
    var sample=w.duplicate()
    assert(main.objects._save(original))
    var sill=places.fixture_window
    assert(not outside.change(main,s,sill,{"token":"yesterday"}))
    var date=w.day
    w.day="2027-01-01"
    assert(not outside.change(main,s,sill,{"token":date}))
    w.day=date
    assert(outside.change(main,s,sill,{"token":w.day}))
    assert(not outside.change(main,s,sill,{"token":w.day}))
    w.day="2026-03-30"
    assert(outside.view(s,places,w,s.bird.at+1800).bird=="")
    w.day="2026-03-01"
    assert(outside.view(s,places,w,s.bird.at+86400).bird=="")
    assert(s.garden.photos.is_empty())
    main.home_clock.sky=sample
    main._next_clock_poll=Time.get_ticks_msec()+60000
    for i in range(1,13):
        var a=outside.forecast({"month":i,"day":1,"hour":9})
        assert(a==outside.forecast({"month":i,"day":1,"hour":9}))
        var node=outside.street(a,false,true)
        node.free()
"""

with tempfile.TemporaryDirectory() as folder:
    root=Path(folder)
    data,env,room,visible,choose,completed,http=setup(root,PROBE,"watch_bird")
    with server(root,env,room):
        assert choose(action="keep_current")["ok"]
        f=next(x for x in visible["fixtures"] if x["role"]=="sill")
        token=visible["outside"]["bird"]
        assert token
        choice=dict(action="daily_activity",room_id=f["room_id"],item_id=f["item_id"],
                    facility=dict(op="watch_bird",uid=f["uid"],token=token))
        completed(choose(**choice),"paint_inspect")
        assert not choose(**choice)["ok"]
        assert visible["outside"]["bird"]==""
        assert "outside" not in http("GET","/state")
        print("WEATHER_OK")
