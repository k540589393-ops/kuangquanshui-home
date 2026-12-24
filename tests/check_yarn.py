"""An isolated cat crossing a floor toy, and a second process reading its save."""
from pathlib import Path
import tempfile
from facility_home import setup
from check_room_roundtrip import server

PROBE="""
    var cat=main.lounge.cat
    cat.refresh()
    var ball=cat.yarn
    var where=main.character.global_position
    assert(ball.position!=ball.OUT and is_instance_valid(ball.mesh))
    if FileAccess.file_exists("res://bumped"):
        assert(ball.turns==1)
        var saved=FileAccess.get_file_as_string("res://bumped")
        assert(ball.position.distance_to(str_to_var(saved))<.001)
        FileAccess.open("res://loaded",FileAccess.WRITE).store_string("ok")
    else:
        var start=ball.position
        assert(not ball.touch(cat,Vector2.LEFT))
        var dir=cat._center(cat._cell(start))-cat._center(cat._home)
        cat._pos=start-dir*.36
        cat._steps.assign([cat._cell(start)])
        cat._move(.07)
        assert(ball.turns==1 and start.distance_to(ball.position)>.24)
        assert(cat._nav.is_walkable(cat._cell(ball.position)))
        assert(not ball.touch(cat,dir) and cat.view().label.contains("毛线球"))
        cat._present()
        var first=ball.mesh.global_position
        ball.age=.72
        cat._present()
        assert(first.distance_to(ball.mesh.global_position)>.23)
        cat._save()
        FileAccess.open("res://bumped",FileAccess.WRITE).store_string(var_to_str(ball.position))
    assert(where==main.character.global_position and main.autonomy.last_execution_fact.is_empty())
"""

with tempfile.TemporaryDirectory() as tmp:
    root=Path(tmp).resolve()
    data,env,room,*_=setup(root,PROBE,"")
    for name in ("bumped","loaded"):
        with server(root,env,room):
            assert (root/name).is_file()
        assert "ERROR:" not in (root/"run.log").read_text()
    print("YARN_OK")
