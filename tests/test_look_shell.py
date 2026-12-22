"""Exercise only a HouseView in a temporary project with invented rooms."""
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
const House := preload("res://scripts/voxel/house_view.gd")
var house := House.new()

func _initialize() -> void:
    call_deferred("run")

func cut() -> Array:
    var state := []
    for w in house.shell._walls:
        state.append([w.start, w.normal, w.length, w.rooms, w.openings, w.upper.visible])
    return state

func floor_pixels(rid: String) -> PackedByteArray:
    var board = house.shell.get_node("Floor_" + rid + "/InlaidFloor")
    return board.material_override.albedo_texture.get_image().get_data()

func check_doors() -> void:
    var count := 0
    for w in house.shell._walls:
        if w.openings.is_empty():
            continue
        for opening in w.openings:
            count += 1
            for part in w.upper.get_parent().find_children("*", "MeshInstance3D", true, false):
                var triangles = part.mesh.get_faces()
                for offset in [0.01, 0.50, 0.99]:
                    for height in [0.05, 1.4, 2.20]:
                        var a := Vector3(opening + offset, height, -0.5)
                        var b := Vector3(opening + offset, height, 0.5)
                        for j in range(0, triangles.size(), 3):
                            assert(Geometry3D.segment_intersects_triangle(
                                a, b, triangles[j], triangles[j+1], triangles[j+2]) == null)
    assert(count == 12)

func run() -> void:
    root.add_child(house)
    var live = JSON.parse_string(FileAccess.get_file_as_string("res://data/room_layout.json"))
    var styles := {"study":{"base":"barn"}, "library":{"base":"lattice"}, "studio":{"base":"alcove"}}
    house.set_architecture(styles)
    assert(house.sync("main_room", live, true))
    var layouts := house.neighbors.layouts.duplicate(true)
    var furniture := house.neighbors.get_children()
    var rectangles := house.rectangles()
    house.shell.update_cutaway(Vector3(14,18,23), house.center(), false)
    var before := cut()
    var original := floor_pixels("main_room")
    var study := floor_pixels("study")
    var camera := house.fit(32, -45, 1.5, 20)
    var patterns := []
    styles.main_room = {"base":"sea", "colors":["#A9CEB2","#2B4846","#EB9484"]}
    for pat in ["plain","stripe","wave","star"]:
        styles.main_room.pattern = pat
        house.set_architecture(styles)
        var pixels := floor_pixels("main_room")
        assert(original != pixels and pixels not in patterns)
        patterns.append(pixels)
        assert(floor_pixels("study") == study and cut() == before)
        assert(house.neighbors.get_children() == furniture and house.neighbors.layouts == layouts)
        assert(camera == house.fit(32, -45, 1.5, 20) and house.rectangles() == rectangles)
        var finishes = house.shell._finishes
        assert(finishes.study.base == "barn" and finishes.library.base == "lattice")
        assert(finishes.studio.base == "alcove" and finishes.bedroom.original)
        assert(finishes.main_room.wall == Color("#A9CEB2") and finishes.main_room.trim == Color("#2B4846"))
        assert(finishes.main_room.floor_color == Color("#EB9484"))
    var wall = house.shell._walls.front().upper
    house.set_architecture(styles.duplicate(true))
    assert(wall == house.shell._walls.front().upper)
    for i in house.ROOMS.size():
        styles[house.ROOMS[i]] = {"base":["barn","lattice","alcove","sea"][i%4]}
    house.set_architecture(styles)
    assert(cut() == before and house.shell.find_children("*", "CollisionObject3D", true, false).is_empty())
    check_doors()
    assert(house.sync("main_room", live, true, true))
    assert(house.shell._finishes.library.base == "lattice")
    house.set_architecture({})
    assert(floor_pixels("main_room") == original and floor_pixels("study") != study)
    assert(house.neighbors.layouts == layouts)
    print("LOOK_SHELL_OK")
    quit()
'''


class LookShellTest(unittest.TestCase):
    def test_mixed_architecture_and_original(self):
        world, layouts = home_rooms.build_home(home_rooms.example_layout())
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "fixture"
            (p / "data/rooms").mkdir(parents=True)
            (p / "data/world_index.json").write_text(json.dumps(world))
            for rid, room in layouts.items():
                (p / "data" / world["rooms"][rid]["layout_file"]).write_text(json.dumps(room))
            for folder in ("scripts", "shaders"):
                shutil.copytree(ROOT / folder, p / folder)
            (p / "project.godot").write_text("config_version=5\n")
            (p / "probe.gd").write_text(PROBE)
            for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "60"]):
                result = subprocess.run(
                    [os.environ.get("GODOT_BIN", "godot"), "--headless", *args],
                    cwd=p, env={"HOME": tmp, "PATH": os.environ["PATH"], "KQS_ROOM_URL": "http://127.0.0.1:1"},
                    capture_output=True, text=True, timeout=60,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("ERROR:", result.stderr, result.stdout + result.stderr)
            self.assertIn("LOOK_SHELL_OK", result.stdout, result.stdout)


if __name__ == "__main__":
    unittest.main()
