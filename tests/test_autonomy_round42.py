import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "brain"))

import mac_workspace
import scene_drafts
from studio import planning


class TestAutonomyContextRound42(unittest.TestCase):
    def test_workspace_list_discovers_markdown_research_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "kqs"
            mac_workspace.ensure_workspace(ws)
            note = ws / "research" / "name_clues.md"
            note.write_text("# 名字线索\n关于矿泉水名字的记录\n", encoding="utf-8")
            listed = mac_workspace.workspace_list(ws)
            files = [r["file"] for r in listed["research_notes"]]
            self.assertIn("research/name_clues.md", files)
            titles = {r["file"]: r["title"] for r in listed["research_notes"]}
            self.assertEqual(titles["research/name_clues.md"], "名字线索")

    def test_summarize_studio_history_collapses_idle_streak_and_keeps_substantive(self):
        hist = [
            {"timestamp": "20:48", "decision_id": "d1", "action": "paint_canvas", "work_id": "w1", "ok": True, "thought": "完成画作", "outcome": {"huge": "x" * 2000}},
            {"timestamp": "21:08", "decision_id": "d2", "action": "update_long_project", "work_id": "p1", "ok": True, "thought": "更新项目"},
            {"timestamp": "21:23", "decision_id": "d3", "action": "do_nothing", "ok": True, "thought": "静静待着"},
            {"timestamp": "21:28", "decision_id": "d4", "action": "do_nothing", "ok": True, "thought": "书还摊在膝上"},
            {"timestamp": "21:33", "decision_id": "d5", "action": "do_nothing", "ok": True, "thought": "书还摊在膝上"},
            {"timestamp": "21:41", "decision_id": "d6", "action": "do_nothing", "ok": True, "thought": "书还摊在膝上"},
            {"timestamp": "21:46", "decision_id": "d7", "action": "do_nothing", "ok": True, "thought": "书还摊在膝上"},
        ]
        summary, quiet_meta = planning._summarize_studio_history(hist, max_substantive=5)
        self.assertEqual(len(summary), 2)
        self.assertEqual(summary[0]["action"], "paint_canvas")
        self.assertNotIn("outcome", summary[0])
        self.assertEqual(summary[1]["action"], "update_long_project")
        self.assertEqual(quiet_meta["quiet_ticks"], 5)
        self.assertEqual(quiet_meta["quiet_since"], "21:23")
        self.assertEqual(quiet_meta["latest_quiet_at"], "21:46")

    def test_unresolved_issues_requires_same_check_after_revision(self):
        entries = [
            {"id": "1", "goal_id": "g1", "files": ["research/name_clues.md"], "result": "executed_failed", "difficulty": "FileNotFoundError"},
            {"id": "2", "goal_id": "g1", "files": ["research/name_clues.md"], "result": "executed_passed", "difficulty": ""},
            {"id": "3", "goal_id": "g2", "files": ["broken.py"], "result": "executed_failed", "difficulty": "SyntaxError"},
        ]
        entries[0]["decision_id"] = "first"
        self.assertEqual(len(planning._compute_unresolved_issues(entries)), 2)
        case = {"failure": {"decision_id": "first"}, "same_recorded_tests": True,
                "version_changed": True, "status": "same_command_passed"}
        unresolved = planning._compute_unresolved_issues(entries, [case])
        self.assertEqual(len(unresolved), 1)
        self.assertEqual(unresolved[0]["files"], ["broken.py"])

    def test_scene_drafts_extracts_code_notes(self):
        with tempfile.TemporaryDirectory() as tmp:
            ddir = Path(tmp)
            sdir = ddir / "works" / "scene_drafts"
            sdir.mkdir(parents=True)
            (sdir / "draft_bottle.py").write_text(
                "# Exploratory scene draft (not installed)\n"
                "# Decision: dec_test\n"
                "# 小小的水瓶主体\n"
                "box(0,0,0,2,2,2,'#9FD8F5',False)\n"
                "# 瓶口与瓶盖\n"
                "voxel(1,3,1,'#6B4A2F',False)\n",
                encoding="utf-8",
            )
            drafts = scene_drafts.list_scene_drafts(data_dir=ddir)
            self.assertEqual(len(drafts), 1)
            self.assertIn("小小的水瓶主体", drafts[0].get("code_notes", ""))
            self.assertIn("瓶口与瓶盖", drafts[0].get("code_notes", ""))


if __name__ == "__main__":
    unittest.main()
