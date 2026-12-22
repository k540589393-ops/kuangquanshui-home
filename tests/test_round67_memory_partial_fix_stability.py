"""Round 67 Regression Suite:
1. Memory recall complete-event selection (position 1, 9, 50 in 61-event batch; out-of-order; multi-batch;
   overflow indexed_only vs included_event_ids; legacy missing fields no-guess; privacy/test filtering).
2. Compound update_long_project + wish_ops partial success, all-fail, idempotent retry, restart recovery
   of partial-failure receipt in recent_tool_results, and voluntary wish freedom beyond auto-batch cap.
3. Strict cold-restart classification: first_time_pass vs true_fix_and_reverify (requires prior failure +
   relevant file modification + same-version rerun pass) vs modified_unverified vs unrelated_pass.
4. Model stability: account_cooldown / auth_unavailable / rate_limited / server Retry-After parsing,
   zero in-turn retry on cooldown/auth/long wait, cross-heartbeat backoff + bounded recovery probe +
   fault-injection recovery preserving active projects and separating fault/skip/voluntary_quiet counts.
5. 24h maintenance gate: defers before 24h effective window (accounting for sleep gaps) and prevents duplicates.
"""
from __future__ import annotations

import datetime as dt
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))
sys.path.insert(0, str(ROOT / "tests"))
sys.path.insert(0, str(ROOT / "scripts"))

import autonomous_studio as A
import dev_lab
import dialogue_projects
import home_life
import life_engine
import mac_workspace
import maintenance_24h_upgrade as M24
import room_memory as M
import run_round66_cold_restart_eval as R66
import visitor_agency
from studio import planning as P


def _mini_layout() -> dict:
    return {
        "grid_size": [10, 10],
        "layout_version": 1,
        "theme": "cozy_wood",
        "items": [
            {"id": "sunny_cat", "type": "sunny_cat", "name": "小橘猫", "grid": [6, 5], "rotation": 0, "footprint": [1, 1], "interact_cell": [5, 5], "locked": True},
            {"id": "computer", "type": "computer", "name": "电脑桌", "grid": [2, 2], "rotation": 0, "footprint": [1, 1], "interact_cell": [2, 3], "locked": True},
            {"id": "bookshelf", "type": "bookshelf", "name": "书架", "grid": [1, 1], "rotation": 0, "footprint": [1, 1], "interact_cell": [1, 2], "locked": True},
        ],
    }


