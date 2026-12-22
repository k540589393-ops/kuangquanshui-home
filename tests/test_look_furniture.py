"""Per-room finishes on generated fixtures only. Never start a real residence."""
import json
import os
from pathlib import Path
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
const INDEX := "res://data/world_index.json"

func _initialize() -> void:
    call_deferred("run")

func read(path: String) -> Dictionary:
    return JSON.parse_string(FileAccess.get_file_as_string(path))

func sig(model: Node3D) -> Array:
    var arrays: Array = model.get_node("MatteMesh").mesh.surface_get_arrays(0)
    return [hash(arrays[Mesh.ARRAY_VERTEX]), hash(arrays[Mesh.ARRAY_COLOR])]

func canvas(model: Node3D) -> Array:
    var a: Array = model.get_node("MatteMesh").mesh.surface_get_arrays(0)
    var colors := []
    for i in a[Mesh.ARRAY_VERTEX].size():
        var pos: Vector3 = a[Mesh.ARRAY_VERTEX][i]
        if pos.y >= .7 and is_equal_approx(pos.z,.8) and a[Mesh.ARRAY_NORMAL][i].z > .9:
            colors.append(a[Mesh.ARRAY_COLOR][i])
    assert(Color.MAGENTA in colors)
    return colors

func run() -> void:
    var world := read(INDEX)
    var main := read("res://data/room_layout.json")
    var room := RoomBuilder.new()
    room.use_connected_shell = true
    root.add_child(room)
    room.build_from_layout(main)
    var views := Neighbors.new()
    root.add_child(views)
    assert(views.sync("main_room", main))
    var cat := room.cat_mesh()
    var sofa: Node3D = room._item_nodes.lounge_sofa.get_node("MeshPivot/LoungeSofa")
    var rug: Node3D = room._item_nodes.rug.get_node("MeshPivot/Rug")
    var collider := sofa.get_node("../../ClickCollider")
    var custom: Mesh = room._item_nodes.custom.get_node("MeshPivot/CustomVoxelItem/MatteMesh").mesh
    var easel := views.get_node("View_studio/Item_easel/Easel")
    var detached: Mesh = views.get_node("View_studio/Item_carving/CustomVoxelItem/MatteMesh").mesh
    var pixels := canvas(easel)
    var bench := views.get_node("View_studio/Item_paint_bench/PaintBench")
    var studio_mesh: Mesh = bench.get_node("MatteMesh").mesh
    var originals := [sig(sofa), sig(rug), sig(bench)]
    var styles := {"main_room":{"base":"walnut"}}
    views.set_furnishings(styles)
    assert(studio_mesh == bench.get_node("MatteMesh").mesh)
    var silhouettes := [[],[],[]]
    for rid in Neighbors.ROOMS:
        styles[rid] = {"base":"sea"}
    var basket_view := {"available":true,"collab":{"request":{"kind":"deliver"}}}
    views.set_kitchen_view(basket_view)
    var basket := views.get_node("View_kitchen/Item_stove/Stove/PrepBasket")
    basket.set_meta("landing", true)
    for base in ["sea","walnut","sherbet","midnight"]:
        for rid in styles:
            styles[rid].base = base
        room.set_furnishings(styles)
        views.set_furnishings(styles)
        assert(views.get_node("View_kitchen/Item_stove/Stove/PrepBasket") == basket and basket.has_meta("landing"))
        assert(room.cat_mesh() == cat and sofa.get_node("../../ClickCollider") == collider)
        assert(room._item_nodes.custom.get_node("MeshPivot/CustomVoxelItem/MatteMesh").mesh == custom)
        assert(views.get_node("View_studio/Item_carving/CustomVoxelItem/MatteMesh").mesh == detached)
        assert(canvas(easel) == pixels and room.current_layout == main)
        assert(rug.scale.y < .25 and sofa.position == Vector3.ZERO)
        for index in 3:
            var model: Node3D = [sofa, rug, bench][index]
            var geometry: int = sig(model)[0]
            assert(geometry not in silhouettes[index])
            silhouettes[index].append(geometry)
        var before: Mesh = sofa.get_node("MatteMesh").mesh
        room.set_furnishings(styles)
        assert(sofa.get_node("MatteMesh").mesh == before)
    var dyes := []
    for pat in ["plain", "stripe", "wave", "star"]:
        styles.main_room = {"base":"sea","colors":["#903764","#62b669","#cffc44"],"pattern":pat}
        room.set_furnishings(styles)
        var dye: int = sig(rug)[1]
        assert(dye != originals[1][1] and dye not in dyes)
        dyes.append(dye)
    var prior := sig(sofa)
    styles.main_room.colors = ["#234264","#ff4021","#feac54"]
    room.set_furnishings(styles)
    var selected := sig(sofa)
    assert(prior[0] == selected[0] and prior[1] != selected[1])
    room.update_item_state("lounge_sofa", {"active":true})
    sofa = room._item_nodes.lounge_sofa.get_node("MeshPivot/LoungeSofa")
    assert(sig(sofa) == selected and room.get_item_state("lounge_sofa").active)
    views.set_furnishings(styles)
    var incoming := read("res://data/rooms/studio.json")
    world.active_room_id = "studio"
    var f := FileAccess.open(INDEX, FileAccess.WRITE)
    f.store_string(JSON.stringify(world))
    f.close()
    assert(views.sync("studio", incoming))
    assert(sig(views.get_node("View_main_room/Item_lounge_sofa/LoungeSofa")) == selected)
    room.active_room_id = "studio"
    room.build_from_layout(incoming)
    assert(sig(room._item_nodes.paint_bench.get_node("MeshPivot/PaintBench")) == sig(bench))
    room.update_item_state("easel", {"active":true,"painting_progress":1.0})
    var active := room.get_node("Items/Item_easel/MeshPivot/Easel")
    room.set_furnishings({})
    assert(canvas(active) == pixels and room.get_item_state("easel").active)
    assert(sig(room._item_nodes.paint_bench.get_node("MeshPivot/PaintBench")) == originals[2])
    views.set_kitchen_view({})
    assert(not views.has_node("View_kitchen/Item_stove/Stove/PrepBasket"))
    var stove := VoxelFurnitureLibrary.build_item({"type":"stove"}, {}, {"base":"midnight"})
    assert(sig(views.get_node("View_kitchen/Item_stove/Stove")) == sig(stove))
    stove.free()
    for legacy in ["classic","upgraded"]:
        VoxelFurnitureLibrary.visual_style = legacy
        var old := VoxelFurnitureLibrary.build_item({"type":"rug"})
        var height := old.scale.y
        var original := sig(old)
        VoxelFurnitureLibrary.refinish(old, {"type":"rug"}, {}, {"base":"midnight"})
        assert(old.scale.y == height and sig(old) != original)
        VoxelFurnitureLibrary.refinish(old, {"type":"rug"}, {}, {"base":"sea"})
        assert(old.scale.y == height and sig(old) == original)
        old.free()
    room.free()
    views.free()
    print("FURNITURE_OK")
    quit()
