"""Synthetic display items, including restoration from the ledger with no player action."""
import tempfile
from pathlib import Path

from check_room_roundtrip import server
from facility_home import setup

PROBE = """
    var obj=main.objects
    var uid="fixture_display_case"
    var base=main._house.neighbors._views.gallery.get_node("Item_display_case/DisplayCase")
    var next=obj._state.duplicate(true)
    if next.objects.is_empty():
        assert(base.get_node("WhaleStatue").visible and not base.has_node("Exhibits"))
        assert(obj._make(next,"色卡","PRIVATE","fixture_storage_box",2,"resident"))
        assert(obj._save(next))
        assert(not base.has_node("Exhibits"))
        next=obj._state.duplicate(true)
        assert(obj._make(next,"书签","PUBLIC","hand",0,"resident"))
        var oid=next.objects.keys().back()
        var f=obj.fixtures()[uid]
        var order={"object_id":oid,"op":"show","slot":2}
        assert(not obj._change(next,f,order))
        order.share=true
        assert(obj._change(next,f,order) and obj._save(next))
    else:
        obj.sync_wall(0.0)
        var exhibit=base.get_node("Exhibits")
        assert(exhibit.get_meta("slots")==["","书签","",""])
        assert(not base.get_node("WhaleStatue").visible)
        assert(obj.visible_items().size()==1)
        var hand={"object_id":obj.visible_items()[0].id,"op":"take"}
        assert(obj._change(next,obj.fixtures()[uid],hand) and obj._save(next))
        assert(base.get_node("WhaleStatue").visible and not base.has_node("Exhibits"))
        var wrapper=Node3D.new()
        var pivot=Node3D.new()
        pivot.name="MeshPivot"
        wrapper.add_child(pivot)
        var custom=VoxelFurnitureLibrary.build_item({"type":"custom","voxels":[[0,0,0,"#206199"],[6,2,8,"#FFF5DA",true]]})
        pivot.add_child(custom)
        var kinds=["书签","木料","便签","色卡","","书签","","木料"]
        obj.Exhibits.mount(wrapper,kinds)
        var shelf=custom.get_node("Exhibits")
        assert(shelf.position.y>0.29 and shelf.get_meta("slots")==kinds)
        obj.Exhibits.mount(wrapper,kinds)
        assert(shelf==custom.get_node("Exhibits"))
        obj.Exhibits.mount(wrapper,[])
        assert(not custom.has_node("Exhibits"))
        wrapper.free()
"""


def check(root):
    _, env, room, _, _, _, _ = setup(root, PROBE, "show")
    for _ in range(2):
        with server(root, env, room):
            pass


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        check(Path(tmp).resolve())
    print("DISPLAY_OK")
