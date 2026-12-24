"""Synthetic receipts, model replies and clocks. No live room or model."""
import datetime as dt
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_room_freedom import RoomFixture
import autonomous_studio
from studio import needs, need_body
from studio.state import append_jsonl

START = "2026-12-21T23:59:55"
END = "2026-12-22T00:00:07"
NEXT = "2026-12-23T12:00:00"


def compact(data):
    return json.dumps(data, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


class MealRecovery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.base = Path(tmp.name)
        self.path = self.base / ".kitchen" / "state.json"
        self.path.parent.mkdir()
        self.journal = self.base / ".home_life" / "2026-12-22.jsonl"
        self.needs = self.base / ".needs" / "state.json"
        (self.base / "needs_policy.json").write_text('{"enabled":true}')
        self.receipt = dict(ok=True, execution_status="in_transit", meal_managed=True,
                            decision_id="cook1", active_room_id="kitchen",
                            item_id="table", target_interact_cell=[4, 2])
        self.record = dict(decided_by="kuangquanshui_llm", action="daily_activity", ok=True, degraded=False,
                           trigger_source="scheduled_heartbeat", execution_status="accepted", isolated=True,
                           decision_id="cook1", timestamp=START, target_item="table",
                           outcome=dict(item_type="dining_table", item_id="table", room_id="kitchen",
                                        interaction_mode="eat", room_receipt=self.receipt))
        self.event = dict(decision_id="cook1", source="autonomous_studio", pending_since=START, isolated=True,
                          event_id="meal1", started=START, ended=END, status="completed", outcome="reached",
                          contact=True, reached_target=True, landed=[4, 2], target=[4, 2], room_id="kitchen",
                          object_id="table", item="dining_table", requested="eat", actual="eat", meal_satiety=20)
        with needs._journal(self.base, True) as st:
            needs._select(st, ["satiety"], START)
            st["values"]["satiety"] = 30
            need_body.remember_use(st, self.record)
            st["generation"] += 1
        self.before = self.needs.read_bytes()

    def save(self, event, *, consumed=True, valid=True):
        row = compact(event)
        receipt = {"row": row, "sha256": digest(row) if valid else "0" * 64}
        doc = {"version": 1.0, "used": {digest("cook1"): consumed}, "meal_outbox": [receipt, receipt],
               "plates": [{"halves": 1, "name": "小菜"}]}
        doc["_checksum"] = digest(compact(doc))
        self.path.write_text(compact(doc))

    def settle(self, when=NEXT):
        needs.observe(self.base, {}, when, "freeze", isolated=True)
        return json.loads(self.needs.read_text())

    def test_recovery_after_midnight_with_replay_and_late_journal(self):
        self.save(self.event)
        inventory = self.path.read_bytes()
        # A power loss can tear the final UTF-8 character of the experience log.
        self.journal.parent.mkdir()
        self.journal.write_bytes(b'{"item":"\xe6')
        st = self.settle()
        self.assertEqual((st["values"]["satiety"], st["pending"], st["settled"]), (50, {}, ["meal1"]))
        self.journal.write_bytes(b"")
        append_jsonl(self.journal, self.event)
        self.assertEqual(self.settle()["values"], {"satiety": 50})
        self.assertEqual(self.path.read_bytes(), inventory)

    def test_offset_log_with_local_clock(self):
        end = dt.datetime.fromisoformat(END).astimezone(dt.timezone.utc)
        append_jsonl(self.journal, dict(self.event, ended=end.isoformat().replace("+00:00", "Z")))
        self.assertEqual(self.settle()["values"], {"satiety": 50})

    def test_missing_portion_does_not_hide_valid_receipt(self):
        self.save(self.event)
        append_jsonl(self.journal, dict(self.event, meal_satiety=None))
        self.assertEqual(self.settle()["values"], {"satiety": 50})
        self.assertEqual(self.settle()["values"], {"satiety": 50})

    def test_real_living_meal(self):
        (self.base / "needs_policy.json").write_text('{"enabled":true,"mode":"living"}')
        self.needs.unlink()
        self.needs = self.needs.with_name("living.json")
        with needs._journal(self.base, True) as st:
            needs._select(st, ["satiety"], START)
            st["values"]["satiety"] = 50
            need_body.remember_use(st, self.record)
            st["generation"] += 1
        self._real_meal(70)

    def test_real_godot_half_meal_with_no_terminal_journal(self):
        self._real_meal(50)

    def _real_meal(self, expected):
        before = json.loads(self.needs.read_text())["values"]
        root = self.base.resolve()
        scripts = root / "scripts" / "integrations"
        scripts.mkdir(parents=True)
        source = Path(__file__).resolve().parents[1] / "scripts" / "integrations"
        for script in ("kitchen", "kitchen_extras", "tableware", "pantry", "meal_receipt", "dining", "shared_prep", "cookbook"):
            shutil.copyfile(source / (script + ".gd"), scripts / (script + ".gd"))
        (root / "project.godot").write_text('config_version=5\n[application]\nconfig/name="TestDinner"\n')
        (root / "event.json").write_text(compact(dict(self.event, topic="PRIVATE", meal_satiety=40)))
        (root / "test.gd").write_text("""extends SceneTree
func _initialize():
    var kitchen = preload("res://scripts/integrations/kitchen.gd").new()
    kitchen.setup("res://.kitchen/state.json")
    assert(kitchen.supply({"op":"meal"}).ok)
    var plate = kitchen.snapshot().stored[0].id
    assert(kitchen.begin("fridge", {"op":"serve","id":plate}, "serve").ok)
    assert(kitchen.finish("serve").ok)
    assert(kitchen.begin("dining_table", {"op":"eat","id":plate,"halves":1}, "cook1").ok)
    var fact = JSON.parse_string(FileAccess.get_file_as_string("res://event.json"))
    assert(kitchen.finish("cook1", fact).satiety == 20)
    assert(not kitchen.finish("cook1", fact).ok)
    quit()
""")
        proc = subprocess.run(
            [os.environ.get("GODOT_BIN", "godot"), "--headless", "--path", str(root),
             "--script", "test.gd", "--quit-after", "2"], cwd=root, capture_output=True, text=True,
            env={"PATH": os.environ["PATH"], "HOME": str(root), "TMPDIR": str(root)}, timeout=20)
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertNotIn("ERROR:", proc.stdout + proc.stderr)
        self.assertFalse(self.journal.exists())
        self.assertNotIn("PRIVATE", self.path.read_text())
        saved = json.loads(self.path.read_text())
        self.assertEqual(saved["plates"][0]["halves"], 1)
        self.assertEqual(len(saved["meal_outbox"]), 1)
        self.assertEqual(self.settle()["values"], dict(before, satiety=expected))
        self.assertEqual(self.settle()["values"], dict(before, satiety=expected))

    def test_late_receipt_after_interrupted_save_and_normal_log(self):
        self.assertIn("cook1", self.settle()["pending"])
        self.save(self.event)
        append_jsonl(self.journal, self.event)
        self.assertEqual(self.settle()["values"], {"satiety": 50})
        self.assertEqual(self.settle()["settled"], ["meal1"])

    def test_interruption_blocks_a_conflicting_completion(self):
        self.save(self.event)
        append_jsonl(self.journal, dict(self.event, status="interrupted"))
        with self.journal.open("ab") as stream:
            stream.write(b'{"item":"\xe6')
        self.assertEqual(self.settle()["values"], {"satiety": 30})
        self.assertEqual(self.settle()["pending"], {})

    def test_recovery_checks_original_contact_authority_and_receipt(self):
        for change in [dict(contact=False), dict(contact=1), dict(isolated=False), dict(isolated=None),
                       dict(target=[8, 2]), dict(landed=[0, 2]), dict(outcome="partial"), dict(test=True),
                       dict(source="visitor"), dict(decision_id="other"), dict(event_id=""), dict(item="stove"),
                       dict(room_id="other"), dict(actual="cook"), dict(requested="cook"), dict(meal_satiety=80),
                       dict(pending_since=END), dict(ended=START, started=END), dict(status="partial")]:
            with self.subTest(change=change):
                self.needs.write_bytes(self.before)
                self.save(dict(self.event, **change))
                self.assertEqual(self.settle()["values"], {"satiety": 30})
        for kwargs in [dict(consumed=False), dict(valid=False)]:
            self.needs.write_bytes(self.before)
            self.save(self.event, **kwargs)
            self.assertEqual(self.settle()["values"], {"satiety": 30})
        self.needs.write_bytes(self.before)
        self.save(self.event)
        self.path.write_bytes(self.path.read_bytes().replace(b'"halves":1', b'"halves":2'))
        self.assertEqual(self.settle()["values"], {"satiety": 30})
        self.save(self.event)
        self.path.rename(self.base / "linked.json")
        self.path.symlink_to(self.base / "linked.json")
        self.assertEqual(self.settle()["values"], {"satiety": 30})

    def test_revoke_and_rejoin_does_not_replay(self):
        with needs._journal(self.base, True) as st:
            needs._select(st, [], END)
            needs._select(st, ["satiety"], NEXT)
            st["generation"] += 1
        self.save(self.event)
        self.assertEqual(self.settle()["values"], {"satiety": 30})

    def test_no_credit_for_guest_presence_unarmed_and_late_enabled_meals(self):
        self.save(self.event)
        for update in [dict(trigger_source="visitor"), dict(trigger_source="manual"),
                       dict(isolated=False), dict(ok=False), dict(decided_by="guest"),
                       dict(outcome=dict(self.record["outcome"], interaction_mode="table_sit"))]:
            ledger = json.loads(self.before)
            ledger["pending"].clear()
            need_body.remember_use(ledger, dict(self.record, **update))
            need_body.settle(ledger, self.base, dt.datetime.fromisoformat(NEXT))
            self.assertEqual(ledger["values"], {"satiety": 30}, update)
            self.assertEqual(ledger["pending"], {}, update)
        ledger = needs._blank(True)
        need_body.remember_use(ledger, self.record)
        needs._select(ledger, ["satiety"], NEXT)
        need_body.settle(ledger, self.base, dt.datetime.fromisoformat(NEXT))
        self.assertEqual(ledger["values"], {"satiety": 85})


class PersonalSettings(RoomFixture):
    def setUp(self):
        super().setUp()
        self.book = self.base / ".needs" / "state.json"
        (self.base / "needs_policy.json").write_text('{"enabled":true,"allowed":["energy","fun"]}')
        self.when = dt.datetime.fromisoformat(START)
        self.calls = []

    def state(self):
        return dict(super().state(), home_live=True,
                    need_clock=dict(session="a", online_s=0, rest_s=0, room_visit=0))

    def step(self, choice=None, trigger="scheduled_heartbeat"):
        def choose(prompt, payload):
            self.calls.append((needs.PROMPT in prompt, needs.SETTINGS in prompt, payload.get("life_needs")))
            return dict(action="keep_current", needs=choice)

        self.when += dt.timedelta(minutes=5)
        result = autonomous_studio.step(data_dir=self.base, http_callable=self.bridge, llm_callable=choose,
                                        trigger=trigger, now_iso_override=self.when.isoformat())
        self.assertTrue(result.get("ok"), result)
        self.assertNotIn("needs", result)
        return self.calls[-1]

    def test_reopen_once_by_her_own_choice(self):
        self.assertEqual(self.step(), (True, False, dict(available=["energy", "fun"], participating=[])))
        before = self.book.stat().st_mtime_ns
        self.assertEqual(self.step(), (False, True, None))
        self.assertEqual(self.step(dict(open_settings=True), trigger="manual"), (False, False, None))
        self.assertEqual(self.step(dict(participate=["energy"])), (False, True, None))
        self.assertEqual(self.book.stat().st_mtime_ns, before)
        self.assertEqual(self.step(dict(open_settings=True)), (False, True, None))
        self.assertEqual(len(self.calls), 5)
        self.assertEqual(json.loads(self.book.read_text())["enabled"], [])
        self.assertEqual(self.step(), (True, False, dict(available=["energy", "fun"], participating=[])))
        self.assertEqual(self.step(), (False, True, None))
        self.step(dict(open_settings=True))
        self.step(dict(participate=["energy"]))
        self.assertEqual(json.loads(self.book.read_text())["values"], {"energy": 85})
        self.assertNotIn("open_settings", (self.base / "studio_history.jsonl").read_text())

    def test_explicit_opt_out_and_later_private_change(self):
        self.step(dict(participate=["fun"], ratings={"fun": 29}))
        self.step(dict(participate=[]))
        before = self.book.read_bytes()
        for choice in [None, {"open_settings": 1}, dict(open_settings=True, participate=["satiety"]),
                       dict(open_settings=False, participate=["fun"]), dict(ratings={"fun": 99})]:
            self.assertEqual(self.step(choice), (False, True, None))
            self.assertEqual(self.book.read_bytes(), before)
        self.assertEqual(self.step(dict(open_settings=True, participate=["energy"])), (False, True, None))
        ledger = json.loads(self.book.read_text())
        self.assertEqual(ledger["values"], {"energy": 85, "fun": 29})
        self.assertEqual(ledger["enabled"], ["energy"])
        self.assertIsNone(ledger["clock"])
        self.assertEqual(ledger["since"], {"energy": self.when.isoformat()})

    def test_stale_or_invalid_private_response_stays_dormant(self):
        self.step()
        ticket = needs.prepare(self.base, self.state(), {}, START, "scheduled_heartbeat", isolated=True)
        self.assertTrue(ticket["dormant"])
        request = dict(open_settings=True, participate=["fun"])
        record = dict(decision_id="request", trigger_source="scheduled_heartbeat", timestamp=START,
                      decided_by="kuangquanshui_llm", ok=True, degraded=False, isolated=True)
        before = self.book.read_bytes()
        for update in [dict(degraded=True), dict(isolated=False), dict(trigger_source="manual"),
                       dict(timestamp=END), dict(ok=False), dict(decided_by="guest")]:
            needs.finish(self.base, self.state(), ticket, request, dict(record, **update))
            self.assertEqual(self.book.read_bytes(), before)
        self.step(dict(open_settings=True, participate=["energy"]))
        needs.finish(self.base, self.state(), ticket, request, record)
        self.assertEqual(json.loads(self.book.read_text())["enabled"], ["energy"])
