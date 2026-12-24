import unittest
from unittest.mock import patch

from studio import experience_links, workshop


class EvidenceEdges(unittest.TestCase):
    def test_only_accessible_control(self):
        item = dict(footprint=[1, 1], grid=[0, 0], interact_cell=[0, 1], rotation=0,
                    voxels=[[4, 1, 9], [4, 5, 5]])
        self.assertEqual(workshop.control_mount(item)[1], .55)
        item["voxels"].pop()
        with self.assertRaisesRegex(ValueError, "control_out_of_reach"):
            workshop.control_mount(item)

    def test_conflicts_are_order_independent(self):
        fact = dict(event_id="e", object_id="table", contact=True)
        def cite(rows):
            return experience_links.bind_choices({"cited_event_ids": ["e", "e"]},
                {"recent_room_facts": {"relevant_memories": rows}})["cited_facts"]
        self.assertEqual(cite([fact, fact]), [fact])
        for other in (dict(fact, contact=False), dict(fact, object_id="bed")):
            for pair in ([fact, other], [other, fact]):
                self.assertFalse(cite(pair))
                batches = [dict(at="t", facts=[row]) for row in pair]
                with patch.object(experience_links, "readbacks", return_value={"verified_batches": batches}):
                    current = dict(fact, readback_at="old")
                    experience_links.add_readback_context(None, [current])
                    self.assertNotIn("readback_at", current)
                    self.assertFalse(cite([current]))

    def test_continuous_rest(self):
        from studio import need_details
        def sample(steps):
            st = dict(enabled=["energy"], policy={"mode": "living"})
            at = 1000
            for seconds in steps:
                at += seconds
                need_details.elapsed(st, {}, dict(at=at, session="s"), 0, seconds)
            return st["details"]["energy"]
        self.assertEqual(sample([300, 900]), sample([300]*4))
        self.assertEqual(sample([300, 900])["rest"], 1200)

    def test_unrelated_feedback_and_declining_on_pause(self):
        from studio import needs
        st = dict(enabled=["fun"], values={"fun": 57}, rated={})
        event = dict(token="t", kind="painting", estimate={"fun": 7})
        needs._evaluate(st, dict(feedback=dict(token="t", felt_connected=True)), [event], "now")
        self.assertFalse(st["rated"])
        st["enabled"] = []
        needs._evaluate(st, dict(feedback=dict(token="t", enjoyed=False)), [event], "now", ("fun",))
        self.assertEqual(st["values"]["fun"], 50)
        self.assertIn("t", st["rated"])
