"""Only invented room state and mocked model output. No provider or live bridge calls."""
import json
from pathlib import Path
import sys
import time
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_room_freedom import RoomFixture
import autonomous_studio as studio
import life_engine
import visitor_agency
from studio import standby


def events(output):
    return ("\n".join(json.dumps(e) for e in [
        {"type": "thread.started"}, {"type": "turn.started"},
        {"type": "item.completed", "item": {"type": "agent_message", "text": json.dumps(output)}},
        {"type": "turn.completed"}])).encode()


class StandbyTest(RoomFixture):
    def setUp(self):
        super().setUp()
        self.policy = self.base / "studio_standby.json"
        self.st = self.base / ".studio_state.json"
        self.original = dict(last_studio_at=time.time() - 600, last_error_category="auth_error",
                             last_http_status=401, consecutive_failures=8, backoff_until=time.time()+2200)
        self.st.write_text(json.dumps(self.original))
        self.settings = dict(enabled=True, model="gpt-6.3-astra", reasoning_effort="medium")
        self.policy.write_text(json.dumps(self.settings))
        (self.base / "needs_policy.json").write_text('{"enabled":true}')
        self.primer = patch.object(life_engine, "DATA_DIR", self.base)
        self.primer.start()
        self.addCleanup(self.primer.stop)

    def state(self):
        return dict(super().state(), home_live=True, need_clock=dict(
            session="test", online_s=3, rest_s=0, room_visit=1, cell_visit=1))

    def schedule(self, **cfg):
        return life_engine._run_scheduled_studio_if_due(cfg, self.state(), True)

    def test_opt_in_provider_and_strict_result(self):
        self.assertTrue(standby.authorized(self.base))
        self.assertEqual(standby._parse(events(dict(action="keep_current"))), dict(action="keep_current"))
        for bad in [b"raw-private-output", b"{}", events({"no-action": "secret"}),
                    events({"action": "rest"}) + b'\n{"type":"turn.failed"}',
                    b'{"type":"item.started","item":{"type":"mcp_tool_call"}}\n' + events({"action":"rest"})]:
            with self.assertRaises(visitor_agency.LLMCallError) as exc:
                standby._parse(bad)
            self.assertNotIn("private", str(exc.exception))
        for bad in [dict(enabled=1), dict(enabled=False), dict(model="any"), dict(reasoning_effort="low")]:
            self.policy.write_text(json.dumps({**self.settings, **bad}))
            self.assertFalse(standby.authorized(self.base))
        self.policy.unlink()
        with patch.object(studio, "run_heartbeat_with_focus", side_effect=AssertionError):
            self.assertEqual(self.schedule()["reason"], "backoff")

    def test_primary_recovery_and_sleep_gate(self):
        with patch.object(studio, "run_heartbeat_with_focus", return_value={"ok": True, "action": "rest"}) as call:
            self.assertEqual(self.schedule(studio_enabled=False)["reason"], "disabled_or_paused")
            with patch("sleep_schedule.check_wake_gate", return_value={"should_run": False}):
                self.assertEqual(self.schedule()["reason"], "voluntary_sleep")
            call.assert_not_called()
            self.st.write_text(json.dumps(dict(self.original, backoff_until=time.time()-1)))
            self.assertTrue(self.schedule()["recovered_from_fault"])
            self.assertFalse(call.call_args.kwargs.get("use_standby"))
            self.assertEqual(self.schedule()["reason"], "rate_limited")
            self.assertEqual(call.call_count, 1)
            self.assertEqual(json.loads(self.st.read_text())["backoff_until"], 0)

    def test_skipped_probe_does_not_claim_recovery(self):
        self.st.write_text(json.dumps(dict(self.original, backoff_until=time.time()-1)))
        with patch.object(studio, "run_heartbeat_with_focus", return_value={"skipped":True}):
            self.assertNotIn("recovered_from_fault", self.schedule())
        self.assertEqual(json.loads(self.st.read_text())["consecutive_failures"],8)

    def test_backup_failure_never_retries_or_resets_primary(self):
        with patch.object(studio, "run_heartbeat_with_focus", return_value=dict(
                ok=False, degraded=True, execution_status="llm_error")) as call:
            self.assertTrue(self.schedule()["degraded"])
            self.assertTrue(call.call_args.kwargs["use_standby"])
            self.assertEqual(self.schedule()["reason"], "backoff")
            self.assertEqual(call.call_count, 1)
        status = json.loads(self.st.read_text())
        self.assertGreater(status["standby_retry_at"], time.time())
        for k in ("last_error_category", "consecutive_failures", "last_http_status", "backoff_until"):
            self.assertEqual(status[k], self.original[k])

    def test_automatic_decision_uses_same_role_and_private_consent(self):
        def simulated(prompt, folder):
            self.assertIn(studio.SYSTEM_PROMPT, prompt.decode())
            self.assertIn("life_needs", prompt.decode())
            self.assertTrue(Path(folder).is_dir())
            return standby._parse(events(dict(action="keep_current", needs={"participate": ["energy"]})))
        with patch.object(studio, "DATA_DIR", self.base), patch.object(studio, "_http_json", self.bridge), \
                patch.object(studio.mac_workspace, "DEFAULT_WORKSPACE_ROOT", self.base / "ws"), \
                patch.object(visitor_agency, "call_real_llm", side_effect=AssertionError), \
                patch.object(standby, "_execute", side_effect=simulated) as run:
            r = self.schedule()
            self.assertTrue(r.get("ok"), r)
            self.assertEqual(run.call_count, 1)
            self.assertEqual(self.schedule()["reason"], "rate_limited")
            self.assertEqual(run.call_count, 1)
        row = json.loads((self.base / "studio_history.jsonl").read_text().splitlines()[-1])
        self.assertEqual(row["inference_model"], "gpt-6.3-astra")
        self.assertEqual(row["reasoning_effort"], "medium")
        self.assertNotIn("needs", row)
        self.assertEqual(json.loads((self.base / ".needs/state.json").read_text())["enabled"], ["energy"])
        self.assertEqual(json.loads(self.st.read_text())["backoff_until"], self.original["backoff_until"])
        self.assertEqual([p for p, b in self.posts], ["/hold_decision"])

    def test_stale_result_never_writes_consent_or_moves(self):
        def stale(prompt, folder):
            self.fault = "autonomy_paused"
            return dict(action="daily_activity", item_id="sunny_cat", needs=dict(participate=["fun"]))
        with patch.object(studio, "DATA_DIR", self.base), patch.object(studio, "_http_json", self.bridge), \
                patch.object(studio.mac_workspace, "DEFAULT_WORKSPACE_ROOT", self.base / "ws"), \
                patch.object(standby, "_execute", side_effect=stale):
            result = self.schedule()
            self.assertTrue(result["degraded"])
            self.assertEqual(result["llm_error_category"], "standby_stale")
            self.assertEqual(result["inference_model"], standby.MODEL)
        self.assertFalse(self.posts)
        state = json.loads((self.base / ".needs/state.json").read_text())
        self.assertFalse(state["offered"])
        self.assertFalse(state["enabled"])

    def test_focus_step_and_root_keep_provider(self):
        def burst(fn, **kwargs):
            fn(trigger="scheduled_heartbeat")
            return fn(trigger="focus_continuation")
        with patch.object(studio.focus_session, "run_with_focus", side_effect=burst), \
                patch.object(studio, "step", side_effect=[{"decision_id":"first"}, {"decision_id":"next"}]) as step:
            result = self.schedule()
            self.assertEqual(result["decision_id"], "next")
            self.assertTrue(all(c.kwargs["use_standby"] for c in step.call_args_list))
            self.assertEqual(step.call_args.kwargs["focus_root_decision_id"], "first")

    def test_revocation_does_not_apply_pending_plan(self):
        def revoke(prompt, folder):
            self.policy.unlink()
            return {"action": "keep_current"}
        with patch.object(standby, "_execute", side_effect=revoke), self.assertRaises(visitor_agency.LLMCallError):
            standby.decide(self.base, "dummy", {})
        with patch.object(standby, "_execute", side_effect=AssertionError):
            result = studio.step(True, self.base, http_callable=self.bridge,
                                 trigger="manual", use_standby=True)
            self.assertTrue(result["skipped"])
            self.assertFalse(self.posts)



    def test_single_429_handoff_preserves_primary_wait_and_one_decision(self):
        self._check_handoff(studio.primary.SOURCE)

    def test_paid_route_honours_retry_after_before_backup(self):
        self._check_handoff(studio.primary.PAID)

    def _check_handoff(self, route):
        # Route identity is part of the eligibility gate. Fake that identity
        # only while the transport, primary and backup are all intercepted.
        (self.base / "studio_primary.json").write_text(json.dumps(route))
        self.st.write_text(json.dumps(dict(self.original, backoff_until=time.time()-1)))
        fault = visitor_agency.LLMCallError("HTTP 429", error_category="rate_limited",
                                             http_status=429, retry_after_seconds=12000)
        def decide(base, prompt, payload):
            saved = json.loads(self.st.read_text())
            self.assertGreater(saved["backoff_until"], time.time()+11998)
            self.assertNotIn("owner_goal", payload)
            return {"action":"keep_current"}
        with patch.object(studio, "DATA_DIR", self.base), patch.object(studio, "_http_json", self.bridge), \
                patch.object(studio.mac_workspace, "DEFAULT_WORKSPACE_ROOT", self.base / "ws"), \
                patch.object(visitor_agency, "call_real_llm", side_effect=fault) as primary_call, \
                patch.object(standby, "decide", side_effect=decide) as backup, \
                patch.object(studio, "BRIDGE_URL", "http://127.0.0.1:17890"):
            result = self.schedule()
            self.assertTrue(result.get("ok"), result)
            self.assertEqual(result["primary_http_status"], 429)
            self.assertEqual(result["inference_provider"], "codex_exec")
            self.assertEqual(self.schedule()["reason"], "rate_limited")
            self.assertEqual(primary_call.call_count, 1)
            self.assertEqual(primary_call.call_args.kwargs["studio_model"], route["inference_model"])
            self.assertEqual(backup.call_count, 1)
        self.assertEqual(len((self.base / "studio_history.jsonl").read_text().splitlines()), 1)
        self.assertEqual([p for p, b in self.posts], ["/hold_decision"])
        self.assertEqual(json.loads(self.st.read_text())["consecutive_failures"], 9)

    def test_chat_limit_respected_by_manual_and_scheduled_studio(self):
        (self.base/"studio_primary.json").write_text(json.dumps(studio.primary.SOURCE))
        self.st.unlink()
        deadline = time.time()+9000
        (self.base/".primary_wait.json").write_text(json.dumps({"until":deadline}))
        with patch.object(studio,"run_heartbeat_with_focus",return_value={"ok": True}) as call:
            result = life_engine._run_scheduled_studio_if_due({}, self.state(), False)
            self.assertEqual(result["reason"], "backoff")
            call.assert_not_called()
            self.assertTrue(self.schedule()["ok"])
            self.assertTrue(call.call_args.kwargs["use_standby"])
            self.assertEqual(json.loads(self.st.read_text())["backoff_until"], deadline)

    def test_global_never_immediately_retries_429(self):
        import subprocess
        proc = subprocess.CompletedProcess([], 1, stdout="", stderr="HTTP 429 retry-after: 2")
        with patch.object(visitor_agency.subprocess, "run", return_value=proc) as call:
            with self.assertRaises(visitor_agency.LLMCallError):
                visitor_agency.call_real_llm("dummy", {}, studio_global=True)
            self.assertEqual(call.call_count, 1)
        self.assertEqual(visitor_agency._extract_retry_after_py(14400), 14400)


if __name__ == "__main__":
    unittest.main()
