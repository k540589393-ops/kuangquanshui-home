"""Only explicit, well-scoped selections reach a private session."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
from studio.kitchen import appearance_choice


class AppearanceStudioTests(unittest.TestCase):
    def setUp(self):
        self.posts = []
        self.session = {"room_pid": 9, "kitchen_key": "test"}
        self.view = {"rev": 3, "available": True, "rooms": {"kitchen": {}},
                     "options": {"person": {"sea": "蓝鲸"}, "outfit": {"cape": "斗篷"},
                                 "architecture": {"sea": "海盐"}, "light": {"moon": "月光"}},
                     "designs": {"r01": {"slot": "outfit"}}, "patterns": ["plain", "star"]}
        self.design = {"action": "create", "slot": "outfit", "base": "cape", "pattern": "star",
                       "colors": ["#443399", "#aabbcc", "#ffaaff"]}

    def send(self, order, outcome=None):
        def http(method, path, body):
            self.assertEqual((method, path), ("POST", "/kitchen"))
            self.posts.append(body)
            return {"ok": True}

        appearance_choice(self.session, self.view, http, order, outcome)

    def test_channel_revision_and_validation(self):
        for wrong in ({"rev": True}, {"rev": 2}, {"rev": 3.0}, {"room_id": "other"},
                      {"apply": "true"}, {"author": "resident"}, {"changes": {"outfit": "r01"}},
                      {"colors": ["#ab", "#cd", "#ef"]}, {"pattern": None}, {"base": "r01"},
                      {"slot": []}, {"slot": "light", "base": "moon"}, {"script": "anything"}):
            self.send({**self.design, **wrong})
        for changes in ({}, {"outfit": "sea"}, {"person": "r01"}, {"architecture": "sea"},
                        {"outfit": ["r01"]}, {"light": "sea"}, {"person": "sea", "other": None}):
            self.send({"action": "apply", "changes": changes})
        self.assertEqual(self.posts, [])
        for choice in (self.design, {"action": "apply", "changes": {"outfit": "r01"}},
                       {"action": "apply", "room_id": "*", "changes": {"architecture": "sea"}}):
            self.send(choice)
            self.assertEqual(self.posts[-1], {**self.session, "op": "appearance", "order": {**choice, "rev": 3}})
        self.assertEqual(len(self.posts), 3)

    def test_only_voluntary_successful_stdout_supplies_colors(self):
        order = {**self.design, "colors": "stdout"}
        output = " ".join(self.design["colors"])
        run = {"ok": True, "script_sha256": "source", "stdout": output + "\n"}
        outcome = {"action": "code_workspace", "execution_status": "executed_passed", "ok": True,
                   "ran_written_version": True, "run": run}
        for invalid in ({"action": "rest"}, {"ran_written_version": False}, {"ok": False},
                        {"run": {}}, {"run": {**run, "ok": False}}, {"execution_status": "written_untested"}):
            self.send(order, {**outcome, **invalid})
        for wrong in (None, "other " + output, output + " extra", "[]" * 90, " ".join(["red"] * 3)):
            self.send(order, {**outcome, "run": {**run, "stdout": wrong}})
        self.send(order)
        self.send(None, outcome)
        self.assertEqual(self.posts, [])
        self.send(order, outcome)
        self.assertEqual(self.posts[0]["order"], {**self.design, "rev": 3})
        self.assertEqual(order["colors"], "stdout")


if __name__ == "__main__":
    unittest.main()
