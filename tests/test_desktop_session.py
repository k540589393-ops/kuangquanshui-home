"""No real room, network, or launchctl in these tests."""
from pathlib import Path
import datetime as dt
import signal
import io
import json
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
import desktop_session as S
from observe_home import coverage, read_rows


class DesktopSessionTests(unittest.TestCase):
    def test_zombie_children_are_scoped_and_optional(self):
        processes = "42 10 S\n101 42 Z\n102 42 Z+\n103 42 S\n104 103 Z\n"
        with patch.object(S.subprocess, 'check_output', return_value=processes):
            self.assertEqual(S.zombie_children(42), 2)
            self.assertEqual(S.zombie_children(102), 0)
            self.assertIsNone(S.zombie_children(999))
        with patch.object(S.subprocess, 'check_output', side_effect=OSError):
            self.assertIsNone(S.zombie_children(42))

    def test_old_or_missing_child_probes_never_mean_zero(self):
        def observed():
            return coverage(self.events, self.beats, self.now + 86400)["zombie_children"]
        self.assertEqual(observed(), dict(count=0, peak=None, latest=None))
        self.events[-3]["zombie_children"] = 8
        self.events[-2]["zombie_children"] = 0
        self.assertEqual(observed(), dict(count=2, peak=8, latest=None))
        self.events[-1]["zombie_children"] = 0
        self.assertEqual(observed(), dict(count=3, peak=8, latest=0))

    def test_unreadable_log_records_cannot_bridge_an_observation_gap(self):
        end = self.now + 86400
        with tempfile.TemporaryDirectory() as tmp:
            log = Path(tmp) / "local.jsonl"
            for records in (self.events, self.beats):
                with log.open("wb") as out:
                    for i, row in enumerate(records):
                        out.write(json.dumps(row).encode() + b"\n")
                        if i == 100:
                            out.write(b"{bad\n")
                parsed = list(read_rows(log))
                report = (coverage(parsed, self.beats, end) if records is self.events
                          else coverage(self.events, parsed, end))
                self.assertFalse(report["ready"])
                self.assertGreater(report["covered_seconds"], 0)
                self.assertEqual(report["breaks"].get("unreadable_record"), 1)
            with log.open("ab") as out:
                out.write(b'{"partial":"\xe4')
            report = coverage(self.events, read_rows(log), end)
            self.assertFalse(report["ready"])
            self.assertFalse(report["fresh"])
            self.assertEqual(report["covered_seconds"], 0)

    def test_child_streaks_require_adjacent_valid_samples(self):
        end = self.now + 86400
        for e, n in zip(self.events[-8:], [1, 0, 2, 1, None, 2, False, 1]):
            e["zombie_children"] = n
        report = coverage(self.events, self.beats, end)
        self.assertEqual(report["child_observations"],
                         dict(positive=5, longest_run=2, current_run=1, followed_by_zero=1))
        self.assertTrue(report["ready"])
        self.events[-1].pop("zombie_children")
        self.assertIsNone(coverage(self.events, self.beats, end)["child_observations"]["current_run"])
        self.events[-3]["paused"] = True
        report = coverage(self.events, self.beats, end)
        self.assertEqual(report["child_observations"]["positive"], 0)

    def test_reduced_probe_and_instance_check(self):
        values = dict(room_pid=42, home_live=True, autonomy_paused=False, fps=30.0,
                      private="excluded", nodes=123, draw_calls=False, orphans=0)
        with patch.object(S.urllib.request, "build_opener") as opener, \
                patch.object(S.subprocess, "check_output", side_effect=[b"555", b"f1\nf2"]), \
                patch.object(S, "zombie_children", return_value=0):
            request = opener.return_value.open
            request.side_effect = lambda *a, **kw: io.BytesIO(json.dumps(values).encode())
            result = S.sample(42)
            self.assertTrue(request.call_args[0][0].endswith("/health"))
            self.assertEqual(result, dict(pid=42, bridge=True, paused=False, fps=30, nodes=123,
                                          orphans=0, rss_kb=555, fds=2, zombie_children=0))
            self.assertEqual(S.sample(77), dict(pid=77, bridge=False))
            values["fps"] = 29.8
            with patch.object(S.subprocess, "check_output", return_value=b"555"):
                self.assertEqual(S.sample(42)["fps"], 30)

    def test_segment_trends_skip_warmup_and_missing_samples(self):
        for row in self.events[1:]:
            row["fps"] = 30
        self.events[1]["fps"] = 2
        for row in self.events[-16:]:
            row.update(fps=28, rss_kb=2048)
        self.events[-1].pop("fps")
        report = coverage(self.events, self.beats, self.now + 86400)
        self.assertEqual(report["resources"]["rss_kb"]["median_delta"], 1024)
        self.assertEqual(report["resources"]["fps"]["median_delta"], -2)
        self.assertIsNone(report["resources"]["fps"]["latest"])
        self.assertNotIn("nodes", report["resources"])
        self.events[-20]["paused"] = True
        report = coverage(self.events, self.beats, self.now + 86400)
        self.assertNotIn("median_delta", report["resources"]["fps"])

    def test_exit_policy(self):
        for code in [0, -signal.SIGTERM, -signal.SIGINT, -signal.SIGKILL]:
            self.assertIsNone(S.restart_delay(code, 0))
        self.assertEqual([S.restart_delay(-signal.SIGSEGV, x) for x in range(4)], [10, 20, 40, None])

    def test_lock_held_prevents_second_launch(self):
        with tempfile.TemporaryDirectory() as d, patch.object(S, 'DATA', Path(d)), patch.object(S.subprocess,'Popen') as pop:
            with (Path(d)/'.desktop.lock').open('a') as f:
                S.fcntl.flock(f, S.fcntl.LOCK_EX)
                S.supervise('unused')
                pop.assert_not_called()

    def setUp(self):
        self.now = dt.datetime(2026, 12, 20, 12).timestamp()
        at = lambda t: dt.datetime.fromtimestamp(self.now + t).isoformat()
        self.events = [dict(event='started', at=at(-1), pid=42)]
        self.events += [dict(event='sample', bridge=True, paused=False, rss_kb=1024, fds=10, pid=42, at=at(i)) for i in range(0,86401,120)]
        self.beats = [dict(timestamp=at(i), result_ok=True, action='plan', trigger_source='scheduled_heartbeat') for i in range(0,86401,300)]

    def test_real_coverage_required(self):
        now = self.now + 86400
        self.assertTrue(coverage(self.events, self.beats, now)['ready'])
        self.assertFalse(coverage(self.events, self.beats, now, 48)['ready'])
        self.assertFalse(coverage(self.events, self.beats, now+720)['ready'])
        self.assertFalse(coverage(self.events[:2]+self.events[-1:], self.beats, now)['ready'])
        self.assertFalse(coverage(self.events, [], now)['ready'])
        self.assertFalse(coverage(self.events, self.beats[:20], now)['ready'])
        self.assertFalse(coverage(self.events, self.beats[:20]+self.beats[30:], now)['ready'])
        self.events[320]['paused'] = True
        self.assertFalse(coverage(self.events, self.beats, now)['ready'])

    def test_no_pid_stitching(self):
        self.events.append(dict(self.events[-1], event='exit'))
        self.assertFalse(coverage(self.events, self.beats, self.now+86400)['ready'])
        self.events.append(dict(self.events[-1], event='started', pid=99))
        self.assertFalse(coverage(self.events, self.beats, self.now+86400)['ready'])

    def test_resource_evidence_and_life_result_are_required(self):
        end = self.now + 86400
        for key in ("rss_kb", "fds"):
            events = [dict(e) for e in self.events]
            events[100].pop(key)
            result = coverage(events, self.beats, end)
            self.assertFalse(result["ready"])
            self.assertEqual(result["breaks"], {"missing_resources":1})
        for field in (dict(result_ok=False), dict(pid=888), dict(isolated=True), dict(action="skip")):
            beats = list(self.beats)
            beats[90] = dict(beats[90], **field)
            result = coverage(self.events, beats, end)
            self.assertFalse(result["ready"])
            self.assertEqual(result["breaks"], {"invalid_heartbeat":1})
        self.assertFalse(coverage(self.events, self.beats[::-1], end)["ready"])
        self.assertFalse(coverage(self.events, self.beats + [{"trigger_source":"scheduled_heartbeat"}], end)["ready"])

    def test_full_two_day_window(self):
        delta = dt.timedelta(days=1)
        def shifted(row, key):
            return {**row, key:(dt.datetime.fromisoformat(row[key])+delta).isoformat()}
        events = self.events + [shifted(e, "at") for e in self.events[2:]]
        beats = self.beats + [shifted(b,"timestamp") for b in self.beats[1:]]
        report = coverage(events, beats, self.now + 172800, 48)
        self.assertTrue(report["ready"])
        self.assertEqual(report["remaining_seconds"], 0)
        self.assertEqual(report["breaks"], {})