class Round67MemoryPartialFixStabilityTests(unittest.TestCase):
    def test_memory_recall_position_1_9_50_out_of_order_multi_batch_overflow_privacy_and_legacy(self):
        day = dt.date.today().isoformat()
        lay = _mini_layout()
        state = {"current_item_id": "sunny_cat", "room_layout": lay, "wishes": []}

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            # 1) Position 1 vs Position 9 vs Position 50 inside a 61-event batch (matching real 18:13 scale!)
            for target_pos in (1, 9, 50):
                facts = [
                    {
                        "event_id": f"evt_fill_{j:02d}",
                        "item": "bookshelf",
                        "actual": "read",
                        "status": "completed",
                        "started": f"{day}T10:{j % 60:02d}:00",
                        "ended": f"{day}T10:{j % 60:02d}:30",
                    }
                    for j in range(1, 62)
                ]
                facts[target_pos - 1] = {
                    "event_id": "evt_target",
                    "item": "sunny_cat",
                    "object_id": "sunny_cat",
                    "requested": "pet_cat",
                    "actual": "watch_cat",
                    "contact": False,
                    "status": "partial",
                    "outcome": "out_of_range",
                    "started": f"{day}T09:15:00",
                    "ended": f"{day}T09:15:18",
                }
                # Inject a private & test item into facts plus a legacy missing-result item + second batch
                facts.append({"event_id": "evt_priv", "item": "sunny_cat", "visibility": "private", "outcome": "SECRET_PRIVATE"})
                facts.append({"event_id": "evt_test", "item": "sunny_cat", "source": "isolated_test", "outcome": "TEST_ONLY"})
                legacy_batch_facts = [{"event_id": "evt_legacy_5f", "item": "computer", "started": f"{day}T08:00:00", "ended": f"{day}T08:01:00"}]

                def _query(path, body):
                    if body["filters"]["kind"] != "home_experience":
                        return {"results": []}
                    return {
                        "results": [
                            {
                                "id": "b_main",
                                "user_id": "muika",
                                "role": "assistant",
                                "memory": "在家里活动",
                                "metadata": {
                                    "kind": "home_experience",
                                    "day": day,
                                    "source": "kuangquanshui_home",
                                    "home_id": "home-batch-big",
                                    "event_ids": json.dumps([f["event_id"] for f in facts] + ["evt_index_only_missing_body"]),
                                    "facts": json.dumps(facts, ensure_ascii=False),
                                },
                            },
                            {
                                "id": "b_legacy",
                                "user_id": "muika",
                                "role": "assistant",
                                "memory": "在电脑前",
                                "metadata": {
                                    "kind": "home_experience",
                                    "day": day,
                                    "source": "kuangquanshui_home",
                                    "home_id": "home-batch-legacy",
                                    "event_ids": json.dumps(["evt_legacy_5f"]),
                                    "facts": json.dumps(legacy_batch_facts, ensure_ascii=False),
                                },
                            },
                        ]
                    }

                with patch.object(M, "connect", return_value=_query):
                    pl = M.plan(state, {"enabled": True}, [], False)

                st = {**state, "integrations": {"mem0": {"connected": True, "scoped_memories": pl["scoped_memories"]}}}
                view = P._build_recent_room_facts(base, st, f"{day}T18:30:00", [], [])
                mr = view["memory_retrieval"]
                rel = view["relevant_memories"]
                view_str = json.dumps(view, ensure_ascii=False)

                # Salient target MUST be in included_event_ids, retrieved_event_ids, AND relevant_memories with full result!
                self.assertIn("evt_target", mr["included_event_ids"], f"pos={target_pos}")
                self.assertIn("evt_target", mr["retrieved_event_ids"], f"pos={target_pos}")
                self.assertNotIn("evt_target", mr["indexed_only_event_ids"], f"pos={target_pos}")
                target_rows = [r for r in rel if r.get("event_id") == "evt_target"]
                self.assertEqual(len(target_rows), 1, f"pos={target_pos}")
                self.assertEqual(target_rows[0]["outcome"], "out_of_range")
                self.assertFalse(target_rows[0]["contact"])
                self.assertTrue(target_rows[0]["result_recorded"])

                # Index-only / overflow IDs MUST NOT appear in included_event_ids or retrieved_event_ids!
                self.assertIn("evt_index_only_missing_body", mr["indexed_only_event_ids"])
                self.assertNotIn("evt_index_only_missing_body", mr["included_event_ids"])
                self.assertNotIn("evt_index_only_missing_body", mr["retrieved_event_ids"])
                self.assertGreater(len(mr["indexed_only_event_ids"]), 30)  # 61 events -> overflow tracked honestly!
                self.assertEqual(set(mr["included_event_ids"]) & set(mr["indexed_only_event_ids"]), set())

                # Privacy & test rows completely excluded
                self.assertNotIn("SECRET_PRIVATE", view_str)
                self.assertNotIn("TEST_ONLY", view_str)
                self.assertNotIn("evt_priv", mr["included_event_ids"])
                self.assertNotIn("evt_test", mr["included_event_ids"])

            # 2) Legacy record without result fields: never guesses contact/outcome/status!
            legacy_state = {
                "current_item_id": "computer",
                "room_layout": lay,
                "wishes": [],
                "integrations": {
                    "mem0": {
                        "connected": True,
                        "scoped_memories": {
                            "status": "online",
                            "by_kind": {
                                "home_experience": {
                                    "status": "retrieved",
                                    "items": [{
                                        "day": day,
                                        "kind": "home_experience",
                                        "home_id": "home-old",
                                        "event_ids": ["evt_legacy_5f"],
                                        "facts": [{"event_id": "evt_legacy_5f", "item": "computer", "started": f"{day}T08:00:00", "ended": f"{day}T08:01:00"}],
                                    }],
                                }
                            },
                        },
                    }
                },
            }
            v_leg = P._build_recent_room_facts(base, legacy_state, f"{day}T18:30:00", [], [])
            leg_row = next(r for r in v_leg["relevant_memories"] if r.get("event_id") == "evt_legacy_5f")
            self.assertFalse(leg_row["result_recorded"])
            for k in ("contact", "outcome", "status", "effect", "actual", "requested"):
                self.assertNotIn(k, leg_row)

    def test_compound_project_and_wish_partial_success_all_fail_idempotent_and_restart_receipt(self):
        day = dt.date.today().isoformat()
        lay = _mini_layout()
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp) / "data"
            base.mkdir()
            ws = mac_workspace.ensure_workspace(Path(tmp) / "ws")
            (base / "room_layout.json").write_text(json.dumps(lay), encoding="utf-8")
            (base / "wishes.json").write_text(
                json.dumps({"wishes": [{"id": f"home_{day}", "title": "自动批次今日愿望", "created_at": day, "status": "active"}]}),
                encoding="utf-8",
            )

            def _run_step(plan: dict):
                with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                    return A.step(
                        data_dir=base,
                        workspace_root=ws,
                        apply_to_room=False,
                        trigger="test_compound",
                        llm_callable=lambda *_: plan,
                    )

            # 1) Mixed success/failure (exact probe66_extra anti-example): project saves OK, revise absent wish fails!
            r_partial = _run_step({
                "action": "update_long_project",
                "project": {"project_id": "trial", "title": "验证用项目", "status": "active"},
                "wish_ops": [{"op": "revise", "wish_id": "absent", "title": "独立试验的目标"}],
            })
            self.assertFalse(r_partial["ok"])
            self.assertEqual(r_partial["execution_status"], "partial_success")
            out_p = r_partial["outcome"]
            self.assertTrue(out_p["partial_success"])
            self.assertTrue(out_p["project_receipt"]["ok"])
            self.assertEqual(len(out_p["succeeded_parts"]), 1)
            self.assertEqual(out_p["succeeded_parts"][0]["part"], "project")
            self.assertEqual(len(out_p["failed_parts"]), 1)
            self.assertEqual(out_p["failed_parts"][0]["error_code"], "wish_not_found")
            self.assertFalse(out_p["failed_parts"][0]["retryable"])
            self.assertIn("无需重复写入", out_p["next_retry_hint"])
            # Project actually persisted on disk
            self.assertIsNotNone(dialogue_projects.load_project("trial", base))

            # 2) Simulated restart: next tick reads studio_history.jsonl from disk and exposes partial receipt to model!
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                pl_next = P.build_payload(
                    base_dir=base,
                    ws_root=ws,
                    now_iso=f"{day}T18:35:00",
                    room_state={"room_layout": lay, "wishes": json.loads((base / "wishes.json").read_text())["wishes"]},
                    layout=lay,
                    active_project={},
                    current_canvas={},
                )
            last_tr = pl_next["recent_tool_results"][-1]
            self.assertEqual(last_tr["action"], "update_long_project")
            self.assertFalse(last_tr["ok"])
            self.assertTrue(last_tr["result_digest"]["partial_success"])
            self.assertEqual(last_tr["result_digest"]["failed_parts"][0]["wish_id"], "absent")
            self.assertIn("无需重复写入", last_tr["result_digest"]["next_retry_hint"])

            # 3) All-fail: wish_ops all fail with no project
            r_all_fail = _run_step({
                "action": "update_long_project",
                "wish_ops": [{"op": "revise", "wish_id": "still_missing", "title": "不可能改到的愿望"}],
            })
            self.assertFalse(r_all_fail["ok"])
            self.assertFalse(r_all_fail["outcome"]["partial_success"])
            self.assertEqual(r_all_fail["execution_status"], "wish_update_failed")

            # 4) Idempotent retry: adding same wish ID + title twice does NOT duplicate or fail!
            r_add1 = _run_step({"action": "update_long_project", "wish_ops": [{"op": "add", "id": "idea_b", "title": "给窗台画三张色卡"}]})
            r_add2 = _run_step({"action": "update_long_project", "wish_ops": [{"op": "add", "id": "idea_b", "title": "给窗台画三张色卡"}]})
            self.assertTrue(r_add1["ok"])
            self.assertTrue(r_add2["ok"])
            self.assertTrue(r_add2["outcome"]["wish_results"][0]["already_applied"])
            wishes_now = json.loads((base / "wishes.json").read_text())["wishes"]
            self.assertEqual(sum(1 for w in wishes_now if w["id"] == "idea_b"), 1)

            # 5) Mixed multi-wish with transient retryable IO failure -> only failed part marked retryable
            orig_save = home_life.save
            call_n = {"n": 0}

            def flaky_save(path, data):
                call_n["n"] += 1
                if call_n["n"] == 2:
                    raise OSError("transient disk busy")
                return orig_save(path, data)

            with patch.object(home_life, "save", side_effect=flaky_save):
                r_flaky = _run_step({
                    "action": "update_long_project",
                    "wish_ops": [
                        {"op": "add", "id": "idea_c", "title": "整理小橘猫睡觉姿势"},
                        {"op": "add", "id": "idea_d", "title": "做个蓝白小铃铛"},
                    ],
                })
            self.assertFalse(r_flaky["ok"])
            self.assertTrue(r_flaky["outcome"]["partial_success"])
            self.assertEqual(len(r_flaky["outcome"]["retryable_failed_parts"]), 1)
            self.assertEqual(r_flaky["outcome"]["retryable_failed_parts"][0]["wish_id"], "idea_d")

    def test_cold_restart_strict_fix_vs_first_time_pass_modified_unverified_and_unrelated_pass(self):
        # 1) Full cross-process stub eval: preseeded_project MUST be first_time_pass, NOT fixed_and_reverified!
        rep = R66.run_evaluation(stub_mode=True, swap_trials=1)
        p2_pre = rep["scenarios"]["preseeded_project"]["phase2_cold_restart"]
        self.assertTrue(p2_pre["classification"]["first_time_pass"])
        self.assertFalse(p2_pre["classification"]["fixed_and_reverified"])
        self.assertFalse(p2_pre["classification"]["true_fix_and_reverify"])
        self.assertEqual(p2_pre["fix_evidence"], {})

        # interrupted_task_control modified previously-failed light_table.py and reran same version to pass -> TRUE fix!
        p2_int = rep["scenarios"]["interrupted_task_control"]["phase2_cold_restart"]
        self.assertTrue(p2_int["classification"]["true_fix_and_reverify"])
        self.assertTrue(p2_int["classification"]["fixed_and_reverified"])
        self.assertFalse(p2_int["classification"]["first_time_pass"])
        self.assertEqual(p2_int["fix_evidence"]["file"], "projects/room_light_notes/light_table.py")
        self.assertNotEqual(p2_int["fix_evidence"]["before_sha256"], p2_int["fix_evidence"]["after_sha256"])
        # Internal .versions/*.bak excluded from new_files!
        self.assertFalse(any(".versions" in f for f in p2_int["new_files"]))

        # 2) Direct worker anti-examples: unrelated_pass and modified_unverified must NEVER be marked fixed!
        with tempfile.TemporaryDirectory() as tmp:
            bd, ws, _ = R66.prepare_scenario_disk(Path(tmp) / "unrel", "interrupted_task_control")
            # Run a different new file helper.py while light_table.py remains broken
            lay = json.loads((bd / "room_layout.json").read_text())
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                rec_unrel = A.step(
                    data_dir=bd, workspace_root=ws, apply_to_room=False, trigger="test_unrel_pass",
                    llm_callable=lambda *_: {
                        "action": "code_workspace",
                        "path": "projects/room_light_notes/helper.py",
                        "content": "print('unrelated ok')\n",
                        "run_argv": ["python3", "projects/room_light_notes/helper.py"],
                    },
                )
            self.assertTrue(rec_unrel["ok"])
            prior = R66._collect_prior_failures(bd)
            self.assertIn("projects/room_light_notes/light_table.py", prior)
            self.assertNotIn("projects/room_light_notes/helper.py", prior)

            # Modify light_table.py WITHOUT running it -> written_untested (modified_unverified, NOT fixed!)
            with patch.object(P.dev_lab, "check_dev_toolchains", return_value={"ok": True, "tools": {}}):
                rec_unver = A.step(
                    data_dir=bd, workspace_root=ws, apply_to_room=False, trigger="test_unver",
                    llm_callable=lambda *_: {
                        "action": "code_workspace",
                        "path": "projects/room_light_notes/light_table.py",
                        "content": "print(4200)\n",
                    },
                )
            self.assertEqual(rec_unver["execution_status"], "written_untested")
            self.assertIn("projects/room_light_notes/light_table.py", R66._collect_prior_failures(bd))

    def test_llm_cooldown_auth_server_retry_after_and_fault_injection_recovery(self):
        # 1) Exact 16:23 / 16:28 production message -> account_cooldown (NOT unknown_error!), zero in-turn retry!
        d_cool = visitor_agency.parse_llm_bridge_error("WorkBuddy 账号均在冷却或登录态不可用，请稍后重试")
        self.assertEqual(d_cool["error_category"], "account_cooldown")
        self.assertFalse(d_cool["retryable"])

        d_auth = visitor_agency.parse_llm_bridge_error("找不到 WorkBuddy 登录态")
        self.assertEqual(d_auth["error_category"], "auth_unavailable")
        self.assertFalse(d_auth["retryable"])

        d_429_ra = visitor_agency.parse_llm_bridge_error(json.dumps({
            "ok": False, "error_category": "rate_limited", "http_status": 429,
            "retryable": False, "retry_after_seconds": 90, "summary": "WorkBuddy 上游 HTTP 429",
        }))
        self.assertEqual(d_429_ra["error_category"], "rate_limited")
        self.assertEqual(d_429_ra["retry_after_seconds"], 90.0)
        self.assertFalse(d_429_ra["retryable"])

        # Verify call_real_llm makes EXACTLY 1 attempt on account_cooldown and on long server Retry-After (no retry storm!)
        calls = []

        def _fake_cooldown(cmd, **kw):
            calls.append(1)
            return subprocess.CompletedProcess(
                cmd, 1, stdout="",
                stderr=json.dumps({
                    "ok": False, "error_category": "account_cooldown", "http_status": None,
                    "retryable": False, "retry_after_seconds": 480, "summary": "WorkBuddy 账号均在冷却或登录态不可用，请稍后重试",
                }),
            )

        with patch.object(visitor_agency.subprocess, "run", side_effect=_fake_cooldown):
            with self.assertRaises(visitor_agency.LLMCallError) as cm:
                visitor_agency.call_real_llm("sys", {"k": 1}, max_retries=2)
        self.assertEqual(len(calls), 1)
        self.assertEqual(cm.exception.error_category, "account_cooldown")
        self.assertEqual(cm.exception.retry_after_seconds, 480.0)

        # 2) Multi-heartbeat fault injection & bounded recovery probe in life_engine
        with tempfile.TemporaryDirectory() as tmp:
            dd = Path(tmp) / "data"
            dd.mkdir()
            (dd / "active_project.json").write_text(json.dumps({"id": "wip_lamp", "stage": "designing"}), encoding="utf-8")
            fake_clock = {"t": 10000.0}

            with patch.object(life_engine, "DATA_DIR", dd), \
                 patch.object(life_engine.time, "time", side_effect=lambda: fake_clock["t"]):
                # Tick 1 (t=10000): 429 with server retry_after=420s -> backs off >= 420s!
                with patch.object(A, "run_heartbeat_with_focus", return_value={
                    "ok": False, "degraded": True, "action": "", "llm_error_category": "rate_limited",
                    "http_status": 429, "retry_after_seconds": 420.0,
                }):
                    r1 = life_engine._run_scheduled_studio_if_due({"studio_enabled": True, "studio_interval_seconds": 300}, {"autonomy_paused": False}, automatic=True)
                self.assertTrue(r1["degraded"])
                self.assertGreaterEqual(r1["backoff_seconds"], 420.0)

                # Tick 2 (t=10300, +5m): strictly skipped via backoff -> ZERO retry storm!
                fake_clock["t"] = 10300.0
                mock_studio = unittest.mock.MagicMock()
                with patch.object(A, "run_heartbeat_with_focus", mock_studio):
                    r2 = life_engine._run_scheduled_studio_if_due({"studio_enabled": True, "studio_interval_seconds": 300}, {"autonomy_paused": False}, automatic=True)
                self.assertTrue(r2["skipped"])
                self.assertEqual(r2["reason"], "backoff")
                mock_studio.assert_not_called()

                # Tick 3 (t=10450, after 420s backoff expires): bounded recovery probe hits account_cooldown -> fails=2, backoff >= 720s
                fake_clock["t"] = 10450.0
                with patch.object(A, "run_heartbeat_with_focus", return_value={
                    "ok": False, "degraded": True, "action": "", "llm_error_category": "account_cooldown",
                    "http_status": None, "retry_after_seconds": 600.0,
                }):
                    r3 = life_engine._run_scheduled_studio_if_due({"studio_enabled": True, "studio_interval_seconds": 300}, {"autonomy_paused": False}, automatic=True)
                self.assertTrue(r3["recovery_probe"])
                self.assertGreaterEqual(r3["backoff_seconds"], 720.0)

                # Tick 4 (t=11200, after 720s backoff expires): recovery probe succeeds with voluntary do_nothing!
                fake_clock["t"] = 11200.0
                with patch.object(A, "run_heartbeat_with_focus", return_value={"ok": True, "degraded": False, "action": "do_nothing"}):
                    r4 = life_engine._run_scheduled_studio_if_due({"studio_enabled": True, "studio_interval_seconds": 300}, {"autonomy_paused": False}, automatic=True)
                self.assertTrue(r4["recovered_from_fault"])
                st_final = json.loads((dd / ".studio_state.json").read_text())
                self.assertEqual(st_final["consecutive_failures"], 0)
                self.assertEqual(st_final["backoff_until"], 0)
                self.assertEqual(st_final["last_recovery_duration_sec"], 1200.0)
                self.assertEqual(st_final["stats"]["faults"], 2)
                self.assertEqual(st_final["stats"]["skipped_backoff"], 1)
                self.assertEqual(st_final["stats"]["voluntary_quiet"], 1)
                self.assertEqual(st_final["stats"]["faults_by_category"], {"rate_limited": 1, "account_cooldown": 1})
                # Active WIP project remained intact throughout fault/recovery!
                self.assertEqual(json.loads((dd / "active_project.json").read_text())["id"], "wip_lamp")

    def test_maintenance_24h_upgrade_gate_defers_short_window_and_enforces_idempotency(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_repo = root / "repo"
            (fake_repo / "data").mkdir(parents=True)
            # Only 12h of heartbeats -> MUST defer!
            rows = [
                {"timestamp": f"2026-12-18T{h:02d}:00:00", "trigger_source": "scheduled_heartbeat", "decision_id": f"d_{h}", "action": "do_nothing", "ok": True, "degraded": False}
                for h in range(8, 20)
            ]
            (fake_repo / "data" / "studio_history.jsonl").write_text("\n".join(json.dumps(r) for r in rows) + "\n", encoding="utf-8")
            st_dir = root / "state"
            with patch.object(M24, "_http_state", return_value={"room_pid": 95533, "home_live": True, "autonomy_paused": False, "room_layout": {"items": []}}):
                res_early = M24.seal_and_upgrade(
                    repo=fake_repo,
                    target_branch="round67",
                    rollback_sha="9fff939",
                    state_dir=st_dir,
                    backup_root=root / "backups",
                    baseline_start_iso="2026-12-18T07:48:00+08:00",
                    min_hours=24.0,
                    dry_run=True,
                )
            self.assertFalse(res_early["ok"])
            self.assertEqual(res_early["status"], "deferred_insufficient_effective_window")
            self.assertGreater(res_early["shortfall_minutes"], 0)

            # Completion marker prevents duplicate execution
            (st_dir / "maintenance_r67_completed.json").write_text(json.dumps({"ok": True, "deployed_sha": "abc1234"}), encoding="utf-8")
            res_dup = M24.seal_and_upgrade(
                repo=fake_repo,
                target_branch="round67",
                rollback_sha="9fff939",
                state_dir=st_dir,
                backup_root=root / "backups",
                baseline_start_iso="2026-12-18T07:48:00+08:00",
                min_hours=24.0,
                dry_run=True,
            )
            self.assertTrue(res_dup["ok"])
            self.assertEqual(res_dup["status"], "already_completed_idempotent")


if __name__ == "__main__":
    unittest.main()
