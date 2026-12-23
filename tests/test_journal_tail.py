"""No real logs or services. The readers must keep the same evidence window."""
import io
import json
import random
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "brain"))
import dialogue_projects
import home_storage
import life_engine
import sleep_schedule
import visitor_agency
from studio import state


class JournalTailTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "dialogue.jsonl"

    def test_every_small_split_and_long_multibyte_line(self):
        rng = random.Random(62)
        for count in range(35):
            raw = "".join(rng.choice("abc\r\n鲸水") for _ in range(count)).encode()
            lines = raw.split(b"\n")
            if not lines[-1]:
                lines.pop()
            for step in range(1, 18):
                self.assertEqual(list(home_storage._reverse_lines(io.BytesIO(raw), step)), lines[::-1])
        items = [{"text": "鱼" * 85000}, {"id": 4}, {"text": "🌙"}]
        self.path.write_text("\r\n".join(json.dumps(i, ensure_ascii=False) for i in items), encoding="utf-8")
        self.assertEqual(home_storage.recent_jsonl(self.path, 3), items)
        self.assertEqual(home_storage.recent_jsonl(self.path, 2), items[-2:])

    def test_damage_is_local_and_reads_do_not_rewrite(self):
        self.assertEqual(home_storage.recent_jsonl(self.path, 5), [])
        original = b'{"n":1}\n{"n":2}\r\n\xff\n\n[5]\n {"n":3}\n\t\n{"truncated":'
        self.path.write_bytes(original)
        for read in (state.read_jsonl, visitor_agency._read_jsonl):
            self.assertEqual(read(self.path, 4), [{"n": 3}])
            self.assertEqual(read(self.path, 5), [{"n": 2}, {"n": 3}])
        with mock.patch.object(life_engine, "JOURNAL_PATH", self.path):
            self.assertEqual(life_engine.read_recent_journal(2), [{"n": 3}])
        self.assertEqual(dialogue_projects._read_jsonl(self.path, 2), [{"n": 2}, {"n": 3}])
        self.assertEqual(original, self.path.read_bytes())

    def test_wake_gate_uses_exactly_forty_physical_rows(self):
        row = json.dumps({"sender": "owner", "timestamp": "2026-12-22T12:00:00"})
        self.path.write_text(row + "\n"*40, encoding="utf-8")
        self.assertEqual(sleep_schedule._latest_owner_dialogue_ts(self.root), "2026-12-22T12:00:00")
        with self.path.open("a", encoding="utf-8") as stream:
            stream.write("invalid\n")
        self.assertEqual(sleep_schedule._latest_owner_dialogue_ts(self.root), "")

    def test_hot_path_reads_only_the_tail(self):
        class Meter(io.BytesIO):
            total = 0

            def read(self, size=-1):
                data = super().read(size)
                self.total += len(data)
                return data

        f = Meter(b'{"n":5}\n' * 1000000)
        with mock.patch.object(Path, "open", return_value=f):
            self.assertEqual(len(state.read_jsonl(self.path, 64)), 64)
        self.assertLessEqual(f.total, 65536)

    def test_shrink_during_read_discards_partial_sample(self):
        class Shrinking(io.BytesIO):
            def read(self, size=-1):
                return super().read(size)[:-1]

        with mock.patch.object(Path, "open", return_value=Shrinking(b'{"n":5}\n')):
            with self.assertRaises(OSError):
                state.read_jsonl(self.path)


if __name__ == "__main__":
    unittest.main()
