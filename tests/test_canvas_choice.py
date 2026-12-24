"""Synthetic art and explicit opt-out. No bridge or model."""
from pathlib import Path
import datetime
import sys
import tempfile
import unittest
from unittest.mock import Mock

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"brain"))
import canvas_studio as cs
from studio import activity, initiative, need_interests


class Choice(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.opts = dict(data_dir=self.root, sync_room=False)
        self.dot = dict(x=0, y=0, color="#223344")

    def test_non_square_bounds_and_reopen(self):
        for w,h in ((256,16),(57,221),(96,128),(128,128),(256,256)):
            key = f"art{w}"
            key += f"_{h}"
            ops = [dict(self.dot, op="ellipse", rx=15, ry=15),
                   dict(self.dot, op="line", start=[0,0], end=[w-1,h-1])]
            receipt = cs.create_canvas(key,key,width=w,height=h,operations=ops,**self.opts)
            self.assertTrue(receipt["ok"])
            for x,y in [(w,0),(0,h)]:
                with self.assertRaises(ValueError):
                    cs.apply_strokes(key,[dict(self.dot,x=x,y=y)],**self.opts)
            self.assertEqual(cs.list_canvases(self.root)[0]["version"],receipt["saved_version"])
            cs.apply_strokes(key,[dict(self.dot,x=w-1,y=h-1)],complete=True,**self.opts)
            saved = cs.read_canvas(key,self.root)
            self.assertEqual((saved["width"],saved["height"],saved["total_pixels"]),(w,h,w*h))
            self.assertEqual(saved["pixels"][-1][-1],"#223344")
            rows = cs.canvas_context(saved)["preview"]["rows"]
            self.assertLessEqual(max(len(rows),len(rows[0])),32)

    def test_invalid_dimensions_no_write(self):
        for w in (True, 0, 15, 257, 16.5, "24"):
            self.assertFalse(cs.create_canvas("no","no",width=w,**self.opts)["ok"])
        self.assertFalse(cs.list_canvases(self.root))

    def test_display_failure_does_not_undo_saved_work(self):
        for i,result in enumerate([(False,{"ok":False}),TimeoutError()]):
            ctx = Mock(base_dir=self.root, layout={}, current_canvas={}, sync_room=False, canvas_versions={})
            ctx.send_room_move.side_effect=[result]
            key = f"save{i}"
            plan = dict(mode="new",artwork_id=key,width=64,height=100,operations=[self.dot])
            out = activity.paint_canvas(ctx,plan).outcome
            self.assertTrue(out["ok"],out)
            self.assertEqual(out["execution_status"],"canvas_saved")
            self.assertEqual(ctx.send_room_move.call_args.kwargs["extra"]["paint_step"],"tall")
            self.assertEqual(out["canvas_receipt"]["saved_version"],cs.list_canvases(self.root)[0]["version"])
            self.assertFalse(activity.paint_canvas(ctx,plan).outcome["ok"])
            self.assertEqual(cs.read_canvas(key,self.root)["stroke_count"],1)

    def test_clear_last_note_and_absent_offer(self):
        state = {"notes":{"n1":{"paused":False,"interest":"ink"},"n2":{"paused":True,"interest":"paper"}}}
        initiative._apply(state,dict(op="save",id="n1",interest=""),set(),datetime.date.today())
        self.assertEqual(list(state["notes"]),["n2"])
        st = dict(policy={"mode":"living"},enabled=["fun"],details={"fun":{"pursuit":"n1"}})
        need_interests.update(st,{}, {})
        self.assertEqual(st["details"]["fun"]["pursuit"],"n1")
        need_interests.update(st,{"pursuit":""},{})
        self.assertNotIn("pursuit",st["details"]["fun"])
