import datetime as dt
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import home_life as home


class FakeNAS:
    def __init__(self):
        self.rows = []
        self.writes = 0
        self.timeout = False

    def __call__(self, route, payload):
        assert payload["user_id"] == "muika"
        if route == "/search":
            return {
                "results": [
                    r
                    for r in self.rows
                    if r["metadata"]["home_id"] == payload["filters"]["home_id"]
                ]
            }
        assert route == "/memories" and payload["infer"] is False
        self.writes += 1
        self.rows.append(
            {
                "user_id": "muika",
                "id": str(self.writes),
                "metadata": payload["metadata"],
                "role": "assistant",
                "memory": payload["messages"][0]["content"],
            }
        )
        if self.timeout:
            raise TimeoutError
        return {"results": [{"id": str(self.writes)}]}


class HomeTest(unittest.TestCase):
    def setUp(self):
        d = tempfile.TemporaryDirectory()
        self.addCleanup(d.cleanup)
        self.root = Path(d.name)
        self.now = dt.datetime.now().replace(hour=13, minute=5)
        self.day = self.now.date().isoformat()
        self.path = self.root / (self.day + ".jsonl")
        self.config = {"enabled": True, "write_home": True, "generate_wishes": True}
        self.state = {
            "home_live": True,
            "wishes": [],
            "room_layout": {"items": [{"id": s, "type": s} for s in ("window", "easel", "bed")]},
        }
        self.nas = FakeNAS()
        self.proposal = {
            "title": "我想画下窗外云朵的三种形状",
            "basis": "window",
            "targets": ["easel", "window"],
        }
        for name in ("window", "bed", "window", "easel"):
            self.event(name)

    def event(self, item):
        with self.path.open("a") as f:
            f.write(
                json.dumps(
                    {
                        "item": item,
                        "ended": self.day + "T12:59:30",
                        "started": self.day + "T12:59:20",
                        "thought": "私密原文",
                    }
                )
                + "\n"
            )

    def add(self, w):
        self.state["wishes"].append(w)
        return {"ok": True, "wish": w}

    def tick(self):
        with (
            patch.object(home.memory, "connect", return_value=self.nas),
            patch.object(home.memory, "ask_persona", return_value=self.proposal),
        ):
            return home.sync(
                self.root, self.config, self.state, lambda: self.state, self.add, self.now
            )

    def test_provenance_and_cadence(self):
        result, wish = self.tick()
        self.assertEqual(wish["mem0_id"], self.nas.rows[0]["id"])
        self.assertEqual(result["status"], "wish_saved")
        self.assertEqual(self.nas.rows[0]["metadata"]["event_count"], 4)
        self.assertNotIn("私密原文", self.nas.rows[0]["memory"])
        self.event("bed")
        self.tick()
        self.assertEqual(self.nas.writes, 1)
        self.now += dt.timedelta(hours=3)
        self.tick()
        self.assertEqual(self.nas.writes, 2)
        self.assertEqual(len(self.state["wishes"]), 1)

    def test_lost_ack_does_not_duplicate(self):
        self.nas.timeout = True
        self.assertTrue(self.tick()[0]["pending"])
        self.assertFalse(self.state["wishes"])
        self.event("bed")
        self.assertIsNotNone(self.tick()[1])
        self.assertEqual(self.nas.writes, 1)

    def test_unsupported_goal(self):
        self.proposal["targets"] = ["missing"]
        self.assertIsNone(self.tick()[1])
        self.assertEqual(self.nas.writes, 1)

    def test_no_fake_evidence(self):
        self.proposal["basis"] = "sunny_cat"
        self.assertIsNone(self.tick()[1])

    def test_no_paused_or_disabled_writes(self):
        self.state["home_live"] = False
        self.tick()
        self.state["home_live"] = True
        self.config["write_home"] = False
        self.tick()
        self.assertEqual(self.nas.writes, 0)

    def test_wrong_owner_stops_retry(self):
        self.nas.timeout = True
        self.tick()
        self.nas.rows[0]["user_id"] = "different"
        self.assertIsNone(self.tick()[1])
        self.assertEqual(self.nas.writes, 1)

    def test_missing_readback(self):
        self.nas.timeout = False

        def invisible(route, body):
            return {"results": []} if route == "/search" else self.nas(route, body)

        batch = home.make_batch(self.root, {}, self.now)
        for _ in range(2):
            self.assertRaises(
                ValueError, home.deliver, invisible, batch, lambda: True, lambda: None
            )
        self.assertEqual(self.nas.writes, 1)

    def test_interrupted_and_partial_records(self):
        with self.path.open("a") as f:
            f.write(
                json.dumps(
                    {
                        "item": "bed",
                        "started": self.day + "T12:59:01",
                        "ended": self.day + "T12:59:02",
                    }
                )
                + "\n"
            )
            f.write('{"item":')
        events, end = home.read_events(self.path, 0)
        self.assertEqual(len(events), 4)
        self.assertLess(end, self.path.stat().st_size)


if __name__ == "__main__":
    unittest.main()
