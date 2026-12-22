"""Capability tests: Event-driven voluntary sleep/wake schedule and consecutive silence compaction."""
from __future__ import annotations

import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import autonomous_studio as A
import life_engine
import mac_workspace
import sleep_schedule
from studio import planning as P


def _mini_layout() -> dict:
    return {
        "grid_size": [10, 10],
        "layout_version": 1,
        "theme": "cozy_wood",
        "items": [
            {"id": "bed", "type": "bed", "name": "床", "grid": [8, 7], "rotation": 0, "footprint": [2, 2], "interact_cell": [7, 7], "locked": True},
            {"id": "sunny_cat", "type": "sunny_cat", "name": "小橘猫", "grid": [6, 5], "rotation": 0, "footprint": [1, 1], "interact_cell": [5, 5], "locked": True},
        ],
    }


class SleepWakeScheduleTests(unittest.TestCase):
    def test_voluntary_sleep_skips_nighttime_llm_calls_and_wakes_on_schedule(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dd = root / "data"
            dd.mkdir()
            ws = mac_workspace.ensure_workspace(root / "ws")
            lay = _mini_layout()
            (dd / "room_layout.json").write_text(json.dumps(lay), encoding="utf-8")

            # At 22:30, Kuangquanshui voluntarily chooses rest + sleep_until="07:30" (9 hours = 540 min)
            t_sleep = dt.datetime(2026, 12, 18, 22, 30, 0)
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                rec = A.step(
                    apply_to_room=False,
                    data_dir=dd,
                    workspace_root=ws,
                    trigger="scheduled_heartbeat",
                    now_iso_override=t_sleep.isoformat(timespec="seconds"),
                    llm_callable=lambda *_: {
                        "action": "rest",
                        "sleep_until": "07:30",
                        "wake_note": "明早再看窗边光线",
                        "thought": "先安心睡到明天早上",
                    },
                )
            self.assertTrue(rec["ok"])
            self.assertEqual(rec["outcome"]["voluntary_sleep"]["wake_at"], "2026-12-19T07:30:00")
            self.assertEqual(rec["outcome"]["voluntary_sleep"]["duration_minutes"], 540.0)

            # Simulate 36 automatic 5-min ticks over 3 hours (22:35 .. 01:30): ZERO LLM calls!
            live = {
                "autonomy_paused": False,
                "room_layout": lay,
                "environment_objects": {"sunny_cat": {"visibility": "observed", "state": {"state_version": 1}}},
            }
            # Seed baseline to match live
            sched = sleep_schedule.load_sleep_schedule(dd)
            sched["baseline"]["env_versions"] = {"sunny_cat": 1}
            (dd / sleep_schedule.SCHEDULE_FILENAME).write_text(json.dumps(sched), encoding="utf-8")

            mock_run = MagicMock()
            with patch.object(life_engine, "DATA_DIR", dd), \
                 patch.object(A, "run_heartbeat_with_focus", mock_run):
                for step_i in range(1, 37):
                    sim_t = (t_sleep + dt.timedelta(minutes=5 * step_i)).timestamp()
                    with patch.object(life_engine.time, "time", return_value=sim_t):
                        res = life_engine._run_scheduled_studio_if_due(
                            {"studio_enabled": True, "studio_interval_seconds": 300}, live, automatic=True
                        )
                    self.assertTrue(res["skipped"])
                    self.assertEqual(res["reason"], "voluntary_sleep")
            mock_run.assert_not_called()
            st = json.loads((dd / ".studio_state.json").read_text())
            self.assertEqual(st["stats"]["skipped_voluntary_sleep"], 36)
            self.assertEqual(st["stats"]["faults"], 0)

            # At 07:30:05 next morning -> wakes on schedule and allows her to decide freely (even do_nothing!)
            wake_t = dt.datetime(2026, 12, 19, 7, 30, 5).timestamp()
            with patch.object(life_engine, "DATA_DIR", dd), \
                 patch.object(life_engine.time, "time", return_value=wake_t), \
                 patch.object(A, "run_heartbeat_with_focus", return_value={"ok": True, "degraded": False, "action": "do_nothing"}) as wake_mock:
                res_wake = life_engine._run_scheduled_studio_if_due(
                    {"studio_enabled": True, "studio_interval_seconds": 300}, live, automatic=True
                )
            wake_mock.assert_called_once()
            self.assertEqual(res_wake["action"], "do_nothing")
            self.assertEqual(sleep_schedule.summarize_sleep_status_for_model(dd)["wake_reason"], "scheduled_wake_time")

    def test_early_event_driven_wake_on_owner_message_cat_state_change_and_due_project(self):
        t0 = dt.datetime(2026, 12, 18, 23, 0, 0)
        t_mid = dt.datetime(2026, 12, 19, 1, 0, 0)
        base_live = {
            "room_layout": _mini_layout(),
            "environment_objects": {"sunny_cat": {"visibility": "observed", "state": {"state_version": 2}}},
        }

        # Case 1: Owner sends QQ message -> immediate early wake
        with tempfile.TemporaryDirectory() as tmp:
            dd = Path(tmp)
            sleep_schedule.set_voluntary_sleep(dd, decision_id="d1", action="rest", plan={"sleep_until": "07:00"}, live_state=base_live, now_dt=t0)
            (dd / "perception_events.json").write_text(json.dumps({"events": [{"event_id": "qq_new_1", "status": "pending"}]}), encoding="utf-8")
            g = sleep_schedule.check_wake_gate(dd, live_state=base_live, now_dt=t_mid)
            self.assertTrue(g["should_run"])
            self.assertEqual(g["wake_reason"], "owner_qq_message")

        # Case 2: Cat state_version changes -> immediate early wake
        with tempfile.TemporaryDirectory() as tmp:
            dd = Path(tmp)
            sleep_schedule.set_voluntary_sleep(dd, decision_id="d2", action="rest", plan={"sleep_minutes": 300}, live_state=base_live, now_dt=t0)
            changed_live = {
                "room_layout": _mini_layout(),
                "environment_objects": {"sunny_cat": {"visibility": "observed", "state": {"state_version": 3}}},
            }
            g = sleep_schedule.check_wake_gate(dd, live_state=changed_live, now_dt=t_mid)
            self.assertTrue(g["should_run"])
            self.assertEqual(g["wake_reason"], "environment_state_changed")
            self.assertIn("sunny_cat", g["detail"]["changed_objects"])

        # Case 3: Active long-term project reminder due -> immediate early wake
        with tempfile.TemporaryDirectory() as tmp:
            dd = Path(tmp)
            sleep_schedule.set_voluntary_sleep(dd, decision_id="d3", action="do_nothing", plan={"sleep_minutes": 300}, live_state=base_live, now_dt=t0)
            (dd / "projects").mkdir()
            (dd / "projects" / "morning_lamp.json").write_text(
                json.dumps({"project_id": "morning_lamp", "status": "active", "remind_at": "2026-12-19T00:30:00"}),
                encoding="utf-8",
            )
            g = sleep_schedule.check_wake_gate(dd, live_state=base_live, now_dt=t_mid)
            self.assertTrue(g["should_run"])
            self.assertEqual(g["wake_reason"], "project_milestone_due")
            self.assertIn("morning_lamp", g["detail"]["project_ids"])

    def test_consecutive_do_nothing_and_rest_collapsed_without_echoing_repetitive_thoughts(self):
        # 19:28-22:44 pattern: 1 code action followed by 35 do_nothing + 5 rest interleaved!
        hist = [
            {"timestamp": "2026-12-18T12:02:52", "action": "code_workspace", "ok": True, "thought": "验证脚本"},
        ]
        for i in range(40):
            act = "rest" if i % 8 == 7 else "do_nothing"
            hist.append({
                "timestamp": f"2026-12-18T{19 + i // 12:02d}:{(i * 5) % 60:02d}:00",
                "action": act,
                "ok": True,
                "thought": "夜深了，屋里很安静，不惊动小猫",
            })
        substantive, quiet_meta = P._summarize_studio_history(hist, max_substantive=5)
        self.assertEqual(len(substantive), 1)
        self.assertEqual(substantive[0]["action"], "code_workspace")
        self.assertEqual(quiet_meta["quiet_ticks"], 40)
        self.assertEqual(quiet_meta["counts"]["do_nothing"], 35)
        self.assertEqual(quiet_meta["counts"]["rest"], 5)
        # Repetitive nighttime thought MUST NOT leak into substantive history or quiet summary!
        dumped = json.dumps({"sub": substantive, "quiet": quiet_meta}, ensure_ascii=False)
        self.assertNotIn("不惊动小猫", dumped)


if __name__ == "__main__":
    unittest.main()
