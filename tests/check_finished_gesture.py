"""Cold-start with synthetic old checkpoints. Neither live state nor a model is used."""
import json
from pathlib import Path
import subprocess
import tempfile
import time

from check_cottage import prepare

PROBE = """extends SceneTree
func _initialize():
    call_deferred("run")
func run():
    var m=load("res://scenes/Main.tscn").instantiate()
    root.add_child(m)
    current_scene=m
    m.autonomy.set_process(false)
    assert(not m.http_bridge._server.is_listening() and not m.data_bridge._scheduled)
    for i in 6:await process_frame
    var s=m.http_bridge._handle_get_state()
    assert(s.active_decision.status=="completed" and s.active_decision.locked)
    assert(s.active_decision.restore_status=="restored_consistent")
    assert(s.current_pose=="idle" and not s.walking and not s.activity_in_progress)
    assert(m.autonomy.current_activity_name=="休息")
    assert(m.character.attention_kind.is_empty() and not m.character._book_prop.visible)
    assert(s.current_item_id==s.active_decision.target_item_id)
    print("RESTED ",s.current_item_id)
    quit()
"""


def check(root):
    env=prepare(root)
    data=root/"data"
    (root/"view.gd").write_text(PROBE)
    for room,kind in [("library","bookshelf"),("studio","easel"),("bedroom","diary")]:
        world=json.loads((data/"world_index.json").read_text())
        layout=json.loads((data/world["rooms"][room]["layout_file"]).read_text())
        item=next(i for i in layout["items"] if i["type"]==kind)
        grid=item["interact_cell"]
        world.update(active_room_id=room, character_pose=dict(room_id=room,grid=grid,yaw_deg=0))
        (data/"world_index.json").write_text(json.dumps(world))
        checkpoint=dict(decision_id="finished-"+kind,source="autonomous_studio",status="completed",
                        target_item_id=item["id"],current_item_id=item["id"],item_id=item["id"],
                        activity_name="旧动作",character_grid=grid,lock_until=time.time()+300,silent_until=0)
        path=data/"active_decision_state.json"
        path.write_text(json.dumps(checkpoint))
        before=path.read_bytes()
        r=subprocess.run(["godot","--headless","--script","res://view.gd","--quit-after","50"],
                         cwd=root,env=env,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,text=True,timeout=45)
        assert not r.returncode and "RESTED "+item["id"] in r.stdout and "ERROR:" not in r.stdout,r.stdout
        assert before==path.read_bytes() and not (data/"life_journal.jsonl").exists()
        print(kind,"finished, inactive, lock preserved")
    print("RESTORE_OK")


if __name__=="__main__":
    with tempfile.TemporaryDirectory() as folder:
        check(Path(folder).resolve())
