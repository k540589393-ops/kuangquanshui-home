"""Window rendering and optional sound in a disposable, offline household."""
from pathlib import Path
import tempfile
from facility_home import setup
from check_room_roundtrip import server

PROBE="""
    root.size=Vector2i(1440,900)
    main.desktop_mode.set_mode(0)
    main._sync_desktop_toolbar()
    var clock=main.home_clock
    var sound=clock.ambience
    var outside=clock.Outside
    var s=main.objects._state.duplicate(true)
    var here=main.character.global_position
    var w=outside.forecast({"year":2026,"month":12,"day":25,"hour":15})
    assert(w.holiday=="圣诞节" and w.season=="冬")
    var day=outside.street(w,false,false)
    var plain=w.duplicate()
    plain.holiday=""
    var other=outside.street(plain,false,false)
    assert(day.get_child(0).mesh.get_faces().size()>other.get_child(0).mesh.get_faces().size())
    day.free()
    other.free()
    for spec in [["春","晴",false,"花"],["夏","晴",true,"萤"],["秋","云",false,"叶"],["冬","雪",true,"雪"],["夏","雨",false,"雨"]]:
        var pane=outside.street({"season":spec[0],"weather":spec[1]},spec[2],false)
        root.add_child(pane)
        var drift=pane.get_node("Drift")
        assert(drift.kind==spec[3])
        drift._process(.08)
        assert(drift.age>0)
        assert(drift.multimesh.instance_count<=16)
        pane.free()
    var point=clock.get_global_transform()*Vector2(24,22)
    if FileAccess.file_exists("res://on"):
        assert(sound.enabled)
        assert(clock.activate(point) and not sound.enabled)
        FileAccess.open("res://off",FileAccess.WRITE).store_string("ok")
    else:
        assert(not sound.enabled and not sound.playing and sound.stream==null)
        assert(clock.activate(point) and sound.enabled)
        sound.listen({"weather":"雨"},false)
        for i in 48:
            if sound.is_processing(): sound._process(.01)
        var wave=sound.stream
        assert(sound.playing and wave.loop_end==96000 and wave.data.size()==192000)
        var raw=wave.data
        assert(raw.decode_s16(0)==0 and raw.decode_s16(191998)==0)
        assert(raw.decode_s16(12000)!=0)
        sound.listen({"weather":"雨"},true)
        assert(not sound.playing)
        sound.listen({"weather":"晴"},false)
        assert(sound.stream==null and sound.is_processing())
        sound.listen({},true)
        assert(not sound.playing and not sound.is_processing())
        FileAccess.open("res://on",FileAccess.WRITE).store_string("ok")
    assert(here==main.character.global_position and s==main.objects._state)
"""

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve()
    data,env,room,*_=setup(root,PROBE,"")
    for name in ("on","off"):
        with server(root,env,room):
            assert (root/name).is_file()
        assert "ERROR:" not in (root/"run.log").read_text()
    print("SEASON_OK")
