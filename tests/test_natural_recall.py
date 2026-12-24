"""Synthetic, disconnected planning turns. No active house, NAS or network."""
import json
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from test_room_freedom import RoomFixture
import autonomous_studio
from studio import recall


def fact(eid, day, obj="sunny_cat", **attrs):
    return dict(event_id=eid, object_id=obj, item=obj, actual="read", status="completed",
                ended=f"2026-12-{day:02d}T11:59:00", **attrs)


class NaturalRecall(RoomFixture):
    def setUp(self):
        super().setUp()
        self.obj = next(i["id"] for i in self.state()["room_layout"]["items"] if i["type"] != "shower")
        self.flag = {}
        self.status = "online"
        self.older = [fact("old", 19, self.obj), fact("older", 18, self.obj, contact=False)]
        self.batches = [{"day":"2026-12-22", "facts":[fact("r"+str(i), 22, "lamp"+str(i))]}
                        for i in range(16)] + [{"day":"2026-12-19","facts":self.older}]

    def state(self):
        state = super().state()
        if hasattr(self, "batches"):
            bucket = {"status":"retrieved", "items":self.batches}
            state.update(self.flag)
            state["integrations"] = {"mem0":{"status":self.status, "scoped_memories":{
                "status":self.status, "by_kind":{"home_experience":bucket}}}}
        return state

    def turn(self, minute, choice=None, cite=None):
        def decide(prompt, payload):
            self.payloads.append(payload)
            return dict(action="do_nothing", recall=choice, cited_event_ids=cite)
        result = autonomous_studio.step(data_dir=self.base, apply_to_room=True, http_callable=self.bridge,
                llm_callable=decide, trigger="scheduled_heartbeat", now_iso_override=f"2026-12-23T12:{minute:02d}:00")
        self.assertEqual(result["execution_status"], "no_op_respected")
        self.assertEqual(self.posts[-1][0], "/hold_decision")
        return self.payloads[-1]["recent_room_facts"]

    def last(self):
        return json.loads((self.base/"studio_history.jsonl").read_text().splitlines()[-1])["references"]

    def test_request_survives_reload_and_does_not_cite_or_act(self):
        first = self.turn(0, {"object_id":self.obj})
        self.assertNotIn("old", first["memory_retrieval"]["included_event_ids"])
        second = self.turn(5, {"event_id":"old"})
        self.assertEqual(second["recall"]["event_ids"], ["old","older"])
        self.assertEqual(self.last()["cited_facts"], [])
        mr = second["memory_retrieval"]
        self.assertEqual(mr["included_event_ids"], mr["retrieved_event_ids"])
        self.assertEqual(len(mr["included_event_ids"]), 12)
        self.assertFalse(set(mr["indexed_only_event_ids"]) & set(mr["included_event_ids"]))
        self.assertEqual(self.turn(10, cite=["older","fake"])["recall"]["event_ids"], ["older"])
        self.assertEqual([c["event_id"] for c in self.last()["cited_facts"]], ["older"])
        self.assertEqual(self.turn(15)["recall"]["event_ids"], [])
        self.assertEqual(len(self.posts), 4)

    def test_active_wish_older_same_object_and_cooldown(self):
        self.flag["wishes"] = [{"target_items":[self.obj], "status":"paused"}]
        self.assertEqual(self.turn(0)["recall"]["event_ids"], [])
        self.flag["wishes"][0]["status"] = "active"
        self.assertEqual(self.turn(5)["recall"]["mode"], "active_wish")
        self.assertEqual(self.turn(10)["recall"]["event_ids"], [])

    def test_new_encounter_once_and_finished_pose_does_not_prompt(self):
        self.flag.update(current_item_id=self.obj, current_pose="watch_cat", activity_in_progress=False)
        self.assertEqual(self.turn(0)["recall"]["event_ids"], [])
        root = self.base/".home_life"
        root.mkdir(exist_ok=True)
        event = fact("fresh", 23, self.obj)
        event["ended"] = "2026-12-23T12:02:00"
        (root/"2026-12-23.jsonl").write_text(json.dumps(event)+"\n")
        self.assertEqual(self.turn(5)["recall"]["mode"], "recent_encounter")
        self.assertEqual(self.turn(10)["recall"]["event_ids"], [])

    def test_no_fabrication_no_hidden_content_or_conflicts(self):
        self.older[:] = [fact("private", 19, self.obj, visibility="private"),
            fact("test", 19, self.obj, is_test=True), fact("ineligible", 19, self.obj, record_eligible=False),
            fact("private_type", 19, self.obj, item_type="shower"),
            fact("conflict", 19, self.obj, contact=False), fact("conflict", 19, self.obj, contact=True),
            {"event_id":"index","object_id":self.obj},fact("disputed", 19, self.obj)]
        d = self.base/".home_life"
        d.mkdir(exist_ok=True)
        (d/"ledger.json").write_text(json.dumps({"verified_batches":[{"at":"earlier",
            "facts":[{"event_id":"disputed","actual":"different"}]}]}))
        self.turn(0, {"object_id":self.obj})
        box = self.turn(5, {"object_id":"NEVER_STORE"})
        self.assertEqual(box["recall"], {"mode":"no_match","event_ids":[]})
        self.assertNotIn("request", self.last()["recall"])
        self.assertNotIn("NEVER_STORE",(self.base/"studio_history.jsonl").read_text())
        self.assertNotIn("disputed",json.dumps(box))

    def test_offline_does_not_replay_and_arbitrary_pivots_rejected(self):
        self.turn(0, {"object_id":self.obj})
        self.status = "offline"
        self.assertEqual(self.turn(5, {"event_id":"old"})["recall"]["mode"], "unavailable")
        self.assertNotIn("request", self.last()["recall"])
        self.status = "online"
        self.assertEqual(self.turn(10)["recall"]["event_ids"], [])

    def test_repeated_outcomes_do_not_bury_distinct_facts(self):
        self.batches[0]["facts"] = [fact("dup"+str(i),22,self.obj,contact=False) for i in range(25)]
        box = self.turn(0)
        self.assertEqual(sum(f.get("contact") is False for f in box["relevant_memories"]), 1)
        self.assertEqual(len(box["relevant_memories"]), 12)

    def test_private_turn_and_foreign_history(self):
        self.flag["current_pose"] = "shower"
        self.assertNotIn("recall",self.turn(0, {"object_id":self.obj}))
        self.assertNotIn("recall",self.last())
        self.assertEqual(recall._previous([dict(timestamp="2026-12-23T12:00:00",isolated=True,
            trigger_source="scheduled_heartbeat",decided_by="kuangquanshui_llm",
            references={"recall":{"request":{"object_id":self.obj}}})], False,
            recall._time("2026-12-23T12:05:00")), [])

    def test_longer_horizon_only_for_experiences_and_no_extra_requests(self):
        import room_memory
        from unittest.mock import patch
        calls = {}
        def request(route, body):
            self.assertEqual(route, "/search")
            kind = body["filters"]["kind"]
            self.assertNotIn(kind, calls)
            self.assertEqual(body["top_k"], 128)
            days = body["filters"]["day"]["in"]
            calls[kind] = len(days)
            return [{"user_id":"muika", "role":"assistant","memory":"archived",
                     "metadata":{"kind":kind,"day":days[-1], "facts":[
                         fact("deleted",19,deleted=True),fact("old",18),fact("sh",18,item_type="shower")]}}]
        with patch.object(room_memory,"connect",return_value=request):
            by_kind = room_memory.fetch_scoped({"enabled":True})["by_kind"]
        self.assertEqual(calls, {"diary":8,"home_creation":8,"home_experience":30})
        self.assertEqual([f["event_id"] for f in by_kind["home_experience"]["items"][0]["facts"]],["old"])

    def test_silent_mode_defers_request_until_ordinary_turn(self):
        self.turn(0, {"object_id":self.obj})
        self.flag["silent_mode"] = {"active":True}
        self.assertNotIn("recall",self.turn(5))
        self.flag.clear()
        self.assertEqual(self.turn(10)["recall"]["event_ids"], ["old","older"])

    def test_archive_failure_cannot_block_or_retry_her_turn(self):
        from unittest.mock import patch
        self.turn(0, {"object_id": self.obj})
        with patch("studio.recall.add_readback_context", side_effect=OSError):
            self.assertEqual(self.turn(5)["recall"]["mode"], "unavailable")
        self.assertEqual(len(self.posts), 2)
        self.assertEqual(len(self.payloads), 2)

    def test_matching_active_project_and_no_duplicate_archive_bodies(self):
        self.turn(0)
        p = self.payloads[-1]
        facts = p["recent_room_facts"]
        for batch in facts["memory_retrieval"]["scoped_by_kind"]["home_experience"]["items"]:
            self.assertNotIn("facts", batch)
        anchor = facts["relevant_memories"][0]
        p["long_term_projects"] = [{"status":"active","linked_experience_ids":[anchor["event_id"]]}]
        recall.prepare(self.base, p, lambda ids: [fact("project", 19, anchor["object_id"])],
                       [], "2026-12-23T12:00:00", True)
        self.assertEqual(facts["recall"]["mode"], "project_link")
