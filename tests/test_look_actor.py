"""Render-layer regression in a disposable, actor-only Godot project."""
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

func shape(joint: Node3D) -> int:
	var part: MeshInstance3D = joint.get_node("Limb").get_child(0)
	var vertices: PackedVector3Array = part.mesh.surface_get_arrays(0)[Mesh.ARRAY_VERTEX]
	assert(vertices.size() > 0)
	return hash(vertices)

func pigment(joint: Node3D) -> int:
	var part: MeshInstance3D = joint.get_node("Limb").get_child(0)
	var colors: PackedColorArray = part.mesh.surface_get_arrays(0)[Mesh.ARRAY_COLOR]
	assert(colors.size() > 0)
	return hash(colors)

func run() -> void:
	var a := VoxelCharacter.new()
	a.set_appearance("pixel", "cape")
	root.add_child(a)
	assert(a._person == "pixel" and a._outfit == "cape")
	a.set_activity_pose("read", "……")
	a.set_face_expression_override("speak")
	a._anim_time = 1.2
	a._animate_limbs(0.016)
	var book := a._book_prop
	var hand := a._right_arm
	var tool: Node3D = a._utensils.cook
	var offset := hand.global_transform
	var mount := book.global_transform
	var faces := {}
	var coats := {}
	for person in ["sea","pixel","clay"]:
		for clothes in ["apron","toggle","cape"]:
			var previous := a._person
			var head := a._head_pivot.get_node("Limb")
			a.set_appearance(person, clothes)
			if previous == person:
				assert(head == a._head_pivot.get_node("Limb"))
			assert(a._person == person and a._outfit == clothes)
			assert(a._right_arm == hand and hand.global_transform == offset)
			assert(a._book_prop == book and book.visible and book.global_transform == mount)
			assert(a._utensils.cook == tool and a._anim_time == 1.2)
			assert(a._face_mat.get_shader_parameter("mouth_open") == 0.75)
			assert((a._face_mesh.mesh is ArrayMesh) == (person == "clay"))
			var face := shape(a._head_pivot)
			var coat := shape(a._torso)
			assert(faces.get(person, face) == face and coats.get(clothes, coat) == coat)
			faces[person] = face
			coats[clothes] = coat
	assert(faces.values().count(faces.sea) == 1 and faces.pixel != faces.clay)
	assert(coats.values().count(coats.apron) == 1 and coats.toggle != coats.cape)

	a.set_face_expression_override("")
	a.set_activity_pose("cook", "")
	tool.show()
	a.household_contact = true
	var shoulder := a._right_arm.get_node("Limb")
	var torso := a._torso.get_node("Limb")
	a.set_appearance("pixel","cape")
	assert(a._torso.get_node("Limb") == torso and a._right_arm.get_node("Limb") == shoulder)
	assert(a._current_pose == "cook" and tool.visible and a.household_contact)
	a.set_lip_sync_envelope([0.5], 10.0)
	a._update_lip_sync(0.02)
	var design := {"colors":["#aa3852","#ffb94c","#42bcac"],"pattern":"plain"}
	for pair in [["sea","apron"], ["clay","toggle"], ["pixel","cape"]]:
		a.set_appearance(pair[0], pair[1])
		var head_color := pigment(a._head_pivot)
		var cloth_color := pigment(a._torso)
		var ribbons := []
		var hems := []
		for pattern in ["plain","stripe","wave","star"]:
			design.pattern = pattern
			a.set_appearance(pair[0], pair[1], design, design)
			var h := pigment(a._head_pivot)
			var c := pigment(a._torso)
			# The round head's piped wave changes the geometry, retaining its ink.
			var ribbon := [h, shape(a._head_pivot)]
			assert(h != head_color and ribbon not in ribbons)
			assert(c != cloth_color and c not in hems)
			ribbons.append(ribbon)
			hems.append(c)
			assert(a._face_mat.get_shader_parameter("mouth_open") == 0.5)
			assert(a._lip_sync_elapsed == 0.02 and a.household_contact)
			assert(a._utensils.cook == tool and tool.visible)
	design.colors[0] = "#000000"
	assert(a._outfit_design.colors[0] == "#aa3852")
	a.set_private_use(true)
	a.set_appearance("clay","apron")
	assert(a._private_use and not a.visible and not a._face_mesh.is_visible_in_tree())
	assert(not tool.is_visible_in_tree() and not a._thought_label.is_visible_in_tree())
	a.set_character_style("classic")
	assert(a._private_use and not a.visible and a._face_mesh == null)
	a.set_character_style("upgraded")
	assert(a._private_use and not a.visible and shape(a._head_pivot) == faces.clay)
	a.set_private_use(false)
	assert(a.visible and a._current_pose == "cook")
	a.set_appearance("sea","apron")
	assert(shape(a._head_pivot) == faces.sea and shape(a._torso) == coats.apron)
	a.free()
	print("ACTOR_LOOK_OK")
	quit()
'''


class ActorLookTest(unittest.TestCase):
    def test_nine_combinations_and_custom_looks_keep_contacts_and_privacy(self):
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
            self.assertIn("ACTOR_LOOK_OK", run.stdout)


if __name__ == "__main__":
    unittest.main()
