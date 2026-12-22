"""Regression test for upgraded kawaii face shader and 7 articulated idle micro-animations."""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
GODOT_BIN = os.environ.get("GODOT_BIN", "godot")

GODOT_SCRIPT = r'''extends SceneTree

func _initialize() -> void:
	call_deferred("run")

func run() -> void:
	var ch := VoxelCharacter.new()
	root.add_child(ch)
	ch.set_character_style("upgraded")
	# The pixel shader still receives the full envelope, including the closing frame.
	ch.set_lip_sync_envelope([0.2, 0.5, 0.9], 10.0)
	var levels := []
	for delta in [0.01, 0.1, 0.1, 0.1]:
		ch._update_lip_sync(delta)
		ch._update_face_expression()
		levels.append(snappedf(ch._face_mat.get_shader_parameter("mouth_open"), 0.01))
	ch._blink_eyelids.visible = true
	ch._update_face_expression()
	var blink: float = ch._face_mat.get_shader_parameter("blink_amount")
	ch._blink_eyelids.visible = false
	# The shy mouth must yield to speech, silence and normal resting poses.
	ch.set_idle_sub_action("hands_clasp_shy", 4.0)
	ch._update_face_expression()
	var puff := [ch._face_mat.get_shader_parameter("puff_cheeks")]
	ch.set_lip_sync_envelope([0.5])
	ch._update_lip_sync(0.01)
	ch._update_face_expression()
	puff.append(ch._face_mat.get_shader_parameter("puff_cheeks"))
	ch.set_silent_display(true)
	ch._update_face_expression()
	puff.append(ch._face_mat.get_shader_parameter("puff_cheeks"))
	ch.set_silent_display(false)
	ch.set_idle_sub_action("breathe_sway", 4.0)
	ch._update_face_expression()
	puff.append(ch._face_mat.get_shader_parameter("puff_cheeks"))
	var actions := ch.get_idle_sub_actions()
	var poses := {}
	for act in actions:
		ch.set_idle_sub_action(act, 4.0)
		ch._idle_sub_elapsed = 2.0
		ch._anim_time = 2.0
		ch._animate_limbs(0.016)
		ch._update_face_expression()
		poses[act] = {
			"head_rot": [snappedf(ch._head_pivot.rotation.x, 0.01), snappedf(ch._head_pivot.rotation.y, 0.01), snappedf(ch._head_pivot.rotation.z, 0.01)],
			"left_arm_x": snappedf(ch._left_arm.rotation.x, 0.01),
			"right_arm_x": snappedf(ch._right_arm.rotation.x, 0.01),
			"body_y": snappedf(ch._body_root.position.y, 0.001),
			"body_rot_y": snappedf(ch._body_root.rotation.y, 0.01),
			"idle_happy": ch._idle_face_happy,
			"idle_sleep": ch._idle_face_sleep,
		}

	# Verify idle immediately yields cleanly to sleep & respects silence
	ch.set_idle_sub_action("stretch_yawn", 4.0)
	ch._idle_sub_elapsed = 2.0
	ch.set_activity_pose("sleep", "")
	ch._advance_idle_sub_action(0.016)
	ch._animate_limbs(0.016)
	ch.set_lip_sync_envelope([1.0])
	ch._update_lip_sync(0.01)
	ch._update_face_expression()
	var after_sleep := {
		"eyes": ch._face_mat.get_shader_parameter("sleep_amount"),
		"mouth": ch._face_mat.get_shader_parameter("mouth_open"),
		"sub_action": ch._idle_sub_action,
		"body_rot_y": snappedf(ch._body_root.rotation.y, 0.01),
		"left_arm_x": snappedf(ch._left_arm.rotation.x, 0.01),
	}

	# Rebuild both styles while holding the book. The pose and tool must survive.
	var has_face_upgraded := (ch._face_mesh != null and ch._face_mat != null)
	ch.set_activity_pose("read", "")
	ch.set_character_style("classic")
	var has_face_classic := (ch._face_mesh != null)
	var kept_book := ch._book_prop.visible
	ch.set_character_style("upgraded")
	kept_book = kept_book and ch._book_prop.visible and ch._current_pose == "read"
	var mounts := [
		ch._tail_fin_pivot.get_parent() == ch._tail_pivot,
		ch._hair_back_pivot.get_parent() == ch._head_pivot,
		ch._left_ear_pivot.get_parent() == ch._head_pivot,
		ch._right_ear_pivot.get_parent() == ch._head_pivot,
		ch._ahoge_pivot.get_parent() == ch._head_pivot,
		ch._brush_prop.get_parent() == ch._right_arm,
		ch._book_prop.get_parent() == ch._left_arm,
		ch._quill_prop.get_parent() == ch._right_arm,
	]
	var props := []
	for pose in ["read", "paint", "diary_write", "idle"]:
		ch.set_activity_pose(pose, "")
		props.append([ch._book_prop.visible, ch._brush_prop.visible, ch._quill_prop.visible])

	print("IDLE_TEST " + JSON.stringify({
		"puff": puff,
		"kept_book": kept_book,
		"mounts": mounts,
		"props": props,
		"levels": levels,
		"blink": blink,
		"count": actions.size(),
		"actions": actions,
		"poses": poses,
		"after_sleep": after_sleep,
		"has_face_upgraded": has_face_upgraded,
		"has_face_classic": has_face_classic,
	}))
	ch.free()
	quit(0)
'''


