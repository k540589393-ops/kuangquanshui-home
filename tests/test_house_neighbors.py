"""Exercise the static furniture renderer in a disposable project, without a live bridge."""
from pathlib import Path
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))
import home_rooms


PROBE = r'''extends SceneTree
const Neighbors := preload("res://scripts/voxel/house_neighbors.gd")
const MAIN := "res://data/room_layout.json"
const INDEX := "res://data/world_index.json"
const STUDIO := "res://data/rooms/studio.json"

func _initialize() -> void:
    call_deferred("run")

func read(path: String) -> Dictionary:
    return JSON.parse_string(FileAccess.get_file_as_string(path))

func store(path: String, doc: Dictionary) -> void:
    var f := FileAccess.open(path, FileAccess.WRITE)
    f.store_string(JSON.stringify(doc))
    f.close()

func check_surfaces() -> void:
    var v := VoxelMeshBuilder.new(1.0)
    v.fill_box(-5, -1, 2, 4, 1, 5, Color.RED)
    var box := v.build_mesh_node("Centered", true)
    var mesh: Mesh = box.get_child(0).mesh
    assert(mesh.get_faces().size() == 36)
    assert(mesh.get_aabb() == AABB(Vector3(-5,-1,-2), Vector3(10,3,4)))
    box.free()
    v.clear()
    # A concavity, two colours, an inner matte/emitter boundary and a remote cell.
    v.set_voxel(0,0,0,Color.RED)
    v.set_voxel(1,0,0,Color.RED)
    v.set_voxel(0,0,1,Color.BLUE)
    v.set_voxel(2,0,0,Color.WHITE,true)
    v.set_voxel(9000,0,0,Color.RED)
    var shape := v.build_mesh_node()
    for part in shape.get_children():
        var arrays: Array = part.mesh.surface_get_arrays(0)
        var indices: PackedInt32Array = arrays[Mesh.ARRAY_INDEX]
        var vertices: PackedVector3Array = arrays[Mesh.ARRAY_VERTEX]
        var totals := Vector3.ZERO
        for i in range(0,indices.size(),3):
            var a := vertices[indices[i]]
            var b := vertices[indices[i+1]]
            var c := vertices[indices[i+2]]
            var cross := (b-a).cross(c-a)
            assert(cross.dot(arrays[Mesh.ARRAY_NORMAL][indices[i]]) < -0.99)
            var color: Color = arrays[Mesh.ARRAY_COLOR][indices[i]]
            totals += (Vector3.UP if color.g > 0 else (Vector3.RIGHT if color.r > 0 else Vector3.BACK))*cross.length()/2.0
        assert(totals == (Vector3(15,0,5) if part.name=="MatteMesh" else Vector3(0,6,0)))
    shape.free()

func run() -> void:
    check_surfaces()
    var world := read(INDEX)
    var main := read(MAIN)
    var live := main.duplicate(true)
    live.items[0].name = "Only in live layout"
    var before := live.duplicate(true)
    var v := Neighbors.new()
    root.add_child(v)
    v.position = Vector3(2,3,4)
    var start := Time.get_ticks_msec()
    assert(v.sync("main_room", live))
    print("furniture ms ", Time.get_ticks_msec() - start)
    assert(v.layouts.size() == 9 and v.origins.studio == Vector3(9,0,-6))
    assert(v.position == Vector3(2,3,4) and v.layouts.main_room == before and live == before)
    assert(read(MAIN) == main and read(INDEX) == world)
    assert(v.get_child_count() == 8 and not v.has_node("View_main_room"))
    assert(v.find_children("*", "CollisionObject3D", true, false).is_empty())
    assert(v.find_children("*", "CollisionShape3D", true, false).is_empty())
    assert(v.has_node("View_kitchen/Item_stove") and v.has_node("View_bathroom/Item_washbasin"))
    assert(not v.has_node("View_bathroom/Item_toilet"))
    var studio := v.get_node("View_studio")
    var easel := studio.get_node("Item_easel")
    assert(studio.position == v.origins.studio)
    assert(easel.position == Vector3(5.5,0,2.5))
    assert(easel.basis.is_equal_approx(Basis(Vector3.UP, deg_to_rad(270))))
    assert(easel.get_child(0).position == Vector3(-0.5,0,-0.5))
    assert(studio.has_node("Item_jelly/CustomVoxelItem/MatteMesh"))
    assert(studio.has_node("Item_sculpture/CustomVoxelItem/EmissiveMesh"))
    assert(not studio.has_node("Item_module") and not studio.has_node("Item_unknown"))
    assert(not v.has_changes())
    var kitchen := v.get_node("View_kitchen")
    var kitchen_prop := kitchen.get_node("Item_stove").get_child(0)
    var creation := studio.get_node("Item_jelly/CustomVoxelItem")
    var lamp := Node3D.new()
    lamp.name = "BedsideLamp"
    var bed := v.get_node("View_bedroom/Item_bed")
    bed.add_child(lamp)
    for style in ["classic", "upgraded", "classic", "upgraded"]:
        var previous := easel.get_child(0)
        VoxelFurnitureLibrary.visual_style = style
        assert(v.sync("main_room", live))
        assert(bed.get_child_count() == 2 and bed.get_child(1) == lamp and bed.get_child(0).name == "Bed")
        assert(easel.get_child(0) != previous and easel.get_child(0).position == previous.position)
        assert(studio.get_node("Item_jelly/CustomVoxelItem") == creation)
        assert(kitchen.get_node("Item_stove").get_child(0) == kitchen_prop)
    var library := v.get_node("View_library")
    world.active_room_id = "library"
    store(INDEX, world)
    assert(v.has_changes())
    assert(v.sync("main_room", live) and library.visible and not v.has_node("View_main_room"))
    assert(v.sync("library", read("res://data/rooms/library.json")))
    assert(not library.visible and v.get_node("View_main_room").visible)
    assert(v.get_node("View_studio") == studio and v.layouts.main_room == main)
    world.active_room_id = "main_room"
    store(INDEX, world)
    assert(v.sync("main_room", live) and library.visible and not v.has_node("View_main_room"))
    var edit := read(STUDIO)
    edit.items[0].pixel_grid = []
    for i in 8:
        edit.items[0].pixel_grid.append(["#ff00ff", "#f8ecff", "", "", "", "", "", ""])
    edit.items[0].painting_progress = 1.0
    store(STUDIO, edit)
    assert(v.has_changes() and v.sync("main_room", live))
    assert(v.layouts.studio == edit and v.get_node("View_kitchen") == kitchen)
    assert(v.get_node("View_studio") != studio)
    var painting := v.get_node("View_studio/Item_easel/Easel/MatteMesh")
    assert(Color.MAGENTA in painting.mesh.surface_get_arrays(0)[Mesh.ARRAY_COLOR])
    assert(v.sync("main_room", live, true) and v.get_node("View_kitchen") != kitchen)
    for problem in ["overlap", "old", "unknown", "wrong_floor", "wrong_path", "direction", "offset", "missing"]:
        var damaged := world.duplicate(true)
        match problem:
            "overlap": damaged.rooms.study.world_origin = [0,0,0]
            "old": damaged.rooms.study.erase("world_origin")
            "unknown": damaged.erase("active_room_id")
            "wrong_floor": damaged.rooms.kitchen.floor = 1
            "wrong_path": damaged.rooms.kitchen.layout_file = "../elsewhere.json"
            "missing": damaged.connections.pop_back()
            "direction": damaged.connections[0].bidirectional = false
            "offset": damaged.connections[0].to_cell[1] += 1
        store(INDEX, damaged)
        assert(not v.sync("main_room", live))
        assert(v.get_child_count() == 0 and v.layouts.is_empty() and v.origins.is_empty())
    store(INDEX, world)
    assert(v.has_changes())
    var blocked := main.duplicate(true)
    blocked.items.append({"id":"box", "type":"storage_box", "grid":main.doorways[0].cell})
    assert(not v.sync("main_room", blocked))
    var reversed := live.duplicate(true)
    reversed.doorways[0].side = "south"
    assert(not v.sync("main_room", reversed))
    var stale := live.duplicate(true)
    stale.erase("room_name")
    assert(not v.sync("main_room", stale))
    assert(v.sync("main_room", main))
    var folder := DirAccess.open("res://data/rooms")
    assert(folder.rename("studio.json", "saved.json") == OK)
    assert(folder.create_link("saved.json", "studio.json") == OK)
    assert(v.has_changes() and not v.sync("main_room", main))
    assert(folder.remove("studio.json") == OK)
    assert(folder.rename("saved.json", "studio.json") == OK)
    assert(v.has_changes() and v.sync("main_room", main))
    assert(not v.sync("annex", {}))
    assert(v.get_child_count() == 0 and not v.has_changes())
    v.free()
    print("NEIGHBORS_OK")
    quit()
'''


