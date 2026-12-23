"""Real scene probes against a private temporary project. No server or scheduler."""
from dataclasses import replace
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
from studio import activity
from studio.context import ActionContext


PROBE = r'''extends SceneTree

var t := 0
var life: AutonomyController

func _initialize() -> void:
	call_deferred("run")

func tick(steps := 1) -> void:
	for i in steps:
		t += 1
		life._tick_need_clock(t * 1000000, float(t))

func run() -> void:
	var main = load("res://scenes/Main.tscn").instantiate()
	root.add_child(main)
	current_scene = main
	life = main.autonomy
	var actor: VoxelCharacter = main.character
	var bridge: RoomHTTPBridge = main.http_bridge
	assert(not bridge._server.is_listening() and not main.data_bridge._scheduled)
	var snapshot: Dictionary = bridge._handle_get_state().need_clock
	assert(not snapshot.session.is_empty() and snapshot.room_visit == 0)
	var req := {"decision_source":"autonomous_studio", "decision_id":"d1",
		"observed_rest":true, "duration_seconds":1800, "mode":"rest"}
	tick(2)
	assert(life.need_clock().online_s == 1 and life.need_clock().rest_s == 0)
	for fields in [{"observed_rest":false},{"mode":"do_nothing"},{"mode":"keep_current"},
			{"decision_source":"external"},{"decision_id":""},{"observed_rest":"yes"}]:
		var body := req.duplicate()
		body.merge(fields,true)
		assert(bridge._handle_hold_decision(body).ok)
		tick(2)
	assert(life.need_clock().rest_s == 0)
	assert(bridge._handle_hold_decision(req).ok)
	tick(1201)
	assert(life.need_clock().rest_s == 1200)
	# Do not double count polls, replay frames, a suspended process or a clock jump.
	var before := life.need_clock()
	assert(before == bridge._handle_get_state().need_clock)
	t += 3600
	tick()
	life._tick_need_clock((t + 1) * 1000000, float(t - 700))
	t += 1
	assert(before == life.need_clock())
	life.is_paused = true
	tick(2)
	life.is_paused = false
	life.recording_allowed = false
	tick(2)
	life.recording_allowed = true
	tick()
	assert(before == life.need_clock())
	tick(3)
	# A finished quiet hold must stop credit, even if the next decision
	# leaves the character in exactly the same pose and on the same cell.
	assert(bridge._handle_hold_decision(req).ok)
	tick()
	life._decision_lock_until=0.
	life._sync_rest(3.)
	assert(not actor.quiet_rest)
	tick(3)
	assert(life.need_clock().rest_s==1200,"credited after wake")
	# Speech interrupts an idle rest, even when her feet stay at the same point.
	assert(bridge._handle_hold_decision(req).ok)
	tick()
	actor.set_lip_sync_envelope([1.0], 20.0)
	tick(2)
	actor.stop_lip_sync()
	tick(2)
	actor.set_activity_pose("watch_cat","")
	assert(bridge._handle_hold_decision(req).ok)
	tick(2)
	actor.set_activity_pose("idle","")
	tick(2)
	assert(life.need_clock().rest_s == 1200)
	var bed := {"decision_id":"bed1","decision_source":"autonomous_studio",
		"item_id":"my_bed","interaction_mode":"sleep","observed_rest":true}
	assert(bridge._handle_use_furniture(bed).ok)
	assert(actor._is_walking)
	tick(3)
	assert(life.need_clock().rest_s == 1200)
	for i in 500:
		actor._process(0.04)
		if not actor._is_walking:
			break
	assert(actor._current_pose == "sleep" and life.last_execution_fact.reached_target)
	assert(not actor.bed_motion.contact)
	# Being on the correct cell at the edge of the bed is not yet sleep.
	tick(3)
	assert(life.need_clock().rest_s==1200,"counted during approach")
	for frame in 90: actor._process(.04)
	assert(actor.bed_motion.contact and actor.bed_motion.eyelids==1.)
	tick(6)
	assert(life.need_clock().rest_s == 1205)
	life._finish_experience()
	tick(2)
	assert(life.need_clock().rest_s == 1207)
	actor.set_activity_pose("idle","")
	tick(2)
	actor.set_activity_pose("sleep","")
	tick(2)
	assert(life.need_clock().rest_s == 1207)
	life.leave_room()
	life.leave_room()
	tick(2)
	assert(life.need_clock().room_visit == 2)
	# A sleep animation without trusted provenance has no physical effect.
	bed.erase("observed_rest")
	assert(bridge._handle_use_furniture(bed).ok)
	for i in 500:
		actor._process(0.04)
		if not actor._is_walking:
			break
	assert(actor._current_pose == "sleep")
	tick(3)
	assert(life.need_clock().rest_s == 1207)
	# An invitation must never replace her activity, even after the lock expires.
	var prior := life.active_decision_id
	for until in [Time.get_unix_time_from_system() + 60, 0]:
		life._decision_lock_until = until
		assert(not life.direct_to_item("my_bed", true))
		assert(not actor._is_walking and life.active_decision_id == prior)
		tick(3)
		assert(life.need_clock().rest_s == 1207)
	# Local fallback still has no physiological effect.
	assert(life.direct_to_item("my_bed", false))
	for i in 500:
		actor._process(0.04)
		if not actor._is_walking:
			break
	assert(actor._current_pose == "sleep")
	tick(3)
	assert(life.need_clock().rest_s == 1207)
	var fresh := AutonomyController.new()
	assert(fresh.need_clock().session != snapshot.session and fresh.need_clock().rest_s == 0)
	fresh.free()
	print("NEED_CLOCK_OK")
	quit()
'''