'''


class LookFurnitureTest(unittest.TestCase):
    def test_furniture(self):
        world, layouts = home_rooms.build_home(home_rooms.example_layout())
        layouts["main_room"]["items"].append(
            {"id": "custom", "type": "custom", "grid": [0, 0], "voxels": [[0, 0, 0, "#ffbe44"]]})
        layouts["studio"]["items"].append(
            {"id": "carving", "type": "world_module", "grid": [0, 0], "voxels": [[0, 0, 0, "#ad6b46"]]})
        layouts["studio"]["items"][0].update(painting_progress=1.0,
            pixel_grid=[["#ff00ff", "#ad6b46", "#ffbe44", "#99dbc6"] * 2] * 8)
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "fixture"
            (project / "data/rooms").mkdir(parents=True)
            (project / "data/world_index.json").write_text(json.dumps(world))
            for rid, layout in layouts.items():
                (project / "data" / world["rooms"][rid]["layout_file"]).write_text(json.dumps(layout))
            # No entry scene, bridges, real data or autoloads in this fixture.
            (project / "project.godot").write_text("config_version=5\n")
            shutil.copytree(ROOT / "shaders", project / "shaders")
            shutil.copytree(ROOT / "scripts/voxel", project / "scripts/voxel",
                            ignore=shutil.ignore_patterns("cat_life.gd*", "appearance_view.gd*"))
            shutil.copyfile(ROOT / "scripts/character/room_grid_pathfinder.gd", project / "pathfinder.gd")
            (project / "probe.gd").write_text(PROBE)
            for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "80"]):
                run = subprocess.run([os.environ.get("GODOT_BIN", "godot"), "--headless", *args],
                    cwd=project, env={"HOME": tmp, "PATH": os.environ["PATH"], "KQS_ROOM_URL": "http://127.0.0.1:1"},
                    capture_output=True, text=True, timeout=60)
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertNotIn("ERROR:", run.stderr, run.stdout + run.stderr)
            self.assertIn("FURNITURE_OK", run.stdout, run.stdout)


if __name__ == "__main__":
    unittest.main()
