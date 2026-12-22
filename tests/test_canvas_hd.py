"""Isolated raster, replay and legacy compatibility checks."""
import json
from pathlib import Path
import sys
import tempfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import canvas_studio as studio


class CanvasHD(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.opts = dict(data_dir=self.root, sync_room=False)
        self.file = self.root / "works/canvases/one.json"

    def test_paused_draft_stale_or_empty(self):
        dot = {"op":"dot", "x":4, "y":5, "color":"#CDEFF1"}
        self.assertTrue(studio.create_canvas("one", "D", operations=[dot], **self.opts)["ok"])
        self.assertTrue(studio.set_canvas_status("one", "paused", **self.opts)["ok"])
        version = studio.list_canvases(data_dir=self.root)[0]["version"]
        saved = self.file.read_bytes()
        for ops in ([], [dot], [dict(dot,x=20), dict(op="erase",x=20,y=5)]):
            self.assertFalse(studio.apply_strokes("one", ops, expected_version=version, **self.opts)["ok"])
            self.assertEqual(saved, self.file.read_bytes())
        self.file.write_bytes(saved + b" ")
        denied = studio.apply_strokes("one", [dict(dot,y=10)], expected_version=version, **self.opts)
        self.assertEqual(denied["error_code"], "draft_changed")
        self.assertEqual(saved + b" ", self.file.read_bytes())
        self.assertEqual(saved, (self.file.parent / "active_canvas.json").read_bytes())

    def test_large_fills_replay_and_bounded_context(self):
        ops = [dict(op="rect", x=0, y=0, w=128, h=128, color="#123456"),
               dict(op="polygon", points=[[0,127],[60,20],[127,127]], color="#CB5678"),
               dict(op="ellipse", x=64, y=64, rx=38, ry=20, color="#EEEEEE"),
               dict(op="line", start=[0,0], end=[127,127], r=2, color="#555555"),
               dict(op="erase", x=127, y=127, r=3)]
        studio.create_canvas("one", "one", operations=ops, **self.opts)
        art = json.loads(self.file.read_bytes())
        grid = [[""] * 128 for _ in range(128)]
        for s in art["strokes"]:
            for x,y in s.get("cells", []):
                grid[y][x] = s["color"]
            for x,y,w in s.get("runs", []):
                grid[y][x:x+w] = [s["color"]]*w
        self.assertEqual(grid, art["pixels"])
        self.assertEqual(len(art["strokes"][0]["runs"]), 128)
        self.assertEqual([grid[0][0], grid[0][-1], grid[-1][0], grid[64][70], grid[-1][-1]],
                         ["#555555","#123456","#CB5678","#EEEEEE",""])
        info = studio.read_canvas("one", self.root)
        self.assertEqual(info["total_pixels"], 16384)
        self.assertLess(len(json.dumps(studio.canvas_context(info))), 3000)
        self.assertEqual(len(studio.preview(grid)["rows"]), 32)

    def test_legacy_resume_and_atomic_rejection(self):
        studio.create_canvas("one", "one", **self.opts)
        art = json.loads(self.file.read_bytes())
        art.update(schema_version=1, width=8, height=8, pixels=[[""]*8 for _ in range(8)])
        self.file.write_text(json.dumps(art))
        dot = dict(op="dot", x=7, y=7, color="#12FFFF")
        studio.apply_strokes("one", [dot], **self.opts)
        before = self.file.read_bytes()
        with self.assertRaises(ValueError):
            studio.apply_strokes("one", [dot, dict(dot,x=8)], **self.opts)
        self.assertEqual(before, self.file.read_bytes())
        self.assertEqual(before, (self.file.parent/"active_canvas.json").read_bytes())
        self.assertEqual(studio.read_canvas("", self.root)["total_pixels"], 64)
        self.assertEqual(json.loads(before)["strokes"][0]["cells"], [[7,7]])