class NeedClockTest(unittest.TestCase):
    def test_only_formal_explicit_rest_can_start_observation(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            sent = []
            def post(method, path, body):
                sent.append(body)
                return {"ok": True}

            ctx = ActionContext(base, base, "2026-12-01T12:00:00", "d1", "rest", "",
                                {"items": [{"type": "bed", "id": "bed"}]}, {}, {}, False, True,
                                post, False, False, "scheduled_heartbeat")
            for c, expected in [(ctx, True), (replace(ctx, trigger_source="focus_continuation"), True),
                                (replace(ctx, is_isolated=True), False),
                                (replace(ctx, trigger_source="manual"), False)]:
                activity.no_op(c, {"observed_rest": True})
                self.assertEqual(sent[-1]["observed_rest"], expected)
                activity.rest(c, {"observed_rest": True})
                self.assertEqual(sent[-1].get("observed_rest", False), expected)
            activity.no_op(replace(ctx, action="do_nothing"), {"sleep_minutes": 20})
            self.assertFalse(sent[-1]["observed_rest"])

    def test_clock_in_disposable_scene(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "scene"
            for name in ("scripts", "shaders", "scenes"):
                shutil.copytree(ROOT / name, root / name)
            for name in ("project.godot", "icon.svg"):
                shutil.copyfile(ROOT / name, root / name)
            data = root / "data"
            data.mkdir()
            layout = {"grid_size": [8, 8], "items": [{"id": "my_bed", "type": "bed",
                      "grid": [1, 1], "footprint": [2, 3], "interact_cell": [3, 2]}]}
            (data / "room_layout.json").write_text(json.dumps(layout))
            (data / "brain_config.json").write_text('{"enabled":false}')
            (data / "integrations.json").write_text('{}')
            (root / "probe.gd").write_text(PROBE)
            for args in (["--editor", "--import"], ["--script", "probe.gd", "--quit-after", "90"]):
                p = subprocess.run([os.environ.get("GODOT_BIN", "godot"), "--headless", "--path",
                                    str(root), *args], capture_output=True, text=True, timeout=45,
                                   cwd=root, env={"HOME": tmp, "PATH": os.environ["PATH"]})
                self.assertEqual(p.returncode, 0, p.stdout + p.stderr)
                self.assertNotIn("SCRIPT ERROR", p.stderr, p.stderr)
            self.assertIn("NEED_CLOCK_OK", p.stdout, p.stdout + p.stderr)


if __name__ == "__main__":
    unittest.main()