class HouseNeighborsTest(unittest.TestCase):
    def test_static_views_refresh_and_fallback(self):
        world, layouts = home_rooms.build_home(home_rooms.example_layout())
        layouts["studio"]["items"].extend([
            {"id": "jelly", "type": "custom", "grid": [0, 0], "voxels": [[0, 0, 0, "#abceff"]]},
            {"id": "sculpture", "type": "world_module", "grid": [3, 0], "module": {"path": "invalid.gd"},
             "voxels": [[0, 0, 0, "#ff90ee", True]]},
            {"id": "module", "type": "world_module", "grid": [1, 0], "module": {"path": "invalid.gd"}},
            {"id": "unknown", "type": "unrecognized", "grid": [2, 0]},
        ])
        layouts["bathroom"]["items"].append({"id": "toilet", "type": "toilet", "grid": [3, 3]})
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "fixture"
            (p / "data/rooms").mkdir(parents=True)
            (p / "data/world_index.json").write_text(json.dumps(world))
            for rid, room in layouts.items():
                (p / "data" / world["rooms"][rid]["layout_file"]).write_text(json.dumps(room))
            for path in (p / "data").rglob("*.json"):
                os.utime(path, (1000000000, 1000000000))
            for folder in ["scripts", "shaders", "scenes"]:
                shutil.copytree(ROOT / folder, p / folder)
            for file in ("project.godot", "icon.svg"):
                shutil.copyfile(ROOT / file, p / file)
            (p / "probe.gd").write_text(PROBE)
            for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "80"]):
                result = subprocess.run([os.environ.get("GODOT_BIN", "godot"), "--headless", *args],
                    cwd=p, env={"HOME": tmp, "PATH": os.environ["PATH"], "KQS_ROOM_URL": "http://127.0.0.1:1"},
                    capture_output=True, text=True, timeout=60)
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
            self.assertNotIn("ERROR:", result.stderr, result.stdout + result.stderr)
            self.assertIn("NEIGHBORS_OK", result.stdout, result.stdout)


if __name__ == "__main__":
    unittest.main()
