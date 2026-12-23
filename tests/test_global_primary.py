"""Offline routing checks. No real provider or live bridge."""
import json
import sys
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_room_freedom import RoomFixture
import autonomous_studio as studio
import visitor_agency
from studio import primary


class GlobalPrimary(RoomFixture):
    def state(self):
        return dict(super().state(), home_live=True, autonomy_paused=False)

    def test_fixed_route(self):
        config = self.base / "studio_primary.json"
        self.assertFalse(primary.enabled(self.base))
        config.write_text(json.dumps(dict(primary.SOURCE, url="https://invalid.invalid")))
        with self.assertRaises(ValueError):
            primary.enabled(self.base)

    def test_paid_only_by_explicit_configuration(self):
        cfg = self.base/"studio_primary.json"
        cfg.write_text(json.dumps(primary.PAID))
        free = dict(consecutive_failures=11, last_error_category="rate_limited", backoff_until=9999999999)
        (self.base/".studio_state.json").write_text(json.dumps(free))
        paid = primary.model_state(free, primary.PAID)
        self.assertFalse(paid.get("backoff_until"))
        self.assertEqual(primary.model_state(paid, primary.SOURCE)["backoff_until"], free["backoff_until"])
        self.assertEqual(primary.model_state(dict(free,last_retry_after_seconds=600), primary.PAID)
                         ["backoff_until"], free["backoff_until"])
        self.assertFalse(primary.wait_for_studio(self.base))
        self.assertEqual(primary.auxiliary_route(self.base), ["--studio-global", "deepseek-v4.1-flash-sg"])
        with patch.object(studio, "DATA_DIR", self.base), patch.object(studio, "_http_json", self.bridge), \
                patch.object(studio.mac_workspace, "DEFAULT_WORKSPACE_ROOT", self.base / "ws"), \
                patch.object(visitor_agency, "call_real_llm", return_value={"action":"keep_current"}) as call:
            result = studio.step(True, self.base, trigger="scheduled_heartbeat")
            self.assertEqual(call.call_args.kwargs["studio_model"], primary.PAID["inference_model"])
            self.assertEqual(result["inference_model"], primary.PAID["inference_model"])

    def test_studio_and_revocation(self):
        config = self.base / "studio_primary.json"
        config.write_text(json.dumps(primary.SOURCE))
        with patch.object(studio, "DATA_DIR", self.base), patch.object(studio, "_http_json", self.bridge), \
                patch.object(studio.mac_workspace, "DEFAULT_WORKSPACE_ROOT", self.base / "ws"), \
                patch.object(visitor_agency, "call_real_llm", return_value={"action":"keep_current"}) as call:
            result = studio.step(True, self.base, trigger="scheduled_heartbeat")
            self.assertTrue(call.call_args.kwargs["studio_global"])
            self.assertEqual(result["inference_provider"], "workbuddy-global")
            self.assertFalse(result["degraded"])
            def revoke(*args, **kwargs):
                config.unlink()
                return {"action": "keep_current"}
            call.side_effect = revoke
            result = studio.step(True, self.base, trigger="focus_continuation")
            self.assertEqual(result["llm_error_category"], "primary_stale")
