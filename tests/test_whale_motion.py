"""Measure the moving shoe sole and palm in an isolated articulated character."""
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import unittest


ROOT = Path(__file__).resolve().parents[1]
PROBE = r'''extends SceneTree

func _initialize() -> void:
	call_deferred("run")

const M := preload("res://scripts/character/whale_motion.gd")
var arrivals := 0

func foot(a: VoxelCharacter, i: int, pixel_z := 0.0) -> Vector3:
	var boot := a._motion.boots[i]
	return boot.to_global(boot.get_bone_global_pose(2)*Vector3(0,-M.SHOE,pixel_z*M.CELL))

func palm(a: VoxelCharacter, i: int) -> Vector3:
	var arm := a._motion.sleeves[i]
	return arm.to_global(arm.get_bone_global_pose(1)*Vector3(0,-8*M.CELL,0))

func run() -> void:
	var a := VoxelCharacter.new()
	root.add_child(a)
	a.set_process(false)
	assert(a._long_hair and a._bell_skirt)
	assert(a._bob and a._linen)
	assert(absf(a._head_pivot.position.y - 74*M.UNIT)<0.0001)
	assert(a._face_mat.shader.resource_path.ends_with("tide_face.gdshader"))
	var triangles:=0
	for mesh in preload("res://scripts/character/moon_mesh.gd")._cache.values():
		triangles+=mesh.surface_get_array_index_len(0)/3
	assert(triangles>0 and triangles<12000)
	a.set_appearance("sketch","apron")
	assert(a._studio_bob and a._linen and not a._tail_pivot.visible)
	a.set_appearance("moonhair","moonlace")
	assert(not a._bob and not a._linen)
	var chin := a._head_pivot.position.y
	assert(absf(chin - 64*M.UNIT)<0.0001)
	assert(absf((chin + 69*M.UNIT)/(69*M.UNIT) - 1.93)<0.005)
	assert(a._face_mat.shader.resource_path.ends_with("moon_face.gdshader"))
	a.set_appearance("sea","apron")
	a.scale = Vector3.ONE * 1.14
	a.set_idle_sub_action("breathe_sway",9)
	a._process(1.0/60)
	var still := [foot(a,0),foot(a,1)]
	var head := a._head_pivot.position
	var max_lean := 0.0
	for n in 175:
		a._process(1.0/60)
		# Hair follows the current gaze. Yaw must not accumulate each frame.
		assert(absf(a._hair_back_pivot.rotation.y + 0.56*a._head_pivot.rotation.y)<0.001)
		max_lean = maxf(max_lean,head.distance_to(a._head_pivot.position))
		for i in 2:
			assert(still[i].distance_to(foot(a,i)) < 0.001, str(foot(a,i)))
	assert(max_lean > 0.01)
	assert(a.global_position == Vector3.ZERO)
	a.set_idle_sub_action("hands_clasp_shy",3)
	for n in 90:
		a._process(1.0/60)
	var separation := palm(a,0).distance_to(palm(a,1))
	assert(separation > 0.075 and separation < 0.16,str(separation))
	var hold := palm(a,0)
	a.set_appearance("pixel","toggle")
	assert(hold.distance_to(palm(a,0)) < 0.0001)
	a.set_appearance("sea","apron")
	var dest := Vector3(0,0,7)
	a.arrived_at_destination.connect(func(): arrivals += 1)
	a.walk_along_path([dest])
	var previous := [foot(a,0),foot(a,1)]
	var planted := [false,false]
	var checks := 0
	var ticks := 0
	var high := 0.0
	while a._is_walking and ticks < 320:
		ticks += 1
		a._process(1.0/60)
		for i in 2:
			var center := foot(a,i)
			var low := minf(foot(a,i,-5.0).y,foot(a,i,9.0).y)
			assert(low > -0.001,str([ticks,i,low]))
			high = maxf(high,low)
			var land := absf(center.y)<0.0001 and a._motion._pace>0.9999
			if land and planted[i]:
				assert(previous[i].distance_to(center)<0.002,str([center,previous[i]]))
				checks += 1
			previous[i] = center
			planted[i] = land
	assert(high>0.045 and checks>80 and a.global_position == dest and arrivals == 1)
	for n in 46:
		a._process(1.0/60)
	assert(a._motion.coat.get_bone_pose_scale(2).is_equal_approx(Vector3.ONE))
	assert(foot(a,0).y < 0.001 and foot(a,1).y < 0.001 and a.global_position == dest)
	a.set_activity_pose("watch_cat","")
	for n in 45:
		a._process(1.0/60)
		assert(absf(foot(a,0).y)<0.005)
	assert(a._motion.coat.get_bone_pose_scale(2).y<0.95)
	assert(a._hair_back_pivot.scale.y<0.95)
	a.set_appearance("pixel","toggle")
	assert(a._hair_back_pivot.scale == Vector3.ONE)
	a.set_appearance("sea","apron")
	a.set_activity_pose("paint","")
	a._process(1.0/60)
	for i in 2:
		var arm: Node3D = a._left_arm if i==0 else a._right_arm
		var anchor := arm.to_global(Vector3((2*i-1)*2*M.CELL,-18*M.CELL,0))
		assert(palm(a,i).distance_to(anchor)<0.0001)
	a.set_character_style("classic")
	assert(a._motion==null)
	a.set_character_style("upgraded")
	a.set_activity_pose("idle","")
	a._process(1.0/60)
	assert(is_instance_valid(a._motion.coat) and arrivals==1)
	a.free()
	print("STANCE_OK ",checks," ",high)
	quit()
'''


class MotionTest(unittest.TestCase):
    def test_grounding_flex_and_interaction_anchors(self):
        with tempfile.TemporaryDirectory() as tmp:
            project = Path(tmp) / "probe"
            for folder in ("scripts", "shaders"):
                shutil.copytree(ROOT / folder, project / folder)
            (project / "project.godot").write_text("config_version=5\n")
            (project / "actor.gd").write_text(PROBE, encoding="utf8")
            env = {"HOME": tmp, "PATH": os.environ["PATH"], "KQS_ROOM_URL": "http://127.0.0.1:1"}
            for args in (["--editor", "--import"], ["--script", "actor.gd", "--quit-after", "5"]):
                run = subprocess.run(
                    [os.environ.get("GODOT_BIN", "godot"), "--headless", *args],
                    cwd=project, env=env, capture_output=True, text=True, timeout=60,
                )
                self.assertEqual(run.returncode, 0, run.stdout + run.stderr)
                self.assertNotIn("ERROR:", run.stderr, run.stdout + run.stderr)
            self.assertIn("STANCE_OK", run.stdout)


if __name__ == "__main__":
    unittest.main()