class IdleAnimationsAndFaceTest(unittest.TestCase):
    def test_seven_idle_micro_animations_yield_cleanly_and_face_shader_loads(self):
        with tempfile.TemporaryDirectory() as tmp:
            dst = Path(tmp) / "proj"
            shutil.copytree(ROOT / "scripts", dst / "scripts")
            shutil.copytree(ROOT / "shaders", dst / "shaders")
            shutil.copy(ROOT / "project.godot", dst / "project.godot")
            (dst / "probe_idle.gd").write_text(GODOT_SCRIPT, encoding="utf-8")

            imp = subprocess.run(
                [GODOT_BIN, "--headless", "--editor", "--import", "--path", str(dst)],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(imp.returncode, 0, imp.stderr)

            run = subprocess.run(
                [GODOT_BIN, "--headless", "--max-fps", "60", "--quit-after", "200", "--path", str(dst), "--script", "probe_idle.gd"],
                capture_output=True, text=True, timeout=30,
            )
            self.assertEqual(run.returncode, 0, run.stdout + "\n" + run.stderr)
            lines = [ln[len("IDLE_TEST "):] for ln in run.stdout.splitlines() if ln.startswith("IDLE_TEST ")]
            self.assertEqual(len(lines), 1, run.stdout)
            res = json.loads(lines[0])

            self.assertEqual(res["levels"], [0.2, 0.5, 0.9, 0.0])
            self.assertEqual(res["blink"], 1.0)
            self.assertEqual(res["puff"], [True, False, False, False])
            self.assertTrue(res["kept_book"])
            self.assertTrue(all(res["mounts"]))
            self.assertEqual(res["props"], [
                [True, False, False], [False, True, False],
                [False, False, True], [False, False, False],
            ])
            self.assertEqual(res["after_sleep"]["eyes"], 1.0)
            self.assertEqual(res["after_sleep"]["mouth"], 0.0)
            self.assertEqual(res["count"], 7)
            self.assertTrue(res["has_face_upgraded"])
            self.assertFalse(res["has_face_classic"])

            # Distinct articulated poses verified
            self.assertLess(res["poses"]["stretch_yawn"]["left_arm_x"], -2.0)
            self.assertEqual(res["poses"]["stretch_yawn"]["idle_sleep"], 1.0)
            self.assertEqual(res["poses"]["happy_hum_bounce"]["idle_happy"], 1.0)
            self.assertGreater(res["poses"]["tail_peek"]["body_rot_y"], 0.2)
            self.assertGreater(res["poses"]["tail_peek"]["head_rot"][1], 0.5)
            self.assertLess(res["poses"]["hands_clasp_shy"]["left_arm_x"], -0.7)

            # Yielding cleanly to sleep resets sub-action and body/arm rotations
            self.assertEqual(res["after_sleep"]["sub_action"], "breathe_sway")
            self.assertEqual(res["after_sleep"]["body_rot_y"], 0.0)
            self.assertEqual(res["after_sleep"]["left_arm_x"], 0.0)


if __name__ == "__main__":
    unittest.main()
