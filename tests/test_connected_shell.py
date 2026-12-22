"""Build only an invented floor plan. No scheduler, controller, data or network."""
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
const Shell := preload("res://scripts/voxel/connected_shell.gd")
func _initialize() -> void:
    call_deferred("run")

func run() -> void:
    var input = JSON.parse_string(FileAccess.get_file_as_string("res://fixture.json"))
    var origins := {}
    for id in input.layouts:
        var raw = input.rooms[id].world_origin
        origins[id] = Vector3(raw[0], raw[1], raw[2])
    var shell := Shell.new()
    root.add_child(shell)
    var start := Time.get_ticks_msec()
    var before: Dictionary = input.duplicate(true)
    shell.build(input.layouts, origins)
    print("wall build ms ",Time.get_ticks_msec()-start)
    assert(before == input)
    var doors := 0
    var walls := {}
    assert(shell.find_children("*", "CollisionObject3D", true, false).is_empty())
    for rid in input.layouts:
        assert(shell.find_children("Print_" + rid, "MeshInstance3D", true, false).size() == 1)
    for wall in shell._walls:
        var normal: Vector3 = wall.normal
        var along := Vector3.UP.cross(normal)
        var faces := PackedVector3Array()
        for part in wall.upper.get_parent().find_children("*", "MeshInstance3D", true, false):
            faces.append_array(part.mesh.get_faces())
        for index in wall.length:
            # Check the actual mesh as well as both ends of the doorway graph.
            for h in [0.2, 1.4, 2.0]:
                var a := Vector3(index + 0.5, h, -0.5)
                var b := Vector3(index + 0.5, h, 0.5)
                var solid := false
                for j in range(0, faces.size(), 3):
                    if Geometry3D.segment_intersects_triangle(a, b, faces[j], faces[j+1], faces[j+2]) != null:
                        solid = true
                        break
                assert(solid == (index not in wall.openings))
            var middle := Vector3i(((wall.start + along * (index + 0.5)) * 2.0).round())
            assert(not walls.has(middle))
            walls[middle] = true
        for opening in wall.openings:
            assert(wall.outer == 0)
            var threshold: Vector3 = wall.start + along * (opening + 0.5)
            for i in 2:
                var room: String = wall.rooms[i]
                var center: Vector3 = threshold + normal * (0.5 if i == 0 else -0.5) - origins[room]
                var found := false
                for door in input.layouts[room].doorways:
                    if door.room_id == wall.rooms[1-i]:
                        found = center.is_equal_approx(Vector3(door.cell[0]+0.5,0,door.cell[1]+0.5))
                assert(found)
            doors += 1
    assert(doors == 12)
    assert(shell.entry != null and shell.entry.get_parent().name == "Upper")
    assert(shell.entry.global_basis.z.dot(Vector3.RIGHT) > .99)
    var west = origins.gallery
    assert(shell.entry.global_position.x > west.x and shell.entry.global_position.x < west.x + .30)
    assert(shell.entry.global_position.z > west.z and shell.entry.global_position.z < west.z + 7)
    var cam := Vector3(24, 18, 23)
    for wall in shell._walls:
        shell.update_cutaway(cam, Vector3.ZERO, true)
        var visible: bool = wall.upper.visible
        shell.update_cutaway(-cam, Vector3.ZERO, true)
        if wall.outer:
            assert(visible != wall.upper.visible)
        else:
            assert(not visible and not wall.upper.visible)
            var side: Vector3 = wall.normal
            shell.update_cutaway(wall.start + side * 10.0, wall.start + side * 2.0, false)
            assert(wall.upper.visible)
            shell.update_cutaway(wall.start - side * 10.0, wall.start + side * 2.0, false)
            assert(not wall.upper.visible)
    var count := shell.get_child_count()
    shell.build(input.layouts, origins)
    assert(count == shell.get_child_count() and before == input)
    print("CONNECTED_SHELL_OK")
    quit()
'''


class ConnectedShellTest(unittest.TestCase):
    def test_shared_openings_and_rotating_cutaway(self):
        world, layouts = home_rooms.build_home(home_rooms.example_layout())
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "shell"
            (p / "scripts/voxel").mkdir(parents=True)
            (p / "shaders").mkdir()
            (p / "project.godot").write_text("config_version=5\n")
            for name in ["connected_shell", "cottage", "shell_finish", "suite_shell", "zone_floor", "home_zones", "veranda", "voxel_mesh_builder"]:
                path = Path("scripts/voxel") / (name + ".gd")
                shutil.copyfile(ROOT / path, p / path)
            for shader in ["shaders/voxel_sunny_bright.gdshader", "shaders/cottage_sun.gdshader"]:
                shutil.copyfile(ROOT / shader, p / shader)
            (p / "probe.gd").write_text(PROBE)
            (p / "fixture.json").write_text(json.dumps(dict(layouts=layouts, rooms=world["rooms"])))
            for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "60"]):
                result = subprocess.run(
                    [os.environ.get("GODOT_BIN", "godot"), "--headless", *args],
                    cwd=p, env={"HOME": tmp, "PATH": os.environ["PATH"]},
                    capture_output=True, text=True, timeout=50,
                )
                self.assertEqual(result.returncode, 0, result.stdout + result.stderr)
                self.assertNotIn("ERROR:", result.stderr, result.stderr)
            self.assertIn("CONNECTED_SHELL_OK", result.stdout, result.stdout)


if __name__ == "__main__":
    unittest.main()
