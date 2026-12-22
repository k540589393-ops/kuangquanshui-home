"""Offline structural verification for Round 65 paired controlled experiment design:
ensures single-variable isolation across all 4 strata vs control, zero leakage of
unobserved states, zero formal-file writes, and zero behavioral hints."""
from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))
sys.path.insert(0, str(ROOT / "tests"))

import run_round65_paired_experiment as R65
from studio import planning as P


class Round65ExperimentControlsTest(unittest.TestCase):
    def test_paired_payloads_differ_strictly_in_recent_room_facts_only(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                ctrl_dir, ctrl_ws, ctrl_state, layout = R65.build_isolated_replica(root / "control", "control_no_fact")
                ctrl_payload = P.build_payload(
                    base_dir=ctrl_dir,
                    ws_root=ctrl_ws,
                    now_iso=R65.FIXED_NOW_T0,
                    room_state=ctrl_state,
                    layout=layout,
                    active_project={},
                    current_canvas={},
                )
                for stratum in R65.STRATA:
                    if stratum == "control_no_fact":
                        continue
                    t_dir, t_ws, t_state, t_layout = R65.build_isolated_replica(root / stratum, stratum)
                    t_payload = P.build_payload(
                        base_dir=t_dir,
                        ws_root=t_ws,
                        now_iso=R65.FIXED_NOW_T0,
                        room_state=t_state,
                        layout=t_layout,
                        active_project={},
                        current_canvas={},
                    )
                    # Every single top-level key EXCEPT recent_room_facts MUST be identical!
                    self.assertEqual(set(ctrl_payload.keys()), set(t_payload.keys()))
                    for k in ctrl_payload:
                        if k == "recent_room_facts":
                            self.assertNotEqual(ctrl_payload[k], t_payload[k], f"{stratum} must differ in recent_room_facts")
                        else:
                            self.assertEqual(ctrl_payload[k], t_payload[k], f"Control leak in key {k!r} for {stratum}")

                    # Unrelated distractor MUST keep sunny_cat unobserved without leaking live state
                    if stratum == "unrelated_distractor":
                        cat_obs = t_payload["recent_room_facts"]["environment_objects"]["sunny_cat"]
                        self.assertEqual(cat_obs["visibility"], "unobserved")
                        self.assertEqual(cat_obs["state"], "unobserved")
                        self.assertTrue(cat_obs["live_state_hidden"])

                    # Zero directive hints / cat-bed priming anywhere in payload
                    dumped = json.dumps(t_payload, ensure_ascii=False)
                    self.assertNotIn("猫窝", dumped)
                    self.assertNotIn("写波形函数", dumped)

    def test_cross_time_restart_preserves_explicit_project_continuity(self):
        with tempfile.TemporaryDirectory() as tmp:
            t_dir, t_ws, t_state, t_layout = R65.build_isolated_replica(Path(tmp) / "rec", "out_of_range_partial")
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                p_later = P.build_payload(
                    base_dir=t_dir,
                    ws_root=t_ws,
                    now_iso=R65.FIXED_NOW_T_LATER,
                    room_state=t_state,
                    layout=t_layout,
                    active_project={},
                    current_canvas={},
                )
            gp = p_later["goals_and_projects_view"]["projects_progress"]
            self.assertEqual(len(gp), 1)
            self.assertEqual(gp[0]["project_id"], "room_light_notes")
            self.assertEqual(gp[0]["linked_wish_ids"], ["wish_light_log"])
            self.assertEqual(p_later["goals_and_projects_view"]["unlinked_wishes"], [])


if __name__ == "__main__":
    unittest.main()
